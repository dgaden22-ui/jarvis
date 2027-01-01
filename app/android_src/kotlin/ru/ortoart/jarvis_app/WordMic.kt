package ru.ortoart.jarvis_app

import ai.onnxruntime.OnnxTensor
import ai.onnxruntime.OrtEnvironment
import ai.onnxruntime.OrtSession
import android.annotation.SuppressLint
import android.content.Context
import android.media.AudioFormat
import android.media.AudioRecord
import android.media.MediaRecorder
import android.media.audiofx.AcousticEchoCanceler
import android.media.audiofx.NoiseSuppressor
import android.util.Base64
import org.json.JSONObject
import org.vosk.Model
import org.vosk.Recognizer
import java.nio.ByteBuffer
import java.nio.ByteOrder
import java.nio.FloatBuffer
import java.util.concurrent.Executors
import kotlin.math.exp

/**
 * Микрофон и распознавание слов на телефоне (Vosk). Отличие от SpeechService из Vosk: последние секунды звука
 * остаются под рукой — по ним проверяется имя и не теряется начало фразы, которой перебили Джарвиса.
 * [onText] и [onSound] приходят в потоке микрофона.
 *
 * [onName] — похоже, прозвучало имя; [0…1] насколько уверен звук. Свободное распознавание маленькой модели вместо
 * «Джарвис» часто пишет «гордость» или «запись», поэтому рядом работает второе, которое знает только имя и похожие
 * слова. Оно слышит почти всё, но и ошибается часто: окончательно решает [NameNet]. Проверено 28.12.2026 на 36 записях
 * хозяина: одни слова узнавали 23, вместе 31; на 1,2 часа чужой речи одно ложное срабатывание.
 */
class WordMic(private val model: Model, private val echoCancel: Boolean, private val onText: (String, Boolean) -> Unit,
              private val onSound: ((ShortArray, Int) -> Unit)? = null, private val onName: (() -> Unit)? = null,
              private val onFail: () -> Unit) {
    companion object {
        const val RATE = 16000
        private const val KEEP = RATE * 3
        private const val NAMES = "[\"джарвис\",\"сервис\",\"дарвин\",\"запись\",\"джон\",\"радость\",\"жизнь\",\"давай\",\"[unk]\"]"
    }

    private var rec: AudioRecord? = null
    private var thread: Thread? = null
    @Volatile private var running = false
    private val ring = ShortArray(KEEP)
    private var total = 0L

    /** Бросает исключение, если микрофон занят. */
    @SuppressLint("MissingPermission")
    fun start() {
        val min = AudioRecord.getMinBufferSize(RATE, AudioFormat.CHANNEL_IN_MONO, AudioFormat.ENCODING_PCM_16BIT)
        val source = if (echoCancel) MediaRecorder.AudioSource.VOICE_COMMUNICATION else MediaRecorder.AudioSource.VOICE_RECOGNITION
        val r = AudioRecord(source, RATE, AudioFormat.CHANNEL_IN_MONO, AudioFormat.ENCODING_PCM_16BIT, maxOf(min, RATE / 5 * 2) * 2)
        if (r.state != AudioRecord.STATE_INITIALIZED) { r.release(); throw IllegalStateException("микрофон занят") }
        val asr = try { Recognizer(model, RATE.toFloat()) } catch (e: Throwable) { r.release(); throw e }
        val names = if (onName == null) null else try { Recognizer(model, RATE.toFloat(), NAMES) } catch (_: Throwable) { null }
        val fx = if (!echoCancel) emptyList() else listOfNotNull(
            try { if (AcousticEchoCanceler.isAvailable()) AcousticEchoCanceler.create(r.audioSessionId)?.apply { enabled = true } else null } catch (_: Exception) { null },
            try { if (NoiseSuppressor.isAvailable()) NoiseSuppressor.create(r.audioSessionId)?.apply { enabled = true } else null } catch (_: Exception) { null })
        try {
            r.startRecording()
            if (r.recordingState != AudioRecord.RECORDSTATE_RECORDING) throw IllegalStateException("микрофон занят")
        } catch (e: Exception) {
            fx.forEach { it.release() }; asr.close(); names?.close(); r.release()
            throw e
        }
        rec = r
        running = true
        thread = Thread({
            val buf = ShortArray(RATE / 10)
            var failed = false
            var named = false                       // имя в этой фразе уже замечено
            var due = 0L                            // когда проверять: слово должно успеть договориться
            try {
                while (running) {
                    val n = r.read(buf, 0, buf.size)
                    if (!running) break
                    if (n < 0) { failed = true; break }
                    if (n == 0) continue
                    keep(buf, n)
                    onSound?.invoke(buf, n)
                    if (asr.acceptWaveForm(buf, n)) onText(JSONObject(asr.result).optString("text"), true)
                    else onText(JSONObject(asr.partialResult).optString("partial"), false)
                    if (names == null) continue
                    val end = names.acceptWaveForm(buf, n)
                    val has = (if (end) names.result else names.partialResult).contains("джарвис")
                    if (has && !named) due = total + RATE / 2
                    named = has && !end
                    if (due in 1..total) { due = 0; onName?.invoke() }
                }
            } catch (_: Exception) { failed = running } finally {
                fx.forEach { try { it.release() } catch (_: Exception) {} }
                try { asr.close() } catch (_: Exception) {}
                try { names?.close() } catch (_: Exception) {}
                try { r.release() } catch (_: Exception) {}
            }
            if (failed && running) { running = false; onFail() }
        }, "jarvis-words").also { it.start() }
    }

    /** Вернётся, когда микрофон свободен: следом его берёт распознавание команды. */
    fun stop() {
        if (!running && thread == null) return
        running = false
        try { rec?.stop() } catch (_: Exception) {}
        val t = thread
        if (t != null && t !== Thread.currentThread()) try { t.join(700) } catch (_: InterruptedException) {}
        thread = null
        rec = null
    }

    private fun keep(b: ShortArray, n: Int) = synchronized(ring) {
        for (i in 0 until n) ring[((total + i) % KEEP).toInt()] = b[i]
        total += n
    }

    /** Последние [ms] миллисекунд звука (не больше трёх секунд). */
    fun last(ms: Int): ShortArray = synchronized(ring) {
        val n = minOf(ms.toLong() * RATE / 1000, total, KEEP.toLong()).toInt()
        ShortArray(n) { ring[((total - n + it) % KEEP).toInt()] }
    }
}

/**
 * Имя «Джарвис» по звуку: та же сеть, что в окне на компьютере, обучена на голосе хозяина. Считает на телефоне.
 * Одной ей верить нельзя, на чужой речи она изредка ошибается, поэтому проверяет только слова, похожие на имя.
 */
object NameNet {
    const val SURE = 0.85
    private const val LEN = 21600
    private class Net(val w1: FloatArray, val b1: FloatArray, val w2: FloatArray, val b2: Double)
    private class Ready(val mel: OrtSession, val emb: OrtSession, val nets: List<Net>, val n: Int, val hidden: Int)

    private val work = Executors.newSingleThreadExecutor()
    private var ready: Ready? = null
    private var broken = false

    private fun floats(s: String): FloatArray {
        val b = ByteBuffer.wrap(Base64.decode(s, Base64.DEFAULT)).order(ByteOrder.LITTLE_ENDIAN).asFloatBuffer()
        return FloatArray(b.remaining()).also { b.get(it) }
    }

    private fun load(ctx: Context): Ready? {
        ready?.let { return it }
        if (broken) return null
        return try {
            fun raw(id: Int) = ctx.resources.openRawResource(id).use { it.readBytes() }
            val env = OrtEnvironment.getEnvironment()
            val opt = OrtSession.SessionOptions().apply { setIntraOpNumThreads(2) }
            val m = JSONObject(String(raw(R.raw.name_net)))
            val a = m.getJSONArray("nets")
            val nets = (0 until a.length()).map { i ->
                val x = a.getJSONObject(i)
                Net(floats(x.getString("w1")), floats(x.getString("b1")), floats(x.getString("w2")), x.getDouble("b2"))
            }
            Ready(env.createSession(raw(R.raw.name_mel), opt), env.createSession(raw(R.raw.name_emb), opt), nets, m.getInt("n"), m.getInt("hidden"))
                .also { ready = it }
        } catch (_: Throwable) { broken = true; null }          // без неё имя слушаем только по словам
    }

    private fun run(s: OrtSession, x: FloatArray, vararg shape: Long): FloatArray =
        OnnxTensor.createTensor(OrtEnvironment.getEnvironment(), FloatBuffer.wrap(x), shape).use { t ->
            s.run(mapOf(s.inputNames.first() to t)).use { r ->
                val b = (r.get(0) as OnnxTensor).floatBuffer
                FloatArray(b.remaining()).also { b.get(it) }
            }
        }

    private fun score(r: Ready, x: FloatArray): Double {
        val mel = run(r.mel, x, 1, x.size.toLong())
        val inp = FloatArray(r.n * 76 * 32)
        for (i in 0 until r.n) for (k in 0 until 76 * 32) inp[i * 76 * 32 + k] = mel[i * 8 * 32 + k] / 10 + 2
        val e = run(r.emb, inp, r.n.toLong(), 76, 32, 1)
        var sum = 0.0
        for (net in r.nets) {
            var z = net.b2
            for (j in 0 until r.hidden) {
                var h = net.b1[j].toDouble()
                for (i in e.indices) h += e[i] * net.w1[i * r.hidden + j]
                if (h > 0) z += h * net.w2[j]
            }
            sum += 1 / (1 + exp(-z))
        }
        return sum / r.nets.size
    }

    /** Звучит ли в [pcm] имя: 0…1, а −1 — проверить не вышло. Ответ приходит в своём потоке. */
    fun check(ctx: Context, pcm: ShortArray, then: (Double) -> Unit) {
        work.execute {
            var best = -1.0
            try {
                val r = load(ctx)
                if (r != null) {
                    val x = if (pcm.size >= LEN) pcm else ShortArray(LEN).also { pcm.copyInto(it, LEN - pcm.size) }
                    var at = x.size - LEN
                    while (at >= 0) {
                        best = maxOf(best, score(r, FloatArray(LEN) { x[at + it].toFloat() }))
                        if (best >= 0.93) break
                        at -= 1920
                    }
                }
            } catch (_: Throwable) {}
            then(best)
        }
    }
}
