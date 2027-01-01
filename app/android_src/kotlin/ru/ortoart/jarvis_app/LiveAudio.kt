package ru.ortoart.jarvis_app

import android.content.Context
import android.media.AudioAttributes
import android.media.AudioFormat
import android.media.AudioManager
import android.media.AudioRecord
import android.media.AudioTrack
import android.media.MediaRecorder
import android.media.audiofx.AcousticEchoCanceler
import android.media.audiofx.NoiseSuppressor
import android.os.Handler
import android.os.Looper
import io.flutter.plugin.common.EventChannel
import java.util.concurrent.LinkedBlockingQueue

/**
 * Звук «Живого разговора» (Gemini Live), 05.12.2026.
 * Микрофон: 16 кГц, 16 бит, моно, источник VOICE_COMMUNICATION + эхоподавление — Джарвис не слышит сам себя,
 * поэтому его можно перебивать голосом. Кусочки по 100 мс уходят во Flutter (EventChannel "jarvis/live_mic").
 * Динамик: 24 кГц, 16 бит, моно, поток (AudioTrack) — играет то, что присылает Gemini; flush() — замолчать сразу.
 */
class LiveAudio(private val ctx: Context) : EventChannel.StreamHandler {
    companion object { const val IN_RATE = 16000; const val OUT_RATE = 24000 }

    private val main = Handler(Looper.getMainLooper())
    private var sink: EventChannel.EventSink? = null
    @Volatile private var running = false
    private var rec: AudioRecord? = null
    private var aec: AcousticEchoCanceler? = null
    private var ns: NoiseSuppressor? = null
    private var track: AudioTrack? = null
    private val out = LinkedBlockingQueue<ByteArray>()
    @Volatile private var gen = 0
    private var oldMode = AudioManager.MODE_NORMAL
    private var oldSpeaker = false

    override fun onListen(arguments: Any?, events: EventChannel.EventSink?) { sink = events }
    override fun onCancel(arguments: Any?) { sink = null }

    fun start(): Boolean {
        if (running) return true
        val am = ctx.getSystemService(Context.AUDIO_SERVICE) as AudioManager
        oldMode = am.mode
        @Suppress("DEPRECATION")
        oldSpeaker = am.isSpeakerphoneOn
        am.mode = AudioManager.MODE_IN_COMMUNICATION
        @Suppress("DEPRECATION")
        if (!am.isWiredHeadsetOn && !am.isBluetoothScoOn && !am.isBluetoothA2dpOn) am.isSpeakerphoneOn = true

        val inMin = AudioRecord.getMinBufferSize(IN_RATE, AudioFormat.CHANNEL_IN_MONO, AudioFormat.ENCODING_PCM_16BIT)
        val r = try {
            AudioRecord(MediaRecorder.AudioSource.VOICE_COMMUNICATION, IN_RATE, AudioFormat.CHANNEL_IN_MONO,
                AudioFormat.ENCODING_PCM_16BIT, maxOf(inMin, IN_RATE / 5 * 2))
        } catch (e: SecurityException) { return false }
        if (r.state != AudioRecord.STATE_INITIALIZED) { r.release(); return false }
        rec = r
        if (AcousticEchoCanceler.isAvailable()) aec = try { AcousticEchoCanceler.create(r.audioSessionId)?.apply { enabled = true } } catch (_: Exception) { null }
        if (NoiseSuppressor.isAvailable()) ns = try { NoiseSuppressor.create(r.audioSessionId)?.apply { enabled = true } } catch (_: Exception) { null }

        val outMin = AudioTrack.getMinBufferSize(OUT_RATE, AudioFormat.CHANNEL_OUT_MONO, AudioFormat.ENCODING_PCM_16BIT)
        track = AudioTrack.Builder()
            .setAudioAttributes(AudioAttributes.Builder()
                .setUsage(AudioAttributes.USAGE_VOICE_COMMUNICATION)
                .setContentType(AudioAttributes.CONTENT_TYPE_SPEECH).build())
            .setAudioFormat(AudioFormat.Builder().setSampleRate(OUT_RATE)
                .setEncoding(AudioFormat.ENCODING_PCM_16BIT).setChannelMask(AudioFormat.CHANNEL_OUT_MONO).build())
            .setBufferSizeInBytes(maxOf(outMin, OUT_RATE)) // ~0,5 с
            .setTransferMode(AudioTrack.MODE_STREAM)
            .build()
        track?.play()
        running = true
        r.startRecording()

        Thread({                                      // микрофон → Flutter
            val buf = ByteArray(IN_RATE / 10 * 2)      // 100 мс
            while (running) {
                var got = 0
                while (running && got < buf.size) {
                    val n = rec?.read(buf, got, buf.size - got) ?: -1
                    if (n <= 0) break
                    got += n
                }
                if (got > 0) {
                    val chunk = buf.copyOf(got)
                    main.post { sink?.success(chunk) }
                }
            }
        }, "live-mic").start()

        Thread({                                      // ответ Gemini → динамик
            while (running) {
                val b = try { out.poll(200, java.util.concurrent.TimeUnit.MILLISECONDS) } catch (_: InterruptedException) { null } ?: continue
                val g = gen
                var off = 0
                while (running && off < b.size && g == gen) {
                    val n = track?.write(b, off, minOf(4800, b.size - off)) ?: -1
                    if (n <= 0) break
                    off += n
                }
            }
        }, "live-play").start()
        return true
    }

    fun play(bytes: ByteArray) { if (running) out.offer(bytes) }

    /** Вас перебили или Gemini замолчал: выбросить всё, что ещё не прозвучало. */
    fun flush() {
        gen++
        out.clear()
        try { track?.pause(); track?.flush(); track?.play() } catch (_: Exception) {}
    }

    /** Сколько ещё звучит (мс) — чтобы шар знал, говорит ли Джарвис. */
    fun pendingMs(): Int {
        if (track == null) return 0
        val queued = out.sumOf { it.size } / 2
        return (queued * 1000 / OUT_RATE)
    }

    fun stop() {
        if (!running) return
        running = false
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
        am.isSpeakerphoneOn = oldSpeaker
    }
}
