package io.github.winerar.mountains.update

import org.junit.Assert.assertEquals
import org.junit.Test

class PlanTest {
	private fun plan(code: Int = 9, auto: Boolean = true, own: Boolean = true, tried: Int = 0, told: Int = 0, free: Boolean = true, inUse: Boolean = false) =
		Plan.of(code, 8, auto, own, tried, told, free, inUse)

	@Test
	fun installsOnlyWhereNobodyIsAsked() {
		assertEquals(Plan.Install, plan())
		assertEquals(Plan.Tell, plan(own = false))
		assertEquals(Plan.Tell, plan(auto = false))
	}

	@Test
	fun nothingNewNothingDone() {
		assertEquals(Plan.Nothing, plan(code = 8))
		assertEquals(Plan.Nothing, plan(code = 7, own = false))
	}

	@Test
	fun oneTryAndOneWordForARelease() {
		assertEquals(Plan.Tell, plan(tried = 9))
		assertEquals(Plan.Nothing, plan(tried = 9, told = 9))
		assertEquals(Plan.Install, plan(code = 10, tried = 9, told = 9))
	}

	@Test
	fun waitsForAFreeNetworkAndAPhoneAtRest() {
		assertEquals(Plan.Later, plan(free = false))
		assertEquals(Plan.Later, plan(inUse = true))
		// telling costs nothing and disturbs nothing
		assertEquals(Plan.Tell, plan(own = false, free = false, inUse = true))
	}

	@Test
	fun theJournalKeepsItsLastLines() {
		var s = ""
		for (i in 1..Journal.LINES + 5) s = Journal.keep(s, "line $i\nmore")
		assertEquals(Journal.LINES, s.lines().size)
		assertEquals("line 6 more", s.lines().first())
	}
}
