package io.github.winerar.mountains.weather

import io.github.winerar.mountains.scene.Sky
import java.net.HttpURLConnection
import java.net.URL
import java.util.Locale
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
		"https://api.open-meteo.com/v1/forecast?latitude=%.1f&longitude=%.1f&current=weather_code,cloud_cover,visibility,wind_speed_10m",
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
		return Sky.of(code.toInt(), num("cloud_cover") ?: 0f, num("visibility") ?: 30_000f, num("wind_speed_10m") ?: 10f)
	}
}
