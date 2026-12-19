package io.github.winerar.mountains.motion

import io.github.winerar.mountains.scene.Sky

import kotlin.math.abs
import kotlin.math.max
import kotlin.math.min
import kotlin.math.pow
import kotlin.math.sin

/** What the phone shows: the screen off, the lock screen, or a home screen. */
enum class Stage(val value: Float) { Off(0f), Lock(1f), Home(2f) }

/**
 * Where the camera stands and how the lens is set for one frame. [tx], [ty], [tz] move the
 * camera in metres (right, up, forward); [yaw] turns it in degrees; [aperture] is the blur
 * per unit of disparity, in pixels of a 900-high frame; [awake] goes from the dim screen-off
 * look (0) to full colour (1); [bloom] is the glow's strength; [life] is how much the water,
 * clouds, mist and lights move, and [snow] how thick the snowfall is, both 0 to 1; [sky] is
 * the weather; [grade] the colour look, 0 natural; [home] how far the unlock has come, 0 on the
 * lock screen to 1 at home, eased.
 */
data class Shot(
	val tx: Float,
	val ty: Float,
	val tz: Float,
	val yaw: Float,
	val aperture: Float,
	val awake: Float,
	val bloom: Float,
	val life: Float = 0f,
	val snow: Float = 0f,
	val sky: Sky = Sky(),
	val grade: Int = 0,
	val home: Float = 0f,
)

/** The settings that shape the motion. */
data class Look(
	val step: Float,
	val side: Float,
	val depthOfField: Boolean,
	val breathing: Boolean,
	val pages: Boolean,
	val life: Boolean = false,
	val sky: Sky = Sky(),
	val grade: Int = 0,
)

/** How long a move from one stage to the next takes, in ms. */
const val STAGE_MS = 1400f

/** How far back the camera stands while the screen is off, in metres. */
private const val OFF_BACK = 25f

/** How far the camera dips on unlocking, in metres. */
private const val DIP = 1.2f

/** The turn across all home screens, in degrees each way: about as far as the frame's spare width allows. */
private const val YAW = 3.2f

/** Lock-screen blur, per unit of disparity, and the glow. */
private const val APERTURE = 90f
private const val BLOOM = 0.35f

/**
 * The camera's moves between the stages, with a smooth start and stop, reversible half way;
 * the turn across the home screens; and a slow breathing at rest. Plain arithmetic on
 * milliseconds, so the JVM tests it.
 */
class Motion(var look: Look) {
	private var from = Stage.Lock.value
	private var to = Stage.Lock.value
	private var start = 0L

	/** -1 at the first home screen, 1 at the last. */
	private var page = 0f

	/** The stage being moved to. */
	val target: Stage get() = Stage.entries.first { it.value == to }

	/** Moves to [stage] from wherever the camera is at [now]; [jump] skips the move. */
	fun go(stage: Stage, now: Long, jump: Boolean = false) {
		from = if (jump) stage.value else stageAt(now)
		to = stage.value
		start = now
	}

	/** The launcher's scroll across the home screens, 0 at the first and 1 at the last. */
	fun scroll(offset: Float) {
		page = if (look.pages) (offset.coerceIn(0f, 1f) * 2f - 1f) else 0f
	}

	/** Where between the stages the camera is: 0 off, 1 lock, 2 home. */
	fun stageAt(now: Long): Float {
		val span = STAGE_MS * abs(to - from)
		val x = if (span <= 0f) 1f else ((now - start) / span).coerceIn(0f, 1f)
		return from + (to - from) * ease(x)
	}

	/** True while a stage move is under way: frames must come at the full rate. */
	fun moving(now: Long): Boolean = now - start < STAGE_MS * abs(to - from)

	/** True while the camera breathes: slow frames are enough. */
	fun breathing(now: Long): Boolean = look.breathing && stageAt(now) > 0f

	/** True while water, clouds or snow move: frames come steadily, though not at the full rate. */
	fun alive(now: Long): Boolean = (look.life || look.sky.moving) && stageAt(now) > 0f

	fun at(now: Long): Shot {
		val s = stageAt(now)
		val awake = min(1f, s)
		val home = max(0f, s - 1f)
		val t = now / 1000f
		val br = if (look.breathing) awake else 0f
		return Shot(
			tx = page * look.side * home + sin(t * 0.7f) * 0.8f * br,
			ty = -DIP * home + sin(t * 0.5f) * 0.4f * br,
			tz = look.step * home - OFF_BACK * (1f - awake) + sin(t * 0.37f) * 1.5f * br,
			yaw = page * YAW * home + sin(t * 0.29f) * 0.08f * br,
			// the lock screen is shot wide open on the peak; unlocking stops down to all sharp
			aperture = if (look.depthOfField) APERTURE * (1f - home) else 0f,
			awake = awake,
			bloom = BLOOM * awake,
			life = if (look.life) awake else 0f,
			snow = look.sky.snow * awake,
			sky = look.sky,
			grade = look.grade,
			home = home,
		)
	}
}

/** A smooth start and a smooth stop. */
fun ease(x: Float): Float = if (x < 0.5f) 4f * x * x * x else 1f - (-2f * x + 2f).pow(3) / 2f

/**
 * The pull back on unlocking from the lock screen's longer lens into the home view, at [home]
 * (0 lock, 1 home), where the lock view shows the summit [scale] times larger: each view's zoom,
 * how far the summit has moved from where the lock view has it to where the home view does (0 to
 * 1), and how much of the lock view still shows. The home view starts magnified to match the lock
 * view and the lock view shrinks with it, so the summits stay laid over each other; the lock
 * view fades early, before its shrinking frame shows its edges.
 */
data class Pull(val homeZoom: Float, val lockZoom: Float, val travel: Float, val lock: Float)

fun pull(home: Float, scale: Float): Pull {
	val h = home.coerceIn(0f, 1f)
	val x = (h / 0.35f).coerceIn(0f, 1f)
	return Pull(scale.pow(1f - h), scale.pow(-h), h, 1f - x * x * (3f - 2f * x))
}
