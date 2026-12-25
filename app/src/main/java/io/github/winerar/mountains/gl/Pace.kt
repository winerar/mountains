package io.github.winerar.mountains.gl

/** How large the scene is drawn, as a share of the most that shows, from step to step. */
private const val SMALLER = 0.85f

/** At its third step down the scene is soft enough to notice: no smaller. */
private const val STEPS = 2

/** So many frames too slow in a row are no hiccup, nor the chip still waking up. */
private const val LATE = 8

/** How much of the time between frames the scene may take: the launcher and the system draw in the rest. */
private const val SHARE = 0.7f

/**
 * Keeps the frames coming in time: when the graphics chip takes too long over them, the scene is drawn
 * smaller and enlarged, as a slightly softer picture shows less than one that stutters. What a frame takes
 * is only known on the phone, and changes with the weather in it.
 */
class Pace {
	private var step = 0
	private var late = 0

	/** What a frame takes, in ms, evened out over the last few; 0 before the first. */
	var ms = 0f
		private set

	/** How large to draw, as a share of the most that shows. */
	val size: Float get() { var s = 1f; repeat(step) { s *= SMALLER }; return s }

	/** One frame took the chip [took] ms, and they are to come each [period] ms. */
	fun frame(took: Float, period: Float) {
		ms = if (ms == 0f) took else ms + (took - ms) * 0.2f
		late = if (took > period * SHARE) late + 1 else 0
		if (late < LATE || step == STEPS) return
		step++
		late = 0
	}

	/** Another scene or weather, which may be easier. */
	fun reset() {
		step = 0
		late = 0
		ms = 0f
	}

	/** Keeps for the settings what the wallpaper's frames took: the phone alone knows, and nobody can look inside it. */
	fun tell() {
		if (ms > 0f) last = ms to size
	}

	companion object {
		/** What a frame of the wallpaper took when it was last seen, in ms, and how large it was drawn; null before that. */
		@Volatile
		var last: Pair<Float, Float>? = null
			private set
	}
}
