package io.github.winerar.mountains.weather

import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

class WeatherTest {
	// an answer as Open-Meteo gives it
	private val answer = """{"latitude":46.02,"longitude":7.76,"generationtime_ms":0.05,"utc_offset_seconds":0,
		"current_units":{"time":"iso8601","interval":"seconds","weather_code":"wmo code","cloud_cover":"%","visibility":"m","wind_speed_10m":"km/h"},
		"current":{"time":"2026-12-16T10:45","interval":900,"weather_code":73,"cloud_cover":100,"visibility":2400.0,"wind_speed_10m":12.5}}"""

	// a clear morning after a night's snowfall, the hours after now still to come
	private val after = """{"current":{"time":"2026-12-16T10:45","interval":900,"weather_code":0,"cloud_cover":5,"visibility":30000.0,"wind_speed_10m":5.0},
		"hourly_units":{"time":"iso8601","precipitation":"mm"},
		"hourly":{"time":["2026-12-16T07:00","2026-12-16T08:00","2026-12-16T09:00","2026-12-16T10:00","2026-12-16T11:00","2026-12-16T12:00"],
		"precipitation":[2.1,1.4,0.00,0.00,null,9.0]}}"""

	@Test
	fun readsTheCurrentWeather() {
		val sky = Weather.parse(answer)!!
		assertEquals(0.65f, sky.snow, 1e-6f)
		assertEquals(1f, sky.clouds, 1e-6f)
		assertEquals((8000f - 2400f) / 7000f, sky.fog, 1e-6f)
		assertEquals(12.5f / 40f, sky.wind, 1e-6f)
	}

	@Test
	fun snowStaysOnTheTreesAfterItStops() {
		val sky = Weather.parse(after)!!
		assertEquals(0f, sky.snow, 1e-6f)
		// 3.5 cm in the night, two hours of frost since: the trees are still white; the snow due at noon is not counted
		assertTrue(sky.trees > 0.9f)
		assertTrue(sky.trees <= 1f)
	}

	@Test
	fun theTreesShakeTheSnowOffInADayOrTwo() {
		val oneDay = Weather.snowOnTrees(listOf(3f) + List(24) { 0f })
		val twoDays = Weather.snowOnTrees(listOf(3f) + List(48) { 0f })
		assertTrue(oneDay in 0.3f..0.45f)
		assertTrue(twoDays < 0.15f)
		assertEquals(0f, Weather.snowOnTrees(List(48) { 0f }), 1e-6f)
	}

	@Test
	fun withoutTheHoursTheTreesAreBare() {
		assertEquals(0f, Weather.parse(answer.replace("73", "0"))!!.trees, 1e-6f)
		// while it snows, the trees whiten however little fell before
		assertEquals(0.65f, Weather.parse(answer)!!.trees, 1e-6f)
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
			"https://api.open-meteo.com/v1/forecast?latitude=55.8&longitude=37.6&current=weather_code,cloud_cover,visibility,wind_speed_10m" +
				"&hourly=precipitation&past_days=2&forecast_days=1",
			url,
		)
		assertFalse(url.contains("55.75"))
	}
}
