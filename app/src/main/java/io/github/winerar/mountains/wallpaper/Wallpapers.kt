package io.github.winerar.mountains.wallpaper

import android.app.WallpaperManager
import android.content.ComponentName
import android.content.Context
import android.content.Intent
import android.graphics.Bitmap
import android.graphics.BitmapFactory
import android.view.WindowManager
import io.github.winerar.mountains.scene.Place
import io.github.winerar.mountains.scene.Time

/** Ways to put the mountains on the screens the system draws. */
class Wallpapers(private val context: Context) {
	/** The system's preview of the live wallpaper; there the user sets it for home, lock or both. */
	fun livePreview(): Intent =
		Intent(WallpaperManager.ACTION_CHANGE_LIVE_WALLPAPER)
			.putExtra(WallpaperManager.EXTRA_LIVE_WALLPAPER_COMPONENT, ComponentName(context, MountainWallpaper::class.java))

	/** The list of every live wallpaper, if a system has no direct preview. */
	fun liveChooser(): Intent = Intent(WallpaperManager.ACTION_LIVE_WALLPAPER_CHOOSER)

	/** The system's own wallpaper picker, where some systems keep their live wallpapers. */
	fun systemPicker(): Intent = Intent.createChooser(Intent(Intent.ACTION_SET_WALLPAPER), null)

	/** The frame for [place] at [time] from the view [set], decoded for a view; null if it cannot be read. */
	fun frame(place: Place, time: Time, sample: Int = 1, set: String = place.id): Bitmap? = runCatching {
		context.assets.open(place.colorAsset(time, set)).use {
			BitmapFactory.decodeStream(it, null, BitmapFactory.Options().apply { inSampleSize = sample })
		}
	}.getOrNull()

	/**
	 * Sets the still frame on the lock screen only, for a system that allows no live
	 * wallpaper there, cut to the screen's shape. Blocks for a moment: call it off the main
	 * thread. True once it is set.
	 */
	fun setStillLock(place: Place, time: Time): Boolean {
		val manager = WallpaperManager.getInstance(context)
		if (!manager.isWallpaperSupported || !manager.isSetWallpaperAllowed) return false
		val frame = frame(place, time, set = place.lock?.id ?: place.id) ?: return false
		val screen = context.getSystemService(WindowManager::class.java).maximumWindowMetrics.bounds
		val w = (frame.height * screen.width().toFloat() / screen.height()).toInt().coerceAtMost(frame.width)
		val cut = Bitmap.createBitmap(frame, (frame.width - w) / 2, 0, w, frame.height)
		return try {
			manager.setBitmap(cut, null, true, WallpaperManager.FLAG_LOCK) != 0
		} catch (_: Exception) {
			false
		} finally {
			if (cut !== frame) cut.recycle()
			frame.recycle()
		}
	}
}
