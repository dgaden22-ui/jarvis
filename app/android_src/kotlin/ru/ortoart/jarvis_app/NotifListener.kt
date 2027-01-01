package ru.ortoart.jarvis_app

import android.app.Notification
import android.content.Context
import android.service.notification.NotificationListenerService
import android.service.notification.StatusBarNotification
import java.text.SimpleDateFormat
import java.util.Locale
import org.json.JSONArray
import org.json.JSONObject
import java.net.HttpURLConnection
import java.net.URL

/** Запоминает последние уведомления, чтобы Джарвис мог прочитать их вслух: «что пришло?», «что написал Петров?». */
class NotifListener : NotificationListenerService() {

    data class Item(val app: String, val title: String, val text: String, val time: Long)

    companion object {
        private val items = ArrayDeque<Item>()
        private val skip = setOf("android", "com.android.systemui", "ru.ortoart.jarvis_app")

        // ---- траты: уведомления банков и SMS с суммой → на ПК (умение spending). Хранятся только на ПК.
        private val BANK_PKG = Regex("sber|tinkoff|tbank|alfabank|vtb|ozon|raiffeisen|gazprombank|pochtabank|sovcombank|" +
            "halva|rshb|mkb|otkritie|psbank|\\.psb|yoomoney|yandex\\.bank|bank|domrf|uralsib|rosbank|mtsbank|mts\\.bank", RegexOption.IGNORE_CASE)
        private val SMS_PKG = Regex("messaging|\\.mms|\\.sms|android\\.messages|com\\.android\\.mms", RegexOption.IGNORE_CASE)
        private val MONEY = Regex("\\d[\\d \u00a0\u202f]*(?:[.,]\\d{1,2})?\\s*(?:₽|руб|р\\b|р\\.|rub|rur)", RegexOption.IGNORE_CASE)
        private val OP = Regex("покупк|оплат|списан|платёж|платеж|снятие|перевод|зачислен|поступлен|пополнен|возврат|pokupka|oplata", RegexOption.IGNORE_CASE)
        private const val QUEUE = "jarvis_bank"
        @Volatile private var sending = false

        private fun isBank(pkg: String, app: String, title: String, text: String): Boolean {
            val all = "$title $text"
            if (!MONEY.containsMatchIn(all) || !OP.containsMatchIn(all)) return false
            if (BANK_PKG.containsMatchIn(pkg) || app.contains("банк", true) || app.contains("bank", true)) return true
            return SMS_PKG.containsMatchIn(pkg)   // SMS от 900, Tinkoff, Alfa-Bank…: на ПК решат, покупка это или нет
        }

        private fun queue(ctx: Context, o: JSONObject) {
            val p = ctx.getSharedPreferences(QUEUE, Context.MODE_PRIVATE)
            synchronized(this) {
                val a = try { JSONArray(p.getString("q", "[]")) } catch (_: Exception) { JSONArray() }
                for (i in 0 until a.length()) if (a.optJSONObject(i)?.optString("id") == o.optString("id")) return
                a.put(o)
                val keep = JSONArray()
                for (i in maxOf(0, a.length() - 500) until a.length()) keep.put(a.get(i))
                p.edit().putString("q", keep.toString()).apply()
            }
        }

        /** Отправить накопленные банковские уведомления на ПК. Не вышло — останутся до следующего раза. */
        fun flush(ctx: Context) {
            if (sending) return
            sending = true
            Thread {
                try {
                    val p = ctx.getSharedPreferences(QUEUE, Context.MODE_PRIVATE)
                    val a = synchronized(this) { try { JSONArray(p.getString("q", "[]")) } catch (_: Exception) { JSONArray() } }
                    val (base, token) = VoiceSession.creds(ctx)
                    if (a.length() > 0 && base.isNotEmpty() && token.isNotEmpty()) {
                        val c = URL("$base/api/call").openConnection() as HttpURLConnection
                        c.requestMethod = "POST"; c.doOutput = true
                        c.connectTimeout = 15000; c.readTimeout = 60000
                        c.setRequestProperty("Content-Type", "application/json; charset=utf-8")
                        c.setRequestProperty("Authorization", "Bearer $token")
                        val body = JSONObject().put("method", "spend_add").put("params",
                            JSONObject().put("items", a).put("_rid", "bank${System.currentTimeMillis()}"))
                        c.outputStream.use { it.write(body.toString().toByteArray()) }
                        val code = c.responseCode
                        (if (code < 400) c.inputStream else c.errorStream)?.close()
                        if (code < 400) synchronized(this) {
                            // убрать отправленные (пока шли, могли прийти новые)
                            val sent = HashSet<String>()
                            for (i in 0 until a.length()) sent.add(a.getJSONObject(i).optString("id"))
                            val now = try { JSONArray(p.getString("q", "[]")) } catch (_: Exception) { JSONArray() }
                            val rest = JSONArray()
                            for (i in 0 until now.length()) if (now.getJSONObject(i).optString("id") !in sent) rest.put(now.get(i))
                            p.edit().putString("q", rest.toString()).apply()
                        }
                    }
                } catch (_: Exception) {
                } finally { sending = false }
            }.start()
        }

        fun summary(filter: String): String {
            val f = filter.lowercase().replace('ё', 'е').trim()
            val day = System.currentTimeMillis() - 24 * 3600_000L
            val fmt = SimpleDateFormat("HH:mm", Locale("ru"))
            val list = synchronized(items) { items.toList() }.filter { it.time >= day }.filter {
                f.isEmpty() || "${it.app} ${it.title} ${it.text}".lowercase().replace('ё', 'е').contains(f)
            }.takeLast(25)
            if (list.isEmpty()) return if (f.isEmpty()) "Новых уведомлений нет (или нет доступа к уведомлениям)." else "Уведомлений про «$filter» нет."
            return "Уведомления: " + list.joinToString("; ") { "${fmt.format(it.time)} [${it.app}] ${it.title}: ${it.text}" }
        }
    }

    override fun onNotificationPosted(sbn: StatusBarNotification) {
        if (sbn.packageName in skip || sbn.isOngoing) return
        val ex = sbn.notification.extras
        val title = ex.getCharSequence(Notification.EXTRA_TITLE)?.toString() ?: return
        val text = (ex.getCharSequence(Notification.EXTRA_BIG_TEXT) ?: ex.getCharSequence(Notification.EXTRA_TEXT))?.toString() ?: ""
        if (sbn.notification.flags and Notification.FLAG_GROUP_SUMMARY != 0) return
        val app = try { packageManager.getApplicationLabel(packageManager.getApplicationInfo(sbn.packageName, 0)).toString() }
            catch (_: Exception) { sbn.packageName }
        try {
            if (isBank(sbn.packageName, app, title, text)) {
                queue(this, JSONObject().put("id", "${sbn.packageName}|${sbn.postTime}|${(title + text).hashCode()}")
                    .put("pkg", sbn.packageName).put("app", app).put("title", title).put("text", text.take(600))
                    .put("time", sbn.postTime))
                flush(applicationContext)
            }
        } catch (_: Exception) {}
        synchronized(items) {
            items.removeAll { it.app == app && it.title == title && it.text == text }
            items.addLast(Item(app, title, text.take(400), sbn.postTime))
            while (items.size > 150) items.removeFirst()
        }
    }
}
