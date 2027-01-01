package ru.ortoart.jarvis_app

import android.app.Activity
import android.content.Intent
import android.os.Bundle
import android.os.Handler
import android.os.Looper
import android.widget.Toast

/**
 * «Поделиться → В заметки Джарвиса» (09.12.2026): выделили сообщение в мессенджере, поделились — заметка
 * уходит Джарвису на ПК, а вы остаётесь в мессенджере (окно прозрачное и сразу закрывается).
 */
class NoteShare : Activity() {
    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        val i = intent
        val text = listOfNotNull(i?.getStringExtra(Intent.EXTRA_SUBJECT), i?.getStringExtra(Intent.EXTRA_TEXT))
            .filter { it.isNotBlank() }.distinct().joinToString("\n").trim()
        val from = try { referrer?.host ?: "" } catch (_: Exception) { "" }
        val app = applicationContext
        if (text.isEmpty()) {
            Toast.makeText(app, "Нечего записать — поделитесь текстом сообщения", Toast.LENGTH_SHORT).show()
            finish(); return
        }
        Toast.makeText(app, "📝 Записываю в заметки…", Toast.LENGTH_SHORT).show()
        val h = Handler(Looper.getMainLooper())
        Thread {
            val msg = try {
                JarvisApi.call(app, "notes_from_screen", org.json.JSONObject().put("text", text.take(12000))
                    .put("app", from).put("picked", true), 120).optString("text").ifBlank { "Заметка записана" }
            } catch (e: Exception) { "Заметка не записалась: ${e.message ?: "нет связи"}" }
            h.post { Toast.makeText(app, msg, Toast.LENGTH_LONG).show() }
        }.start()
        finish()
    }
}
