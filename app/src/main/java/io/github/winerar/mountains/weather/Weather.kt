package io.github.winerar.mountains.weather

import io.github.winerar.mountains.scene.Sky
import java.net.HttpURLConnection
import java.net.URL
import java.util.Locale
import kotlin.math.exp
import kotlin.math.roundToInt

/**
 * The weather now, from Open-Meteo: free, no key. The request carries nothing but the
 * coordinates, rounded to a tenth of a degree, a town's worth. Call [fetch] off the main thread.
 */
object Weather {
	/** How long a reading stands before it is fetched again, in ms. */
	const val FRESH_MS = 30 * 60 * 1000L

	fun url(lat: Double, lon: Double): String = String.format(
		Locale.ROOT,
		"https://api.open-meteo.com/v1/forecast?latitude=%.1f&longitude=%.1f&current=weather_code,cloud_cover,visibility,wind_speed_10m" +
			"&hourly=precipitation&past_days=2&forecast_days=1",
		round(lat), round(lon),
	)

	/** A coordinate to a tenth of a degree, about 10 km: enough for the weather, not an address. */
	fun round(deg: Double): Double = (deg * 10).roundToInt() / 10.0

	fun fetch(lat: Double, lon: Double): Sky? = runCatching {
		val c = URL(url(lat, lon)).openConnection() as HttpURLConnection
		c.connectTimeout = 10_000
		c.readTimeout = 10_000
		c.setRequestProperty("User-Agent", "mountains-wallpaper")
		try {
			if (c.responseCode != 200) null else parse(c.inputStream.bufferedReader().use { it.readText() })
		} finally {
			c.disconnect()
		}
	}.getOrNull()

	/** The sky from the service's answer; null if the answer is not one. */
	fun parse(json: String): Sky? {
		val current = Regex("\"current\"\\s*:\\s*\\{([^}]*)\\}").find(json)?.groupValues?.get(1) ?: return null
		fun num(key: String) = Regex("\"$key\"\\s*:\\s*(-?[0-9.]+)").find(current)?.groupValues?.get(1)?.toFloatOrNull()
		val code = num("weather_code") ?: return null
		val now = Regex("\"time\"\\s*:\\s*\"([^\"]+)\"").find(current)?.groupValues?.get(1)
		return Sky.of(code.toInt(), num("cloud_cover") ?: 0f, num("visibility") ?: 30_000f, num("wind_speed_10m") ?: 10f, trees(json, now))
	}

	/** The snow left on the trees now, 0 to 1, from the last days' hourly precipitation, all of it taken as snow. */
	private fun trees(json: String, now: String?): Float {
		if (now == null) return 0f
		val hourly = Regex("\"hourly\"\\s*:\\s*\\{([^}]*)\\}").find(json)?.groupValues?.get(1) ?: return 0f
		fun list(key: String) = Regex("\"$key\"\\s*:\\s*\\[([^\\]]*)\\]").find(hourly)?.groupValues?.get(1)
			?.split(',')?.map { it.trim().trim('"') }
		val times = list("time") ?: return 0f
		val fell = list("precipitation")?.map { it.toFloatOrNull() ?: 0f } ?: return 0f
		// the hours up to now: the times are ISO, in the same zone, so they sort as strings
		val upTo = times.indexOfLast { it <= now }
		if (upTo < 0) return 0f
		return snowOnTrees(fell.take(upTo + 1))
	}

	/**
	 * The snow on the trees after these hours of precipitation (mm of water, about a centimetre of
	 * snow each): 3 mm whitens them, and it falls off within a day or two.
	 */
	fun snowOnTrees(mm: List<Float>): Float {
		var s = 0f
		for (m in mm) s = minOf(s * exp(-1f / TREE_SNOW_HOURS) + maxOf(m, 0f) / 3f, 1.5f)
		return s.coerceIn(0f, 1f)
	}

	/** How long the snow on the trees takes to fall to a third, in hours. */
	private const val TREE_SNOW_HOURS = 24f
}
