package io.github.winerar.mountains

import io.github.winerar.mountains.scene.CLOCK_Y

/** A setting on a slider: from [min] to [max], [usual] until moved. */
enum class Level(val min: Float, val max: Float, val usual: Float) {
	/** The weather by hand, as Sky has it. */
	Clouds(0f, 1f, 0f), Fog(0f, 1f, 0f), Fall(0f, 1f, 0f), Wind(0f, 1f, 0.3f), Trees(0f, 1f, 0f),

	/** The valley's own mist, a share of the place's. */
	Mist(0f, 1f, 1f),

	/** When the sunrise and the evening begin, in minutes after midnight. */
	Sunrise(240f, 600f, 390f), Evening(900f, 1230f, 1050f),

	/** The camera: its breathing, the pages' turn, the step in on unlocking, how fast, and how close the lock screen is. */
	Breath(0f, 1.5f, 1f), Turn(0f, 1f, 1f), Step(0f, 1f, 1f), Speed(0.5f, 2f, 1f), Close(0f, 1f, 1f),

	/** The colours: see Tune. */
	Brightness(-1f, 1f, 0f), Contrast(-1f, 1f, 0f), Saturation(-1f, 1f, 0f), Warmth(-1f, 1f, 0f),
	LookAmount(0f, 1f, 1f), Glow(0f, 2f, 1f), Vignette(0f, 0.6f, 0.25f), Grain(0f, 0.1f, 0.02f),

	/** The clock: its size, up to what fits across a phone, how solid its ink is, and where its middle is, as CLOCK_Y. */
	ClockSize(0.35f, 1.2f, 1f), ClockInk(0.3f, 1f, 1f), ClockX(-0.3f, 0.3f, 0f), ClockY(-0.42f, 0.42f, CLOCK_Y),
}
