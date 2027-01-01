package ru.ortoart.jarvis_app

import android.animation.ValueAnimator
import android.annotation.SuppressLint
import android.content.Context
import android.content.Intent
import android.graphics.Canvas
import android.graphics.Color
import android.graphics.Paint
import android.graphics.PixelFormat
import android.graphics.RadialGradient
import android.graphics.Shader
import android.os.Build
import android.text.TextUtils
import android.util.TypedValue
import android.view.Gravity
import android.view.MotionEvent
import android.view.View
import android.view.WindowManager
import android.view.animation.LinearInterpolator
import android.widget.LinearLayout
import android.widget.TextView
import kotlin.math.sin

/** Небольшой полупрозрачный шар Джарвиса в нижней трети экрана — поверх любых приложений. */
class OrbOverlay(private val ctx: Context, private val onTap: () -> Unit, private val onOutside: () -> Unit,
                 private val onLong: (() -> Unit)? = null) {

    enum class State { LISTEN, THINK, SPEAK, DONE }

    private val wm = ctx.getSystemService(Context.WINDOW_SERVICE) as WindowManager
    private var root: LinearLayout? = null
    private var orb: OrbView? = null
    private var caption: TextView? = null

    private fun dp(v: Float) = TypedValue.applyDimension(TypedValue.COMPLEX_UNIT_DIP, v, ctx.resources.displayMetrics).toInt()

    @SuppressLint("ClickableViewAccessibility")
    fun show() {
        if (root != null) return
        val o = OrbView(ctx)
        val t = TextView(ctx).apply {
            setTextColor(Color.WHITE); textSize = 14f; gravity = Gravity.CENTER; maxLines = 3
            ellipsize = TextUtils.TruncateAt.END
            setShadowLayer(6f, 0f, 1f, Color.BLACK)
            setPadding(dp(16f), dp(6f), dp(16f), dp(4f))
            setBackgroundColor(Color.TRANSPARENT)
        }
        val r = LinearLayout(ctx).apply {
            orientation = LinearLayout.VERTICAL; gravity = Gravity.CENTER_HORIZONTAL
            addView(o, LinearLayout.LayoutParams(dp(120f), dp(120f)))
            addView(t, LinearLayout.LayoutParams(dp(320f), LinearLayout.LayoutParams.WRAP_CONTENT))
            alpha = 0f
        }
        o.setOnClickListener { onTap() }
        onLong?.let { f -> o.setOnLongClickListener { f(); true } }
        r.setOnTouchListener { _, e -> if (e.action == MotionEvent.ACTION_OUTSIDE) { onOutside(); true } else false }
        @Suppress("DEPRECATION")
        val type = if (Build.VERSION.SDK_INT >= 26) WindowManager.LayoutParams.TYPE_APPLICATION_OVERLAY
                   else WindowManager.LayoutParams.TYPE_PHONE
        val lp = WindowManager.LayoutParams(
            WindowManager.LayoutParams.WRAP_CONTENT, WindowManager.LayoutParams.WRAP_CONTENT, type,
            WindowManager.LayoutParams.FLAG_NOT_FOCUSABLE or WindowManager.LayoutParams.FLAG_WATCH_OUTSIDE_TOUCH or
                WindowManager.LayoutParams.FLAG_LAYOUT_IN_SCREEN or WindowManager.LayoutParams.FLAG_SHOW_WHEN_LOCKED or
                WindowManager.LayoutParams.FLAG_TURN_SCREEN_ON,
            PixelFormat.TRANSLUCENT)
        lp.gravity = Gravity.BOTTOM or Gravity.CENTER_HORIZONTAL
        lp.y = (ctx.resources.displayMetrics.heightPixels * 0.16).toInt()   // нижняя треть экрана
        try { wm.addView(r, lp) } catch (_: Exception) { return }
        root = r; orb = o; caption = t
        r.animate().alpha(1f).setDuration(220).start()
    }

    fun state(s: State) { orb?.state = s }

    fun text(s: String) { caption?.text = s }

    fun hide(delayMs: Long = 0) {
        val r = root ?: return
        r.postDelayed({
            r.animate().alpha(0f).setDuration(260).withEndAction {
                try { wm.removeView(r) } catch (_: Exception) {}
            }.start()
            orb?.stop()
            root = null; orb = null; caption = null
        }, delayMs)
    }

    val shown get() = root != null

    /** Сам шар: светящийся, «дышит» — сильнее, пока слушает; крутится, пока думает; волной — пока говорит. */
    class OrbView(ctx: Context) : View(ctx) {
        var state = State.LISTEN
            set(v) { field = v; invalidate() }
        private var t = 0f
        private val paint = Paint(Paint.ANTI_ALIAS_FLAG)
        private val ring = Paint(Paint.ANTI_ALIAS_FLAG).apply { style = Paint.Style.STROKE; strokeWidth = 3f }
        private val anim = ValueAnimator.ofFloat(0f, 1000f).apply {
            duration = 1_000_000L; interpolator = LinearInterpolator(); repeatCount = ValueAnimator.INFINITE
            addUpdateListener { t = (it.animatedValue as Float); invalidate() }
            start()
        }

        fun stop() = anim.cancel()

        override fun onDraw(c: Canvas) {
            val cx = width / 2f; val cy = height / 2f
            val base = minOf(cx, cy) * 0.62f
            val k = t * 1000f / 1000f
            val pulse = when (state) {
                State.LISTEN -> 1f + 0.10f * sin(k * 4f)
                State.THINK -> 1f + 0.04f * sin(k * 9f)
                State.SPEAK -> 1f + 0.08f * sin(k * 11f) * sin(k * 3f)
                State.DONE -> 1f
            }
            val r = base * pulse
            val (c1, c2) = when (state) {
                State.THINK -> Color.argb(230, 150, 200, 255) to Color.argb(0, 40, 90, 200)
                State.SPEAK -> Color.argb(235, 120, 235, 255) to Color.argb(0, 0, 140, 220)
                else -> Color.argb(225, 90, 210, 255) to Color.argb(0, 0, 90, 180)
            }
            paint.shader = RadialGradient(cx, cy, r * 1.55f, intArrayOf(c1, Color.argb(140, 30, 150, 230), c2),
                floatArrayOf(0f, 0.45f, 1f), Shader.TileMode.CLAMP)
            c.drawCircle(cx, cy, r * 1.55f, paint)
            ring.color = Color.argb(150, 160, 230, 255)
            if (state == State.THINK) {
                val a = (k * 360f * 1.2f) % 360f
                c.drawArc(cx - r, cy - r, cx + r, cy + r, a, 100f, false, ring)
                c.drawArc(cx - r, cy - r, cx + r, cy + r, a + 180f, 100f, false, ring)
            } else {
                c.drawCircle(cx, cy, r, ring)
            }
        }
    }
}
