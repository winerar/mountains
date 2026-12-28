package io.github.winerar.mountains.scene

import kotlin.math.abs
import kotlin.math.tan

/**
 * The light a frame was baked in: [Twilight] is the blue hour, [Night] dark with stars. [clouds]: the
 * cloud the scene has in any weather, as Sky.clouds: a few clouds to catch the low sun's colours.
 * The overcast ones have no sun on the land, under the same sky and its deck as their [clear] twin:
 * Sky.light chooses them.
 */
enum class Time(val clouds: Float, val clear: Time? = null) {
	Day(0f), Sunrise(0.35f), Evening(0.5f), Twilight(0f), Night(0f),
	Overcast(0f, Day), OvercastSunrise(0.35f, Sunrise), OvercastEvening(0.5f, Evening),
	/** An overcast noon so dark with snow or fog that the houses have their lights on; mornings and evenings have them anyway. */
	Storm(0f, Day);

	/** What an overcast's light is at this hour: a cold, clear morning with a rosy gap, a plain noon, a dark evening burning low. */
	val gloom: Gloom get() = when (this) {
		Sunrise, OvercastSunrise -> Gloom(Rgb(1f, 0.74f, 0.66f), 0.7f, Rgb(1f, 1.03f, 1.1f))
		Evening, OvercastEvening -> Gloom(Rgb(0.95f, 0.5f, 0.28f), 0.85f, Rgb(0.7f, 0.67f, 0.74f))
		Day, Overcast, Storm -> Gloom(Rgb(1f, 1f, 1f), 0f, Rgb(1.06f, 1.06f, 1.06f))
		Twilight, Night -> Gloom(Rgb(1f, 1f, 1f), 0f, Rgb(1f, 1f, 1f))
	}

	/** This light once the clouds hide the sun; in the twilight and at night there is none to hide. */
	val sunless: Time get() = entries.firstOrNull { it.clear == this } ?: this
}

data class Rgb(val r: Float, val g: Float, val b: Float)

/** An overcast's light: the sun's colour [low] in the gap over the horizon, how strong, and the [tint] of all the rest. */
data class Gloom(val low: Rgb, val strength: Float, val tint: Rgb)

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
	/** The disparity of the reeds that stand near, at the frame's left and right: a layer of their own, to sway in the wind. */
	val reeds: Pair<Float, Float>? = null,
	/** Where the camera looks on the first home screen and on the last, as shares of [turn] and [side]: -1 to the right, 1 to the left. */
	val pages: Pair<Float, Float> = -1f to 1f,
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
	/**
	 * Where the frame's sky tells how light the clouds and the fog are, as a share of its height above the
	 * centre. A camera tilted far up has the dark top of the sky there, and wants it lower.
	 */
	val skyAt: Float = 0.35f,
	/** How much light cloudy water gives back itself, against a whole mirror's; 0 clear water. */
	val murk: Float = 0f,
	/** The wind smears the lake's mirror in the frame: no outline in it is sharp. */
	val smeared: Boolean = false,
) {
	/**
	 * How far the camera turns across the home screens, in degrees each way: about as far as the frame's
	 * spare width allows (Parallax's 1.1), so a longer lens turns less.
	 */
	val turn: Float get() = TURN * tan(Math.toRadians(vfov / 2.0)).toFloat()

	/**
	 * The frame for [time]; a place without a twilight shows its night, and one without a night or
	 * evening frame its sunrise.
	 */
	fun frame(time: Time): Time = when {
		time in times -> time
		// nobody lives there
		time == Time.Storm -> frame(Time.Overcast)
		time.clear != null -> frame(time.clear)
		time == Time.Twilight && Time.Night in times -> Time.Night
		time != Time.Day && Time.Sunrise in times -> Time.Sunrise
		else -> times.first()
	}

	fun colorAsset(time: Time) = "frames/$id-${frame(time).name.lowercase()}.jpg"

	/** The frame for [time] with fresh snow on the trees. */
	fun snowyAsset(time: Time) = "frames/$id-${frame(time).name.lowercase()}-snowy.jpg"
	/** The near reeds in the frame for [time]. */
	fun reedsAsset(time: Time) = reeds?.let { "frames/$id-${frame(time).name.lowercase()}-reeds.webp" }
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

/**
 * How high over the screen's middle the middle of the clock's face is until it is moved, as a share of the
 * frame's height, the same in every view: where Zermatt's summit hides the digits' feet, a third of their height (the layout is Dial's).
 */
const val CLOCK_Y = 0.3275f

/** The shader draws the frame this much larger than the screen, for the turns' sake. */
const val OVER = 1.1f

/** How far from the middle a clock [size] times its own size can go and stay whole on a screen [aspect] times as wide as high. */
fun clockRoom(aspect: Float, size: Float): Float = maxOf(0.5f * aspect / OVER * 0.96f - CLOCK_W / 2f * size, 0f)

/** Where the middle of the face of a clock [size] times its own size is when its digits stand in the screen's middle: they are low in it (Dial). */
fun clockMiddle(size: Float): Float = 0.14f * CLOCK_W / 2f * size

/** The one of [points] nearest to [v], if it is within [near] of it. */
fun snap(v: Float, near: Float, vararg points: Float): Float? = points.minByOrNull { abs(it - v) }?.takeIf { abs(it - v) <= near }

/** The lowest a clock behind the mountains may stand: lower, there is no sky in any view to show it. */
const val CLOCK_LOW = 0.1f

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
		"riffelsee", Time.entries - Time.Storm, peak = 10f / 7_300f, step = 1.5f, side = 1.2f,
		mist = Mist(distance = 3_000f, y = -0.066f, height = 0.045f, amount = 0.55f), horizon = -0.075f, eye = 1.8f,
		// the lake and its stones stay at the foot of the lock screen: a step aside
		// would tear them, so the camera only comes closer
		peakAt = 0.0008f to 0.1956f, lockZoom = 1.5f, lockY = 0.14f, lockSide = 0f,
		pitch = 3.18f, deckAbove = 5_200f - 2_758f,
	),
	// both Ararats in summer over the ponds of Armash: a longer lens, 43 km to the higher summit.
	// The reeds stand 25 m off, so the camera hardly moves; the clouds hang in a belt before the slopes.
	// Both summits stay whole on every home screen, near its edges, so the pages turn it little
	Place(
		"ararat", Time.entries - Time.Storm, peak = 10f / 42_900f, step = 0.5f, side = 0.4f,
		mist = Mist(distance = 25_000f, y = -0.0179f, height = 0.0268f, amount = 0.4f), horizon = -0.0175f, eye = 1.8f, summer = true, reeds = 0.294f to 0.36f, pages = 0.25f to -0.2f,
		// the higher summit stands right of the middle; the lock screen comes to it
		peakAt = 0.136f to 0.1387f, lockX = 0.05f, lockZoom = 1.56f, lockY = 0.12f, lockSide = 0f,
		pitch = 0.69f, deckAbove = 2_500f - 800f, deckRows = 0.03f to 0.39f, behindDeck = 25_000f, vfov = 38.08f, murk = 0.2f,
	),
	// Fitz Roy in summer from the shore of the Laguna de los Tres: a wide lens, tilted up at the towers
	// 4 km off. The beach begins two metres away, so the camera moves little; mist lies on the glacier
	// behind the hill across the lake
	Place(
		"fitzroy", Time.entries - Time.Storm, peak = 10f / 4_260f, step = 0.5f, side = 0.4f,
		mist = Mist(distance = 2_200f, y = 0.05f, height = 0.05f, amount = 0.45f), horizon = -0.1903f, eye = 2.4f, summer = true,
		// the lock screen keeps the lake's edge at its foot, as Riffelsee's does
		peakAt = 0.0854f to 0.2154f, lockX = 0.03f, lockZoom = 1.5f, lockY = 0.14f, lockSide = 0f,
		pitch = 13f, deckAbove = 4_600f - 1_163f, deckRows = 0.2f to 1.1f, vfov = 62.48f, skyAt = 0.24f, murk = 0.3f, smeared = true,
	),
)

fun place(id: String?): Place = PLACES.firstOrNull { it.id == id } ?: PLACES.first()

/**
 * The light for a moment of the day, in minutes after midnight, with the [sunrise] and the [evening]
 * beginning when they do; twilight goes an hour before the one and follows the other. Morning and evening
 * differ: the Matterhorn faces the morning sun, and the evening sun sets behind it.
 */
fun timeAt(minutes: Int, sunrise: Int = SUNRISE, evening: Int = EVENING): Time = when (minutes.mod(24 * 60)) {
	in 0 until sunrise - 60 -> Time.Night
	in sunrise - 60 until sunrise -> Time.Twilight
	in sunrise until sunrise + 90 -> Time.Sunrise
	in sunrise + 90 until evening -> Time.Day
	in evening until evening + 90 -> Time.Evening
	in evening + 90 until evening + 180 -> Time.Twilight
	else -> Time.Night
}

const val SUNRISE = 6 * 60 + 30
const val EVENING = 17 * 60 + 30
