package io.github.winerar.mountains.scene

import kotlin.math.asin
import kotlin.math.atan2
import kotlin.math.cos
import kotlin.math.sin
import kotlin.math.tan

/** Zermatt: the wallpaper's window, for the sun and the weather. */
const val ZERMATT_LAT = 46.0207
const val ZERMATT_LON = 7.7491

/** Where the sun stands, in degrees: [elevation] above the horizon, [azimuth] clockwise from north. */
data class SunAt(val elevation: Double, val azimuth: Double)

/**
 * The sun's place in the sky at [utcMillis], seen from [lat], [lon]: the low-precision formulas
 * of the Astronomical Almanac, good to a tenth of a degree, plenty to tell dawn from day.
 */
fun sunAt(utcMillis: Long, lat: Double, lon: Double): SunAt {
	val d = utcMillis / 86_400_000.0 + 2_440_587.5 - 2_451_545.0   // days since noon, 1 January 2000
	val g = Math.toRadians((357.529 + 0.98560028 * d).mod(360.0))
	val q = (280.459 + 0.98564736 * d).mod(360.0)
	val l = Math.toRadians(q + 1.915 * sin(g) + 0.020 * sin(2 * g))
	val e = Math.toRadians(23.439 - 0.00000036 * d)
	val ra = atan2(cos(e) * sin(l), cos(l))
	val dec = asin(sin(e) * sin(l))
	val gmst = (18.697374558 + 24.06570982441908 * d).mod(24.0)
	val ha = Math.toRadians(gmst * 15 + lon) - ra
	val phi = Math.toRadians(lat)
	val el = asin(sin(phi) * sin(dec) + cos(phi) * cos(dec) * cos(ha))
	// from the south, westward; turned to from the north, clockwise
	val az = atan2(sin(ha), cos(ha) * sin(phi) - tan(dec) * cos(phi))
	return SunAt(Math.toDegrees(el), (Math.toDegrees(az) + 180).mod(360.0))
}

/**
 * The frame for a sun: night once it is ten degrees down, the blue hour from three to ten down,
 * day once it is ten up, and between them morning or evening by which side of the sky it is on.
 */
fun timeOfSun(sun: SunAt): Time = when {
	sun.elevation < -10 -> Time.Night
	sun.elevation < -3 -> Time.Twilight
	sun.elevation > 10 -> Time.Day
	sun.azimuth < 180 -> Time.Sunrise
	else -> Time.Evening
}
