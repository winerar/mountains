package io.github.winerar.mountains.settings

import android.Manifest
import android.app.Activity
import android.content.ActivityNotFoundException
import android.content.Intent
import android.content.pm.PackageInstaller
import android.app.WallpaperManager
import android.graphics.Color
import android.os.Build
import android.os.Bundle
import android.os.SystemClock
import android.provider.Settings
import android.text.Editable
import android.text.TextWatcher
import android.text.format.DateFormat
import android.util.TypedValue
import android.view.Gravity
import android.view.MotionEvent
import android.view.SurfaceHolder
import android.view.SurfaceView
import android.view.View
import android.view.ViewConfiguration
import android.view.ViewGroup.LayoutParams.MATCH_PARENT
import android.view.ViewGroup.LayoutParams.WRAP_CONTENT
import android.view.WindowInsets
import android.widget.EditText
import android.widget.HorizontalScrollView
import android.widget.LinearLayout
import android.widget.ScrollView
import android.widget.TextView
import androidx.core.net.toUri
import io.github.winerar.mountains.BuildConfig
import io.github.winerar.mountains.Prefs
import io.github.winerar.mountains.R
import io.github.winerar.mountains.motion.Motion
import io.github.winerar.mountains.motion.Stage
import io.github.winerar.mountains.scene.PLACES
import io.github.winerar.mountains.scene.Time
import io.github.winerar.mountains.update.Journal
import io.github.winerar.mountains.update.Notices
import io.github.winerar.mountains.update.Release
import io.github.winerar.mountains.update.Updater
import io.github.winerar.mountains.update.Watch
import io.github.winerar.mountains.wallpaper.Dial
import io.github.winerar.mountains.wallpaper.Painter
import io.github.winerar.mountains.wallpaper.Wallpapers
import io.github.winerar.mountains.weather.Sync
import kotlin.concurrent.thread
import kotlin.math.abs

/** Space in dp. */
private const val S2 = 8
private const val S4 = 16
private const val S5 = 24

/** The preview takes this share of the screen's height. */
private const val PREVIEW_SHARE = 0.45f

/** Another screen that opens does so within this, in ms. */
private const val NOTHING_MS = 1500L

/** The permissions asked for, by what for. */
private const val LOCATION = 1
private const val NOTICES = 2

/** At most this many cities are offered for what was typed. */
private const val CITIES = 8

/** The saved state of the city search across a recreation. */
private const val PICKING = "picking"
private const val TYPED = "typed"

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
	/** The wallpaper itself, drawn as on the phone: the look, the weather and the motion as set. */
	private val painter by lazy { Painter(assets, Motion(prefs.look())) }
	private val preview by lazy { previewView() }
	private val body by lazy { LinearLayout(this).apply { orientation = LinearLayout.VERTICAL } }
	private var unlisten: () -> Unit = {}
	/** Set when the user went to set the wallpaper, to see on return whether it stayed. */
	private var settingLive = false
	private var paused = false
	private var status: TextView? = null
	private val updater by lazy { Updater(this) }
	private var release: Release? = null
	private val journal by lazy { Journal(this) }
	private val notices by lazy { Notices(this) }
	private var updateLink: TextView? = null
	private var otherLink: TextView? = null
	private var updateNote: TextView? = null
	private var updateText = ""
	private var helpOpen = false
	private var logOpen = false
	/**
	 * The installer's answers. Its confirmation is opened from here, a screen in front: opened by a
	 * screen of its own, HyperOS held it back as started from the background until the app was
	 * reopened. One that comes while this screen is behind others, or gone, waits in [Updater].
	 */
	private val installed: (Int) -> Boolean = { status ->
		when (status) {
			PackageInstaller.STATUS_PENDING_USER_ACTION -> if (!paused) askConfirm()
			PackageInstaller.STATUS_SUCCESS -> note(R.string.update_done)
			// the file stays, for a try by hand
			else -> { updater.abandon(); note(R.string.update_failed) }
		}
		!paused
	}

	private fun askConfirm() {
		val c = Updater.confirm ?: return
		Updater.confirm = null
		notices.clear()
		open(c)
	}

	/** Opens the installer's screen, the session's or the system's own. */
	private fun open(installer: Intent) {
		try {
			startActivity(installer)
			journal.add("opened")
		} catch (e: ActivityNotFoundException) {
			journal.add("not opened ${e.message.orEmpty()}")
			Updater.stage = Updater.Stage.Idle
			note(R.string.update_failed)
		}
	}

	/** True while the second city is being picked. */
	private var picking = false

	/** What is typed in the city search: the screen is built anew on every setting, and recreated. */
	private var typed = ""

	override fun onCreate(savedInstanceState: Bundle?) {
		super.onCreate(savedInstanceState)
		picking = savedInstanceState?.getBoolean(PICKING) ?: false
		typed = savedInstanceState?.getString(TYPED).orEmpty()
		window.decorView.setBackgroundColor(PAGE)
		// a download or an install from a screen before this one, rotated or left, goes on
		updater.clean()
		Watch.keep(this)
		Updater.answer = installed
		unlisten = prefs.listen(::showScene)
		painter.act { it.go(Stage.Home, SystemClock.uptimeMillis(), jump = true) }
		showScene()
		page()
		render()
		sync.refresh()
		look(quiet = true)
	}

	/**
	 * Asks for the coarse location. Denied twice, Android shows no dialog any more and the link would
	 * do nothing: then it opens the app's page in settings, where the user can allow it.
	 */
	private fun askLocation() {
		val p = Manifest.permission.ACCESS_COARSE_LOCATION
		if (prefs.askedLocation && !shouldShowRequestPermissionRationale(p))
			startActivity(Intent(Settings.ACTION_APPLICATION_DETAILS_SETTINGS, "package:$packageName".toUri()))
		else {
			prefs.askedLocation = true
			requestPermissions(arrayOf(p), LOCATION)
		}
	}

	override fun onSaveInstanceState(out: Bundle) {
		super.onSaveInstanceState(out)
		out.putBoolean(PICKING, picking)
		out.putString(TYPED, typed)
	}

	override fun onRequestPermissionsResult(requestCode: Int, permissions: Array<out String>, grantResults: IntArray) {
		super.onRequestPermissionsResult(requestCode, permissions, grantResults)
		if (requestCode != LOCATION) return
		// here, in the foreground, is where finding the phone works best
		sync.refresh(force = true)
		render()
	}

	override fun onResume() {
		super.onResume()
		paused = false
		painter.show(true)
		askConfirm()
		showUpdate()
		if (settingLive) {
			settingLive = false
			// some systems, Xiaomi's Chinese HyperOS among them, drop a live wallpaper whose app may not start on its own
			if (WallpaperManager.getInstance(this).wallpaperInfo?.packageName != packageName) status?.text = getString(R.string.live_not_set)
		}
	}

	override fun onPause() {
		paused = true
		painter.show(false)
		super.onPause()
	}

	override fun onDestroy() {
		if (Updater.answer === installed) Updater.answer = null
		unlisten()
		sync.release()
		painter.release()
		super.onDestroy()
	}

	private fun showScene() {
		val look = prefs.look()
		painter.act { it.look = look }
		painter.scene(prefs.place, look.sky.light(prefs.timeNow()), look.sky.trees)
		painter.clock(prefs.clock, DateFormat.is24HourFormat(this), prefs.second, locale())
	}

	private fun locale() = resources.configuration.locales[0]

	/**
	 * The preview: one surface kept across redraws of the screen, in the phone's own shape. A tap
	 * goes between the home and the lock screen, a swipe turns the pages.
	 */
	private fun previewView() = object : SurfaceView(this) {
		private val slop = ViewConfiguration.get(context).scaledTouchSlop
		private var downX = 0f
		private var from = .5f
		private var offset = .5f
		private var swiped = false

		init {
			contentDescription = getString(R.string.preview_description)
			holder.addCallback(object : SurfaceHolder.Callback {
				override fun surfaceCreated(holder: SurfaceHolder) = painter.attach(holder.surface)
				override fun surfaceChanged(holder: SurfaceHolder, format: Int, width: Int, height: Int) = painter.resize(width, height)
				override fun surfaceDestroyed(holder: SurfaceHolder) = painter.detach()
			})
		}

		override fun onTouchEvent(e: MotionEvent): Boolean {
			when (e.actionMasked) {
				MotionEvent.ACTION_DOWN -> { downX = e.x; from = offset; swiped = false }
				MotionEvent.ACTION_MOVE -> if (swiped || abs(e.x - downX) > slop) {
					swiped = true
					offset = (from - (e.x - downX) / width).coerceIn(0f, 1f)
					val o = offset
					painter.act { it.scroll(o) }
				}
				MotionEvent.ACTION_UP -> if (!swiped) performClick()
			}
			return true
		}

		override fun performClick(): Boolean {
			super.performClick()
			flip()
			return true
		}
	}

	/** Shows the other one of the lock screen and the home screen. */
	private fun flip() {
		val now = SystemClock.uptimeMillis()
		painter.act { it.go(if (it.target == Stage.Home) Stage.Lock else Stage.Home, now) }
	}

	/**
	 * The screen once: the preview stays put while the settings below it are redrawn, so its surface
	 * and its frame loop live on through every change.
	 */
	private fun page() {
		val root = LinearLayout(this).apply {
			orientation = LinearLayout.VERTICAL
			setOnApplyWindowInsetsListener { v, insets ->
				val bars = insets.getInsets(WindowInsets.Type.systemBars())
				v.setPadding(dp(S5), bars.top + dp(S4), dp(S5), bars.bottom + dp(S5))
				insets
			}
		}
		val screen = resources.displayMetrics
		val h = (screen.heightPixels * PREVIEW_SHARE).toInt()
		root.addView(preview, LinearLayout.LayoutParams(h * screen.widthPixels / screen.heightPixels, h).apply { gravity = Gravity.CENTER_HORIZONTAL })
		root.addView(text(getString(R.string.preview_hint), 12f, MUTE).apply { gravity = Gravity.CENTER_HORIZONTAL; setPadding(0, dp(S2), 0, 0) })
		root.addView(body)
		setContentView(ScrollView(this).apply { addView(root) })
	}

	private fun render() {
		val root = body
		root.removeAllViews()
		root.addView(text(getString(R.string.app_name), 24f, INK).apply { setPadding(0, dp(S4), 0, dp(S2)) })

		val places = PLACES.map {
			getString(when (it.id) {
				"zermatt" -> R.string.place_zermatt
				"riffelsee" -> R.string.place_riffelsee
				else -> R.string.place_ararat
			})
		}
		root.addView(choice(R.string.place_title, places, PLACES.indexOf(prefs.place)) { prefs.place = PLACES[it] })

		val times = listOf(null, Time.Day, Time.Sunrise, Time.Evening, Time.Twilight, Time.Night)
		val timeNames = listOf(R.string.time_auto, R.string.time_day, R.string.time_sunrise, R.string.time_evening, R.string.time_twilight, R.string.time_night).map(::getString)
		root.addView(text(getString(R.string.time_title), 15f, MUTE).apply { setPadding(0, dp(S2), 0, 0) })
		root.addView(HorizontalScrollView(this).apply {
			isHorizontalScrollBarEnabled = false
			addView(options(timeNames, times.indexOf(prefs.time)) { prefs.time = times[it] })
		})

		root.addView(toggle(R.string.breathing_title, prefs.breathing) { prefs.breathing = it })
		root.addView(toggle(R.string.pages_title, prefs.pages) { prefs.pages = it })
		if (prefs.pages && prefs.launcherPages == false) root.addView(text(getString(R.string.pages_silent, prefs.launcherSaid), 13f, MUTE))
		root.addView(toggle(R.string.life_title, prefs.life) { prefs.life = it })
		val grades = listOf(R.string.grade_natural, R.string.grade_cinema, R.string.grade_film, R.string.grade_vivid, R.string.grade_mono, R.string.grade_faded)
		root.addView(text(getString(R.string.grade_title), 15f, MUTE).apply { setPadding(0, dp(S2), 0, 0) })
		root.addView(HorizontalScrollView(this).apply {
			isHorizontalScrollBarEnabled = false
			addView(options(grades.map(::getString), prefs.grade) { prefs.grade = it })
		})

		root.addView(toggle(R.string.clock_title, prefs.clock) { prefs.clock = it })
		if (prefs.clock) city(root)

		root.addView(toggle(R.string.sync_title, prefs.sync) { on ->
			prefs.sync = on
			if (on && !Sync.allowed(this)) askLocation()
			else sync.refresh(force = true)
		})
		if (prefs.sync) {
			val here = Sync.allowed(this)
			root.addView(text(getString(if (here) R.string.sync_here else R.string.sync_zermatt), 13f, MUTE))
			if (!here) root.addView(link(R.string.sync_ask) { askLocation() })
		} else {
			// by hand: the weather from the switches; snow brings its own clouds
			root.addView(toggle(R.string.clouds_title, prefs.clouds) { prefs.clouds = it })
			root.addView(toggle(R.string.fog_title, prefs.fog) { prefs.fog = it })
			root.addView(toggle(if (prefs.place.summer) R.string.rainfall_title else R.string.snowfall_title, prefs.snowfall) { prefs.snowfall = it })
		}

		root.addView(link(R.string.set_live) {
			// the direct preview first; a system without it, or that refuses it, gets the list of live
			// wallpapers, then its own wallpaper picker
			setLive(listOf(wallpapers.livePreview(), wallpapers.liveChooser(), wallpapers.systemPicker()))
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
		otherLink = link(R.string.update_by_hand) {}.also { root.addView(it) }
		updateNote = text(updateText, 13f, MUTE).also { root.addView(it) }
		showUpdate()
		root.addView(toggle(R.string.update_auto, journal.auto) { on -> journal.auto = on; if (on) askNotices() })
		if (Build.MANUFACTURER.equals("xiaomi", ignoreCase = true)) {
			root.addView(link(R.string.update_help) { helpOpen = !helpOpen; render() })
			if (helpOpen) {
				root.addView(text(getString(R.string.update_steps), 13f, MUTE))
				root.addView(link(R.string.update_settings) { startActivity(Intent(Settings.ACTION_APPLICATION_DETAILS_SETTINGS, "package:$packageName".toUri())) })
			}
		}
		root.addView(link(R.string.update_log) { logOpen = !logOpen; render() })
		if (logOpen) root.addView(text(journal.lines.ifEmpty { getString(R.string.update_log_none) }, 12f, MUTE).apply { setTextIsSelectable(true) })
	}

	/** An update done or found in the background can only be told of; denied twice, Android asks no more. */
	private fun askNotices() {
		if (!Notices.allowed(this)) requestPermissions(arrayOf(Manifest.permission.POST_NOTIFICATIONS), NOTICES)
	}

	/**
	 * The second city: its name, a tap to pick another. Picking, a field to type the city in and the
	 * cities whose names start with it, or none.
	 */
	private fun city(root: LinearLayout) {
		val chosen = prefs.second?.let { Dial.cityName(it, locale()) } ?: getString(R.string.city_none)
		root.addView(choice(R.string.city_title, listOf(chosen), 0) { picking = !picking; typed = "" })
		if (!picking) return
		val all = Dial.cities(locale())
		val found = LinearLayout(this).apply { orientation = LinearLayout.VERTICAL }
		fun show() {
			found.removeAllViews()
			val t = typed.trim().lowercase(locale())
			found.addView(link(R.string.city_none) { prefs.second = null; picking = false; render() })
			if (t.isEmpty()) return
			all.filter { it.second.startsWith(t) }.take(CITIES).forEach { (id, name) ->
				found.addView(text(name, 16f, INK).apply {
					minHeight = dp(TARGET)
					gravity = Gravity.CENTER_VERTICAL
					setOnClickListener { prefs.second = id; picking = false; render() }
				})
			}
		}
		root.addView(EditText(this).apply {
			hint = getString(R.string.city_hint)
			setTextColor(INK)
			setHintTextColor(MUTE)
			isSingleLine = true
			setText(typed)
			setSelection(typed.length)
			addTextChangedListener(object : TextWatcher {
				override fun beforeTextChanged(s: CharSequence?, start: Int, count: Int, after: Int) {}
				override fun onTextChanged(s: CharSequence?, start: Int, before: Int, count: Int) {}
				override fun afterTextChanged(s: Editable?) { typed = s?.toString().orEmpty(); show() }
			})
		})
		root.addView(found)
		show()
	}

	/** Tries [ways] in turn until one opens; when none does, says how to set it by hand. */
	private fun setLive(ways: List<Intent>) {
		val way = ways.firstOrNull()
		if (way == null) {
			settingLive = false
			status?.text = getString(R.string.live_not_set)
			return
		}
		settingLive = true
		val opened = try {
			startActivity(way)
			true
		} catch (_: ActivityNotFoundException) {
			false
		} catch (_: SecurityException) {
			false
		}
		if (!opened) return setLive(ways.drop(1))
		// Xiaomi's Chinese HyperOS takes the direct preview and shows nothing: if this screen is still
		// in front a moment later, nothing opened
		window.decorView.postDelayed({ if (!paused && !isDestroyed) setLive(ways.drop(1)) }, NOTHING_MS)
	}

	/** Asks GitHub for a newer release; [quiet] says nothing when there is none or no answer. */
	private fun look(quiet: Boolean) {
		if (Updater.stage == Updater.Stage.Loading) return
		if (!quiet) note(R.string.update_checking)
		thread {
			val l = updater.look()
			runOnUiThread {
				release = (l as? Updater.Look.Newer)?.release
				when {
					quiet -> {}
					l is Updater.Look.Newer -> note(null)
					l is Updater.Look.Newest -> note(R.string.update_none)
					// say why: "newest" when GitHub did not answer hid a phone that never heard of updates
					else -> note(R.string.update_unknown, (l as Updater.Look.Unknown).why.let { if (it == 0) "-" else it.toString() })
				}
				showUpdate()
			}
		}
	}

	private fun showUpdate() {
		val link = updateLink ?: return
		val r = release
		link.text = if (r != null) getString(R.string.update_to, r.name) else getString(R.string.update_check)
		val loading = Updater.stage == Updater.Stage.Loading
		link.alpha = if (loading) .4f else 1f
		link.setOnClickListener { if (r != null) update(r) else look(quiet = false) }
		// beside it from the start: where the session's dialog never comes, nothing tells the app so
		otherLink?.apply {
			visibility = if (r != null && !loading) View.VISIBLE else View.GONE
			text = getString(if (journal.byHand) R.string.update_by_itself else R.string.update_by_hand)
			setOnClickListener { if (r != null) { journal.byHand = !journal.byHand; update(r) } }
		}
		updateNote?.text = updateText
	}

	private fun note(res: Int?, vararg args: Any) {
		updateText = if (res == null) "" else getString(res, *args)
		showUpdate()
	}

	/** Downloads [r], checks it, and hands it to Android's installer, the way the user last chose. */
	private fun update(r: Release) {
		if (!updater.allowed()) {
			// once: Android lets an app install others only when the user says so
			note(R.string.update_allow)
			startActivity(Intent(Settings.ACTION_MANAGE_UNKNOWN_APP_SOURCES, "package:$packageName".toUri()))
			return
		}
		if (!Updater.claim()) return
		askNotices()
		note(R.string.update_progress, 0)
		thread {
			try {
				val f = updater.fetch(r) { p -> runOnUiThread { note(R.string.update_progress, p) } }
				if (journal.byHand) {
					val i = updater.byHand(f)
					Updater.stage = Updater.Stage.Idle
					runOnUiThread { note(R.string.update_opened); if (!paused) open(i) else Updater.confirm = i }
				} else {
					runOnUiThread { note(R.string.update_checked) }
					updater.install(f)
				}
			} catch (e: Updater.Failed) {
				Updater.stage = Updater.Stage.Idle
				runOnUiThread {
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
