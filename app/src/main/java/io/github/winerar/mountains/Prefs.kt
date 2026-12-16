package io.github.winerar.mountains

import android.content.Context
import android.content.SharedPreferences
import androidx.core.content.edit
import io.github.winerar.mountains.motion.Look
import io.github.winerar.mountains.scene.Place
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

	/** The lock screen is shot wide open, the near ground soft. */
	var depthOfField: Boolean
		get() = sp.getBoolean(DOF, true)
		set(v) = sp.edit { putBoolean(DOF, v) }

	/** The camera moves a little at rest. */
	var breathing: Boolean
		get() = sp.getBoolean(BREATHING, true)
		set(v) = sp.edit { putBoolean(BREATHING, v) }

	/** The home screens' pages turn the view. */
	var pages: Boolean
		get() = sp.getBoolean(PAGES, true)
		set(v) = sp.edit { putBoolean(PAGES, v) }

	/** Water, clouds, mist and lights move. */
	var life: Boolean
		get() = sp.getBoolean(LIFE, true)
		set(v) = sp.edit { putBoolean(LIFE, v) }

	/** Snow falls. */
	var snowfall: Boolean
		get() = sp.getBoolean(SNOWFALL, false)
		set(v) = sp.edit { putBoolean(SNOWFALL, v) }

	/** The light to show now. */
	fun timeNow(): Time = time ?: Calendar.getInstance().let { timeAt(it.get(Calendar.HOUR_OF_DAY) * 60 + it.get(Calendar.MINUTE)) }

	fun look(): Look = place.let { Look(it.step, it.side, depthOfField, breathing, pages, life, snowfall) }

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

	private companion object {
		const val PLACE = "place"
		const val TIME = "time"
		const val DOF = "depth_of_field"
		const val BREATHING = "breathing"
		const val PAGES = "pages"
		const val LIFE = "life"
		const val SNOWFALL = "snowfall"
	}
}
