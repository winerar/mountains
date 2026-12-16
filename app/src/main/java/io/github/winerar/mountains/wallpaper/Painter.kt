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
import io.github.winerar.mountains.scene.Place
import io.github.winerar.mountains.scene.Time
import java.util.concurrent.CountDownLatch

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
	private var fadeStart = -1L

	/** The place whose frame and depth are in the textures. */
	private var loaded: String? = null

	fun attach(surface: Surface) = onGl {
		if (!egl.start() || !egl.attach(surface)) return@onGl
		if (!started) {
			parallax.start()
			started = true
		}
		val p = place
		if (p != null && loaded != p.id) load(p, time ?: Time.Day, fade = false)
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

	/** Shows [place] at [time]; a new time of the same place fades in, a new place cuts. */
	fun scene(place: Place, time: Time) = onGl {
		val samePlace = this.place?.id == place.id
		val sameFrame = samePlace && this.time?.let { place.frame(it) } == place.frame(time)
		this.place = place
		this.time = time
		if (sameFrame || !egl.ready) return@onGl
		load(place, time, fade = samePlace && loaded == place.id)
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

	private fun load(place: Place, time: Time, fade: Boolean) {
		val color = decode(place.colorAsset(time)) ?: return
		if (fade) {
			parallax.next(color)
			fadeStart = SystemClock.uptimeMillis()
		} else {
			val depth = decode(place.depthAsset) ?: return color.recycle()
			parallax.frame(color, depth)
			depth.recycle()
			loaded = place.id
			fadeStart = -1L
		}
		color.recycle()
	}

	private fun decode(path: String): Bitmap? = runCatching {
		assets.open(path).use {
			// the depth map's bytes are numbers, not colours: no premultiplying, no conversion
			BitmapFactory.decodeStream(it, null, BitmapFactory.Options().apply { inPremultiplied = false; inScaled = false })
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
		val focus = place?.peak ?: 0f
		val p = place ?: return
		// the clock the water and snow run on turns over each hour, out of sight among the waves
		parallax.draw(width, height, motion.at(now), focus, fade(now), (now % 9973) / 100f, p, time ?: Time.Day, (now % 3_600_000L) / 1000f)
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
