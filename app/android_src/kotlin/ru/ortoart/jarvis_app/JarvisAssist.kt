package ru.ortoart.jarvis_app

import android.app.Activity
import android.app.PendingIntent
import android.app.assist.AssistContent
import android.app.assist.AssistStructure
import android.content.ComponentName
import android.content.Context
import android.content.Intent
import android.graphics.Bitmap
import android.os.Build
import android.os.Bundle
import android.os.Handler
import android.os.Looper
import android.provider.Settings
import android.service.quicksettings.TileService
import android.service.voice.VoiceInteractionService
import android.service.voice.VoiceInteractionSession
import android.service.voice.VoiceInteractionSessionService
import android.speech.RecognitionListener
import android.speech.RecognitionService
import android.speech.SpeechRecognizer
import android.view.View
import android.view.WindowManager
import android.widget.FrameLayout
import android.widget.Toast
import org.json.JSONObject
import java.net.HttpURLConnection
import java.net.URL

/**
 * Джарвис как «цифровой помощник» Android (как Circle to Search у Samsung).
 * Долгое нажатие кнопки питания / жест → система отдаёт снимок экрана и текст с него → экран «Обвести».
 */
class JarvisVIS : VoiceInteractionService() {
    companion object {
        @Volatile var instance: JarvisVIS? = null
    }

    override fun onReady() { super.onReady(); instance = this }
    override fun onShutdown() { if (instance === this) instance = null; super.onShutdown() }

    fun circle() {
        showSession(Bundle().apply { putString("mode", "circle") },
            VoiceInteractionSession.SHOW_WITH_ASSIST or VoiceInteractionSession.SHOW_WITH_SCREENSHOT)
    }
}

class JarvisSessionService : VoiceInteractionSessionService() {
    override fun onNewSession(args: Bundle?): VoiceInteractionSession = JarvisSession(this)
}

class JarvisSession(ctx: Context) : VoiceInteractionSession(ctx) {
    private var ui: CircleUi? = null
    private val box by lazy { FrameLayout(context) }
    private var pendingShot: Bitmap? = null
    private var pendingStructure: AssistStructure? = null

    private fun fitWindow() {
        window?.window?.let {
            it.setLayout(WindowManager.LayoutParams.MATCH_PARENT, WindowManager.LayoutParams.MATCH_PARENT)
            @Suppress("DEPRECATION")
            it.setSoftInputMode(WindowManager.LayoutParams.SOFT_INPUT_ADJUST_RESIZE)
        }
    }

    override fun onCreateContentView(): View { fitWindow(); return box }

    override fun onShow(args: Bundle?, showFlags: Int) {
        super.onShow(args, showFlags)
        fitWindow()
        val mode = args?.getString("mode") ?: Circle.assistMode(context)
        if (mode == "voice") {                 // кнопка помощника → просто голос, как раньше
            hide()
            Handler(Looper.getMainLooper()).postDelayed({ Circle.voice(context) }, 150)
            return
        }
        val u = CircleUi(context, this)
        ui = u
        box.removeAllViews()
        box.addView(u.root, FrameLayout.LayoutParams(-1, -1))
        pendingShot?.let { u.setShot(it) }
        pendingStructure?.let { u.setStructure(it) }
        u.start()
    }

    @Deprecated("старый вариант — его вызывает и новый onHandleAssist(AssistState)")
    override fun onHandleAssist(data: Bundle?, structure: AssistStructure?, content: AssistContent?) {
        if (structure == null) return
        ui?.setStructure(structure) ?: run { pendingStructure = structure }
    }

    override fun onHandleScreenshot(screenshot: Bitmap?) {
        if (screenshot == null) { ui?.noShot(); return }
        val soft = try { if (Build.VERSION.SDK_INT >= 26 && screenshot.config == Bitmap.Config.HARDWARE) screenshot.copy(Bitmap.Config.ARGB_8888, false) else screenshot }
                   catch (_: Throwable) { screenshot }
        ui?.setShot(soft) ?: run { pendingShot = soft }
    }

    override fun onHide() {
        ui?.dispose(); ui = null
        super.onHide()
    }

    fun close() = hide()
}

/** Как позвать «Обвести» из шара, плитки, голосом или из приложения. */
object Circle {
    private val main = Handler(Looper.getMainLooper())

    fun assistMode(ctx: Context): String = ctx.getSharedPreferences("FlutterSharedPreferences", Context.MODE_PRIVATE)
        .getString("flutter.assist_mode", "circle") ?: "circle"

    fun start(ctx: Context, delayMs: Long = 0): Boolean {
        val vis = JarvisVIS.instance
        if (vis == null) {
            main.post {
                Toast.makeText(ctx, "Сначала назначьте Джарвиса цифровым помощником", Toast.LENGTH_LONG).show()
                try {
                    ctx.startActivity(Intent(Settings.ACTION_VOICE_INPUT_SETTINGS).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK))
                } catch (_: Exception) {}
            }
            return false
        }
        main.postDelayed({ try { vis.circle() } catch (_: Exception) {} }, delayMs)
        return true
    }

    /** Голосовой разговор шаром (как по слову «Джарвис»). */
    fun voice(ctx: Context) {
        if (VoiceSession.active != null) return
        val canOverlay = Build.VERSION.SDK_INT < 23 || Settings.canDrawOverlays(ctx)
        if (!canOverlay) {
            ctx.startActivity(Intent(ctx, MainActivity::class.java).putExtra("wake", true)
                .addFlags(Intent.FLAG_ACTIVITY_NEW_TASK or Intent.FLAG_ACTIVITY_SINGLE_TOP))
            return
        }
        WakeService.instance?.pause(120)
        try { VoiceSession(ctx.applicationContext) { WakeService.instance?.resume() }.start() }
        catch (_: Exception) { WakeService.instance?.resume() }
    }
}

/** Плитка «Обвести» в шторке: закрываем шторку прозрачным экраном и через полсекунды открываем «Обвести». */
class JarvisCircleTile : TileService() {
    override fun onClick() {
        val i = Intent(this, CircleTrampoline::class.java).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)
        if (Build.VERSION.SDK_INT >= 34) {
            startActivityAndCollapse(PendingIntent.getActivity(this, 5, i, PendingIntent.FLAG_IMMUTABLE or PendingIntent.FLAG_UPDATE_CURRENT))
        } else {
            @Suppress("DEPRECATION", "StartActivityAndCollapseDeprecated")
            startActivityAndCollapse(i)
        }
    }
}

class CircleTrampoline : Activity() {
    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        val app = applicationContext
        finish()
        Circle.start(app, 650)
    }
}

/** Какой распознаватель речи использовать на самом деле (не свой — иначе по кругу). */
object SpeechPick {
    fun component(ctx: Context): ComponentName? {
        val prefs = ctx.getSharedPreferences("jarvis_native", Context.MODE_PRIVATE)
        val cur = Settings.Secure.getString(ctx.contentResolver, "voice_recognition_service")
            ?.let { ComponentName.unflattenFromString(it) }
        if (cur != null && cur.packageName != ctx.packageName) {
            prefs.edit().putString("real_recognizer", cur.flattenToString()).apply()
            return cur
        }
        prefs.getString("real_recognizer", null)?.let { ComponentName.unflattenFromString(it) }?.let { return it }
        @Suppress("DEPRECATION")
        val list = ctx.packageManager.queryIntentServices(Intent(RecognitionService.SERVICE_INTERFACE), 0)
            .map { ComponentName(it.serviceInfo.packageName, it.serviceInfo.name) }
            .filter { it.packageName != ctx.packageName }
        val pref = listOf("com.google.android.googlequicksearchbox", "com.google.android.tts", "com.google.android.as")
        return pref.firstNotNullOfOrNull { p -> list.firstOrNull { it.packageName == p } } ?: list.firstOrNull()
    }

    fun create(ctx: Context): SpeechRecognizer =
        component(ctx)?.let { SpeechRecognizer.createSpeechRecognizer(ctx, it) } ?: SpeechRecognizer.createSpeechRecognizer(ctx)
}

/**
 * Android требует от помощника свой «распознаватель речи». Свой не делаем — передаём всё настоящему
 * (Google / vivo), чтобы голосовой ввод во всех приложениях работал как раньше.
 */
class JarvisRecognizer : RecognitionService() {
    private var sr: SpeechRecognizer? = null

    private inline fun safe(block: () -> Unit) { try { block() } catch (_: Exception) {} }

    override fun onStartListening(intent: Intent, cb: Callback) {
        safe { sr?.destroy() }
        val comp = SpeechPick.component(this)
        if (comp == null) { safe { cb.error(SpeechRecognizer.ERROR_CLIENT) }; return }
        val r = SpeechRecognizer.createSpeechRecognizer(this, comp)
        sr = r
        r.setRecognitionListener(object : RecognitionListener {
            override fun onReadyForSpeech(params: Bundle?) = safe { cb.readyForSpeech(params ?: Bundle()) }
            override fun onBeginningOfSpeech() = safe { cb.beginningOfSpeech() }
            override fun onRmsChanged(rmsdB: Float) = safe { cb.rmsChanged(rmsdB) }
            override fun onBufferReceived(buffer: ByteArray?) = safe { if (buffer != null) cb.bufferReceived(buffer) }
            override fun onEndOfSpeech() = safe { cb.endOfSpeech() }
            override fun onError(error: Int) = safe { cb.error(error) }
            override fun onResults(results: Bundle?) = safe { cb.results(results ?: Bundle()) }
            override fun onPartialResults(partialResults: Bundle?) = safe { cb.partialResults(partialResults ?: Bundle()) }
            override fun onEvent(eventType: Int, params: Bundle?) {}
        })
        r.startListening(intent)
    }

    override fun onStopListening(cb: Callback) = safe { sr?.stopListening() }
    override fun onCancel(cb: Callback) = safe { sr?.cancel() }
    override fun onDestroy() { safe { sr?.destroy() }; sr = null; super.onDestroy() }
}

/** Запросы к Джарвису на компьютере (через посредника) — для экрана «Обвести». */
object JarvisApi {
    fun call(ctx: Context, method: String, params: JSONObject, timeoutSec: Int): JSONObject {
        val (base, token) = VoiceSession.creds(ctx)
        if (base.isEmpty() || token.isEmpty()) throw IllegalStateException("телефон не привязан к Джарвису")
        val c = URL("$base/api/call").openConnection() as HttpURLConnection
        c.requestMethod = "POST"; c.doOutput = true
        c.connectTimeout = 15000; c.readTimeout = timeoutSec * 1000
        c.setRequestProperty("Content-Type", "application/json; charset=utf-8")
        c.setRequestProperty("Authorization", "Bearer $token")
        c.outputStream.use { it.write(JSONObject().put("method", method).put("params", params).toString().toByteArray()) }
        val body = (if (c.responseCode < 400) c.inputStream else c.errorStream).bufferedReader().readText()
        if (c.responseCode >= 400) throw IllegalStateException(friendly(body))
        val j = JSONObject(body)
        if (j.has("error") && !j.isNull("error")) throw IllegalStateException(friendly(j.optString("error")))
        return j.optJSONObject("result") ?: JSONObject()
    }

    private fun friendly(s: String): String = try { JSONObject(s).optString("error", s) } catch (_: Exception) { s }.take(300)

    fun upload(ctx: Context, name: String, bytes: ByteArray): String {
        val uid = java.util.UUID.randomUUID().toString().replace("-", "").take(16)
        val chunk = 45000
        val total = maxOf(1, (bytes.size + chunk - 1) / chunk)
        var id = ""
        for (seq in 0 until total) {
            val part = bytes.copyOfRange(seq * chunk, minOf(bytes.size, (seq + 1) * chunk))
            val r = call(ctx, "upload", JSONObject().put("id", uid).put("name", name).put("seq", seq)
                .put("total", total).put("data", android.util.Base64.encodeToString(part, android.util.Base64.NO_WRAP)), 60)
            if (r.has("id")) id = r.optString("id")
        }
        if (id.isEmpty()) throw IllegalStateException("картинка не загрузилась")
        return id
    }

    fun ask(ctx: Context, text: String, files: List<String> = emptyList()): String {
        val p = JSONObject().put("text", text)
        if (files.isNotEmpty()) p.put("files", org.json.JSONArray(files))
        return call(ctx, "ask", p, 240).optString("reply").trim()
    }
}
