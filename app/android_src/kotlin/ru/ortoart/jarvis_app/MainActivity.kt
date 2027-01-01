package ru.ortoart.jarvis_app

import android.app.NotificationManager
import android.app.role.RoleManager
import android.content.ComponentName
import android.content.Intent
import android.net.Uri
import android.os.Build
import android.os.Bundle
import android.os.Handler
import android.os.Looper
import android.os.PowerManager
import android.provider.Settings
import io.flutter.embedding.android.FlutterActivity
import io.flutter.embedding.engine.FlutterEngine
import io.flutter.plugin.common.EventChannel
import io.flutter.plugin.common.MethodChannel

/** Экран Джарвиса + мост к нативным возможностям телефона (канал "jarvis/native"). */
class MainActivity : FlutterActivity() {

    companion object {
        @Volatile var visible = false
        var onWake: (() -> Unit)? = null
    }

    private var channel: MethodChannel? = null
    private var liveAudio: LiveAudio? = null
    private var barge: Barge? = null
    private var pendingWake = false
    /** «Поделиться → Джарвис» из других приложений: файлы уже скопированы к нам в кэш (путь, имя, тип) + текст. */
    private var pendingShare: Map<String, Any>? = null
    private var myWake: (() -> Unit)? = null
    /** Нажали уведомление «Разобрать звонок?» — uri записи. */
    private var pendingCall: String? = null
    /** Нажали уведомление о работе агента — номер треда. */
    private var pendingThread: Int? = null
    private val main = Handler(Looper.getMainLooper())

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        pushChannels()
        handle(intent)
    }

    /** Каналы push-уведомлений (Firebase): ответы, напоминания и срочное — со звуком; «к сведению» — тихо. */
    private fun pushChannels() {
        if (Build.VERSION.SDK_INT < 26) return
        val nm = getSystemService(NotificationManager::class.java) ?: return
        if (nm.getNotificationChannel("jarvis_push") == null)
            nm.createNotificationChannel(android.app.NotificationChannel(
                "jarvis_push", "Сообщения Джарвиса", NotificationManager.IMPORTANCE_HIGH))
        if (nm.getNotificationChannel("jarvis_quiet") == null)
            nm.createNotificationChannel(android.app.NotificationChannel(
                "jarvis_quiet", "Джарвис: к сведению", NotificationManager.IMPORTANCE_LOW))
    }

    override fun onNewIntent(intent: Intent) {
        super.onNewIntent(intent)
        setIntent(intent)
        handle(intent)
    }

    override fun onResume() { super.onResume(); visible = true }
    override fun onPause() { super.onPause(); visible = false }

    private fun handle(i: Intent?) {
        i?.getStringExtra("call_digest")?.let { u ->
            i.removeExtra("call_digest")
            if (channel != null) channel?.invokeMethod("callDigest", u) else pendingCall = u
            return
        }
        if (i != null && i.hasExtra("agent_thread")) {
            val t = i.getIntExtra("agent_thread", 0)
            i.removeExtra("agent_thread")
            if (channel != null) channel?.invokeMethod("thread", t) else pendingThread = t
            return
        }
        if (i != null && (i.action == Intent.ACTION_SEND || i.action == Intent.ACTION_SEND_MULTIPLE)) {
            takeShare(i)
            return
        }
        val wake = i?.getBooleanExtra("wake", false) == true ||
            i?.action == Intent.ACTION_ASSIST || i?.action == "android.intent.action.VOICE_COMMAND"
        if (!wake) return
        i?.removeExtra("wake")
        if (Build.VERSION.SDK_INT >= 27) { setShowWhenLocked(true); setTurnScreenOn(true) }
        if (channel != null) fireWake() else pendingWake = true
    }

    /** Забрать то, чем поделились: копируем файлы к себе (чужие content:// живут недолго) и отдаём во Flutter. */
    private fun takeShare(i: Intent) {
        val uris = ArrayList<Uri>()
        if (i.action == Intent.ACTION_SEND_MULTIPLE) {
            i.getParcelableArrayListExtra<Uri>(Intent.EXTRA_STREAM)?.let { uris.addAll(it) }
        } else {
            (i.getParcelableExtra<Uri>(Intent.EXTRA_STREAM))?.let { uris.add(it) }
        }
        val text = listOfNotNull(i.getStringExtra(Intent.EXTRA_SUBJECT), i.getStringExtra(Intent.EXTRA_TEXT))
            .filter { it.isNotBlank() }.distinct().joinToString("\n")
        val mime = i.type ?: ""
        i.action = Intent.ACTION_MAIN           // чтобы при повороте экрана не принять то же ещё раз
        Thread {
            val dir = java.io.File(cacheDir, "shared").apply { mkdirs() }
            dir.listFiles()?.filter { System.currentTimeMillis() - it.lastModified() > 86_400_000 }?.forEach { it.delete() }
            val files = ArrayList<Map<String, String>>()
            for ((n, u) in uris.withIndex()) {
                try {
                    var name = "файл-${System.currentTimeMillis()}-$n"
                    contentResolver.query(u, arrayOf(android.provider.OpenableColumns.DISPLAY_NAME), null, null, null)?.use { c ->
                        if (c.moveToFirst() && !c.isNull(0)) name = c.getString(0)
                    }
                    val type = contentResolver.getType(u) ?: mime
                    if (!name.contains('.')) {
                        val ext = android.webkit.MimeTypeMap.getSingleton().getExtensionFromMimeType(type)
                        if (ext != null) name = "$name.$ext"
                    }
                    name = name.replace(Regex("[\\\\/:*?\"<>|]"), "_")
                    val out = java.io.File(dir, "${System.nanoTime()}_$name")
                    contentResolver.openInputStream(u)?.use { inp -> out.outputStream().use { inp.copyTo(it) } }
                    files.add(mapOf("path" to out.absolutePath, "name" to name, "mime" to type))
                } catch (_: Exception) {}
            }
            val data = mapOf<String, Any>("files" to files, "text" to text)
            main.post {
                if (channel != null) channel?.invokeMethod("share", data) else pendingShare = data
            }
        }.start()
    }

    // ------------------------------------------------------------ Health Connect: окно разрешений
    private val REQ_HEALTH = 7301
    private val healthContract by lazy { androidx.health.connect.client.PermissionController.createRequestPermissionResultContract() }
    private var pendingHealth: MethodChannel.Result? = null

    override fun onActivityResult(requestCode: Int, resultCode: Int, data: Intent?) {
        super.onActivityResult(requestCode, resultCode, data)
        if (requestCode != REQ_HEALTH) return
        val got = try { healthContract.parseResult(resultCode, data) } catch (_: Exception) { emptySet<String>() }
        pendingHealth?.success(got.isNotEmpty())
        pendingHealth = null
        if (got.isNotEmpty()) HealthSync.maybe(this)
    }

    private fun openHealthSettings() {
        val pkg = Uri.parse("package:$packageName")
        tryStart(Intent("android.health.connect.action.MANAGE_HEALTH_PERMISSIONS").putExtra(Intent.EXTRA_PACKAGE_NAME, packageName),
            Intent("androidx.health.ACTION_HEALTH_CONNECT_SETTINGS"),
            Intent(Settings.ACTION_APPLICATION_DETAILS_SETTINGS, pkg))
    }

    private fun openHealthStore() {
        tryStart(Intent(Intent.ACTION_VIEW, Uri.parse("market://details?id=com.google.android.apps.healthdata")),
            Intent(Intent.ACTION_VIEW, Uri.parse("https://play.google.com/store/apps/details?id=com.google.android.apps.healthdata")))
    }

    private fun fireWake() {
        main.postDelayed({ channel?.invokeMethod("wake", null) }, 250)
    }

    override fun configureFlutterEngine(flutterEngine: FlutterEngine) {
        super.configureFlutterEngine(flutterEngine)
        val live = LiveAudio(applicationContext)          // живой разговор (Gemini Live): микрофон и динамик
        liveAudio = live
        EventChannel(flutterEngine.dartExecutor.binaryMessenger, "jarvis/live_mic").setStreamHandler(live)
        val ch = MethodChannel(flutterEngine.dartExecutor.binaryMessenger, "jarvis/native")
        channel = ch
        val mine: () -> Unit = { fireWake() }
        myWake = mine
        onWake = mine
        ch.setMethodCallHandler { call, result ->
            when (call.method) {
                "consumeWake" -> { result.success(pendingWake); pendingWake = false }
                "live.start" -> { WakeService.instance?.pause(1800); result.success(live.start()) }
                "live.play" -> { call.argument<ByteArray>("pcm")?.let { live.play(it) }; result.success(true) }
                "live.flush" -> { live.flush(); result.success(true) }
                "live.pending" -> result.success(live.pendingMs())
                "live.stop" -> { live.stop(); WakeService.instance?.resume(); result.success(true) }
                "consumeShare" -> { result.success(pendingShare); pendingShare = null }
                "consumeCall" -> { result.success(pendingCall); pendingCall = null }
                "consumeThread" -> { result.success(pendingThread); pendingThread = null }
                "agent.watch" -> { AgentWatch.check(this, true); result.success(true) }
                "share.file" -> result.success(shareFile(call.argument<String>("path") ?: ""))
                "share.text" -> result.success(chooser(Intent(Intent.ACTION_SEND).setType("text/plain")
                    .putExtra(Intent.EXTRA_TEXT, call.argument<String>("text") ?: "")))
                "calls.watch" -> { CallDigest.watch(this); result.success(true) }
                "calls.latest" -> {
                    val since = (call.argument<Number>("since") ?: 0).toLong()
                    val uri = call.argument<String>("uri")
                    Thread {
                        val found: Map<String, Any>? = if (uri != null) mapOf("uri" to uri, "name" to "звонок.m4a") else CallDigest.latest(this, since)
                        var out: Map<String, Any>? = null
                        if (found != null) {
                            var name = found["name"].toString()
                            if (uri != null) try {
                                contentResolver.query(android.net.Uri.parse(uri), arrayOf(android.provider.OpenableColumns.DISPLAY_NAME), null, null, null)?.use { c ->
                                    if (c.moveToFirst() && !c.isNull(0)) name = c.getString(0)
                                }
                            } catch (_: Exception) {}
                            val path = CallDigest.copy(this, found["uri"].toString(), name)
                            if (path != null) out = found + mapOf("path" to path, "name" to name) + CallDigest.lastCaller(this)
                        }
                        val res: Map<String, Any> = out ?: mapOf("error" to if (CallDigest.audioGranted(this)) "none" else "perm")
                        main.post { result.success(res) }
                    }.start()
                }
                "a11y.status" -> result.success(JarvisA11y.instance != null)
                "a11y.open" -> {
                    try { startActivity(Intent(android.provider.Settings.ACTION_ACCESSIBILITY_SETTINGS).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)) } catch (_: Exception) {}
                    result.success(true)
                }
                "wake.start" -> { WakeService.start(this); result.success(true) }
                "wake.stop" -> { WakeService.stop(this); result.success(true) }
                "wake.pause" -> { WakeService.instance?.pause(call.argument<Int>("seconds") ?: 90); result.success(true) }
                // перебить голосом: слушаем, пока Джарвис думает и говорит
                "barge.start" -> {
                    barge?.stop()
                    val b = Barge(applicationContext, (call.argument<Number>("silence") ?: 3000).toLong(), call.argument<Boolean>("strict") ?: false) { what, d ->
                        channel?.invokeMethod("barge", d + mapOf("what" to what))
                    }
                    barge = b.takeIf { it.start() }
                    result.success(barge != null)
                }
                "barge.say" -> { barge?.say(call.argument<String>("text") ?: ""); result.success(true) }
                "barge.clean" -> { val t = call.argument<String>("text") ?: ""; result.success(barge?.clean(t) ?: t) }
                "barge.stop" -> { barge?.stop(); barge = null; result.success(true) }
                "music" -> result.success((getSystemService(AUDIO_SERVICE) as android.media.AudioManager).isMusicActive)
                "record.stop" -> { PhoneActions.stopRecording = true; result.success(true) }
                "wake.resume" -> { WakeService.instance?.resume(); result.success(true) }
                "wake.status" -> result.success(mapOf(
                    "running" to WakeService.running, "paused" to WakeService.paused, "state" to WakeService.state,
                    "progress" to WakeService.progress, "model" to WakeService.modelReady(this)))
                "phone" -> {
                    val action = call.argument<String>("action") ?: ""
                    val args = call.argument<List<String>>("args") ?: emptyList()
                    Thread {
                        val r = PhoneActions(applicationContext).run(action, args)
                        main.post { result.success(mapOf("ok" to r.ok, "text" to r.text, "result" to r.result)) }
                    }.start()
                }
                "record" -> Thread {
                    val path = try { PhoneActions(applicationContext).recordVoice(call.argument<Int>("max") ?: 180) }
                               catch (e: Exception) { null }
                    main.post { result.success(path) }
                }.start()
                "wake.reconsider" -> { WakeService.instance?.reconsider(); result.success(true) }
                "contacts" -> Thread {
                    val list = try { contacts() } catch (e: Exception) { emptyList() }
                    main.post { result.success(list) }
                }.start()
                "creds" -> {
                    VoiceSession.saveCreds(this, call.argument<String>("base") ?: "", call.argument<String>("token") ?: "")
                    result.success(true)
                }
                "carProbe" -> Thread {
                    val text = try { CarProbe(applicationContext).report() } catch (e: Exception) { "Ошибка диагностики: $e" }
                    main.post { result.success(text) }
                }.start()
                "circle" -> { moveTaskToBack(true); result.success(Circle.start(applicationContext, 800)) }
                "special" -> result.success(special())
                "unlock" -> unlock(call.argument<String>("title") ?: "Джарвис", result)
                "bankFlush" -> { NotifListener.flush(applicationContext); result.success(true) }
                "open" -> { openSettings(call.argument<String>("what") ?: ""); result.success(true) }
                // ---- здоровье и сон (Health Connect)
                "health.status" -> Thread {
                    val st = try { HealthSync.status(this) } catch (_: Exception) { "none" }
                    val got = HealthSync.granted(this).map { it.substringAfterLast('.') }
                    main.post { result.success(mapOf("status" to st, "granted" to got, "last" to HealthSync.lastResult)) }
                }.start()
                "health.request" -> {
                    if (HealthSync.status(this) != "ok") { openHealthStore(); result.success(false) }
                    else try {
                        pendingHealth?.success(false)
                        pendingHealth = result
                        startActivityForResult(healthContract.createIntent(this, HealthSync.PERMS), REQ_HEALTH)
                    } catch (e: Exception) { pendingHealth = null; result.success(false) }
                }
                "health.sync" -> {
                    val force = call.argument<Boolean>("force") ?: false
                    Thread {
                        val text = try { HealthSync.sync(applicationContext, force) } catch (e: Exception) { "ошибка: ${e.message}" }
                        main.post { result.success(text) }
                    }.start()
                }
                "health.open" -> { openHealthSettings(); result.success(true) }
                else -> result.notImplemented()
            }
        }
        if (pendingWake) { pendingWake = false; fireWake() }
    }

    /** Системное «Поделиться»: Телеграм, почта, диск — получателя выбирает пользователь. */
    private fun chooser(i: Intent): Boolean = try {
        startActivity(Intent.createChooser(i, null))
        true
    } catch (_: Exception) { false }

    private fun shareFile(path: String): Boolean {
        val f = java.io.File(path)
        val home = java.io.File(applicationInfo.dataDir).canonicalPath + java.io.File.separator
        if (!f.isFile || !f.canonicalPath.startsWith(home)) return false        // отдаём только своё, скачанное с компьютера
        return try {
            val uri = androidx.core.content.FileProvider.getUriForFile(this, "$packageName.fileProvider.com.crazecoder.openfile", f)
            val mime = android.webkit.MimeTypeMap.getSingleton().getMimeTypeFromExtension(f.extension.lowercase())
            chooser(Intent(Intent.ACTION_SEND).setType(mime ?: "application/octet-stream")
                .putExtra(Intent.EXTRA_STREAM, uri)
                .addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION)
                .apply { clipData = android.content.ClipData.newRawUri(f.name, uri) })
        } catch (_: Exception) { false }
    }

    /** Контакты для Джарвиса на компьютере: имя и номера (чтобы «позвони…» работало и с ПК). */
    private fun contacts(): List<Map<String, String>> {
        if (checkSelfPermission(android.Manifest.permission.READ_CONTACTS) != android.content.pm.PackageManager.PERMISSION_GRANTED) return emptyList()
        val out = mutableListOf<Map<String, String>>()
        val seen = HashSet<String>()
        contentResolver.query(android.provider.ContactsContract.CommonDataKinds.Phone.CONTENT_URI,
            arrayOf(android.provider.ContactsContract.CommonDataKinds.Phone.DISPLAY_NAME,
                android.provider.ContactsContract.CommonDataKinds.Phone.NUMBER), null, null, null)?.use { c ->
            while (c.moveToNext()) {
                val name = c.getString(0) ?: continue
                val num = (c.getString(1) ?: continue).filter { it.isDigit() || it == '+' }
                if (num.length < 5 || !seen.add("$name|$num")) continue
                out.add(mapOf("n" to name, "p" to num))
            }
        }
        return out
    }

    /**
     * Проверка владельца: отпечаток, лицо или код телефона (системное окно Android).
     * Ответ: "ok" — подтверждено; "none" — на телефоне нет блокировки экрана, проверять нечем;
     * "cancel" — отменили или не узнали; "error" — окно не открылось.
     */
    private fun unlock(title: String, result: MethodChannel.Result) {
        val km = getSystemService(android.app.KeyguardManager::class.java)
        if (Build.VERSION.SDK_INT < 28 || km == null || !km.isDeviceSecure) {
            result.success("none")
            return
        }
        var answered = false
        fun done(v: String) {
            if (!answered) {
                answered = true
                result.success(v)
            }
        }
        try {
            val b = android.hardware.biometrics.BiometricPrompt.Builder(this).setTitle(title)
            if (Build.VERSION.SDK_INT >= 30) {
                b.setAllowedAuthenticators(
                    android.hardware.biometrics.BiometricManager.Authenticators.BIOMETRIC_WEAK or
                        android.hardware.biometrics.BiometricManager.Authenticators.DEVICE_CREDENTIAL)
            } else if (Build.VERSION.SDK_INT == 29) {
                @Suppress("DEPRECATION")
                b.setDeviceCredentialAllowed(true)
            } else {
                b.setNegativeButton("Отмена", mainExecutor) { _, _ -> done("cancel") }
            }
            b.build().authenticate(android.os.CancellationSignal(), mainExecutor,
                object : android.hardware.biometrics.BiometricPrompt.AuthenticationCallback() {
                    override fun onAuthenticationSucceeded(r: android.hardware.biometrics.BiometricPrompt.AuthenticationResult?) {
                        done("ok")
                    }

                    override fun onAuthenticationError(code: Int, msg: CharSequence?) {
                        done("cancel")
                    }
                })
        } catch (e: Exception) {
            done("error")
        }
    }

    /** Особые разрешения, которые даются не окошком, а в настройках. */
    private fun special(): Map<String, Boolean> {
        val pm = getSystemService(PowerManager::class.java)
        val nm = getSystemService(NotificationManager::class.java)
        val listeners = Settings.Secure.getString(contentResolver, "enabled_notification_listeners") ?: ""
        val assistant = if (Build.VERSION.SDK_INT >= 29) getSystemService(RoleManager::class.java).isRoleHeld(RoleManager.ROLE_ASSISTANT)
                        else false
        return mapOf(
            "overlay" to (Build.VERSION.SDK_INT < 23 || Settings.canDrawOverlays(this)),
            "battery" to pm.isIgnoringBatteryOptimizations(packageName),
            "notif_listener" to listeners.contains(packageName),
            "dnd" to nm.isNotificationPolicyAccessGranted,
            "write_settings" to Settings.System.canWrite(this),
            "assistant" to assistant,
        )
    }

    private fun tryStart(vararg intents: Intent): Boolean {
        for (i in intents) {
            try { startActivity(i.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)); return true } catch (_: Exception) {}
        }
        return false
    }

    private fun openSettings(what: String) {
        val pkg = Uri.parse("package:$packageName")
        val details = Intent(Settings.ACTION_APPLICATION_DETAILS_SETTINGS, pkg)
        when (what) {
            "overlay" -> tryStart(Intent(Settings.ACTION_MANAGE_OVERLAY_PERMISSION, pkg), details)
            "battery" -> tryStart(Intent(Settings.ACTION_REQUEST_IGNORE_BATTERY_OPTIMIZATIONS, pkg), details)
            "notif_listener" -> tryStart(Intent(Settings.ACTION_NOTIFICATION_LISTENER_SETTINGS), details)
            "dnd" -> tryStart(Intent(Settings.ACTION_NOTIFICATION_POLICY_ACCESS_SETTINGS), details)
            "write_settings" -> tryStart(Intent(Settings.ACTION_MANAGE_WRITE_SETTINGS, pkg), details)
            "assistant" -> tryStart(Intent(Settings.ACTION_VOICE_INPUT_SETTINGS), Intent(Settings.ACTION_MANAGE_DEFAULT_APPS_SETTINGS), details)
            // vivo / iQOO: автозапуск и работа в фоне (у разных версий OriginOS — разные экраны)
            "autostart" -> tryStart(
                Intent().setComponent(ComponentName("com.vivo.permissionmanager", "com.vivo.permissionmanager.activity.BgStartUpManagerActivity")),
                Intent().setComponent(ComponentName("com.iqoo.secure", "com.iqoo.secure.ui.phoneoptimize.BgStartUpManager")),
                Intent().setComponent(ComponentName("com.iqoo.secure", "com.iqoo.secure.ui.phoneoptimize.AddWhiteListActivity")),
                details)
            "bg_power" -> tryStart(
                Intent().setComponent(ComponentName("com.vivo.abe", "com.vivo.applicationbehaviorengine.ui.ExcessivePowerManagerActivity")),
                Intent().setComponent(ComponentName("com.iqoo.powersaving", "com.iqoo.powersaving.PowerSavingManagerActivity")),
                details)
            else -> tryStart(details)
        }
    }

    override fun onDestroy() {
        if (onWake === myWake) onWake = null   // не отбираем слово у нового окна, если это закрывается старое
        channel = null
        liveAudio?.stop()
        barge?.stop()
        super.onDestroy()
    }
}
