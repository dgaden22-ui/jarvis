package ru.ortoart.jarvis_study

import android.content.Context
import android.graphics.Canvas
import android.graphics.Paint
import android.graphics.PorterDuff
import android.graphics.PorterDuffXfermode
import android.graphics.RadialGradient
import android.graphics.Shader
import android.view.View
import kotlin.math.PI
import kotlin.math.abs
import kotlin.math.cos
import kotlin.math.max
import kotlin.math.min
import kotlin.math.pow
import kotlin.math.roundToInt
import kotlin.math.sin
import kotlin.math.sqrt
import kotlin.random.Random

/**
 * Живой шар Джарвиса из светящихся частиц — тот же, что в приложении на телефоне (orb.dart) и в окне на ПК:
 * сфера, ядро, два кольца, свечение. Покой — синий, слушает — бирюзовый, думает — оранжевый, говорит — голубой.
 * Состояние задаёт страница: Android.orbState("listen" | "talk" | "think" | "").
 */
class OrbView(ctx: Context) : View(ctx) {

    enum class Mode { IDLE, LISTEN, THINK, TALK, QUIET }

    private class P(val xyz: FloatArray, val rnd: FloatArray)

    companion object {
        private val rand = Random(7)
        // столько же частиц, сколько на телефоне: шар плотный и чёткий
        private val ORB = sphere(5200, 1.55f)
        private val CORE = sphere(1400, 0.9f)
        private val RING = ring(1600, 2.15f, 2.75f)
        private val RING2 = ring(700, 2.95f, 3.05f)
        private const val CAM = 6.8f
        private const val NA = 10
        private const val NS = 5
        private val COLORS = mapOf(
            Mode.IDLE to floatArrayOf(0.18f, 0.62f, 1.00f),
            Mode.LISTEN to floatArrayOf(0.25f, 1.00f, 0.88f),
            Mode.THINK to floatArrayOf(1.00f, 0.66f, 0.25f),
            Mode.TALK to floatArrayOf(0.40f, 0.82f, 1.00f),
            Mode.QUIET to floatArrayOf(0.55f, 0.60f, 0.66f),    // молчит — серый и спокойный
        )

        private fun sphere(n: Int, radius: Float): P {
            val xyz = FloatArray(n * 3); val rnd = FloatArray(n)
            val golden = PI * (3 - sqrt(5.0))
            for (i in 0 until n) {
                val y = 1 - (i.toDouble() / (n - 1)) * 2
                val r = sqrt(1 - y * y)
                val th = golden * i
                val j = radius * (1 + (rand.nextDouble() - 0.5) * 0.04)
                xyz[i * 3] = (cos(th) * r * j).toFloat(); xyz[i * 3 + 1] = (y * j).toFloat(); xyz[i * 3 + 2] = (sin(th) * r * j).toFloat()
                rnd[i] = rand.nextFloat()
            }
            return P(xyz, rnd)
        }

        private fun ring(n: Int, r1: Float, r2: Float): P {
            val xyz = FloatArray(n * 3); val rnd = FloatArray(n)
            for (i in 0 until n) {
                val a = rand.nextDouble() * PI * 2
                val r = r1 + rand.nextDouble().pow(2) * (r2 - r1)
                xyz[i * 3] = (cos(a) * r).toFloat(); xyz[i * 3 + 1] = ((rand.nextDouble() - 0.5) * 0.05).toFloat(); xyz[i * 3 + 2] = (sin(a) * r).toFloat()
                rnd[i] = rand.nextFloat()
            }
            return P(xyz, rnd)
        }
    }

    @Volatile var mode = Mode.IDLE
    private var t = 0.0; private var level = 0.0; private var spin = 0.0
    private val color = floatArrayOf(0.18f, 0.62f, 1.00f)
    private var orbRy = 0.0; private var orbRx = 0.0; private var coreRy = 0.0; private var coreRz = 0.0
    private var ringRz = 0.25; private var ring2Rz = 0.0
    private var last = 0L
    private var running = false

    private val glow = Paint().apply { xfermode = PorterDuffXfermode(PorterDuff.Mode.ADD) }
    private val dot = Paint().apply { xfermode = PorterDuffXfermode(PorterDuff.Mode.ADD); strokeCap = Paint.Cap.ROUND; isAntiAlias = true }
    private val buckets = Array(NA * NS) { FloatArray(0) }
    private val counts = IntArray(NA * NS)

    fun setMode(s: String) {
        mode = when (s) { "listen" -> Mode.LISTEN; "talk" -> Mode.TALK; "think" -> Mode.THINK; "quiet" -> Mode.QUIET; else -> Mode.IDLE }
    }

    override fun onAttachedToWindow() { super.onAttachedToWindow(); running = true; last = 0; postInvalidateOnAnimation() }
    override fun onDetachedFromWindow() { running = false; super.onDetachedFromWindow() }

    private fun target(m: Mode): Double = when (m) {
        Mode.TALK -> 0.35 + 0.3 * abs(sin(t * 9.0) * sin(t * 3.3))
        Mode.LISTEN -> 0.18 + 0.32 * abs(sin(t * 6.5) * sin(t * 2.1 + 1))
        Mode.THINK -> 0.22 + 0.08 * sin(t * 5.0)
        Mode.IDLE -> 0.03 + 0.025 * sin(t * 1.2)
        Mode.QUIET -> 0.01 + 0.01 * sin(t * 0.8)
    }

    private fun step() {
        val now = System.nanoTime()
        val dt = if (last == 0L) 0.016 else ((now - last) / 1e9).coerceIn(0.0, 0.1)
        last = now
        t += dt
        val m = mode
        val f = dt * 60
        val tg = target(m)
        val k = if (tg > level) 0.35 else 0.08
        level += (tg - level) * (1 - (1 - k).pow(f))
        val sp = if (m == Mode.THINK) 1.0 else 0.0
        spin += (sp - spin) * (1 - 0.95.pow(f))
        val c = COLORS[m]!!
        val a = (1 - 0.94.pow(f)).toFloat()
        for (i in 0..2) color[i] += (c[i] - color[i]) * a
        val speed = (if (m == Mode.THINK) 0.022 else 0.0025) * f
        orbRy += speed; orbRx = sin(t * 0.2) * 0.25
        coreRy -= speed * 1.6; coreRz += speed * 0.5
        ringRz += 0.0018 * f + speed * 0.5; ring2Rz -= 0.0012 * f + speed * 0.3
    }

    private fun rot(rx: Double, ry: Double, rz: Double): FloatArray {
        val cx = cos(rx); val sx = sin(rx); val cy = cos(ry); val sy = sin(ry); val cz = cos(rz); val sz = sin(rz)
        return floatArrayOf(
            (cy * cz).toFloat(), (-cy * sz).toFloat(), sy.toFloat(),
            (sx * sy * cz + cx * sz).toFloat(), (-sx * sy * sz + cx * cz).toFloat(), (-sx * cy).toFloat(),
            (-cx * sy * cz + sx * sz).toFloat(), (cx * sy * sz + sx * cz).toFloat(), (cx * cy).toFloat(),
        )
    }

    private fun argb(mul: Float, alpha: Float): Int {
        fun ch(v: Float) = (v * mul * 255).roundToInt().coerceIn(0, 255)
        return ((alpha.coerceIn(0f, 1f) * 255).roundToInt() shl 24) or (ch(color[0]) shl 16) or (ch(color[1]) shl 8) or ch(color[2])
    }

    override fun onDraw(canvas: Canvas) {
        super.onDraw(canvas)
        if (!running) return
        step()
        val side = min(width, height).toFloat()
        if (side <= 0) { postInvalidateOnAnimation(); return }
        val cx = width / 2f; val cy = height / 2f
        canvas.clipRect(0f, 0f, width.toFloat(), height.toFloat())   // ничего не рисуем за краем своего окна
        // Сфера (радиус ~1,6) должна занимать почти всю высоту окна; кольца лежат почти горизонтально и уходят вширь —
        // окно широкое, а что вылезет за край, обрежется. Ограничение по ширине — чтобы кольца не резались слишком сильно.
        val f = min(height * 1.65f, width * 1.0f)
        val lv = level.toFloat()

        val gr = 2.75f * f / CAM * (5.2f + lv * 2.2f) / 5.5f
        val go = 0.42f + lv * 0.35f
        glow.shader = RadialGradient(cx, cy, gr, intArrayOf(argb(1f, 0.9f * go), argb(1f, 0.35f * go), argb(1f, 0.08f * go), argb(1f, 0f)),
            floatArrayOf(0f, 0.18f, 0.5f, 1f), Shader.TileMode.CLAMP)
        canvas.drawCircle(cx, cy, gr, glow)

        val scale = 1 + lv * 0.08f
        layer(canvas, cx, cy, f, ORB, rot(orbRx, orbRy, 0.0), 3.2f, lv, scale)
        layer(canvas, cx, cy, f, CORE, rot(0.0, coreRy, coreRz), 2.2f, lv, 1f)
        layer(canvas, cx, cy, f, RING, rot(1.25, 0.0, ringRz), 1.5f, lv * 0.3f, 1f)
        layer(canvas, cx, cy, f, RING2, rot(1.6, 0.6, ring2Rz), 1.2f, lv * 0.15f, 1f)
        postInvalidateOnAnimation()
    }

    private fun layer(canvas: Canvas, cx: Float, cy: Float, f: Float, p: P, m: FloatArray, baseSize: Float, level: Float, scale: Float) {
        val tt = t.toFloat()
        val n = p.rnd.size
        java.util.Arrays.fill(counts, 0)
        for (b in buckets.indices) if (buckets[b].size < n * 2) buckets[b] = FloatArray(n * 2)
        val unit = f / 170f
        for (i in 0 until n) {
            var x = p.xyz[i * 3]; var y = p.xyz[i * 3 + 1]; var z = p.xyz[i * 3 + 2]
            val r = p.rnd[i]
            val len = sqrt(x * x + y * y + z * z)
            val w1 = sin(x * 2.6f + tt * 1.10f) * sin(y * 3.1f + tt * 0.85f) * sin(z * 2.4f + tt * 1.30f)
            val w2 = sin(x * 6.5f - tt * 2.2f + r * 6.283f) * sin(y * 5.5f + tt * 1.7f)
            var disp = w1 * (0.07f + level * 0.55f) + w2 * (0.015f + level * 0.20f)
            disp += (spin * 0.04 * sin(r * 40.0 + tt * 6.0)).toFloat()
            if (len > 0) { val k = 1 + disp / len; x *= k; y *= k; z *= k }
            x *= scale; y *= scale; z *= scale
            val rx = m[0] * x + m[1] * y + m[2] * z
            val ry = m[3] * x + m[4] * y + m[5] * z
            val rz = m[6] * x + m[7] * y + m[8] * z
            val depth = CAM - rz
            if (depth <= 0.1f) continue
            val px = cx + rx * f / depth
            val py = cy - ry * f / depth
            val sz = baseSize * (0.55f + r * 0.9f + level * 0.9f) * (5.0f / depth)
            // объём: передние точки ярче, задние — тусклее (глубина в пределах ±3)
            val front = ((rz + 3f) / 6f).coerceIn(0f, 1f)
            val a = ((0.38f + r * 0.6f + disp * 1.6f + level * 0.35f) * (0.45f + 0.75f * front)).coerceIn(0.05f, 1f)
            val ai = ((a - 0.05f) / 0.95f * (NA - 1)).roundToInt().coerceIn(0, NA - 1)
            val si = ((sz - 1f) / 3f * (NS - 1)).roundToInt().coerceIn(0, NS - 1)
            val b = ai * NS + si
            val c = counts[b]
            buckets[b][c] = px; buckets[b][c + 1] = py
            counts[b] = c + 2
        }
        for (ai in 0 until NA) {
            val a = 0.05f + ai.toFloat() / (NA - 1) * 0.95f
            for (si in 0 until NS) {
                val b = ai * NS + si
                if (counts[b] == 0) continue
                val sz = 1f + si.toFloat() / (NS - 1) * 3f
                dot.strokeWidth = max(1.0f, sz * unit * 0.46f)
                dot.color = argb(0.75f + a * 0.7f, a * 0.8f)
                canvas.drawPoints(buckets[b], 0, counts[b], dot)
            }
        }
    }
}
