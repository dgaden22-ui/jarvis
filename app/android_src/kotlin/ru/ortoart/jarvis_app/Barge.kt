package ru.ortoart.jarvis_app

import android.content.Context
import android.os.Handler
import android.os.Looper
import java.io.File
import java.io.RandomAccessFile
import kotlin.math.sqrt

/**
 * Слушает вас, пока Джарвис думает или говорит. Услышал не себя — сообщает сразу (звук встаёт на паузу), дальше
 * записывает фразу до тишины вместе с её началом. Что сказано, точнее разбирает компьютер, а короткие команды
 * («короче», «стоп») понятны сразу. События, все в главном потоке: hit, partial {text}, end {text, path, command}.
 */
class Barge(private val ctx: Context, private val silenceMs: Long, private val strict: Boolean,
            private val on: (String, Map<String, Any?>) -> Unit) {
    companion object {
        private const val PREROLL = 1700
        private const val MAX_MS = 60_000L
        private const val QUICK_MS = 900L            // после команды или одного имени долго не ждём

        fun enabled(ctx: Context) = ctx.getSharedPreferences("FlutterSharedPreferences", Context.MODE_PRIVATE)
            .getBoolean("flutter.voice_barge", true)
    }

    private val main = Handler(Looper.getMainLooper())
    private val echo = Talk.Echo()
    private var mic: WordMic? = null
    private var file: RandomAccessFile? = null
    private var path = ""
    @Volatile private var hit = false
    /** Вы уже говорите: конец речи Джарвиса больше ничего не решает. */
    val heardYou get() = hit
    @Volatile private var over = false
    @Volatile private var cancelled = false
    @Volatile private var speaking = false
    private var done = ""                            // законченные куски распознанного
    private var last = ""
    private var prev = ""
    private var hitAt = 0L
    private var changedAt = 0L
    private var floor = 300.0
    private var echoLevel = 0.0                      // обычная громкость эха, пока Джарвис говорит
    private var frames = 0
    private val loudAt = ArrayDeque<Long>()
    @Volatile private var named = false

    fun start(): Boolean {
        if (!enabled(ctx) || !WakeService.modelReady(ctx)) return false
        WakeService.instance?.pause(300)
        Thread({
            val m = WakeService.model(ctx) ?: return@Thread
            synchronized(this) {
                if (over) return@Thread
                val w = WordMic(m, true, ::text, ::sound, ::name) { stop() }
                try { w.start(); mic = w } catch (_: Exception) {}
            }
        }, "jarvis-barge").start()
        return true
    }

    /** Джарвис сейчас скажет [text]: эти слова из микрофона не считаются вашими. */
    fun say(text: String) { speaking = true; echo.say(text) }

    fun clean(text: String) = echo.heard(text).own

    /** Больше не слушать; недосказанное не придёт. */
    fun stop() {
        cancelled = true
        over = true
        val m = synchronized(this) { mic.also { mic = null } }
        m?.stop()
        synchronized(this) { close() }
    }

    private fun close() {
        val f = file ?: return
        file = null
        try {                                        // размеры в заголовке wav
            val n = f.length()
            f.seek(4); f.write(le(n - 8)); f.seek(40); f.write(le(n - 44))
            f.close()
        } catch (_: Exception) {}
    }

    private fun le(v: Long) = ByteArray(4) { (v shr (8 * it)).toByte() }

    private fun bytes(b: ShortArray, n: Int) = ByteArray(n * 2) { (b[it / 2].toInt() shr (8 * (it % 2))).toByte() }

    private fun sound(b: ShortArray, n: Int) {
        var s = 0.0
        for (i in 0 until n) s += b[i].toDouble() * b[i]
        val level = sqrt(s / n)
        val loud = level > maxOf(250.0, floor * 3)
        floor += (level - floor) * if (loud) 0.003 else 0.06
        val time = System.currentTimeMillis()
        if (speaking && !hit) {                      // держимся у верхней границы эха, ваш голос её почти не сдвигает
            val voice = frames > 5 && level > maxOf(300.0, echoLevel * 1.7)
            echoLevel += (level - echoLevel) * if (frames < 8) 0.3 else if (voice) 0.01 else if (level > echoLevel) 0.1 else 0.02
            frames++
            if (voice) loudAt.addLast(time)
            while (loudAt.isNotEmpty() && time - loudAt.first() > 2500) loudAt.removeFirst()
        }
        if (!hit || over) return
        synchronized(this) { try { file?.write(bytes(b, n)) } catch (_: Exception) {} }
        val now = System.currentTimeMillis()
        if (loud && now - hitAt > 500) changedAt = now
        val quiet = now - changedAt
        val said = own()
        // позвали по имени и замолчали: вместо него в тексте может стоять похожее слово
        val only = named && Talk.split(said).size <= 1
        val short = Talk.command(said) != null || only || Talk.afterName(said)?.isEmpty() == true
        if (quiet >= (if (short) QUICK_MS else silenceMs) || now - hitAt > MAX_MS) finish(if (only && Talk.command(said) == null) "джарвис" else said, if (short) Talk.command(said) else null)
    }

    private fun near() = !speaking || loudAt.size >= 3

    /** Имя по звуку: останавливает Джарвиса, даже если распознавание написало другое слово. */
    private fun name() {
        val m = mic ?: return
        if (hit || over) return
        NameNet.check(ctx, m.last(3000)) { p ->
            if (p >= NameNet.SURE && !hit && !over && Talk.WAKE.containsMatchIn(echo.heard("джарвис").own)) { named = true; begin() }
        }
    }

    private fun own() = echo.heard("$done $last".trim()).own

    private fun text(t: String, final: Boolean) {
        if (over || t.isBlank()) return
        val heard = "$done $t".trim()
        if (t != last) changedAt = System.currentTimeMillis()
        last = t
        if (hit) {
            val o = own()
            main.post { if (!over) on("partial", mapOf("text" to o)) }
            if (final) { done = heard; last = "" }
            return
        }
        val o = echo.heard(t)
        // два одинаковых услышанных подряд: первая догадка распознавания часто ошибочна
        if (Talk.interrupts(o, speaking, strict, near()) && (final || o.own == prev)) begin()
        prev = o.own
        if (final) if (hit) { done = heard; last = "" } else last = ""
    }

    @Synchronized private fun begin() {
        if (hit || over) return
        val now = System.currentTimeMillis()
        val m = mic ?: return
        try {
            val f = File(ctx.cacheDir, "barge.wav")
            f.delete()
            val pcm = m.last(PREROLL)
            file = RandomAccessFile(f, "rw").apply {
                write("RIFF".toByteArray()); write(le(0)); write("WAVEfmt ".toByteArray()); write(le(16))
                write(byteArrayOf(1, 0, 1, 0)); write(le(16000)); write(le(32000)); write(byteArrayOf(2, 0, 16, 0))
                write("data".toByteArray()); write(le(0)); write(bytes(pcm, pcm.size))
            }
            path = f.absolutePath
        } catch (_: Exception) { path = "" }
        hitAt = now
        changedAt = now
        hit = true
        main.post { if (!over) on("hit", emptyMap()) }
    }

    private fun finish(said: String, command: String?) {
        over = true
        main.post {
            if (cancelled) return@post
            stop()
            on("end", mapOf("text" to said, "path" to path, "command" to command))
        }
    }
}
