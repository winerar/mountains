package io.github.winerar.mountains.motion

import io.github.winerar.mountains.scene.Sky
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test

class MotionTest {
	private val still = Look(step = 15f, side = 8f, breath = 0f, pages = 1f)

	@Test
	fun easeStartsAndStopsSoftly() {
		assertEquals(0f, ease(0f), 1e-6f)
		assertEquals(0.5f, ease(0.5f), 1e-6f)
		assertEquals(1f, ease(1f), 1e-6f)
		// slow at both ends: the first and last tenth move less than a tenth
		assertTrue(ease(0.1f) < 0.01f)
		assertTrue(1f - ease(0.9f) < 0.01f)
	}

	@Test
	fun unlockStepsIn() {
		val m = Motion(still)
		m.go(Stage.Lock, 0, jump = true)
		val lock = m.at(0)
		assertEquals(0f, lock.tz, 1e-4f)
		m.go(Stage.Home, 1000)
		assertTrue(m.moving(1000 + (STAGE_MS / 2).toLong()))
		val home = m.at(1000 + STAGE_MS.toLong())
		assertFalse(m.moving(1000 + STAGE_MS.toLong()))
		assertEquals(15f, home.tz, 1e-4f)
	}

	@Test
	fun wakingComesUpQuicklyThenStepsIn() {
		val m = Motion(still)
		m.go(Stage.Off, 0, jump = true)
		m.go(Stage.Home, 1000)
		assertEquals(1f, m.at(1000 + WAKE_MS.toLong()).awake, 1e-5f)
		assertTrue(m.moving(1000 + WAKE_MS.toLong() + STAGE_MS.toLong() / 2))
		assertFalse(m.moving(1000 + (WAKE_MS + STAGE_MS).toLong()))
		assertEquals(2f, m.stageAt(1000 + (WAKE_MS + STAGE_MS).toLong()), 1e-5f)
		// and the screen coming on to the lock screen alone is the quick part only
		m.go(Stage.Off, 5000, jump = true)
		m.go(Stage.Lock, 5000)
		assertFalse(m.moving(5000 + WAKE_MS.toLong()))
		assertEquals(1f, m.stageAt(5000 + WAKE_MS.toLong()), 1e-5f)
	}

	@Test
	fun screenOffIsDimAndFurtherBack() {
		val m = Motion(still)
		m.go(Stage.Off, 0, jump = true)
		val off = m.at(0)
		assertEquals(0f, off.awake, 1e-6f)
		assertTrue(off.tz < 0f)
	}

	@Test
	fun reversingHalfWayStartsFromWhereTheCameraIs() {
		val m = Motion(still)
		m.go(Stage.Lock, 0, jump = true)
		m.go(Stage.Home, 0)
		val half = STAGE_MS.toLong() / 2
		val mid = m.stageAt(half)
		m.go(Stage.Lock, half)
		assertEquals(mid, m.stageAt(half), 1e-5f)
	}

	@Test
	fun pagesTurnOnlyAtHome() {
		val m = Motion(still)
		m.go(Stage.Lock, 0, jump = true)
		m.scroll(1f, 0.25f)
		assertEquals(0f, m.at(0).tx, 1e-6f)
		m.go(Stage.Home, 0, jump = true)
		assertEquals(8f, m.at(0).tx, 1e-4f)
		m.look = still.copy(first = 0f, last = -1f)
		assertEquals(-8f, m.at(0).tx, 1e-4f)
		m.look = still.copy(pages = 0f)
		assertEquals(0f, m.at(0).tx, 1e-6f)
	}

	@Test
	fun anOffsetThatNeverMovesTurnsNothing() {
		val m = Motion(still)
		m.go(Stage.Home, 0, jump = true)
		m.scroll(0f)
		m.scroll(0f)
		assertEquals(0f, m.at(0).tx, 1e-6f)
		m.scroll(0.5f)
		m.scroll(1f)
		assertEquals(8f, m.at(0).tx, 1e-4f)
	}

	@Test
	fun theFirstScreenAloneIsFirst() {
		val m = Motion(still)
		m.go(Stage.Home, 0, jump = true)
		assertEquals(1f, m.at(0).first, 1e-6f)
		m.scroll(0.125f, 0.25f)
		assertEquals(0.5f, m.at(0).first, 1e-6f)
		m.scroll(0.25f, 0.25f)
		assertEquals(0f, m.at(0).first, 1e-6f)
		m.look = still.copy(pages = 0f)
		m.scroll(0.5f, 0.25f)
		assertEquals(0f, m.at(0).first, 1e-6f)
		// no step, or one screen: the launcher's offset says nothing
		m.scroll(0.5f, 0f)
		assertEquals(1f, m.at(0).first, 1e-6f)
		m.scroll(0.5f, 1f)
		assertEquals(1f, m.at(0).first, 1e-6f)
	}

	@Test
	fun lifeRunsWhileAwakeAndStopsWithTheScreen() {
		val m = Motion(still.copy(life = true))
		m.go(Stage.Lock, 0, jump = true)
		assertTrue(m.alive(0))
		assertEquals(1f, m.at(0).life, 1e-6f)
		assertEquals(0f, m.at(0).snow, 1e-6f)
		m.go(Stage.Off, 0, jump = true)
		assertFalse(m.alive(0))
		assertEquals(0f, m.at(0).life, 1e-6f)
		m.look = still
		m.go(Stage.Home, 0, jump = true)
		assertFalse(m.alive(0))
		m.look = still.copy(sky = Sky.of(clouds = 0f, fog = 0f, snow = 0.7f))
		assertTrue(m.alive(0))
		assertEquals(0.7f, m.at(0).snow, 1e-6f)
	}

	@Test
	fun theLockScreenIsCloserAndAsideTheHomeScreenNot() {
		val m = Motion(still.copy(lockZoom = 1.8f, lockSide = -40f, peak = 10f / 11_500f))
		m.go(Stage.Lock, 0L, jump = true)
		val lock = m.at(0L)
		assertEquals(1.8f, lock.zoom, 1e-4f)
		assertEquals(-40f, lock.tx, 1e-4f)
		// turned back onto the summit: the turn's shift cancels the side step's at the summit's depth
		assertEquals(lock.tx * (10f / 11_500f) / 10f, lock.yaw * 0.017453292f, 1e-6f)
		m.go(Stage.Home, 0L, jump = true)
		val home = m.at(0L)
		assertEquals(1f, home.zoom, 1e-4f)
		assertEquals(0f, home.yaw, 1e-4f)
	}

	@Test
	fun savingTheBatteryStandsStillButStillAnswers() {
		val m = Motion(still.copy(breath = 1f, life = true, sky = Sky(clouds = 1f, fog = 1f, snow = 1f)))
		m.go(Stage.Lock, 0, jump = true)
		assertTrue(m.alive(10_000) && m.breathing(10_000) && m.snowing(10_000))
		m.look = m.look.copy(saving = true)
		assertFalse(m.alive(10_000) || m.breathing(10_000) || m.snowing(10_000))
		val a = m.at(10_000)
		val b = m.at(17_000)
		assertEquals(a.tx, b.tx, 0f)
		assertEquals(a.ty, b.ty, 0f)
		assertEquals(a.tz, b.tz, 0f)
		assertEquals(a.yaw, b.yaw, 0f)
		assertEquals(0f, a.life, 0f)
		assertEquals(0f, m.at(10_000).snow, 0f)
		m.go(Stage.Home, 20_000)
		assertTrue(m.moving(20_000 + (STAGE_MS / 2).toLong()))
	}
}
