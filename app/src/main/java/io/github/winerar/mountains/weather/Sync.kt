package io.github.winerar.mountains.weather

import android.Manifest
import android.annotation.SuppressLint
import android.content.Context
import android.content.pm.PackageManager
import android.location.Location
import android.location.LocationManager
import io.github.winerar.mountains.Prefs
import java.util.concurrent.Executor
import java.util.concurrent.Executors
import java.util.concurrent.atomic.AtomicBoolean

/**
 * Keeps the place and the weather fresh for [Prefs.sync]: where the phone is, coarsely and
 * only with the permission, and the weather there every half hour. Without the permission
 * the window stays on Zermatt. All of it off the main thread; the results land in [Prefs],
 * whose listeners redraw.
 */
class Sync(context: Context, private val prefs: Prefs) {
	private val app = context.applicationContext
	private val worker = Executors.newSingleThreadExecutor { Thread(it, "mountains-weather").apply { isDaemon = true } }
	private val busy = AtomicBoolean(false)

	/** The worker, until released; after that, work is dropped. */
	private val safe = Executor { r -> if (!worker.isShutdown) runCatching { worker.execute(r) } }

	/** Brings the place and the weather up to date if they are stale; [force] fetches anyway. */
	fun refresh(force: Boolean = false) {
		if (!prefs.sync || worker.isShutdown || !busy.compareAndSet(false, true)) return
		safe.execute {
			try {
				locate()
				val now = System.currentTimeMillis()
				if (force || now - prefs.weatherAt > Weather.FRESH_MS) {
					val (lat, lon) = prefs.here()
					Weather.fetch(lat, lon)?.let { prefs.weather(it, now) }
				}
			} finally {
				busy.set(false)
			}
		}
	}

	fun release() = worker.shutdown()

	/**
	 * The phone's last known place, rounded; a newer one, once found, refreshes again. The
	 * permission is checked first, and a revoke in between is caught.
	 */
	@SuppressLint("MissingPermission")
	private fun locate() {
		if (!allowed(app)) {
			if (prefs.where != null) prefs.where = null
			return
		}
		val lm = app.getSystemService(LocationManager::class.java) ?: return
		val best = runCatching {
			lm.getProviders(true).mapNotNull { lm.getLastKnownLocation(it) }.maxByOrNull { it.time }
		}.getOrNull()
		if (best != null && System.currentTimeMillis() - best.time < LOCATION_FRESH_MS) {
			keep(best)
			return
		}
		// nothing recent: ask once, and come back with the answer
		val provider = listOf(LocationManager.FUSED_PROVIDER, LocationManager.NETWORK_PROVIDER, LocationManager.PASSIVE_PROVIDER)
			.firstOrNull { runCatching { lm.isProviderEnabled(it) }.getOrDefault(false) }
		if (best != null) keep(best)
		if (provider != null) runCatching {
			lm.getCurrentLocation(provider, null, safe) { loc ->
				if (loc != null && keep(loc)) refresh(force = true)
			}
		}
	}

	/** True if the place moved by a tenth of a degree or more. */
	private fun keep(loc: Location): Boolean {
		val at = Weather.round(loc.latitude) to Weather.round(loc.longitude)
		if (prefs.where == at) return false
		prefs.where = at
		return true
	}

	companion object {
		private const val LOCATION_FRESH_MS = 6 * 60 * 60 * 1000L

		fun allowed(context: Context) =
			context.checkSelfPermission(Manifest.permission.ACCESS_COARSE_LOCATION) == PackageManager.PERMISSION_GRANTED
	}
}
