package ru.ortoart.jarvis_study

import android.app.Activity
import android.app.AlertDialog
import android.app.PendingIntent
import android.content.BroadcastReceiver
import android.content.Context
import android.content.Intent
import android.content.IntentFilter
import android.content.pm.PackageInstaller
import android.net.Uri
import android.os.Build
import android.provider.Settings
import android.widget.Toast
import org.json.JSONObject
import java.io.File
import java.net.HttpURLConnection
import java.net.URL

/**
 * Самообновление по Wi-Fi: компьютер с «Учёбой» раздаёт новый APK (папка study\apk).
 * Первый раз Android спросит «Установить обновление?», дальше (Android 12+) может ставить без вопросов.
 */
class Updater(private val act: Activity, private val base: () -> String, private val token: () -> String) {

    companion object { private const val ACTION_DONE = "ru.ortoart.jarvis_study.INSTALL_DONE" }

    private var asked = false
    private var pendingFile: File? = null
    private var lastFile: File? = null
    private var silent = true

    private val receiver = object : BroadcastReceiver() {
        override fun onReceive(c: Context, i: Intent) {
            when (i.getIntExtra(PackageInstaller.EXTRA_STATUS, -999)) {
                PackageInstaller.STATUS_PENDING_USER_ACTION -> {
                    @Suppress("DEPRECATION")
                    val confirm = i.getParcelableExtra<Intent>(Intent.EXTRA_INTENT)
                    if (confirm != null) act.startActivity(confirm.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK))
                }
                PackageInstaller.STATUS_SUCCESS -> Unit
                else -> {
                    val msg = i.getStringExtra(PackageInstaller.EXTRA_STATUS_MESSAGE) ?: "код ${i.getIntExtra(PackageInstaller.EXTRA_STATUS, -999)}"
                    val f = lastFile
                    if (silent && f != null && f.exists()) {      // Xiaomi и др. иногда не дают ставить «тихо» — пробуем с подтверждением
                        silent = false
                        install(f)
                    } else {
                        asked = false
                        AlertDialog.Builder(act).setTitle("Обновление не установилось")
                            .setMessage("$msg\n\nМожно поставить вручную: откройте в браузере планшета адрес\n${base()}/apk\nи установите скачанный файл.")
                            .setPositiveButton("Понятно", null).show()
                    }
                }
            }
        }
    }

    fun start() {
        val f = IntentFilter(ACTION_DONE)
        if (Build.VERSION.SDK_INT >= 33) act.registerReceiver(receiver, f, Context.RECEIVER_NOT_EXPORTED)
        else act.registerReceiver(receiver, f)
    }

    fun stop() { try { act.unregisterReceiver(receiver) } catch (_: Throwable) {} }

    private fun myVersion(): Long = try {
        val pi = act.packageManager.getPackageInfo(act.packageName, 0)
        if (Build.VERSION.SDK_INT >= 28) pi.longVersionCode else @Suppress("DEPRECATION") pi.versionCode.toLong()
    } catch (_: Throwable) { 0L }

    /** Проверить, нет ли новой версии на компьютере; при наличии — спросить и обновить. */
    fun check(silentIfNone: Boolean = true) {
        if (base().isEmpty() || token().isEmpty()) return
        Thread {
            try {
                val c = URL(base() + "/api/app/latest").openConnection() as HttpURLConnection
                c.setRequestProperty("X-Token", token()); c.connectTimeout = 4000; c.readTimeout = 6000
                val d = JSONObject(c.inputStream.bufferedReader().readText())
                val ver = d.optLong("versionCode", 0)
                if (ver > myVersion()) act.runOnUiThread { offer(ver) }
                else if (!silentIfNone) act.runOnUiThread { toast("Установлена последняя версия (0.${myVersion()})") }
            } catch (e: Throwable) {
                if (!silentIfNone) act.runOnUiThread { toast("Не удалось проверить обновление: ${e.message}") }
            }
        }.start()
    }

    private fun offer(ver: Long) {
        if (asked) return
        asked = true
        AlertDialog.Builder(act)
            .setTitle("Есть новая версия 0.$ver")
            .setMessage("Скачать с компьютера и установить? Это займёт полминуты.")
            .setPositiveButton("Обновить") { _, _ -> download() }
            .setNegativeButton("Позже") { _, _ -> asked = false }
            .show()
    }

    private fun download() {
        toast("Скачиваю обновление…")
        Thread {
            try {
                val c = URL(base() + "/api/app/apk").openConnection() as HttpURLConnection
                c.setRequestProperty("X-Token", token()); c.connectTimeout = 5000; c.readTimeout = 60000
                val f = File(act.cacheDir, "update.apk")
                c.inputStream.use { inp -> f.outputStream().use { inp.copyTo(it) } }
                val want = c.contentLengthLong
                if (want > 0 && f.length() != want) throw java.io.IOException("файл скачался не целиком (${f.length()} из $want)")
                silent = true
                act.runOnUiThread { install(f) }
            } catch (e: Throwable) {
                act.runOnUiThread { asked = false; toast("Не скачалось: ${e.message}") }
            }
        }.start()
    }

    /** Вызывать из onResume: если ждали разрешения «Установка неизвестных приложений» — продолжить. */
    fun resume() { pendingFile?.let { if (act.packageManager.canRequestPackageInstalls()) { pendingFile = null; install(it) } } }

    private fun install(f: File) {
        if (!act.packageManager.canRequestPackageInstalls()) {
            pendingFile = f
            toast("Разрешите «Джарвис · Учёба» устанавливать обновления и вернитесь назад")
            act.startActivity(Intent(Settings.ACTION_MANAGE_UNKNOWN_APP_SOURCES, Uri.parse("package:" + act.packageName)))
            return
        }
        try {
            val pi = act.packageManager.packageInstaller
            lastFile = f
            val params = PackageInstaller.SessionParams(PackageInstaller.SessionParams.MODE_FULL_INSTALL)
            params.setAppPackageName(act.packageName)
            if (Build.VERSION.SDK_INT >= 31) params.setRequireUserAction(
                if (silent) PackageInstaller.SessionParams.USER_ACTION_NOT_REQUIRED else PackageInstaller.SessionParams.USER_ACTION_REQUIRED)
            val id = pi.createSession(params)
            pi.openSession(id).use { s ->
                s.openWrite("app.apk", 0, f.length()).use { out -> f.inputStream().use { it.copyTo(out) }; s.fsync(out) }
                val flags = PendingIntent.FLAG_UPDATE_CURRENT or (if (Build.VERSION.SDK_INT >= 31) PendingIntent.FLAG_MUTABLE else 0)
                val intent = PendingIntent.getBroadcast(act, 7, Intent(ACTION_DONE).setPackage(act.packageName), flags)
                s.commit(intent.intentSender)
            }
        } catch (e: Throwable) {
            asked = false
            toast("Установка не началась: ${e.message}")
        }
    }

    private fun toast(s: String) = Toast.makeText(act, s, Toast.LENGTH_LONG).show()
}
