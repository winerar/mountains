package io.github.winerar.mountains.scene

import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertThrows
import org.junit.Assert.assertTrue
import org.junit.Test

class SkyTest {
	@Test
	fun snowNeverFallsFromAClearSky() {
		val s = Sky.of(clouds = false, fog = false, snow = true)
		assertTrue(s.clouds >= 0.95f * s.snow)
		assertTrue(s.fog > 0f)
		// a service may say snow with a clear sky; the sky is clouded all the same
		val w = Sky.of(code = 75, cover = 0f, visibility = 30_000f, windKmh = 10f)
		assertEquals(1f, w.snow, 1e-6f)
		assertTrue(w.clouds >= 0.95f)
		assertThrows(IllegalArgumentException::class.java) { Sky(clouds = 0f, snow = 0.5f) }
	}

	@Test
	fun theWeatherCodesReadAsSkies() {
		val clear = Sky.of(0, 5f, 40_000f, 8f)
		assertEquals(0f, clear.fog, 1e-6f)
		assertEquals(0f, clear.snow, 1e-6f)
		assertEquals(0.2f, clear.wind, 1e-6f)
		assertEquals(0.85f, Sky.of(45, 100f, 20_000f, 0f).fog, 1e-6f)
		assertTrue(Sky.of(3, 100f, 30_000f, 0f).clouds == 1f)
		// rain is drawn as low cloud and mist, without drops
		val rain = Sky.of(63, 80f, 9_000f, 20f)
		assertEquals(1f, rain.clouds, 1e-6f)
		assertEquals(0f, rain.snow, 1e-6f)
		assertTrue(rain.fog >= 0.35f)
		// thick haze is fog too
		assertTrue(Sky.of(1, 20f, 1_000f, 0f).fog == 1f)
	}

	@Test
	fun onlyCloudsAndSnowKeepFramesComing() {
		assertFalse(Sky().moving)
		assertFalse(Sky.of(clouds = false, fog = true, snow = false).moving)
		assertTrue(Sky.of(clouds = true, fog = false, snow = false).moving)
	}
}
