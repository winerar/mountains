package io.github.winerar.mountains.settings

import android.Manifest
import android.app.Activity
import android.content.ActivityNotFoundException
import android.content.Intent
import android.content.pm.PackageInstaller
import android.graphics.Bitmap
import android.graphics.Color
import android.os.Bundle
import android.provider.Settings
import android.util.TypedValue
import android.view.Gravity
import android.view.View
import android.view.ViewGroup.LayoutParams.MATCH_PARENT
import android.view.ViewGroup.LayoutParams.WRAP_CONTENT
import android.view.WindowInsets
import android.widget.HorizontalScrollView
import android.widget.ImageView
import android.widget.LinearLayout
import android.widget.ScrollView
import android.widget.TextView
import androidx.core.net.toUri
import io.github.winerar.mountains.BuildConfig
import io.github.winerar.mountains.Prefs
import io.github.winerar.mountains.R
import io.github.winerar.mountains.scene.PLACES
import io.github.winerar.mountains.scene.Time
import io.github.winerar.mountains.update.Release
import io.github.winerar.mountains.update.Updater
import io.github.winerar.mountains.wallpaper.Wallpapers
import io.github.winerar.mountains.weather.Sync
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
	private val sync by lazy { Sync(this, prefs) }
	private var shown: Bitmap? = null
	private var status: TextView? = null
	private val updater by lazy { Updater(this) }
	private var release: Release? = null
	private var updating = false
	private var updateLink: TextView? = null
	private var updateNote: TextView? = null
	private var updateText = ""

	override fun onCreate(savedInstanceState: Bundle?) {
		super.onCreate(savedInstanceState)
		window.decorView.setBackgroundColor(PAGE)
		updater.clean()
		render()
		sync.refresh()
		look(quiet = true)
	}

	override fun onNewIntent(intent: Intent) {
		super.onNewIntent(intent)
		if (intent.action != Updater.INSTALLED) return
		// from InstallActivity: only how it went
		updating = false
		if (intent.getIntExtra(PackageInstaller.EXTRA_STATUS, PackageInstaller.STATUS_FAILURE) == PackageInstaller.STATUS_SUCCESS) note(R.string.update_done)
		else { updater.clean(); note(R.string.update_failed) }
	}

	override fun onRequestPermissionsResult(requestCode: Int, permissions: Array<out String>, grantResults: IntArray) {
		super.onRequestPermissionsResult(requestCode, permissions, grantResults)
		// here, in the foreground, is where finding the phone works best
		sync.refresh(force = true)
		render()
	}

	override fun onDestroy() {
		sync.release()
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

		val times = listOf(null, Time.Day, Time.Sunrise, Time.Evening, Time.Twilight, Time.Night)
		val timeNames = listOf(if (prefs.sync) R.string.time_sun else R.string.time_auto, R.string.time_day, R.string.time_sunrise, R.string.time_evening, R.string.time_twilight, R.string.time_night).map(::getString)
		root.addView(text(getString(R.string.time_title), 15f, MUTE).apply { setPadding(0, dp(S2), 0, 0) })
		root.addView(HorizontalScrollView(this).apply {
			isHorizontalScrollBarEnabled = false
			addView(options(timeNames, times.indexOf(prefs.time)) { prefs.time = times[it] })
		})

		root.addView(toggle(R.string.dof_title, prefs.depthOfField) { prefs.depthOfField = it })
		root.addView(toggle(R.string.breathing_title, prefs.breathing) { prefs.breathing = it })
		root.addView(toggle(R.string.pages_title, prefs.pages) { prefs.pages = it })
		root.addView(toggle(R.string.life_title, prefs.life) { prefs.life = it })
		val grades = listOf(R.string.grade_natural, R.string.grade_cinema, R.string.grade_film, R.string.grade_vivid, R.string.grade_mono, R.string.grade_faded)
		root.addView(text(getString(R.string.grade_title), 15f, MUTE).apply { setPadding(0, dp(S2), 0, 0) })
		root.addView(HorizontalScrollView(this).apply {
			isHorizontalScrollBarEnabled = false
			addView(options(grades.map(::getString), prefs.grade) { prefs.grade = it })
		})

		root.addView(toggle(R.string.sync_title, prefs.sync) { on ->
			prefs.sync = on
			if (on && !Sync.allowed(this)) requestPermissions(arrayOf(Manifest.permission.ACCESS_COARSE_LOCATION), 1)
			else sync.refresh(force = true)
		})
		if (prefs.sync) {
			val here = Sync.allowed(this)
			root.addView(text(getString(if (here) R.string.sync_here else R.string.sync_zermatt), 13f, MUTE))
			if (!here) root.addView(link(R.string.sync_ask) {
				requestPermissions(arrayOf(Manifest.permission.ACCESS_COARSE_LOCATION), 1)
			})
		} else {
			// by hand: the weather from the switches; snow brings its own clouds
			root.addView(toggle(R.string.clouds_title, prefs.clouds) { prefs.clouds = it })
			root.addView(toggle(R.string.fog_title, prefs.fog) { prefs.fog = it })
			root.addView(toggle(R.string.snowfall_title, prefs.snowfall) { prefs.snowfall = it })
		}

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
		updateLink = link(R.string.update_check) {}.also { root.addView(it) }
		updateNote = text(updateText, 13f, MUTE).also { root.addView(it) }
		showUpdate()

		setContentView(ScrollView(this).apply { addView(root) })
	}

	/** Asks GitHub for a newer release; [quiet] says nothing when there is none or no answer. */
	private fun look(quiet: Boolean) {
		if (updating) return
		if (!quiet) note(R.string.update_checking)
		thread {
			val r = updater.newer()
			runOnUiThread {
				release = r
				if (!quiet) note(if (r != null) null else R.string.update_none)
				showUpdate()
			}
		}
	}

	private fun showUpdate() {
		val link = updateLink ?: return
		val r = release
		link.text = if (r != null) getString(R.string.update_to, r.name) else getString(R.string.update_check)
		link.alpha = if (updating) .4f else 1f
		link.setOnClickListener { if (!updating) { if (r != null) update(r) else look(quiet = false) } }
		updateNote?.text = updateText
	}

	private fun note(res: Int?, vararg args: Any) {
		updateText = if (res == null) "" else getString(res, *args)
		showUpdate()
	}

	/** Downloads [r], checks it, and hands it to Android's installer. */
	private fun update(r: Release) {
		if (!updater.allowed()) {
			// once: Android lets an app install others only when the user says so
			note(R.string.update_allow)
			startActivity(Intent(Settings.ACTION_MANAGE_UNKNOWN_APP_SOURCES, "package:$packageName".toUri()))
			return
		}
		updating = true
		note(R.string.update_progress, 0)
		thread {
			try {
				val f = updater.fetch(r) { p -> runOnUiThread { note(R.string.update_progress, p) } }
				runOnUiThread { note(R.string.update_checked) }
				updater.install(f)
			} catch (e: Updater.Failed) {
				runOnUiThread {
					updating = false
					note(when (e.why) {
						Updater.Fail.Network -> R.string.update_network
						Updater.Fail.Checksum -> R.string.update_checksum
						Updater.Fail.NotThisApp -> R.string.update_not_app
						Updater.Fail.NotNewer -> R.string.update_not_newer
						Updater.Fail.Key -> R.string.update_key
						Updater.Fail.Install -> R.string.update_failed
					})
				}
			}
		}
	}

	/** A row of words, one of them chosen; a tap chooses another and redraws the screen. */
	private fun choice(title: Int, options: List<String>, chosen: Int, pick: (Int) -> Unit): View {
		val row = LinearLayout(this).apply { orientation = LinearLayout.HORIZONTAL; gravity = Gravity.CENTER_VERTICAL; minimumHeight = dp(TARGET) }
		row.addView(text(getString(title), 15f, MUTE), LinearLayout.LayoutParams(0, WRAP_CONTENT, 1f))
		words(row, options, chosen, pick)
		return row
	}

	/** The words alone, for a row too long to share with its title. */
	private fun options(options: List<String>, chosen: Int, pick: (Int) -> Unit): View =
		LinearLayout(this).apply { orientation = LinearLayout.HORIZONTAL; gravity = Gravity.CENTER_VERTICAL }.also { words(it, options, chosen, pick) }

	private fun words(row: LinearLayout, options: List<String>, chosen: Int, pick: (Int) -> Unit) {
		options.forEachIndexed { i, name ->
			row.addView(text(name, 15f, if (i == chosen) INK else MUTE).apply {
				setPadding(dp(S2), dp(S2), dp(S2), dp(S2))
				minHeight = dp(TARGET)
				gravity = Gravity.CENTER_VERTICAL
				isSelected = i == chosen
				setOnClickListener { pick(i); render() }
			}, LinearLayout.LayoutParams(WRAP_CONTENT, WRAP_CONTENT))
		}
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
