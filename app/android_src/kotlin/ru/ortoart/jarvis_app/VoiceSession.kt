package ru.ortoart.jarvis_app

import android.content.Context
import android.content.Intent
import android.media.AudioAttributes
import android.media.MediaPlayer
import android.os.Bundle
import android.os.Handler
import android.os.Looper
import android.speech.RecognitionListener
import android.speech.RecognizerIntent
import android.speech.SpeechRecognizer
import android.speech.tts.TextToSpeech
import android.util.Base64
import org.json.JSONArray
import org.json.JSONObject
import java.io.File
import java.net.HttpURLConnection
import java.net.URL
import java.util.Calendar
import java.util.Locale

/**
 * Разговор без открытия приложения: шар поверх экрана слушает команду, спрашивает Джарвиса,
 * отвечает его голосом, выполняет действия на телефоне и ещё несколько секунд ждёт следующий вопрос.
 * Пока Джарвис говорит, его можно перебить голосом (Barge): «короче», «продолжай», «стоп» или сразу новый вопрос.
 */
class VoiceSession(private val ctx: Context, private val done: () -> Unit) {

    companion object {
        @Volatile var active: VoiceSession? = null

        fun creds(ctx: Context): Pair<String, String> {
            val p = ctx.getSharedPreferences("jarvis_native", Context.MODE_PRIVATE)
            return (p.getString("base", "") ?: "") to (p.getString("token", "") ?: "")
        }

        fun saveCreds(ctx: Context, base: String, token: String) {
            ctx.getSharedPreferences("jarvis_native", Context.MODE_PRIVATE).edit()
                .putString("base", base).putString("token", token).apply()
        }

        private const val FRESH_MS = 15 * 60_000L       // «продолжай» и «повтори» относятся к недавнему ответу
    }

    private val main = Handler(Looper.getMainLooper())
    private val orb = OrbOverlay(ctx, onTap = { openApp() }, onOutside = { cancel() },
        onLong = { cancel(); Circle.start(ctx, 700) })            // долгое нажатие на шар — «Обвести»
    private var stt: SpeechRecognizer? = null
    private var player: MediaPlayer? = null
    private var tts: TextToSpeech? = null
    private var cancelled = false
    private var finished = false
    private var barge: Barge? = null
    private var turn = 0                            // растёт с каждой новой речью: опоздавшие события прежней не слушаем
    private var full = ""                           // последний ответ вслух
    private var toldAt = 0L
    private var cut: String? = null                 // что не дозвучало, когда перебили
    private var falseHits = 0                       // перебили, а слов не оказалось: дальше верим только имени и командам

    private val prefs get() = ctx.getSharedPreferences("FlutterSharedPreferences", Context.MODE_PRIVATE)
    private val cfg: JSONObject by lazy { try { JSONObject(prefs.getString("flutter.voice_cfg", "{}") ?: "{}") } catch (_: Exception) { JSONObject() } }

    /** Поздно вечером и ночью — тише: часы и громкость те же, что на компьютере. */
    private fun loud(): Float {
        val e = if (cfg.has("evening")) cfg.optJSONArray("evening") else JSONArray(listOf(22, 7))
        if (e == null || e.length() != 2) return 1f
        val from = e.optInt(0); val to = e.optInt(1); val h = Calendar.getInstance().get(Calendar.HOUR_OF_DAY)
        val night = if (from > to) h >= from || h < to else h in from until to
        return if (night) cfg.optDouble("evening_volume", 0.6).toFloat().coerceIn(0.2f, 1f) else 1f
    }

    private var rate: Float
        get() = (prefs.getString("flutter.voice_rate", "1") ?: "1").toFloatOrNull()?.coerceIn(0.7f, 1.4f) ?: 1f
        set(v) { prefs.edit().putString("flutter.voice_rate", "%.2f".format(Locale.US, v.coerceIn(0.7f, 1.4f))).apply() }

    // ------------------------------------------------------------ начало
    fun start() {
        active = this
        orb.show()
        orb.state(OrbOverlay.State.LISTEN)
        orb.text("Слушаю…")
        listen()
    }

    /** [follow] — после ответа: молчание значит, что вопросов больше нет, и шар просто гаснет. */
    private fun listen(follow: Boolean = false) {
        if (cancelled || finished) return
        try { stt?.destroy() } catch (_: Exception) {}
        if (!SpeechRecognizer.isRecognitionAvailable(ctx)) { finish("Распознавание речи недоступно", 2500); return }
        val r = SpeechPick.create(ctx)   // настоящий распознаватель, а не «помощник» Джарвиса
        stt = r
        r.setRecognitionListener(object : RecognitionListener {
            override fun onReadyForSpeech(params: Bundle?) {}
            override fun onBeginningOfSpeech() {}
            override fun onRmsChanged(rmsdB: Float) {}
            override fun onBufferReceived(buffer: ByteArray?) {}
            override fun onEndOfSpeech() { orb.state(OrbOverlay.State.THINK) }
            override fun onError(error: Int) {
                if (follow) { finish(null, 300); return }
                finish(if (error == SpeechRecognizer.ERROR_NO_MATCH || error == SpeechRecognizer.ERROR_SPEECH_TIMEOUT)
                    "Не расслышал" else "Микрофон занят — попробуйте ещё раз", 1500)
            }
            override fun onResults(results: Bundle?) {
                val text = results?.getStringArrayList(SpeechRecognizer.RESULTS_RECOGNITION)?.firstOrNull()?.trim() ?: ""
                if (text.isNotEmpty()) heard(text, follow) else if (follow) finish(null, 300) else finish("Не расслышал", 1500)
            }
            override fun onPartialResults(partial: Bundle?) {
                partial?.getStringArrayList(SpeechRecognizer.RESULTS_RECOGNITION)?.firstOrNull()?.let { if (it.isNotBlank()) orb.text(it) }
            }
            override fun onEvent(eventType: Int, params: Bundle?) {}
        })
        val i = Intent(RecognizerIntent.ACTION_RECOGNIZE_SPEECH)
            .putExtra(RecognizerIntent.EXTRA_LANGUAGE_MODEL, RecognizerIntent.LANGUAGE_MODEL_FREE_FORM)
            .putExtra(RecognizerIntent.EXTRA_LANGUAGE, "ru-RU")
            .putExtra(RecognizerIntent.EXTRA_PARTIAL_RESULTS, true)
            .putExtra(RecognizerIntent.EXTRA_SPEECH_INPUT_COMPLETE_SILENCE_LENGTH_MILLIS, 3500L)
            .putExtra(RecognizerIntent.EXTRA_SPEECH_INPUT_POSSIBLY_COMPLETE_SILENCE_LENGTH_MILLIS, 3000L)
            .putExtra(RecognizerIntent.EXTRA_PREFER_OFFLINE, !Net.online(ctx))
        r.startListening(i)
    }

    // ------------------------------------------------------------ команда
    /** Фраза после ответа или поверх него: сначала команды самому разговору, остальное — вопрос. */
    private fun heard(text: String, talk: Boolean) {
        if (cancelled) return
        val fresh = full.isNotEmpty() && System.currentTimeMillis() - toldAt < FRESH_MS
        val kind = if (talk || fresh) Talk.command(text) else null
        when {
            kind == "hush" && talk -> finish(null, 0)
            kind == null || kind == "hush" || !fresh || (kind == "go" && cut == null) -> handle(text)
            kind == "brief" -> handle(Talk.BRIEF)
            else -> {
                when (kind) { "slow" -> rate -= 0.15f; "fast" -> rate += 0.15f; "even" -> rate = 1f }
                val rest = if (kind == "again") null else cut
                say(rest?.ifEmpty { null } ?: full, null)
            }
        }
    }

    private fun handle(text: String) {
        if (Regex("(что|чего) (у меня )?на экране|обвед[иь]|выдели (текст|на экране)|прочитай (с )?экран|скопируй (текст )?с экрана",
                RegexOption.IGNORE_CASE).containsMatchIn(text)) {
            finish(null, 0)
            Circle.start(ctx, 700)
            return
        }
        orb.text("«$text»")
        orb.state(OrbOverlay.State.THINK)
        Thread {
            val offline = !Net.online(ctx)
            val local = LocalCommands.run(ctx, text, offline)
            if (local != null) { main.post { say(local, null) }; return@Thread }
            if (offline) { main.post { say(LocalCommands.OFFLINE_HELP, null) }; return@Thread }
            try {
                val r = ask(text)
                main.post { reply(r) }
            } catch (e: Exception) {
                main.post { say("Нет связи с Джарвисом", null) }
            }
        }.start()
    }

    private fun call(method: String, params: JSONObject, timeoutSec: Int): JSONObject {
        val (base, token) = creds(ctx)
        if (base.isEmpty() || token.isEmpty()) throw IllegalStateException("не привязан")
        val c = URL("$base/api/call").openConnection() as HttpURLConnection
        c.requestMethod = "POST"; c.doOutput = true
        c.connectTimeout = 15000; c.readTimeout = timeoutSec * 1000
        c.setRequestProperty("Content-Type", "application/json; charset=utf-8")
        c.setRequestProperty("Authorization", "Bearer $token")
        c.outputStream.use { it.write(JSONObject().put("method", method).put("params", params).toString().toByteArray()) }
        val body = (if (c.responseCode < 400) c.inputStream else c.errorStream).bufferedReader().readText()
        if (c.responseCode >= 400) throw IllegalStateException(body)
        val j = JSONObject(body)
        return j.optJSONObject("result") ?: JSONObject()
    }

    private fun ask(text: String) = call("ask", JSONObject().put("text", text).put("phone", true).put("spoken", true), 240)

    private fun reply(r: JSONObject) {
        if (cancelled) return
        val shown = r.optString("reply").trim()
        val speech = r.optString("speech").trim().ifEmpty { shown }
        val long = r.optString("screen").isNotBlank() || r.optString("agent").isNotBlank()
        orb.text(if (long) "$shown\n(подробности — в приложении)" else shown)
        say(speech, r.optJSONArray("phone"))
    }

    // ------------------------------------------------------------ голос
    private fun say(text: String, actions: JSONArray?) {
        if (cancelled) return
        val my = ++turn
        if (full != text && !full.endsWith(text)) full = text
        toldAt = System.currentTimeMillis()
        cut = null
        orb.text(text.take(200))
        orb.state(OrbOverlay.State.SPEAK)
        Thread {
            val audio = if (!Net.online(ctx)) null else try {
                val r = call("tts", JSONObject().put("text", text), 60)
                Base64.decode(r.optString("audio"), Base64.DEFAULT)
            } catch (_: Exception) { null }
            main.post {
                if (cancelled || my != turn) return@post
                val end = {
                    if (my == turn && barge?.let { it.heardYou } != true) {
                        toldAt = System.currentTimeMillis()
                        barge?.stop(); barge = null
                        after(actions) { if (follow()) { orb.text("Можно спросить ещё"); orb.state(OrbOverlay.State.LISTEN); listen(true) } else finish(null, 1200) }
                    }
                }
                barge?.stop()
                barge = Barge(ctx, 2500, falseHits >= 2) { what, d -> if (my == turn) interrupted(what, d, text, actions) }
                    .takeIf { it.start() }?.also { it.say(text) }
                if (audio != null && audio.size > 200) play(audio, end) else speakLocal(text, end)
            }
        }.start()
    }

    private fun follow() = !cancelled && prefs.getBoolean("flutter.voice_follow", true) && Net.online(ctx) &&
        !(ctx.getSystemService(Context.AUDIO_SERVICE) as android.media.AudioManager).isMusicActive

    /** Заговорили поверх Джарвиса: он замолкает сразу, а что сказано, решаем, когда вы закончите. */
    private fun interrupted(what: String, d: Map<String, Any?>, text: String, actions: JSONArray?) {
        if (cancelled) return
        when (what) {
            "hit" -> {
                val p = player
                // место, где перебили: по доле прозвучавшего, с начала фразы
                val part = try { if (p != null && p.duration > 0) p.currentPosition.toDouble() / p.duration else 0.0 } catch (_: Exception) { 0.0 }
                val at = text.take((text.length * part).toInt()).lastIndexOfAny(charArrayOf('.', '!', '?', '\n'))
                cut = text.substring(if (at < 0) 0 else at + 1).trim()
                try { p?.stop(); p?.release() } catch (_: Exception) {}
                player = null
                try { tts?.stop() } catch (_: Exception) {}
                orb.state(OrbOverlay.State.LISTEN)
                orb.text("Слушаю…")
            }
            "partial" -> (d["text"] as? String)?.let { if (it.isNotBlank()) orb.text(it) }
            "end" -> {
                val b = barge
                barge = null
                turn++
                orb.state(OrbOverlay.State.THINK)
                val rough = d["text"] as? String ?: ""
                val known = d["command"] != null || Talk.afterName(rough)?.isEmpty() == true
                Thread {
                    val exact = if (known) rough else try {
                        val f = File(d["path"] as? String ?: "")
                        val t = call("stt", JSONObject().put("file", upload(f.readBytes(), "фраза.wav")), 60).optString("text").trim()
                        f.delete()
                        (b?.clean(t) ?: t).ifEmpty { rough }
                    } catch (_: Exception) { rough }
                    main.post {
                        val said = Talk.afterName(exact) ?: exact
                        val next = {
                            when {
                                said.isNotBlank() -> heard(said, true)
                                exact.isNotBlank() -> { orb.state(OrbOverlay.State.LISTEN); orb.text("Слушаю…"); listen() }   // только имя
                                else -> { falseHits++; say(cut?.ifEmpty { null } ?: text, null) }                            // показалось — досказываем
                            }
                        }
                        // действия ответа выполняем, даже если его перебили; «стоп» и «отмена» их отменяют
                        if (actions == null || Talk.command(said) == "hush") next() else after(actions, true) { next() }
                    }
                }.start()
            }
        }
    }

    private fun play(bytes: ByteArray, then: () -> Unit) {
        try {
            val f = File(ctx.cacheDir, "orb-say.audio"); f.writeBytes(bytes)
            val p = MediaPlayer()
            player = p
            p.setAudioAttributes(AudioAttributes.Builder().setUsage(AudioAttributes.USAGE_ASSISTANT)
                .setContentType(AudioAttributes.CONTENT_TYPE_SPEECH).build())
            p.setDataSource(f.absolutePath)
            p.setOnCompletionListener { it.release(); player = null; then() }
            p.setOnErrorListener { mp, _, _ -> mp.release(); player = null; then(); true }
            p.setVolume(loud(), loud())
            p.prepare()
            if (rate != 1f) try { p.playbackParams = p.playbackParams.setSpeed(rate) } catch (_: Exception) {}
            p.start()
        } catch (_: Exception) { then() }
    }

    private fun speakLocal(text: String, then: () -> Unit) {
        var t: TextToSpeech? = null
        t = TextToSpeech(ctx) { st ->
            if (st != TextToSpeech.SUCCESS) { then(); return@TextToSpeech }
            t?.language = Locale("ru", "RU")
            t?.setSpeechRate(rate)
            t?.setOnUtteranceProgressListener(object : android.speech.tts.UtteranceProgressListener() {
                override fun onStart(id: String?) {}
                override fun onDone(id: String?) { main.post { t?.shutdown(); then() } }
                @Deprecated("") override fun onError(id: String?) { main.post { t?.shutdown(); then() } }
            })
            t?.speak(text, TextToSpeech.QUEUE_FLUSH, Bundle().apply { putFloat(TextToSpeech.Engine.KEY_PARAM_VOLUME, loud()) }, "orb")
        }
        tts = t
    }

    // ------------------------------------------------------------ действия на телефоне
    /** [always] — вас уже ждёт следующая фраза: после действий сразу [then]. Иначе [then] только если действий не было. */
    private fun after(actions: JSONArray?, always: Boolean = false, then: () -> Unit) {
        if (cancelled) return
        if (actions == null || actions.length() == 0) { then(); return }
        orb.state(OrbOverlay.State.THINK)
        Thread {
            val pa = PhoneActions(ctx)
            val results = mutableListOf<String>()
            val shown = mutableListOf<String>()
            var needApp = false
            for (i in 0 until actions.length()) {
                val a = actions.optJSONObject(i) ?: continue
                val name = a.optString("action")
                val args = a.optJSONArray("args")?.let { arr -> (0 until arr.length()).map { arr.optString(it) } } ?: emptyList()
                when (name) {
                    "tg_voice" -> shown.add(tgVoice(args.firstOrNull() ?: ""))
                    "download", "clip_to_pc", "clip_from_pc" -> needApp = true
                    else -> {
                        val r = pa.run(name, args)
                        if (r.text.isNotBlank()) shown.add(r.text)
                        r.result?.let { if (it.isNotBlank()) results.add(it) }
                    }
                }
            }
            if (always) { main.post { then() }; return@Thread }
            if (needApp) main.post { openApp() }
            if (results.isNotEmpty()) {
                try {
                    val r2 = ask("[Результат с телефона]\n" + results.joinToString("\n"))
                    main.post { reply(r2) }
                } catch (_: Exception) { main.post { finish(shown.joinToString("\n"), 2500) } }
            } else main.post { finish(shown.joinToString("\n").ifBlank { null }, 1800) }
        }.start()
    }

    /** Голосовое в Telegram: сигнал → запись до паузы → на компьютер → в Telegram от вашего имени. */
    private fun tgVoice(who: String): String {
        if (who.isBlank()) return "Не понял, кому голосовое"
        main.post { orb.text("Говорите — запишу голосовое для «$who»"); orb.state(OrbOverlay.State.LISTEN) }
        val path = try { PhoneActions(ctx).recordVoice(120) } catch (_: Exception) { null } ?: return "Не услышал сообщение"
        main.post { orb.state(OrbOverlay.State.THINK); orb.text("Отправляю…") }
        return try {
            val f = File(path)
            val id = upload(f.readBytes(), "голосовое.ogg")
            f.delete()
            call("tg_voice", JSONObject().put("to", who).put("file", id), 120).optString("text", "Голосовое отправлено")
        } catch (e: Exception) { "Голосовое не отправилось" }
    }

    /** Файл на компьютер кусочками: посредник пропускает небольшие сообщения. Возвращает номер файла. */
    private fun upload(bytes: ByteArray, name: String): String {
        val uid = java.util.UUID.randomUUID().toString().replace("-", "").take(16)
        val chunk = 45000
        val total = maxOf(1, (bytes.size + chunk - 1) / chunk)
        var id = ""
        for (seq in 0 until total) {
            val part = bytes.copyOfRange(seq * chunk, minOf(bytes.size, (seq + 1) * chunk))
            val r = call("upload", JSONObject().put("id", uid).put("name", name).put("seq", seq)
                .put("total", total).put("data", Base64.encodeToString(part, Base64.NO_WRAP)), 60)
            if (r.has("id")) id = r.optString("id")
        }
        return id
    }

    // ------------------------------------------------------------ конец
    private fun openApp() {
        ctx.startActivity(Intent(ctx, MainActivity::class.java).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK or Intent.FLAG_ACTIVITY_SINGLE_TOP))
        finish(null, 0)
    }

    fun cancel() {
        cancelled = true
        try { player?.stop(); player?.release() } catch (_: Exception) {}
        player = null
        try { tts?.stop(); tts?.shutdown() } catch (_: Exception) {}
        finish(null, 0)
    }

    private fun finish(text: String?, delay: Long) {
        if (finished) return
        finished = true
        turn++
        barge?.stop(); barge = null
        try { stt?.destroy() } catch (_: Exception) {}
        stt = null
        if (text != null) { orb.text(text); orb.state(OrbOverlay.State.DONE) }
        orb.hide(if (text != null) maxOf(delay, 1500) else delay)
        main.postDelayed({ active = null; done() }, (if (text != null) maxOf(delay, 1500) else delay) + 400)
    }
}

/** Мгновенные команды прямо на телефоне — то же, что в приложении, но без него. */
object LocalCommands {
    private val wake = Regex("^\\s*(?:джарвис|жарвис|джервис)[\\s,.!]*", RegexOption.IGNORE_CASE)

    const val OFFLINE_HELP = "Без интернета умею: позвонить, открыть паркинг, домой, на работу, перезвонить, будильник, таймер, фонарик, музыка, громкость, " +
        "беззвучный, не беспокоить, пропущенные, заряд, время и дата."

    /** offline = нет интернета: не отдаём команду компьютеру, а честно говорим, что не вышло. */
    fun run(ctx: Context, input: String, offline: Boolean = false): String? {
        var t = RuNumbers.digits(input.lowercase().replace('ё', 'е').replace(wake, "").trim().trimEnd('.', '!', '?'))
        t = t.replace(Regex("^(пожалуйста|будь добр)\\s+"), "")
        if (t.isEmpty()) return null
        val pa = PhoneActions(ctx)
        fun act(a: String, args: List<String>, fallback: Boolean = false): String? {
            val r = pa.run(a, args)
            return if (!r.ok && fallback && !offline) null else (r.result ?: r.text)
        }
        // маршруты: «домой», «на работу», «маршрут до …» — Яндекс Навигатор (или навигатор на экране машины)
        if (Regex("^(?:поехали |едем |маршрут |построй маршрут |веди |вези )?(?:домой|до дома)$").matches(t)) return act("navigate", listOf("дом"))
        if (Regex("^(?:поехали |едем |маршрут |построй маршрут |веди |вези )?(?:на работу|в клинику|до работы|до клиники)$").matches(t))
            return act("navigate", listOf("работа"))
        Regex("^(?:построй |проложи )?маршрут (?:до|в|на|к) (.+)$|^(?:поехали|едем|веди|вези|отвези) (?:до|в|на|к) (.+)$").find(t)?.let { m ->
            return act("navigate", listOf(m.groupValues[1].ifEmpty { m.groupValues[2] }))
        }
        if (Regex("^(?:беззвучн\\S*(?: режим)?|выключи звук(?: телефона)?)$").matches(t)) return act("ringer", listOf("silent"))
        if (Regex("^(?:режим )?вибраци\\S*$").matches(t)) return act("ringer", listOf("vibrate"))
        if (Regex("^(?:включи звук(?: телефона)?|обычный режим)$").matches(t)) return act("ringer", listOf("normal"))
        if (Regex("^(?:включи )?(?:режим )?не беспокоить$").matches(t)) return act("dnd", listOf("on"))
        if (Regex("^(?:выключи|отключи) (?:режим )?не беспокоить$").matches(t)) return act("dnd", listOf("off"))
        if (Regex("^(?:какие |есть )?пропущенн\\S*(?: звонки| вызовы)?$|^кто (?:мне )?звонил$").matches(t)) return act("missed", emptyList())
        if (Regex("^(?:кто (?:у меня )?в избранн\\S*|избранн\\S*(?: контакты)?)$").matches(t)) return act("favorites", emptyList())
        if (Regex("^(?:какое (?:сегодня )?число|какой (?:сегодня )?день|какая (?:сегодня )?дата)$").matches(t)) {
            val c = Calendar.getInstance()
            val m = listOf("января", "февраля", "марта", "апреля", "мая", "июня", "июля", "августа", "сентября", "октября", "ноября", "декабря")
            val w = listOf("воскресенье", "понедельник", "вторник", "среда", "четверг", "пятница", "суббота")
            return "Сегодня ${w[c.get(Calendar.DAY_OF_WEEK) - 1]}, ${c.get(Calendar.DAY_OF_MONTH)} ${m[c.get(Calendar.MONTH)]}"
        }
        Regex("^(?:поставь|заведи|установи|включи)?\\s*будильник\\s+на\\s+(\\d{1,2})(?:[:\\s.](\\d{2}))?\\s*(утра|вечера|дня|ночи)?(?:\\s+(.+))?$").find(t)?.let { m ->
            var h = m.groupValues[1].toInt(); val mm = m.groupValues[2].ifEmpty { "0" }.toInt()
            if ((m.groupValues[3] == "вечера" || m.groupValues[3] == "дня") && h < 12) h += 12
            val rest = m.groupValues[4]
            return act("alarm", listOf("%d:%02d".format(h, mm), "", if (Regex("будн|выходн|кажд").containsMatchIn(rest)) rest else ""))
        }
        Regex("^(?:поставь|заведи|засеки|включи)?\\s*таймер\\s+на\\s+(\\d+|полчаса|час|минуту)\\s*(секунд\\S*|минут\\S*|час\\S*)?(?:\\s+(.+))?$").find(t)?.let { m ->
            val n = m.groupValues[1]; val u = m.groupValues[2]
            val sec = when (n) { "полчаса" -> 1800; "час" -> 3600; "минуту" -> 60
                else -> n.toInt().let { if (u.startsWith("сек")) it else if (u.startsWith("час")) it * 3600 else it * 60 } }
            return act("timer", listOf("$sec", m.groupValues[3]))
        }
        Regex("^(?:позвони|набери|звони|вызови)\\s+(.+)$").find(t)?.let { m ->
            if (!Regex("телеграм|ватсап|whatsapp|telegram").containsMatchIn(t)) act("call", listOf(m.groupValues[1]), true)?.let { return it }
        }
        if (Regex("^перезвони(?:\\s+(?:последнему|тому кто звонил))?$").matches(t)) return act("callback", emptyList())
        if (Regex("^(?:включи\\s+)?фонарик$").matches(t)) return act("flashlight", listOf("on"))
        if (Regex("^(?:выключи|погаси)\\s+фонарик$").matches(t)) return act("flashlight", listOf("off"))
        if (Regex("^(?:пауза|стоп|останови музыку|поставь на паузу)$").matches(t)) return act("media", listOf("pause"))
        if (Regex("^(?:играй|продолжи|включи музыку|воспроизведи)$").matches(t)) return act("media", listOf("play"))
        if (Regex("^(?:следующ\\S+(?: трек| песн\\S+)?|дальше|переключи(?: трек| песню)?)$").matches(t)) return act("media", listOf("next"))
        if (Regex("^(?:предыдущ\\S+(?: трек| песн\\S+)?|назад|верни(?: трек| песню)?)$").matches(t)) return act("media", listOf("prev"))
        if (Regex("^(?:громче|прибавь(?: звук| громкость)?|сделай громче)$").matches(t)) return act("volume", listOf("up"))
        if (Regex("^(?:тише|убавь(?: звук| громкость)?|сделай тише)$").matches(t)) return act("volume", listOf("down"))
        Regex("^громкость\\s+(?:на\\s+)?(\\d{1,3})").find(t)?.let { return act("volume", listOf(it.groupValues[1])) }
        if (Regex("^(?:сколько\\s+)?(?:заряд\\S*|батаре\\S+)(?:\\s+телефона)?$|^сколько заряда").containsMatchIn(t)) return act("battery", emptyList())
        if (Regex("^(?:который час|сколько времени|сколько сейчас времени)$").matches(t)) {
            val c = Calendar.getInstance()
            return "Сейчас %d:%02d".format(c.get(Calendar.HOUR_OF_DAY), c.get(Calendar.MINUTE))
        }
        // паркинг: шлагбаум открывается звонком на номер «Паркинг Зверева» — без интернета и ПК
        if (Regex("^(?:открой|открыть|открывай|подними)\\s+(?:мне\\s+)?(?:паркинг|парковку|шлагбаум|ворота)(?:\\s+.*)?$").matches(t))
            act("call", listOf("Паркинг Зверева"), true)?.let { return it }
        Regex("^(?:открой|запусти|включи)\\s+(?:приложение\\s+)?(.+)$").find(t)?.let { m ->
            if (!Regex("компьютер|окно|папк|файл|отчет|сайт|телевизор|на тв").containsMatchIn(t)) act("open", listOf(m.groupValues[1]), true)?.let { return it }
        }
        return null
    }
}

/** Есть ли сейчас интернет. */
object Net {
    fun online(ctx: Context): Boolean = try {
        val cm = ctx.getSystemService(android.net.ConnectivityManager::class.java)
        val caps = cm.getNetworkCapabilities(cm.activeNetwork)
        caps != null && caps.hasCapability(android.net.NetworkCapabilities.NET_CAPABILITY_INTERNET) &&
            caps.hasCapability(android.net.NetworkCapabilities.NET_CAPABILITY_VALIDATED)
    } catch (_: Exception) { true }
}

/** Распознавание без интернета пишет числа словами: «будильник на семь тридцать» → «будильник на 7 30». */
object RuNumbers {
    private val units = mapOf("ноль" to 0, "один" to 1, "одна" to 1, "одну" to 1, "два" to 2, "две" to 2, "три" to 3,
        "четыре" to 4, "пять" to 5, "шесть" to 6, "семь" to 7, "восемь" to 8, "девять" to 9)
    private val teens = mapOf("десять" to 10, "одиннадцать" to 11, "двенадцать" to 12, "тринадцать" to 13,
        "четырнадцать" to 14, "пятнадцать" to 15, "шестнадцать" to 16, "семнадцать" to 17, "восемнадцать" to 18,
        "девятнадцать" to 19)
    private val tens = mapOf("двадцать" to 20, "тридцать" to 30, "сорок" to 40, "пятьдесят" to 50,
        "шестьдесят" to 60, "семьдесят" to 70, "восемьдесят" to 80, "девяносто" to 90, "сто" to 100)

    fun digits(text: String): String {
        val w = text.split(Regex("\\s+")).filter { it.isNotEmpty() }
        val out = mutableListOf<String>()
        var i = 0
        while (i < w.size) {
            val x = w[i]
            when {
                tens.containsKey(x) -> {
                    val u = w.getOrNull(i + 1)?.let { units[it] }
                    if (u != null && u > 0 && tens[x]!! < 100) { out.add("${tens[x]!! + u}"); i += 2; continue }
                    out.add("${tens[x]}")
                }
                teens.containsKey(x) -> out.add("${teens[x]}")
                units.containsKey(x) -> out.add("${units[x]}")
                else -> out.add(x)
            }
            i++
        }
        // «семь ноль ноль» → «7 00»
        return out.joinToString(" ").replace(Regex("(\\d{1,2}) 0 0\\b"), "$1 00").replace(Regex("(\\d{1,2}) 0 (\\d)\\b"), "$1 0$2")
    }
}
