package io.github.winerar.mountains.update

import android.content.BroadcastReceiver
import android.content.Context
import android.content.Intent
import android.content.pm.PackageInstaller

/**
 * The installer's answers. Declared in the manifest, so an answer that comes while no settings
 * screen is alive (left, or recreated) is kept in [Updater] for the next one, not lost.
 */
class Installed : BroadcastReceiver() {
	override fun onReceive(context: Context, intent: Intent) {
		val status = intent.getIntExtra(PackageInstaller.EXTRA_STATUS, PackageInstaller.STATUS_FAILURE)
		if (status == PackageInstaller.STATUS_PENDING_USER_ACTION) Updater.confirm = intent.getParcelableExtra(Intent.EXTRA_INTENT, Intent::class.java)
		else Updater.busy = false
		Updater.answer?.invoke(status)
	}
}
