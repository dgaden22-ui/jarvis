package ru.ortoart.jarvis_app

import android.app.Activity
import android.os.Bundle
import android.widget.ScrollView
import android.widget.TextView

/** Объяснение для Health Connect: зачем Джарвису доступ к сну, шагам и пульсу (без него Android не покажет окно разрешений). */
class HealthRationale : Activity() {
    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        val pad = (20 * resources.displayMetrics.density).toInt()
        val t = TextView(this).apply {
            setPadding(pad, pad * 2, pad, pad)
            textSize = 16f
            text = "Джарвис читает из Health Connect только сон, шаги и пульс.\n\n" +
                "Зачем: показать сон и шаги во вкладке «Сегодня», сказать утром, сколько вы спали, " +
                "и отвечать на вопросы вроде «как я спал на этой неделе».\n\n" +
                "Данные уходят только на ваш компьютер с Джарвисом и никуда больше. Ничего не записывается " +
                "обратно в Health Connect. Доступ можно отключить в любой момент в настройках Health Connect."
        }
        setContentView(ScrollView(this).apply { addView(t) })
        title = "Джарвис и здоровье"
    }
}
