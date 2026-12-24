package io.github.winerar.mountains.wallpaper

import android.graphics.Bitmap
import android.graphics.Canvas
import android.graphics.Paint
import android.graphics.Typeface
import android.icu.text.TimeZoneNames
import androidx.core.graphics.createBitmap
import java.text.SimpleDateFormat
import java.util.Date
import java.util.Locale
import java.util.TimeZone

/** The clock as set: shown or not, 24 hours or 12, a second city's time zone or none, its size, how
 * solid its ink, where its middle is ([x], [y]: as CLOCK_Y), and whether it stands before the mountains. */
data class Face(
	val on: Boolean, val h24: Boolean, val second: String?, val locale: Locale,
	val size: Float, val ink: Float, val x: Float, val y: Float, val front: Boolean,
)

/**
 * The clock's face for the shader: white digits on clear, the time large, a second city's above it
 * small. Its layout matches CLOCK_Y: the digits' feet are near its bottom edge.
 */
class Dial(val locale: Locale) {
	private val big = Paint(Paint.ANTI_ALIAS_FLAG).apply {
		color = -1
		typeface = Typeface.create("sans-serif-thin", Typeface.NORMAL)
		textAlign = Paint.Align.CENTER
		// digits of one width: centred proportional ones shifted the whole time each minute, a 1 being
		// narrower than an 8. Now it moves only when the hour gains or loses a digit
		fontFeatureSettings = "tnum"
	}
	private val small = Paint(Paint.ANTI_ALIAS_FLAG).apply {
		color = -1
		typeface = Typeface.create("sans-serif-light", Typeface.NORMAL)
		textAlign = Paint.Align.CENTER
		textSize = SMALL
		fontFeatureSettings = "tnum"
	}

	/** What the face shows: the bitmap is drawn again only when this changes. */
	fun text(now: Long, h24: Boolean, second: String?): String {
		val pattern = if (h24) "H:mm" else "h:mm"
		val main = SimpleDateFormat(pattern, locale).format(Date(now))
		val other = second?.let { id ->
			val f = SimpleDateFormat(pattern, locale).apply { timeZone = TimeZone.getTimeZone(id) }
			"${cityName(id, locale)} ${f.format(Date(now))}"
		}
		return if (other == null) main else "$main\n$other"
	}

	fun draw(text: String): Bitmap {
		val lines = text.split('\n')
		val b = createBitmap(W, H)
		val c = Canvas(b)
		// the digits as tall as they can be, narrowed to fit a wide time such as 12:58
		big.textSize = BIG
		val w = big.measureText(lines[0])
		if (w > W - 2 * EDGE) big.textSize = BIG * (W - 2 * EDGE) / w
		c.drawText(lines[0], W / 2f, FEET, big)
		if (lines.size > 1) {
			val top = FEET + big.ascent() * 0.72f
			c.drawText(lines[1], W / 2f, top - GAP, small)
		}
		return b
	}

	companion object {
		const val W = 1024
		const val H = 512
		/** The digits' baseline, from the top: a clear edge below, for the glow. */
		private const val FEET = 470f
		private const val BIG = 400f
		private const val SMALL = 52f
		private const val GAP = 34f
		private const val EDGE = 24f

		/** A time zone's city, in the phone's language, lowercase. */
		fun cityName(id: String, locale: Locale): String =
			(runCatching { TimeZoneNames.getInstance(locale).getExemplarLocationName(id) }.getOrNull()
				?: id.substringAfterLast('/').replace('_', ' ')).lowercase(locale)

		/** The cities a second clock can show: one time zone each, by name. */
		fun cities(locale: Locale): List<Pair<String, String>> =
			TimeZone.getAvailableIDs()
				.filter { '/' in it && !it.startsWith("Etc/") && !it.startsWith("SystemV/") && it.first().isUpperCase() }
				.map { it to cityName(it, locale) }
				.distinctBy { it.second }
				.sortedBy { it.second }
	}
}
