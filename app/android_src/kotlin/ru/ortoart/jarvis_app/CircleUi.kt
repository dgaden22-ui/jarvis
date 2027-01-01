package ru.ortoart.jarvis_app

import android.annotation.SuppressLint
import android.app.assist.AssistStructure
import android.content.ClipData
import android.content.ClipboardManager
import android.content.Context
import android.content.Intent
import android.graphics.Bitmap
import android.graphics.Canvas
import android.graphics.Color
import android.graphics.Paint
import android.graphics.Path
import android.graphics.PointF
import android.graphics.RectF
import android.graphics.Region
import android.graphics.drawable.GradientDrawable
import android.net.Uri
import android.os.Build
import android.os.Handler
import android.os.Looper
import android.provider.CalendarContract
import android.provider.ContactsContract
import android.provider.Settings
import android.text.InputType
import android.util.DisplayMetrics
import android.util.TypedValue
import android.view.Gravity
import android.view.MotionEvent
import android.view.View
import android.view.WindowManager
import android.view.inputmethod.EditorInfo
import android.widget.EditText
import android.widget.FrameLayout
import android.widget.HorizontalScrollView
import android.widget.LinearLayout
import android.widget.ScrollView
import android.widget.TextView
import android.widget.Toast
import java.io.ByteArrayOutputStream
import java.util.Calendar
import kotlin.math.hypot

/**
 * Экран «Обвести»: снимок экрана, обводите пальцем текст или картинку →
 * текст (прямо из приложения или распознанный) → копировать, перевести, спросить Джарвиса, умные кнопки.
 */
class CircleUi(private val ctx: Context, private val session: JarvisSession) {

    private val main = Handler(Looper.getMainLooper())
    private fun dp(v: Float) = TypedValue.applyDimension(TypedValue.COMPLEX_UNIT_DIP, v, ctx.resources.displayMetrics)
    private fun dpi(v: Float) = dp(v).toInt()

    private val accent = Color.rgb(70, 200, 255)
    private val cardBg = Color.argb(245, 12, 22, 34)
    private val muted = Color.rgb(150, 170, 190)

    val root = FrameLayout(ctx)
    private val canvas = Board(ctx)
    private val chrome = FrameLayout(ctx)
    private val hint = TextView(ctx)
    private val panel = LinearLayout(ctx)
    private val status = TextView(ctx)
    private val alt = TextView(ctx)
    private val text = EditText(ctx)
    private val chips = LinearLayout(ctx)
    private val chipsScroll = HorizontalScrollView(ctx)
    private val askRow = LinearLayout(ctx)
    private val askInput = EditText(ctx)
    private val answerBox = MaxScroll(ctx)
    private val answer = TextView(ctx)
    private val answerCopy = TextView(ctx)
    private val replies = LinearLayout(ctx)             // три варианта ответа (весь экран)
    private val whole = LinearLayout(ctx)               // кнопки «весь экран», пока ничего не обведено
    private var app = ""                                // пакет приложения под «Обвести»

    private var shot: Bitmap? = null
    private var k = 1f                                  // пикселей снимка на пиксель экрана
    private var boxes: List<Box> = emptyList()           // текст из самого приложения (с рамками)
    private var lastRect: RectF? = null
    private var cropId: String? = null
    private var gen = 0
    private var disposed = false

    data class Box(val text: String, val rect: RectF)

    init { build() }

    // ------------------------------------------------------------ данные от системы
    fun setShot(b: Bitmap) {
        shot = b
        val m = DisplayMetrics()
        @Suppress("DEPRECATION")
        (ctx.getSystemService(Context.WINDOW_SERVICE) as WindowManager).defaultDisplay.getRealMetrics(m)
        k = if (m.widthPixels > 0) b.width.toFloat() / m.widthPixels else 1f
        canvas.invalidate()
        if (lastRect == null) hint.text = "Обведите текст или картинку"
    }

    fun noShot() {
        if (boxes.isEmpty()) {
            hint.text = "Нет снимка экрана. Включите в настройках помощника «Использовать снимок экрана» и «Текст на экране» (нажмите)"
            hint.setOnClickListener { open(Intent(Settings.ACTION_VOICE_INPUT_SETTINGS)) }
        }
    }

    fun setStructure(s: AssistStructure) {
        try { app = s.activityComponent?.packageName ?: "" } catch (_: Exception) {}
        Thread {
            val out = mutableListOf<Box>()
            try {
                for (i in 0 until s.windowNodeCount) {
                    val w = s.getWindowNodeAt(i)
                    walk(w.rootViewNode, w.left.toFloat(), w.top.toFloat(), out)
                }
            } catch (_: Exception) {}
            main.post { boxes = out }
        }.start()
    }

    private fun walk(n: AssistStructure.ViewNode, px: Float, py: Float, out: MutableList<Box>) {
        if (n.visibility != View.VISIBLE) return
        val x = px + n.left; val y = py + n.top
        val t = n.text?.toString()?.trim()
        if (!t.isNullOrEmpty() && n.width > 0 && n.height > 0) out.add(Box(t, RectF(x, y, x + n.width, y + n.height)))
        val cx = x - n.scrollX; val cy = y - n.scrollY
        for (i in 0 until n.childCount) walk(n.getChildAt(i), cx, cy, out)
    }

    fun start() {
        hint.text = if (shot == null) "Снимаю экран…" else "Обведите текст или картинку"
        main.postDelayed({ if (!disposed && shot == null) noShot() }, 3000)
    }

    fun dispose() { disposed = true; gen++ }

    // ------------------------------------------------------------ интерфейс
    private fun round(color: Int, r: Float, stroke: Int = 0) = GradientDrawable().apply {
        setColor(color); cornerRadius = dp(r)
        if (stroke != 0) setStroke(dpi(1f), stroke)
    }

    private fun pill(label: String, primary: Boolean = false, onTap: () -> Unit) = TextView(ctx).apply {
        text = label; textSize = 14f; gravity = Gravity.CENTER
        setTextColor(if (primary) Color.rgb(5, 20, 30) else Color.WHITE)
        background = round(if (primary) accent else Color.argb(255, 28, 44, 62), 18f)
        setPadding(dpi(12f), dpi(8f), dpi(12f), dpi(8f))
        setOnClickListener { onTap() }
    }

    @SuppressLint("ClickableViewAccessibility")
    private fun build() {
        root.addView(canvas, FrameLayout.LayoutParams(-1, -1))
        root.addView(chrome, FrameLayout.LayoutParams(-1, -1))
        root.setOnApplyWindowInsetsListener { _, ins ->
            @Suppress("DEPRECATION")
            chrome.setPadding(0, ins.systemWindowInsetTop, 0, ins.systemWindowInsetBottom)
            ins
        }

        // верх: подсказка, голос, закрыть
        val top = LinearLayout(ctx).apply {
            orientation = LinearLayout.HORIZONTAL; gravity = Gravity.CENTER_VERTICAL
            setPadding(dpi(10f), dpi(8f), dpi(10f), 0)
        }
        hint.apply {
            setTextColor(Color.WHITE); textSize = 14f
            background = round(Color.argb(200, 12, 22, 34), 20f)
            setPadding(dpi(14f), dpi(9f), dpi(14f), dpi(9f))
        }
        top.addView(hint, LinearLayout.LayoutParams(0, -2, 1f))
        top.addView(pill("🎤") { session.close(); main.postDelayed({ Circle.voice(ctx) }, 200) },
            LinearLayout.LayoutParams(-2, -2).apply { leftMargin = dpi(8f) })
        top.addView(pill("✕") { session.close() }, LinearLayout.LayoutParams(-2, -2).apply { leftMargin = dpi(6f) })
        chrome.addView(top, FrameLayout.LayoutParams(-1, -2, Gravity.TOP))

        // низ: карточка с текстом и действиями
        panel.apply {
            orientation = LinearLayout.VERTICAL
            background = round(cardBg, 22f, Color.argb(90, 70, 200, 255))
            setPadding(dpi(14f), dpi(12f), dpi(14f), dpi(12f))
            visibility = View.GONE
            isClickable = true                                  // касания не проходят на снимок
        }
        val head = LinearLayout(ctx).apply { orientation = LinearLayout.HORIZONTAL; gravity = Gravity.CENTER_VERTICAL }
        status.apply { setTextColor(muted); textSize = 12f }
        alt.apply {
            setTextColor(accent); textSize = 12f; visibility = View.GONE
            setPadding(dpi(8f), dpi(4f), 0, dpi(4f))
        }
        head.addView(status, LinearLayout.LayoutParams(0, -2, 1f))
        head.addView(alt)
        panel.addView(head)

        text.apply {
            setTextColor(Color.WHITE); textSize = 15f; setHintTextColor(muted)
            background = round(Color.argb(255, 20, 34, 50), 12f)
            setPadding(dpi(10f), dpi(8f), dpi(10f), dpi(8f))
            maxLines = 7; minLines = 1; isVerticalScrollBarEnabled = true
            inputType = InputType.TYPE_CLASS_TEXT or InputType.TYPE_TEXT_FLAG_MULTI_LINE
            gravity = Gravity.TOP or Gravity.START
        }
        panel.addView(text, LinearLayout.LayoutParams(-1, -2).apply { topMargin = dpi(6f) })

        chips.orientation = LinearLayout.HORIZONTAL
        chipsScroll.isHorizontalScrollBarEnabled = false
        chipsScroll.addView(chips)
        panel.addView(chipsScroll, LinearLayout.LayoutParams(-1, -2).apply { topMargin = dpi(8f) })

        val acts = LinearLayout(ctx).apply { orientation = LinearLayout.HORIZONTAL }
        fun act(label: String, f: () -> Unit) = acts.addView(pill(label, onTap = f),
            LinearLayout.LayoutParams(0, -2, 1f).apply { marginEnd = dpi(6f) })
        act("📋 Копировать") { copy(picked(), "Скопировано") }
        act("🌐 Перевести") { translate() }
        act("✨ Спросить") { toggleAsk() }
        act("↗") { share() }
        panel.addView(acts, LinearLayout.LayoutParams(-1, -2).apply { topMargin = dpi(8f) })

        // спросить Джарвиса
        askRow.apply { orientation = LinearLayout.VERTICAL; visibility = View.GONE }
        val quick = LinearLayout(ctx).apply { orientation = LinearLayout.HORIZONTAL }
        for (q in listOf("Объясни", "Кратко", "Ответь на это сообщение", "Что это?")) {
            quick.addView(pill(q) { askJarvis(q) }, LinearLayout.LayoutParams(-2, -2).apply { marginEnd = dpi(6f) })
        }
        askRow.addView(HorizontalScrollView(ctx).apply { isHorizontalScrollBarEnabled = false; addView(quick) },
            LinearLayout.LayoutParams(-1, -2).apply { topMargin = dpi(8f) })
        val line = LinearLayout(ctx).apply { orientation = LinearLayout.HORIZONTAL; gravity = Gravity.CENTER_VERTICAL }
        askInput.apply {
            hint = "Ваш вопрос о выделенном…"; setHintTextColor(muted); setTextColor(Color.WHITE); textSize = 15f
            background = round(Color.argb(255, 20, 34, 50), 12f)
            setPadding(dpi(10f), dpi(8f), dpi(10f), dpi(8f))
            imeOptions = EditorInfo.IME_ACTION_SEND
            inputType = InputType.TYPE_CLASS_TEXT or InputType.TYPE_TEXT_FLAG_CAP_SENTENCES
            setOnEditorActionListener { _, id, _ -> if (id == EditorInfo.IME_ACTION_SEND) { sendAsk(); true } else false }
        }
        line.addView(askInput, LinearLayout.LayoutParams(0, -2, 1f))
        line.addView(pill("➤", primary = true) { sendAsk() }, LinearLayout.LayoutParams(-2, -2).apply { leftMargin = dpi(6f) })
        askRow.addView(line, LinearLayout.LayoutParams(-1, -2).apply { topMargin = dpi(6f) })
        panel.addView(askRow, LinearLayout.LayoutParams(-1, -2))

        // ответ
        answer.apply {
            setTextColor(Color.WHITE); textSize = 15f; setTextIsSelectable(true)
            setLineSpacing(0f, 1.15f)
        }
        answerBox.maxH = (ctx.resources.displayMetrics.heightPixels * 0.32f).toInt()
        answerBox.addView(answer)
        answerBox.visibility = View.GONE
        answerBox.background = round(Color.argb(255, 16, 40, 58), 12f)
        answerBox.setPadding(dpi(10f), dpi(8f), dpi(10f), dpi(8f))
        panel.addView(answerBox, LinearLayout.LayoutParams(-1, -2).apply { topMargin = dpi(8f) })
        answerCopy.apply {
            text = "Копировать ответ"; setTextColor(accent); textSize = 13f; visibility = View.GONE
            setPadding(0, dpi(6f), 0, 0)
            setOnClickListener { copy(answer.text.toString(), "Ответ скопирован") }
        }
        panel.addView(answerCopy)

        chrome.addView(panel, FrameLayout.LayoutParams(-1, -2, Gravity.BOTTOM).apply {
            leftMargin = dpi(8f); rightMargin = dpi(8f); bottomMargin = dpi(8f)
        })

        replies.orientation = LinearLayout.VERTICAL
        panel.addView(replies, LinearLayout.LayoutParams(-1, -2).apply { topMargin = dpi(6f) })

        // весь экран: три ответа, перевод, проверка (пока ничего не обведено)
        whole.apply { orientation = LinearLayout.HORIZONTAL; setPadding(dpi(8f), 0, dpi(8f), dpi(10f)) }
        fun w(label: String, f: () -> Unit) = whole.addView(pill(label, onTap = f),
            LinearLayout.LayoutParams(0, -2, 1f).apply { marginEnd = dpi(6f) })
        w("💬 3 ответа") { wholeScreen("replies") }
        w("🌐 Перевод") { wholeScreen("translate") }
        w("🔎 Проверить") { wholeScreen("check") }
        w("📝 Заметка") { wholeScreen("note") }
        chrome.addView(whole, FrameLayout.LayoutParams(-1, -2, Gravity.BOTTOM))

        canvas.onSelect = { rect, tap, pt -> select(rect, tap, pt) }
    }

    // ------------------------------------------------------------ весь экран (08.12.2026)
    private fun screenText(): String = dedupe(boxes)
        .filter { it.rect.width() > 0 }
        .sortedWith(compareBy({ (it.rect.top / dp(14f)).toInt() }, { it.rect.left }))
        .joinToString("\n") { it.text }

    /** Текст всего экрана (из приложения, иначе распознанный по снимку) → три ответа / перевод / проверка на ПК. */
    private fun wholeScreen(mode: String) {
        val g = ++gen
        whole.visibility = View.GONE
        hideAnswer()
        val label = when (mode) { "replies" -> "Придумываю ответы…"; "translate" -> "Перевожу экран…"; "note" -> "Записываю в заметки…"; else -> "Проверяю…" }
        panel.visibility = View.VISIBLE
        status.text = "Весь экран"; alt.visibility = View.GONE; chips.removeAllViews()
        answerBox.visibility = View.VISIBLE; answer.text = label; answer.setTextColor(muted)
        Thread {
            try {
                var t = screenText()
                if (t.length < 20 && shot != null) {
                    val full = RectF(0f, 0f, ctx.resources.displayMetrics.widthPixels.toFloat(), ctx.resources.displayMetrics.heightPixels.toFloat())
                    val (id, _) = ensureCrop(full) ?: throw IllegalStateException("нет снимка экрана")
                    t = JarvisApi.call(ctx, "ocr", org.json.JSONObject().put("file", id), 90).optString("text").trim()
                }
                if (t.isBlank()) throw IllegalStateException("на экране не нашлось текста")
                main.post { if (g == gen && !disposed) text.setText(t.take(4000)) }
                val r = if (mode == "note") JarvisApi.call(ctx, "notes_from_screen", org.json.JSONObject().put("text", t.take(12000)).put("app", app), 120)
                    else JarvisApi.call(ctx, "screen_ai", org.json.JSONObject().put("mode", mode).put("text", t.take(12000)).put("app", app), 180)
                main.post {
                    if (g != gen || disposed) return@post
                    answer.setTextColor(Color.WHITE)
                    val arr = r.optJSONArray("replies")
                    if (arr != null && arr.length() > 0) {
                        answer.text = r.optString("about").ifBlank { "Варианты ответа — нажмите, чтобы вставить:" }
                        showReplies((0 until arr.length()).map { arr.optString(it) }.filter { it.isNotBlank() })
                    } else {
                        answer.text = r.optString("text").ifBlank { "Пустой ответ" }
                        answerCopy.visibility = View.VISIBLE
                    }
                    answerBox.post { answerBox.scrollTo(0, 0) }
                }
            } catch (e: Exception) {
                val m = e.message ?: "нет связи"
                main.post {
                    if (g != gen || disposed) return@post
                    answer.setTextColor(Color.WHITE)
                    answer.text = "Не получилось: " + if (m.contains("неизвестная команда")) "обновите Джарвиса на компьютере" else m
                }
            }
        }.start()
    }

    private fun showReplies(list: List<String>) {
        replies.removeAllViews()
        for (r in list) {
            replies.addView(TextView(ctx).apply {
                text = r; setTextColor(Color.WHITE); textSize = 15f
                background = round(Color.argb(255, 18, 52, 74), 14f, Color.argb(120, 70, 200, 255))
                setPadding(dpi(12f), dpi(10f), dpi(12f), dpi(10f))
                setOnClickListener { insertReply(r) }
            }, LinearLayout.LayoutParams(-1, -2).apply { topMargin = dpi(6f) })
        }
    }

    /** Вставить ответ в поле ввода приложения (служба спецвозможностей), иначе — в буфер. Отправляете вы сами. */
    private fun insertReply(r: String) {
        (ctx.getSystemService(Context.CLIPBOARD_SERVICE) as ClipboardManager).setPrimaryClip(ClipData.newPlainText("Джарвис", r))
        val a11y = JarvisA11y.instance
        session.close()
        if (a11y != null) main.postDelayed({ if (!a11y.insert(r)) toast("Скопировано — вставьте в поле") else toast("Вставил — проверьте и отправьте") }, 450)
        else toast("Скопировано — вставьте в поле и отправьте")
    }

    // ------------------------------------------------------------ выделение → текст
    private fun select(rect: RectF, tap: Boolean, pt: PointF) {
        val g = ++gen
        cropId = null
        whole.visibility = View.GONE
        hideAnswer()
        askRow.visibility = View.GONE
        val picked: List<Box> = if (tap) {
            boxes.filter { it.rect.contains(pt.x, pt.y) }.minByOrNull { it.rect.width() * it.rect.height() }?.let { listOf(it) } ?: emptyList()
        } else {
            val screen = ctx.resources.displayMetrics.let { it.widthPixels * it.heightPixels.toFloat() }
            boxes.filter { b ->
                val i = RectF()
                val ov = if (i.setIntersect(b.rect, rect)) i.width() * i.height() / maxOf(1f, b.rect.width() * b.rect.height()) else 0f
                ov >= 0.45f || (b.rect.contains(rect.centerX(), rect.centerY()) && b.rect.width() * b.rect.height() < screen * 0.4f && ov > 0.1f)
            }
        }
        val clean = dedupe(picked).sortedWith(compareBy({ (it.rect.top / dp(14f)).toInt() }, { it.rect.left }))
        lastRect = if (tap) clean.firstOrNull()?.rect?.let { RectF(it) } else rect
        if (tap && clean.isEmpty()) { hint.text = "Обведите пальцем нужное место"; return }
        hint.text = "Обведите заново, чтобы выбрать другое"
        canvas.lines = clean.map { it.rect }
        canvas.invalidate()
        if (clean.isNotEmpty()) {
            show(clean.joinToString("\n") { it.text }, "Текст с экрана")
            alt.text = "По картинке"; alt.visibility = if (shot != null) View.VISIBLE else View.GONE
            alt.setOnClickListener { ocr(lastRect ?: rect, gen) }
        } else {
            ocr(rect, g)
        }
    }

    private fun dedupe(list: List<Box>): List<Box> = list.filter { a ->
        list.none { b -> b !== a && b.text.length > a.text.length && b.text.contains(a.text) && RectF(b.rect).apply { inset(-4f, -4f) }.contains(a.rect) }
    }.distinctBy { it.text + "|" + it.rect.left.toInt() / 8 + "|" + it.rect.top.toInt() / 8 }

    private fun show(t: String, label: String) {
        panel.visibility = View.VISIBLE
        status.text = label
        text.setText(t)
        smart(t)
    }

    private fun crop(rect: RectF): Pair<ByteArray, FloatArray>? {
        val b = shot ?: return null
        val pad = dp(10f)
        val l = ((rect.left - pad) * k).toInt().coerceIn(0, b.width - 1)
        val t = ((rect.top - pad) * k).toInt().coerceIn(0, b.height - 1)
        val r = ((rect.right + pad) * k).toInt().coerceIn(l + 1, b.width)
        val bt = ((rect.bottom + pad) * k).toInt().coerceIn(t + 1, b.height)
        if (r - l < 12 || bt - t < 12) return null
        var c = Bitmap.createBitmap(b, l, t, r - l, bt - t)
        val max = 1800f
        var d = 1f
        if (maxOf(c.width, c.height) > max) {
            d = max / maxOf(c.width, c.height)
            c = Bitmap.createScaledBitmap(c, (c.width * d).toInt(), (c.height * d).toInt(), true)
        }
        val out = ByteArrayOutputStream()
        c.compress(Bitmap.CompressFormat.JPEG, 88, out)
        return out.toByteArray() to floatArrayOf(l.toFloat(), t.toFloat(), d)
    }

    private fun ensureCrop(rect: RectF): Pair<String, FloatArray>? {
        val (bytes, geo) = crop(rect) ?: return null
        val id = cropId ?: JarvisApi.upload(ctx, "экран.jpg", bytes).also { cropId = it }
        return id to geo
    }

    private fun ocr(rect: RectF, g: Int) {
        if (shot == null) { show("", "Нет снимка экрана — распознать нечего"); return }
        panel.visibility = View.VISIBLE
        status.text = "Распознаю…"; alt.visibility = View.GONE
        text.setText(""); chips.removeAllViews()
        Thread {
            try {
                val (id, geo) = ensureCrop(rect) ?: throw IllegalStateException("слишком маленькая область")
                val r = JarvisApi.call(ctx, "ocr", org.json.JSONObject().put("file", id), 90)
                val t = r.optString("text").trim()
                val arr = r.optJSONArray("lines")
                val rects = mutableListOf<RectF>()
                if (arr != null) for (i in 0 until arr.length()) {
                    val o = arr.optJSONObject(i) ?: continue
                    fun sx(v: Double) = ((geo[0] + v / geo[2]) / k).toFloat()
                    fun sy(v: Double) = ((geo[1] + v / geo[2]) / k).toFloat()
                    val x = o.optDouble("x"); val y = o.optDouble("y")
                    rects.add(RectF(sx(x), sy(y), sx(x + o.optDouble("w")), sy(y + o.optDouble("h"))))
                }
                main.post {
                    if (g != gen || disposed) return@post
                    canvas.lines = rects; canvas.invalidate()
                    if (t.isEmpty()) {
                        show("", "Текста не нашёл — можно спросить Джарвиса, что на картинке")
                        toggleAsk(true)
                    } else show(t, "Распознанный текст")
                }
            } catch (e: Exception) {
                main.post {
                    if (g != gen || disposed) return@post
                    show("", "Не распознал: ${e.message ?: "нет связи с Джарвисом"}")
                    alt.text = "Пусть прочитает Claude"; alt.visibility = View.VISIBLE
                    alt.setOnClickListener { askJarvis("Перепиши дословно весь текст с картинки. Только текст, без пояснений.") }
                }
            }
        }.start()
    }

    // ------------------------------------------------------------ действия
    private fun picked(): String {
        val s = text.selectionStart; val e = text.selectionEnd
        val all = text.text.toString()
        return if (s in 0 until e && e <= all.length) all.substring(s, e) else all
    }

    private fun copy(t: String, msg: String) {
        if (t.isBlank()) { toast("Нечего копировать"); return }
        (ctx.getSystemService(Context.CLIPBOARD_SERVICE) as ClipboardManager).setPrimaryClip(ClipData.newPlainText("Джарвис", t))
        toast(msg)
    }

    private fun toast(s: String) = Toast.makeText(ctx, s, Toast.LENGTH_SHORT).show()

    private fun share() {
        val t = picked()
        if (t.isBlank()) { toast("Нечего отправить"); return }
        open(Intent.createChooser(Intent(Intent.ACTION_SEND).setType("text/plain").putExtra(Intent.EXTRA_TEXT, t), "Отправить"))
    }

    private fun open(i: Intent) {
        try { ctx.startActivity(i.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)) } catch (_: Exception) { toast("Не нашёл приложение"); return }
        session.close()
    }

    private fun translate() {
        val t = picked()
        if (t.isBlank()) { toast("Сначала выделите текст"); return }
        val letters = t.count { it.isLetter() }
        val ru = t.count { it in 'а'..'я' || it in 'А'..'Я' || it == 'ё' || it == 'Ё' }
        val to = if (letters > 0 && ru * 1.0 / letters > 0.5) "английский" else "русский"
        run("Перевожу на $to…") {
            JarvisApi.ask(ctx, "Переведи на $to язык. Ответь только переводом, без пояснений:\n<<<\n$t\n>>>")
        }
    }

    private fun toggleAsk(force: Boolean = false) {
        askRow.visibility = if (force || askRow.visibility != View.VISIBLE) View.VISIBLE else View.GONE
        if (askRow.visibility == View.VISIBLE) askInput.requestFocus()
    }

    private fun sendAsk() {
        val q = askInput.text.toString().trim()
        if (q.isEmpty()) { toast("Напишите вопрос"); return }
        askJarvis(q)
    }

    /** Вопрос Джарвису: сам текст + картинка выделенного (Claude видит картинку, DeepSeek получит распознанный текст). */
    private fun askJarvis(q: String) {
        val t = picked().trim()
        val rect = lastRect
        run("Джарвис думает…") {
            val files = if (rect != null && shot != null) listOfNotNull(try { ensureCrop(rect)?.first } catch (_: Exception) { null })
                        else emptyList()
            val body = buildString {
                append(q)
                append("\n\n[Выделено на экране телефона")
                if (files.isNotEmpty()) append(", картинка приложена")
                append("]")
                if (t.isNotEmpty()) append("\n<<<\n").append(t.take(6000)).append("\n>>>")
            }
            JarvisApi.ask(ctx, body, files)
        }
    }

    private fun run(label: String, job: () -> String) {
        val g = gen
        answerBox.visibility = View.VISIBLE; answerCopy.visibility = View.GONE
        answer.text = label; answer.setTextColor(muted)
        Thread {
            val r = try { job().ifBlank { "Пустой ответ" } } catch (e: Exception) { "Не получилось: ${e.message ?: "нет связи"}" }
            main.post {
                if (g != gen || disposed) return@post
                answer.setTextColor(Color.WHITE); answer.text = r
                answerCopy.visibility = View.VISIBLE
                answerBox.post { answerBox.scrollTo(0, 0) }
            }
        }.start()
    }

    private fun hideAnswer() { answerBox.visibility = View.GONE; answerCopy.visibility = View.GONE; answer.text = ""; replies.removeAllViews() }

    // ------------------------------------------------------------ умные кнопки
    private fun chip(label: String, f: () -> Unit) {
        chips.addView(pill(label, onTap = f).apply {
            background = round(Color.argb(255, 18, 52, 74), 18f, Color.argb(120, 70, 200, 255))
        }, LinearLayout.LayoutParams(-2, -2).apply { marginEnd = dpi(6f) })
    }

    private fun phoneAct(action: String, arg: String) {
        Thread {
            val r = try { PhoneActions(ctx.applicationContext).run(action, listOf(arg)) } catch (_: Exception) { null }
            main.post { if (r != null && r.ok) session.close() else toast(r?.text ?: "Не получилось") }
        }.start()
    }

    private fun smart(t: String) {
        chips.removeAllViews()
        chip("📝 В заметки") {
            run("Записываю в заметки…") {
                JarvisApi.call(ctx, "notes_from_screen", org.json.JSONObject().put("text", t.take(6000)).put("app", app).put("picked", true), 120)
                    .optString("text")
            }
        }
        val f = Smart.find(t)
        for (p in f.phones) {
            chip("📞 ${p.pretty}") { phoneAct("call", p.digits) }
            chip("👤 Сохранить") {
                val i = Intent(ContactsContract.Intents.Insert.ACTION).setType(ContactsContract.RawContacts.CONTENT_TYPE)
                    .putExtra(ContactsContract.Intents.Insert.PHONE, p.digits)
                f.names.firstOrNull()?.let { i.putExtra(ContactsContract.Intents.Insert.NAME, it) }
                open(i)
            }
            chip("🦷 1С по номеру") { run("Ищу в 1С…") { JarvisApi.ask(ctx, "Найди в 1С пациента с телефоном ${p.digits}: ФИО, ближайшая запись, долг.") } }
        }
        for (n in f.names) chip("🦷 1С: $n") {
            run("Ищу в 1С…") { JarvisApi.ask(ctx, "Найди в 1С пациента «$n»: телефон, ближайшая запись, последний визит, долг.") }
        }
        f.whenAt?.let { w ->
            val title = t.lineSequence().map { it.trim() }.firstOrNull { it.isNotEmpty() }?.take(60) ?: "Событие"
            chip("📅 ${w.label}") {
                val i = Intent(Intent.ACTION_INSERT, CalendarContract.Events.CONTENT_URI)
                    .putExtra(CalendarContract.EXTRA_EVENT_BEGIN_TIME, w.cal.timeInMillis)
                    .putExtra(CalendarContract.EXTRA_EVENT_END_TIME, w.cal.timeInMillis + 60 * 60_000L)
                    .putExtra(CalendarContract.Events.TITLE, title)
                    .putExtra(CalendarContract.Events.DESCRIPTION, t.take(2000))
                if (!w.hasTime) i.putExtra(CalendarContract.EXTRA_EVENT_ALL_DAY, true)
                f.addresses.firstOrNull()?.let { i.putExtra(CalendarContract.Events.EVENT_LOCATION, it) }
                open(i)
            }
            chip("⏰ Напомнить") { run("Ставлю напоминание…") { JarvisApi.ask(ctx, "Напомни мне ${w.spoken}: $title") } }
        }
        for (a in f.addresses) chip("🗺 Маршрут: ${a.take(28)}") { phoneAct("navigate", a) }
        for (u in f.urls) chip("🔗 ${u.removePrefix("https://").removePrefix("http://").take(26)}") {
            open(Intent(Intent.ACTION_VIEW, Uri.parse(if (u.startsWith("http")) u else "https://$u")))
        }
        for (e in f.emails) chip("✉ $e") { open(Intent(Intent.ACTION_SENDTO, Uri.parse("mailto:$e"))) }
        f.code?.let { c -> chip("🔑 Код $c") { copy(c, "Код скопирован") } }
        if (Regex("(Exception|Error|error:|Traceback|at [\\w.]+\\(|\\bdef |\\bfun |;\\s*$|\\{\\s*$|Ошибка|не удалось)", RegexOption.MULTILINE).containsMatchIn(t))
            chip("🛠 Решение") { askJarvis("Это код или сообщение об ошибке. Объясни причину и дай решение по шагам, коротко.") }
        chip("💡 Что это и цена") { askJarvis("Что это? Если это товар — назови модель и примерную цену в России сейчас; если термин — объясни суть в 2–3 фразах.") }
        chipsScroll.visibility = if (chips.childCount > 0) View.VISIBLE else View.GONE
    }

    // ------------------------------------------------------------ холст: снимок + обводка
    inner class Board(c: Context) : View(c) {
        var onSelect: ((RectF, Boolean, PointF) -> Unit)? = null
        var lines: List<RectF> = emptyList()
        private val loc = IntArray(2)
        private val path = Path()
        private var closed = false
        private var drawing = false
        private var travel = 0f
        private var lx = 0f; private var ly = 0f
        private var sx0 = 0f; private var sy0 = 0f
        private val glow = Paint(Paint.ANTI_ALIAS_FLAG).apply {
            style = Paint.Style.STROKE; strokeWidth = dp(9f); color = Color.argb(70, 70, 200, 255)
            strokeCap = Paint.Cap.ROUND; strokeJoin = Paint.Join.ROUND
        }
        private val stroke = Paint(Paint.ANTI_ALIAS_FLAG).apply {
            style = Paint.Style.STROKE; strokeWidth = dp(3f); color = Color.rgb(140, 225, 255)
            strokeCap = Paint.Cap.ROUND; strokeJoin = Paint.Join.ROUND
        }
        private val hl = Paint(Paint.ANTI_ALIAS_FLAG).apply { color = Color.argb(60, 70, 200, 255) }
        private val hlStroke = Paint(Paint.ANTI_ALIAS_FLAG).apply {
            style = Paint.Style.STROKE; strokeWidth = dp(1.2f); color = Color.argb(200, 120, 220, 255)
        }

        override fun onDraw(c: Canvas) {
            getLocationOnScreen(loc)
            c.save()
            c.translate(-loc[0].toFloat(), -loc[1].toFloat())
            shot?.let { b ->
                c.save(); c.scale(1f / k, 1f / k); c.drawBitmap(b, 0f, 0f, null); c.restore()
            }
            c.save()
            if (!path.isEmpty && (closed || drawing)) {
                if (Build.VERSION.SDK_INT >= 26) c.clipOutPath(path)
                else @Suppress("DEPRECATION") c.clipPath(path, Region.Op.DIFFERENCE)
            }
            c.drawColor(Color.argb(if (closed) 150 else 95, 0, 0, 0))
            c.restore()
            val r = dp(4f)
            for (x in lines) { c.drawRoundRect(x, r, r, hl); c.drawRoundRect(x, r, r, hlStroke) }
            if (!path.isEmpty) { c.drawPath(path, glow); c.drawPath(path, stroke) }
            c.restore()
        }

        @SuppressLint("ClickableViewAccessibility")
        override fun onTouchEvent(e: MotionEvent): Boolean {
            val x = e.rawX; val y = e.rawY
            when (e.actionMasked) {
                MotionEvent.ACTION_DOWN -> {
                    path.reset(); path.moveTo(x, y); closed = false; drawing = true; travel = 0f
                    lx = x; ly = y; sx0 = x; sy0 = y; lines = emptyList()
                }
                MotionEvent.ACTION_MOVE -> {
                    travel += hypot(x - lx, y - ly)
                    path.quadTo(lx, ly, (x + lx) / 2, (y + ly) / 2); lx = x; ly = y
                }
                MotionEvent.ACTION_UP -> {
                    drawing = false
                    if (travel < dp(18f)) {
                        path.reset()
                        onSelect?.invoke(RectF(x, y, x + 1, y + 1), true, PointF(x, y))
                    } else {
                        path.lineTo(x, y); path.close(); closed = true
                        val b = RectF(); path.computeBounds(b, true)
                        onSelect?.invoke(b, false, PointF(b.centerX(), b.centerY()))
                    }
                }
                MotionEvent.ACTION_CANCEL -> { drawing = false; path.reset() }
            }
            invalidate()
            return true
        }
    }

    /** Прокрутка с ограничением высоты (длинный ответ Джарвиса). */
    class MaxScroll(c: Context) : ScrollView(c) {
        var maxH = 0
        override fun onMeasure(w: Int, h: Int) {
            val hs = if (maxH > 0) MeasureSpec.makeMeasureSpec(maxH, MeasureSpec.AT_MOST) else h
            super.onMeasure(w, hs)
        }
    }
}

/** Поиск в тексте: телефоны, ФИО, даты, адреса, ссылки, почта, коды. */
object Smart {
    data class Phone(val digits: String, val pretty: String)
    data class When(val cal: Calendar, val hasTime: Boolean, val label: String, val spoken: String)
    data class Found(val phones: List<Phone>, val names: List<String>, val whenAt: When?, val addresses: List<String>,
                     val urls: List<String>, val emails: List<String>, val code: String?)

    private val months = listOf("январ", "феврал", "март", "апрел", "ма", "июн", "июл", "август", "сентябр", "октябр", "ноябр", "декабр")
    private val monthsGen = listOf("января", "февраля", "марта", "апреля", "мая", "июня", "июля", "августа", "сентября", "октября", "ноября", "декабря")

    fun find(t: String): Found {
        val phones = Regex("(?<![\\d+])(?:\\+7|8|7)[\\s(\\-]*\\d{3}[\\s)\\-]*\\d{3}[\\s\\-]*\\d{2}[\\s\\-]*\\d{2}(?!\\d)")
            .findAll(t).map { m ->
                var d = m.value.filter { it.isDigit() }
                if (d.length == 11 && (d[0] == '8' || d[0] == '7')) d = "7" + d.substring(1)
                val p = "+${d[0]} ${d.substring(1, 4)} ${d.substring(4, 7)}-${d.substring(7, 9)}-${d.substring(9, 11)}"
                Phone("+$d", p)
            }.distinctBy { it.digits }.take(3).toList()

        val names = (Regex("\\b[А-ЯЁ][а-яё]+(?:-[А-ЯЁ][а-яё]+)?\\s+[А-ЯЁ][а-яё]+\\s+[А-ЯЁ][а-яё]+(?:вич|вна|ична|чна|оглы|кызы)\\b").findAll(t).map { it.value } +
            Regex("\\b[А-ЯЁ][а-яё]{2,}\\s+[А-ЯЁ]\\.\\s?[А-ЯЁ]\\.").findAll(t).map { it.value })
            .map { it.replace(Regex("\\s+"), " ") }.distinct().take(2).toList()

        val urls = Regex("(?:https?://|www\\.)[^\\s<>\"«»]+").findAll(t).map { it.value.trimEnd('.', ',', ')', ';') }.distinct().take(2).toList()
        val emails = Regex("[\\w.+-]+@[\\w-]+(?:\\.[\\w-]+)+").findAll(t).map { it.value }.distinct().take(2).toList()

        val addr = Regex("(?:(?:г\\.|город)\\s*[А-ЯЁ][а-яё-]+,?\\s*)?(?:ул\\.|улица|пр-т|пр\\.|проспект|пер\\.|переулок|бульвар|б-р|шоссе|наб\\.|набережная|площадь|пл\\.|тракт)\\s*[А-ЯЁ0-9][А-Яа-яЁё0-9 .-]{1,40}?,?\\s*(?:д\\.|дом)?\\s*\\d+[а-яА-Я]?(?:/\\d+)?",
            RegexOption.IGNORE_CASE).findAll(t).map { it.value.trim().trimEnd(',') }.distinct().take(2).toList()

        val code = if (Regex("код|code|парол", RegexOption.IGNORE_CASE).containsMatchIn(t))
            Regex("(?<![\\d-])\\d{4,6}(?![\\d-])").find(t)?.value else null

        return Found(phones, names, date(t), addr, urls, emails, code)
    }

    private fun date(t0: String): When? {
        val t = t0.lowercase().replace('ё', 'е')
        val now = Calendar.getInstance()
        val c = Calendar.getInstance()
        var found = false
        Regex("(?<![\\d.])(\\d{1,2})[./](\\d{1,2})(?:[./](\\d{2,4}))?(?![\\d])").find(t)?.let { m ->
            val d = m.groupValues[1].toInt(); val mo = m.groupValues[2].toInt()
            if (d in 1..31 && mo in 1..12) {
                var y = m.groupValues[3].toIntOrNull() ?: now.get(Calendar.YEAR)
                if (y < 100) y += 2000
                c.set(y, mo - 1, d); found = true
                if (m.groupValues[3].isEmpty() && c.before(now) && now.get(Calendar.MONTH) - (mo - 1) > 2) c.add(Calendar.YEAR, 1)
            }
        }
        if (!found) Regex("(?<!\\d)(\\d{1,2})\\s+(январ|феврал|март|апрел|ма[яй]|июн|июл|август|сентябр|октябр|ноябр|декабр)\\S*").find(t)?.let { m ->
            val d = m.groupValues[1].toInt()
            val key = m.groupValues[2].let { if (it.startsWith("ма")) "ма" else it }
            val mo = months.indexOf(key)
            if (d in 1..31 && mo >= 0) {
                c.set(now.get(Calendar.YEAR), mo, d); found = true
                if (c.before(now) && now.get(Calendar.MONTH) - mo > 2) c.add(Calendar.YEAR, 1)
            }
        }
        if (!found) {
            val shift = when {
                Regex("\\bпослезавтра\\b").containsMatchIn(t) -> 2
                Regex("\\bзавтра\\b").containsMatchIn(t) -> 1
                Regex("\\bсегодня\\b").containsMatchIn(t) -> 0
                else -> null
            }
            if (shift != null) { c.add(Calendar.DAY_OF_MONTH, shift); found = true }
        }
        val tm = Regex("(?<![\\d.:])(?:в\\s+)?([01]?\\d|2[0-3]):([0-5]\\d)(?![\\d])").find(t)
            ?: Regex("\\bв\\s+([01]?\\d|2[0-3])[.]([0-5]\\d)\\b").find(t)
        val hasTime = tm != null
        if (tm != null) {
            c.set(Calendar.HOUR_OF_DAY, tm.groupValues[1].toInt()); c.set(Calendar.MINUTE, tm.groupValues[2].toInt())
            c.set(Calendar.SECOND, 0); c.set(Calendar.MILLISECOND, 0)
            if (!found) { found = true; if (c.before(now)) c.add(Calendar.DAY_OF_MONTH, 1) }
        } else {
            c.set(Calendar.HOUR_OF_DAY, 9); c.set(Calendar.MINUTE, 0)
        }
        if (!found) return null
        val day = "${c.get(Calendar.DAY_OF_MONTH)} ${monthsGen[c.get(Calendar.MONTH)]}"
        val time = if (hasTime) " в %d:%02d".format(c.get(Calendar.HOUR_OF_DAY), c.get(Calendar.MINUTE)) else ""
        val yr = if (c.get(Calendar.YEAR) != now.get(Calendar.YEAR)) " ${c.get(Calendar.YEAR)}" else ""
        return When(c, hasTime, "В календарь: $day$time", "$day$yr$time")
    }
}
