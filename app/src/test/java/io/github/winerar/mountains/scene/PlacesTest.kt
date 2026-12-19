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
	}

	@Test
	fun everyFrameIsInTheAssets() {
		val assets = File("src/main/assets")
		for (p in PLACES) {
			for (set in listOfNotNull(p.id, p.lock?.id)) {
				assertTrue(p.depthAsset(set), File(assets, p.depthAsset(set)).isFile)
				for (t in Time.entries) {
					assertTrue(p.colorAsset(t, set), File(assets, p.colorAsset(t, set)).isFile)
					if (p.snowyTrees) assertTrue(p.snowyAsset(t, set), File(assets, p.snowyAsset(t, set)).isFile)
				}
			}
		}
	}
}
