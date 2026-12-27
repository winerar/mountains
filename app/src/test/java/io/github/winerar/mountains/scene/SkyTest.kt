package io.github.winerar.mountains.scene

import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertThrows
import org.junit.Assert.assertTrue
import org.junit.Test

class SkyTest {
	@Test
	fun snowNeverFallsFromAClearSky() {
		val s = Sky.of(clouds = 0f, fog = 0f, snow = 0.7f)
		assertTrue(s.clouds >= Sky.OVERCAST)
		assertTrue(s.fog > 0f)
		// a service may say snow with a clear sky; the sky is clouded all the same
		val w = Sky.of(code = 75, cover = 0f, visibility = 30_000f, windKmh = 10f)
		assertEquals(1f, w.snow, 1e-6f)
		assertTrue(w.clouds >= Sky.OVERCAST)
		assertThrows(IllegalArgumentException::class.java) { Sky(clouds = 0f, snow = 0.5f) }
	}

	@Test
	fun theHarderItBlowsTheFasterTheCloudsGo() {
		assertEquals(1f, Sky(wind = 0f).drift, 1e-6f)
		assertTrue(Sky(wind = 0.3f).drift < 2f)
		assertTrue(Sky(wind = 0.77f).drift > 3 * Sky(wind = 0.3f).drift)
	}

	@Test
	fun theWeatherCodesReadAsSkies() {
		val clear = Sky.of(0, 5f, 40_000f, 8f)
		assertEquals(0f, clear.fog, 1e-6f)
		assertEquals(0f, clear.snow, 1e-6f)
		assertEquals(0.2f, clear.wind, 1e-6f)
		assertEquals(0.85f, Sky.of(45, 100f, 20_000f, 0f).fog, 1e-6f)
		assertTrue(Sky.of(3, 100f, 30_000f, 0f).clouds == 1f)
		// it is always winter here: rain falls as snow, as heavy as the rain, and whitens the trees
		val rain = Sky.of(63, 80f, 9_000f, 20f)
		assertEquals(0.65f, rain.snow, 1e-6f)
		assertTrue(rain.clouds >= Sky.OVERCAST)
		assertTrue(rain.fog >= Sky.SNOW_FOG * rain.snow)
		assertEquals(0.65f, rain.trees, 1e-6f)
		// thick haze is fog too
		assertTrue(Sky.of(1, 20f, 1_000f, 0f).fog == 1f)
	}

	@Test
	fun anOvercastDayHasNoSunOnTheLand() {
		assertEquals(Time.Overcast, Sky.of(3, 100f, 30_000f, 0f).light(Time.Day))
		assertEquals(Time.Overcast, Sky.of(clouds = 0f, fog = 0f, snow = 0.5f).light(Time.Day))
		// heavy snow or a real fog: a dark day, but a morning is a morning
		assertEquals(Time.Storm, Sky.of(clouds = 0f, fog = 0f, snow = 0.7f).light(Time.Day))
		assertEquals(Time.Storm, Sky.of(45, 100f, 20_000f, 0f).light(Time.Day))
		assertEquals(Time.OvercastSunrise, Sky.of(clouds = 0f, fog = 0f, snow = 0.7f).light(Time.Sunrise))
		// between a few clouds there is sun
		assertEquals(Time.Day, Sky.of(clouds = 0.55f, fog = 0f, snow = 0f).light(Time.Day))
		assertEquals(Time.OvercastEvening, Sky.of(3, 100f, 30_000f, 0f).light(Time.Evening))
		assertEquals(Time.OvercastSunrise, Sky.of(3, 100f, 30_000f, 0f).light(Time.Sunrise))
		// no sun to hide
		assertEquals(Time.Night, Sky.of(3, 100f, 30_000f, 0f).light(Time.Night))
	}

	@Test
	fun onlyCloudsAndSnowKeepFramesComing() {
		assertFalse(Sky().moving)
		assertFalse(Sky.of(clouds = 0f, fog = 0f, snow = 0f).moving)
		assertTrue(Sky.of(clouds = 0f, fog = 0.35f, snow = 0f).moving)
		assertTrue(Sky.of(clouds = 0.55f, fog = 0f, snow = 0f).moving)
	}
}
