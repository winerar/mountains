package io.github.winerar.mountains.scene

/**
 * The weather on screen, each 0 to 1: [clouds] over the sky, [fog] closing in the distance,
 * [snow] falling, [wind] ruffling the water and driving the clouds, [trees] the snow still on the
 * trees: 1 just after a snowfall, gone a couple of days on. Snow never falls from a clear sky:
 * where it falls, however lightly, the sky is overcast, and the distance greys.
 */
data class Sky(val clouds: Float = 0f, val fog: Float = 0f, val snow: Float = 0f, val wind: Float = 0.3f, val trees: Float = 0f) {
	init {
		require((snow == 0f || clouds >= OVERCAST) && fog >= SNOW_FOG * snow) { "snow from a clear sky" }
	}

	/** Anything drifting or falling: frames must keep coming. */
	val moving: Boolean get() = clouds > 0f || snow > 0f || fog > 0f

	/** How far the clouds' pattern goes in an hour, in whole lengths of it: hardly at all in a calm, over the screen in a couple of minutes in a gale. */
	val drift: Float get() = 1f + 9f * wind * wind

	/** The light of [time] under this much cloud, or in this thick a fog: once it hides the sun, the land has no sunlit side and no shadows. In the thick of it a day is a dark one. */
	fun light(time: Time): Time = when {
		time == Time.Day && (snow >= DARK_SNOW || fog >= DARK_FOG) -> Time.Storm
		clouds >= SUNLESS || fog >= SUNLESS -> time.sunless
		else -> time
	}

	companion object {
		private const val SUNLESS = 0.72f

		/** From here on it is dark enough by day for lamps: a steady fall, not a shower, or a real fog. */
		private const val DARK_SNOW = 0.6f
		private const val DARK_FOG = 0.8f

		/** The least cloud under any falling snow, and the least fog under it at its thickest. */
		const val OVERCAST = 0.9f
		const val SNOW_FOG = 0.3f

		/** A sky set by hand, on the settings' sliders: the trees as told, whatever falls. */
		fun of(clouds: Float, fog: Float, snow: Float, wind: Float = 0.3f, trees: Float = 0f): Sky =
			settled(clouds, fog, snow, wind, trees).copy(trees = trees.coerceIn(0f, 1f))

		/**
		 * The sky for a WMO weather code with the cloud cover (%), the visibility (m) and the
		 * wind (km/h), as weather services report them, and [trees], the snow left on the trees.
		 * The view keeps its own season: rain, drizzle and snow all fall as snow there, or in a summer's
		 * as rain, as heavy as they are.
		 */
		fun of(code: Int, cover: Float, visibility: Float, windKmh: Float, trees: Float = 0f): Sky {
			val snow = when (code) {
				51, 56, 61, 66, 71, 77 -> 0.35f
				53, 80, 85 -> 0.5f
				63, 73, 81 -> 0.65f
				55, 57, 65, 67, 75, 82, 86, 95, 96, 99 -> 1f
				else -> 0f
			}
			val fogged = code == 45 || code == 48
			val haze = ((8000f - visibility) / 7000f).coerceIn(0f, 1f)
			return settled(
				clouds = cover / 100f,
				fog = maxOf(haze, if (fogged) 0.85f else 0f),
				snow = snow,
				wind = windKmh / 40f,
				trees = trees,
			)
		}

		private fun settled(clouds: Float, fog: Float, snow: Float, wind: Float, trees: Float): Sky {
			val s = snow.coerceIn(0f, 1f)
			return Sky(
				clouds = maxOf(clouds, if (s > 0f) OVERCAST else 0f).coerceIn(0f, 1f),
				fog = maxOf(fog, SNOW_FOG * s).coerceIn(0f, 1f),
				snow = s,
				wind = wind.coerceIn(0f, 1f),
				// while it snows, it settles on the trees
				trees = maxOf(trees, s).coerceIn(0f, 1f),
			)
		}
	}
}
