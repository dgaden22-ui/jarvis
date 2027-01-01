package ru.ortoart.jarvis_app

import android.content.Context
import android.content.Intent
import android.content.pm.ApplicationInfo
import android.content.pm.PackageInfo
import android.content.pm.PackageManager
import android.os.Build
import android.speech.RecognizerIntent
import android.view.accessibility.AccessibilityManager

/**
 * «Разведчик» для магнитолы: что за система, что из машины доступно приложению (климат, сиденья, зеркала),
 * какие у производителя есть службы и голосовой помощник. Только смотрит — ничего не меняет.
 */
class CarProbe(private val ctx: Context) {

    private val sb = StringBuilder()
    private fun line(s: String = "") { sb.append(s).append('\n') }

    private val keys = Regex("car|vehicle|hvac|climat|aircon|air_?cond|seat|mirror|chery|jetour|exeed|omoda|ecarx|desay|" +
        "joyson|iflytek|voice|assist|speech|mcu|canbus|can_|tbox|autolink|carlink|carplay|android\\.car|byd|geely|" +
        "pateo|yfve|hsae|navinfo|autonavi|amap|dvr|avm|360", RegexOption.IGNORE_CASE)

    fun report(): String {
        line("ДИАГНОСТИКА МАГНИТОЛЫ — Джарвис")
        line("Устройство: ${Build.MANUFACTURER} / ${Build.BRAND} / ${Build.MODEL} (${Build.DEVICE}, ${Build.PRODUCT})")
        line("Плата: ${Build.BOARD}, железо: ${Build.HARDWARE}, ABI: ${Build.SUPPORTED_ABIS.joinToString()}")
        line("Android ${Build.VERSION.RELEASE} (SDK ${Build.VERSION.SDK_INT}), сборка: ${Build.DISPLAY}")
        line("Fingerprint: ${Build.FINGERPRINT}")
        val dm = ctx.resources.displayMetrics
        line("Экран: ${dm.widthPixels}×${dm.heightPixels}, ${dm.densityDpi} dpi")
        val pm = ctx.packageManager
        line("Android Automotive: " + if (pm.hasSystemFeature(PackageManager.FEATURE_AUTOMOTIVE)) "ДА" else "нет")
        line()
        features(pm); props(); carService(); voice(pm); accessibility(); packages(pm)
        return sb.toString()
    }

    private fun features(pm: PackageManager) {
        val f = pm.systemAvailableFeatures.mapNotNull { it.name }.filter { keys.containsMatchIn(it) || it.contains("automotive") }
        line("== Особые возможности системы (${f.size})"); f.sorted().forEach { line("  $it") }; line()
    }

    private fun props() {
        line("== Свойства системы (связанные с машиной)")
        try {
            val p = Runtime.getRuntime().exec("getprop")
            val out = p.inputStream.bufferedReader().readLines()
            out.filter { keys.containsMatchIn(it) || it.contains("ro.product") || it.contains("ro.build.version.incremental") ||
                it.contains("vendor.version") || it.contains("ro.boot.") }
                .take(150).forEach { line("  $it") }
        } catch (e: Exception) { line("  нет доступа: ${e.message}") }
        line()
    }

    /** Android Automotive: служба машины и её свойства — климат, подогрев сидений и зеркал. */
    private fun carService() {
        line("== Служба машины (android.car)")
        try {
            val carCls = Class.forName("android.car.Car")
            val car = carCls.getMethod("createCar", Context::class.java).invoke(null, ctx)
            line("  android.car: есть")
            val name = carCls.getField("PROPERTY_SERVICE").get(null) as String
            val cpm = carCls.getMethod("getCarManager", String::class.java).invoke(car, name)
            val list = cpm.javaClass.getMethod("getPropertyList").invoke(cpm) as List<*>
            line("  Свойств машины видно приложению: ${list.size}")
            val want = mapOf(0x15200510 to "HVAC_POWER_ON", 0x15600503 to "HVAC_TEMPERATURE_SET", 0x15400500 to "HVAC_FAN_SPEED",
                0x1540050b to "HVAC_SEAT_TEMPERATURE", 0x1440050c to "HVAC_SIDE_MIRROR_HEAT", 0x13400503 to "HVAC_DEFROSTER",
                0x15200505 to "HVAC_AC_ON", 0x11400400 to "GEAR_SELECTION", 0x11600207 to "PERF_VEHICLE_SPEED")
            for (cfg in list) {
                val id = cfg!!.javaClass.getMethod("getPropertyId").invoke(cfg) as Int
                val nm = want[id] ?: "0x" + Integer.toHexString(id)
                line("    $nm")
            }
            for ((id, nm) in want) {
                val res = try {
                    cpm.javaClass.getMethod("getProperty", Class::class.java, Int::class.javaPrimitiveType, Int::class.javaPrimitiveType)
                        .invoke(cpm, Any::class.java, id, 0)?.toString()?.take(80) ?: "пусто"
                } catch (e: java.lang.reflect.InvocationTargetException) {
                    val c = e.targetException
                    "закрыто: ${c.javaClass.simpleName} ${c.message?.take(140)}"
                } catch (e: Exception) { "нет: ${e.javaClass.simpleName}" }
                line("  читать $nm → $res")
            }
        } catch (e: ClassNotFoundException) {
            line("  android.car недоступен (это не Android Automotive или библиотека скрыта)")
        } catch (e: Exception) {
            line("  ошибка: ${e.javaClass.simpleName}: ${e.message?.take(200)}")
        }
        line()
    }

    private fun voice(pm: PackageManager) {
        line("== Голосовые помощники")
        for (action in listOf(Intent.ACTION_VOICE_COMMAND, Intent.ACTION_ASSIST, RecognizerIntent.ACTION_RECOGNIZE_SPEECH)) {
            val l = pm.queryIntentActivities(Intent(action), 0).map { "${it.activityInfo.packageName}/${it.activityInfo.name}" }
            line("  $action: ${if (l.isEmpty()) "—" else l.joinToString("; ")}")
        }
        val rs = pm.queryIntentServices(Intent("android.speech.RecognitionService"), 0).map { it.serviceInfo.packageName }
        line("  распознавание речи: ${if (rs.isEmpty()) "—" else rs.joinToString()}")
        line()
    }

    private fun accessibility() {
        line("== Специальные возможности (для «нажимать за вас»)")
        try {
            val am = ctx.getSystemService(Context.ACCESSIBILITY_SERVICE) as AccessibilityManager
            line("  включены: ${am.isEnabled}; установлено служб: ${am.installedAccessibilityServiceList.size}")
            val i = Intent(android.provider.Settings.ACTION_ACCESSIBILITY_SETTINGS)
            line("  экран настроек: " + if (ctx.packageManager.resolveActivity(i, 0) != null) "есть" else "НЕТ (вырезан)")
        } catch (e: Exception) { line("  ошибка: ${e.message}") }
        line()
    }

    @Suppress("DEPRECATION")
    private fun packages(pm: PackageManager) {
        val flags = PackageManager.GET_PERMISSIONS or PackageManager.GET_SERVICES or PackageManager.GET_RECEIVERS or
            PackageManager.GET_PROVIDERS or PackageManager.GET_ACTIVITIES
        val all: List<PackageInfo> = try { pm.getInstalledPackages(flags) } catch (_: Exception) {
            pm.getInstalledPackages(PackageManager.GET_PERMISSIONS)
        }
        line("== Приложения: всего ${all.size}")
        val interesting = all.filter { p ->
            keys.containsMatchIn(p.packageName) ||
                (p.services ?: emptyArray()).any { keys.containsMatchIn(it.name) } ||
                (p.permissions ?: emptyArray()).any { keys.containsMatchIn(it.name) }
        }
        line("Связанные с машиной: ${interesting.size}")
        for (p in interesting.sortedBy { it.packageName }) {
            val sys = (p.applicationInfo?.flags ?: 0) and ApplicationInfo.FLAG_SYSTEM != 0
            val label = try { p.applicationInfo?.loadLabel(pm)?.toString() ?: "" } catch (_: Exception) { "" }
            line()
            line("● ${p.packageName} «$label» v${p.versionName}${if (sys) " [системное]" else ""}")
            p.permissions?.forEach { perm ->
                line("   объявляет разрешение: ${perm.name} (уровень ${perm.protectionLevel and 0xf})")
            }
            p.services?.filter { it.exported }?.forEach { line("   служба${if (it.permission == null) " ОТКРЫТАЯ" else ""}: ${it.name}${it.permission?.let { pr -> " [$pr]" } ?: ""}") }
            p.receivers?.filter { it.exported }?.take(30)?.forEach { line("   приёмник${if (it.permission == null) " ОТКРЫТЫЙ" else ""}: ${it.name}${it.permission?.let { pr -> " [$pr]" } ?: ""}") }
            p.providers?.filter { it.exported }?.forEach { line("   данные${if (it.readPermission == null) " ОТКРЫТЫЕ" else ""}: ${it.authority}") }
            p.activities?.filter { it.exported && keys.containsMatchIn(it.name) }?.take(15)?.forEach { line("   экран: ${it.name}") }
        }
        line()
        line("== Все приложения (кратко)")
        all.map { it.packageName }.sorted().forEach { line("  $it") }
    }
}
