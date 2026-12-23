package dev.jarvis

import android.app.NotificationChannel
import android.app.NotificationManager
import android.app.PendingIntent
import android.content.BroadcastReceiver
import android.content.Context
import android.content.Intent
import androidx.core.app.NotificationCompat

/**
 * After a reboot, Android won't let a background app start the microphone,
 * so we post a notification; one tap opens the app, which starts Nova.
 */
class BootReceiver : BroadcastReceiver() {
    override fun onReceive(context: Context, intent: Intent) {
        if (intent.action != Intent.ACTION_BOOT_COMPLETED) return
        val nm = context.getSystemService(NotificationManager::class.java)
        nm.createNotificationChannel(
            NotificationChannel("jarvis_boot", "Nova startup", NotificationManager.IMPORTANCE_HIGH)
        )
        val open = PendingIntent.getActivity(
            context, 0,
            Intent(context, MainActivity::class.java).putExtra(MainActivity.EXTRA_AUTOSTART, true),
            PendingIntent.FLAG_IMMUTABLE or PendingIntent.FLAG_UPDATE_CURRENT
        )
        nm.notify(
            2,
            NotificationCompat.Builder(context, "jarvis_boot")
                .setSmallIcon(android.R.drawable.ic_btn_speak_now)
                .setContentTitle("Nova is off")
                .setContentText("Tap to start Nova")
                .setContentIntent(open)
                .setAutoCancel(true)
                .build()
        )
    }
}
