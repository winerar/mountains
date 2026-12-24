package io.github.winerar.mountains.update

import android.annotation.SuppressLint
import android.content.Context
import android.content.SharedPreferences
import java.text.SimpleDateFormat
import java.util.Date
import java.util.Locale

/**
 * What the updates remember, apart from the wallpaper's settings, whose every change redraws it:
 * the user's choices, what was tried, and the last steps taken. On Xiaomi's systems an install can
 * stop at any of them without a word, and only the steps tell where. They are codes for a report,
 * not sentences, the same in every language.
 */
class Journal(context: Context) {
	private val sp = context.getSharedPreferences("updates", Context.MODE_PRIVATE)

	/** Updates install themselves, where Android allows it. */
	var auto: Boolean
		get() = sp.getBoolean("auto", true)
		set(v) = put { putBoolean("auto", v) }

	/** The user installs through the system's installer: the session's own dialog did not come. */
	var byHand: Boolean
		get() = sp.getBoolean("by_hand", false)
		set(v) = put { putBoolean("by_hand", v) }

	/** The last release the background tried to install, and the last it told of. */
	var tried: Int
		get() = sp.getInt("tried", 0)
		set(v) = put { putInt("tried", v) }
	var told: Int
		get() = sp.getInt("told", 0)
		set(v) = put { putInt("told", v) }

	val lines: String get() = sp.getString("lines", "").orEmpty()

	fun add(step: String) = synchronized(LOCK) {
		put { putString("lines", keep(lines, SimpleDateFormat("MM-dd HH:mm:ss", Locale.ROOT).format(Date()) + " " + step)) }
	}

	// written before going on: a successful update kills the process
	@SuppressLint("ApplySharedPref", "UseKtx")
	private fun put(what: SharedPreferences.Editor.() -> Unit) {
		sp.edit().apply(what).commit()
	}

	companion object {
		const val LINES = 40
		private val LOCK = Any()

		/** [old] with [line] at its end, the oldest dropped past [LINES]. */
		fun keep(old: String, line: String): String =
			(old.lines().filter { it.isNotEmpty() } + line.replace('\n', ' ')).takeLast(LINES).joinToString("\n")
	}
}
