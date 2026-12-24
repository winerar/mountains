package io.github.winerar.mountains.update

import android.content.BroadcastReceiver
import android.content.Context
import android.content.Intent
import android.content.pm.PackageInstaller
import io.github.winerar.mountains.R

/**
 * The installer's answers. Declared in the manifest, so an answer that comes while no settings
 * screen is alive (left, or recreated) is kept in [Updater] for the next one, not lost.
 */
class Installed : BroadcastReceiver() {
	override fun onReceive(context: Context, intent: Intent) {
		val status = intent.getIntExtra(PackageInstaller.EXTRA_STATUS, PackageInstaller.STATUS_FAILURE)
		val id = intent.getIntExtra(PackageInstaller.EXTRA_SESSION_ID, -1)
		Journal(context).add("session $id status $status ${intent.getStringExtra(PackageInstaller.EXTRA_STATUS_MESSAGE).orEmpty()}".trim())
		// one given up for a new try answers too, that it was aborted: not about the one under way
		if (Updater.session != Updater.UNKNOWN && id != Updater.session) return
		val asks = status == PackageInstaller.STATUS_PENDING_USER_ACTION
		if (asks) Updater.confirm = intent.getParcelableExtra(Intent.EXTRA_INTENT, Intent::class.java)
		else Updater.stage = Updater.Stage.Idle
		val seen = Updater.answer?.invoke(status) ?: false
		if (asks && !seen) Notices(context).say(context.getString(R.string.update_ready))
	}
}
