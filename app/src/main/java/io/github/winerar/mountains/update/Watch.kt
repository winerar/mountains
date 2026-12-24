package io.github.winerar.mountains.update

import android.app.job.JobInfo
import android.app.job.JobParameters
import android.app.job.JobScheduler
import android.app.job.JobService
import android.content.ComponentName
import android.content.Context
import android.net.ConnectivityManager
import android.os.PowerManager
import io.github.winerar.mountains.BuildConfig
import io.github.winerar.mountains.R
import kotlin.concurrent.thread

/**
 * Looks for an update twice a day and installs it where Android does not ask. The platform's own
 * scheduler: WorkManager would bring a database and a service for this one job.
 */
class Watch : JobService() {
	@Volatile private var stopped = false

	override fun onStartJob(params: JobParameters): Boolean {
		stopped = false
		thread { jobFinished(params, run()) }
		return true
	}

	// the next period looks again
	override fun onStopJob(params: JobParameters): Boolean {
		stopped = true
		return false
	}

	/** True to come back sooner than the next period. */
	private fun run(): Boolean {
		val updater = Updater(this)
		val journal = Journal(this)
		val r = (updater.look() as? Updater.Look.Newer)?.release ?: return false
		val plan = Plan.of(
			r.code, BuildConfig.VERSION_CODE, journal.auto && !journal.byHand && updater.allowed(), updater.own(), journal.tried, journal.told,
			free = !getSystemService(ConnectivityManager::class.java).isActiveNetworkMetered,
			inUse = getSystemService(PowerManager::class.java).isInteractive,
		)
		journal.add("background ${r.name} $plan")
		when (plan) {
			Plan.Nothing -> {}
			Plan.Later -> return true
			Plan.Tell -> if (Notices(this).say(getString(R.string.update_found, r.name))) journal.told = r.code
			Plan.Install -> {
				if (!Updater.claim()) return true
				try {
					val f = updater.fetch(r) { if (stopped) throw Updater.Failed(Updater.Fail.Network) }
					journal.tried = r.code
					updater.install(f)
				} catch (e: Updater.Failed) {
					Updater.stage = Updater.Stage.Idle
					// a broken network is tried again at the next period; a bad file is not
					if (e.why != Updater.Fail.Network) journal.tried = r.code
				}
			}
		}
		return false
	}

	companion object {
		private const val ID = 1
		private const val PERIOD_MS = 12 * 60 * 60 * 1000L
		private const val AGAIN_MS = 30 * 60 * 1000L

		/** Keeps the job set. Setting it anew would start its period over, so only where there is none. */
		fun keep(context: Context) {
			val js = context.getSystemService(JobScheduler::class.java)
			if (js.getPendingJob(ID) != null) return
			js.schedule(JobInfo.Builder(ID, ComponentName(context, Watch::class.java))
				.setRequiredNetworkType(JobInfo.NETWORK_TYPE_ANY)
				.setPeriodic(PERIOD_MS)
				.setBackoffCriteria(AGAIN_MS, JobInfo.BACKOFF_POLICY_LINEAR)
				.setPersisted(true)
				.build())
		}
	}
}
