package ru.ortoart.jarvis_app

import android.Manifest
import android.app.NotificationChannel
import android.app.NotificationManager
import android.app.PendingIntent
import android.content.ContentUris
import android.content.Context
import android.content.Intent
import android.content.pm.PackageManager
import android.os.Build
import android.os.Handler
import android.os.Looper
import android.provider.CallLog
import android.provider.MediaStore
import android.telephony.PhoneStateListener
import android.telephony.TelephonyCallback
import android.telephony.TelephonyManager

/**
 * Разбор звонка после разговора (08.12.2026).
 * Android не отдаёт звук звонка сторонним приложениям, поэтому берём запись, которую сделала
 * встроенная «Запись звонков» телефона: после окончания разговора ищем свежий файл в папках
 * вида Recordings/Call и предлагаем уведомлением «Разобрать звонок?». Само чтение и отправка на ПК —
 * только по нажатию (во Flutter, CallDigestFlow).
 */
object CallDigest {
    private val main = Handler(Looper.getMainLooper())
    private val CALL_PATH = Regex("(?i)(call|звон|вызов|callrec|phonerecord|телефон)")
    @Volatile private var watching = false
    private var offhookAt = 0L
    private var lastState = TelephonyManager.CALL_STATE_IDLE
    private const val CHANNEL = "jarvis_calls"
    private const val NOTIF_ID = 4711

    private fun granted(ctx: Context, p: String) = ctx.checkSelfPermission(p) == PackageManager.PERMISSION_GRANTED

    fun audioGranted(ctx: Context) = if (Build.VERSION.SDK_INT >= 33) granted(ctx, "android.permission.READ_MEDIA_AUDIO")
        else granted(ctx, Manifest.permission.READ_EXTERNAL_STORAGE)

    private fun enabled(ctx: Context) = ctx.getSharedPreferences("FlutterSharedPreferences", Context.MODE_PRIVATE)
        .getBoolean("flutter.call_digest", true)

    /** Самая свежая запись звонка, добавленная не раньше sinceMs. null — не нашли или нет доступа. */
    fun latest(ctx: Context, sinceMs: Long): Map<String, Any>? {
        if (!audioGranted(ctx)) return null
        val cols = mutableListOf(MediaStore.Audio.Media._ID, MediaStore.Audio.Media.DISPLAY_NAME,
            MediaStore.Audio.Media.DATE_ADDED, MediaStore.Audio.Media.SIZE, MediaStore.Audio.Media.DURATION,
            MediaStore.Audio.Media.DATA)
        if (Build.VERSION.SDK_INT >= 29) cols.add(MediaStore.Audio.Media.RELATIVE_PATH)
        val uri = MediaStore.Audio.Media.EXTERNAL_CONTENT_URI
        try {
            ctx.contentResolver.query(uri, cols.toTypedArray(), "${MediaStore.Audio.Media.DATE_ADDED} >= ?",
                arrayOf((sinceMs / 1000).toString()), "${MediaStore.Audio.Media.DATE_ADDED} DESC")?.use { c ->
                while (c.moveToNext()) {
                    val name = c.getString(1) ?: ""
                    val data = c.getString(5) ?: ""
                    val rel = if (Build.VERSION.SDK_INT >= 29) (c.getString(6) ?: "") else ""
                    if (!CALL_PATH.containsMatchIn("$rel/$data/$name")) continue
                    val id = c.getLong(0)
                    return mapOf("uri" to ContentUris.withAppendedId(uri, id).toString(), "name" to name,
                        "date" to c.getLong(2) * 1000, "size" to c.getLong(3), "duration" to c.getLong(4))
                }
            }
        } catch (_: Exception) {}
        return null
    }

    /** Скопировать запись к себе в кэш (для отправки на ПК). Возвращает путь. */
    fun copy(ctx: Context, uriStr: String, name: String): String? = try {
        val dir = java.io.File(ctx.cacheDir, "calls").apply { mkdirs() }
        dir.listFiles()?.forEach { it.delete() }                 // держим только одну, последнюю
        val out = java.io.File(dir, name.replace(Regex("[\\\\/:*?\"<>|]"), "_"))
        ctx.contentResolver.openInputStream(android.net.Uri.parse(uriStr))?.use { i -> out.outputStream().use { i.copyTo(it) } }
        out.absolutePath
    } catch (_: Exception) { null }

    /** С кем был последний разговор (имя из контактов или номер). */
    fun lastCaller(ctx: Context): Map<String, Any> {
        if (!granted(ctx, Manifest.permission.READ_CALL_LOG)) return emptyMap()
        try {
            ctx.contentResolver.query(CallLog.Calls.CONTENT_URI,
                arrayOf(CallLog.Calls.CACHED_NAME, CallLog.Calls.NUMBER, CallLog.Calls.DATE, CallLog.Calls.DURATION, CallLog.Calls.TYPE),
                null, null, "${CallLog.Calls.DATE} DESC")?.use { c ->
                if (c.moveToFirst()) {
                    val who = c.getString(0)?.takeIf { it.isNotBlank() } ?: (c.getString(1) ?: "")
                    val dir = when (c.getInt(4)) { CallLog.Calls.OUTGOING_TYPE -> "исходящий"; CallLog.Calls.INCOMING_TYPE -> "входящий"; else -> "" }
                    return mapOf("who" to who, "date" to c.getLong(2), "sec" to c.getLong(3), "dir" to dir)
                }
            }
        } catch (_: Exception) {}
        return emptyMap()
    }

    /** Следить за звонками (вызывают WakeService и служба спецвозможностей; второй вызов ничего не делает). */
    fun watch(ctx: Context) {
        if (watching || !granted(ctx, Manifest.permission.READ_PHONE_STATE)) return
        val app = ctx.applicationContext
        val tm = app.getSystemService(Context.TELEPHONY_SERVICE) as? TelephonyManager ?: return
        try {
            if (Build.VERSION.SDK_INT >= 31) {
                val cb = object : TelephonyCallback(), TelephonyCallback.CallStateListener {
                    override fun onCallStateChanged(state: Int) = onState(app, state)
                }
                tm.registerTelephonyCallback(app.mainExecutor, cb)
            } else {
                @Suppress("DEPRECATION")
                tm.listen(object : PhoneStateListener() {
                    @Deprecated("old api")
                    override fun onCallStateChanged(state: Int, phoneNumber: String?) = onState(app, state)
                }, PhoneStateListener.LISTEN_CALL_STATE)
            }
            watching = true
        } catch (_: Exception) {}
    }

    private fun onState(ctx: Context, state: Int) {
        if (state == TelephonyManager.CALL_STATE_OFFHOOK && lastState != TelephonyManager.CALL_STATE_OFFHOOK) {
            offhookAt = System.currentTimeMillis()
        }
        if (state == TelephonyManager.CALL_STATE_IDLE && lastState == TelephonyManager.CALL_STATE_OFFHOOK) {
            val since = offhookAt - 60_000
            if (System.currentTimeMillis() - offhookAt > 20_000 && enabled(ctx) && audioGranted(ctx)) poll(ctx, since, 0)
        }
        lastState = state
    }

    /** Запись сохраняется не сразу — смотрим 4 раза с паузой. */
    private fun poll(ctx: Context, since: Long, n: Int) {
        main.postDelayed({
            Thread {
                val rec = latest(ctx, since)
                if (rec != null) main.post { notify(ctx, rec) }
                else if (n < 4) poll(ctx, since, n + 1)
            }.start()
        }, if (n == 0) 6000L else 8000L)
    }

    private fun notify(ctx: Context, rec: Map<String, Any>) {
        try {
            val nm = ctx.getSystemService(Context.NOTIFICATION_SERVICE) as NotificationManager
            if (Build.VERSION.SDK_INT >= 26 && nm.getNotificationChannel(CHANNEL) == null) {
                nm.createNotificationChannel(NotificationChannel(CHANNEL, "Разбор звонков", NotificationManager.IMPORTANCE_DEFAULT))
            }
            val who = lastCaller(ctx)["who"]?.toString()?.takeIf { it.isNotBlank() }
            val open = Intent(ctx, MainActivity::class.java).apply {
                addFlags(Intent.FLAG_ACTIVITY_NEW_TASK or Intent.FLAG_ACTIVITY_SINGLE_TOP)
                putExtra("call_digest", rec["uri"].toString())
            }
            val pi = PendingIntent.getActivity(ctx, NOTIF_ID, open, PendingIntent.FLAG_IMMUTABLE or PendingIntent.FLAG_UPDATE_CURRENT)
            val b = if (Build.VERSION.SDK_INT >= 26) android.app.Notification.Builder(ctx, CHANNEL)
                else @Suppress("DEPRECATION") android.app.Notification.Builder(ctx)
            b.setSmallIcon(R.drawable.ic_tile)
                .setContentTitle("📞 Разобрать звонок" + (if (who != null) " с $who" else "") + "?")
                .setContentText("Джарвис выпишет договорённости, сроки и задачи")
                .setAutoCancel(true)
                .setContentIntent(pi)
            nm.notify(NOTIF_ID, b.build())
        } catch (_: Exception) {}
    }
}
