package ru.ortoart.jarvis_study

import android.content.Context
import android.media.AudioAttributes
import android.media.AudioFormat
import android.media.AudioManager
import android.media.AudioRecord
import android.media.AudioTrack
import android.media.MediaRecorder
import android.media.audiofx.AcousticEchoCanceler
import android.media.audiofx.NoiseSuppressor
import android.util.Base64
import okhttp3.OkHttpClient
import okhttp3.Request
import okhttp3.Response
import okhttp3.WebSocket
import okhttp3.WebSocketListener
import okio.ByteString
import okio.ByteString.Companion.toByteString
import org.json.JSONObject
import java.util.concurrent.LinkedBlockingQueue
import java.util.concurrent.TimeUnit

/**
 * Живой разговор (Gemini Live) на планшете, 05.12.2026.
 * Звук ходит через Учёбу на компьютере: ws://компьютер:8790/api/live/ws (в локальной сети).
 * Микрофон 16 кГц с эхоподавлением (VOICE_COMMUNICATION) — Джарвиса можно перебивать голосом (07.12.2026: свой
 * детектор перебивания на планшете — голос громче эха → Джарвис сразу молчит) или касанием шара.
 * Пока в комнате тихо, звук не отправляем (экономия: Gemini берёт деньги и за тишину), с запасом 0,4 с до начала речи.
 * Динамик 24 кГц потоком; «interrupted» — замолчать сразу. Кадры камеры — изредка, маленькие.
 * События для страницы — window.onLive(json).
 */
class LiveTalk(
    private val ctx: Context,
    private val js: (String) -> Unit,
    private val frame: () -> ByteArray?,
    private val micFree: (Boolean) -> Unit,
) {
    companion object { const val IN_RATE = 16000; const val OUT_RATE = 24000 }

    private val http = OkHttpClient.Builder().pingInterval(20, TimeUnit.SECONDS).readTimeout(0, TimeUnit.MILLISECONDS).build()
    @Volatile private var ws: WebSocket? = null
    @Volatile var active = false; private set
    @Volatile var paused = false; private set
    /** Тихий режим (06.12.2026): ребёнок думает или пишет — микрофон закрыт и отдан слову «Джарвис». */
    @Volatile var quiet = false; private set
    @Volatile private var micOn = false
    @Volatile private var videoEvery = 0
    private var rec: AudioRecord? = null
    private var aec: AcousticEchoCanceler? = null
    private var ns: NoiseSuppressor? = null
    private var track: AudioTrack? = null
    private val out = LinkedBlockingQueue<ByteArray>()
    @Volatile private var gen = 0
    @Volatile private var audioRun = 0
    @Volatile private var lastOut = 0L
    @Volatile private var playUntil = 0L        // до какого времени динамик ещё звучит (буфер AudioTrack)
    @Volatile private var outLevel = 0.0         // громкость того, что сейчас играет динамик (для отличия эха от голоса)
    @Volatile private var bargeUntil = 0L        // ребёнок перебил: остаток ответа Джарвиса не играем
    private var oldMode = AudioManager.MODE_NORMAL

    fun start(base: String, token: String, child: String): String {
        if (active) stop()
        val url = base.replaceFirst("https://", "wss://").replaceFirst("http://", "ws://") +
            "/api/live/ws?t=" + java.net.URLEncoder.encode(token, "UTF-8") + "&child=" + java.net.URLEncoder.encode(child, "UTF-8")
        active = true; paused = false
        micFree(false)
        ws = http.newWebSocket(Request.Builder().url(url).build(), object : WebSocketListener() {
            override fun onMessage(webSocket: WebSocket, text: String) {
                if (webSocket !== ws) return
                val t = try { JSONObject(text).optString("type") } catch (_: Exception) { "" }
                when (t) {
                    "ready" -> {
                        videoEvery = try { JSONObject(text).optInt("video_every", 0) } catch (_: Exception) { 0 }
                        startAudio(); startVideo()
                    }
                    "interrupted" -> { bargeUntil = 0; flush() }
                    "turn" -> bargeUntil = 0
                    "want_frame" -> sendFrame()
                    "quiet" -> {
                        val j = try { JSONObject(text) } catch (_: Exception) { JSONObject() }
                        if (j.optBoolean("on")) quietOn(j.optInt("ack_ms", 0)) else quietOff(false)
                    }
                }
                js("window.onLive && window.onLive(" + JSONObject.quote(text) + ")")
                if (t == "bye") closeLocal()
            }
            override fun onMessage(webSocket: WebSocket, bytes: ByteString) {
                if (webSocket !== ws || paused) return
                if (System.currentTimeMillis() < bargeUntil) return
                lastOut = System.currentTimeMillis()
                out.offer(bytes.toByteArray())
            }
            override fun onFailure(webSocket: WebSocket, t: Throwable, response: Response?) {
                if (webSocket !== ws) return
                js("window.onLive && window.onLive(" + JSONObject.quote(JSONObject().put("type", "error")
                    .put("text", "Нет связи с компьютером: " + (t.message ?: t.javaClass.simpleName)).toString()) + ")")
                closeLocal()
            }
            override fun onClosed(webSocket: WebSocket, code: Int, reason: String) {
                if (webSocket === ws) closeLocal()
            }
        })
        return ""
    }

    fun send(json: String) { ws?.send(json) }

    private fun quietOn(ackMs: Int) {
        if (!active || quiet) return
        quiet = true
        Thread({
            // даём договорить короткое «Хорошо, думай», потом закрываем микрофон и отдаём его слову «Джарвис»
            val until = System.currentTimeMillis() + ackMs
            Thread.sleep(300)
            while (quiet && active && System.currentTimeMillis() < until + 1500 &&
                (System.currentTimeMillis() < until || speaking())) Thread.sleep(100)
            if (quiet && active && !paused) { stopAudio(); micFree(true) }
        }, "live-quiet").start()
    }

    private fun quietOff(tellServer: Boolean, by: String = "") {
        if (!quiet) return
        quiet = false
        if (tellServer) ws?.send(JSONObject().put("type", "quiet").put("on", false).put("by", by).toString())
        if (active && !paused) { micFree(false); startAudio() }
    }

    /** Позвали «Джарвис» или коснулись шара, пока он молчал. true — разбудили (больше ничего делать не надо). */
    fun wake(by: String): Boolean {
        if (!active || !quiet) return false
        quietOff(true, by)
        js("window.onLive && window.onLive('{\"type\":\"quiet\",\"on\":false,\"by\":\"$by\"}')")
        return true
    }

    /** Пауза на время тренажёров и чтения: микрофон отдаём другим, звук Джарвиса глушим. */
    fun pause(on: Boolean) {
        if (!active || paused == on) return
        paused = on
        ws?.send(JSONObject().put("type", "pause").put("on", on).toString())
        if (on) { stopAudio(); micFree(true) } else if (!quiet) { micFree(false); startAudio() }
    }

    fun stop() {
        if (!active) return
        try { ws?.send("{\"type\":\"stop\"}") } catch (_: Exception) {}
        try { ws?.close(1000, "stop") } catch (_: Exception) {}
        closeLocal()
    }

    private fun closeLocal() {
        if (!active) return
        active = false
        quiet = false
        ws = null
        stopAudio()
        micFree(true)
    }

    /** Перебить Джарвиса (голосом или касанием шара): сразу замолчать и слушать ребёнка. */
    fun barge(by: String): Boolean {
        if (!active || quiet || paused || !speaking()) return false
        bargeUntil = System.currentTimeMillis() + 30000   // до «interrupted» или конца ответа («turn»)
        flush()
        lastOut = 0
        ws?.send(JSONObject().put("type", "barge").put("by", by).toString())
        js("window.onLive && window.onLive('{\"type\":\"interrupted\",\"by\":\"$by\"}')")
        return true
    }

    fun speaking(): Boolean = System.currentTimeMillis().let { it - lastOut < 600 || it < playUntil } || out.isNotEmpty()

    private fun flush() {
        gen++
        out.clear()
        playUntil = 0
        outLevel = 0.0
        try { track?.pause(); track?.flush(); track?.play() } catch (_: Exception) {}
    }

    fun sendFrame() {
        val j = try { frame() } catch (_: Throwable) { null } ?: return
        ws?.send(JSONObject().put("type", "image").put("data", Base64.encodeToString(j, Base64.NO_WRAP)).toString())
    }

    private fun startVideo() {
        if (videoEvery <= 0) return
        Thread({
            Thread.sleep(3000)
            while (active) {
                if (!paused) sendFrame()
                var waited = 0
                while (active && waited < videoEvery * 1000) { Thread.sleep(500); waited += 500 }
            }
        }, "live-video").start()
    }

    // ------------------------------------------------------------------ звук
    @Synchronized private fun startAudio() {
        if (micOn || !active || paused || quiet) return
        val am = ctx.getSystemService(Context.AUDIO_SERVICE) as AudioManager
        oldMode = am.mode
        am.mode = AudioManager.MODE_IN_COMMUNICATION
        @Suppress("DEPRECATION")
        am.isSpeakerphoneOn = !am.isWiredHeadsetOn && !am.isBluetoothA2dpOn

        val inMin = AudioRecord.getMinBufferSize(IN_RATE, AudioFormat.CHANNEL_IN_MONO, AudioFormat.ENCODING_PCM_16BIT)
        val r = try {
            AudioRecord(MediaRecorder.AudioSource.VOICE_COMMUNICATION, IN_RATE, AudioFormat.CHANNEL_IN_MONO,
                AudioFormat.ENCODING_PCM_16BIT, maxOf(inMin, IN_RATE / 5 * 2))
        } catch (e: SecurityException) { null }
        if (r == null || r.state != AudioRecord.STATE_INITIALIZED) {
            r?.release()
            js("window.onLive && window.onLive('{\"type\":\"error\",\"text\":\"Микрофон занят или нет разрешения\"}')")
            return
        }
        rec = r
        // Только встроенный микрофон планшета: эхоподавление Android работает с ним, а микрофон USB-камеры слышит динамик
        // как обычный голос — и Gemini отвечает сам себе.
        try {
            val mic = am.getDevices(AudioManager.GET_DEVICES_INPUTS).firstOrNull { it.type == android.media.AudioDeviceInfo.TYPE_BUILTIN_MIC }
            if (mic != null) r.setPreferredDevice(mic)
        } catch (_: Exception) {}
        if (AcousticEchoCanceler.isAvailable()) aec = try { AcousticEchoCanceler.create(r.audioSessionId)?.apply { enabled = true } } catch (_: Exception) { null }
        if (NoiseSuppressor.isAvailable()) ns = try { NoiseSuppressor.create(r.audioSessionId)?.apply { enabled = true } } catch (_: Exception) { null }
        val outMin = AudioTrack.getMinBufferSize(OUT_RATE, AudioFormat.CHANNEL_OUT_MONO, AudioFormat.ENCODING_PCM_16BIT)
        track = AudioTrack.Builder()
            .setAudioAttributes(AudioAttributes.Builder().setUsage(AudioAttributes.USAGE_VOICE_COMMUNICATION)
                .setContentType(AudioAttributes.CONTENT_TYPE_SPEECH).build())
            .setAudioFormat(AudioFormat.Builder().setSampleRate(OUT_RATE).setEncoding(AudioFormat.ENCODING_PCM_16BIT)
                .setChannelMask(AudioFormat.CHANNEL_OUT_MONO).build())
            .setBufferSizeInBytes(maxOf(outMin, OUT_RATE)).setTransferMode(AudioTrack.MODE_STREAM).build()
        track?.play()
        micOn = true
        r.startRecording()
        val myRun = ++audioRun

        Thread({                                   // микрофон → компьютер, тишину не шлём
            val chunk = ByteArray(IN_RATE / 20 * 2)   // 50 мс
            val pre = ArrayDeque<ByteArray>()        // 0,4 с до начала речи
            var floor = 300.0; var loudUntil = 0L; var sending = false
            var over = 0; var echoGain = 0.35
            while (micOn && active && myRun == audioRun) {
                var got = 0
                while (micOn && got < chunk.size) {
                    val n = rec?.read(chunk, got, chunk.size - got) ?: -1
                    if (n <= 0) break
                    got += n
                }
                if (got <= 0) { Thread.sleep(20); continue }
                val buf = chunk.copyOf(got)
                var sum = 0.0
                var i = 0
                while (i + 1 < got) { val v = ((buf[i + 1].toInt() shl 8) or (buf[i].toInt() and 0xFF)).toShort().toDouble(); sum += v * v; i += 2 }
                val rms = Math.sqrt(sum / (got / 2).coerceAtLeast(1))
                val now = System.currentTimeMillis()
                // Пока Джарвис говорит, в микрофон попадает его же голос (эхо). Чтобы он не отвечал сам себе, звук не шлём,
                // но слушаем: если громкость заметно выше эха (эхо ≈ echoGain × громкость динамика) и держится ~0,25 с —
                // это ребёнок перебивает: Джарвис сразу замолкает, а речь ребёнка (вместе с началом) уходит в Gemini.
                val busy = now - lastOut < 800 || now < playUntil + 500 || out.isNotEmpty()
                if (!busy) {
                    if (rms < floor * 1.5) floor = floor * 0.97 + rms * 0.03 else floor = floor * 0.999 + rms * 0.001
                    floor = floor.coerceIn(80.0, 3000.0)
                    over = 0
                }
                if (busy && now >= loudUntil) {
                    val ol = outLevel
                    val echo = echoGain * ol
                    val need = maxOf(floor * 4.0, echo * 3.5, 900.0)
                    if (rms > need) over++ else {
                        over = 0
                        if (ol > 300) echoGain = (echoGain * 0.96 + (rms / ol) * 0.04).coerceIn(0.02, 1.5)
                    }
                    pre.addLast(buf); if (pre.size > 10) pre.removeFirst()
                    if (over >= 5 && barge("voice")) {
                        over = 0
                        loudUntil = now + 1500
                        sending = true
                        while (pre.isNotEmpty()) ws?.send(pre.removeFirst().toByteString())
                    }
                    continue
                }
                val need = floor * 2.6 + 150
                if (rms > need) loudUntil = now + 1300
                if (now < loudUntil) {
                    if (!sending) { sending = true; while (pre.isNotEmpty()) ws?.send(pre.removeFirst().toByteString()) }
                    ws?.send(buf.toByteString())
                } else {
                    if (sending) { sending = false; ws?.send("{\"type\":\"mic_off\"}") }
                    pre.addLast(buf); if (pre.size > 8) pre.removeFirst()
                }
            }
        }, "live-mic").start()

        Thread({                                   // ответ → динамик
            while (micOn && active && myRun == audioRun) {
                val b = try { out.poll(200, TimeUnit.MILLISECONDS) } catch (_: InterruptedException) { null } ?: continue
                val g = gen
                var sq = 0.0; var k = 0
                while (k + 1 < b.size) { val v = ((b[k + 1].toInt() shl 8) or (b[k].toInt() and 0xFF)).toShort().toDouble(); sq += v * v; k += 2 }
                val lvl = Math.sqrt(sq / (b.size / 2).coerceAtLeast(1))
                outLevel = maxOf(lvl, outLevel * 0.85)
                var off = 0
                while (micOn && off < b.size && g == gen) {
                    val n = track?.write(b, off, minOf(4800, b.size - off)) ?: -1
                    if (n <= 0) break
                    off += n
                    playUntil = System.currentTimeMillis() + 600
                }
            }
        }, "live-play").start()
    }

    @Synchronized private fun stopAudio() {
        if (!micOn) return
        micOn = false
        audioRun++
        gen++
        out.clear()
        try { rec?.stop() } catch (_: Exception) {}
        rec?.release(); rec = null
        aec?.release(); aec = null
        ns?.release(); ns = null
        try { track?.pause(); track?.flush() } catch (_: Exception) {}
        track?.release(); track = null
        val am = ctx.getSystemService(Context.AUDIO_SERVICE) as AudioManager
        am.mode = oldMode
        @Suppress("DEPRECATION")
        am.isSpeakerphoneOn = false
    }
}
