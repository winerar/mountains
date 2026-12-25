package io.github.winerar.mountains.gl

/** How large the scene is drawn, as a share of the most that shows, from step to step. */
private const val SMALLER = 0.85f

/** At its third step down the scene is soft enough to notice: no smaller. */
private const val STEPS = 2

/** So many frames too slow in a row are no hiccup, nor the chip still waking up. */
private const val LATE = 8

/** So many quick ones in a row, and the scene may try a step larger again: a chip starts a move from its sleep, slow. */
private const val EARLY = 90

/** How much of the time between frames the scene may take: the launcher and the system draw in the rest. */
private const val SHARE = 0.7f

/**
 * Keeps the frames coming in time: when the graphics chip takes too long over them, the scene is drawn
 * smaller and enlarged, as a slightly softer picture shows less than one that stutters. What a frame takes
 * is only known on the phone, and changes with the weather in it. One is for the moves, one for the slow frames
 * between them, which have the time to be sharp.
 */
class Pace {
	private var step = 0
	private var late = 0
	private var early = 0
	/** A larger scene was tried and was too slow. */
	private var tried = false
	private var grew = false

	/** What a frame takes, in ms, evened out over the last few; 0 before the first. */
	var ms = 0f
		private set

	/** How large to draw, as a share of the most that shows. */
	val size: Float get() { var s = 1f; repeat(step) { s *= SMALLER }; return s }

	/** One frame took the chip [took] ms, and they are to come each [period] ms. */
	fun frame(took: Float, period: Float) {
		ms = if (ms == 0f) took else ms + (took - ms) * 0.2f
		val most = period * SHARE
		late = if (took > most) late + 1 else 0
		early = if (took / (SMALLER * SMALLER) < most * 0.9f) early + 1 else 0
		if (late >= LATE && step < STEPS) {
			step++
			late = 0
			early = 0
			tried = grew
		} else if (early >= EARLY && step > 0 && !tried) {
			step--
			late = 0
			early = 0
			grew = true
		}
	}

	/** Another scene or weather, which may be easier. */
	fun reset() {
		step = 0
		late = 0
		early = 0
		tried = false
		grew = false
		ms = 0f
	}

	companion object {
		/** What the wallpaper's frames took when it was last seen, for the settings: the phone alone knows, and nobody can look inside it. */
		@Volatile
		var last: Told? = null
			private set

		fun tell(moving: Pace, resting: Pace) {
			if (moving.ms > 0f || resting.ms > 0f) last = Told(moving.ms, moving.size, resting.ms, resting.size)
		}
	}

	/** What a frame took, in ms, and how large it was drawn, in the moves and at rest; 0 ms where there was none. */
	class Told(val moving: Float, val movingSize: Float, val resting: Float, val restingSize: Float)
}
