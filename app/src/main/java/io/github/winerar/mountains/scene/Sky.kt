package io.github.winerar.mountains.scene

/**
 * The weather on screen, each 0 to 1: [clouds] over the sky, [fog] closing in the distance,
 * [snow] falling, [wind] ruffling the water and driving the clouds. Snow never falls from a
 * clear sky: where it falls, the sky is overcast and the distance greys.
 */
data class Sky(val clouds: Float = 0f, val fog: Float = 0f, val snow: Float = 0f, val wind: Float = 0.3f) {
	init {
		require(clouds >= OVERCAST * snow && fog >= SNOW_FOG * snow) { "snow from a clear sky" }
	}

	/** Anything drifting or falling: frames must keep coming. */
	val moving: Boolean get() = clouds > 0f || snow > 0f

	companion object {
		/** The least cloud and fog under falling snow, at its thickest. */
		const val OVERCAST = 0.95f
		const val SNOW_FOG = 0.3f

		/** A sky built from the settings' switches. */
		fun of(clouds: Boolean, fog: Boolean, snow: Boolean): Sky = settled(
			clouds = if (clouds) 0.55f else 0f,
			fog = if (fog) 0.35f else 0f,
			snow = if (snow) 0.7f else 0f,
			wind = 0.3f,
		)

		/**
		 * The sky for a WMO weather code with the cloud cover (%), the visibility (m) and the
		 * wind (km/h), as weather services report them. Rain is drawn as low cloud and mist.
		 */
		fun of(code: Int, cover: Float, visibility: Float, windKmh: Float): Sky {
			val snow = when (code) {
				71 -> 0.35f; 73 -> 0.65f; 75 -> 1f; 77 -> 0.3f; 85 -> 0.5f; 86 -> 1f
				else -> 0f
			}
			val rain = code in 51..67 || code in 80..82 || code >= 95
			val fogged = code == 45 || code == 48
			val haze = ((8000f - visibility) / 7000f).coerceIn(0f, 1f)
			return settled(
				clouds = maxOf(cover / 100f, if (rain) 1f else 0f),
				fog = maxOf(haze, if (fogged) 0.85f else 0f, if (rain) 0.35f else 0f),
				snow = snow,
				wind = windKmh / 40f,
			)
		}

		private fun settled(clouds: Float, fog: Float, snow: Float, wind: Float): Sky {
			val s = snow.coerceIn(0f, 1f)
			return Sky(
				clouds = maxOf(clouds, OVERCAST * s).coerceIn(0f, 1f),
				fog = maxOf(fog, SNOW_FOG * s).coerceIn(0f, 1f),
				snow = s,
				wind = wind.coerceIn(0f, 1f),
			)
		}
	}
}
