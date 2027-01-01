package ru.ortoart.jarvis_app

import android.accessibilityservice.AccessibilityService
import android.accessibilityservice.GestureDescription
import android.content.ClipData
import android.content.ClipboardManager
import android.content.Context
import android.content.Intent
import android.graphics.Color
import android.graphics.Path
import android.graphics.PixelFormat
import android.graphics.Rect
import android.graphics.drawable.GradientDrawable
import android.os.Bundle
import android.os.Handler
import android.os.Looper
import android.view.Gravity
import android.view.View
import android.view.WindowManager
import android.view.accessibility.AccessibilityEvent
import android.view.accessibility.AccessibilityNodeInfo
import android.widget.LinearLayout
import android.widget.TextView
import org.json.JSONArray
import org.json.JSONObject

/**
 * Джарвис поверх приложений (08.12.2026) — служба специальных возможностей.
 *  • вставить готовый ответ в поле ввода любого приложения (из «Обвести» → «3 ответа»);
 *  • подсказки при смене приложения: в мессенджере прислали карту/телефон и сумму → открыли банк → плашка
 *    «Вставить карту •••• 1234 / 1 500 ₽?». Номера держатся ТОЛЬКО в памяти телефона 10 минут, никуда не отправляются;
 *  • цепочки в приложениях: «закажи кофе…» — Джарвис нажимает и вводит сам, шаг за шагом (решает ИИ на ПК),
 *    и ВСЕГДА останавливается перед «Оплатить / Подтвердить / Отправить / Перевести» — это нажимаете вы;
 *  • обучение по демонстрации: запись ваших нажатий и ввода → сохранённое действие, которое можно повторить голосом.
 */
class JarvisA11y : AccessibilityService() {

    companion object {
        @Volatile var instance: JarvisA11y? = null
        val RISKY = Regex("(оплат|подтверд|перевест|перевод\\b|отправ|купить|заказать|оформить|списат|подписать|удалить|" +
            "\\bpay\\b|confirm|send|checkout|place order|purchase|delete|transfer)", RegexOption.IGNORE_CASE)
        private val MESSENGERS = setOf("org.telegram.messenger", "org.telegram.messenger.web", "org.thunderdog.challegram",
            "com.whatsapp", "com.whatsapp.w4b", "ru.oneme.app", "com.viber.voip", "com.vkontakte.android", "ru.vk.store")
        private val BANKS = setOf("ru.sberbankmobile", "com.idamob.tinkoff.android", "ru.tinkoff.investing",
            "ru.vtb24.mobilebanking.android", "ru.alfabank.mobile.android", "ru.raiffeisennews", "ru.gazprombank.android.mobilebank.app",
            "logo.com.mbanking", "ru.psbank.online", "ru.sovcombank.halvacard", "ru.ozon.fintech.finance", "ru.yoo.money",
            "ru.mts.money", "ru.nspk.sbpay", "ru.rosbank.android", "ru.uralsib.mobile", "com.openbank", "ru.pochta.bank")

        fun isBank(p: String) = p in BANKS || Regex("bank|sber|tinkoff|vtb|alfa|banking", RegexOption.IGNORE_CASE).containsMatchIn(p)
    }

    private val main = Handler(Looper.getMainLooper())
    private var curPkg = ""
    private var lastScan = 0L

    data class Found(val card: String?, val phone: String?, val amount: String?, val at: Long)
    @Volatile private var found: Found? = null

    override fun onServiceConnected() {
        super.onServiceConnected(); instance = this; CallDigest.watch(this)
        // плавающая кнопка спецвозможностей (09.12.2026): нажатие — панель Джарвиса поверх текущего приложения
        if (android.os.Build.VERSION.SDK_INT >= 26) try {
            accessibilityButtonController.registerAccessibilityButtonCallback(object : android.accessibilityservice.AccessibilityButtonController.AccessibilityButtonCallback() {
                override fun onClicked(controller: android.accessibilityservice.AccessibilityButtonController) { main.post { togglePanel() } }
            })
        } catch (_: Exception) {}
    }
    override fun onUnbind(intent: Intent?): Boolean {
        if (instance === this) instance = null
        hideHint(); hideStatus(); hidePanel()
        return super.onUnbind(intent)
    }
    override fun onInterrupt() {}

    private fun prefs() = getSharedPreferences("FlutterSharedPreferences", Context.MODE_PRIVATE)
    private fun hintsOn() = prefs().getBoolean("flutter.a11y_hints", true)
    private fun dp(v: Float) = (v * resources.displayMetrics.density).toInt()

    override fun onAccessibilityEvent(e: AccessibilityEvent) {
        val pkg = e.packageName?.toString() ?: return
        if (pkg == packageName) return
        recording?.let { record(e, pkg, it) }
        when (e.eventType) {
            AccessibilityEvent.TYPE_WINDOW_STATE_CHANGED -> {
                if (pkg != curPkg && pkg != "com.android.systemui" && !pkg.contains("inputmethod") && !pkg.contains("keyboard")) {
                    curPkg = pkg
                    onSwitch(pkg)
                }
            }
            AccessibilityEvent.TYPE_WINDOW_CONTENT_CHANGED -> {
                val now = System.currentTimeMillis()
                if (pkg in MESSENGERS && hintsOn() && now - lastScan > 1500) { lastScan = now; scanMessenger() }
            }
        }
    }

    // ------------------------------------------------------------------ чтение экрана
    private fun collect(n: AccessibilityNodeInfo?, sb: StringBuilder, limit: Int) {
        if (n == null || sb.length > limit) return
        val t = n.text?.toString()?.trim().orEmpty()
        val d = n.contentDescription?.toString()?.trim().orEmpty()
        if (t.isNotEmpty()) sb.append(t).append('\n') else if (d.isNotEmpty() && d.length < 200) sb.append(d).append('\n')
        for (i in 0 until n.childCount) collect(n.getChild(i), sb, limit)
    }

    /** Весь текст текущего экрана (для «что на экране» из чата и живого разговора). */
    fun screenText(limit: Int = 8000): String {
        val sb = StringBuilder()
        try { collect(rootInActiveWindow, sb, limit) } catch (_: Exception) {}
        return sb.toString().take(limit)
    }

    // ------------------------------------------------------------------ вставка ответа
    private fun editable(n: AccessibilityNodeInfo?): AccessibilityNodeInfo? {
        if (n == null) return null
        if (n.isEditable) return n
        for (i in 0 until n.childCount) editable(n.getChild(i))?.let { return it }
        return null
    }

    fun insert(text: String): Boolean {
        val root = rootInActiveWindow ?: return false
        val f = root.findFocus(AccessibilityNodeInfo.FOCUS_INPUT)?.takeIf { it.isEditable } ?: editable(root) ?: return false
        f.performAction(AccessibilityNodeInfo.ACTION_FOCUS)
        val old = f.text?.toString().orEmpty().let { if (f.isShowingHintText) "" else it }
        val args = Bundle().apply {
            putCharSequence(AccessibilityNodeInfo.ACTION_ARGUMENT_SET_TEXT_CHARSEQUENCE, if (old.isBlank()) text else "$old $text")
        }
        return f.performAction(AccessibilityNodeInfo.ACTION_SET_TEXT, args) || f.performAction(AccessibilityNodeInfo.ACTION_PASTE)
    }

    // ------------------------------------------------------------------ подсказки при смене приложения
    private val cardRe = Regex("(?<!\\d)(\\d{4}[ -]?\\d{4}[ -]?\\d{4}[ -]?\\d{4}(?:[ -]?\\d{1,3})?)(?!\\d)")
    private val phoneRe = Regex("(?:\\+7|(?<!\\d)8)[\\s(-]*\\d{3}[\\s)-]*\\d{3}[\\s-]*\\d{2}[\\s-]*\\d{2}(?!\\d)")
    private val amountRe = Regex("(\\d[\\d\\s\\u00a0]{0,9}(?:[.,]\\d{1,2})?)\\s*(₽|руб|р\\.|р\\b|rub)", RegexOption.IGNORE_CASE)

    private fun luhn(d: String): Boolean {
        var s = 0; var alt = false
        for (i in d.length - 1 downTo 0) {
            var n = d[i] - '0'
            if (alt) { n *= 2; if (n > 9) n -= 9 }
            s += n; alt = !alt
        }
        return s % 10 == 0
    }

    private fun scanMessenger() {
        val t = screenText(6000)
        val card = cardRe.findAll(t).map { it.value.filter(Char::isDigit) }.lastOrNull { it.length in 16..19 && luhn(it) }
        val phone = phoneRe.findAll(t).lastOrNull()?.value?.filter { it.isDigit() || it == '+' }
        val amount = amountRe.findAll(t).lastOrNull()?.groupValues?.get(1)?.filter { it.isDigit() || it == ',' || it == '.' }
        if (card != null || phone != null) found = Found(card, phone, amount, System.currentTimeMillis())
    }

    private fun onSwitch(pkg: String) {
        if (!isBank(pkg)) { hideHint(); return }
        val f = found ?: return
        if (!hintsOn() || System.currentTimeMillis() - f.at > 10 * 60_000L) { found = null; return }
        main.postDelayed({ if (curPkg == pkg) showHint(f) }, 700)
    }

    private var hint: View? = null

    private fun round(c: Int, r: Float) = GradientDrawable().apply { setColor(c); cornerRadius = r * resources.displayMetrics.density }

    private fun btn(label: String, f: () -> Unit) = TextView(this).apply {
        text = label; setTextColor(Color.WHITE); textSize = 14f
        background = round(Color.rgb(18, 70, 100), 16f)
        setPadding(dp(12f), dp(8f), dp(12f), dp(8f))
        setOnClickListener { f() }
    }

    private fun copy(v: String) = (getSystemService(Context.CLIPBOARD_SERVICE) as ClipboardManager)
        .setPrimaryClip(ClipData.newPlainText("Джарвис", v))

    private fun pasteHere(v: String) {
        copy(v)
        val root = rootInActiveWindow
        val f = root?.findFocus(AccessibilityNodeInfo.FOCUS_INPUT)?.takeIf { it.isEditable }
        if (f == null || !f.performAction(AccessibilityNodeInfo.ACTION_PASTE)) toast("Скопировано — вставьте в поле")
    }

    private fun toast(s: String) = main.post { android.widget.Toast.makeText(this, s, android.widget.Toast.LENGTH_SHORT).show() }

    private fun showHint(f: Found) {
        hideHint()
        val wm = getSystemService(Context.WINDOW_SERVICE) as WindowManager
        val box = LinearLayout(this).apply {
            orientation = LinearLayout.VERTICAL
            background = round(Color.argb(245, 12, 22, 34), 18f)
            setPadding(dp(14f), dp(10f), dp(14f), dp(10f))
        }
        val what = listOfNotNull(f.card?.let { "карта •••• ${it.takeLast(4)}" }, f.phone?.let { "телефон …${it.takeLast(4)}" },
            f.amount?.let { "$it ₽" }).joinToString(" · ")
        box.addView(TextView(this).apply { text = "Из переписки: $what"; setTextColor(Color.WHITE); textSize = 14f })
        val row = LinearLayout(this).apply { orientation = LinearLayout.HORIZONTAL; setPadding(0, dp(8f), 0, 0) }
        fun add(v: View) = row.addView(v, LinearLayout.LayoutParams(-2, -2).apply { marginEnd = dp(6f) })
        f.card?.let { c -> add(btn("Вставить карту") { pasteHere(c) }) }
        if (f.card == null) f.phone?.let { p -> add(btn("Вставить телефон") { pasteHere(p) }) }
        f.amount?.let { a -> add(btn("Вставить сумму") { pasteHere(a.replace(',', '.')) }) }
        add(btn("✕") { found = null; hideHint() })
        box.addView(row)
        val lp = WindowManager.LayoutParams(WindowManager.LayoutParams.MATCH_PARENT, WindowManager.LayoutParams.WRAP_CONTENT,
            WindowManager.LayoutParams.TYPE_ACCESSIBILITY_OVERLAY,
            WindowManager.LayoutParams.FLAG_NOT_FOCUSABLE or WindowManager.LayoutParams.FLAG_LAYOUT_IN_SCREEN,
            PixelFormat.TRANSLUCENT).apply { gravity = Gravity.TOP; y = dp(40f); horizontalMargin = 0.03f }
        try { wm.addView(box, lp); hint = box } catch (_: Exception) {}
        main.postDelayed({ if (hint === box) hideHint() }, 45_000)
    }

    private fun hideHint() {
        val v = hint ?: return
        hint = null
        try { (getSystemService(Context.WINDOW_SERVICE) as WindowManager).removeView(v) } catch (_: Exception) {}
    }

    // ------------------------------------------------------------------ панель по кнопке спецвозможностей (09.12.2026)
    private var panel: LinearLayout? = null
    private var panelOut: LinearLayout? = null
    private var panelGen = 0

    private fun hidePanel() {
        val v = panel ?: return
        panel = null; panelOut = null; panelGen++
        try { (getSystemService(Context.WINDOW_SERVICE) as WindowManager).removeView(v) } catch (_: Exception) {}
    }

    private fun togglePanel() {
        if (panel != null) { hidePanel(); return }
        val pkg = curPkg
        val app = try { rootInActiveWindow?.packageName?.toString() ?: pkg } catch (_: Exception) { pkg }
        val wm = getSystemService(Context.WINDOW_SERVICE) as WindowManager
        val box = LinearLayout(this).apply {
            orientation = LinearLayout.VERTICAL
            background = round(Color.argb(245, 12, 22, 34), 18f)
            setPadding(dp(12f), dp(10f), dp(12f), dp(10f))
        }
        val out = LinearLayout(this).apply { orientation = LinearLayout.VERTICAL }
        box.addView(out)
        val rows = LinearLayout(this).apply { orientation = LinearLayout.VERTICAL }
        val r1 = LinearLayout(this).apply { orientation = LinearLayout.HORIZONTAL }
        val r2 = LinearLayout(this).apply { orientation = LinearLayout.HORIZONTAL; setPadding(0, dp(6f), 0, 0) }
        rows.addView(r1); rows.addView(r2)
        box.addView(rows)

        val messenger = app in MESSENGERS || Regex("telegram|whatsapp|viber|vkontakte|oneme|messag|sms|mms|chat", RegexOption.IGNORE_CASE).containsMatchIn(app)
        val bank = isBank(app)
        val items = mutableListOf<Pair<String, () -> Unit>>()
        val speak: Pair<String, () -> Unit> = "🎙 Сказать" to { hidePanel(); Circle.voice(this) }
        val lasso: Pair<String, () -> Unit> = "⭕ Обвести" to { hidePanel(); Circle.start(this, 250); Unit }
        val note: Pair<String, () -> Unit> = "📝 В заметки" to { panelNote(app) }
        val reply: Pair<String, () -> Unit> = "💬 Ответить" to { panelAi("replies", app) }
        val check: Pair<String, () -> Unit> = "🔍 Проверить" to { panelAi("check", app) }
        val f = found
        val pay: Pair<String, () -> Unit>? = if (bank && f != null && System.currentTimeMillis() - f.at < 600_000)
            ("💳 Карта/сумма" to { hidePanel(); showHint(f) }) else null
        when {
            messenger -> items.addAll(listOf(note, reply, speak, lasso, check))
            bank -> { pay?.let { items.add(it) }; items.addAll(listOf(speak, lasso, check, note)) }
            else -> items.addAll(listOf(speak, lasso, note, reply, check))
        }
        items.add("✕" to { hidePanel() })
        for ((k, item) in items.withIndex()) {
            val row = if (k < 3) r1 else r2
            val act = item.second
            row.addView(btn(item.first) { act() }, LinearLayout.LayoutParams(-2, -2).apply { marginEnd = dp(6f) })
        }
        val lp = WindowManager.LayoutParams(WindowManager.LayoutParams.MATCH_PARENT, WindowManager.LayoutParams.WRAP_CONTENT,
            WindowManager.LayoutParams.TYPE_ACCESSIBILITY_OVERLAY,
            WindowManager.LayoutParams.FLAG_NOT_FOCUSABLE or WindowManager.LayoutParams.FLAG_LAYOUT_IN_SCREEN or
                WindowManager.LayoutParams.FLAG_WATCH_OUTSIDE_TOUCH,
            PixelFormat.TRANSLUCENT).apply { gravity = Gravity.BOTTOM; y = dp(110f); horizontalMargin = 0.03f }
        box.setOnTouchListener { _, e -> if (e.action == android.view.MotionEvent.ACTION_OUTSIDE && panelGen == gen0) { hidePanel(); true } else false }
        try { wm.addView(box, lp); panel = box; panelOut = out; gen0 = ++panelGen } catch (_: Exception) {}
    }
    private var gen0 = -1

    private fun panelMsg(text: String, color: Int = Color.WHITE) {
        val out = panelOut ?: return
        out.removeAllViews()
        out.addView(TextView(this).apply { this.text = text; setTextColor(color); textSize = 14f; setPadding(0, 0, 0, dp(8f)) })
    }

    private fun panelNote(app: String) {
        val text = screenText(12000)
        if (text.isBlank()) { panelMsg("На экране нет текста"); return }
        panelMsg("Записываю в заметки…", Color.argb(255, 127, 166, 189))
        val g = panelGen
        Thread {
            val msg = try {
                JarvisApi.call(this, "notes_from_screen", JSONObject().put("text", text).put("app", app), 120)
                    .optString("text").ifBlank { "Записано в заметки" }
            } catch (e: Exception) { "Не записал: ${e.message ?: "нет связи"}" }
            main.post {
                if (g != panelGen) { toast(msg); return@post }
                panelMsg(msg)
                main.postDelayed({ if (g == panelGen) hidePanel() }, 6000)
            }
        }.start()
    }

    private fun panelAi(mode: String, app: String) {
        val text = screenText(12000)
        if (text.isBlank()) { panelMsg("На экране нет текста"); return }
        panelMsg(if (mode == "replies") "Придумываю ответы…" else "Проверяю…", Color.argb(255, 127, 166, 189))
        val g = panelGen
        Thread {
            try {
                val r = JarvisApi.call(this, "screen_ai", JSONObject().put("mode", mode).put("text", text).put("app", app), 180)
                main.post {
                    if (g != panelGen) return@post
                    val arr = r.optJSONArray("replies")
                    val out = panelOut ?: return@post
                    if (arr != null && arr.length() > 0) {
                        panelMsg(r.optString("about").ifBlank { "Нажмите ответ — вставлю в поле:" })
                        for (i in 0 until arr.length()) {
                            val v = arr.optString(i).takeIf { it.isNotBlank() } ?: continue
                            out.addView(btn(v) { hidePanel(); if (!insert(v)) pasteHere(v) },
                                LinearLayout.LayoutParams(-1, -2).apply { bottomMargin = dp(6f) })
                        }
                    } else {
                        panelMsg(r.optString("text").ifBlank { "Пустой ответ" })
                    }
                }
            } catch (e: Exception) {
                main.post { if (g == panelGen) panelMsg("Не получилось: ${e.message ?: "нет связи"}") }
            }
        }.start()
    }

    // ------------------------------------------------------------------ строка состояния (цепочки, запись)
    private var status: LinearLayout? = null
    private var statusText: TextView? = null

    private fun say(text: String, stopLabel: String = "Стоп", onStop: (() -> Unit)? = null) = main.post {
        if (status == null) {
            val wm = getSystemService(Context.WINDOW_SERVICE) as WindowManager
            val box = LinearLayout(this).apply {
                orientation = LinearLayout.HORIZONTAL; gravity = Gravity.CENTER_VERTICAL
                background = round(Color.argb(235, 12, 22, 34), 18f)
                setPadding(dp(12f), dp(8f), dp(8f), dp(8f))
            }
            val tv = TextView(this).apply { setTextColor(Color.WHITE); textSize = 13f }
            box.addView(tv, LinearLayout.LayoutParams(0, -2, 1f))
            val lp = WindowManager.LayoutParams(WindowManager.LayoutParams.MATCH_PARENT, WindowManager.LayoutParams.WRAP_CONTENT,
                WindowManager.LayoutParams.TYPE_ACCESSIBILITY_OVERLAY,
                WindowManager.LayoutParams.FLAG_NOT_FOCUSABLE or WindowManager.LayoutParams.FLAG_LAYOUT_IN_SCREEN,
                PixelFormat.TRANSLUCENT).apply { gravity = Gravity.BOTTOM; y = dp(90f); horizontalMargin = 0.03f }
            try { wm.addView(box, lp); status = box; statusText = tv } catch (_: Exception) { return@post }
        }
        statusText?.text = "Джарвис: $text"
        val box = status ?: return@post
        while (box.childCount > 1) box.removeViewAt(1)
        box.addView(btn(stopLabel) { onStop?.invoke(); hideStatus() }, LinearLayout.LayoutParams(-2, -2))
    }

    private fun hideStatus() = main.post {
        val v = status ?: return@post
        status = null; statusText = null
        try { (getSystemService(Context.WINDOW_SERVICE) as WindowManager).removeView(v) } catch (_: Exception) {}
    }

    // ------------------------------------------------------------------ цепочки: экран → ИИ на ПК → действие
    private val nodes = mutableListOf<AccessibilityNodeInfo>()

    private fun label(n: AccessibilityNodeInfo): String {
        val t = n.text?.toString()?.trim().orEmpty()
        val d = n.contentDescription?.toString()?.trim().orEmpty()
        val h = if (android.os.Build.VERSION.SDK_INT >= 26) n.hintText?.toString()?.trim().orEmpty() else ""
        return listOf(t, d, h).firstOrNull { it.isNotEmpty() }.orEmpty().take(120)
    }

    private fun walk(n: AccessibilityNodeInfo?, out: JSONArray) {
        if (n == null || out.length() >= 150) return
        if (!n.isVisibleToUser) return
        val l = label(n)
        val interesting = n.isClickable || n.isEditable || n.isScrollable || n.isCheckable || l.isNotEmpty()
        if (interesting) {
            val r = Rect(); n.getBoundsInScreen(r)
            nodes.add(n)
            out.put(JSONObject().put("i", nodes.size - 1).put("t", l)
                .put("id", n.viewIdResourceName?.substringAfter(":id/") ?: "")
                .put("k", buildString {
                    if (n.isClickable) append("click "); if (n.isEditable) append("edit "); if (n.isScrollable) append("scroll ")
                    if (n.isCheckable) append(if (n.isChecked) "on " else "off ")
                }.trim())
                .put("y", r.centerY()))
        }
        for (i in 0 until n.childCount) walk(n.getChild(i), out)
    }

    private fun snapshot(): JSONObject {
        nodes.clear()
        val arr = JSONArray()
        try { walk(rootInActiveWindow, arr) } catch (_: Exception) {}
        return JSONObject().put("app", curPkg).put("nodes", arr)
    }

    private fun clickable(n: AccessibilityNodeInfo?): AccessibilityNodeInfo? {
        var c = n
        while (c != null && !c.isClickable) c = c.parent
        return c
    }

    private fun tap(n: AccessibilityNodeInfo): Boolean {
        clickable(n)?.let { if (it.performAction(AccessibilityNodeInfo.ACTION_CLICK)) return true }
        val r = Rect(); n.getBoundsInScreen(r)
        if (r.isEmpty) return false
        val p = Path().apply { moveTo(r.exactCenterX(), r.exactCenterY()) }
        return dispatchGesture(GestureDescription.Builder().addStroke(GestureDescription.StrokeDescription(p, 0, 60)).build(), null, null)
    }

    private fun setText(n: AccessibilityNodeInfo, t: String): Boolean {
        n.performAction(AccessibilityNodeInfo.ACTION_FOCUS)
        return n.performAction(AccessibilityNodeInfo.ACTION_SET_TEXT,
            Bundle().apply { putCharSequence(AccessibilityNodeInfo.ACTION_ARGUMENT_SET_TEXT_CHARSEQUENCE, t) })
    }

    private fun scroll(down: Boolean): Boolean {
        fun find(n: AccessibilityNodeInfo?): AccessibilityNodeInfo? {
            if (n == null) return null
            if (n.isScrollable) return n
            for (i in 0 until n.childCount) find(n.getChild(i))?.let { return it }
            return null
        }
        val s = find(rootInActiveWindow) ?: return false
        return s.performAction(if (down) AccessibilityNodeInfo.ACTION_SCROLL_FORWARD else AccessibilityNodeInfo.ACTION_SCROLL_BACKWARD)
    }

    @Volatile private var stopFlag = false
    @Volatile var busy = false

    /** Выполнить цель в приложениях («закажи мой обычный кофе»). Возвращает итог для Джарвиса. */
    fun runGoal(goal: String): String {
        if (busy) return "Джарвис уже выполняет другое действие на телефоне"
        busy = true; stopFlag = false
        val hist = JSONArray()
        var result = "Остановлено"
        try {
            say("начинаю: $goal") { stopFlag = true }
            for (step in 1..30) {
                if (stopFlag) { result = "Остановлено вами"; break }
                Thread.sleep(1300)
                val snap = snapshot()
                val r = JarvisApi.call(this, "app_step", JSONObject().put("goal", goal).put("screen", snap).put("history", hist), 120)
                val act = r.optString("action")
                val sayText = r.optString("say")
                if (act == "done" || act == "confirm" || act == "fail") {
                    result = sayText.ifBlank { if (act == "done") "Готово" else if (act == "confirm") "Дальше — ваше подтверждение" else "Не получилось" }
                    say(result, "Понятно")
                    main.postDelayed({ hideStatus() }, 20_000)
                    return result
                }
                val i = r.optInt("i", -1)
                val n = nodes.getOrNull(i)
                val ok = when (act) {
                    "click" -> {
                        if (n == null) false
                        else if (RISKY.containsMatchIn(label(n))) {
                            result = "Дошёл до «${label(n)}» — нажмите сами, когда проверите"
                            say(result, "Понятно"); main.postDelayed({ hideStatus() }, 30_000); return result
                        } else { say("шаг $step — нажимаю «${label(n).take(40)}»") { stopFlag = true }; tap(n) }
                    }
                    "type" -> n != null && setText(n, r.optString("text")).also { say("шаг $step — ввожу текст") { stopFlag = true } }
                    "scroll" -> scroll(r.optString("text") != "up")
                    "back" -> performGlobalAction(GLOBAL_ACTION_BACK)
                    "open" -> PhoneActions(applicationContext).run("open", listOf(r.optString("text"))).ok
                    "wait" -> { Thread.sleep(1500); true }
                    else -> false
                }
                hist.put(JSONObject().put("step", step).put("action", act).put("target", n?.let { label(it) } ?: r.optString("text"))
                    .put("ok", ok))
                if (hist.length() > 12) hist.remove(0)
            }
            if (!stopFlag) result = "Не уложился в 30 шагов — остановился"
            say(result, "Понятно"); main.postDelayed({ hideStatus() }, 15_000)
        } catch (e: Exception) {
            result = "Не получилось: ${e.message ?: "ошибка"}"
            say(result, "Понятно"); main.postDelayed({ hideStatus() }, 15_000)
        } finally { busy = false }
        return result
    }

    // ------------------------------------------------------------------ обучение по демонстрации
    @Volatile private var recording: JSONArray? = null
    private var recName = ""

    fun teachStart(name: String): String {
        if (recording != null) return "Уже записываю «$recName»"
        recName = name.ifBlank { "Действие ${System.currentTimeMillis() / 1000 % 100000}" }
        recording = JSONArray()
        say("запись «$recName» — показывайте, потом «Готово»", "Готово") { teachStop() }
        return "Записываю «$recName». Покажите действия и нажмите «Готово»."
    }

    fun teachStop(): String {
        val rec = recording ?: return "Запись не идёт"
        recording = null
        hideStatus()
        val name = recName
        Thread {
            try {
                JarvisApi.call(this, "routine_save", JSONObject().put("name", name).put("steps", rec), 30)
                toast("Сохранил «$name» — ${rec.length()} шагов")
            } catch (e: Exception) { toast("Не сохранил: ${e.message}") }
        }.start()
        return "Сохраняю «$name»: ${rec.length()} шагов"
    }

    private fun record(e: AccessibilityEvent, pkg: String, rec: JSONArray) {
        val src = e.source
        val l = src?.let { label(it) }?.ifBlank { null } ?: e.text?.joinToString(" ")?.take(120).orEmpty()
        val id = src?.viewIdResourceName?.substringAfter(":id/").orEmpty()
        val last = if (rec.length() > 0) rec.optJSONObject(rec.length() - 1) else null
        when (e.eventType) {
            AccessibilityEvent.TYPE_WINDOW_STATE_CHANGED ->
                if (last == null || last.optString("pkg") != pkg || last.optString("act") != "open") rec.put(JSONObject().put("act", "open").put("pkg", pkg))
            AccessibilityEvent.TYPE_VIEW_CLICKED ->
                if (l.isNotBlank() || id.isNotBlank()) rec.put(JSONObject().put("act", "click").put("label", l).put("id", id).put("pkg", pkg))
            AccessibilityEvent.TYPE_VIEW_TEXT_CHANGED -> {
                val text = e.text?.joinToString("").orEmpty()
                if (last != null && last.optString("act") == "type" && last.optString("id") == id) last.put("text", text)
                else rec.put(JSONObject().put("act", "type").put("label", src?.let { if (android.os.Build.VERSION.SDK_INT >= 26) it.hintText?.toString() else null }.orEmpty())
                    .put("id", id).put("text", text).put("pkg", pkg))
            }
        }
    }

    private fun findBy(label: String, id: String, editableOnly: Boolean): AccessibilityNodeInfo? {
        snapshot()
        return nodes.firstOrNull { n -> (!editableOnly || n.isEditable) && id.isNotBlank() && n.viewIdResourceName?.endsWith(":id/$id") == true &&
                (label.isBlank() || label(n) == label || editableOnly) }
            ?: nodes.firstOrNull { n -> (!editableOnly || n.isEditable) && label.isNotBlank() && label(n).equals(label, true) }
            ?: nodes.firstOrNull { n -> (!editableOnly || n.isEditable) && label.length > 3 && label(n).contains(label, true) }
    }

    /** Повторить сохранённое действие. Перед рискованной кнопкой — стоп. */
    fun replay(name: String): String {
        if (busy) return "Джарвис уже выполняет другое действие на телефоне"
        busy = true; stopFlag = false
        try {
            val r = JarvisApi.call(this, "routine_get", JSONObject().put("name", name), 30)
            val steps = r.optJSONArray("steps") ?: return "Не нашёл действие «$name»"
            val title = r.optString("name", name)
            say("повторяю «$title»") { stopFlag = true }
            for (k in 0 until steps.length()) {
                if (stopFlag) return "Остановлено вами"
                val s = steps.getJSONObject(k)
                Thread.sleep(900)
                when (s.optString("act")) {
                    "open" -> {
                        val i = packageManager.getLaunchIntentForPackage(s.optString("pkg"))
                        if (i != null) { startActivity(i.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)); Thread.sleep(1800) }
                    }
                    "click", "type" -> {
                        val edit = s.optString("act") == "type"
                        var n: AccessibilityNodeInfo? = null
                        for (t in 0 until 8) { n = findBy(s.optString("label"), s.optString("id"), edit); if (n != null) break; Thread.sleep(700) }
                        if (n == null) { val m = "Не нашёл «${s.optString("label").ifBlank { s.optString("id") }}» — остановился на шаге ${k + 1}"; say(m, "Понятно"); return m }
                        if (!edit && RISKY.containsMatchIn(label(n))) {
                            val m = "Дошёл до «${label(n)}» — нажмите сами"; say(m, "Понятно"); return m
                        }
                        say("«$title»: шаг ${k + 1} из ${steps.length()}") { stopFlag = true }
                        if (edit) setText(n, s.optString("text")) else tap(n)
                    }
                }
            }
            say("«$title» — готово", "Понятно"); main.postDelayed({ hideStatus() }, 10_000)
            return "Готово: «$title»"
        } catch (e: Exception) {
            return "Не получилось: ${e.message}"
        } finally { busy = false }
    }
}
