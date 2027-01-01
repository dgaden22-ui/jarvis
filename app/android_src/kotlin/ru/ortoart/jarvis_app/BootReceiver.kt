package ru.ortoart.jarvis_app

import android.app.NotificationChannel
import android.app.NotificationManager
import android.app.PendingIntent
import android.content.BroadcastReceiver
import android.content.Context
import android.content.Intent
import android.app.Notification
import android.os.Build

/** После перезагрузки Android не даёт сразу включить микрофон в фоне — напоминаем одним касанием включить слух. */
class BootReceiver : BroadcastReceiver() {
    override fun onReceive(ctx: Context, intent: Intent) {
        if (intent.action != Intent.ACTION_BOOT_COMPLETED) return
        val prefs = ctx.getSharedPreferences("FlutterSharedPreferences", Context.MODE_PRIVATE)
        if (!prefs.getBoolean("flutter.wake_on", false)) return
        if (Build.VERSION.SDK_INT < 34) { try { WakeService.start(ctx); return } catch (_: Exception) {} }
        val nm = ctx.getSystemService(NotificationManager::class.java)
        if (Build.VERSION.SDK_INT >= 26) nm.createNotificationChannel(NotificationChannel("jarvis_boot", "Джарвис после перезагрузки", NotificationManager.IMPORTANCE_DEFAULT))
        val pi = PendingIntent.getActivity(ctx, 6, Intent(ctx, MainActivity::class.java).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK),
            PendingIntent.FLAG_IMMUTABLE)
        val b = if (Build.VERSION.SDK_INT >= 26) Notification.Builder(ctx, "jarvis_boot") else Notification.Builder(ctx)
        nm.notify(4713, b.setSmallIcon(R.drawable.ic_tile).setContentTitle("Джарвис")
            .setContentText("Нажмите, чтобы я снова слушал «Джарвис»").setContentIntent(pi).setAutoCancel(true).build())
    }
}
