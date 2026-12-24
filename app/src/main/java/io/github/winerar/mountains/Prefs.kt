package io.github.winerar.mountains

import android.content.Context
import android.content.SharedPreferences
import androidx.core.content.edit
import io.github.winerar.mountains.motion.Look
import io.github.winerar.mountains.scene.Place
import io.github.winerar.mountains.scene.Sky
import io.github.winerar.mountains.scene.Time
import io.github.winerar.mountains.scene.place
import io.github.winerar.mountains.scene.timeAt
import java.util.Calendar

/**
 * The settings, in SharedPreferences. The wallpaper runs in the same process as the
 * settings screen, so it hears a change at once through [listen].
 */
class Prefs(context: Context) {

	private val sp = context.getSharedPreferences("mountains", Context.MODE_PRIVATE)

	var place: Place
		get() = place(sp.getString(PLACE, null))
		set(v) = sp.edit { putString(PLACE, v.id) }

	/** A fixed light, or null to follow the clock. */
	var time: Time?
		get() = Time.entries.firstOrNull { it.name == sp.getString(TIME, null) }
		set(v) = sp.edit { putString(TIME, v?.name) }

	/** The camera moves a little at rest. */
	var breathing: Boolean
		get() = sp.getBoolean(BREATHING, true)
		set(v) = sp.edit { putBoolean(BREATHING, v) }

	/** The home screens' pages turn the view. */
	var pages: Boolean
		get() = sp.getBoolean(PAGES, true)
		set(v) = sp.edit { putBoolean(PAGES, v) }

	/**
	 * Whether the launcher says which home screen is open, null until the wallpaper has been on it.
	 * Some (HyperOS's) never do: then the view cannot turn with the pages, and the settings say so.
	 */
	val launcherPages: Boolean?
		get() = if (sp.contains(LAUNCHER_PAGES)) sp.getBoolean(LAUNCHER_PAGES, true) else null

	/** What a launcher without pages sent instead, for a report: its offset and step, or nothing. */
	val launcherSaid: String
		get() = sp.getString(LAUNCHER_SAID, "") ?: ""

	fun launcher(pages: Boolean, said: String) = sp.edit { putBoolean(LAUNCHER_PAGES, pages); putString(LAUNCHER_SAID, said) }

	/** Water, clouds, mist and lights move. */
	var life: Boolean
		get() = sp.getBoolean(LIFE, true)
		set(v) = sp.edit { putBoolean(LIFE, v) }

	/** Snow falls; it brings its clouds with it. */
	var snowfall: Boolean
		get() = sp.getBoolean(SNOWFALL, false)
		set(v) = sp.edit { putBoolean(SNOWFALL, v) }

	/** Clouds over the sky. */
	var clouds: Boolean
		get() = sp.getBoolean(CLOUDS, false)
		set(v) = sp.edit { putBoolean(CLOUDS, v) }

	/** Fog in the distance. */
	var fog: Boolean
		get() = sp.getBoolean(FOG, false)
		set(v) = sp.edit { putBoolean(FOG, v) }

	/** The colour look: 0 natural, then cinema, film, vivid, black and white, faded. */
	var grade: Int
		get() = sp.getInt(GRADE, 0).coerceIn(0, GRADES - 1)
		set(v) = sp.edit { putInt(GRADE, v) }

	/** A clock in the sky of the home screens, off until turned on. */
	var clock: Boolean
		get() = sp.getBoolean(CLOCK, false)
		set(v) = sp.edit { putBoolean(CLOCK, v) }

	/** A second city's time zone over the clock, or null for none. */
	var second: String?
		get() = sp.getString(SECOND, null)
		set(v) = sp.edit { putString(SECOND, v) }

	/** The light follows the sun and the sky the weather, where the phone is or else in Zermatt. */
	var sync: Boolean
		get() = sp.getBoolean(SYNC, false)
		set(v) = sp.edit { putBoolean(SYNC, v) }

	/** Whether the location was asked for once: Android tells no other way that it will not ask again. */
	var askedLocation: Boolean
		get() = sp.getBoolean(ASKED, false)
		set(v) = sp.edit { putBoolean(ASKED, v) }

	/** Where the phone was last seen, to a tenth of a degree; null if never. */
	var where: Pair<Double, Double>?
		get() = if (sp.contains(LAT)) tenth(sp.getFloat(LAT, 0f)) to tenth(sp.getFloat(LON, 0f)) else null
		set(v) = sp.edit {
			if (v == null) { remove(LAT); remove(LON) } else { putFloat(LAT, v.first.toFloat()); putFloat(LON, v.second.toFloat()) }
		}

	private fun tenth(v: Float) = Math.round(v * 10.0) / 10.0

	/** Where the sun and the weather are taken from. */
	fun here(): Pair<Double, Double> = where ?: (ZERMATT_LAT to ZERMATT_LON)

	/** The last weather read, and when, in ms since 1970. */
	val weatherAt: Long get() = sp.getLong(WEATHER_AT, 0L)

	fun weather(sky: Sky, at: Long) = sp.edit {
		putFloat(W_CLOUDS, sky.clouds); putFloat(W_FOG, sky.fog); putFloat(W_SNOW, sky.snow); putFloat(W_WIND, sky.wind); putFloat(W_TREES, sky.trees)
		putLong(WEATHER_AT, at)
	}

	/** The sky to show: the weather when it is followed and fresh enough, else the switches. */
	fun sky(now: Long = System.currentTimeMillis()): Sky =
		if (sync && now - weatherAt < STALE_MS) runCatching {
			Sky(sp.getFloat(W_CLOUDS, 0f), sp.getFloat(W_FOG, 0f), sp.getFloat(W_SNOW, 0f), sp.getFloat(W_WIND, 0.3f), sp.getFloat(W_TREES, 0f))
		}.getOrElse { Sky() }
		else Sky.of(clouds, fog, snowfall)

	/** The light to show now. */
	fun timeNow(): Time = time ?: Calendar.getInstance().let { timeAt(it.get(Calendar.HOUR_OF_DAY) * 60 + it.get(Calendar.MINUTE)) }

	fun look(): Look = place.let { Look(it.step, it.side, breathing, pages, life, sky(), grade, it.lockZoom, it.lockSide, it.peak, it.turn) }

	/**
	 * Calls [onChange] after every change until the returned function is called. The
	 * listener is held here: SharedPreferences keeps only a weak reference to it.
	 */
	fun listen(onChange: () -> Unit): () -> Unit {
		val listener = SharedPreferences.OnSharedPreferenceChangeListener { _, _ -> onChange() }
		sp.registerOnSharedPreferenceChangeListener(listener)
		held += listener
		return {
			sp.unregisterOnSharedPreferenceChangeListener(listener)
			held -= listener
		}
	}

	private val held = mutableListOf<SharedPreferences.OnSharedPreferenceChangeListener>()

	companion object {
		/** How many colour looks there are. */
		const val GRADES = 6

		private const val PLACE = "place"
		private const val TIME = "time"
		private const val BREATHING = "breathing"
		private const val PAGES = "pages"
		private const val LAUNCHER_PAGES = "launcher_pages"
		private const val LAUNCHER_SAID = "launcher_said"
		private const val LIFE = "life"
		private const val SNOWFALL = "snowfall"
		private const val CLOUDS = "clouds"
		private const val FOG = "fog"
		private const val GRADE = "grade"
		private const val SYNC = "sync"
		private const val CLOCK = "clock"
		private const val ASKED = "asked_location"
		private const val SECOND = "second"
		private const val LAT = "lat"
		private const val LON = "lon"
		private const val WEATHER_AT = "weather_at"
		private const val W_CLOUDS = "w_clouds"
		private const val W_FOG = "w_fog"
		private const val W_SNOW = "w_snow"
		private const val W_WIND = "w_wind"
		private const val W_TREES = "w_trees"

		/** Zermatt, the wallpaper's window: its weather when the phone's place is not known. */
		private const val ZERMATT_LAT = 46.0207
		private const val ZERMATT_LON = 7.7491

		/** A weather reading older than this is not shown, in ms. */
		private const val STALE_MS = 3 * 60 * 60 * 1000L
	}
}
