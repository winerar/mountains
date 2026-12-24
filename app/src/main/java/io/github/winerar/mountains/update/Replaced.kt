package io.github.winerar.mountains.update

import android.content.BroadcastReceiver
import android.content.Context
import android.content.Intent
import io.github.winerar.mountains.BuildConfig
import io.github.winerar.mountains.R

/** The new version's first moment: the old one was killed as it was replaced, and cannot say it is done. */
class Replaced : BroadcastReceiver() {
	override fun onReceive(context: Context, intent: Intent) {
		if (intent.action != Intent.ACTION_MY_PACKAGE_REPLACED) return
		Journal(context).add("replaced ${BuildConfig.VERSION_NAME}")
		Notices(context).say(context.getString(R.string.update_now, BuildConfig.VERSION_NAME))
		Watch.keep(context)
	}
}
