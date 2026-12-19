package io.github.winerar.mountains.wallpaper

import android.content.res.AssetManager
import android.graphics.Bitmap
import android.graphics.BitmapFactory
import android.os.Handler
import android.os.HandlerThread
import android.os.SystemClock
import android.view.Choreographer
import android.view.Surface
import io.github.winerar.mountains.gl.Egl
import io.github.winerar.mountains.gl.Parallax
import io.github.winerar.mountains.motion.Motion
import io.github.winerar.mountains.motion.pull
import io.github.winerar.mountains.scene.Place
import io.github.winerar.mountains.scene.Time
import io.github.winerar.mountains.scene.VFOV_DEGREES
import java.util.concurrent.CountDownLatch
import kotlin.math.roundToInt

/** Frames come at most this often while the camera moves, in ns. */
private const val FAST_NS = 1_000_000_000L / 60 - 1_000_000L

/** And this often while it only breathes: the breathing is slow enough for 20. */
private const val SLOW_NS = 1_000_000_000L / 20 - 1_000_000L

/** And this often while water, clouds or snow move. */
private const val LIFE_NS = 1_000_000_000L / 30 - 1_000_000L

/** How long one frame fades into another, as when the hour turns sunrise into day. */
private const val FADE_MS = 2500f

/**
 * Draws the wallpaper on its own thread: the EGL context, the frame's textures, and a frame
 * loop that runs only while the wallpaper is seen and the camera moves. Every public call
 * may come from any thread; the work happens on the GL thread.
 */
class Painter(private val assets: AssetManager, private val motion: Motion) : Choreographer.FrameCallback {
	private val thread = HandlerThread("mountains-gl").apply { start() }
	private val gl = Handler(thread.looper)
	private val egl = Egl()
	private val parallax = Parallax()
	private var started = false
	private var width = 0
	private var height = 0
	private var shown = false
	private var asked = false
	private var last = 0L

	private var place: Place? = null
	private var time: Time? = null
	/** The snow on the trees in the textures, in tenths: finer steps would not show. */
	private var trees = 0
	private var fadeStart = -1L

	/** The place whose frames and depths are in the textures. */
	private var loaded: String? = null

	/** The place, frame and snow last put in the textures: a scene set while there was no surface differs. */
	private var drawn: String? = null

	private fun key(place: Place, time: Time, tenths: Int) = "${place.id}/${place.frame(time)}/$tenths"

	fun attach(surface: Surface) = onGl {
		if (!egl.start() || !egl.attach(surface)) return@onGl
		if (!started) {
			parallax.start()
			started = true
		}
		val p = place
		if (p != null && drawn != key(p, time ?: Time.Day, trees)) load(p, time ?: Time.Day, trees, fade = false)
		// the loop stopped with the last surface
		frame()
	}

	fun resize(w: Int, h: Int) = onGl {
		width = w
		height = h
		drawNow()
	}

	/** The system takes the surface away when this returns, so wait for EGL to let go of it. */
	fun detach() {
		val done = CountDownLatch(1)
		gl.post {
			stopLoop()
			egl.detach()
			done.countDown()
		}
		done.await()
	}

	fun show(visible: Boolean) = onGl {
		shown = visible
		if (visible) frame() else stopLoop()
	}

	/**
	 * Shows [place] at [time] with [snowOnTrees] (0 to 1); a new time or new snow on the same place
	 * fades in, a new place cuts.
	 */
	fun scene(place: Place, time: Time, snowOnTrees: Float = 0f) = onGl {
		val tenths = if (place.snowyTrees) (snowOnTrees.coerceIn(0f, 1f) * 10f).roundToInt() else 0
		val samePlace = this.place?.id == place.id
		val sameFrame = samePlace && this.time?.let { place.frame(it) } == place.frame(time) && tenths == trees
		this.place = place
		this.time = time
		this.trees = tenths
		if (sameFrame || !egl.ready) return@onGl
		load(place, time, tenths, fade = samePlace && loaded == place.id)
		frame()
	}

	/** Changes the camera's motion on the GL thread, where frames read it, and draws. */
	fun act(change: (Motion) -> Unit) = onGl {
		change(motion)
		frame()
	}

	fun release() {
		gl.post {
			stopLoop()
			egl.stop()
		}
		thread.quitSafely()
	}

	private fun onGl(work: () -> Unit) {
		gl.post(work)
	}

	private fun load(place: Place, time: Time, tenths: Int, fade: Boolean) {
		drawn = key(place, time, tenths)
		// the lock screen's view, then the home view: the place counts as loaded once both are in
		val lock = place.lock
		if (lock != null) {
			val color = color(place, time, tenths, lock.id) ?: return
			if (!load(1, place, lock.id, color, fade)) return
		}
		val color = color(place, time, tenths, place.id) ?: return
		if (load(0, place, place.id, color, fade) && !fade) loaded = place.id
		if (fade) fadeStart = SystemClock.uptimeMillis()
	}

	/** The frame of view [set] at [time], with [tenths] of the snowy frame mixed in. */
	private fun color(place: Place, time: Time, tenths: Int, set: String): Bitmap? {
		var color = decode(place.colorAsset(time, set), mutable = tenths in 1..9) ?: return null
		val snowy = if (tenths > 0) decode(place.snowyAsset(time, set)) else null
		when {
			snowy == null -> {}
			!snowy.sameSizeAs(color) -> snowy.recycle()
			tenths >= 10 -> { color.recycle(); color = snowy }
			else -> { mix(color, snowy, tenths / 10f); snowy.recycle() }
		}
		return color
	}

	private fun Bitmap.sameSizeAs(o: Bitmap) = width == o.width && height == o.height

	/** Mixes [over] into [base] by [amount], row by row: once per new frame or new snow, not per draw. */
	private fun mix(base: Bitmap, over: Bitmap, amount: Float) {
		val w = base.width
		val a = IntArray(w)
		val b = IntArray(w)
		val k = (amount * 256f).roundToInt()
		for (y in 0 until base.height) {
			base.getPixels(a, 0, w, 0, y, w, 1)
			over.getPixels(b, 0, w, 0, y, w, 1)
			for (x in 0 until w) {
				val p = a[x]
				val q = b[x]
				val r = (p shr 16 and 255) + (((q shr 16 and 255) - (p shr 16 and 255)) * k shr 8)
				val g = (p shr 8 and 255) + (((q shr 8 and 255) - (p shr 8 and 255)) * k shr 8)
				val bl = (p and 255) + (((q and 255) - (p and 255)) * k shr 8)
				a[x] = (0xff shl 24) or (r shl 16) or (g shl 8) or bl
			}
			base.setPixels(a, 0, w, 0, y, w, 1)
		}
	}

	/** Puts [color] of view [set] into [layer]; false if its depth could not be read. */
	private fun load(layer: Int, place: Place, set: String, color: Bitmap, fade: Boolean): Boolean {
		if (fade) parallax.next(layer, color)
		else {
			val depth = decode(place.depthAsset(set)) ?: run { color.recycle(); return false }
			parallax.frame(layer, color, depth)
			depth.recycle()
			fadeStart = -1L
		}
		color.recycle()
		return true
	}

	private fun decode(path: String, mutable: Boolean = false): Bitmap? = runCatching {
		assets.open(path).use {
			// the depth map's bytes are numbers, not colours: no premultiplying, no conversion
			BitmapFactory.decodeStream(it, null, BitmapFactory.Options().apply { inPremultiplied = false; inScaled = false; inMutable = mutable })
		}
	}.getOrNull()

	private fun fade(now: Long): Float {
		if (fadeStart < 0) return 0f
		val x = (now - fadeStart) / FADE_MS
		if (x >= 1f) {
			parallax.settle()
			fadeStart = -1L
			return 0f
		}
		return x
	}

	private fun drawNow() {
		if (!egl.ready || width == 0 || place == null) return
		val now = SystemClock.uptimeMillis()
		val p = place ?: return
		val shot = motion.at(now)
		val fade = fade(now)
		val seed = (now % 9973) / 100f
		val t = time ?: Time.Day
		// the clock the water and snow run on turns over each hour, out of sight among the waves
		val seconds = (now % 3_600_000L) / 1000f
		val lock = p.lock
		parallax.clear(width, height)
		if (lock == null) {
			val f = Parallax.Framing(VFOV_DEGREES, p.peak, 1f, 0f, 0f, 0f, 0f, 1f, p.horizon, p.eye, p.mist)
			parallax.draw(width, height, 0, f, shot, fade, seed, t, seconds)
		} else {
			// the summit moves from where the lock view has it to where the home view does, each view
			// magnified about its own summit so the two stay laid over each other
			val pl = pull(shot.home, lock.scale)
			val atX = lock.peakAt.first + (p.peakAt.first - lock.peakAt.first) * pl.travel
			val atY = lock.peakAt.second + (p.peakAt.second - lock.peakAt.second) * pl.travel
			if (pl.lock < 1f) {
				val f = Parallax.Framing(VFOV_DEGREES, p.peak, pl.homeZoom, p.peakAt.first, p.peakAt.second, atX, atY, 1f, p.horizon, p.eye, p.mist)
				parallax.draw(width, height, 0, f, shot, fade, seed, t, seconds)
			}
			if (pl.lock > 0f) {
				val f = Parallax.Framing(lock.vfov, lock.peak, pl.lockZoom, lock.peakAt.first, lock.peakAt.second, atX, atY, pl.lock, 0f, 0f, lock.mist)
				parallax.draw(width, height, 1, f, shot, fade, seed, t, seconds)
			}
		}
		egl.swap()
	}

	private fun frame() {
		if (!shown || asked) return
		asked = true
		Choreographer.getInstance().postFrameCallback(this)
	}

	private fun stopLoop() {
		asked = false
		Choreographer.getInstance().removeFrameCallback(this)
	}

	override fun doFrame(frameTimeNanos: Long) {
		asked = false
		if (!shown) return
		val now = SystemClock.uptimeMillis()
		val fast = motion.moving(now) || fadeStart >= 0
		val alive = motion.alive(now)
		val slow = alive || motion.breathing(now)
		val gap = if (fast) FAST_NS else if (alive) LIFE_NS else SLOW_NS
		// the last frame of a move is always drawn, however soon after the one before
		if (!(fast || slow) || frameTimeNanos - last >= gap) {
			last = frameTimeNanos
			drawNow()
		}
		if (fast || slow) frame()
	}
}
