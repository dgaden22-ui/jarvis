package ru.ortoart.jarvis_app

import android.content.Context
import android.content.Intent
import android.graphics.Bitmap
import android.graphics.Canvas
import android.graphics.Color
import android.graphics.Paint
import android.graphics.RadialGradient
import android.graphics.Shader
import android.media.AudioAttributes
import android.media.AudioFocusRequest
import android.media.AudioManager
import android.media.MediaPlayer
import android.net.Uri
import android.os.Handler
import android.os.Looper
import android.speech.tts.TextToSpeech
import android.util.Base64
import androidx.car.app.CarAppService
import androidx.car.app.CarContext
import androidx.car.app.Screen
import androidx.car.app.Session
import androidx.car.app.media.CarAudioRecord
import androidx.car.app.model.Action
import androidx.car.app.model.CarIcon
import androidx.car.app.model.GridItem
import androidx.car.app.model.GridTemplate
import androidx.car.app.model.ItemList
import androidx.car.app.model.Template
import androidx.car.app.validation.HostValidator
import androidx.core.graphics.drawable.IconCompat
import androidx.lifecycle.DefaultLifecycleObserver
import androidx.lifecycle.LifecycleOwner
import org.json.JSONArray
import org.json.JSONObject
import org.vosk.Model
import org.vosk.Recognizer
import java.io.ByteArrayOutputStream
import java.io.File
import java.net.HttpURLConnection
import java.net.URL
import java.util.Locale
import java.util.concurrent.CountDownLatch
import java.util.concurrent.TimeUnit

/**
 * Джарвис на экране Android Auto: шар (цвет — как на компьютере: ждёт / слушает / думает / говорит),
 * команда — с микрофона машины, ответ — голосом через динамики машины. Плюс кнопки «Домой», «На работу», «Сегодня».
 */
object CarJarvis {
    @Volatile var carContext: CarContext? = null
    @Volatile var screen: OrbScreen? = null
    private val main = Handler(Looper.getMainLooper())

    /** Телефон подключён к Android Auto и экран Джарвиса открыт в машине хотя бы раз за поездку. */
    fun active() = carContext != null && screen != null

    /** Маршрут — в навигатор на экране машины (тот, что выбран в Android Auto: 2ГИС, Яндекс…). */
    fun navigate(g: Pair<Double, Double>?, addr: String): Boolean {
        val cc = carContext ?: return false
        val uri = if (g != null) "geo:${g.first},${g.second}" else "geo:0,0?q=" + Uri.encode(addr)
        val go = { try { cc.startCarApp(Intent(CarContext.ACTION_NAVIGATE, Uri.parse(uri))); true } catch (_: Exception) { false } }
        if (Looper.myLooper() == Looper.getMainLooper()) return go()
        val done = CountDownLatch(1)
        var ok = false
        main.post { ok = go(); done.countDown() }
        done.await(3, TimeUnit.SECONDS)
        return ok
    }

    // ------------------------------------------------------------ шар
    enum class State(val color: Int, val label: String) {
        IDLE(Color.rgb(46, 158, 255), "Нажмите и говорите"),
        LISTEN(Color.rgb(64, 255, 224), "Слушаю…"),
        THINK(Color.rgb(255, 168, 64), "Думаю…"),
        SPEAK(Color.rgb(102, 209, 255), "Говорю…"),
    }

    private val icons = HashMap<String, CarIcon>()

    fun orbIcon(s: State): CarIcon = icons.getOrPut("orb-" + s.name) {
        val n = 256
        val bmp = Bitmap.createBitmap(n, n, Bitmap.Config.ARGB_8888)
        val c = Canvas(bmp)
        val r = Color.red(s.color); val g = Color.green(s.color); val b = Color.blue(s.color)
        val glow = Paint(Paint.ANTI_ALIAS_FLAG).apply {
            shader = RadialGradient(n / 2f, n / 2f, n / 2f,
                intArrayOf(Color.argb(255, r, g, b), Color.argb(150, r, g, b), Color.argb(0, r, g, b)),
                floatArrayOf(0.25f, 0.6f, 1f), Shader.TileMode.CLAMP)
        }
        c.drawCircle(n / 2f, n / 2f, n / 2f, glow)
        val core = Paint(Paint.ANTI_ALIAS_FLAG).apply {
            shader = RadialGradient(n * 0.42f, n * 0.40f, n * 0.28f,
                intArrayOf(Color.WHITE, Color.argb(255, r, g, b)), floatArrayOf(0f, 1f), Shader.TileMode.CLAMP)
        }
        c.drawCircle(n / 2f, n / 2f, n * 0.27f, core)
        CarIcon.Builder(IconCompat.createWithBitmap(bmp)).build()
    }

    fun emojiIcon(e: String): CarIcon = icons.getOrPut("e-$e") {
        val n = 160
        val bmp = Bitmap.createBitmap(n, n, Bitmap.Config.ARGB_8888)
        val c = Canvas(bmp)
        c.drawCircle(n / 2f, n / 2f, n / 2f, Paint(Paint.ANTI_ALIAS_FLAG).apply { color = Color.rgb(10, 24, 36) })
        val p = Paint(Paint.ANTI_ALIAS_FLAG).apply { textSize = n * 0.55f; textAlign = Paint.Align.CENTER }
        c.drawText(e, n / 2f, n / 2f - (p.descent() + p.ascent()) / 2, p)
        CarIcon.Builder(IconCompat.createWithBitmap(bmp)).build()
    }
}

// ------------------------------------------------------------ служба и сеанс Android Auto
class CarService : CarAppService() {
    override fun createHostValidator(): HostValidator = HostValidator.ALLOW_ALL_HOSTS_VALIDATOR
    override fun onCreateSession(): Session = CarJarvisSession()
}

class CarJarvisSession : Session() {
    override fun onCreateScreen(intent: Intent): Screen {
        CarJarvis.carContext = carContext
        lifecycle.addObserver(object : DefaultLifecycleObserver {
            override fun onDestroy(owner: LifecycleOwner) {
                CarJarvis.screen?.voice?.cancel()
                CarJarvis.carContext = null
                CarJarvis.screen = null
                WakeService.instance?.reconsider()
            }
        })
        val s = OrbScreen(carContext)
        CarJarvis.screen = s
        WakeService.instance?.reconsider()
        return s
    }
}

class OrbScreen(cc: CarContext) : Screen(cc) {
    private val main = Handler(Looper.getMainLooper())
    @Volatile private var state = CarJarvis.State.IDLE
    @Volatile private var text = ""
    val voice = CarVoice(cc) { st, t -> main.post { state = st; text = t; invalidate() } }

    /** По слову «Джарвис» (служба на телефоне) — слушаем микрофон машины. */
    fun listen() {
        if (voice.busy) WakeService.instance?.resume() else voice.start(null)
    }

    override fun onGetTemplate(): Template {
        val items = ItemList.Builder()
        val orb = GridItem.Builder().setTitle("Джарвис")
            .setText(text.ifBlank { state.label }.take(60))
            .setImage(CarJarvis.orbIcon(state), GridItem.IMAGE_TYPE_LARGE)
            .setOnClickListener { if (voice.busy) voice.cancel() else voice.start(null) }
        items.addItem(orb.build())
        fun btn(title: String, emoji: String, ask: String) = items.addItem(
            GridItem.Builder().setTitle(title).setImage(CarJarvis.emojiIcon(emoji), GridItem.IMAGE_TYPE_LARGE)
                .setOnClickListener { voice.start(ask) }.build())
        btn("Домой", "🏠", "домой")
        btn("На работу", "💼", "на работу")
        btn("Сегодня", "📋", "Какие планы на сегодня? Коротко.")
        return GridTemplate.Builder().setTitle("Джарвис").setHeaderAction(Action.APP_ICON)
            .setSingleList(items.build()).build()
    }
}

// ------------------------------------------------------------ разговор: микрофон машины → Джарвис → голос
class CarVoice(private val cc: CarContext, private val ui: (CarJarvis.State, String) -> Unit) {
    @Volatile var busy = false
    @Volatile private var cancelled = false
    private var player: MediaPlayer? = null
    private var tts: TextToSpeech? = null
    private val app: Context get() = cc.applicationContext
    private val am get() = cc.getSystemService(Context.AUDIO_SERVICE) as AudioManager
    private var focus: AudioFocusRequest? = null

    /** ask == null — слушаем микрофон машины; иначе сразу эта просьба (кнопки). */
    fun start(ask: String?) {
        if (busy) return
        busy = true
        cancelled = false
        Thread {
            try { run(ask) } catch (e: Exception) { ui(CarJarvis.State.IDLE, "Ошибка: ${e.message ?: e}") }
            finally {
                releaseFocus()
                busy = false
                WakeService.instance?.resume()
            }
        }.start()
    }

    fun cancel() {
        cancelled = true
        try { player?.stop() } catch (_: Exception) {}
        try { tts?.stop() } catch (_: Exception) {}
    }

    private fun takeFocus() {
        if (focus != null) return
        val f = AudioFocusRequest.Builder(AudioManager.AUDIOFOCUS_GAIN_TRANSIENT_EXCLUSIVE)
            .setAudioAttributes(AudioAttributes.Builder().setUsage(AudioAttributes.USAGE_ASSISTANT)
                .setContentType(AudioAttributes.CONTENT_TYPE_SPEECH).build())
            .setOnAudioFocusChangeListener { if (it == AudioManager.AUDIOFOCUS_LOSS) cancel() }
            .build()
        am.requestAudioFocus(f)
        focus = f
    }

    private fun releaseFocus() {
        focus?.let { try { am.abandonAudioFocusRequest(it) } catch (_: Exception) {} }
        focus = null
    }

    private fun run(ask: String?) {
        WakeService.instance?.pause(90)                     // микрофон телефона не мешает
        takeFocus()                                         // музыка на паузу, пока говорим
        var heard: String
        var pcm: ByteArray? = null
        if (ask == null) {
            ui(CarJarvis.State.LISTEN, "Слушаю…")
            val (t, raw) = record()
            if (cancelled) { ui(CarJarvis.State.IDLE, ""); return }
            heard = t; pcm = raw
            if (heard.isBlank() && (raw == null || raw.size < 16000)) { ui(CarJarvis.State.IDLE, "Не расслышал"); return }
        } else heard = ask
        val online = Net.online(app)
        ui(CarJarvis.State.THINK, if (heard.isNotBlank()) "«$heard»" else "Думаю…")

        LocalCommands.run(app, heard, !online)?.let { say(it); return }
        if (!online) { say(LocalCommands.OFFLINE_HELP); return }

        // в сети: распознаём точнее на компьютере (SpeechKit), команды телефона проверяем ещё раз
        if (pcm != null) {
            val better = try { Relay.stt(app, pcm) } catch (_: Exception) { "" }
            if (better.isNotBlank() && better != heard) {
                heard = better
                ui(CarJarvis.State.THINK, "«$heard»")
                LocalCommands.run(app, heard, false)?.let { say(it); return }
            }
        }
        if (heard.isBlank()) { ui(CarJarvis.State.IDLE, "Не расслышал"); return }
        if (cancelled) return
        val r = Relay.call(app, "ask", JSONObject().put("text", heard).put("phone", true), 240)
        answer(r, 0)
    }

    private fun answer(r: JSONObject, depth: Int) {
        if (cancelled) return
        val shown = r.optString("reply").trim()
        val speech = r.optString("speech").trim().ifEmpty { shown }
        if (speech.isNotBlank()) say(speech, shown)
        val acts = r.optJSONArray("phone") ?: JSONArray()
        if (acts.length() == 0 || cancelled) return
        val pa = PhoneActions(app)
        val results = mutableListOf<String>()
        val notes = mutableListOf<String>()
        for (i in 0 until acts.length()) {
            val a = acts.optJSONObject(i) ?: continue
            val name = a.optString("action")
            if (name in setOf("tg_voice", "download", "clip_to_pc", "clip_from_pc")) { notes.add("Это — в приложении на телефоне"); continue }
            val args = a.optJSONArray("args")?.let { arr -> (0 until arr.length()).map { arr.optString(it) } } ?: emptyList()
            val x = pa.run(name, args)
            if (x.text.isNotBlank()) notes.add(x.text)
            x.result?.let { if (it.isNotBlank()) results.add(it) }
        }
        if (results.isNotEmpty() && depth < 1) {
            ui(CarJarvis.State.THINK, "Думаю…")
            answer(Relay.call(app, "ask", JSONObject().put("text", "[Результат с телефона]\n" + results.joinToString("\n"))
                .put("phone", true), 240), depth + 1)
        } else ui(CarJarvis.State.IDLE, notes.joinToString(" · ").ifBlank { shown.take(60) })
    }

    // ------------------------------------------------------------ микрофон машины + Vosk (конец фразы, черновой текст)
    @android.annotation.SuppressLint("MissingPermission")
    private fun record(): Pair<String, ByteArray?> {
        val model = WakeService.model(app)
        if (model == null) {
            ui(CarJarvis.State.IDLE, "Включите слово «Джарвис» в приложении — скачается распознавание")
            return "" to null
        }
        val rec = try { CarAudioRecord.create(cc) } catch (e: Exception) {
            ui(CarJarvis.State.IDLE, "Машина не дала микрофон: ${e.message}"); return "" to null
        }
        val r = Recognizer(model, 16000f)
        val buf = ByteArray(CarAudioRecord.AUDIO_CONTENT_BUFFER_SIZE)
        val out = ByteArrayOutputStream()
        var text = ""
        var spoke = false
        val t0 = System.currentTimeMillis()
        try {
            rec.startRecording()
            while (!cancelled) {
                val n = rec.read(buf, 0, buf.size)
                if (n < 0) break                                  // микрофон закрыли на экране машины
                if (n == 0) continue
                out.write(buf, 0, n)
                if (r.acceptWaveForm(buf, n)) {
                    val t = JSONObject(r.result).optString("text").trim()
                    if (t.isNotEmpty()) { text = t; break }
                } else if (!spoke) {
                    val p = JSONObject(r.partialResult).optString("partial").trim()
                    if (p.isNotEmpty()) { spoke = true; ui(CarJarvis.State.LISTEN, p) }
                }
                val ms = System.currentTimeMillis() - t0
                if (ms > 12000 || (!spoke && ms > 6000)) break
            }
        } finally {
            try { rec.stopRecording() } catch (_: Exception) {}
        }
        if (text.isEmpty()) text = try { JSONObject(r.finalResult).optString("text").trim() } catch (_: Exception) { "" }
        r.close()
        return text to out.toByteArray()
    }

    // ------------------------------------------------------------ голос (Джарвиса с ПК, без сети — телефона)
    private fun say(text: String, shown: String = text) {
        if (cancelled) return
        ui(CarJarvis.State.SPEAK, shown.take(60))
        val audio = if (!Net.online(app)) null else try {
            Base64.decode(Relay.call(app, "tts", JSONObject().put("text", text), 60).optString("audio"), Base64.DEFAULT)
        } catch (_: Exception) { null }
        if (audio != null && audio.size > 200 && play(audio)) { ui(CarJarvis.State.IDLE, shown.take(60)); return }
        speakLocal(text)
        ui(CarJarvis.State.IDLE, shown.take(60))
    }

    private fun play(bytes: ByteArray): Boolean = try {
        val f = File(app.cacheDir, "car-say.audio"); f.writeBytes(bytes)
        val done = CountDownLatch(1)
        val p = MediaPlayer()
        player = p
        p.setAudioAttributes(AudioAttributes.Builder().setUsage(AudioAttributes.USAGE_ASSISTANT)
            .setContentType(AudioAttributes.CONTENT_TYPE_SPEECH).build())
        p.setDataSource(f.absolutePath)
        p.setOnCompletionListener { done.countDown() }
        p.setOnErrorListener { _, _, _ -> done.countDown(); true }
        p.prepare(); p.start()
        done.await((bytes.size / 4000L + 15).coerceAtMost(180), TimeUnit.SECONDS)
        try { p.release() } catch (_: Exception) {}
        player = null
        true
    } catch (_: Exception) { false }

    private fun speakLocal(text: String) {
        val done = CountDownLatch(1)
        val main = Handler(Looper.getMainLooper())
        main.post {
            var t: TextToSpeech? = null
            t = TextToSpeech(app) { st ->
                if (st != TextToSpeech.SUCCESS) { done.countDown(); return@TextToSpeech }
                t?.language = Locale("ru", "RU")
                t?.setOnUtteranceProgressListener(object : android.speech.tts.UtteranceProgressListener() {
                    override fun onStart(id: String?) {}
                    override fun onDone(id: String?) { done.countDown() }
                    @Deprecated("") override fun onError(id: String?) { done.countDown() }
                })
                t?.speak(text, TextToSpeech.QUEUE_FLUSH, null, "car")
            }
            tts = t
        }
        done.await(60, TimeUnit.SECONDS)
        try { tts?.shutdown() } catch (_: Exception) {}
        tts = null
    }
}

// ------------------------------------------------------------ связь с Джарвисом через посредника
object Relay {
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
        if (c.responseCode >= 400) throw IllegalStateException(body.take(200))
        return JSONObject(body).optJSONObject("result") ?: JSONObject()
    }

    /** Звук 16 кГц → на компьютер кусками → текст (SpeechKit или Vosk на ПК). */
    fun stt(ctx: Context, pcm: ByteArray): String {
        val wav = wav(pcm)
        val uid = java.util.UUID.randomUUID().toString().replace("-", "").take(16)
        val chunk = 45000
        val total = maxOf(1, (wav.size + chunk - 1) / chunk)
        var id = ""
        for (seq in 0 until total) {
            val part = wav.copyOfRange(seq * chunk, minOf(wav.size, (seq + 1) * chunk))
            val r = call(ctx, "upload", JSONObject().put("id", uid).put("name", "машина.wav").put("seq", seq)
                .put("total", total).put("data", Base64.encodeToString(part, Base64.NO_WRAP)), 60)
            if (r.has("id")) id = r.optString("id")
        }
        if (id.isEmpty()) return ""
        return call(ctx, "stt", JSONObject().put("file", id), 60).optString("text").trim()
    }

    private fun wav(pcm: ByteArray): ByteArray {
        val out = ByteArrayOutputStream()
        fun i32(v: Int) { out.write(v and 255); out.write(v shr 8 and 255); out.write(v shr 16 and 255); out.write(v shr 24 and 255) }
        fun i16(v: Int) { out.write(v and 255); out.write(v shr 8 and 255) }
        out.write("RIFF".toByteArray()); i32(36 + pcm.size); out.write("WAVE".toByteArray())
        out.write("fmt ".toByteArray()); i32(16); i16(1); i16(1); i32(16000); i32(32000); i16(2); i16(16)
        out.write("data".toByteArray()); i32(pcm.size); out.write(pcm)
        return out.toByteArray()
    }
}
