package io.github.winerar.mountains.weather

import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Test

class WeatherTest {
	// an answer as Open-Meteo gives it
	private val answer = """{"latitude":46.02,"longitude":7.76,"generationtime_ms":0.05,"utc_offset_seconds":0,
		"current_units":{"time":"iso8601","interval":"seconds","weather_code":"wmo code","cloud_cover":"%","visibility":"m","wind_speed_10m":"km/h"},
		"current":{"time":"2026-12-16T10:45","interval":900,"weather_code":73,"cloud_cover":100,"visibility":2400.0,"wind_speed_10m":12.5}}"""

	@Test
	fun readsTheCurrentWeather() {
		val sky = Weather.parse(answer)!!
		assertEquals(0.65f, sky.snow, 1e-6f)
		assertEquals(1f, sky.clouds, 1e-6f)
		assertEquals((8000f - 2400f) / 7000f, sky.fog, 1e-6f)
		assertEquals(12.5f / 40f, sky.wind, 1e-6f)
	}

	@Test
	fun aBrokenAnswerIsNoWeather() {
		assertNull(Weather.parse("{\"error\":true,\"reason\":\"bad\"}"))
		assertNull(Weather.parse("<html>"))
	}

	@Test
	fun theRequestCarriesOnlyATownsWorthOfPlace() {
		val url = Weather.url(55.75583, 37.61730)
		assertEquals(
			"https://api.open-meteo.com/v1/forecast?latitude=55.8&longitude=37.6&current=weather_code,cloud_cover,visibility,wind_speed_10m",
			url,
		)
		assertFalse(url.contains("55.75"))
	}
}
