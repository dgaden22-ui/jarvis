package ru.ortoart.jarvis_app

import android.app.Notification
import android.app.NotificationChannel
import android.app.NotificationManager
import android.app.PendingIntent
import android.app.RemoteInput
import android.app.Service
import android.content.BroadcastReceiver
import android.content.Context
import android.content.Intent
import android.content.pm.ServiceInfo
import android.graphics.drawable.Icon
import android.os.Build
import android.os.IBinder
import android.os.PowerManager
import org.json.JSONArray
import org.json.JSONObject

/**
 * Работа агента в шторке: этап, время, «Остановить», вопрос с вариантами и полем для ответа.
 * Телефон сам спрашивает компьютер через посредника и не ждёт push от Google: в России они доходят не всегда.
 * Следит, только пока агент работает. Держит процесс служба «Джарвис», а если она выключена — AgentService.
 */
object AgentWatch {
    const val ID_WORK = 4721
    private const val ID_ASK = 4722
    private const val ID_DONE = 4723
    private const val CH_WORK = "jarvis_agent"
    private const val CH_ASK = "jarvis_agent_ask"
    private const val ACTION_HALT = "ru.ortoart.jarvis_app.AGENT_HALT"
    private const val ACTION_ANSWER = "ru.ortoart.jarvis_app.AGENT_ANSWER"
    private const val MAX_FAILS = 40

    private val lock = Object()
    private var thread: Thread? = null
    @Volatile private var stop = false
    @Volatile private var peeking = false
    @Volatile private var peekedAt = 0L
    private val asked = HashMap<String, String>()      // задача → показанный вопрос: второй раз звуком не беспокоим

    private fun enabled(ctx: Context) = ctx.getSharedPreferences("FlutterSharedPreferences", Context.MODE_PRIVATE)
        .getBoolean("flutter.agent_notice", true)

    /** Проверить, работает ли агент, и если да — следить. [fromApp] — приложение на экране, службу запускать можно. */
    fun check(context: Context, fromApp: Boolean) {
        val ctx = context.applicationContext
        if (!enabled(ctx)) { cancelAll(ctx); return }
        if (thread != null) { poke(); return }
        val now = System.currentTimeMillis()
        if (peeking || (!fromApp && now - peekedAt < 60_000)) return
        if (!fromApp && !WakeService.running) return
        peeking = true
        peekedAt = now
        Thread {
            try {
                val d = Relay.call(ctx, "agent_live", JSONObject(), 20)
                if (busy(d)) {
                    if (WakeService.running) follow(ctx, null, d) else AgentService.start(ctx)
                }
            } catch (_: Exception) {
                // нет связи или приложение уже свернули: спросим при следующем включении экрана
            } finally { peeking = false }
        }.start()
    }

    private fun busy(d: JSONObject) = d.optBoolean("running") || d.optJSONObject("question") != null

    fun cancelAll(ctx: Context) {
        stop = true
        poke()
        val nm = ctx.getSystemService(NotificationManager::class.java) ?: return
        nm.cancel(ID_WORK)
        hush(nm)
    }

    private fun hush(nm: NotificationManager) = synchronized(asked) {
        for (job in asked.keys) nm.cancel(job, ID_ASK)
        asked.clear()
    }

    private fun poke() = synchronized(lock) { lock.notifyAll() }

    /** Опрос до конца работы. [service] — чьё это уведомление, когда следит отдельная служба. */
    fun follow(ctx: Context, service: AgentService?, first: JSONObject?) {
        synchronized(lock) {
            if (thread != null) { service?.finish(); return }
            stop = false
            thread = Thread {
                try { loop(ctx, first) } catch (_: Exception) {} finally {
                    synchronized(lock) { thread = null }
                    val nm = ctx.getSystemService(NotificationManager::class.java)
                    if (nm != null) hush(nm)
                    if (service != null) service.finish() else nm?.cancel(ID_WORK)
                }
            }.also { it.start() }
        }
    }

    private fun loop(ctx: Context, first: JSONObject?) {
        var d = first
        var last: JSONObject? = null
        var fails = 0
        while (!stop) {
            if (d == null) d = try { Relay.call(ctx, "agent_live", JSONObject(), 20) } catch (_: Exception) { null }
            if (stop) return
            if (d == null) {
                if (++fails >= MAX_FAILS) return
            } else {
                fails = 0
                if (!busy(d)) { done(ctx, d, last); return }
                d.optJSONObject("job")?.let { last = it }
                show(ctx, d)
            }
            d = null
            val lit = ctx.getSystemService(PowerManager::class.java)?.isInteractive != false
            synchronized(lock) { if (!stop) lock.wait(if (fails > 0) 15_000L else if (lit) 5_000L else 20_000L) }
        }
    }

    // ------------------------------------------------------------ уведомления
    private fun channels(ctx: Context) {
        if (Build.VERSION.SDK_INT < 26) return
        val nm = ctx.getSystemService(NotificationManager::class.java) ?: return
        if (nm.getNotificationChannel(CH_WORK) == null)
            nm.createNotificationChannel(NotificationChannel(CH_WORK, "Работа агента", NotificationManager.IMPORTANCE_LOW)
                .apply { setShowBadge(false) })
        if (nm.getNotificationChannel(CH_ASK) == null)
            nm.createNotificationChannel(NotificationChannel(CH_ASK, "Вопросы агента", NotificationManager.IMPORTANCE_HIGH))
    }

    private fun builder(ctx: Context, channel: String): Notification.Builder {
        channels(ctx)
        @Suppress("DEPRECATION")
        val b = if (Build.VERSION.SDK_INT >= 26) Notification.Builder(ctx, channel) else Notification.Builder(ctx)
        return b.setSmallIcon(R.drawable.ic_tile).setColor(0xFF46C8FF.toInt()).setOnlyAlertOnce(true)
            .setVisibility(Notification.VISIBILITY_PRIVATE)      // на закрытом экране текст задачи не виден
    }

    private fun open(ctx: Context, thread: Int): PendingIntent = PendingIntent.getActivity(
        ctx, 47_000 + thread, Intent(ctx, MainActivity::class.java).putExtra("agent_thread", thread)
            .addFlags(Intent.FLAG_ACTIVITY_NEW_TASK or Intent.FLAG_ACTIVITY_SINGLE_TOP),
        PendingIntent.FLAG_UPDATE_CURRENT or PendingIntent.FLAG_IMMUTABLE)

    private fun action(ctx: Context, title: String, code: Int, i: Intent, input: RemoteInput? = null): Notification.Action {
        val flags = PendingIntent.FLAG_UPDATE_CURRENT or
            if (input == null) PendingIntent.FLAG_IMMUTABLE else if (Build.VERSION.SDK_INT >= 31) PendingIntent.FLAG_MUTABLE else 0
        val b = Notification.Action.Builder(Icon.createWithResource(ctx, R.drawable.ic_tile), title,
            PendingIntent.getBroadcast(ctx, code, i.setClass(ctx, AgentReceiver::class.java)
                .setData(android.net.Uri.fromParts("jarvis", (i.getStringExtra("job") ?: "") + "/" + code, null)), flags))
        if (input != null) b.addRemoteInput(input)
        if (Build.VERSION.SDK_INT >= 31) b.setAuthenticationRequired(true)   // с закрытого экрана — только хозяин
        return b.build()
    }

    /** «Этап 2 из 5: …», а без плана — последнее действие. */
    private fun stage(job: JSONObject): String {
        val plan = job.optJSONArray("plan") ?: JSONArray()
        val n = plan.length()
        if (n > 0) {
            var i = (0 until n).firstOrNull { plan.getJSONObject(it).optString("status") == "in_progress" }
            if (i == null) i = (0 until n).firstOrNull { plan.getJSONObject(it).optString("status") != "completed" }
            return if (i == null) "Все этапы готовы, пишет отчёт"
            else "Этап ${i + 1} из $n: ${plan.getJSONObject(i).optString("text")}"
        }
        val log = job.optJSONArray("log")
        return if (log == null || log.length() == 0) "Разбирается в задаче" else log.optString(log.length() - 1)
    }

    fun starting(ctx: Context): Notification = builder(ctx, CH_WORK).setContentTitle("Агент работает")
        .setContentText("Узнаю, на каком он этапе").setOngoing(true).setContentIntent(open(ctx, 0)).build()

    private fun work(ctx: Context, job: JSONObject, more: Int, waiting: Int): Notification {
        val plan = job.optJSONArray("plan") ?: JSONArray()
        val n = plan.length()
        val ready = (0 until n).count { plan.getJSONObject(it).optString("status") == "completed" }
        val b = builder(ctx, CH_WORK)
            .setContentTitle(job.optString("title").lineSequence().first().take(80).ifBlank { "Агент работает" })
            .setContentText(stage(job))
            .setSubText(if (waiting > 0) "Ждут вас: $waiting" else if (more > 0) "Агент, и ещё задач: $more" else "Агент")
            .setOngoing(true)
            .setWhen(System.currentTimeMillis() - job.optLong("elapsed") * 1000).setShowWhen(true).setUsesChronometer(true)
            .setContentIntent(open(ctx, job.optInt("thread")))
            .setPublicVersion(builder(ctx, CH_WORK).setContentTitle("Агент работает").setOngoing(true).build())
        val id = job.optString("id")
        if (id.isNotEmpty())
            b.addAction(action(ctx, "Остановить", 1, Intent(ACTION_HALT).putExtra("id", id)))
        if (!live(b, if (n > 0) ready * 100 / n else -1, if (n > 0) "$ready из $n" else null))
            b.setProgress(100, if (n > 0) ready * 100 / n else 0, n == 0)
        return b.build()
    }

    /** Android 16: «живое» уведомление с полосой этапов. Через reflection: приложение собирается под Android 15. */
    private fun live(b: Notification.Builder, percent: Int, chip: String?): Boolean {
        if (Build.VERSION.SDK_INT < 36) return false
        return try {
            val c = Class.forName("android.app.Notification\$ProgressStyle")
            val s = c.getConstructor().newInstance()
            if (percent >= 0) c.getMethod("setProgress", Int::class.javaPrimitiveType).invoke(s, percent)
            else c.getMethod("setProgressIndeterminate", Boolean::class.javaPrimitiveType).invoke(s, true)
            b.setStyle(s as Notification.Style)
            b.extras.putBoolean("android.requestPromotedOngoing", true)
            if (chip != null) Notification.Builder::class.java.getMethod("setShortCriticalText", String::class.java).invoke(b, chip)
            true
        } catch (_: Throwable) { false }
    }

    private fun show(ctx: Context, d: JSONObject) {
        val nm = ctx.getSystemService(NotificationManager::class.java) ?: return
        val job = d.optJSONObject("job")
        try {
            val waiting = d.optInt("waiting")
            if (job != null) nm.notify(ID_WORK, work(ctx, job, d.optInt("more"), waiting))
            // старый Джарвис на компьютере присылает только последний вопрос
            val list = d.optJSONArray("questions")?.let { a -> (0 until a.length()).mapNotNull { a.optJSONObject(it) } }
                ?: listOfNotNull(d.optJSONObject("question"))
            val now = list.filter { it.optString("question").isNotEmpty() }.associateBy { it.optString("job") }
            synchronized(asked) {
                for (job1 in asked.keys.filter { it !in now }) { nm.cancel(job1, ID_ASK); asked.remove(job1) }
                for ((id, q) in now) {
                    val text = q.optString("question")
                    if (text == asked[id] || MainActivity.visible) continue        // приложение открыто — вопрос видно над чатом
                    asked[id] = text
                    nm.notify(id, ID_ASK, question(ctx, q, text, maxOf(waiting, now.size)))
                }
            }
        } catch (_: SecurityException) {}                            // уведомления запрещены — работаем без них
    }

    private fun question(ctx: Context, q: JSONObject, text: String, waiting: Int): Notification {
        val opts = q.optJSONArray("options") ?: JSONArray()
        val list = (0 until opts.length()).map { opts.optString(it) }
        val plan = text.startsWith("План:") && list.firstOrNull() == "Начинай"
        val full = if (list.isEmpty() || plan) text else text + "\n" + list.withIndex().joinToString("\n") { "${it.index + 1}. ${it.value}" }
        val b = builder(ctx, CH_ASK).setContentTitle(if (plan) "Агент составил план" else "Агент спрашивает")
            .setContentText(if (plan) text.removePrefix("План:").trim() else text)
            .setSubText(if (waiting > 1) "Ждут вас: $waiting" else null).setNumber(waiting)
            .setStyle(Notification.BigTextStyle().bigText(full))
            .setContentIntent(open(ctx, q.optInt("thread")))
            .setPublicVersion(builder(ctx, CH_ASK).setContentTitle("Агент ждёт вашего ответа").build())
        val job = q.optString("job")
        fun answer() = Intent(ACTION_ANSWER).putExtra("question", text).putExtra("job", job)
        if (plan) {
            b.addAction(action(ctx, "Начать", 10, answer().putExtra("text", "1")))
            b.addAction(action(ctx, "Поправить", 20, answer(), RemoteInput.Builder("reply").setLabel("Что изменить в плане").build()))
            if (list.size > 1) b.addAction(action(ctx, "Отменить", 11, answer().putExtra("text", "2")))
            return b.build()
        }
        // в шторке помещается три кнопки: до двух вариантов и ответ словами; если вариантов больше — номер пишут в поле
        if (list.size in 1..2)
            for ((i, o) in list.withIndex())
                b.addAction(action(ctx, o.take(28), 10 + i, answer().putExtra("text", "${i + 1}")))
        val hint = if (list.size > 2) "Номер варианта или свой ответ" else "Свой ответ"
        b.addAction(action(ctx, "Ответить", 20, answer(), RemoteInput.Builder("reply").setLabel(hint).build()))
        return b.build()
    }

    private fun done(ctx: Context, d: JSONObject, was: JSONObject?) {
        val job = d.optJSONObject("last") ?: return
        // чужая старая задача или остановили сами — сообщать не о чем; при открытом приложении итог и так на экране
        if (was == null || job.optString("id") != was.optString("id") || job.optBoolean("stopped") || MainActivity.visible) return
        val nm = ctx.getSystemService(NotificationManager::class.java) ?: return
        val title = job.optString("title").lineSequence().first().take(120)
        try {
            nm.notify(ID_DONE, builder(ctx, CH_WORK)
                .setContentTitle(if (job.optBoolean("ok")) "Агент закончил" else "У агента не получилось")
                .setContentText(title).setAutoCancel(true)
                .setStyle(Notification.BigTextStyle().bigText(title + verdict(job.optString("verdict"))))
                .setContentIntent(open(ctx, job.optInt("thread", was.optInt("thread")))).build())
        } catch (_: SecurityException) {}
    }

    /** Из отчёта агента: что проверено, а что нет. */
    private fun verdict(result: String): String =
        Regex("\\*\\*((?:Не )?[Пп]роверено):\\*\\*\\s*([\\s\\S]*?)(?=\\n\\s*\\*\\*|$)").findAll(result).joinToString("") { m ->
            "\n" + m.groupValues[1] + ": " + m.groupValues[2].trim().replace(Regex("\\s*\\n\\s*[-•]?\\s*"), "; ").trimStart('-', '•', ' ').take(200)
        }

    /** Нажали кнопку в шторке. */
    fun act(ctx: Context, i: Intent) {
        val nm = ctx.getSystemService(NotificationManager::class.java) ?: return
        val text = RemoteInput.getResultsFromIntent(i)?.getCharSequence("reply")?.toString()?.trim() ?: i.getStringExtra("text") ?: ""
        val halt = i.action == ACTION_HALT
        if (!halt && text.isEmpty()) return
        val failed = try {
            if (halt) {
                val r = Relay.call(ctx, "agent_halt", JSONObject().put("id", i.getStringExtra("id")), 20)
                if (r.optBoolean("stopped")) null else "Эта задача уже закончилась"
            } else {
                val r = Relay.call(ctx, "agent_answer",
                    JSONObject().put("text", text).put("question", i.getStringExtra("question")).put("job", i.getStringExtra("job")), 20)
                if (r.optBoolean("ok")) null else "Агент уже не ждёт этот ответ"
            }
        } catch (_: Exception) { "Нет связи с компьютером. Откройте приложение и повторите" }
        try {
            if (!halt) nm.cancel(i.getStringExtra("job") ?: "", ID_ASK)           // без этого поле ответа в шторке крутилось бы бесконечно
            if (failed != null)
                nm.notify(ID_DONE, builder(ctx, CH_ASK).setContentTitle(if (halt) "Не остановлено" else "Ответ не ушёл")
                    .setContentText(failed).setAutoCancel(true).setContentIntent(open(ctx, 0)).build())
        } catch (_: SecurityException) {}
        poke()
    }
}

/** Кнопки уведомления: «Остановить», варианты ответа, ответ текстом. */
class AgentReceiver : BroadcastReceiver() {
    override fun onReceive(context: Context, intent: Intent) {
        val wait = goAsync()
        Thread {
            try { AgentWatch.act(context.applicationContext, intent) } catch (_: Exception) {} finally { wait.finish() }
        }.start()
    }
}

/** Держит слежение за агентом, когда служба «Джарвис» выключена. Живёт, пока агент работает. */
class AgentService : Service() {
    companion object {
        fun start(ctx: Context) {
            val i = Intent(ctx, AgentService::class.java)
            if (Build.VERSION.SDK_INT >= 26) ctx.startForegroundService(i) else ctx.startService(i)
        }
    }

    override fun onBind(intent: Intent?): IBinder? = null

    override fun onStartCommand(intent: Intent?, flags: Int, startId: Int): Int {
        try {
            val n = AgentWatch.starting(this)
            if (Build.VERSION.SDK_INT >= 29) startForeground(AgentWatch.ID_WORK, n, ServiceInfo.FOREGROUND_SERVICE_TYPE_DATA_SYNC)
            else startForeground(AgentWatch.ID_WORK, n)
            AgentWatch.follow(applicationContext, this, null)
        } catch (_: Exception) { stopSelf() }
        return START_NOT_STICKY
    }

    /** Android 15 даёт такой службе шесть часов в сутки, потом просит закончить. */
    override fun onTimeout(startId: Int, fgsType: Int) {
        AgentWatch.cancelAll(applicationContext)
        finish()
    }

    fun finish() {
        try {
            @Suppress("DEPRECATION")
            if (Build.VERSION.SDK_INT >= 24) stopForeground(STOP_FOREGROUND_REMOVE) else stopForeground(true)
        } catch (_: Exception) {}
        stopSelf()
    }
}
