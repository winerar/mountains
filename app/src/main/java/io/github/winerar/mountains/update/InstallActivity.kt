package io.github.winerar.mountains.update

import android.app.Activity
import android.content.Intent
import android.content.pm.PackageInstaller
import android.os.Bundle
import io.github.winerar.mountains.settings.SettingsActivity

/**
 * Where Android's installer answers. Not exported: only the installer, through the pending
 * intent [Updater.install] gave it, can open it, so the confirmation it carries is the
 * installer's own. The settings screen hears only how it went, as a number.
 */
class InstallActivity : Activity() {
	override fun onCreate(savedInstanceState: Bundle?) {
		super.onCreate(savedInstanceState)
		val status = intent.getIntExtra(PackageInstaller.EXTRA_STATUS, PackageInstaller.STATUS_FAILURE)
		if (status == PackageInstaller.STATUS_PENDING_USER_ACTION) {
			// Android's own screen asks the user; its answer comes back here again
			intent.getParcelableExtra(Intent.EXTRA_INTENT, Intent::class.java)?.let { startActivity(it) }
		} else {
			startActivity(
				Intent(this, SettingsActivity::class.java)
					.setAction(Updater.INSTALLED)
					.putExtra(PackageInstaller.EXTRA_STATUS, status)
					.addFlags(Intent.FLAG_ACTIVITY_SINGLE_TOP or Intent.FLAG_ACTIVITY_CLEAR_TOP),
			)
		}
		finish()
	}
}
