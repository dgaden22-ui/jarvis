package ru.ortoart.jarvis_study

import android.Manifest
import android.app.Activity
import android.content.pm.PackageManager
import android.media.AudioManager
import android.media.ToneGenerator
import android.os.Handler
import android.os.Looper
import org.json.JSONObject
import org.vosk.Model
import org.vosk.Recognizer
import org.vosk.android.RecognitionListener
import org.vosk.android.SpeechService
import java.io.File
import java.io.FileOutputStream
import java.net.HttpURLConnection
import java.net.URL
import java.util.zip.ZipInputStream

/**
 * Слово «Джарвис» прямо на планшете, без интернета (Vosk, маленькая русская модель ~45 МБ, скачивается один раз —
 * как в приложении Джарвиса на телефоне). Слушает только пока приложение открыто.
 * onWake(rest): rest — что ребёнок сказал после слова в той же фразе («Джарвис, проверь» → «проверь»), может быть пусто.
 */
class WakeWord(private val act: Activity, private val onState: (String) -> Unit, private val pcUrl: () -> String? = { null },
               private val onWake: (String) -> Unit) :
    RecognitionListener {

    companion object {
        const val MODEL_URL = "https://alphacephei.com/vosk/models/vosk-model-small-ru-0.22.zip"
        private val WAKE = Regex("(^|\\s)(д?ж[аеи]р?в[иы]с\\w*|джарвиз|джарви)(\\s|$)")
        @Volatile private var shared: Model? = null
        /** Модель для других задач (чтение вслух) — null, если ещё не скачана. */
        fun sharedModel(): Model? = shared
    }

    private val main = Handler(Looper.getMainLooper())
    private var speech: SpeechService? = null
    @Volatile private var wanted = false          // приложение на экране и слово включено
    @Volatile private var paused = false          // Джарвис говорит или слушает команду
    @Volatile private var loading = false
    private var lastWake = 0L

    private val dir get() = File(act.filesDir, "vosk-ru")
    private val ready get() = File(dir, ".ok").exists()
    private val autoResume = Runnable { resume() }

    fun enabled(): Boolean = act.getSharedPreferences("study", 0).getBoolean("wake", true)
    fun setEnabled(on: Boolean) {
        act.getSharedPreferences("study", 0).edit().putBoolean("wake", on).apply()
        if (on) start() else { stop(); onState("Слово «Джарвис» выключено") }
    }

    /** Вызывать из onResume. */
    fun start() {
        wanted = true
        if (!enabled()) return
        if (act.checkSelfPermission(Manifest.permission.RECORD_AUDIO) != PackageManager.PERMISSION_GRANTED) {
            onState("Нет разрешения на микрофон"); return
        }
        val m = shared
        if (m != null) { listen(m); return }
        if (loading) return
        loading = true
        Thread {
            try {
                if (!ready) download()
                onState("Загружаю распознавание…")
                shared = shared ?: Model(dir.absolutePath)
                main.post { loading = false; shared?.let { listen(it) } }
            } catch (e: Throwable) {
                loading = false
                onState("Слово «Джарвис» не готово: ${e.message}")
                main.postDelayed({ if (wanted) start() }, 60_000)
            }
        }.start()
    }

    /** Вызывать из onPause. */
    fun stop() {
        wanted = false
        main.removeCallbacks(autoResume)
        try { speech?.stop(); speech?.shutdown() } catch (_: Throwable) {}
        speech = null
    }

    /** Пауза, пока Джарвис говорит или слушает команду (иначе «разбудит» сам себя). */
    fun pause(maxSeconds: Int = 60) {
        paused = true
        try { speech?.stop(); speech?.shutdown() } catch (_: Throwable) {}
        speech = null
        main.removeCallbacks(autoResume)
        main.postDelayed(autoResume, maxSeconds * 1000L)
    }

    fun resume() {
        main.removeCallbacks(autoResume)
        if (!paused) return
        paused = false
        main.postDelayed({ if (!paused && speech == null && wanted) shared?.let { listen(it) } }, 300)
    }

    private fun listen(m: Model) {
        if (!wanted || !enabled() || speech != null) return
        try {
            speech = SpeechService(Recognizer(m, 16000.0f), 16000.0f)
            if (paused) { speech?.shutdown(); speech = null; return }
            speech?.startListening(this)
            onState("Слушаю «Джарвис»")
        } catch (e: Throwable) {
            speech = null
            onState("Микрофон занят — попробую снова")
            main.postDelayed({ if (wanted) shared?.let { listen(it) } }, 5000)
        }
    }

    /** Модель: сначала с компьютера (Учёба раздаёт её по домашней сети), потом с сайта. С докачкой при обрыве. */
    private fun download() {
        val zip = File(act.cacheDir, "vosk-ru.zip")
        var ok = false
        val pc = pcUrl()
        if (pc != null) {
            for (i in 0 until 40) {                     // компьютер может ещё сам докачивать — ждём до ~15 минут
                val r = fetch(pc, zip, "с компьютера")
                if (r == 200) { ok = true; break }
                if (r == 503) { onState("Компьютер готовит распознавание речи — подождите…"); Thread.sleep(20_000); continue }
                if (r == -1) Thread.sleep(3000) else break
            }
        }
        if (!ok) {
            for (i in 0 until 6) { if (fetch(MODEL_URL, zip, "из интернета") == 200) { ok = true; break }; Thread.sleep(3000L * (i + 1)) }
        }
        if (!ok) throw java.io.IOException("не скачалось — проверьте, что компьютер включён")
        onState("Распаковываю распознавание речи…")
        dir.deleteRecursively(); dir.mkdirs()
        ZipInputStream(java.io.BufferedInputStream(java.io.FileInputStream(zip))).use { z ->
            var e = z.nextEntry
            while (e != null) {
                val rel = e.name.substringAfter('/', "")
                if (rel.isNotEmpty()) {
                    val f = File(dir, rel)
                    if (!f.canonicalPath.startsWith(dir.canonicalPath)) throw SecurityException("плохой архив")
                    if (e.isDirectory) f.mkdirs() else { f.parentFile?.mkdirs(); FileOutputStream(f).use { out -> z.copyTo(out) } }
                }
                e = z.nextEntry
            }
        }
        File(dir, ".ok").writeText("vosk-model-small-ru-0.22")
        zip.delete()
    }

    /** Докачать url в файл. 200 — файл целиком, 503 — компьютер ещё готовит, -1 — обрыв (можно повторить), иначе код ответа. */
    private fun fetch(url: String, f: File, where: String): Int {
        return try {
            val have = if (f.exists()) f.length() else 0L
            val conn = URL(url).openConnection() as HttpURLConnection
            conn.connectTimeout = 15000; conn.readTimeout = 60000
            if (have > 0) conn.setRequestProperty("Range", "bytes=$have-")
            val code = conn.responseCode
            if (code == 503) { conn.disconnect(); return 503 }
            if (code != 200 && code != 206) { conn.disconnect(); return code }
            val append = code == 206
            val total = (conn.contentLengthLong.takeIf { it > 0 } ?: 46_000_000L) + (if (append) have else 0L)
            var read = if (append) have else 0L
            var shown = -1
            java.io.FileOutputStream(f, append).use { out ->
                conn.inputStream.use { inp ->
                    val buf = ByteArray(64 * 1024)
                    while (true) {
                        val n = inp.read(buf)
                        if (n < 0) break
                        out.write(buf, 0, n)
                        read += n
                        val p = (read * 100 / total).toInt()
                        if (p / 5 != shown) { shown = p / 5; onState("Скачиваю распознавание речи $where: $p%") }
                    }
                }
            }
            if (read >= total - 1) 200 else -1
        } catch (e: Exception) { -1 }
    }

    private fun check(text: String, final: Boolean) {
        val t = text.lowercase().replace('ё', 'е').trim()
        if (t.isEmpty() || paused || !WAKE.containsMatchIn(t)) return
        if (!final) {                      // слово услышано — не ждём конца фразы дольше секунды
            main.removeCallbacks(partialWake)
            pendingPartial = t
            main.postDelayed(partialWake, 900)
            return
        }
        main.removeCallbacks(partialWake)
        fire(t)
    }

    private var pendingPartial = ""
    private val partialWake = Runnable { if (pendingPartial.isNotEmpty()) fire(pendingPartial) }

    private fun fire(t: String) {
        pendingPartial = ""
        val now = System.currentTimeMillis()
        if (now - lastWake < 2500) return
        lastWake = now
        val rest = t.substring(WAKE.find(t)!!.range.last + 1).trim()
        pause()
        try { ToneGenerator(AudioManager.STREAM_MUSIC, 70).startTone(ToneGenerator.TONE_PROP_BEEP, 120) } catch (_: Throwable) {}
        main.post { onWake(rest) }
    }

    override fun onPartialResult(hypothesis: String?) {
        if (hypothesis == null) return
        try { check(JSONObject(hypothesis).optString("partial"), false) } catch (_: Throwable) {}
    }

    override fun onResult(hypothesis: String?) {
        if (hypothesis == null) return
        try { check(JSONObject(hypothesis).optString("text"), true) } catch (_: Throwable) {}
    }

    override fun onFinalResult(hypothesis: String?) {}

    override fun onError(exception: Exception?) {
        try { speech?.shutdown() } catch (_: Throwable) {}
        speech = null
        main.postDelayed({ if (wanted) shared?.let { listen(it) } }, 3000)
    }

    override fun onTimeout() {
        try { speech?.shutdown() } catch (_: Throwable) {}
        speech = null
        main.post { if (wanted) shared?.let { listen(it) } }
    }
}
