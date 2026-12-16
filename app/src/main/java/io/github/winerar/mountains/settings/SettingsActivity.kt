package io.github.winerar.mountains.settings

import android.app.Activity
import android.content.ActivityNotFoundException
import android.graphics.Bitmap
import android.graphics.Color
import android.os.Bundle
import android.util.TypedValue
import android.view.Gravity
import android.view.View
import android.view.ViewGroup.LayoutParams.MATCH_PARENT
import android.view.ViewGroup.LayoutParams.WRAP_CONTENT
import android.view.WindowInsets
import android.widget.ImageView
import android.widget.LinearLayout
import android.widget.ScrollView
import android.widget.TextView
import io.github.winerar.mountains.BuildConfig
import io.github.winerar.mountains.Prefs
import io.github.winerar.mountains.R
import io.github.winerar.mountains.scene.PLACES
import io.github.winerar.mountains.scene.Time
import io.github.winerar.mountains.wallpaper.Wallpapers
import kotlin.concurrent.thread

/** Space in dp. */
private const val S2 = 8
private const val S4 = 16
private const val S5 = 24

/** The preview takes this share of the screen's height. */
private const val PREVIEW_SHARE = 0.45f

/** Tap targets are at least this tall, in dp. */
private const val TARGET = 48

private const val INK = Color.WHITE
private const val MUTE = 0xFF8A93A3.toInt()
private const val PAGE = 0xFF0B0F16.toInt()

/**
 * The app's one screen: the frame as the wallpaper will show it, the settings, and the ways
 * to put it on the home and lock screens. Plain views, so the APK stays small.
 */
class SettingsActivity : Activity() {
	private val prefs by lazy { Prefs(this) }
	private val wallpapers by lazy { Wallpapers(this) }
	private var shown: Bitmap? = null
	private var status: TextView? = null

	override fun onCreate(savedInstanceState: Bundle?) {
		super.onCreate(savedInstanceState)
		window.decorView.setBackgroundColor(PAGE)
		render()
	}

	override fun onDestroy() {
		shown?.recycle()
		super.onDestroy()
	}

	private fun render() {
		val root = LinearLayout(this).apply {
			orientation = LinearLayout.VERTICAL
			setOnApplyWindowInsetsListener { v, insets ->
				val bars = insets.getInsets(WindowInsets.Type.systemBars())
				v.setPadding(dp(S5), bars.top + dp(S4), dp(S5), bars.bottom + dp(S5))
				insets
			}
		}
		val image = ImageView(this).apply {
			scaleType = ImageView.ScaleType.CENTER_CROP
			contentDescription = getString(R.string.preview_description)
		}
		root.addView(image, LinearLayout.LayoutParams(MATCH_PARENT, (resources.displayMetrics.heightPixels * PREVIEW_SHARE).toInt()))
		thread {
			val frame = wallpapers.frame(prefs.place, prefs.timeNow(), sample = 2)
			runOnUiThread {
				if (isDestroyed) frame?.recycle() else {
					shown?.recycle()
					shown = frame
					image.setImageBitmap(frame)
				}
			}
		}

		root.addView(text(getString(R.string.app_name), 24f, INK).apply { setPadding(0, dp(S4), 0, dp(S2)) })

		val places = PLACES.map { getString(if (it.id == "zermatt") R.string.place_zermatt else R.string.place_riffelsee) }
		root.addView(choice(R.string.place_title, places, PLACES.indexOf(prefs.place)) { prefs.place = PLACES[it] })

		val times = listOf(null, Time.Day, Time.Sunrise, Time.Night)
		val timeNames = listOf(R.string.time_auto, R.string.time_day, R.string.time_sunrise, R.string.time_night).map(::getString)
		root.addView(choice(R.string.time_title, timeNames, times.indexOf(prefs.time)) { prefs.time = times[it] })

		root.addView(toggle(R.string.dof_title, prefs.depthOfField) { prefs.depthOfField = it })
		root.addView(toggle(R.string.breathing_title, prefs.breathing) { prefs.breathing = it })
		root.addView(toggle(R.string.pages_title, prefs.pages) { prefs.pages = it })
		root.addView(toggle(R.string.life_title, prefs.life) { prefs.life = it })
		root.addView(toggle(R.string.snowfall_title, prefs.snowfall) { prefs.snowfall = it })

		root.addView(link(R.string.set_live) {
			try {
				startActivity(wallpapers.livePreview())
			} catch (_: ActivityNotFoundException) {
				startActivity(wallpapers.liveChooser())
			}
		}.apply { setPadding(0, dp(S5), 0, 0) })
		root.addView(text(getString(R.string.lock_note), 13f, MUTE).apply { setPadding(0, dp(S4), 0, 0) })
		root.addView(link(R.string.set_still) {
			val place = prefs.place
			val time = prefs.timeNow()
			thread {
				val ok = wallpapers.setStillLock(place, time)
				runOnUiThread { status?.text = getString(if (ok) R.string.still_done else R.string.still_failed) }
			}
		})
		status = text("", 13f, MUTE).also { root.addView(it) }
		root.addView(text(getString(R.string.version, BuildConfig.VERSION_NAME), 12f, MUTE).apply { setPadding(0, dp(S5), 0, 0) })

		setContentView(ScrollView(this).apply { addView(root) })
	}

	/** A row of words, one of them chosen; a tap chooses another and redraws the screen. */
	private fun choice(title: Int, options: List<String>, chosen: Int, pick: (Int) -> Unit): View {
		val row = LinearLayout(this).apply { orientation = LinearLayout.HORIZONTAL; gravity = Gravity.CENTER_VERTICAL; minimumHeight = dp(TARGET) }
		row.addView(text(getString(title), 15f, MUTE), LinearLayout.LayoutParams(0, WRAP_CONTENT, 1f))
		options.forEachIndexed { i, name ->
			row.addView(text(name, 15f, if (i == chosen) INK else MUTE).apply {
				setPadding(dp(S2), dp(S2), dp(S2), dp(S2))
				minHeight = dp(TARGET)
				gravity = Gravity.CENTER_VERTICAL
				isSelected = i == chosen
				setOnClickListener { pick(i); render() }
			}, LinearLayout.LayoutParams(WRAP_CONTENT, WRAP_CONTENT))
		}
		return row
	}

	private fun toggle(title: Int, on: Boolean, set: (Boolean) -> Unit): View =
		choice(title, listOf(getString(R.string.on), getString(R.string.off)), if (on) 0 else 1) { set(it == 0) }

	private fun link(label: Int, go: () -> Unit) = text(getString(label), 16f, INK).apply {
		minHeight = dp(TARGET)
		gravity = Gravity.CENTER_VERTICAL
		setOnClickListener { go() }
	}

	private fun text(s: String, sp: Float, color: Int) = TextView(this).apply {
		text = s
		setTextColor(color)
		setTextSize(TypedValue.COMPLEX_UNIT_SP, sp)
		layoutParams = LinearLayout.LayoutParams(MATCH_PARENT, WRAP_CONTENT)
	}

	private fun dp(v: Int) = (v * resources.displayMetrics.density).toInt()
}
