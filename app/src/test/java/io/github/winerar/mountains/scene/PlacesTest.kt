package io.github.winerar.mountains.scene

import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Test
import java.io.File

class PlacesTest {
	@Test
	fun theClockPicksTheLight() {
		assertEquals(Time.Night, timeAt(3 * 60))
		assertEquals(Time.Sunrise, timeAt(7 * 60))
		assertEquals(Time.Day, timeAt(12 * 60))
		assertEquals(Time.Evening, timeAt(18 * 60))
		assertEquals(Time.Twilight, timeAt(19 * 60 + 30))
		assertEquals(Time.Twilight, timeAt(6 * 60))
		assertEquals(Time.Night, timeAt(23 * 60))
		assertEquals(Time.Night, timeAt(24 * 60 + 3 * 60))
	}

	@Test
	fun aPlaceWithoutANightShowsItsSunrise() {
		val p = Place("x", listOf(Time.Day, Time.Sunrise), 0f, 0f, 0f, Mist(0f, 0f, 0f, 0f))
		assertEquals(Time.Sunrise, p.frame(Time.Night))
		assertEquals(Time.Sunrise, p.frame(Time.Evening))
		assertEquals(Time.Sunrise, p.frame(Time.Twilight))
		val q = p.copy(times = listOf(Time.Day, Time.Night))
		assertEquals(Time.Night, q.frame(Time.Twilight))
		assertEquals(Time.Day, p.frame(Time.Day))
		assertEquals(Time.Day, p.frame(Time.Overcast))
		assertEquals(Time.Day, p.frame(Time.Storm))
		assertEquals(Time.Overcast, p.copy(times = listOf(Time.Day, Time.Overcast)).frame(Time.Storm))
		assertEquals(Time.Sunrise, p.frame(Time.OvercastEvening))
	}

	@Test
	fun everyFrameIsInTheAssets() {
		val assets = File("src/main/assets")
		for (p in PLACES) {
			assertTrue(p.depthAsset, File(assets, p.depthAsset).isFile)
			for (t in Time.entries) for (f in listOfNotNull(p.colorAsset(t), p.cloudAsset(t), p.reedsAsset(t), if (p.snowyTrees) p.snowyAsset(t) else null)) assertTrue(f, File(assets, f).isFile)
		}
	}

	@Test fun `a clock near a line holds to it, the nearest of them`() {
		assertEquals(0f, snap(0.01f, 0.02f, 0f))
		assertEquals(null, snap(0.03f, 0.02f, 0f))
		assertEquals(0.3f, snap(0.29f, 0.2f, 0.1f, 0.3f))
	}
}
