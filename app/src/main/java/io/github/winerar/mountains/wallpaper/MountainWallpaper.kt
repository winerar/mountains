package io.github.winerar.mountains.wallpaper

import android.app.KeyguardManager
import android.app.WallpaperColors
import android.content.BroadcastReceiver
import android.content.Context
import android.content.Intent
import android.content.IntentFilter
import android.graphics.BitmapFactory
import android.os.Handler
import android.os.Looper
import android.os.PowerManager
import android.os.SystemClock
import android.service.wallpaper.WallpaperService
import android.text.format.DateFormat
import android.view.SurfaceHolder
import androidx.core.content.ContextCompat
import io.github.winerar.mountains.Prefs
import io.github.winerar.mountains.motion.Motion
import io.github.winerar.mountains.motion.Stage
import io.github.winerar.mountains.weather.Sync
import java.util.Locale

/**
 * The mountains as a live wallpaper. Three stages, as the phone goes: the screen off (a dim
 * silhouette from further back), the lock screen (the same view closer, from a step aside)
 * and the home screens (a step in, all sharp, turning with the pages). Between them the
 * camera moves smoothly. It draws only while seen and while the camera moves.
 */
class MountainWallpaper : WallpaperService() {
	override fun onCreateEngine(): Engine = MountainEngine()

	private inner class MountainEngine : Engine() {
		private val prefs = Prefs(this@MountainWallpaper)
		// an engine does not know yet, as it is made, whether it is a preview
		private val painter by lazy { Painter(assets, Motion(prefs.look()), live = !isPreview) }
		private val keyguard = getSystemService(KeyguardManager::class.java)
		private val power = getSystemService(PowerManager::class.java)
		private val sync = Sync(this@MountainWallpaper, prefs)
		private var unlisten: () -> Unit = {}
		private val main = Handler(Looper.getMainLooper())

		/** On a home screen since it last showed, and what its launcher sent there. */
		private var onHome = false
		private var pagesHeard = false
		private var said = "nothing"

		/** The settings changed: once for a burst, as a slider under a finger writes. */
		private val changed = Runnable {
			look()
			scene()
			clock()
			notifyColorsChanged()
			sync.refresh()
		}

		/** The hour turns sunrise into day while the screen stays on: looked at each minute while seen. */
		private val hour = object : Runnable {
			override fun run() {
				scene()
				main.postDelayed(this, 60_000L - System.currentTimeMillis() % 60_000L + 100L)
			}
		}

		/** The screen going on and off, and the phone unlocking. */
		private val screen = object : BroadcastReceiver() {
			override fun onReceive(context: Context, intent: Intent) {
				val now = SystemClock.uptimeMillis()
				when (intent.action) {
					// off is a cut: nobody sees it, and the next screen-on starts from there
					Intent.ACTION_SCREEN_OFF -> painter.act { it.go(Stage.Off, now, jump = true) }
					Intent.ACTION_SCREEN_ON -> painter.act { it.go(if (keyguard.isKeyguardLocked) Stage.Lock else Stage.Home, now) }
					Intent.ACTION_USER_PRESENT -> { onHome = !isPreview; painter.act { it.go(Stage.Home, now) } }
					// the clock set by hand or a new time zone: the face and the light now, not at the next minute
					Intent.ACTION_TIME_CHANGED, Intent.ACTION_TIMEZONE_CHANGED -> { scene(); clock() }
					PowerManager.ACTION_POWER_SAVE_MODE_CHANGED -> look()
				}
			}
		}

		override fun onCreate(surfaceHolder: SurfaceHolder) {
			super.onCreate(surfaceHolder)
			val filter = IntentFilter().apply {
				addAction(Intent.ACTION_SCREEN_OFF)
				addAction(Intent.ACTION_SCREEN_ON)
				addAction(Intent.ACTION_USER_PRESENT)
				addAction(Intent.ACTION_TIME_CHANGED)
				addAction(Intent.ACTION_TIMEZONE_CHANGED)
				addAction(PowerManager.ACTION_POWER_SAVE_MODE_CHANGED)
			}
			ContextCompat.registerReceiver(this@MountainWallpaper, screen, filter, ContextCompat.RECEIVER_NOT_EXPORTED)
			unlisten = prefs.listen {
				main.removeCallbacks(changed)
				main.postDelayed(changed, 200L)
			}
			// where the phone is now: the picker's preview and a fresh start are on the home screen
			val stage = when {
				isPreview || !keyguard.isKeyguardLocked -> Stage.Home
				power.isInteractive -> Stage.Lock
				else -> Stage.Off
			}
			val now = SystemClock.uptimeMillis()
			look()
			painter.act { it.go(stage, now, jump = true) }
			scene()
			clock()
		}

		private fun look() {
			val look = prefs.look().copy(saving = power.isPowerSaveMode)
			painter.act { it.look = look }
		}

		private fun scene() = prefs.sky().let { painter.scene(prefs.place, it.light(prefs.timeNow()), it.trees) }

		/** The clock as set, in the phone's language and its 12 or 24 hours, which may change while hidden. */
		private fun clock() = painter.clock(prefs.face(DateFormat.is24HourFormat(this@MountainWallpaper), resources.configuration.locales[0]))

		override fun onDestroy() {
			unlisten()
			main.removeCallbacks(changed)
			main.removeCallbacks(hour)
			sync.release()
			unregisterReceiver(screen)
			painter.release()
			super.onDestroy()
		}

		override fun onSurfaceCreated(holder: SurfaceHolder) {
			super.onSurfaceCreated(holder)
			painter.attach(holder.surface)
		}

		override fun onSurfaceChanged(holder: SurfaceHolder, format: Int, width: Int, height: Int) {
			super.onSurfaceChanged(holder, format, width, height)
			painter.resize(width, height)
		}

		override fun onSurfaceDestroyed(holder: SurfaceHolder) {
			painter.detach()
			super.onSurfaceDestroyed(holder)
		}

		override fun onVisibilityChanged(visible: Boolean) {
			if (!visible) heard()
			if (visible) {
				// the hour and the weather may have turned while hidden; and an unlock may have come unheard
				sync.refresh()
				look()
				clock()
				if (!isPreview && !keyguard.isKeyguardLocked) {
					onHome = true
					val now = SystemClock.uptimeMillis()
					painter.act { if (it.target != Stage.Home) it.go(Stage.Home, now) }
				}
			}
			// the first run of the hour's look puts the scene up at once
			main.removeCallbacks(hour)
			if (visible) hour.run()
			painter.show(visible)
		}

		override fun onOffsetsChanged(xOffset: Float, yOffset: Float, xStep: Float, yStep: Float, xPixels: Int, yPixels: Int) {
			painter.act { it.scroll(xOffset, xStep) }
			if (xStep > 0f && xStep < 1f) {
				pagesHeard = true
				if (!isPreview && prefs.launcherPages != true) prefs.launcher(true, "")
			} else said = "%.2f, %.2f".format(Locale.ROOT, xOffset, xStep)
		}

		/**
		 * Leaving a home screen whose launcher never told the pages apart: noted once, for the settings.
		 * One that did at any time is believed: a single screen needs no telling.
		 */
		private fun heard() {
			if (onHome && !isPreview && !pagesHeard && prefs.launcherPages == null) prefs.launcher(false, said)
			onHome = false
		}

		/** The frame's own colours, so the system's theme and text fit the wallpaper. */
		override fun onComputeColors(): WallpaperColors? = runCatching {
			val place = prefs.place
			assets.open(place.colorAsset(prefs.timeNow())).use {
				val small = BitmapFactory.decodeStream(it, null, BitmapFactory.Options().apply { inSampleSize = 8 })
				small?.let { b -> WallpaperColors.fromBitmap(b).also { b.recycle() } }
			}
		}.getOrNull()
	}
}
