package ru.ortoart.jarvis_app

import android.annotation.SuppressLint
import android.app.NotificationManager
import android.content.ContentValues
import android.content.Context
import android.content.Intent
import android.content.pm.PackageManager
import android.hardware.camera2.CameraCharacteristics
import android.hardware.camera2.CameraManager
import android.location.Geocoder
import android.location.Location
import android.location.LocationManager
import android.media.AudioManager
import android.media.MediaRecorder
import android.media.ToneGenerator
import android.net.Uri
import android.os.BatteryManager
import android.os.Build
import android.os.Environment
import android.os.StatFs
import android.provider.AlarmClock
import android.provider.CalendarContract
import android.provider.CallLog
import android.provider.ContactsContract
import android.provider.Settings
import android.telecom.TelecomManager
import android.telephony.SmsManager
import android.view.KeyEvent
import java.io.File
import java.text.SimpleDateFormat
import java.util.Calendar
import java.util.Locale
import java.util.TimeZone

/**
 * Действия на телефоне по команде Джарвиса. Каждое возвращает (ok, текст для пользователя,
 * [данные для Джарвиса — если это «узнать»]).
 */
class PhoneActions(private val ctx: Context) {

    data class Res(val ok: Boolean, val text: String, val result: String? = null)

    private fun start(i: Intent): Boolean = try {
        ctx.startActivity(i.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)); true
    } catch (_: Exception) { false }

    private fun granted(p: String) = ctx.checkSelfPermission(p) == PackageManager.PERMISSION_GRANTED

    fun run(action: String, a: List<String>): Res = try {
        val x = { i: Int -> a.getOrNull(i)?.trim() ?: "" }
        when (action) {
            "call" -> call(x(0))
            // Джарвис поверх приложений (служба спецвозможностей JarvisA11y), 08.12.2026
            "app_do", "routine", "teach_start", "teach_stop", "screen_read" -> {
                val s = JarvisA11y.instance
                if (s == null) {
                    start(Intent(android.provider.Settings.ACTION_ACCESSIBILITY_SETTINGS))
                    Res(false, "Включите «Джарвис поверх приложений» в спецвозможностях")
                } else when (action) {
                    "screen_read" -> Res(true, "Смотрю на экран", s.screenText().ifBlank { "(на экране нет текста)" })
                    "teach_start" -> Res(true, s.teachStart(x(0)))
                    "teach_stop" -> Res(true, s.teachStop())
                    "routine" -> { Thread { s.replay(x(0)) }.start(); Res(true, "Повторяю «${x(0)}»") }
                    else -> { Thread { s.runGoal(a.joinToString("; ")) }.start(); Res(true, "Делаю на телефоне — остановлюсь перед оплатой") }
                }
            }
            // заметка из того, что на экране (переписка с пациентом в мессенджере), 09.12.2026
            "note_screen" -> {
                val s = JarvisA11y.instance
                if (s == null) {
                    start(Intent(android.provider.Settings.ACTION_ACCESSIBILITY_SETTINGS))
                    Res(false, "Включите «Джарвис поверх приложений» в спецвозможностях")
                } else {
                    val text = s.screenText()
                    val pkg = try { s.rootInActiveWindow?.packageName?.toString() ?: "" } catch (_: Exception) { "" }
                    val hint = a.joinToString("; ").trim()
                    val h = android.os.Handler(android.os.Looper.getMainLooper())
                    Thread {
                        val msg = try {
                            JarvisApi.call(ctx, "notes_from_screen", org.json.JSONObject().put("text", text.take(12000))
                                .put("app", pkg).put("hint", hint), 120).optString("text").ifBlank { "Заметка записана" }
                        } catch (e: Exception) { "Заметка не записалась: ${e.message ?: "нет связи"}" }
                        h.post { android.widget.Toast.makeText(ctx, msg, android.widget.Toast.LENGTH_LONG).show() }
                    }.start()
                    Res(true, "Записываю в заметки")
                }
            }
            "callback" -> callback()
            "answer" -> telecom { it.acceptRingingCall(); Res(true, "Отвечаю") }
            "hangup" -> telecom { if (Build.VERSION.SDK_INT >= 28 && it.endCall()) Res(true, "Сбросил") else Res(false, "Не получилось сбросить") }
            "speaker" -> speaker(x(0) != "off")
            "sms" -> sms(x(0), a.drop(1).joinToString("; "))
            "whatsapp" -> whatsapp(x(0), a.drop(1).joinToString("; "))
            "alarm" -> alarm(x(0), x(1), x(2))
            "alarm_off" -> alarmOff(x(0))
            "alarms" -> Res(start(Intent(AlarmClock.ACTION_SHOW_ALARMS)), "Открываю будильники")
            "timer" -> timer(x(0), x(1))
            "event" -> event(x(0), x(1), x(2), x(3))
            "events" -> events(x(0))
            "open" -> openApp(x(0))
            "navigate" -> navigate(x(0))
            "navi" -> navi(x(0), x(1), x(2))
            "route_prep" -> routePrep(x(0))
            // карту маршрута показывает приложение (route_screen.dart); из шара и в машине — сразу Навигатор
            "route" -> navi(x(0)).let { if (it.ok) Res(true, it.text, "Карта маршрута — в приложении; для поездки открыт Навигатор") else it }
            "geocache" -> geocache(x(0))
            "taxi" -> taxi(x(0))
            "search" -> Res(start(Intent(Intent.ACTION_VIEW, Uri.parse("https://yandex.ru/search/?text=" + Uri.encode(x(0))))), "Ищу: ${x(0)}")
            "youtube" -> youtube(x(0))
            "music" -> Res(start(Intent(Intent.ACTION_VIEW, Uri.parse("https://music.yandex.ru/search?text=" + Uri.encode(x(0))))), "Ищу в Яндекс Музыке")
            "web" -> Res(start(Intent(Intent.ACTION_VIEW, Uri.parse(x(0).let { if (it.startsWith("http")) it else "https://$it" }))), "Открываю")
            "media" -> media(x(0))
            "volume" -> volume(x(0))
            "ringer" -> ringer(x(0))
            "dnd" -> dnd(x(0) != "off")
            "flashlight" -> flashlight(x(0) != "off")
            "brightness" -> brightness(x(0))
            "panel" -> panel(x(0))
            "battery" -> battery()
            "storage" -> storage()
            "location" -> location()
            "missed" -> missed()
            "favorites" -> favorites()
            "notifications" -> NotifListener.summary(x(0)).let { Res(true, "Смотрю уведомления", it) }
            else -> Res(false, "Не умею «$action» на телефоне")
        }
    } catch (e: IllegalStateException) {
        Res(false, "Уточните: ${e.message}")
    } catch (e: SecurityException) {
        Res(false, "Нет разрешения для «$action» — включите его в приложении: Ещё → Телефон и голос")
    } catch (e: Exception) {
        Res(false, "Не получилось «$action»: ${e.message}")
    }

    // ------------------------------------------------------------ контакты
    private fun norm(s: String) = s.lowercase().replace('ё', 'е').replace(Regex("[^a-zа-я0-9 ]"), " ")
        .split(" ").filter { it.isNotBlank() }

    private fun score(query: String, name: String): Double {
        val q = norm(query); val n = norm(name)
        if (q.isEmpty() || n.isEmpty()) return 0.0
        if (q == n) return 1.0
        val stem = { w: String -> w.take(maxOf(3, w.length - 2)) }
        if (q.all { w -> n.any { it.startsWith(stem(w)) || w.startsWith(stem(it)) } }) return 0.9 - 0.02 * Math.abs(n.size - q.size)
        if (n.joinToString(" ").contains(q.joinToString(" "))) return 0.7
        return 0.0
    }

    /** Номер по имени: (номер, имя) или текст ошибки. */
    @SuppressLint("Range")
    private fun number(who: String): Pair<String, String>? {
        val digits = who.filter { it.isDigit() || it == '+' }
        if (digits.length >= 5 && who.none { it.isLetter() }) return digits to who
        if (!granted(android.Manifest.permission.READ_CONTACTS)) throw SecurityException()
        val found = mutableListOf<Triple<Double, String, String>>()
        ctx.contentResolver.query(
            ContactsContract.CommonDataKinds.Phone.CONTENT_URI,
            arrayOf(ContactsContract.CommonDataKinds.Phone.DISPLAY_NAME, ContactsContract.CommonDataKinds.Phone.NUMBER,
                ContactsContract.CommonDataKinds.Phone.IS_SUPER_PRIMARY, ContactsContract.CommonDataKinds.Phone.STARRED),
            null, null, null)?.use { c ->
            while (c.moveToNext()) {
                val name = c.getString(0) ?: continue
                val num = c.getString(1) ?: continue
                val base = score(who, name)
                if (base < 0.6) continue
                // избранные (звёздочка в «Контактах») побеждают однофамильцев: «позвони Саше» → Саша из избранного
                val starred = c.getInt(3) > 0
                found.add(Triple(base + (if (starred) 0.05 else 0.0) + (if (c.getInt(2) > 0) 0.001 else 0.0), name, num))
            }
        }
        if (found.isEmpty()) return null
        found.sortByDescending { it.first }
        val best = found[0]
        val rivals = found.drop(1).filter { it.second != best.second && it.first >= best.first - 0.03 }
        if (rivals.isNotEmpty() && best.first < 1.0) {
            throw IllegalStateException("нашёл несколько: " + (listOf(best) + rivals).take(4).joinToString(", ") { it.second } + ". Кому именно?")
        }
        return best.third to best.second
    }

    /** Свои: «позвони маме» → контакт «Мама» и т.п. (пользователь, 11.12). Любой падеж, без интернета. */
    private val family = listOf<Pair<Regex, String>>(
        // пример: Regex("^(?:мам[аеуы]|мамочк\\S*)$") to "Мама",
    )

    private fun alias(who: String): String {
        val w = who.lowercase().replace('ё', 'е').trim().trimEnd('.', '!', '?')
        return family.firstOrNull { it.first.matches(w) }?.second ?: who
    }

    private fun call(who0: String): Res {
        val who = alias(who0)
        val (num, name) = number(who) ?: return Res(false, "Не нашёл «$who» в контактах")
        val direct = granted(android.Manifest.permission.CALL_PHONE)
        start(Intent(if (direct) Intent.ACTION_CALL else Intent.ACTION_DIAL, Uri.parse("tel:" + Uri.encode(num))))
        return Res(true, "Звоню: $name")
    }

    @SuppressLint("MissingPermission")
    private fun lastCalls(type: Int?, limit: Int): List<Triple<String, String, Long>> {
        if (!granted(android.Manifest.permission.READ_CALL_LOG)) throw SecurityException()
        val out = mutableListOf<Triple<String, String, Long>>()
        ctx.contentResolver.query(CallLog.Calls.CONTENT_URI,
            arrayOf(CallLog.Calls.NUMBER, CallLog.Calls.CACHED_NAME, CallLog.Calls.DATE, CallLog.Calls.TYPE),
            if (type != null) "${CallLog.Calls.TYPE} = $type" else null, null, "${CallLog.Calls.DATE} DESC")?.use { c ->
            while (c.moveToNext() && out.size < limit) {
                out.add(Triple(c.getString(0) ?: "", c.getString(1) ?: "", c.getLong(2)))
            }
        }
        return out
    }

    private fun callback(): Res {
        val last = lastCalls(CallLog.Calls.MISSED_TYPE, 1).firstOrNull() ?: return Res(false, "Пропущенных нет")
        start(Intent(if (granted(android.Manifest.permission.CALL_PHONE)) Intent.ACTION_CALL else Intent.ACTION_DIAL,
            Uri.parse("tel:" + Uri.encode(last.first))))
        return Res(true, "Перезваниваю: ${last.second.ifBlank { last.first }}")
    }

    /** Избранные контакты (со звёздочкой) — их можно звать по имени и без интернета. */
    @SuppressLint("Range")
    fun favoriteNames(): List<String> {
        if (!granted(android.Manifest.permission.READ_CONTACTS)) return emptyList()
        val out = LinkedHashSet<String>()
        ctx.contentResolver.query(ContactsContract.Contacts.CONTENT_URI, arrayOf(ContactsContract.Contacts.DISPLAY_NAME),
            "${ContactsContract.Contacts.STARRED} = 1 AND ${ContactsContract.Contacts.HAS_PHONE_NUMBER} = 1", null,
            ContactsContract.Contacts.DISPLAY_NAME)?.use { c -> while (c.moveToNext()) c.getString(0)?.let { out.add(it) } }
        return out.toList()
    }

    private fun favorites(): Res {
        if (!granted(android.Manifest.permission.READ_CONTACTS)) throw SecurityException()
        val list = favoriteNames()
        val text = if (list.isEmpty()) "В избранном пока никого. Отметьте звёздочкой нужные контакты в «Контактах»."
                   else "В избранном: " + list.take(15).joinToString(", ") + "."
        return Res(true, text, text)
    }

    private fun missed(): Res {
        val day = System.currentTimeMillis() - 24 * 3600_000L
        val list = lastCalls(CallLog.Calls.MISSED_TYPE, 15).filter { it.third >= day }
        val f = SimpleDateFormat("HH:mm", Locale("ru"))
        val text = if (list.isEmpty()) "Пропущенных за сутки нет." else
            "Пропущенные за сутки: " + list.joinToString("; ") { "${f.format(it.third)} ${it.second.ifBlank { it.first }}" }
        return Res(true, "Смотрю пропущенные", text)
    }

    @Suppress("DEPRECATION")
    private fun telecom(block: (TelecomManager) -> Res): Res = block(ctx.getSystemService(Context.TELECOM_SERVICE) as TelecomManager)

    @Suppress("DEPRECATION")
    private fun speaker(on: Boolean): Res {
        val am = ctx.getSystemService(Context.AUDIO_SERVICE) as AudioManager
        if (Build.VERSION.SDK_INT >= 31) {
            if (on) {
                val dev = am.availableCommunicationDevices.firstOrNull { it.type == android.media.AudioDeviceInfo.TYPE_BUILTIN_SPEAKER }
                if (dev != null) am.setCommunicationDevice(dev)
            } else am.clearCommunicationDevice()
        } else am.isSpeakerphoneOn = on
        return Res(true, if (on) "Громкая связь" else "Громкая связь выключена")
    }

    // ------------------------------------------------------------ сообщения
    private fun sms(who: String, text: String): Res {
        if (text.isBlank()) return Res(false, "Не понял текст сообщения")
        val (num, name) = number(who) ?: return Res(false, "Не нашёл «$who» в контактах")
        if (!granted(android.Manifest.permission.SEND_SMS)) throw SecurityException()
        @Suppress("DEPRECATION")
        val sm = if (Build.VERSION.SDK_INT >= 31) ctx.getSystemService(SmsManager::class.java) else SmsManager.getDefault()
        sm.sendMultipartTextMessage(num, null, sm.divideMessage(text), null, null)
        return Res(true, "SMS отправлено: $name")
    }

    private fun whatsapp(who: String, text: String): Res {
        val (num, name) = number(who) ?: return Res(false, "Не нашёл «$who» в контактах")
        val d = num.filter { it.isDigit() }.let { if (it.startsWith("8") && it.length == 11) "7" + it.drop(1) else it }
        val ok = start(Intent(Intent.ACTION_VIEW, Uri.parse("https://wa.me/$d?text=" + Uri.encode(text))).setPackage("com.whatsapp"))
            || start(Intent(Intent.ACTION_VIEW, Uri.parse("https://wa.me/$d?text=" + Uri.encode(text))))
        return Res(ok, if (ok) "Открыл чат с $name — нажмите «отправить»" else "WhatsApp не установлен")
    }

    // ------------------------------------------------------------ будильники, таймеры
    private fun hm(s: String): Pair<Int, Int>? {
        val m = Regex("(\\d{1,2})(?:[:.\\s](\\d{2}))?").find(s) ?: return null
        val h = m.groupValues[1].toInt(); val mm = m.groupValues[2].ifEmpty { "0" }.toInt()
        return if (h in 0..23 && mm in 0..59) h to mm else null
    }

    private fun days(s: String): ArrayList<Int>? {
        val t = s.lowercase()
        if (t.isBlank()) return null
        val all = listOf("пн" to Calendar.MONDAY, "вт" to Calendar.TUESDAY, "ср" to Calendar.WEDNESDAY, "чт" to Calendar.THURSDAY,
            "пт" to Calendar.FRIDAY, "сб" to Calendar.SATURDAY, "вс" to Calendar.SUNDAY)
        return when {
            "будн" in t -> arrayListOf(Calendar.MONDAY, Calendar.TUESDAY, Calendar.WEDNESDAY, Calendar.THURSDAY, Calendar.FRIDAY)
            "выход" in t -> arrayListOf(Calendar.SATURDAY, Calendar.SUNDAY)
            "кажд" in t || "ежедн" in t -> ArrayList(all.map { it.second })
            else -> ArrayList(all.filter { t.contains(it.first) }.map { it.second }).takeIf { it.isNotEmpty() }
        }
    }

    private fun alarm(time: String, label: String, d: String): Res {
        val (h, m) = hm(time) ?: return Res(false, "Не понял время будильника")
        val i = Intent(AlarmClock.ACTION_SET_ALARM).putExtra(AlarmClock.EXTRA_HOUR, h).putExtra(AlarmClock.EXTRA_MINUTES, m)
            .putExtra(AlarmClock.EXTRA_SKIP_UI, true)
        if (label.isNotBlank()) i.putExtra(AlarmClock.EXTRA_MESSAGE, label)
        days(d)?.let { i.putExtra(AlarmClock.EXTRA_DAYS, it) }
        return Res(start(i), "Будильник на %d:%02d".format(h, m))
    }

    private fun alarmOff(time: String): Res {
        val (h, m) = hm(time) ?: return Res(start(Intent(AlarmClock.ACTION_SHOW_ALARMS)), "Открыл список будильников")
        val i = Intent(AlarmClock.ACTION_DISMISS_ALARM)
            .putExtra(AlarmClock.EXTRA_ALARM_SEARCH_MODE, AlarmClock.ALARM_SEARCH_MODE_TIME)
            .putExtra(AlarmClock.EXTRA_HOUR, h).putExtra(AlarmClock.EXTRA_MINUTES, m)
            .putExtra(AlarmClock.EXTRA_IS_PM, h >= 12)
        return Res(start(i), "Выключаю будильник на %d:%02d".format(h, m))
    }

    private fun timer(sec: String, label: String): Res {
        val s = sec.filter { it.isDigit() }.toIntOrNull() ?: return Res(false, "Не понял длительность таймера")
        val i = Intent(AlarmClock.ACTION_SET_TIMER).putExtra(AlarmClock.EXTRA_LENGTH, s).putExtra(AlarmClock.EXTRA_SKIP_UI, true)
        if (label.isNotBlank()) i.putExtra(AlarmClock.EXTRA_MESSAGE, label)
        val txt = if (s >= 60) "${s / 60} мин" + (if (s % 60 > 0) " ${s % 60} с" else "") else "$s с"
        return Res(start(i), "Таймер на $txt")
    }

    // ------------------------------------------------------------ календарь
    @SuppressLint("MissingPermission")
    private fun calendarId(): Long? {
        ctx.contentResolver.query(CalendarContract.Calendars.CONTENT_URI,
            arrayOf(CalendarContract.Calendars._ID, CalendarContract.Calendars.IS_PRIMARY,
                CalendarContract.Calendars.CALENDAR_ACCESS_LEVEL, CalendarContract.Calendars.ACCOUNT_TYPE),
            "${CalendarContract.Calendars.VISIBLE} = 1", null, null)?.use { c ->
            var any: Long? = null
            while (c.moveToNext()) {
                if (c.getInt(2) < CalendarContract.Calendars.CAL_ACCESS_CONTRIBUTOR) continue
                if (c.getInt(1) == 1 || c.getString(3) == "com.google") return c.getLong(0)
                if (any == null) any = c.getLong(0)
            }
            return any
        }
        return null
    }

    private fun event(start: String, minutes: String, title: String, place: String): Res {
        val f = SimpleDateFormat("yyyy-MM-dd HH:mm", Locale.US)
        val begin = f.parse(start)?.time ?: return Res(false, "Не понял дату события")
        val end = begin + (minutes.filter { it.isDigit() }.toLongOrNull() ?: 60L) * 60_000L
        if (granted(android.Manifest.permission.WRITE_CALENDAR)) {
            val cal = calendarId()
            if (cal != null) {
                val v = ContentValues().apply {
                    put(CalendarContract.Events.CALENDAR_ID, cal); put(CalendarContract.Events.TITLE, title.ifBlank { "Событие" })
                    put(CalendarContract.Events.DTSTART, begin); put(CalendarContract.Events.DTEND, end)
                    put(CalendarContract.Events.EVENT_TIMEZONE, TimeZone.getDefault().id)
                    if (place.isNotBlank()) put(CalendarContract.Events.EVENT_LOCATION, place)
                }
                ctx.contentResolver.insert(CalendarContract.Events.CONTENT_URI, v)
                return Res(true, "Добавил в календарь: ${title.ifBlank { "событие" }}, ${SimpleDateFormat("d MMMM HH:mm", Locale("ru")).format(begin)}")
            }
        }
        val i = Intent(Intent.ACTION_INSERT, CalendarContract.Events.CONTENT_URI)
            .putExtra(CalendarContract.EXTRA_EVENT_BEGIN_TIME, begin).putExtra(CalendarContract.EXTRA_EVENT_END_TIME, end)
            .putExtra(CalendarContract.Events.TITLE, title).putExtra(CalendarContract.Events.EVENT_LOCATION, place)
        return Res(start(i), "Открыл календарь — проверьте и сохраните")
    }

    @SuppressLint("MissingPermission")
    private fun events(day: String): Res {
        if (!granted(android.Manifest.permission.READ_CALENDAR)) throw SecurityException()
        val c0 = Calendar.getInstance()
        when {
            day.contains("завтра") -> c0.add(Calendar.DAY_OF_YEAR, 1)
            Regex("\\d{4}-\\d{2}-\\d{2}").matches(day.trim()) ->
                c0.time = SimpleDateFormat("yyyy-MM-dd", Locale.US).parse(day.trim())!!
        }
        c0.set(Calendar.HOUR_OF_DAY, 0); c0.set(Calendar.MINUTE, 0); c0.set(Calendar.SECOND, 0)
        val from = c0.timeInMillis; val to = from + 24 * 3600_000L
        val uri = CalendarContract.Instances.CONTENT_URI.buildUpon().also {
            android.content.ContentUris.appendId(it, from); android.content.ContentUris.appendId(it, to)
        }.build()
        val f = SimpleDateFormat("HH:mm", Locale("ru"))
        val items = mutableListOf<String>()
        ctx.contentResolver.query(uri, arrayOf(CalendarContract.Instances.TITLE, CalendarContract.Instances.BEGIN,
            CalendarContract.Instances.ALL_DAY, CalendarContract.Instances.EVENT_LOCATION), null, null,
            "${CalendarContract.Instances.BEGIN} ASC")?.use { c ->
            while (c.moveToNext()) {
                val t = if (c.getInt(2) == 1) "весь день" else f.format(c.getLong(1))
                items.add("$t — ${c.getString(0) ?: "без названия"}" + (c.getString(3)?.takeIf { it.isNotBlank() }?.let { " ($it)" } ?: ""))
            }
        }
        return Res(true, "Смотрю календарь", if (items.isEmpty()) "В календаре телефона на этот день пусто." else
            "Календарь телефона: " + items.joinToString("; "))
    }

    // ------------------------------------------------------------ приложения, навигация
    private val tr = mapOf('а' to "a", 'б' to "b", 'в' to "v", 'г' to "g", 'д' to "d", 'е' to "e", 'ж' to "zh", 'з' to "z",
        'и' to "i", 'й' to "y", 'к' to "k", 'л' to "l", 'м' to "m", 'н' to "n", 'о' to "o", 'п' to "p", 'р' to "r", 'с' to "s",
        'т' to "t", 'у' to "u", 'ф' to "f", 'х' to "h", 'ц' to "ts", 'ч' to "ch", 'ш' to "sh", 'щ' to "sch", 'ы' to "y",
        'э' to "e", 'ю' to "yu", 'я' to "ya")

    private fun lat(s: String) = s.lowercase().replace('ё', 'е').map { tr[it] ?: it.toString() }.joinToString("")
        .replace(Regex("[^a-z0-9]"), "")

    private fun openApp(name: String): Res {
        val pm = ctx.packageManager
        val main = Intent(Intent.ACTION_MAIN).addCategory(Intent.CATEGORY_LAUNCHER)
        val apps = pm.queryIntentActivities(main, 0)
        val q = name.lowercase().replace('ё', 'е').trim()
        val ql = lat(q)
        var best: android.content.pm.ResolveInfo? = null
        var bestScore = 0.0
        for (r in apps) {
            val label = r.loadLabel(pm).toString()
            val l = label.lowercase().replace('ё', 'е')
            val ll = lat(l)
            val s = when {
                l == q || ll == ql -> 1.0
                l.startsWith(q) || ll.startsWith(ql) -> 0.9
                q.startsWith(l) || (ll.length >= 3 && ql.startsWith(ll)) -> 0.8
                l.contains(q) || (ql.length >= 3 && ll.contains(ql)) -> 0.7
                score(q, l) >= 0.6 -> 0.65
                else -> 0.0
            }
            if (s > bestScore) { bestScore = s; best = r }
        }
        val b = best ?: return Res(false, "Не нашёл приложение «$name»")
        val i = pm.getLaunchIntentForPackage(b.activityInfo.packageName) ?: return Res(false, "Не могу открыть «$name»")
        start(i)
        return Res(true, "Открываю ${b.loadLabel(pm)}")
    }

    @Suppress("DEPRECATION")
    private fun geocode(addr: String): Pair<Double, Double>? = try {
        Geocoder(ctx, Locale("ru")).getFromLocationName(addr, 1)?.firstOrNull()?.let { it.latitude to it.longitude }
    } catch (_: Exception) { null }

    private fun installed(pkg: String) = try { ctx.packageManager.getPackageInfo(pkg, 0); true } catch (_: Exception) { false }

    // ------------------------------------------------------------ маршрут: «Дом», «Работа», Навигатор
    private fun prefs() = ctx.getSharedPreferences("FlutterSharedPreferences", Context.MODE_PRIVATE)

    /** «домой» → адрес дома из настроек, «на работу» / «в клинику» → адрес работы. Возвращает (адрес, как назвать). */
    private fun place(addr: String): Pair<String, String> {
        val a = addr.lowercase().replace('ё', 'е').trim().trimEnd('.', '!')
        if (Regex("^(?:дом|дома|домой|до дома|дому|к дому)$").matches(a)) return (prefs().getString("flutter.addr_home", "") ?: "") to "домой"
        if (Regex("^(?:работ\\S*|на работу|до работы|клиник\\S*|в клинику|до клиники)$").matches(a))
            return (prefs().getString("flutter.addr_work", "") ?: "") to "на работу"
        return addr to addr
    }

    /** Координаты адреса; запоминаются, чтобы «домой» работало и без интернета. */
    private fun geo(addr: String): Pair<Double, Double>? {
        val cache = ctx.getSharedPreferences("jarvis_geo", Context.MODE_PRIVATE)
        cache.getString(addr, null)?.split(",")?.let { p ->
            if (p.size == 2) p[0].toDoubleOrNull()?.let { la -> p[1].toDoubleOrNull()?.let { lo -> return la to lo } }
        }
        val g = geocode(addr) ?: return null
        cache.edit().putString(addr, "${g.first},${g.second}").apply()
        return g
    }

    private fun navigate(addr0: String): Res {
        val (addr, label) = place(addr0)
        if (addr.isBlank()) return Res(false, "Не знаю адрес — укажите его: Ещё → Телефон и голос → Дом и работа")
        val g = geo(addr)
        if (CarJarvis.navigate(g, addr)) return Res(true, "Строю маршрут $label")      // в машине — навигатор Android Auto
        // поездку ведёт Яндекс Навигатор (решение пользователь 01.01.2027), 2ГИС — если Навигатора нет
        if (installed("ru.yandex.yandexnavi")) {
            val uri = if (g != null) "yandexnavi://build_route_on_map?lat_to=${g.first}&lon_to=${g.second}"
            else "yandexnavi://map_search?text=" + Uri.encode(addr)
            if (start(Intent(Intent.ACTION_VIEW, Uri.parse(uri)).setPackage("ru.yandex.yandexnavi"))) return Res(true, "Строю маршрут $label")
        }
        if (installed("ru.dublgis.dgismobile")) {
            val uri = if (g != null) "dgis://2gis.ru/routeSearch/rsType/car/to/${g.second},${g.first}"
            else "dgis://2gis.ru/search/" + Uri.encode(addr)
            if (start(Intent(Intent.ACTION_VIEW, Uri.parse(uri)).setPackage("ru.dublgis.dgismobile"))) return Res(true, "Строю маршрут $label в 2ГИС")
        }
        if (installed("ru.yandex.yandexmaps")) {
            val uri = if (g != null) "yandexmaps://maps.yandex.ru/?rtext=~${g.first},${g.second}&rtt=auto"
            else "yandexmaps://maps.yandex.ru/?text=" + Uri.encode(addr)
            if (start(Intent(Intent.ACTION_VIEW, Uri.parse(uri)))) return Res(true, "Строю маршрут $label")
        }
        return Res(start(Intent(Intent.ACTION_VIEW, Uri.parse("geo:0,0?q=" + Uri.encode(addr)))), "Открываю карту: $addr")
    }

    /** Поездка — в Яндекс Навигаторе (схема пользователь 01.01.2027: карта и пробки в Джарвисе, ведёт Навигатор). */
    private fun navi(addr0: String, lat: String = "", lon: String = ""): Res {
        val (addr, label) = place(addr0)
        if (addr.isBlank()) return Res(false, "Не знаю адрес — укажите его: Ещё → Телефон и голос → Дом и работа")
        val la = lat.toDoubleOrNull(); val lo = lon.toDoubleOrNull()
        val g = if (la != null && lo != null) la to lo else geo(addr)      // координаты — с карты маршрута
        if (CarJarvis.navigate(g, addr)) return Res(true, "Строю маршрут $label")      // в машине — навигатор Android Auto
        if (installed("ru.yandex.yandexnavi")) {
            val uri = if (g != null) "yandexnavi://build_route_on_map?lat_to=${g.first}&lon_to=${g.second}"
            else "yandexnavi://map_search?text=" + Uri.encode(addr)
            if (start(Intent(Intent.ACTION_VIEW, Uri.parse(uri)).setPackage("ru.yandex.yandexnavi"))) return Res(true, "Запускаю Навигатор: $label")
        }
        if (installed("ru.yandex.yandexmaps")) {
            val uri = if (g != null) "yandexmaps://maps.yandex.ru/?rtext=~${g.first},${g.second}&rtt=auto"
            else "yandexmaps://maps.yandex.ru/?text=" + Uri.encode(addr)
            if (start(Intent(Intent.ACTION_VIEW, Uri.parse(uri)))) return Res(true, "Навигатора нет — строю маршрут в Яндекс Картах")
        }
        return navigate(addr0)
    }

    /** Для карты маршрута: где я, куда (координаты рядом со мной), адреса дома и работы. Ответ — JSON в result. */
    private fun routePrep(addr0: String): Res {
        val (addr, label0) = place(addr0)
        if (addr.isBlank()) return Res(false, "Не знаю адрес — укажите его: Ещё → Телефон и голос → Дом и работа")
        val me = here(2 * 60_000) ?: return Res(false, "Не удалось определить, где вы — включите геолокацию")
        val label = when (label0) { "домой" -> "дома"; "на работу" -> "работы"; else -> label0 }
        // адрес ищем рядом с вами (±0,6°, это ~60 км), иначе «Ленина 5» найдётся в другом городе
        val d = 0.6
        @Suppress("DEPRECATION")
        val near = try {
            Geocoder(ctx, Locale("ru")).getFromLocationName(addr, 1, me.latitude - d, me.longitude - d, me.latitude + d, me.longitude + d)
                ?.firstOrNull()?.let { it.latitude to it.longitude }
        } catch (_: Exception) { null }
        val g = near ?: if (label0 != addr0) geo(addr) else null     // дом/работа — из запомненных
        val to = org.json.JSONObject().put("addr", addr).put("label", label)
        if (g != null) to.put("lat", g.first).put("lon", g.second)
        val j = org.json.JSONObject()
            .put("from", org.json.JSONObject().put("lat", me.latitude).put("lon", me.longitude))
            .put("to", to)
            .put("home", prefs().getString("flutter.addr_home", "") ?: "")
            .put("work", prefs().getString("flutter.addr_work", "") ?: "")
        return Res(true, "", j.toString())
    }

    /** Из настроек: найти адрес заранее (пока есть интернет). */
    private fun geocache(addr: String): Res {
        if (addr.isBlank()) return Res(false, "Пустой адрес")
        val g = geo(addr) ?: return Res(false, "Не нашёл такой адрес — уточните город и улицу")
        return Res(true, "Адрес найден: %.5f, %.5f".format(Locale.US, g.first, g.second))
    }

    private fun taxi(addr: String): Res {
        val g = geocode(addr)
        val uri = if (g != null) "yandextaxi://route?end-lat=${g.first}&end-lon=${g.second}&ref=jarvis" else "yandextaxi://"
        val ok = start(Intent(Intent.ACTION_VIEW, Uri.parse(uri)))
        return Res(ok, if (ok) "Открыл Яндекс Go — подтвердите заказ" else "Яндекс Go не установлен")
    }

    private fun youtube(q: String): Res {
        val ok = start(Intent(Intent.ACTION_SEARCH).setPackage("com.google.android.youtube").putExtra("query", q))
            || start(Intent(Intent.ACTION_VIEW, Uri.parse("https://m.youtube.com/results?search_query=" + Uri.encode(q))))
        return Res(ok, "Ищу на YouTube: $q")
    }

    // ------------------------------------------------------------ звук, экран, фонарик
    private fun media(cmd: String): Res {
        val am = ctx.getSystemService(Context.AUDIO_SERVICE) as AudioManager
        val key = when (cmd) {
            "play" -> KeyEvent.KEYCODE_MEDIA_PLAY; "pause" -> KeyEvent.KEYCODE_MEDIA_PAUSE
            "next" -> KeyEvent.KEYCODE_MEDIA_NEXT; "prev" -> KeyEvent.KEYCODE_MEDIA_PREVIOUS
            else -> KeyEvent.KEYCODE_MEDIA_PLAY_PAUSE
        }
        am.dispatchMediaKeyEvent(KeyEvent(KeyEvent.ACTION_DOWN, key))
        am.dispatchMediaKeyEvent(KeyEvent(KeyEvent.ACTION_UP, key))
        return Res(true, mapOf("play" to "Играю", "pause" to "Пауза", "next" to "Следующий трек", "prev" to "Предыдущий трек")[cmd] ?: "Готово")
    }

    private fun volume(v: String): Res {
        val am = ctx.getSystemService(Context.AUDIO_SERVICE) as AudioManager
        val s = AudioManager.STREAM_MUSIC
        when (v) {
            "up" -> repeat(2) { am.adjustStreamVolume(s, AudioManager.ADJUST_RAISE, 0) }
            "down" -> repeat(2) { am.adjustStreamVolume(s, AudioManager.ADJUST_LOWER, 0) }
            "mute" -> am.adjustStreamVolume(s, AudioManager.ADJUST_MUTE, 0)
            else -> {
                val p = v.filter { it.isDigit() }.toIntOrNull()?.coerceIn(0, 100) ?: return Res(false, "Не понял громкость")
                am.setStreamVolume(s, am.getStreamMaxVolume(s) * p / 100, 0)
            }
        }
        val pct = am.getStreamVolume(s) * 100 / maxOf(1, am.getStreamMaxVolume(s))
        return Res(true, "Громкость $pct%")
    }

    private fun ringer(mode: String): Res {
        val am = ctx.getSystemService(Context.AUDIO_SERVICE) as AudioManager
        val nm = ctx.getSystemService(NotificationManager::class.java)
        if (mode == "silent" && !nm.isNotificationPolicyAccessGranted) {
            return Res(false, "Для беззвучного режима нужно разрешение «Не беспокоить»: Ещё → Телефон и голос")
        }
        am.ringerMode = when (mode) {
            "vibrate" -> AudioManager.RINGER_MODE_VIBRATE; "silent" -> AudioManager.RINGER_MODE_SILENT
            else -> AudioManager.RINGER_MODE_NORMAL
        }
        return Res(true, mapOf("vibrate" to "Вибрация", "silent" to "Беззвучный режим")[mode] ?: "Звонок включён")
    }

    private fun dnd(on: Boolean): Res {
        val nm = ctx.getSystemService(NotificationManager::class.java)
        if (!nm.isNotificationPolicyAccessGranted) return Res(false, "Нужно разрешение «Не беспокоить»: Ещё → Телефон и голос")
        nm.setInterruptionFilter(if (on) NotificationManager.INTERRUPTION_FILTER_PRIORITY else NotificationManager.INTERRUPTION_FILTER_ALL)
        return Res(true, if (on) "Не беспокоить — включено" else "Не беспокоить — выключено")
    }

    private fun flashlight(on: Boolean): Res {
        val cm = ctx.getSystemService(Context.CAMERA_SERVICE) as CameraManager
        val id = cm.cameraIdList.firstOrNull { cm.getCameraCharacteristics(it).get(CameraCharacteristics.FLASH_INFO_AVAILABLE) == true }
            ?: return Res(false, "Фонарика нет")
        cm.setTorchMode(id, on)
        return Res(true, if (on) "Фонарик включён" else "Фонарик выключен")
    }

    private fun brightness(v: String): Res {
        if (!Settings.System.canWrite(ctx)) return Res(false, "Для яркости нужно разрешение «Изменение настроек»: Ещё → Телефон и голос")
        val p = v.filter { it.isDigit() }.toIntOrNull()?.coerceIn(0, 100) ?: return Res(false, "Не понял яркость")
        Settings.System.putInt(ctx.contentResolver, Settings.System.SCREEN_BRIGHTNESS_MODE, Settings.System.SCREEN_BRIGHTNESS_MODE_MANUAL)
        Settings.System.putInt(ctx.contentResolver, Settings.System.SCREEN_BRIGHTNESS, maxOf(3, 255 * p / 100))
        return Res(true, "Яркость $p%")
    }

    private fun panel(what: String): Res {
        val action = when (what) {
            "wifi" -> if (Build.VERSION.SDK_INT >= 29) Settings.Panel.ACTION_WIFI else Settings.ACTION_WIFI_SETTINGS
            "internet" -> if (Build.VERSION.SDK_INT >= 29) Settings.Panel.ACTION_INTERNET_CONNECTIVITY else Settings.ACTION_WIRELESS_SETTINGS
            "nfc" -> if (Build.VERSION.SDK_INT >= 29) Settings.Panel.ACTION_NFC else Settings.ACTION_NFC_SETTINGS
            "volume" -> if (Build.VERSION.SDK_INT >= 29) Settings.Panel.ACTION_VOLUME else Settings.ACTION_SOUND_SETTINGS
            else -> Settings.ACTION_BLUETOOTH_SETTINGS
        }
        return Res(start(Intent(action)), "Открыл настройки — включите сами (Android не даёт приложениям это делать)")
    }

    // ------------------------------------------------------------ «узнать»
    private fun battery(): Res {
        val bm = ctx.getSystemService(Context.BATTERY_SERVICE) as BatteryManager
        val p = bm.getIntProperty(BatteryManager.BATTERY_PROPERTY_CAPACITY)
        val ch = bm.isCharging
        return Res(true, "Заряд $p%", "Заряд телефона $p%" + if (ch) ", заряжается." else ".")
    }

    private fun storage(): Res {
        val st = StatFs(Environment.getDataDirectory().path)
        val free = st.availableBytes / 1_000_000_000.0; val total = st.totalBytes / 1_000_000_000.0
        return Res(true, "Память", "Свободно %.0f ГБ из %.0f ГБ.".format(free, total))
    }

    @SuppressLint("MissingPermission")
    /** Где телефон сейчас (свежее 5 минут или новое определение до 10 с). Вызывать не из главного потока. */
    private fun here(maxAgeMs: Long = 5 * 60_000): Location? {
        if (!granted(android.Manifest.permission.ACCESS_FINE_LOCATION) && !granted(android.Manifest.permission.ACCESS_COARSE_LOCATION)) throw SecurityException()
        val lm = ctx.getSystemService(Context.LOCATION_SERVICE) as LocationManager
        var loc: Location? = lm.getProviders(true).mapNotNull { try { lm.getLastKnownLocation(it) } catch (_: Exception) { null } }
            .maxByOrNull { it.time }
        if ((loc == null || System.currentTimeMillis() - loc.time > maxAgeMs) && Build.VERSION.SDK_INT >= 30) {
            val lock = java.util.concurrent.CountDownLatch(1)
            val prov = if (lm.isProviderEnabled(LocationManager.GPS_PROVIDER)) LocationManager.GPS_PROVIDER else LocationManager.NETWORK_PROVIDER
            lm.getCurrentLocation(prov, null, ctx.mainExecutor) { l -> if (l != null) loc = l; lock.countDown() }
            lock.await(10, java.util.concurrent.TimeUnit.SECONDS)
        }
        return loc
    }

    private fun location(): Res {
        val l = here() ?: return Res(false, "Не удалось определить место — включите геолокацию")
        @Suppress("DEPRECATION")
        val addr = try { Geocoder(ctx, Locale("ru")).getFromLocation(l.latitude, l.longitude, 1)?.firstOrNull()?.getAddressLine(0) } catch (_: Exception) { null }
        return Res(true, "Определяю место", "Телефон сейчас: " + (addr ?: "%.5f, %.5f".format(l.latitude, l.longitude)) +
            " (координаты %.5f, %.5f)".format(l.latitude, l.longitude))
    }

    // ------------------------------------------------------------ запись голосового (OGG/Opus — как голосовые Telegram)
    companion object {
        @Volatile var stopRecording = false   // кнопка «Готово» в приложении
    }

    fun recordVoice(maxSec: Int = 180): String? {
        stopRecording = false
        if (!granted(android.Manifest.permission.RECORD_AUDIO)) throw SecurityException()
        try { ToneGenerator(AudioManager.STREAM_MUSIC, 80).startTone(ToneGenerator.TONE_PROP_BEEP, 180); Thread.sleep(250) } catch (_: Exception) {}
        val f = File(ctx.cacheDir, "voice-${System.currentTimeMillis()}.ogg")
        @Suppress("DEPRECATION")
        val r = if (Build.VERSION.SDK_INT >= 31) MediaRecorder(ctx) else MediaRecorder()
        r.setAudioSource(MediaRecorder.AudioSource.MIC)
        if (Build.VERSION.SDK_INT >= 29) {
            r.setOutputFormat(MediaRecorder.OutputFormat.OGG); r.setAudioEncoder(MediaRecorder.AudioEncoder.OPUS)
        } else {
            r.setOutputFormat(MediaRecorder.OutputFormat.MPEG_4); r.setAudioEncoder(MediaRecorder.AudioEncoder.AAC)
        }
        r.setAudioSamplingRate(48000); r.setAudioEncodingBitRate(32000); r.setAudioChannels(1)
        r.setOutputFile(f.absolutePath)
        r.prepare(); r.start()
        val t0 = System.currentTimeMillis()
        var spoke = false
        var quietSince = 0L
        while (System.currentTimeMillis() - t0 < maxSec * 1000L) {
            Thread.sleep(150)
            val amp = r.maxAmplitude
            val now = System.currentTimeMillis()
            if (stopRecording) break
            if (amp > 1500) { spoke = true; quietSince = 0L } else if (spoke) {
                if (quietSince == 0L) quietSince = now else if (now - quietSince > 3500) break
            } else if (now - t0 > 10000) break                       // так и не заговорил
        }
        try { r.stop() } catch (_: Exception) {}
        r.release()
        try { ToneGenerator(AudioManager.STREAM_MUSIC, 80).startTone(ToneGenerator.TONE_PROP_ACK, 150) } catch (_: Exception) {}
        return if (spoke && f.length() > 2000) f.absolutePath else { f.delete(); null }
    }
}
