package io.github.winerar.mountains.scene

/** The light a frame was baked in: [Twilight] is the blue hour, [Night] dark with stars. */
enum class Time { Day, Sunrise, Evening, Twilight, Night }

/**
 * A view baked from the tools in this repository: one frame per [times], all from the same
 * camera, and one depth map they share. [peak] is the summit's disparity (10 m over its
 * distance), where the lock screen focuses. [step] and [side] are how far the camera
 * moves, in metres, on unlocking and across the home screens: less where the nearest
 * ground is close.
 */
data class Place(
	val id: String,
	val times: List<Time>,
	val peak: Float,
	val step: Float,
	val side: Float,
	val mist: Mist,
	/** Where still water's horizon (its mirror line) is, as a share of the frame's height above the centre. */
	val horizon: Float = 0f,
	/** How high the camera stands over that water, in metres: the lens blurs the water by its own distance. */
	val eye: Float = 0f,
	/** Whether each frame has a twin baked with fresh snow on the trees, mixed in as the weather says. */
	val snowyTrees: Boolean = false,
) {
	/**
	 * The frame for [time]; a place without a twilight shows its night, and one without a night or
	 * evening frame its sunrise.
	 */
	fun frame(time: Time): Time = when {
		time in times -> time
		time == Time.Twilight && Time.Night in times -> Time.Night
		time != Time.Day && Time.Sunrise in times -> Time.Sunrise
		else -> times.first()
	}

	fun colorAsset(time: Time) = "frames/$id-${frame(time).name.lowercase()}.jpg"

	/** The frame for [time] with fresh snow on the trees. */
	fun snowyAsset(time: Time) = "frames/$id-${frame(time).name.lowercase()}-snowy.jpg"
	val depthAsset get() = "frames/$id-depth.png"
}

/**
 * A band of valley mist drifting with the wind: it lies [distance] metres off and covers what is
 * farther; [y] is the band's middle and [height] its half height, as shares of the frame's height
 * above the centre; [amount] is how thick it is at its thickest.
 */
data class Mist(val distance: Float, val y: Float, val height: Float, val amount: Float)

/** Every frame is baked with this vertical field of view, whatever its size. */
const val VFOV_DEGREES = 43.3f

val PLACES = listOf(
	// the north end of Zermatt in winter: the village, the forest, the Matterhorn 11.5 km off
	// mist hangs over the forest a couple of kilometres up the valley, in front of the mountain's foot
	Place(
		"zermatt", listOf(Time.Day, Time.Sunrise, Time.Evening, Time.Twilight, Time.Night), peak = 10f / 11_500f, step = 15f, side = 8f,
		mist = Mist(distance = 1_500f, y = 0.06f, height = 0.09f, amount = 0.85f),
		// the Vispa runs about 45 m below the camera and 600 m off: its ripples are small and far
		horizon = -0.089f, eye = 45f, snowyTrees = true,
	),
	// the Riffelsee and its mirror: the shore is a few metres off, so the camera moves less;
	// mist rises from the Zermatt valley, hidden below the far shore
	Place(
		"riffelsee", listOf(Time.Day, Time.Sunrise, Time.Evening, Time.Twilight, Time.Night), peak = 10f / 7_300f, step = 2f, side = 1.5f,
		mist = Mist(distance = 3_000f, y = -0.066f, height = 0.045f, amount = 0.55f), horizon = -0.075f, eye = 1.8f,
	),
)

fun place(id: String?): Place = PLACES.firstOrNull { it.id == id } ?: PLACES.first()

/**
 * The light for a moment of the day, in minutes after midnight. Morning and evening differ: the
 * Matterhorn faces the morning sun, and the evening sun sets behind it.
 */
fun timeAt(minutes: Int): Time = when (minutes.mod(24 * 60)) {
	in 0 until DAWN -> Time.Night
	in DAWN until SUNRISE -> Time.Twilight
	in SUNRISE until MORNING -> Time.Sunrise
	in MORNING until EVENING -> Time.Day
	in EVENING until DUSK -> Time.Evening
	in DUSK until NIGHT -> Time.Twilight
	else -> Time.Night
}

private const val DAWN = 5 * 60 + 30
private const val SUNRISE = 6 * 60 + 30
private const val MORNING = 8 * 60
private const val EVENING = 17 * 60 + 30
private const val DUSK = 19 * 60
private const val NIGHT = 20 * 60 + 30
