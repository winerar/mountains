package io.github.winerar.mountains.update

import android.Manifest
import android.app.Notification
import android.app.NotificationChannel
import android.app.NotificationManager
import android.app.PendingIntent
import android.content.Context
import android.content.Intent
import android.content.pm.PackageManager
import io.github.winerar.mountains.R
import io.github.winerar.mountains.settings.SettingsActivity

/**
 * The one notification, of an update found or done: Android lets no app open its screen from the
 * background, so this is how it says so. A tap opens the settings.
 */
class Notices(private val context: Context) {
	private val nm = context.getSystemService(NotificationManager::class.java)

	/** False if the user has not allowed notifications. */
	fun say(text: String): Boolean {
		if (!allowed(context)) return false
		nm.createNotificationChannel(NotificationChannel(CHANNEL, context.getString(R.string.update_channel), NotificationManager.IMPORTANCE_LOW))
		val open = Intent(context, SettingsActivity::class.java).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)
		nm.notify(ID, Notification.Builder(context, CHANNEL)
			.setSmallIcon(R.drawable.ic_mountain)
			.setContentTitle(context.getString(R.string.app_name))
			.setContentText(text)
			.setContentIntent(PendingIntent.getActivity(context, 0, open, PendingIntent.FLAG_IMMUTABLE))
			.setAutoCancel(true)
			.build())
		return true
	}

	fun clear() = nm.cancel(ID)

	companion object {
		private const val CHANNEL = "updates"
		private const val ID = 1

		fun allowed(context: Context) = context.checkSelfPermission(Manifest.permission.POST_NOTIFICATIONS) == PackageManager.PERMISSION_GRANTED
	}
}
