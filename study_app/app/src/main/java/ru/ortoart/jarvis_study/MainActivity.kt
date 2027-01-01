package ru.ortoart.jarvis_study

import android.Manifest
import android.annotation.SuppressLint
import android.app.Activity
import android.app.AlertDialog
import android.content.Context
import android.content.Intent
import android.content.SharedPreferences
import android.content.pm.PackageManager
import android.graphics.Color
import android.graphics.SurfaceTexture
import android.graphics.drawable.GradientDrawable
import android.hardware.usb.UsbManager
import android.os.Build
import android.os.Bundle
import android.os.Handler
import android.os.Looper
import android.speech.RecognitionListener
import android.speech.RecognizerIntent
import android.speech.SpeechRecognizer
import android.speech.tts.TextToSpeech
import android.speech.tts.UtteranceProgressListener
import android.text.InputType
import android.util.Base64
import android.util.TypedValue
import android.view.Gravity
import android.view.TextureView
import android.view.ViewGroup
import android.view.WindowManager
import android.webkit.JavascriptInterface
import android.webkit.WebResourceError
import android.webkit.WebResourceRequest
import android.webkit.WebView
import android.webkit.WebViewClient
import android.widget.Button
import android.widget.EditText
import android.widget.FrameLayout
import android.widget.LinearLayout
import android.widget.ScrollView
import android.widget.SeekBar
import android.widget.Switch
import android.widget.TextView
import android.widget.Toast
import org.json.JSONObject
import java.net.DatagramPacket
import java.net.DatagramSocket
import java.net.HttpURLConnection
import java.net.InetAddress
import java.net.URL
import java.util.Locale

/**
 * «Джарвис · Учёба» на планшете.
 * Слева — экран репетитора (страница с компьютера, WebView), справа — USB-камера над тетрадью.
 * Первый запуск: найти компьютер в сети (UDP 8791) и ввести код из окна «Учёба» на компьютере.
 */
class MainActivity : Activity() {

    companion object {
        private val ACCENT = Color.parseColor("#38D6FF")
        private val BG = Color.parseColor("#07111B")
        private val PANEL = Color.parseColor("#0D1C2A")
        private const val REQ_PERMS = 1
    }

    private lateinit var prefs: SharedPreferences
    private val ui = Handler(Looper.getMainLooper())

    private var cam: UsbCam? = null
    private var web: WebView? = null
    private lateinit var updater: Updater
    private var tts: TextToSpeech? = null
    private var ttsReady = false
    private var recognizer: SpeechRecognizer? = null
    private var wake: WakeWord? = null
    private var live: LiveTalk? = null
    private var orbView: OrbView? = null
    @Volatile private var resumed = false
    private var wakeStatus: TextView? = null

    private val base get() = prefs.getString("base", "") ?: ""
    private val token get() = prefs.getString("token", "") ?: ""

    // ------------------------------------------------------------------ жизненный цикл

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        window.addFlags(WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON)
        prefs = getSharedPreferences("study", Context.MODE_PRIVATE)
        updater = Updater(this, { base }, { token })
        updater.start()
        tts = TextToSpeech(this) { st ->
            ttsReady = st == TextToSpeech.SUCCESS
            if (ttsReady) {
                tts?.language = Locale("ru", "RU")
                tts?.setOnUtteranceProgressListener(object : UtteranceProgressListener() {
                    override fun onStart(id: String?) { ui.post { wake?.pause(90) } }
                    override fun onDone(id: String?) {
                        ui.post {
                            if (id != null && id.startsWith("js:")) js("window.onSpeakDone && window.onSpeakDone(${JSONObject.quote(id.substring(3))})")
                            if (!reading) wake?.resume()
                        }
                    }
                    @Deprecated("Deprecated in Java") override fun onError(id: String?) { ui.post { wake?.resume() } }
                })
            }
        }
        val need = listOf(Manifest.permission.CAMERA, Manifest.permission.RECORD_AUDIO)
            .filter { checkSelfPermission(it) != PackageManager.PERMISSION_GRANTED }
        if (need.isNotEmpty()) requestPermissions(need.toTypedArray(), REQ_PERMS)
        if (base.isEmpty() || token.isEmpty()) showPairing() else showMain()
    }

    override fun onStart() {
        super.onStart()
        ui.postDelayed({ cam?.find() }, 300)
    }

    override fun onResume() {
        super.onResume()
        resumed = true
        updater.resume()
        wake?.start()
    }

    override fun onPause() {
        super.onPause()
        resumed = false
        live?.stop()
        stopReading()
        wake?.stop()
    }

    override fun onStop() {
        super.onStop()
        stopPlayer()
        cam?.close()
        try { tts?.stop() } catch (_: Throwable) {}
    }

    override fun onNewIntent(intent: Intent?) {
        super.onNewIntent(intent)
        if (intent?.action == UsbManager.ACTION_USB_DEVICE_ATTACHED) ui.postDelayed({ cam?.find() }, 500)
    }

    override fun onDestroy() {
        cam?.destroy()
        updater.stop()
        try { recognizer?.destroy() } catch (_: Throwable) {}
        try { tts?.shutdown() } catch (_: Throwable) {}
        web?.destroy()
        super.onDestroy()
    }

    override fun onRequestPermissionsResult(code: Int, perms: Array<out String>, res: IntArray) {
        super.onRequestPermissionsResult(code, perms, res)
        cam?.find()
        wake?.start()
    }

    @Deprecated("Deprecated in Java")
    override fun onBackPressed() {
        val w = web
        if (w != null && w.canGoBack()) w.goBack() else @Suppress("DEPRECATION") super.onBackPressed()
    }

    // ------------------------------------------------------------------ общие элементы

    private fun dp(v: Int) = TypedValue.applyDimension(TypedValue.COMPLEX_UNIT_DIP, v.toFloat(), resources.displayMetrics).toInt()

    private fun btn(text: String, onClick: () -> Unit) = Button(this).apply {
        this.text = text; isAllCaps = false; setTextColor(Color.WHITE); textSize = 15f
        background = GradientDrawable().apply { cornerRadius = dp(10).toFloat(); setColor(Color.parseColor("#14324A")); setStroke(dp(1), ACCENT) }
        setPadding(dp(10), dp(4), dp(10), dp(4))
        setOnClickListener { onClick() }
    }

    private fun label(text: String, size: Float = 14f, color: Int = Color.WHITE) = TextView(this).apply {
        this.text = text; setTextColor(color); textSize = size
    }

    private fun toast(s: String) = Toast.makeText(this, s, Toast.LENGTH_LONG).show()

    // ------------------------------------------------------------------ сопряжение с компьютером

    private fun showPairing() {
        cam?.destroy(); cam = null; web?.destroy(); web = null
        val root = LinearLayout(this).apply {
            orientation = LinearLayout.VERTICAL; setBackgroundColor(BG); gravity = Gravity.CENTER_HORIZONTAL
            setPadding(dp(40), dp(40), dp(40), dp(40))
        }
        root.addView(label("Джарвис · Учёба", 30f, ACCENT))
        root.addView(label("Подключение к компьютеру с Джарвисом", 18f).apply { setPadding(0, dp(8), 0, dp(24)) })
        val status = label("Ищу компьютер в домашней сети…", 16f, Color.parseColor("#8FB0C4"))
        root.addView(status)
        val found = LinearLayout(this).apply { orientation = LinearLayout.VERTICAL; setPadding(0, dp(10), 0, dp(10)) }
        root.addView(found)
        val addr = EditText(this).apply {
            hint = "Адрес компьютера, например 192.168.1.10:8790"; setTextColor(Color.WHITE); setHintTextColor(Color.GRAY)
            inputType = InputType.TYPE_CLASS_TEXT or InputType.TYPE_TEXT_VARIATION_URI
        }
        val code = EditText(this).apply {
            hint = "Код из окна «Учёба» на компьютере (4 цифры)"; setTextColor(Color.WHITE); setHintTextColor(Color.GRAY)
            inputType = InputType.TYPE_CLASS_NUMBER; textSize = 24f
        }
        root.addView(addr, LinearLayout.LayoutParams(dp(520), ViewGroup.LayoutParams.WRAP_CONTENT))
        root.addView(code, LinearLayout.LayoutParams(dp(520), ViewGroup.LayoutParams.WRAP_CONTENT))
        val connect = btn("Подключить") {
            val a = addr.text.toString().trim().removePrefix("http://").trimEnd('/')
            val c = code.text.toString().trim()
            if (a.isEmpty() || c.isEmpty()) { toast("Нужны адрес и код"); return@btn }
            status.text = "Подключаюсь…"
            pair("http://$a", c) { err -> if (err == null) showMain() else status.text = err }
        }
        root.addView(connect, LinearLayout.LayoutParams(dp(520), dp(56)).apply { topMargin = dp(16) })
        root.addView(label("Окно «Учёба для планшета» должно быть запущено на компьютере. Если компьютер не находится — " +
                "впишите адрес из этого окна вручную.", 14f, Color.parseColor("#8FB0C4")).apply { setPadding(0, dp(20), 0, 0) },
            LinearLayout.LayoutParams(dp(520), ViewGroup.LayoutParams.WRAP_CONTENT))
        setContentView(ScrollView(this).apply { setBackgroundColor(BG); addView(root) })

        discover { host, port, name ->
            status.text = "Нашёл компьютер. Введите код и нажмите «Подключить»."
            if (addr.text.isEmpty()) addr.setText("$host:$port")
            found.addView(btn("💻 $name  ($host)") { addr.setText("$host:$port"); code.requestFocus() })
        }
    }

    /** Ищем «Учёбу» широковещательным UDP-запросом; отвечает study_server.py. */
    private fun discover(onFound: (String, Int, String) -> Unit) {
        Thread {
            val seen = HashSet<String>()
            try {
                DatagramSocket().use { s ->
                    s.broadcast = true; s.soTimeout = 1200
                    repeat(5) {
                        val msg = "JARVIS_STUDY?".toByteArray()
                        try { s.send(DatagramPacket(msg, msg.size, InetAddress.getByName("255.255.255.255"), 8791)) } catch (_: Throwable) {}
                        val buf = ByteArray(256)
                        val end = System.currentTimeMillis() + 1200
                        while (System.currentTimeMillis() < end) {
                            try {
                                val p = DatagramPacket(buf, buf.size); s.receive(p)
                                val parts = String(p.data, 0, p.length).split(" ", limit = 3)
                                val host = p.address.hostAddress ?: continue
                                if (parts.size >= 2 && parts[0] == "JARVIS_STUDY" && seen.add(host)) {
                                    val port = parts[1].toIntOrNull() ?: 8790
                                    ui.post { onFound(host, port, parts.getOrElse(2) { "компьютер" }) }
                                }
                            } catch (_: Throwable) { break }
                        }
                    }
                }
            } catch (_: Throwable) {}
        }.start()
    }

    private fun pair(b: String, code: String, done: (String?) -> Unit) {
        Thread {
            val err = try {
                val c = URL("$b/api/pair").openConnection() as HttpURLConnection
                c.requestMethod = "POST"; c.doOutput = true; c.connectTimeout = 5000; c.readTimeout = 8000
                c.setRequestProperty("Content-Type", "application/json")
                val body = JSONObject().put("code", code).put("device", "${Build.MANUFACTURER} ${Build.MODEL}").toString()
                c.outputStream.use { it.write(body.toByteArray()) }
                val ok = c.responseCode == 200
                val txt = (if (ok) c.inputStream else c.errorStream).bufferedReader().readText()
                val d = JSONObject(txt)
                if (ok && d.optString("token").isNotEmpty()) {
                    prefs.edit().putString("base", b).putString("token", d.getString("token")).apply(); null
                } else d.optString("error", "Ошибка ${c.responseCode}")
            } catch (e: Throwable) { "Нет связи с компьютером: ${e.message}" }
            ui.post { done(err) }
        }.start()
    }

    // ------------------------------------------------------------------ основной экран

    @SuppressLint("SetJavaScriptEnabled")
    private fun showMain() {
        val root = LinearLayout(this).apply { orientation = LinearLayout.HORIZONTAL; setBackgroundColor(BG) }

        // слева — страница репетитора с компьютера
        val w = WebView(this).apply {
            setBackgroundColor(BG)
            settings.javaScriptEnabled = true
            settings.domStorageEnabled = true
            settings.mediaPlaybackRequiresUserGesture = false
            addJavascriptInterface(Bridge(), "Android")
            webViewClient = object : WebViewClient() {
                override fun onReceivedError(v: WebView, r: WebResourceRequest, e: WebResourceError) {
                    if (r.isForMainFrame) v.loadDataWithBaseURL(null, offlinePage(), "text/html", "utf-8", null)
                }
                override fun shouldOverrideUrlLoading(v: WebView, r: WebResourceRequest): Boolean {
                    if (r.url.toString() == "jarvis://retry") { loadTutor(); return true }
                    return !r.url.toString().startsWith(base)
                }
            }
        }
        web = w
        root.addView(w, LinearLayout.LayoutParams(0, ViewGroup.LayoutParams.MATCH_PARENT, 71f))

        // справа — камера
        // справа: сверху 2/3 — камера (кадр, подпись, кнопки), снизу 1/3 — живой шар
        fun card() = GradientDrawable().apply { cornerRadius = dp(16).toFloat(); setColor(Color.parseColor("#0A1824")); setStroke(dp(1), Color.parseColor("#1B3A52")) }
        val right = LinearLayout(this).apply { orientation = LinearLayout.VERTICAL; setBackgroundColor(PANEL); setPadding(dp(10), dp(10), dp(10), dp(10)) }
        val camCard = LinearLayout(this).apply { orientation = LinearLayout.VERTICAL; background = card(); setPadding(dp(8), dp(8), dp(8), dp(8)) }
        val frame = FrameLayout(this).apply {
            background = GradientDrawable().apply { cornerRadius = dp(10).toFloat(); setColor(Color.BLACK) }
            clipToOutline = true
        }
        val texture = TextureView(this)
        frame.addView(texture, FrameLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.MATCH_PARENT))
        camCard.addView(frame, LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, 0, 1f))
        val st = label("Камера…", 12f, Color.parseColor("#8FB0C4")).apply { setPadding(dp(2), dp(6), dp(2), dp(6)); maxLines = 2 }
        camCard.addView(st)
        val ws = label("", 12f, Color.parseColor("#47D18C")).apply { gravity = Gravity.CENTER_HORIZONTAL; maxLines = 2; setPadding(dp(6), 0, dp(6), dp(8)) }
        wakeStatus = ws
        wake = WakeWord(this, { msg -> ui.post { ws.text = "🎙 " + msg } },
            { if (base.isNotEmpty()) "$base/api/app/vosk?t=" + java.net.URLEncoder.encode(token, "UTF-8") else null }) { rest -> onWakeWord(rest) }
        live = LiveTalk(this, { code -> js(code) }, { cam?.small(768, 55) }) { free ->
            ui.post {
                if (free) { if (resumed) wake?.start() }
                else wake?.stop()
            }
        }

        val c = UsbCam(this, texture) { msg -> ui.post { st.text = msg } }
        cam = c
        texture.rotation = if (c.prefs.getBoolean("rot180", false)) 180f else 0f
        var zoomed = false
        fun fit() {
            val pw = frame.width; val ph = frame.height
            if (pw == 0 || ph == 0) { ui.postDelayed({ fit() }, 100); return }
            val ratio = c.previewW.toFloat() / c.previewH
            var tw = pw; var th = (pw / ratio).toInt()
            if (th > ph) { th = ph; tw = (ph * ratio).toInt() }
            texture.layoutParams = FrameLayout.LayoutParams(tw, th, Gravity.CENTER)
            val s = if (zoomed) 2.5f else 1f
            texture.scaleX = s; texture.scaleY = s
        }
        texture.surfaceTextureListener = object : TextureView.SurfaceTextureListener {
            override fun onSurfaceTextureAvailable(s: SurfaceTexture, a: Int, b: Int) { fit() }
            override fun onSurfaceTextureSizeChanged(s: SurfaceTexture, a: Int, b: Int) { fit() }
            override fun onSurfaceTextureDestroyed(s: SurfaceTexture) = true
            override fun onSurfaceTextureUpdated(s: SurfaceTexture) {}
        }
        c.onOpened = { fit() }

        val row = LinearLayout(this).apply { orientation = LinearLayout.HORIZONTAL }
        fun add(b: Button, wt: Float = 1f) = row.addView(b.apply { textSize = 14f; setPadding(0, 0, 0, 0); minWidth = 0; minimumWidth = 0 },
            LinearLayout.LayoutParams(0, dp(42), wt).apply { marginEnd = dp(5) })
        add(btn("🎯 Фокус") {
            st.text = "Навожусь… держите тетрадь неподвижно"
            c.focusOnceAndLock { f -> st.text = if (f != null) "Фокус зафиксирован: $f%" else "Камера не подключена" }
        }, 2f)
        add(btn("🔍") { zoomed = !zoomed; fit(); st.text = if (zoomed) "Лупа ×2,5" else "Лупа выключена" })
        add(btn("↻") {
            val r = !c.prefs.getBoolean("rot180", false)
            c.prefs.edit().putBoolean("rot180", r).apply(); texture.rotation = if (r) 180f else 0f
        })
        add(btn("⚙") { cameraSettings(c) })
        camCard.addView(row)
        right.addView(camCard, LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, 0, 2f))

        val orbCard = LinearLayout(this).apply { orientation = LinearLayout.VERTICAL; background = card(); clipToOutline = true }
        val o = OrbView(this)
        orbView = o
        // Джарвис молчит — касание шара зовёт его; Джарвис говорит — касание шара его перебивает
        o.setOnClickListener { val l = live; if (l != null && !l.wake("tap")) l.barge("tap") }
        orbCard.addView(o, LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, 0, 1f))
        orbCard.addView(ws)
        right.addView(orbCard, LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, 0, 1f).apply { topMargin = dp(10) })
        root.addView(right, LinearLayout.LayoutParams(0, ViewGroup.LayoutParams.MATCH_PARENT, 29f))

        setContentView(root)
        c.start()
        ui.postDelayed({ c.find() }, 300)
        loadTutor()
        ui.postDelayed({ updater.check() }, 4000)
        wake?.start()
    }

    /** Услышали «Джарвис»: короткая команда в той же фразе — сразу её; иначе слушаем вопрос (распознавание Google). */
    private fun onWakeWord(rest: String) {
        if (live?.wake("wake") == true) return       // Джарвис молчал (ребёнок думал/писал) — снова слушает
        try { tts?.stop() } catch (_: Throwable) {}
        if (Regex("^(посмотри|смотри|глянь|проверь|подскажи|подсказк|объясни)").containsMatchIn(rest)) {
            js("window.onHeard && window.onHeard(${JSONObject.quote(rest)})")
            wake?.resume()
        } else {
            js("typeof listen === 'function' ? listen() : null")
        }
    }

    private fun loadTutor() { web?.loadUrl("$base/?t=$token") }

    private fun offlinePage() = """
        <html><body style="background:#07111b;color:#e9f4fb;font:20px sans-serif;display:flex;flex-direction:column;
        align-items:center;justify-content:center;height:90vh;text-align:center">
        <div style="font-size:60px">💻</div><p>Нет связи с компьютером.<br>Проверьте, что на компьютере открыто окно
        «Учёба для планшета», а планшет в домашнем Wi-Fi.</p>
        <a href="jarvis://retry" style="color:#38d6ff;font-size:24px;padding:16px 30px;border:1px solid #38d6ff;
        border-radius:14px;text-decoration:none">Повторить</a></body></html>""".trimIndent()

    /** Настройки камеры и приложения (для родителей). */
    private fun cameraSettings(c: UsbCam) {
        val box = LinearLayout(this).apply { orientation = LinearLayout.VERTICAL; setPadding(dp(20), dp(10), dp(20), dp(10)) }
        val af = Switch(this).apply { text = "Автофокус"; isChecked = c.autoFocus() }
        val fv = label("Фокус: ${c.focus()}%", 14f, Color.BLACK)
        val fb = SeekBar(this).apply { max = 100; progress = c.focus(); isEnabled = !af.isChecked }
        af.setOnCheckedChangeListener { _, on -> fb.isEnabled = !on; c.setAutoFocus(on) }
        fb.setOnSeekBarChangeListener(object : SeekBar.OnSeekBarChangeListener {
            override fun onProgressChanged(s: SeekBar?, p: Int, u: Boolean) { if (u) { fv.text = "Фокус: $p%"; c.setFocus(p) } }
            override fun onStartTrackingTouch(s: SeekBar?) {}
            override fun onStopTrackingTouch(s: SeekBar?) {}
        })
        val ww = Switch(this).apply {
            text = "Откликаться на слово «Джарвис»"; isChecked = wake?.enabled() ?: true
            setOnCheckedChangeListener { _, on -> wake?.setEnabled(on) }
        }
        box.addView(ww)
        val big = c.maxSize()
        val fr = Switch(this).apply {
            text = "Снимок задания в полном качестве" + (if (big != null) " (${big.first}×${big.second})" else "")
            isChecked = c.prefs.getBoolean("fullres", true); isEnabled = c.hasBigger()
            setOnCheckedChangeListener { _, on -> c.prefs.edit().putBoolean("fullres", on).apply() }
        }
        box.addView(fr)
        box.addView(af); box.addView(fv); box.addView(fb)
        for ((title, key) in listOf("Яркость" to "Brightness", "Контраст" to "Contrast", "Резкость" to "Sharpness", "Приближение" to "Zoom")) {
            val cur = c.getParam(key) ?: c.prefs.getInt(key, 50)
            val l = label("$title: $cur%", 14f, Color.BLACK)
            val sb = SeekBar(this).apply { max = 100; progress = cur }
            sb.setOnSeekBarChangeListener(object : SeekBar.OnSeekBarChangeListener {
                override fun onProgressChanged(s: SeekBar?, p: Int, u: Boolean) {
                    if (!u) return
                    l.text = "$title: $p%"; c.prefs.edit().putInt(key, p).apply()
                    c.camHandler.post { if (!c.setParam(key, p)) ui.post { l.text = "$title: камера не поддерживает" } }
                }
                override fun onStartTrackingTouch(s: SeekBar?) {}
                override fun onStopTrackingTouch(s: SeekBar?) {}
            })
            box.addView(l); box.addView(sb)
        }
        val dev = c.device
        val ver = try { packageManager.getPackageInfo(packageName, 0).versionName } catch (_: Throwable) { "?" }
        box.addView(label(
            (if (dev != null) "Камера: ${dev.productName ?: dev.deviceName}, ${c.previewW}×${c.previewH}\n" else "Камера не подключена\n") +
                "Компьютер: $base\nВерсия приложения: $ver", 12f, Color.GRAY).apply { setPadding(0, dp(10), 0, 0) })
        AlertDialog.Builder(this)
            .setTitle("Настройки")
            .setView(ScrollView(this).apply { addView(box) })
            .setPositiveButton("Готово", null)
            .setNeutralButton("Обновление") { _, _ -> updater.check(silentIfNone = false) }
            .setNegativeButton("Сменить компьютер") { _, _ ->
                AlertDialog.Builder(this).setMessage("Отключить планшет от этого компьютера? Потом нужно будет снова ввести код.")
                    .setPositiveButton("Отключить") { _, _ -> prefs.edit().remove("token").apply(); showPairing() }
                    .setNegativeButton("Отмена", null).show()
            }
            .show()
    }

    // ------------------------------------------------------------------ мост для страницы

    private fun js(code: String) { ui.post { web?.evaluateJavascript(code, null) } }

    inner class Bridge {
        /** JPEG текущего кадра в base64; "" — камеры нет. */
        @JavascriptInterface
        fun shot(): String {
            val j = cam?.jpeg(88, full = true) ?: return ""
            return Base64.encodeToString(j, Base64.NO_WRAP)
        }

        /** Живой разговор (Gemini Live): начать для ребёнка. "" — ок, иначе причина. */
        @JavascriptInterface
        fun liveStart(child: String): String {
            if (checkSelfPermission(Manifest.permission.RECORD_AUDIO) != PackageManager.PERMISSION_GRANTED) {
                ui.post { requestPermissions(arrayOf(Manifest.permission.RECORD_AUDIO), REQ_PERMS) }
                return "Нужно разрешение на микрофон"
            }
            return live?.start(base, token, child) ?: "нет звука"
        }
        @JavascriptInterface fun liveStop() { live?.stop() }
        /** Шар справа: "listen" | "talk" | "think" | "" (покой). */
        @JavascriptInterface fun orbState(s: String) { ui.post { orbView?.setMode(s) } }
        @JavascriptInterface fun livePause(on: Boolean) { live?.pause(on) }
        /** Джарвис молчал (тихий режим) — позвать кнопкой на странице. */
        @JavascriptInterface fun liveWake(by: String) { live?.wake(by) }
        @JavascriptInterface fun liveSend(json: String) { live?.send(json) }
        @JavascriptInterface fun liveActive(): Boolean = live?.active == true
        @JavascriptInterface fun liveSpeaking(): Boolean = live?.speaking() == true
        @JavascriptInterface fun liveFrame() { Thread { live?.sendFrame() }.start() }

        /** Маленький кадр (для взгляда родителя с компьютера); "" — камеры нет или идёт снимок. */
        @JavascriptInterface
        fun shotSmall(): String {
            val j = cam?.small() ?: return ""
            return Base64.encodeToString(j, Base64.NO_WRAP)
        }

        @JavascriptInterface
        fun camReady(): Boolean = cam?.camera != null

        @JavascriptInterface
        fun speak(text: String) { say(text, 1.0f, "ru-RU", "") }

        /** Сказать с темпом (0.5–1.5) и языком (ru-RU / en-US); по окончании — window.onSpeakDone(id). */
        @JavascriptInterface
        fun say(text: String, rate: Float, lang: String, id: String) {
            ui.post {
                if (!ttsReady) { if (id.isNotEmpty()) js("window.onSpeakDone && window.onSpeakDone(${JSONObject.quote(id)})"); return@post }
                tts?.setSpeechRate(rate.coerceIn(0.4f, 1.6f))
                tts?.language = if (lang.startsWith("en")) Locale.US else Locale("ru", "RU")
                tts?.speak(text, TextToSpeech.QUEUE_FLUSH, null, if (id.isEmpty()) "say" else "js:$id")
            }
        }

        @JavascriptInterface
        fun version(): Int = try {
            val pi = packageManager.getPackageInfo(packageName, 0)
            if (Build.VERSION.SDK_INT >= 28) pi.longVersionCode.toInt() else @Suppress("DEPRECATION") pi.versionCode
        } catch (_: Throwable) { 0 }

        /** Распознавание на нужном языке (en-US — английский тренажёр). */
        @JavascriptInterface
        fun listenLang(lang: String) { ui.post { startListening(lang) } }

        /** Долгое чтение вслух (техника чтения): Vosk на планшете, без ограничения по паузам.
         *  Слова приходят в window.onReadPartial(text) и window.onReadResult(text). "" — началось, иначе текст ошибки. */
        @JavascriptInterface
        fun readStart(): String {
            val m = WakeWord.sharedModel() ?: return "Распознавание ещё скачивается — подождите минуту (внизу справа видно, сколько осталось)"
            ui.post { startReading(m) }
            return ""
        }

        @JavascriptInterface
        fun readStop() { ui.post { stopReading() } }

        @JavascriptInterface
        fun stopSpeak() { ui.post { try { tts?.stop() } catch (_: Throwable) {}; stopPlayer() } }

        /** Голос с компьютера (Silero): проиграть WAV по адресу; по окончании — onSpeakDone(id), при сбое — onPlayError(id). */
        @JavascriptInterface
        fun playAudio(url: String, id: String) { ui.post { playUrl(url, id) } }

        @JavascriptInterface
        fun listen() { ui.post { startListening() } }

        @JavascriptInterface
        fun stopListen() { ui.post { try { recognizer?.stopListening() } catch (_: Throwable) {} } }
    }

    // ------------------------------------------------------------------ голос с компьютера (MediaPlayer)
    private var player: android.media.MediaPlayer? = null

    private fun stopPlayer() {
        val p = player ?: return
        player = null
        try { p.stop() } catch (_: Throwable) {}
        try { p.release() } catch (_: Throwable) {}
    }

    private fun playUrl(url: String, id: String) {
        stopPlayer()
        try { tts?.stop() } catch (_: Throwable) {}
        wake?.pause(120)
        val mp = android.media.MediaPlayer()
        player = mp
        fun finish(ok: Boolean) {
            if (player === mp) stopPlayer() else try { mp.release() } catch (_: Throwable) {}
            if (id.isNotEmpty()) js(if (ok) "window.onSpeakDone && window.onSpeakDone(${JSONObject.quote(id)})"
                                    else "window.onPlayError && window.onPlayError(${JSONObject.quote(id)})")
            if (!reading) wake?.resume()
        }
        try {
            mp.setAudioAttributes(android.media.AudioAttributes.Builder()
                .setUsage(android.media.AudioAttributes.USAGE_MEDIA)
                .setContentType(android.media.AudioAttributes.CONTENT_TYPE_SPEECH).build())
            mp.setDataSource(url)
            mp.setOnPreparedListener { it.start() }
            mp.setOnCompletionListener { finish(true) }
            mp.setOnErrorListener { _, _, _ -> finish(false); true }
            mp.prepareAsync()
        } catch (e: Throwable) { finish(false) }
    }

    // ------------------------------------------------------------------ чтение вслух (Vosk)
    @Volatile private var reading = false
    private var reader: org.vosk.android.SpeechService? = null

    private fun startReading(m: org.vosk.Model) {
        stopReading()
        try { tts?.stop() } catch (_: Throwable) {}
        try { recognizer?.cancel() } catch (_: Throwable) {}
        reading = true
        wake?.pause(1800)
        ui.postDelayed({
            try {
                val sv = org.vosk.android.SpeechService(org.vosk.Recognizer(m, 16000.0f), 16000.0f)
                reader = sv
                sv.startListening(object : org.vosk.android.RecognitionListener {
                    override fun onPartialResult(h: String?) {
                        val t = try { JSONObject(h ?: "").optString("partial") } catch (_: Throwable) { "" }
                        if (t.isNotEmpty()) js("window.onReadPartial && window.onReadPartial(${JSONObject.quote(t)})")
                    }
                    override fun onResult(h: String?) {
                        val t = try { JSONObject(h ?: "").optString("text") } catch (_: Throwable) { "" }
                        if (t.isNotEmpty()) js("window.onReadResult && window.onReadResult(${JSONObject.quote(t)})")
                    }
                    override fun onFinalResult(h: String?) { onResult(h) }
                    override fun onError(e: Exception?) { js("window.onReadError && window.onReadError(${JSONObject.quote(e?.message ?: "микрофон")})") }
                    override fun onTimeout() {}
                })
            } catch (e: Throwable) {
                reading = false
                js("window.onReadError && window.onReadError(${JSONObject.quote(e.message ?: "микрофон занят")})")
                wake?.resume()
            }
        }, 400)
    }

    private fun stopReading() {
        val r = reader ?: run { if (reading) { reading = false; wake?.resume() }; return }
        reader = null
        try { r.stop(); r.shutdown() } catch (_: Throwable) {}
        reading = false
        wake?.resume()
    }

    private fun startListening(lang: String = "ru-RU") {
        if (checkSelfPermission(Manifest.permission.RECORD_AUDIO) != PackageManager.PERMISSION_GRANTED) {
            requestPermissions(arrayOf(Manifest.permission.RECORD_AUDIO), REQ_PERMS)
            js("window.onListenEnd(${JSONObject.quote("Разрешите микрофон и нажмите 🎤 ещё раз")})"); return
        }
        if (!SpeechRecognizer.isRecognitionAvailable(this)) {
            js("window.onListenEnd(${JSONObject.quote("На планшете нет распознавания речи (нужно приложение Google)")})"); return
        }
        try { tts?.stop() } catch (_: Throwable) {}
        wake?.pause(30)
        val r = recognizer ?: SpeechRecognizer.createSpeechRecognizer(this).also { recognizer = it }
        r.setRecognitionListener(object : RecognitionListener {
            override fun onResults(b: Bundle?) {
                val all = b?.getStringArrayList(SpeechRecognizer.RESULTS_RECOGNITION) ?: arrayListOf()
                val t = all.firstOrNull() ?: ""
                js("window.onHeardAll && window.onHeardAll(${JSONObject.quote(org.json.JSONArray(all).toString())})")
                js("window.onHeard(${JSONObject.quote(t)})")
                wake?.resume()
            }
            override fun onError(e: Int) {
                val msg = when (e) {
                    SpeechRecognizer.ERROR_NO_MATCH, SpeechRecognizer.ERROR_SPEECH_TIMEOUT -> "Не расслышал. Нажми 🎤 и скажи ещё раз."
                    SpeechRecognizer.ERROR_NETWORK, SpeechRecognizer.ERROR_NETWORK_TIMEOUT -> "Нет интернета для распознавания речи."
                    SpeechRecognizer.ERROR_INSUFFICIENT_PERMISSIONS -> "Нет разрешения на микрофон."
                    else -> "Микрофон: ошибка $e"
                }
                js("window.onListenEnd(${JSONObject.quote(msg)})")
                wake?.resume()
            }
            override fun onReadyForSpeech(p: Bundle?) {}
            override fun onBeginningOfSpeech() {}
            override fun onRmsChanged(v: Float) {}
            override fun onBufferReceived(b: ByteArray?) {}
            override fun onEndOfSpeech() {}
            override fun onPartialResults(b: Bundle?) {}
            override fun onEvent(t: Int, b: Bundle?) {}
        })
        val i = Intent(RecognizerIntent.ACTION_RECOGNIZE_SPEECH).apply {
            putExtra(RecognizerIntent.EXTRA_LANGUAGE_MODEL, RecognizerIntent.LANGUAGE_MODEL_FREE_FORM)
            putExtra(RecognizerIntent.EXTRA_LANGUAGE, lang)
            putExtra(RecognizerIntent.EXTRA_LANGUAGE_PREFERENCE, lang)
            putExtra(RecognizerIntent.EXTRA_PARTIAL_RESULTS, false)
        }
        r.startListening(i)
    }
}
