package io.github.winerar.mountains.scene

/** The light a frame was baked in: [Twilight] is the blue hour, [Night] dark with stars. */
enum class Time { Day, Sunrise, Evening, Twilight, Night }

/**
 * A view baked from the tools in this repository: one frame per [times], all from the same
 * camera, and one depth map they share. [peak] is the summit's disparity (10 m over its
 * distance), where the lock screen focuses. [step] and [side] are how far the camera
 * moves, in metres, on unlocking and across the home screens: less where the nearest
 * ground is close. [peakAt] is where the summit stands in the frame, x right and y up from
 * the centre, as shares of the frame's height. [lock], if any, is the lock screen's own view.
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
	val peakAt: Pair<Float, Float> = 0f to 0f,
	val lock: Lock? = null,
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

	/** The frame for [time]; [set] is this place's id, or its lock view's. */
	fun colorAsset(time: Time, set: String = id) = "frames/$set-${frame(time).name.lowercase()}.jpg"

	/** The frame for [time] with fresh snow on the trees. */
	fun snowyAsset(time: Time, set: String = id) = "frames/$set-${frame(time).name.lowercase()}-snowy.jpg"
	fun depthAsset(set: String = id) = "frames/$set-depth.png"
}

/**
 * The lock screen's view: frames of their own, baked from another spot with a longer lens, the
 * summit larger and seen from another side; the same times and snow as the place's. [vfov] is
 * their vertical field of view; [peak] the summit's disparity, where the lens focuses; [peakAt]
 * the summit in the frame, as [Place.peakAt]; [scale] how many times larger the summit looks
 * than from the place's own camera. Unlocking pulls back from it into the place's view: the
 * summits are laid over each other and the one view cross-fades into the other.
 */
data class Lock(
	val id: String,
	val vfov: Float,
	val peak: Float,
	val peakAt: Pair<Float, Float>,
	val scale: Float,
	val mist: Mist = Mist(0f, 0f, 0f, 0f),
)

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
		"zermatt", listOf(Time.Day, Time.Sunrise, Time.Evening, Time.Twilight, Time.Night), peak = 10f / 11_500f, step = 15f, side = 11f,
		mist = Mist(distance = 1_500f, y = 0.06f, height = 0.09f, amount = 0.85f),
		// the Vispa runs about 45 m below the camera and 600 m off: its ripples are small and far
		horizon = -0.089f, eye = 45f, snowyTrees = true, peakAt = -0.0009f to 0.2925f,
		// the lock screen: from above Findeln, 8.1 km off and further round to the east face, on a 20° lens
		lock = Lock("zermatt-lock", vfov = 20f, peak = 10f / 8_100f, peakAt = -0.0012f to 0.1231f, scale = 2.55f),
	),
	// the Riffelsee and its mirror: the shore is a few metres off, so the camera moves less;
	// mist rises from the Zermatt valley, hidden below the far shore
	Place(
		"riffelsee", listOf(Time.Day, Time.Sunrise, Time.Evening, Time.Twilight, Time.Night), peak = 10f / 7_300f, step = 2f, side = 2.1f,
		mist = Mist(distance = 3_000f, y = -0.066f, height = 0.045f, amount = 0.55f), horizon = -0.075f, eye = 1.8f,
		peakAt = 0.0008f to 0.1956f,
		// the lock screen: from the Gornergrat, 9.8 km off and 300 m higher, on an 18° lens
		lock = Lock("riffelsee-lock", vfov = 18f, peak = 10f / 9_760f, peakAt = 0.003f to 0.1225f, scale = 2.08f),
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
