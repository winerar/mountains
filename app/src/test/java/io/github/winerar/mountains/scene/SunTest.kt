package io.github.winerar.mountains.scene

import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Test
import java.time.Instant

class SunTest {
	private fun at(utc: String) = sunAt(Instant.parse(utc).toEpochMilli(), ZERMATT_LAT, ZERMATT_LON)

	@Test
	fun noonStandsAsHighAsTheSeasonAllows() {
		// 90° less the latitude, plus the sun's declination: +23.4° in June, -23.4° in December
		val june = at("2026-06-21T11:30:00Z")
		assertEquals(90 - ZERMATT_LAT + 23.43, june.elevation, 0.5)
		assertEquals(180.0, june.azimuth, 8.0)
		assertEquals(90 - ZERMATT_LAT - 23.43, at("2026-12-21T11:40:00Z").elevation, 0.5)
	}

	@Test
	fun theDayTurnsThroughItsFourLights() {
		assertEquals(Time.Night, timeOfSun(at("2026-12-21T01:00:00Z")))
		assertEquals(Time.Sunrise, timeOfSun(at("2026-12-21T07:15:00Z")))
		assertEquals(Time.Day, timeOfSun(at("2026-12-21T11:00:00Z")))
		assertEquals(Time.Evening, timeOfSun(at("2026-12-21T16:00:00Z")))
		assertEquals(Time.Twilight, timeOfSun(at("2026-12-21T16:35:00Z")))
		assertEquals(Time.Night, timeOfSun(at("2026-12-21T18:00:00Z")))
	}

	@Test
	fun theWinterSunRisesInTheSouthEastAndSetsInTheSouthWest() {
		val rise = at("2026-12-21T07:15:00Z")
		val set = at("2026-12-21T15:50:00Z")
		assertTrue(rise.azimuth in 115.0..135.0)
		assertTrue(set.azimuth in 225.0..245.0)
	}
}
