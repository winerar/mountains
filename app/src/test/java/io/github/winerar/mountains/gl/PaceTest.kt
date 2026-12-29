package io.github.winerar.mountains.gl

import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Test

class PaceTest {
	@Test
	fun slowFramesAreDrawnSmaller() {
		val p = Pace(0.7f)
		repeat(100) { p.frame(8f, 16.7f) }
		assertEquals(1f, p.size, 0f)
		// a hiccup is none
		repeat(5) { p.frame(30f, 16.7f) }
		p.frame(8f, 16.7f)
		repeat(5) { p.frame(30f, 16.7f) }
		assertEquals(1f, p.size, 0f)
		repeat(8) { p.frame(30f, 16.7f) }
		assertTrue(p.size < 1f)
		// never down to a blur
		repeat(1000) { p.frame(30f, 16.7f) }
		assertTrue(p.size > 0.7f)
		p.reset()
		assertEquals(1f, p.size, 0f)
	}

	@Test
	fun aSlowStartIsForgivenOnce() {
		val p = Pace(0.7f)
		repeat(8) { p.frame(14f, 16.7f) }
		assertTrue(p.size < 1f)
		repeat(100) { p.frame(5f, 16.7f) }
		assertEquals(1f, p.size, 0f)
		// too slow again: it stays small, not in and out of focus
		repeat(8) { p.frame(14f, 16.7f) }
		repeat(1000) { p.frame(5f, 16.7f) }
		assertTrue(p.size < 1f)
	}

	@Test
	fun whatIsTooSlowForAMoveIsQuickEnoughAtRest() {
		val p = Pace(0.7f)
		repeat(100) { p.frame(25f, 50f) }
		assertEquals(1f, p.size, 0f)
		assertEquals(25f, p.ms, 0.01f)
	}

	@Test
	fun aChipThatIdlesAtRestKeepsTheViewSharp() {
		// about what a Xiaomi 14 told of a calm view drawn twenty times a second
		val p = Pace(0.9f)
		repeat(100) { p.frame(36f, 49f) }
		assertEquals(1f, p.size, 0f)
		// one that would come late is still drawn smaller
		repeat(8) { p.frame(48f, 49f) }
		assertTrue(p.size < 1f)
	}
}
