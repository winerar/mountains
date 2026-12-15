package io.github.winerar.mountains.scene

/** The light a frame was baked in. */
enum class Time { Day, Sunrise, Night }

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
) {
	/** The frame for [time]; a place without a night frame shows its sunrise instead. */
	fun frame(time: Time): Time = when {
		time in times -> time
		time == Time.Night && Time.Sunrise in times -> Time.Sunrise
		else -> times.first()
	}

	fun colorAsset(time: Time) = "frames/$id-${frame(time).name.lowercase()}.jpg"
	val depthAsset get() = "frames/$id-depth.png"
}

/** Every frame is baked with this vertical field of view, whatever its size. */
const val VFOV_DEGREES = 43.3f

val PLACES = listOf(
	// the north end of Zermatt in winter: the village, the forest, the Matterhorn 11.5 km off
	Place("zermatt", listOf(Time.Day, Time.Sunrise, Time.Night), peak = 10f / 11_500f, step = 15f, side = 8f),
	// the Riffelsee and its mirror: the shore is a few metres off, so the camera moves less
	Place("riffelsee", listOf(Time.Day, Time.Sunrise), peak = 10f / 7_300f, step = 2f, side = 1.5f),
)

fun place(id: String?): Place = PLACES.firstOrNull { it.id == id } ?: PLACES.first()

/**
 * The light for a moment of the day, in minutes after midnight: the sunrise frame serves
 * dawn and dusk alike.
 */
fun timeAt(minutes: Int): Time = when (minutes.mod(24 * 60)) {
	in 0 until DAWN -> Time.Night
	in DAWN until MORNING -> Time.Sunrise
	in MORNING until EVENING -> Time.Day
	in EVENING until DUSK -> Time.Sunrise
	else -> Time.Night
}

private const val DAWN = 5 * 60 + 30
private const val MORNING = 8 * 60
private const val EVENING = 17 * 60 + 30
private const val DUSK = 20 * 60 + 30
