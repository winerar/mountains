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
import io.github.winerar.mountains.gl.Pace
import io.github.winerar.mountains.gl.Parallax
import io.github.winerar.mountains.motion.Motion
import io.github.winerar.mountains.scene.Place
import io.github.winerar.mountains.scene.Time
import java.util.Locale
import java.util.concurrent.Callable
import java.util.concurrent.CountDownLatch
import java.util.concurrent.ExecutorService
import java.util.concurrent.Executors
import java.util.concurrent.Future
import kotlin.math.roundToInt

/** How many pictures are unpacked at once: a phone has about as many fast cores. */
private const val UNPACKERS = 4

/** Frames come at most this often while the camera moves, in ns. */
private const val FAST_NS = 1_000_000_000L / 60 - 1_000_000L

/** And at least this often while snow falls, a second; what is slower comes at the rate set (Look.rate). */
private const val SNOW_RATE = 30

/** How long before a slow frame is due the loop wakes to catch the screen's beat, in ms. */
private const val WAKE_AHEAD_MS = 4L

/** How long one frame fades into another, as when the hour turns sunrise into day. */
private const val FADE_MS = 2500f

/**
 * Draws the wallpaper on its own thread: the EGL context, the frame's textures, and a frame
 * loop that runs only while the wallpaper is seen and the camera moves. Every public call
 * may come from any thread; the work happens on the GL thread. [live]: it is the wallpaper itself,
 * not a preview, and tells the settings how quick its frames are.
 */
class Painter(private val assets: AssetManager, private val motion: Motion, private val live: Boolean = false) : Choreographer.FrameCallback {
	private val thread = HandlerThread("mountains-gl").apply { start() }
	private val gl = Handler(thread.looper)
	/** Unpacks the pictures side by side: one after another, they kept the screen waiting for the wallpaper. */
	private val unpackers: ExecutorService = Executors.newFixedThreadPool(UNPACKERS)
	private val egl = Egl()
	private val parallax = Parallax()
	// the launcher and the system draw in the rest of the time
	private val moves = Pace(0.7f)
	// between moves the chip slows itself down to save power, and a frame fills most of its time however light it
	// is: held to a move's share of it, a calm view went soft for nothing. Only one all but late is too much
	private val rest = Pace(0.9f)
	private var pace = rest
	private var started = false
	private var width = 0
	private var height = 0
	private var shown = false
	private var asked = false
	private var last = 0L
	/** Asks for the next frame of a slow stretch when it is nearly due: a look at every one of the screen's 120 a second kept the processor awake. */
	private val due = Runnable { frame() }

	private var place: Place? = null
	private var time: Time? = null
	/** The snow on the trees in the textures, in tenths: finer steps would not show. */
	private var trees = 0
	private var fadeStart = -1L
	/** The light that fades out. */
	private var was: Time? = null

	/**
	 * The hour the water and snow count their seconds from: set while hidden, where its turn is not
	 * seen. They do not turn over seamlessly, so the count runs on past the hour while the wallpaper
	 * stays in sight.
	 */
	private var hourStart = 0L

	/**
	 * How far the clouds have drifted, in lengths of their pattern, and when that was so: added up as
	 * they go. By the clock times the wind, any change of wind threw another sky on the screen.
	 */
	private var drift = 0.0
	private var driftedAt = 0L

	/** The place whose frame and depth are in the textures. */
	private var loaded: String? = null

	/** The place, frame and snow last put in the textures: a scene set while there was no surface differs. */
	private var drawn: String? = null

	/** The clock on the home screen. */
	private var clock: Face? = null
	private var dial: Dial? = null
	/** What the face in the texture says. */
	private var says: String? = null
	private val tick = Runnable { minute() }

	private fun key(place: Place, time: Time, tenths: Int) = "${place.id}/${place.frame(time)}/$tenths"

	fun attach(surface: Surface) = onGl {
		if (!egl.start() || !egl.attach(surface)) return@onGl
		val p = place
		val now = time ?: Time.Day
		val pictures = if (p != null && drawn != key(p, now, trees)) Pictures(p, now, trees, withDepth = true) else null
		if (!started) {
			val shapes = unpack("flakes.png")
			val fog = unpack("fog.png")
			// a shader the driver will not build leaves a still wallpaper, not a crash loop
			started = runCatching {
				val flakes = checkNotNull(shapes.get())
				val banks = checkNotNull(fog.get())
				parallax.start(flakes, banks, p)
				flakes.recycle()
				banks.recycle()
			}.isSuccess
			if (!started) { egl.detach(); return@onGl }
		}
		if (p != null && pictures != null) load(p, now, trees, pictures, fade = false)
		minute()
		// the loop stopped with the last surface
		frame()
	}

	fun resize(w: Int, h: Int) = onGl {
		width = w
		height = h
		unpace()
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
		if (visible && !shown) SystemClock.uptimeMillis().let { hourStart = it - it % 3_600_000L }
		shown = visible
		if (visible) {
			minute()
			frame()
		} else {
			stopLoop()
			gl.removeCallbacks(tick)
			if (live) Pace.tell(moves, rest)
		}
	}

	/**
	 * Shows [place] at [time] with [snowOnTrees] (0 to 1); a new time or new snow on the same place
	 * fades in, a new place cuts.
	 */
	fun scene(place: Place, time: Time, snowOnTrees: Float = 0f) = onGl {
		val tenths = if (place.snowyTrees) (snowOnTrees.coerceIn(0f, 1f) * 10f).roundToInt() else 0
		val samePlace = this.place?.id == place.id
		val sameFrame = samePlace && this.time?.let { place.frame(it) } == place.frame(time) && tenths == trees
		if (samePlace && !sameFrame) was = this.time
		this.place = place
		this.time = time
		this.trees = tenths
		if (sameFrame || !egl.ready) return@onGl
		val fade = samePlace && loaded == place.id
		load(place, time, tenths, Pictures(place, time, tenths, withDepth = !fade), fade)
		frame()
	}

	fun clock(face: Face) = onGl {
		clock = face
		// the face is redrawn only if its text turns: the hours, the city's name in the new language
		if (dial?.locale != face.locale) dial = Dial(face.locale)
		minute()
		frame()
	}

	/** The face again if its text turned, then again at the next minute, while seen. */
	private fun minute() {
		gl.removeCallbacks(tick)
		val c = clock ?: return
		if (!c.on || !shown || !egl.ready) return
		val now = System.currentTimeMillis()
		val d = dial ?: return
		val text = d.text(now, c.h24, c.second)
		if (text != says) {
			val b = d.draw(text)
			parallax.clock(b)
			b.recycle()
			says = text
			frame()
		}
		gl.postDelayed(tick, 60_000L - now % 60_000L + 50L)
	}

	/** Changes the camera's motion on the GL thread, where frames read it, and draws. */
	fun act(change: (Motion) -> Unit) = onGl {
		val sky = motion.look.sky
		change(motion)
		if (motion.look.sky != sky) unpace()
		frame()
	}

	fun release() {
		gl.post {
			stopLoop()
			gl.removeCallbacks(tick)
			egl.stop()
			unpackers.shutdown()
		}
		thread.quitSafely()
	}

	/** Another scene or weather, or another size: how quick it is has to be found anew. */
	private fun unpace() {
		moves.reset()
		rest.reset()
	}

	private fun onGl(work: () -> Unit) {
		gl.post(work)
	}

	/** What one frame is drawn from, being unpacked from the moment this is made. */
	private inner class Pictures(place: Place, time: Time, tenths: Int, withDepth: Boolean) {
		val color = unpack(place.colorAsset(time), mutable = tenths in 1..9)
		val snowy = if (tenths > 0) unpack(place.snowyAsset(time)) else null
		val clouds = unpack(place.cloudAsset(time))
		val reeds = place.reedsAsset(time)?.let { unpack(it) }
		val depth = if (withDepth) unpack(place.depthAsset) else null
	}

	private fun load(place: Place, time: Time, tenths: Int, from: Pictures, fade: Boolean) {
		var color = from.color.get() ?: return
		drawn = key(place, time, tenths)
		unpace()
		val snowy = from.snowy?.get()
		when {
			snowy == null -> {}
			!snowy.sameSizeAs(color) -> snowy.recycle()
			tenths >= 10 -> { color.recycle(); color = snowy }
			else -> { mix(color, snowy, tenths / 10f); snowy.recycle() }
		}
		val clouds = from.clouds.get()
		val reeds = from.reeds?.get()
		val sunlit = place.frame(time).clear == null
		if (fade) {
			parallax.next(place, color, clouds, reeds, sunlit)
			fadeStart = SystemClock.uptimeMillis()
		} else {
			val depth = from.depth?.get()
			if (depth != null) {
				parallax.frame(color, depth, clouds, reeds, sunlit)
				depth.recycle()
				loaded = place.id
				fadeStart = -1L
			}
		}
		color.recycle()
		clouds?.recycle()
		reeds?.recycle()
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

	private fun unpack(path: String, mutable: Boolean = false): Future<Bitmap?> = unpackers.submit(Callable { decode(path, mutable) })

	private fun decode(path: String, mutable: Boolean): Bitmap? = runCatching {
		assets.open(path).use {
			// the depth map's and the cloud plans' bytes are numbers, not colours: no premultiplying, no conversion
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
		if (!started || !egl.ready || width == 0 || place == null) return
		val now = SystemClock.uptimeMillis()
		val p = place ?: return
		val shot = motion.at(now)
		if (driftedAt > 0L) drift = (drift + (now - driftedAt) / 3_600_000.0 * shot.sky.drift) % 1.0
		driftedAt = now
		// a whole day in sight would lose the float's fine steps: then the count turns over in view, once
		parallax.draw(width, height, pace.size, shot, fade(now), (now % 9973) / 100f, p, was ?: time ?: Time.Day, time ?: Time.Day, ((now - hourStart) % 86_400_000L) / 1000f, drift.toFloat(), clock?.takeIf { it.on && says != null })
		egl.swap()
	}

	private fun frame() {
		// no surface: nothing to draw to until the next one comes, which starts the loop again
		if (!shown || asked || !egl.ready) return
		asked = true
		gl.removeCallbacks(due)
		Choreographer.getInstance().postFrameCallback(this)
	}

	private fun stopLoop() {
		asked = false
		gl.removeCallbacks(due)
		Choreographer.getInstance().removeFrameCallback(this)
	}

	override fun doFrame(frameTimeNanos: Long) {
		asked = false
		if (!shown || !egl.ready) return
		val now = SystemClock.uptimeMillis()
		val fast = motion.moving(now) || fadeStart >= 0
		val slow = motion.alive(now) || motion.breathing(now)
		val gap = if (fast) FAST_NS else 1_000_000_000L / (if (motion.snowing(now)) maxOf(SNOW_RATE, motion.look.rate) else motion.look.rate) - 1_000_000L
		// the last frame of a move is always drawn, however soon after the one before
		if (!(fast || slow) || frameTimeNanos - last >= gap) {
			last = frameTimeNanos
			pace = if (fast) moves else rest
			parallax.took()?.let { pace.frame(it, gap / 1e6f) }
			drawNow()
		}
		if (fast) frame()
		else if (slow) gl.postDelayed(due, ((last + gap - System.nanoTime()) / 1_000_000L - WAKE_AHEAD_MS).coerceAtLeast(0L))
	}
}
