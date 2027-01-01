package ru.ortoart.jarvis_app

import android.app.Notification
import android.app.NotificationChannel
import android.app.NotificationManager
import android.app.PendingIntent
import android.app.Service
import android.content.BroadcastReceiver
import android.content.Context
import android.content.Intent
import android.content.IntentFilter
import android.media.AudioDeviceCallback
import android.media.AudioDeviceInfo
import android.media.AudioManager
import android.os.BatteryManager
import android.os.PowerManager
import android.content.pm.ServiceInfo
import android.os.Build
import android.os.Handler
import android.os.IBinder
import android.os.Looper
import android.provider.Settings
import android.speech.tts.TextToSpeech
import android.media.ToneGenerator
import java.util.Locale
import android.telecom.TelecomManager
import android.telephony.TelephonyManager
import androidx.car.app.connection.CarConnection
import androidx.lifecycle.Observer
import org.vosk.Model
import java.io.File
import java.io.FileOutputStream
import java.net.HttpURLConnection
import java.net.URL
import java.util.zip.ZipInputStream

/**
 * Слушает слово «Джарвис» прямо на телефоне, без интернета (Vosk, маленькая русская модель ~45 МБ,
 * скачивается один раз). Услышал — открывает Джарвиса и включает микрофон для команды.
 * Пока звонит телефон, понимает «Джарвис, ответь» и «Джарвис, сбрось».
 */
class WakeService : Service() {

    companion object {
        const val CHANNEL = "jarvis_wake"
        const val NOTIF_ID = 4711
        const val MODEL_URL = "https://alphacephei.com/vosk/models/vosk-model-small-ru-0.22.zip"
        private val ANSWER = Regex("ответ|прими|возьми|подними")
        private val REJECT = Regex("сбрось|отклони|не\\s+бер|положи")

        @Volatile var running = false
        @Volatile var paused = false
        @Volatile var state = "выключено"
        @Volatile var progress = 0
        var instance: WakeService? = null

        /** Распознавание Vosk — общее для слова «Джарвис» и для микрофона машины (загружается один раз). */
        @Volatile private var shared: Model? = null
        fun model(ctx: Context): Model? {
            shared?.let { return it }
            if (!modelReady(ctx)) return null
            synchronized(this) {
                if (shared == null) shared = try { Model(modelDir(ctx).absolutePath) } catch (_: Exception) { null }
                return shared
            }
        }

        /** Телефон подключён к Android Auto. */
        @Volatile var inCar = false

        fun modelDir(ctx: Context) = File(ctx.filesDir, "vosk-ru")
        fun modelReady(ctx: Context) = File(modelDir(ctx), ".ok").exists()

        fun start(ctx: Context) {
            val i = Intent(ctx, WakeService::class.java)
            if (Build.VERSION.SDK_INT >= 26) ctx.startForegroundService(i) else ctx.startService(i)
        }

        fun stop(ctx: Context) {
            ctx.stopService(Intent(ctx, WakeService::class.java))
        }
    }

    private val main = Handler(Looper.getMainLooper())
    private var model: Model? = null
    private var mic: WordMic? = null
    private val autoResume = Runnable { resume() }
    @Volatile private var listening = false

    // ------------------------------------------------------------ экономия батареи: когда слушать
    /** always — всегда; screen — пока включён экран; charging — на зарядке; car — подключён Bluetooth-звук (машина, наушники). */
    private fun mode(): String = getSharedPreferences("FlutterSharedPreferences", Context.MODE_PRIVATE)
        .getString("flutter.wake_mode", "screen") ?: "screen"

    private fun charging(): Boolean {
        val bm = getSystemService(Context.BATTERY_SERVICE) as BatteryManager
        return bm.isCharging
    }

    private fun lowBattery(): Boolean {
        val bm = getSystemService(Context.BATTERY_SERVICE) as BatteryManager
        return !bm.isCharging && bm.getIntProperty(BatteryManager.BATTERY_PROPERTY_CAPACITY) in 1..14
    }

    private fun btAudio(): Boolean {
        val am = getSystemService(Context.AUDIO_SERVICE) as AudioManager
        return am.getDevices(AudioManager.GET_DEVICES_OUTPUTS).any {
            it.type == AudioDeviceInfo.TYPE_BLUETOOTH_A2DP || it.type == AudioDeviceInfo.TYPE_BLUETOOTH_SCO ||
                (android.os.Build.VERSION.SDK_INT >= 31 && it.type == AudioDeviceInfo.TYPE_BLE_HEADSET)
        }
    }

    private fun shouldListen(): String? {
        if (inCar) return null                          // в машине (Android Auto) — слушаем всегда, там есть зарядка
        if (lowBattery()) return "Пауза: заряд меньше 15%"
        return when (mode()) {
            "always" -> null
            "charging" -> if (charging()) null else "Жду зарядку — тогда слушаю «Джарвис»"
            "car" -> if (btAudio()) null else "Жду Bluetooth (машина, наушники)"
            else -> if (getSystemService(PowerManager::class.java).isInteractive) null else "Экран выключен — не слушаю (экономия)"
        }
    }

    /** Пересчитать: слушать или ждать (экран, зарядка, Bluetooth, батарея изменились). */
    fun reconsider() {
        main.post {
            if (paused || model == null) return@post
            val why = shouldListen()
            if (why == null) { if (!listening) listen() } else { stopListening(); setText(why) }
        }
    }

    private val events = object : BroadcastReceiver() {
        override fun onReceive(c: Context?, i: Intent?) {
            reconsider()
            // экран включили — заодно отправить на ПК свежие сон/шаги/пульс (не чаще раза в 20 минут)
            if (i?.action == Intent.ACTION_SCREEN_ON) {
                try { HealthSync.maybe(this@WakeService) } catch (_: Throwable) {}
                try { AgentWatch.check(this@WakeService, false) } catch (_: Throwable) {}   // агент работает — покажем этапы в шторке
            }
        }
    }
    private val devices = object : AudioDeviceCallback() {
        override fun onAudioDevicesAdded(added: Array<out AudioDeviceInfo>?) { reconsider() }
        override fun onAudioDevicesRemoved(removed: Array<out AudioDeviceInfo>?) { reconsider() }
    }

    private fun stopListening() {
        listening = false
        mic?.stop()
        mic = null
    }

    private var carConn: CarConnection? = null
    private val carObserver = Observer<Int> { t ->
        val was = inCar
        inCar = t == CarConnection.CONNECTION_TYPE_PROJECTION
        if (inCar != was) reconsider()
    }

    override fun onBind(intent: Intent?): IBinder? = null

    override fun onCreate() {
        super.onCreate()
        instance = this
        running = true
        CallDigest.watch(this)                // разбор звонка после разговора
        startInForeground("Готовлюсь…")
        val f = IntentFilter().apply {
            addAction(Intent.ACTION_SCREEN_ON); addAction(Intent.ACTION_SCREEN_OFF)
            addAction(Intent.ACTION_POWER_CONNECTED); addAction(Intent.ACTION_POWER_DISCONNECTED)
            addAction(Intent.ACTION_BATTERY_LOW); addAction(Intent.ACTION_BATTERY_OKAY)
            addAction("ru.ortoart.jarvis_app.RECONSIDER")
        }
        if (Build.VERSION.SDK_INT >= 33) registerReceiver(events, f, Context.RECEIVER_NOT_EXPORTED) else registerReceiver(events, f)
        (getSystemService(Context.AUDIO_SERVICE) as AudioManager).registerAudioDeviceCallback(devices, main)
        try {
            carConn = CarConnection(this).also { it.type.observeForever(carObserver) }
        } catch (_: Exception) {}
        Thread { prepare() }.start()
    }

    override fun onStartCommand(intent: Intent?, flags: Int, startId: Int): Int = START_STICKY

    override fun onDestroy() {
        running = false
        state = "выключено"
        instance = null
        main.removeCallbacks(autoResume)
        try { unregisterReceiver(events) } catch (_: Exception) {}
        try { (getSystemService(Context.AUDIO_SERVICE) as AudioManager).unregisterAudioDeviceCallback(devices) } catch (_: Exception) {}
        stopListening()
        try { offTts?.shutdown() } catch (_: Exception) {}
        try { carConn?.type?.removeObserver(carObserver) } catch (_: Exception) {}
        inCar = false
        model = null
        super.onDestroy()
    }

    // ------------------------------------------------------------ уведомление (обязательно для фоновой службы)
    private fun notification(text: String): Notification {
        val nm = getSystemService(NotificationManager::class.java)
        if (Build.VERSION.SDK_INT >= 26 && nm.getNotificationChannel(CHANNEL) == null) {
            nm.createNotificationChannel(
                NotificationChannel(CHANNEL, "Слушаю «Джарвис»", NotificationManager.IMPORTANCE_LOW).apply {
                    setShowBadge(false)
                })
        }
        val open = PendingIntent.getActivity(
            this, 1, Intent(this, MainActivity::class.java).putExtra("wake", true)
                .addFlags(Intent.FLAG_ACTIVITY_NEW_TASK or Intent.FLAG_ACTIVITY_SINGLE_TOP),
            PendingIntent.FLAG_UPDATE_CURRENT or PendingIntent.FLAG_IMMUTABLE)
        val b = if (Build.VERSION.SDK_INT >= 26) Notification.Builder(this, CHANNEL) else Notification.Builder(this)
        return b.setSmallIcon(R.drawable.ic_tile)
            .setContentTitle("Джарвис")
            .setContentText(text)
            .setContentIntent(open)
            .setOngoing(true)
            .build()
    }

    private fun startInForeground(text: String) {
        val n = notification(text)
        if (Build.VERSION.SDK_INT >= 30) {
            startForeground(NOTIF_ID, n, ServiceInfo.FOREGROUND_SERVICE_TYPE_MICROPHONE)
        } else {
            startForeground(NOTIF_ID, n)
        }
    }

    private fun setText(text: String) {
        state = text
        try {
            getSystemService(NotificationManager::class.java).notify(NOTIF_ID, notification(text))
        } catch (_: Exception) {}
    }

    // ------------------------------------------------------------ модель
    private fun prepare() {
        try {
            if (!modelReady(this)) download()
            model = WakeService.model(this) ?: throw IllegalStateException("модель не загрузилась")
            main.post { listen() }
        } catch (e: Exception) {
            setText("Не получилось подготовить распознавание: ${e.message}")
        }
    }

    private fun download() {
        setText("Скачиваю распознавание речи (45 МБ)…")
        val dir = modelDir(this)
        dir.deleteRecursively()
        dir.mkdirs()
        val conn = URL(MODEL_URL).openConnection() as HttpURLConnection
        conn.connectTimeout = 20000
        conn.readTimeout = 60000
        val total = conn.contentLengthLong.takeIf { it > 0 } ?: 46_000_000L
        var read = 0L
        val counting = object : java.io.FilterInputStream(conn.inputStream) {
            override fun read(b: ByteArray, off: Int, len: Int): Int {
                val n = super.read(b, off, len)
                if (n > 0) {
                    read += n
                    val p = (read * 100 / total).toInt()
                    if (p != progress) { progress = p; if (p % 5 == 0) setText("Скачиваю распознавание речи: $p%") }
                }
                return n
            }
        }
        ZipInputStream(counting).use { zip ->
            var e = zip.nextEntry
            while (e != null) {
                val rel = e.name.substringAfter('/', "")          // убираем верхнюю папку архива
                if (rel.isNotEmpty()) {
                    val f = File(dir, rel)
                    if (!f.canonicalPath.startsWith(dir.canonicalPath)) throw SecurityException("плохой архив")
                    if (e.isDirectory) f.mkdirs() else {
                        f.parentFile?.mkdirs()
                        FileOutputStream(f).use { out -> zip.copyTo(out) }
                    }
                }
                e = zip.nextEntry
            }
        }
        File(dir, ".ok").writeText("vosk-model-small-ru-0.22")
        progress = 100
    }

    // ------------------------------------------------------------ слушаем
    private fun listen() {
        if (!running || paused) return
        val m = model ?: return
        shouldListen()?.let { stopListening(); setText(it); return }
        try {
            mic?.stop()
            asked = ""; last = ""; ended = ""; named = false       // прошлая фраза могла оборваться на полуслове
            var w: WordMic? = null
            w = WordMic(m, false, { t, final -> main.post { if (!paused && mic === w) heard(t, final) } },
                onName = { w?.let { sound(it, NameNet.SURE) } }, onFail = {
                main.post {
                    if (mic === w) {
                        setText("Ошибка микрофона — перезапускаю")
                        main.postDelayed({ if (mic === w) listen() }, 3000)
                    }
                }
            })
            mic = w
            w.start()
            listening = true
            setText("Слушаю «Джарвис»")
        } catch (e: Exception) {
            mic = null
            setText("Микрофон занят — попробую снова")
            main.postDelayed({ listen() }, 5000)
        }
    }

    fun pause(seconds: Int = 90) {
        paused = true
        main.removeCallbacks(autoResume)
        stopListening()
        setText("Пауза — разговор")
        main.postDelayed(autoResume, seconds * 1000L)   // если приложение забудет — продолжим сами
    }

    fun resume() {
        main.removeCallbacks(autoResume)
        if (!paused) return
        paused = false
        main.postDelayed({ listen() }, 400)
    }

    private var asked = ""          // слово, которое уже проверили по звуку в этой фразе
    private var last = ""
    private var ended = ""          // прошлая законченная фраза: проверка звука иногда отвечает уже после неё
    private var named = false       // имя узнали по звуку: в тексте фразы на его месте другое слово

    private fun sound(m: WordMic, need: Double) = NameNet.check(this, m.last(3000)) { p ->
        if (p >= need) main.post {
            if (paused || !running || mic !== m) return@post
            if (last.isEmpty()) check("джарвис " + ended.substringAfter(' ', ""), true)
            else { named = true; heard(last, false) }
        }
    }

    /** Имя узнаём по словам, а расслышанное с ошибкой («чарвис», «гордость») — по звуку. */
    private fun heard(text: String, final: Boolean) {
        var t = text.lowercase().replace('ё', 'е').trim()
        last = if (final) "" else t
        if (final) ended = t
        if (!Talk.WAKE.containsMatchIn(t)) {
            if (named) t = "джарвис " + t.substringAfter(' ', "")
            else Talk.split(t).take(3).firstOrNull { Talk.near(it.w) && it.w != asked }?.let { x ->
                asked = x.w
                mic?.let { sound(it, 0.5) }
            }
        }
        if (final) { asked = ""; named = false }
        check(t, final)
    }

    private fun check(text: String, final: Boolean) {
        val t = text.lowercase().replace('ё', 'е').trim()
        if (t.isEmpty()) return
        val ringing = try {
            (getSystemService(Context.TELEPHONY_SERVICE) as TelephonyManager).callState == TelephonyManager.CALL_STATE_RINGING
        } catch (_: Exception) { false }
        if (ringing && Talk.WAKE.containsMatchIn(t)) {
            if (ANSWER.containsMatchIn(t)) { phone { it.acceptRingingCall() }; return }
            if (REJECT.containsMatchIn(t)) { phone { if (Build.VERSION.SDK_INT >= 28) it.endCall() }; return }
            if (!final) return                          // ждём конец фразы — вдруг дальше «ответь»
        }
        val now = System.currentTimeMillis()
        if (awaitCmd > 0 && final) {                     // без интернета: сказали «Джарвис», ждём команду отдельной фразой
            val wait = awaitCmd; awaitCmd = 0
            if (now < wait) { runOffline(t.replace(Talk.WAKE, " ").trim()); return }
        }
        if (Talk.WAKE.containsMatchIn(t)) {
            if (CarJarvis.active()) { wake(); return }                // в машине — слушает микрофон машины
            if (!Net.online(this)) { if (final) offline(t); return }   // без сети — команду понимает сам телефон
            wake()
        }
    }

    // ------------------------------------------------------------ без интернета
    @Volatile private var awaitCmd = 0L
    private var offTts: TextToSpeech? = null

    /** «Джарвис, позвони маме» без интернета: Vosk уже распознал всю фразу — выполняем на телефоне. */
    private fun offline(t: String) {
        val now = System.currentTimeMillis()
        if (paused || VoiceSession.active != null || now - lastWake < 4000) return
        lastWake = now
        val m = Talk.WAKE.find(t) ?: return
        val rest = t.substring(m.range.last + 1).trim()
        if (rest.length < 3) {
            awaitCmd = now + 8000
            setText("Нет интернета — слушаю команду")
            try { ToneGenerator(AudioManager.STREAM_NOTIFICATION, 70).startTone(ToneGenerator.TONE_PROP_BEEP, 150) } catch (_: Exception) {}
            return
        }
        runOffline(rest)
    }

    private fun runOffline(cmd: String) {
        if (cmd.isBlank()) return
        pause(40)                                       // не слушаем сами себя, пока говорим
        setText("Без интернета: «$cmd»")
        Thread {
            val done: String? = try { LocalCommands.run(this, cmd, offline = true) } catch (_: Exception) { null }
            val answer = done ?: LocalCommands.OFFLINE_HELP
            main.post { speakOffline(answer) { resume() } }
        }.start()
    }

    private fun speakOffline(text: String, then: () -> Unit) {
        try { offTts?.shutdown() } catch (_: Exception) {}
        var t: TextToSpeech? = null
        val guard = Runnable { then() }
        main.postDelayed(guard, 20000)                  // голос не ответил — всё равно продолжаем слушать
        val end = { main.removeCallbacks(guard); main.post { then() } }
        t = TextToSpeech(this) { st ->
            if (st != TextToSpeech.SUCCESS) { end(); return@TextToSpeech }
            t?.language = Locale("ru", "RU")
            t?.setOnUtteranceProgressListener(object : android.speech.tts.UtteranceProgressListener() {
                override fun onStart(id: String?) {}
                override fun onDone(id: String?) { end() }
                @Deprecated("") override fun onError(id: String?) { end() }
            })
            t?.speak(text, TextToSpeech.QUEUE_FLUSH, null, "offline")
        }
        offTts = t
    }

    @Suppress("DEPRECATION")
    private fun phone(block: (TelecomManager) -> Unit) {
        try { block(getSystemService(Context.TELECOM_SERVICE) as TelecomManager) } catch (_: Exception) {}
        stopListening()
        main.postDelayed({ listen() }, 1500)
    }

    private fun overlayMode(): Boolean = getSharedPreferences("FlutterSharedPreferences", Context.MODE_PRIVATE)
        .getBoolean("flutter.orb_overlay", true)

    @Volatile private var lastWake = 0L

    private fun wake() {
        // слово «Джарвис» распознаётся и на середине фразы, и в её конце — срабатываем только один раз
        val now = System.currentTimeMillis()
        if (paused || VoiceSession.active != null || now - lastWake < 4000) return
        lastWake = now
        pause()
        CarJarvis.screen?.let { sc ->
            if (CarJarvis.active()) { main.post { sc.listen() }; return }
        }
        if (MainActivity.visible && MainActivity.onWake != null) {
            main.post { MainActivity.onWake?.invoke() }
            return
        }
        // шар поверх экрана — без открытия приложения
        if (overlayMode() && (Build.VERSION.SDK_INT < 23 || Settings.canDrawOverlays(this))) {
            main.post {
                try { VoiceSession(this) { resume() }.start() } catch (_: Exception) { resume() }
            }
            return
        }
        val i = Intent(this, MainActivity::class.java).putExtra("wake", true)
            .addFlags(Intent.FLAG_ACTIVITY_NEW_TASK or Intent.FLAG_ACTIVITY_SINGLE_TOP or Intent.FLAG_ACTIVITY_REORDER_TO_FRONT)
        try {
            if (Build.VERSION.SDK_INT < 29 || Settings.canDrawOverlays(this)) {
                startActivity(i)
                return
            }
        } catch (_: Exception) {}
        // без разрешения «поверх других окон» Android не даёт открыть экран из фона — шлём срочное уведомление
        val nm = getSystemService(NotificationManager::class.java)
        if (Build.VERSION.SDK_INT >= 26 && nm.getNotificationChannel("jarvis_wake_hi") == null) {
            nm.createNotificationChannel(NotificationChannel("jarvis_wake_hi", "Джарвис услышал", NotificationManager.IMPORTANCE_HIGH))
        }
        val pi = PendingIntent.getActivity(this, 2, i, PendingIntent.FLAG_UPDATE_CURRENT or PendingIntent.FLAG_IMMUTABLE)
        val b = if (Build.VERSION.SDK_INT >= 26) Notification.Builder(this, "jarvis_wake_hi") else Notification.Builder(this)
        nm.notify(4712, b.setSmallIcon(R.drawable.ic_tile).setContentTitle("Джарвис слушает")
            .setContentText("Нажмите, чтобы сказать команду").setContentIntent(pi).setFullScreenIntent(pi, true)
            .setAutoCancel(true).build())
    }
}
