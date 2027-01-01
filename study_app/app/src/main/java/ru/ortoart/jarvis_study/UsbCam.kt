package ru.ortoart.jarvis_study

import android.Manifest
import android.app.Activity
import android.app.PendingIntent
import android.content.BroadcastReceiver
import android.content.Context
import android.content.Intent
import android.content.IntentFilter
import android.content.SharedPreferences
import android.content.pm.PackageManager
import android.graphics.Bitmap
import android.graphics.Matrix
import android.hardware.usb.UsbConstants
import android.hardware.usb.UsbDevice
import android.hardware.usb.UsbManager
import android.os.Build
import android.os.Handler
import android.os.HandlerThread
import android.os.Looper
import android.view.TextureView
import com.serenegiant.usb.USBMonitor
import com.serenegiant.usb.UVCCamera
import java.io.ByteArrayOutputStream
import java.util.concurrent.CountDownLatch
import java.util.concurrent.TimeUnit

/**
 * USB-камера над столом (Logitech C922 и любые UVC): поиск, доступ, картинка в TextureView,
 * фокус (ручной запоминается), яркость/контраст/резкость/зум, снимок в JPEG.
 */
class UsbCam(private val act: Activity, private val texture: TextureView, private val onStatus: (String) -> Unit) {

    companion object { private const val ACTION_PERM = "ru.ortoart.jarvis_study.USB_PERMISSION" }

    val prefs: SharedPreferences = act.getSharedPreferences("camera", Context.MODE_PRIVATE)
    private val usbManager = act.getSystemService(Context.USB_SERVICE) as UsbManager
    private var usbMonitor: USBMonitor? = null
    private var monitorOk = false
    private val camThread = HandlerThread("uvc").apply { start() }
    val camHandler = Handler(camThread.looper)
    private val ui = Handler(Looper.getMainLooper())

    @Volatile var camera: UVCCamera? = null
        private set
    private var ctrlBlock: USBMonitor.UsbControlBlock? = null
    var device: UsbDevice? = null
        private set
    var previewW = 1920
        private set
    var previewH = 1080
        private set
    private var previewFmt = UVCCamera.FRAME_FORMAT_MJPEG
    private var opening = false
    @Volatile var capturing = false
        private set
    var sizes: String = ""
        private set
    var onOpened: (() -> Unit)? = null

    private val receiver = object : BroadcastReceiver() {
        override fun onReceive(c: Context, i: Intent) {
            when (i.action) {
                ACTION_PERM -> {
                    val dev = device
                    if (dev != null && usbManager.hasPermission(dev)) connect(dev)
                    else onStatus("Доступ к камере не дан. Переподключите камеру и нажмите «Разрешить».")
                }
                UsbManager.ACTION_USB_DEVICE_DETACHED -> { close(); onStatus("Камера отключена") }
            }
        }
    }

    private val listener = object : USBMonitor.OnDeviceConnectListener {
        override fun onAttach(device: UsbDevice?) {}
        override fun onDettach(device: UsbDevice?) {}
        override fun onConnect(device: UsbDevice?, ctrlBlock: USBMonitor.UsbControlBlock?, createNew: Boolean) {
            if (ctrlBlock != null && camera == null) ui.post { open(ctrlBlock) }
        }
        override fun onDisconnect(device: UsbDevice?, ctrlBlock: USBMonitor.UsbControlBlock?) {}
        override fun onCancel(device: UsbDevice?) {}
    }

    fun start() {
        val f = IntentFilter().apply { addAction(ACTION_PERM); addAction(UsbManager.ACTION_USB_DEVICE_DETACHED) }
        if (Build.VERSION.SDK_INT >= 33) act.registerReceiver(receiver, f, Context.RECEIVER_NOT_EXPORTED)
        else act.registerReceiver(receiver, f)
        try { usbMonitor = USBMonitor(act, listener); usbMonitor?.register(); monitorOk = true } catch (_: Throwable) { monitorOk = false }
    }

    fun destroy() {
        close()
        try { act.unregisterReceiver(receiver) } catch (_: Throwable) {}
        try { usbMonitor?.unregister() } catch (_: Throwable) {}
        camThread.quitSafely()
    }

    private fun isVideo(d: UsbDevice): Boolean {
        if (d.deviceClass == UsbConstants.USB_CLASS_VIDEO) return true
        for (i in 0 until d.interfaceCount) if (d.getInterface(i).interfaceClass == UsbConstants.USB_CLASS_VIDEO) return true
        return false
    }

    fun find() {
        if (camera != null || opening) return
        if (act.checkSelfPermission(Manifest.permission.CAMERA) != PackageManager.PERMISSION_GRANTED) {
            onStatus("Разрешите доступ к камере"); return
        }
        val dev = usbManager.deviceList.values.firstOrNull { isVideo(it) }
        if (dev == null) { onStatus("Камера не подключена"); return }
        device = dev
        if (usbManager.hasPermission(dev)) connect(dev)
        else {
            onStatus("Подтвердите доступ к камере в окне Android")
            val flags = PendingIntent.FLAG_UPDATE_CURRENT or (if (Build.VERSION.SDK_INT >= 31) PendingIntent.FLAG_MUTABLE else 0)
            usbManager.requestPermission(dev, PendingIntent.getBroadcast(act, 0, Intent(ACTION_PERM).setPackage(act.packageName), flags))
        }
    }

    private fun connect(dev: UsbDevice) {
        if (camera != null || opening) return
        onStatus("Открываю камеру…")
        val block = try { usbMonitor?.openDevice(dev) } catch (_: Throwable) { null }
        if (block != null) open(block)
        else if (monitorOk) { try { usbMonitor?.requestPermission(dev) } catch (e: Throwable) { onStatus("Камера: ${e.message}") } }
        else onStatus("Не удалось открыть камеру")
    }

    private fun open(block: USBMonitor.UsbControlBlock) {
        if (camera != null || opening) return
        if (!texture.isAvailable) { ui.postDelayed({ open(block) }, 200); return }
        opening = true
        ctrlBlock = block
        val st = texture.surfaceTexture
        camHandler.post {
            try {
                val cam = UVCCamera()
                cam.open(block)
                sizes = try { cam.supportedSize } catch (_: Throwable) { "" }
                val tries = listOf(Triple(1920, 1080, UVCCamera.FRAME_FORMAT_MJPEG), Triple(1280, 720, UVCCamera.FRAME_FORMAT_MJPEG),
                                   Triple(640, 480, 0))
                var ok = false
                for ((w, h, fmt) in tries) {
                    try { cam.setPreviewSize(w, h, fmt); previewW = w; previewH = h; previewFmt = fmt; ok = true; break } catch (_: Throwable) {}
                }
                if (!ok) throw IllegalStateException("камера не приняла ни один размер кадра")
                st?.setDefaultBufferSize(previewW, previewH)
                cam.setPreviewTexture(st)
                cam.startPreview()
                camera = cam
                applySaved(cam)
                ui.post { opening = false; onStatus("Камера: ${previewW}×${previewH}"); onOpened?.invoke() }
            } catch (e: Throwable) {
                ui.post { opening = false; onStatus("Ошибка камеры: ${e.message}") }
            }
        }
    }

    fun close() {
        val cam = camera ?: return
        camera = null
        camHandler.post {
            try { cam.stopPreview() } catch (_: Throwable) {}
            try { cam.destroy() } catch (_: Throwable) {}
            try { ctrlBlock?.close() } catch (_: Throwable) {}
            ctrlBlock = null
        }
    }

    // ---------------------------------------------------------------- настройки

    private fun applySaved(cam: UVCCamera) {
        try {
            if (prefs.getBoolean("af", false)) cam.setAutoFocus(true)
            else { cam.setAutoFocus(false); if (prefs.contains("focus")) cam.setFocus(prefs.getInt("focus", 50)) }
        } catch (_: Throwable) {}
        for (k in listOf("Brightness", "Contrast", "Sharpness", "Zoom")) if (prefs.contains(k)) setParam(k, prefs.getInt(k, 50))
    }

    fun setParam(name: String, value: Int): Boolean {
        val cam = camera ?: return false
        return try { cam.javaClass.getMethod("set$name", Int::class.javaPrimitiveType).invoke(cam, value); true } catch (_: Throwable) { false }
    }

    fun getParam(name: String): Int? {
        val cam = camera ?: return null
        return try { cam.javaClass.getMethod("get$name").invoke(cam) as? Int } catch (_: Throwable) { null }
    }

    fun autoFocus(): Boolean = try { camera?.autoFocus ?: false } catch (_: Throwable) { false }
    fun focus(): Int = try { camera?.focus ?: prefs.getInt("focus", 50) } catch (_: Throwable) { prefs.getInt("focus", 50) }

    fun setAutoFocus(on: Boolean) {
        prefs.edit().putBoolean("af", on).apply()
        val cam = camera ?: return
        camHandler.post { try { cam.setAutoFocus(on); if (!on) cam.setFocus(prefs.getInt("focus", 50)) } catch (_: Throwable) {} }
    }

    fun setFocus(p: Int) {
        prefs.edit().putInt("focus", p).putBoolean("af", false).apply()
        val cam = camera ?: return
        camHandler.post { try { cam.setAutoFocus(false); cam.setFocus(p) } catch (_: Throwable) {} }
    }

    /** Дать камере навестись самой 2,5 с и зафиксировать фокус. */
    fun focusOnceAndLock(done: (Int?) -> Unit) {
        val cam = camera ?: return done(null)
        camHandler.post { try { cam.setAutoFocus(true) } catch (_: Throwable) {} }
        ui.postDelayed({
            camHandler.post {
                val f = try { val v = cam.focus; cam.setAutoFocus(false); cam.setFocus(v); v } catch (_: Throwable) { null }
                if (f != null) prefs.edit().putBoolean("af", false).putInt("focus", f).apply()
                ui.post { done(f) }
            }
        }, 2500)
    }

    // ---------------------------------------------------------------- снимок

    /** Самый большой размер кадра MJPEG, который умеет камера (из её описания форматов). */
    fun maxSize(): Pair<Int, Int>? {
        var best: Pair<Int, Int>? = null
        try {
            val fm = org.json.JSONObject(sizes).optJSONArray("formats") ?: return null
            for (i in 0 until fm.length()) {
                val f = fm.getJSONObject(i)
                if (f.optInt("type") != 6) continue          // 6 — MJPEG (YUYV на большом размере по USB не потянет)
                val arr = f.optJSONArray("size") ?: continue
                for (j in 0 until arr.length()) {
                    val p = arr.getString(j).split("x")
                    if (p.size != 2) continue
                    val w = p[0].trim().toInt(); val h = p[1].trim().toInt()
                    if (best == null || w.toLong() * h > best.first.toLong() * best.second) best = w to h
                }
            }
        } catch (_: Throwable) {}
        return best
    }

    /** Есть ли у камеры режим заметно больше текущего (например, 13 Мп у документ-камеры). */
    fun hasBigger(): Boolean { val m = maxSize() ?: return false; return m.first.toLong() * m.second > previewW.toLong() * previewH * 13 / 10 }

    /** JPEG кадра. full=true — на секунду переключаем камеру в самое большое разрешение, снимаем и возвращаем как было.
     *  Звать НЕ из главного потока (мост страницы как раз в своём потоке). */
    fun jpeg(quality: Int = 90, full: Boolean = false): ByteArray? {
        val cam = camera ?: return null
        if (full && prefs.getBoolean("fullres", true) && hasBigger() && Looper.myLooper() != Looper.getMainLooper() && !capturing) {
            val big = bigShot(cam)
            if (big != null) return encode(big, quality)
        }
        val b = onUi { grab(previewW, previewH) } ?: return null
        return encode(b, quality)
    }

    /** Маленький кадр для «взгляда издалека» (вкладка «Дети» на компьютере). */
    fun small(maxW: Int = 800, quality: Int = 60): ByteArray? {
        if (camera == null || capturing) return null
        val w = minOf(maxW, previewW); val h = (w.toLong() * previewH / previewW).toInt()
        val b = onUi { grab(w, h) } ?: return null
        return encode(b, quality)
    }

    private fun encode(b: Bitmap, quality: Int): ByteArray {
        val out = if (prefs.getBoolean("rot180", false))
            Bitmap.createBitmap(b, 0, 0, b.width, b.height, Matrix().apply { postRotate(180f) }, true) else b
        val bos = ByteArrayOutputStream()
        out.compress(Bitmap.CompressFormat.JPEG, quality, bos)
        if (out !== b) out.recycle()
        b.recycle()
        return bos.toByteArray()
    }

    private fun onUi(f: () -> Bitmap?): Bitmap? {
        if (Looper.myLooper() == Looper.getMainLooper()) return f()
        var bmp: Bitmap? = null
        val latch = CountDownLatch(1)
        ui.post { bmp = f(); latch.countDown() }
        latch.await(4, TimeUnit.SECONDS)
        return bmp
    }

    private fun bigShot(cam: UVCCamera): Bitmap? {
        val (bw, bh) = maxSize() ?: return null
        val st = texture.surfaceTexture ?: return null
        capturing = true
        ui.post { onStatus("📸 Снимаю в полном качестве ${bw}×${bh}…") }
        var res: Bitmap? = null
        val done = CountDownLatch(1)
        camHandler.post {
            try {
                cam.stopPreview()
                cam.setPreviewSize(bw, bh, UVCCamera.FRAME_FORMAT_MJPEG)
                st.setDefaultBufferSize(bw, bh)
                cam.setPreviewTexture(st)
                cam.startPreview()
                Thread.sleep(1600)                         // дать придти нескольким кадрам и выставиться экспозиции
                res = onUi { grab(bw, bh) }
            } catch (_: Throwable) { res = null }
            try {                                          // вернуть обычное превью
                cam.stopPreview()
                cam.setPreviewSize(previewW, previewH, previewFmt)
                st.setDefaultBufferSize(previewW, previewH)
                cam.setPreviewTexture(st)
                cam.startPreview()
            } catch (_: Throwable) {}
            capturing = false
            ui.post { onStatus(if (res != null) "Камера: ${previewW}×${previewH} · снимок ${bw}×${bh}" else "Камера: ${previewW}×${previewH}") }
            done.countDown()
        }
        done.await(10, TimeUnit.SECONDS)
        return res
    }

    private fun grab(w: Int, h: Int): Bitmap? = try { texture.getBitmap(w, h) } catch (_: Throwable) { null }
}
