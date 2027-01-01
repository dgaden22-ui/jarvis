package ru.ortoart.jarvis_app

import android.content.Context
import androidx.health.connect.client.HealthConnectClient
import androidx.health.connect.client.permission.HealthPermission
import androidx.health.connect.client.records.HeartRateRecord
import androidx.health.connect.client.records.RestingHeartRateRecord
import androidx.health.connect.client.records.SleepSessionRecord
import androidx.health.connect.client.records.StepsRecord
import androidx.health.connect.client.request.AggregateGroupByPeriodRequest
import androidx.health.connect.client.request.ReadRecordsRequest
import androidx.health.connect.client.time.TimeRangeFilter
import kotlinx.coroutines.runBlocking
import org.json.JSONArray
import org.json.JSONObject
import java.net.HttpURLConnection
import java.net.URL
import java.time.Instant
import java.time.LocalDate
import java.time.LocalDateTime
import java.time.Period
import java.time.ZoneId

/**
 * Здоровье и сон из Health Connect (11.12.2026).
 * Часы/браслет → их приложение (Mi Fitness, Zepp, Samsung Health…) → Health Connect → сюда → ПК (health_push).
 * Читаем только: сон (с фазами), шаги, пульс (средний/мин/макс по дням) и пульс в покое.
 */
object HealthSync {
    val SLEEP = HealthPermission.getReadPermission(SleepSessionRecord::class)
    val STEPS = HealthPermission.getReadPermission(StepsRecord::class)
    val HEART = HealthPermission.getReadPermission(HeartRateRecord::class)
    val REST = HealthPermission.getReadPermission(RestingHeartRateRecord::class)
    const val BACKGROUND = "android.permission.health.READ_HEALTH_DATA_IN_BACKGROUND"
    val PERMS = setOf(SLEEP, STEPS, HEART, REST, BACKGROUND)

    @Volatile var lastResult: String = ""
    @Volatile private var busy = false

    /** ok — Health Connect есть; none — нет на телефоне; update — нужно обновить. */
    fun status(ctx: Context): String = when (HealthConnectClient.getSdkStatus(ctx)) {
        HealthConnectClient.SDK_AVAILABLE -> "ok"
        HealthConnectClient.SDK_UNAVAILABLE_PROVIDER_UPDATE_REQUIRED -> "update"
        else -> "none"
    }

    fun granted(ctx: Context): Set<String> = try {
        if (status(ctx) != "ok") emptySet()
        else runBlocking { HealthConnectClient.getOrCreate(ctx).permissionController.getGrantedPermissions() }
    } catch (_: Exception) { emptySet() }

    private fun prefs(ctx: Context) = ctx.getSharedPreferences("jarvis_health", Context.MODE_PRIVATE)

    /** Прочитать данные за последние [days] дней. Без разрешений — пустые списки. */
    fun read(ctx: Context, days: Int): JSONObject {
        val client = HealthConnectClient.getOrCreate(ctx)
        val zone = ZoneId.systemDefault()
        val got = runBlocking { client.permissionController.getGrantedPermissions() }
        val end = Instant.now()
        val start = LocalDate.now(zone).minusDays(days.toLong()).atStartOfDay(zone).toInstant()
        val out = JSONObject().put("at", end.epochSecond).put("tz", zone.id)
            .put("offset_now", zone.rules.getOffset(end).totalSeconds)
            .put("granted", JSONArray(got.map { it.substringAfterLast('.') }))
        val errors = JSONArray()

        val sleep = JSONArray()
        if (SLEEP in got) try {
            // сон, начавшийся накануне первого дня, тоже нужен — берём с запасом 18 часов
            val recs = runBlocking {
                client.readRecords(ReadRecordsRequest(SleepSessionRecord::class,
                    TimeRangeFilter.between(start.minusSeconds(18 * 3600), end))).records
            }
            for (r in recs) {
                val st = JSONObject()
                for (s in r.stages) {
                    val key = when (s.stage) {
                        SleepSessionRecord.STAGE_TYPE_DEEP -> "deep"
                        SleepSessionRecord.STAGE_TYPE_LIGHT -> "light"
                        SleepSessionRecord.STAGE_TYPE_REM -> "rem"
                        SleepSessionRecord.STAGE_TYPE_AWAKE, SleepSessionRecord.STAGE_TYPE_AWAKE_IN_BED,
                        SleepSessionRecord.STAGE_TYPE_OUT_OF_BED -> "awake"
                        else -> "sleep"
                    }
                    val min = (s.endTime.epochSecond - s.startTime.epochSecond) / 60.0
                    st.put(key, st.optDouble(key, 0.0) + min)
                }
                sleep.put(JSONObject().put("start", r.startTime.epochSecond).put("end", r.endTime.epochSecond)
                    .put("offset", (r.endZoneOffset ?: r.startZoneOffset)?.totalSeconds ?: JSONObject.NULL)
                    .put("src", r.metadata.dataOrigin.packageName).put("stages", st))
            }
        } catch (e: Exception) { errors.put("сон: ${e.message}") }
        out.put("sleep", sleep)

        // по дням: шаги, пульс, пульс в покое (каждое — своим запросом: без разрешения запрос падает целиком)
        val dayMap = linkedMapOf<String, JSONObject>()
        fun day(d: LocalDateTime) = dayMap.getOrPut(d.toLocalDate().toString()) { JSONObject().put("date", d.toLocalDate().toString()) }
        val from = LocalDate.now(zone).minusDays(days.toLong()).atStartOfDay()
        val to = LocalDateTime.now(zone).plusMinutes(1)
        val range = TimeRangeFilter.between(from, to)
        if (STEPS in got) try {
            val groups = runBlocking {
                client.aggregateGroupByPeriod(AggregateGroupByPeriodRequest(setOf(StepsRecord.COUNT_TOTAL), range, Period.ofDays(1)))
            }
            for (g in groups) g.result[StepsRecord.COUNT_TOTAL]?.let { day(g.startTime).put("steps", it) }
        } catch (e: Exception) { errors.put("шаги: ${e.message}") }
        if (HEART in got) try {
            val groups = runBlocking {
                client.aggregateGroupByPeriod(AggregateGroupByPeriodRequest(
                    setOf(HeartRateRecord.BPM_AVG, HeartRateRecord.BPM_MIN, HeartRateRecord.BPM_MAX), range, Period.ofDays(1)))
            }
            for (g in groups) {
                val d = day(g.startTime)
                g.result[HeartRateRecord.BPM_AVG]?.let { d.put("hr_avg", it) }
                g.result[HeartRateRecord.BPM_MIN]?.let { d.put("hr_min", it) }
                g.result[HeartRateRecord.BPM_MAX]?.let { d.put("hr_max", it) }
            }
        } catch (e: Exception) { errors.put("пульс: ${e.message}") }
        if (REST in got) try {
            val groups = runBlocking {
                client.aggregateGroupByPeriod(AggregateGroupByPeriodRequest(setOf(RestingHeartRateRecord.BPM_AVG), range, Period.ofDays(1)))
            }
            for (g in groups) g.result[RestingHeartRateRecord.BPM_AVG]?.let { day(g.startTime).put("rhr", it) }
        } catch (e: Exception) { errors.put("пульс в покое: ${e.message}") }
        out.put("days", JSONArray(dayMap.values.toList()))
        if (errors.length() > 0) out.put("errors", errors)
        return out
    }

    /** Прочитать и отправить на ПК. force=false — не чаще раза в 20 минут. Возвращает короткий итог. */
    fun sync(ctx: Context, force: Boolean = false): String {
        if (busy) return "уже отправляю"
        val p = prefs(ctx)
        val last = p.getLong("last", 0)
        if (!force && System.currentTimeMillis() - last < 20 * 60_000L) return "недавно отправлял"
        if (status(ctx) != "ok") return "нет Health Connect"
        busy = true
        try {
            val first = !p.getBoolean("full_done", false)
            val data = read(ctx, if (first || force) 14 else 3)
            if ((data.optJSONArray("granted")?.length() ?: 0) == 0) {
                p.edit().putLong("last", System.currentTimeMillis()).apply()
                lastResult = "нет разрешений"
                return lastResult
            }
            val r = post(ctx, data)
            p.edit().putLong("last", System.currentTimeMillis()).putBoolean("full_done", true).apply()
            lastResult = r.optString("text", "отправлено")
            return lastResult
        } catch (e: Exception) {
            lastResult = "ошибка: ${e.message}"
            return lastResult
        } finally {
            busy = false
        }
    }

    /** В фоне (служба «Джарвис» при включении экрана): тихо, без ожидания. */
    fun maybe(ctx: Context) {
        if (busy) return
        val app = ctx.applicationContext
        Thread { try { sync(app) } catch (_: Exception) {} }.start()
    }

    private fun post(ctx: Context, data: JSONObject): JSONObject {
        val (base, token) = VoiceSession.creds(ctx)
        if (base.isEmpty() || token.isEmpty()) throw IllegalStateException("телефон не привязан к Джарвису")
        val c = URL("$base/api/call").openConnection() as HttpURLConnection
        c.requestMethod = "POST"; c.doOutput = true
        c.connectTimeout = 15000; c.readTimeout = 40000
        c.setRequestProperty("Content-Type", "application/json; charset=utf-8")
        c.setRequestProperty("Authorization", "Bearer $token")
        c.outputStream.use { it.write(JSONObject().put("method", "health_push").put("params", data).toString().toByteArray()) }
        val body = (if (c.responseCode < 400) c.inputStream else c.errorStream).bufferedReader().readText()
        if (c.responseCode >= 400) throw IllegalStateException(body.take(200))
        return JSONObject(body).optJSONObject("result") ?: JSONObject()
    }
}
