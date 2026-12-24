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
 * camera in metres (right, up, forward); [yaw] turns it in degrees; [awake] goes from the dim screen-off
 * look (0) to full colour (1); [bloom] is the glow's strength; [life] is how much the water,
 * clouds, mist and lights move, and [snow] how thick the snowfall is, both 0 to 1; [sky] is
 * the weather; [grade] the colour look, 0 natural; [home] how far the unlock has come, 0 on the
 * lock screen to 1 at home, eased; [zoom] how much the frame is magnified about the summit;
 * [near] how much of the lock screen's closer view is left, 1 to 0; [tune] the user's own colours;
 * [first] 1 on the first home screen, fading to 0 on the way to the second.
 */
data class Shot(
	val tx: Float,
	val ty: Float,
	val tz: Float,
	val yaw: Float,
	val awake: Float,
	val bloom: Float,
	val life: Float = 0f,
	val snow: Float = 0f,
	val sky: Sky = Sky(),
	val grade: Int = 0,
	val home: Float = 0f,
	val zoom: Float = 1f,
	val first: Float = 1f,
	val near: Float = 0f,
	val tune: Tune = Tune(),
)

/**
 * The user's own hand on the colours: [brightness], [contrast], [saturation] and [warmth] from -1 to 1, 0 as
 * baked; how much of the colour [look] is laid over, and of the [glow] and the valley's [mist]; the
 * [vignette] and the [grain] as the shader has them.
 */
data class Tune(
	val brightness: Float = 0f,
	val contrast: Float = 0f,
	val saturation: Float = 0f,
	val warmth: Float = 0f,
	val look: Float = 1f,
	val glow: Float = 1f,
	val vignette: Float = 0.25f,
	val grain: Float = 0.02f,
	val mist: Float = 1f,
)

/** The settings that shape the motion. */
data class Look(
	val step: Float,
	val side: Float,
	/** How much the camera breathes at rest and how much of [turn] the pages turn it, 0 not at all. */
	val breath: Float,
	val pages: Float,
	val life: Boolean = false,
	val sky: Sky = Sky(),
	val grade: Int = 0,
	/** The lock screen's view of the same frame: magnified, from a camera this far aside, see Place. */
	val lockZoom: Float = 1f,
	val lockSide: Float = 0f,
	/** The summit's disparity: the side step turns the camera back onto it by this much. */
	val peak: Float = 0f,
	/** The turn across all home screens, in degrees each way: Place.turn. */
	val turn: Float = 4.2f,
	/** Where the camera looks on the first home screen and on the last: Place.pages. */
	val first: Float = -1f,
	val last: Float = 1f,
	/** The phone saves its battery: the camera still answers the unlock and the pages, all else stands still. */
	val saving: Boolean = false,
	/** How much of [step] the camera takes on unlocking, how fast, and how much of the lock screen's closer view there is. */
	val stepIn: Float = 1f,
	val speed: Float = 1f,
	val close: Float = 1f,
	/** Frames a second while all that moves is slow. */
	val rate: Int = 20,
	val tune: Tune = Tune(),
)

/** How long a move from one stage to the next takes, in ms. */
const val STAGE_MS = 1400f

/** How long the view takes to come up out of the dark as the screen comes on, in ms. */
const val WAKE_MS = 350f

/** How far back the camera stands while the screen is off, in metres. */
private const val OFF_BACK = 25f

/** How far the camera dips on unlocking, in metres. */
private const val DIP = 1.2f

/** The step in, in metres, that these moves were made for: a place with a smaller one has all of them smaller. */
private const val FULL_STEP = 15f

/** The glow's strength. */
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

	/** Where the pages turn the camera, -1 to the right, 1 to the left. */
	private val page: Float get() = if (!told) 0f else (look.first + (look.last - look.first) * offset) * look.pages

	/** The last offset heard, and whether it tells one page from another. */
	private var offset = Float.NaN
	private var told = false

	/** 1 on the first home screen, 0 from the second on. */
	private var first = 1f

	private val stageMs: Float get() = STAGE_MS / look.speed

	/** The stage being moved to. */
	val target: Stage get() = Stage.entries.first { it.value == to }

	/** Moves to [stage] from wherever the camera is at [now]; [jump] skips the move. */
	fun go(stage: Stage, now: Long, jump: Boolean = false) {
		from = if (jump) stage.value else stageAt(now)
		to = stage.value
		start = now
	}

	/**
	 * The launcher's scroll across the home screens, 0 at the first and 1 at the last, [step] apart.
	 * A launcher that does not say how far apart (0), or has one screen, may hold any offset, often the
	 * middle: there every screen is the first, and until the offset moves the view stays as it was
	 * composed: held at 0 it stood turned aside for good, its second summit out of sight.
	 */
	fun scroll(to: Float, step: Float = 0f) {
		val o = to.coerceIn(0f, 1f)
		val untold = step <= 0f || step >= 1f
		told = !untold || told || (!offset.isNaN() && o != offset)
		offset = o
		first = if (untold) 1f else 1f - ease((o / step).coerceIn(0f, 1f))
	}

	/**
	 * Where between the stages the camera is: 0 off, 1 lock, 2 home. Waking, the way up from off is
	 * quick, then the step in goes at its own pace: as one move, a fingerprint's unlock from a dark
	 * screen took near three seconds to show the view.
	 */
	fun stageAt(now: Long): Float {
		val e = (now - start).toFloat()
		val wake = waking()
		if (e < wake) return from + (awoken() - from) * ease(e / wake)
		val a = awoken()
		val span = stageMs * abs(to - a)
		return a + (to - a) * if (span <= 0f) 1f else ease(((e - wake) / span).coerceIn(0f, 1f))
	}

	/** Where the quick part of a move up from off ends; for any other move, where it starts. */
	private fun awoken(): Float = if (to > from && from < 1f) min(to, 1f) else from

	/** The quick part's length, in ms: none for a move that does not start below the lock screen. */
	private fun waking(): Float = WAKE_MS * (awoken() - from)

	/** True while a stage move is under way: frames must come at the full rate. */
	fun moving(now: Long): Boolean = now - start < waking() + stageMs * abs(to - awoken())

	/** True while the camera breathes: slow frames are enough. */
	fun breathing(now: Long): Boolean = look.breath > 0f && !look.saving && stageAt(now) > 0f

	/** True while water, clouds or snow move: frames come steadily, though not at the full rate. */
	fun alive(now: Long): Boolean = (look.life || look.sky.moving) && !look.saving && stageAt(now) > 0f

	/** True while snow falls: it is the one thing alive that is quick. */
	fun snowing(now: Long): Boolean = look.sky.snow > 0f && alive(now)

	fun at(now: Long): Shot {
		val s = stageAt(now)
		val awake = min(1f, s)
		val home = max(0f, s - 1f)
		// the place's own measure: by a lake with a shore 60 m off, sways fit for a village kilometres away
		// raised and sank the near ground's crest over what is behind it
		val reach = min(1f, look.step / FULL_STEP)
		// in doubles: after weeks without a restart a float of seconds steps the breathing visibly
		val t = now / 1000.0
		val br = if (!look.saving) awake * look.breath else 0f
		// the lock screen's camera, aside and turned back so the summit stays where it is: a move of
		// T moves a point of disparity v by f T v / 10 pixels, a turn by f · degrees · π / 180
		val near = (1f - home) * look.close
		val aside = look.lockSide * near
		val back = aside * look.peak / 10f / 0.017453292f
		return Shot(
			tx = page * look.side * home + aside + sin(t * 0.7).toFloat() * 0.8f * br * reach,
			ty = (-DIP * home + sin(t * 0.5).toFloat() * 0.4f * br) * reach,
			tz = look.step * look.stepIn * home + (-OFF_BACK * (1f - awake) + sin(t * 0.37).toFloat() * 1.5f * br) * reach,
			yaw = page * look.turn * home + back + sin(t * 0.29).toFloat() * 0.08f * br,
			awake = awake,
			bloom = BLOOM * look.tune.glow * awake,
			life = if (look.life && !look.saving) awake else 0f,
			// flakes hanging in the air would look broken
			snow = if (look.saving) 0f else look.sky.snow * awake,
			sky = look.sky,
			grade = look.grade,
			home = home,
			zoom = look.lockZoom.pow(near),
			first = first,
			near = near,
			tune = look.tune,
		)
	}
}

/** A smooth start and a smooth stop. */
fun ease(x: Float): Float = if (x < 0.5f) 4f * x * x * x else 1f - (-2f * x + 2f).pow(3) / 2f
