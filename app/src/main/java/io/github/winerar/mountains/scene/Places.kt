package io.github.winerar.mountains.scene

import kotlin.math.tan

/**
 * The light a frame was baked in: [Twilight] is the blue hour, [Night] dark with stars. [clouds]: the
 * cloud the scene has in any weather, as Sky.clouds: a few clouds to catch the low sun's colours.
 * The overcast ones have no sun on the land, under the same sky and its deck as their [clear] twin:
 * Sky.light chooses them.
 */
enum class Time(val clouds: Float, val clear: Time? = null) {
	Day(0f), Sunrise(0.35f), Evening(0.5f), Twilight(0f), Night(0f),
	Overcast(0f, Day), OvercastSunrise(0.35f, Sunrise), OvercastEvening(0.5f, Evening);

	/** This light once the clouds hide the sun; in the twilight and at night there is none to hide. */
	val sunless: Time get() = entries.firstOrNull { it.clear == this } ?: this
}

/**
 * A view baked from the tools in this repository: one frame per [times], all from the same
 * camera, and one depth map they share. [peak] is the summit's disparity (10 m over its
 * distance), where the lock screen focuses. [step] and [side] are how far the camera
 * moves, in metres, on unlocking and across the home screens: less where the nearest
 * ground is close. [peakAt] is where the summit stands in the frame, x right and y up from
 * the centre, as shares of the frame's height. The lock screen is the same frame closer:
 * magnified [lockZoom] times about the summit, which shows at [lockY] (a share of the
 * screen's height above its middle), from a camera [lockSide] metres to the side and turned
 * back onto the summit, so the slopes before it stand a little differently.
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
	/** A summer's view: what falls there is rain, not snow. */
	val summer: Boolean = false,
	val peakAt: Pair<Float, Float> = 0f to 0f,
	val lockZoom: Float = 1f,
	val lockY: Float = 0f,
	/** Where the lock screen has the summit across, as [peakAt]; its own place there if not given. */
	val lockX: Float? = null,
	val lockSide: Float = 0f,
	/** The camera's tilt up, in degrees, and how far its cloud deck's base is over it, in metres: as bake.json has them. */
	val pitch: Float = 0f,
	val deckAbove: Float = 3_000f,
	/** The rows of its cloud plans: the deck's height over the eye per metre ahead, at the bottom and the top. */
	val deckRows: Pair<Float, Float> = 0.015f to 0.5f,
	/** Land farther than this, in metres, stands behind the deck, whose clouds pass before it; 0 where the deck is over it all. */
	val behindDeck: Float = 0f,
	/** The vertical field of view its frames are baked with, in degrees. */
	val vfov: Float = 43.3f,
) {
	/**
	 * How far the camera turns across the home screens, in degrees each way: about as far as the frame's
	 * spare width allows (Parallax's 1.1), so a longer lens turns less.
	 */
	val turn: Float get() = TURN * tan(Math.toRadians(vfov / 2.0)).toFloat()

	/**
	 * The middle of the clock's face, as [peakAt]: over the summit, low enough that the digits'
	 * feet, a third of their height, stand behind it (the face's layout is Dial's).
	 */
	val clockAt: Pair<Float, Float> get() = peakAt.first to peakAt.second + 0.035f

	/**
	 * The frame for [time]; a place without a twilight shows its night, and one without a night or
	 * evening frame its sunrise.
	 */
	fun frame(time: Time): Time = when {
		time in times -> time
		time.clear != null -> frame(time.clear)
		time == Time.Twilight && Time.Night in times -> Time.Night
		time != Time.Day && Time.Sunrise in times -> Time.Sunrise
		else -> times.first()
	}

	fun colorAsset(time: Time) = "frames/$id-${frame(time).name.lowercase()}.jpg"

	/** The frame for [time] with fresh snow on the trees. */
	fun snowyAsset(time: Time) = "frames/$id-${frame(time).name.lowercase()}-snowy.jpg"
	val depthAsset get() = "frames/$id-depth.png"

	/** The cloud deck over the frame for [time], as blender/clouds.py and plan.py draw it. */
	fun cloudAsset(time: Time) = "frames/$id-${frame(time).let { it.clear ?: it }.name.lowercase()}-clouds.jpg"
}

/** How far across a cloud asset reaches, in metres: the deck's pattern repeats so (SPAN in blender/clouds.py). */
const val DECK_SPAN = 16_000f

/**
 * A band of valley mist drifting with the wind: it lies [distance] metres off and covers what is
 * farther; [y] is the band's middle and [height] its half height, as shares of the frame's height
 * above the centre; [amount] is how thick it is at its thickest.
 */
data class Mist(val distance: Float, val y: Float, val height: Float, val amount: Float)

/** A turn that moves the view by the same share of the frame through any lens: 4.2 degrees through 43.3. */
private const val TURN = 10.58f

/** The clock's face is this wide, as a share of the frame's height, and half as tall. */
const val CLOCK_W = 0.3f

val PLACES = listOf(
	// the north end of Zermatt in winter: the village, the forest, the Matterhorn 11.5 km off
	// mist hangs over the forest a couple of kilometres up the valley, in front of the mountain's foot
	Place(
		"zermatt", Time.entries, peak = 10f / 11_500f, step = 15f, side = 15.5f,
		mist = Mist(distance = 1_500f, y = 0.06f, height = 0.09f, amount = 0.85f),
		// the Vispa runs about 45 m below the camera and 600 m off: its ripples are small and far
		horizon = -0.089f, eye = 45f, snowyTrees = true, peakAt = -0.0009f to 0.2925f,
		// on the lock screen only the mountain and the slopes a few kilometres off show: the camera
		// stands aside; much further and the summit's edge doubles against the sky
		lockZoom = 1.8f, lockY = 0.12f, lockSide = -15f,
		pitch = 4.05f, deckAbove = 5_200f - 1_650f,
	),
	// the Riffelsee and its mirror: stones stand in the lake 20 m off, so the camera moves less;
	// mist rises from the Zermatt valley, hidden below the far shore
	Place(
		"riffelsee", Time.entries, peak = 10f / 7_300f, step = 1.5f, side = 1.2f,
		mist = Mist(distance = 3_000f, y = -0.066f, height = 0.045f, amount = 0.55f), horizon = -0.075f, eye = 1.8f,
		// the lake and its stones stay at the foot of the lock screen: a step aside
		// would tear them, so the camera only comes closer
		peakAt = 0.0008f to 0.1956f, lockZoom = 1.5f, lockY = 0.14f, lockSide = 0f,
		pitch = 3.18f, deckAbove = 5_200f - 2_758f,
	),
	// both Ararats in summer over the ponds of Armash: a longer lens, 43 km to the higher summit.
	// The reeds stand 25 m off, so the camera hardly moves; the clouds hang in a belt before the slopes
	Place(
		"ararat", Time.entries, peak = 10f / 42_900f, step = 0.5f, side = 0.4f,
		mist = Mist(distance = 25_000f, y = -0.02f, height = 0.03f, amount = 0.4f), horizon = -0.0195f, eye = 1.8f, summer = true,
		// the higher summit stands right of the middle; the lock screen comes to it
		peakAt = 0.152f to 0.155f, lockX = 0.05f, lockZoom = 1.4f, lockY = 0.12f, lockSide = 0f,
		pitch = 0.69f, deckAbove = 2_500f - 800f, deckRows = 0.03f to 0.34f, behindDeck = 25_000f, vfov = 34.3f,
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
