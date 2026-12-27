package io.github.winerar.mountains.settings

import android.Manifest
import android.app.Activity
import android.content.ActivityNotFoundException
import android.content.Intent
import android.content.pm.PackageInstaller
import android.app.WallpaperManager
import android.content.res.ColorStateList
import android.graphics.Canvas
import android.graphics.Color
import android.graphics.Paint
import android.graphics.drawable.GradientDrawable
import android.graphics.drawable.InsetDrawable
import android.os.Build
import android.os.Bundle
import android.os.SystemClock
import android.provider.Settings
import android.text.Editable
import android.text.TextWatcher
import android.text.format.DateFormat
import android.util.TypedValue
import android.view.Gravity
import android.view.HapticFeedbackConstants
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
import android.widget.SeekBar
import android.widget.Switch
import android.widget.TextView
import androidx.core.net.toUri
import androidx.core.view.WindowCompat
import io.github.winerar.mountains.BuildConfig
import io.github.winerar.mountains.Level
import io.github.winerar.mountains.Prefs
import io.github.winerar.mountains.R
import io.github.winerar.mountains.gl.Pace
import io.github.winerar.mountains.motion.Motion
import io.github.winerar.mountains.motion.Stage
import io.github.winerar.mountains.scene.CLOCK_LOW
import io.github.winerar.mountains.scene.CLOCK_Y
import io.github.winerar.mountains.scene.OVER
import io.github.winerar.mountains.scene.PLACES
import io.github.winerar.mountains.scene.Time
import io.github.winerar.mountains.scene.clockMiddle
import io.github.winerar.mountains.scene.clockRoom
import io.github.winerar.mountains.scene.snap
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
import java.util.Calendar
import kotlin.math.abs
import kotlin.math.hypot
import kotlin.math.roundToInt

/** Space in dp. */
private const val S2 = 8
private const val S4 = 16
private const val S5 = 24

/** The preview takes this share of the screen's height, or of its width when that is the longer. */
private const val PREVIEW_SHARE = 0.44f

/** A slider goes from its least to its most in this many steps. */
private const val STEPS = 100

/** The screen's parts, each with its tab, and the sliders each puts back. */
private enum class Part(val title: Int, val levels: List<Level>) {
	View(R.string.part_view, listOf(Level.Sunrise, Level.Evening)),
	Weather(R.string.part_weather, listOf(Level.Clouds, Level.Fall, Level.Fog, Level.Wind, Level.Trees, Level.Mist)),
	Motion(R.string.part_motion, listOf(Level.Turn, Level.Breath, Level.Close, Level.Step, Level.Speed)),
	Colour(R.string.part_colour, listOf(Level.LookAmount, Level.Brightness, Level.Contrast, Level.Saturation, Level.Warmth, Level.Glow, Level.Vignette, Level.Grain)),
	Clock(R.string.part_clock, listOf(Level.ClockSize, Level.ClockInk, Level.ClockX, Level.ClockY)),
	App(R.string.part_app, emptyList()),
}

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

/** And of the part shown. */
private const val PART = "part"

/** Tap targets are at least this tall, in dp. */
private const val TARGET = 48

/** How near a line the clock is pulled to it, dp. */
private const val SNAP = 8

private const val INK = Color.WHITE
private const val MUTE = 0xFF8A93A3.toInt()
private const val PAGE = 0xFF0B0F16.toInt()

/**
 * The app's one screen: the wallpaper as it will be, always in sight, over it all; under it the settings,
 * a part at a time, and at the foot the way to put it on the phone. Plain views, so the APK stays small.
 */
class SettingsActivity : Activity() {
	private val prefs by lazy { Prefs(this) }
	private val wallpapers by lazy { Wallpapers(this) }
	private val sync by lazy { Sync(this, prefs) }
	/** The wallpaper itself, drawn as on the phone: the look, the weather and the motion as set. */
	private val painter by lazy { Painter(assets, Motion(prefs.look())) }
	private val preview by lazy { previewView() }
	private val body by lazy { LinearLayout(this).apply { orientation = LinearLayout.VERTICAL } }
	private val scroll by lazy { ScrollView(this).apply { isVerticalScrollBarEnabled = false; addView(body) } }
	private val tabs by lazy { HorizontalScrollView(this).apply { isHorizontalScrollBarEnabled = false } }
	private val foot by lazy { LinearLayout(this).apply { orientation = LinearLayout.VERTICAL } }
	private var part = Part.View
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
		part = Part.entries[savedInstanceState?.getInt(PART) ?: 0]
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
		out.putInt(PART, part.ordinal)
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
			if (WallpaperManager.getInstance(this).wallpaperInfo?.packageName != packageName) say(R.string.live_not_set)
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
		painter.clock(prefs.face(DateFormat.is24HourFormat(this), locale()))
	}

	private fun locale() = resources.configuration.locales[0]

	/**
	 * The preview: one surface kept across redraws of the screen, in the phone's own shape. A tap
	 * goes between the home and the lock screen, a swipe turns the pages, or moves the clock while its part is open.
	 */
	private fun previewView() = object : SurfaceView(this) {
		private val slop = ViewConfiguration.get(context).scaledTouchSlop
		private var downX = 0f
		private var downY = 0f
		private var from = .5f
		/** Where the clock was as the finger came down. */
		private var clockX = 0f
		private var clockY = 0f
		private var offset = .5f
		private var swiped = false
		/** What the clock is lined up with as it is carried: a line shows there. */
		private var onX = false
		private var onY = false
		private val line = Paint().apply {
			color = INK
			strokeWidth = dp(1).toFloat()
		}

		init {
			// or the lines over the picture would never be drawn
			setWillNotDraw(false)
			contentDescription = getString(R.string.preview_description)
			holder.addCallback(object : SurfaceHolder.Callback {
				override fun surfaceCreated(holder: SurfaceHolder) = painter.attach(holder.surface)
				override fun surfaceChanged(holder: SurfaceHolder, format: Int, width: Int, height: Int) = painter.resize(width, height)
				override fun surfaceDestroyed(holder: SurfaceHolder) = painter.detach()
			})
		}

		override fun onTouchEvent(e: MotionEvent): Boolean {
			when (e.actionMasked) {
				MotionEvent.ACTION_DOWN -> {
					downX = e.x
					downY = e.y
					from = offset
					swiped = false
					val room = clockRoom(width.toFloat() / height, prefs[Level.ClockSize])
					clockX = prefs[Level.ClockX].coerceIn(-room, room)
					clockY = prefs[Level.ClockY]
				}
				MotionEvent.ACTION_MOVE -> if (part == Part.Clock && prefs.clock) {
					if (swiped || hypot(e.x - downX, e.y - downY) > slop) {
						swiped = true
						carry(e)
					}
				} else if (swiped || abs(e.x - downX) > slop) {
					swiped = true
					offset = (from - (e.x - downX) / width).coerceIn(0f, 1f)
					val o = offset
					painter.act { it.scroll(o) }
				}
				// the way back to the usual place shows once it has moved
				MotionEvent.ACTION_UP -> {
					guides(x = false, y = false)
					if (!swiped) performClick() else if (part == Part.Clock) render()
				}
				MotionEvent.ACTION_CANCEL -> guides(x = false, y = false)
			}
			return true
		}

		/**
		 * The clock goes with the finger, as far as it stays whole and in sight, and holds to the middle
		 * across, and to its usual height or the middle down the screen, once near them.
		 */
		private fun carry(e: MotionEvent) {
			val size = prefs[Level.ClockSize]
			val room = clockRoom(width.toFloat() / height, size)
			val near = dp(SNAP).toFloat() / height / OVER
			val low = if (prefs.clockFront) Level.ClockY.min else CLOCK_LOW
			val x = (clockX + (e.x - downX) / height / OVER).coerceIn(-room, room)
			val y = (clockY - (e.y - downY) / height / OVER).coerceIn(low, Level.ClockY.max)
			val heldX = snap(x, near, 0f)
			val heldY = snap(y, near, CLOCK_Y, clockMiddle(size))?.takeIf { it >= low }
			prefs[Level.ClockX] = heldX ?: x
			prefs[Level.ClockY] = heldY ?: y
			guides(heldX != null, heldY != null)
		}

		private fun guides(x: Boolean, y: Boolean) {
			if (x && !onX || y && !onY) performHapticFeedback(HapticFeedbackConstants.CLOCK_TICK)
			onX = x
			onY = y
			invalidate()
		}

		override fun onDrawForeground(canvas: Canvas) {
			super.onDrawForeground(canvas)
			if (onX) canvas.drawLine(width / 2f, 0f, width / 2f, height.toFloat(), line)
			if (onY) {
				// through the digits' middle
				val at = height * (.5f - (prefs[Level.ClockY] - clockMiddle(prefs[Level.ClockSize])) * OVER)
				canvas.drawLine(0f, at, width.toFloat(), at, line)
			}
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

	/** The lock screen at once, for a slider that changes it; [leave] then unlocks. */
	private fun lock(leave: Boolean) {
		val now = SystemClock.uptimeMillis()
		painter.act {
			if (leave || it.target != Stage.Lock) it.go(Stage.Lock, now, jump = true)
			if (leave) it.go(Stage.Home, now)
		}
	}

	/**
	 * The screen once: the preview stays put while the settings beside it are redrawn, so its surface
	 * and its frame loop live on through every change. Over the settings, or left of them on a wide screen.
	 */
	private fun page() {
		val screen = resources.displayMetrics
		val wide = screen.widthPixels > screen.heightPixels
		foot.addView(text("", 13f, MUTE).also { status = it; it.visibility = View.GONE })
		foot.addView(text(getString(R.string.set_live), 16f, PAGE).apply {
			gravity = Gravity.CENTER
			minHeight = dp(TARGET)
			background = pill(INK)
			// the direct preview first; a system without it, or that refuses it, gets the list of live
			// wallpapers, then its own wallpaper picker
			setOnClickListener { setLive(listOf(wallpapers.livePreview(), wallpapers.liveChooser(), wallpapers.systemPicker())) }
		})
		val panel = LinearLayout(this).apply {
			orientation = LinearLayout.VERTICAL
			addView(tabs, LinearLayout.LayoutParams(MATCH_PARENT, WRAP_CONTENT))
			addView(scroll, LinearLayout.LayoutParams(MATCH_PARENT, 0, 1f))
			addView(foot, LinearLayout.LayoutParams(MATCH_PARENT, WRAP_CONTENT))
		}
		val long = if (wide) screen.widthPixels else screen.heightPixels
		val short = if (wide) screen.heightPixels else screen.widthPixels
		val size = (long * PREVIEW_SHARE).toInt()
		val across = size * short / long
		val root = LinearLayout(this).apply {
			orientation = if (wide) LinearLayout.HORIZONTAL else LinearLayout.VERTICAL
			addView(preview, (if (wide) LinearLayout.LayoutParams(size, across) else LinearLayout.LayoutParams(across, size)).apply { gravity = Gravity.CENTER })
			addView(panel, if (wide) LinearLayout.LayoutParams(0, MATCH_PARENT, 1f).apply { marginStart = dp(S4) } else LinearLayout.LayoutParams(MATCH_PARENT, 0, 1f).apply { topMargin = dp(S2) })
			setOnApplyWindowInsetsListener { v, insets ->
				val bars = insets.getInsets(WindowInsets.Type.systemBars() or WindowInsets.Type.displayCutout() or WindowInsets.Type.ime())
				v.setPadding(bars.left + dp(S4), bars.top + dp(S2), bars.right + dp(S4), bars.bottom + dp(S2))
				// typing a city leaves little room: all of it for the names found
				val typing = insets.isVisible(WindowInsets.Type.ime())
				tabs.visibility = if (typing) View.GONE else View.VISIBLE
				foot.visibility = tabs.visibility
				insets
			}
		}
		// Android 15 does this by itself; before it the system keeps the bars and the keyboard from the listener
		WindowCompat.enableEdgeToEdge(window)
		setContentView(root)
	}

	/** The part shown, built anew; the scroll stays where it was unless the part is another. */
	private fun render() {
		val at = scroll.scrollY
		showTabs()
		body.removeAllViews()
		body.setPadding(0, dp(S2), 0, dp(S5))
		updateLink = null
		otherLink = null
		updateNote = null
		when (part) {
			Part.View -> view()
			Part.Weather -> weather()
			Part.Motion -> motion()
			Part.Colour -> colour()
			Part.Clock -> clock()
			Part.App -> app()
		}
		if (part.levels.any { prefs[it] != it.usual }) body.addView(link(R.string.reset) { prefs.reset(part.levels); render() })
		scroll.post { scroll.scrollTo(0, at) }
	}

	private fun showTabs() {
		val names = Part.entries.map { getString(it.title) + if (it == Part.App && release != null) " •" else "" }
		val at = tabs.scrollX
		tabs.removeAllViews()
		val words = options(names, part.ordinal, pad = 10) {
			if (part == Part.Motion) painter.act { m -> if (m.target != Stage.Home) m.go(Stage.Home, SystemClock.uptimeMillis()) }
			part = Part.entries[it]
			// the clock is only on the home screen
			if (part == Part.Clock) painter.act { m -> if (m.target != Stage.Home) m.go(Stage.Home, SystemClock.uptimeMillis()) }
			picking = false
			scroll.scrollTo(0, 0)
		}
		tabs.addView(words)
		tabs.post { tabs.scrollTo(at, 0); reveal(tabs, words.getChildAt(part.ordinal)) }
	}

	private fun view() {
		val places = PLACES.map {
			getString(when (it.id) {
				"zermatt" -> R.string.place_zermatt
				"riffelsee" -> R.string.place_riffelsee
				"ararat" -> R.string.place_ararat
				else -> R.string.place_fitzroy
			})
		}
		choice(R.string.place_title, places, PLACES.indexOf(prefs.place)) { prefs.place = PLACES[it] }
		val times = listOf(null, Time.Sunrise, Time.Day, Time.Evening, Time.Twilight, Time.Night)
		choice(R.string.time_title, listOf(R.string.time_auto, R.string.time_sunrise, R.string.time_day, R.string.time_evening, R.string.time_twilight, R.string.time_night).map(::getString), times.indexOf(prefs.time)) { prefs.time = times[it] }
		if (prefs.time == null) {
			slider(Level.Sunrise, R.string.sunrise_at)
			slider(Level.Evening, R.string.evening_at)
		}
		body.addView(note(R.string.preview_hint))
	}

	private fun weather() {
		toggle(R.string.sync_title, prefs.sync) { on ->
			prefs.sync = on
			if (on && !Sync.allowed(this)) askLocation()
			else sync.refresh(force = true)
		}
		if (prefs.sync) {
			val here = Sync.allowed(this)
			body.addView(note(if (here) R.string.sync_here else R.string.sync_zermatt))
			if (!here) body.addView(link(R.string.sync_ask) { askLocation() })
		} else {
			slider(Level.Clouds, R.string.clouds_title)
			slider(Level.Fall, if (prefs.place.summer) R.string.rainfall_title else R.string.snowfall_title)
			body.addView(note(R.string.fall_note))
			slider(Level.Fog, R.string.fog_title)
			slider(Level.Wind, R.string.wind_title)
			if (prefs.place.snowyTrees) slider(Level.Trees, R.string.trees_title)
		}
		slider(Level.Mist, R.string.mist_title)
	}

	private fun motion() {
		toggle(R.string.life_title, prefs.life) { prefs.life = it }
		slider(Level.Turn, R.string.pages_title)
		if (prefs[Level.Turn] > 0f && prefs.launcherPages == false) body.addView(text(getString(R.string.pages_silent, prefs.launcherSaid), 13f, MUTE))
		slider(Level.Breath, R.string.breathing_title)
		slider(Level.Close, R.string.close_title, moved = { lock(leave = false) })
		slider(Level.Step, R.string.step_title, left = { lock(leave = true) })
		slider(Level.Speed, R.string.speed_title, left = { lock(leave = true) })
		choice(R.string.rate_title, Prefs.RATES.map { it.toString() }, Prefs.RATES.indexOf(prefs.rate)) { prefs.rate = Prefs.RATES[it] }
		body.addView(note(R.string.rate_note))
	}

	private fun colour() {
		val grades = listOf(R.string.grade_natural, R.string.grade_cinema, R.string.grade_film, R.string.grade_vivid, R.string.grade_mono, R.string.grade_faded)
		choice(R.string.grade_title, grades.map(::getString), prefs.grade) { prefs.grade = it }
		if (prefs.grade > 0) slider(Level.LookAmount, R.string.look_amount)
		slider(Level.Brightness, R.string.brightness_title)
		slider(Level.Contrast, R.string.contrast_title)
		slider(Level.Saturation, R.string.saturation_title)
		slider(Level.Warmth, R.string.warmth_title)
		slider(Level.Glow, R.string.glow_title)
		slider(Level.Vignette, R.string.vignette_title)
		slider(Level.Grain, R.string.grain_title)
	}

	private fun clock() {
		toggle(R.string.clock_title, prefs.clock) { prefs.clock = it }
		if (!prefs.clock) return
		if (prefs.launcherPages == false) body.addView(note(R.string.clock_everywhere))
		body.addView(note(R.string.clock_move))
		toggle(R.string.front_title, prefs.clockFront) { prefs.clockFront = it }
		slider(Level.ClockSize, R.string.size_title)
		slider(Level.ClockInk, R.string.ink_title)
		city(body)
	}

	private fun app() {
		body.addView(note(R.string.lock_note))
		body.addView(link(R.string.set_still) {
			val place = prefs.place
			val time = prefs.timeNow()
			thread {
				val ok = wallpapers.setStillLock(place, time)
				runOnUiThread { say(if (ok) R.string.still_done else R.string.still_failed) }
			}
		})
		body.addView(text(getString(R.string.version, BuildConfig.VERSION_NAME), 13f, MUTE).apply { setPadding(0, dp(S4), 0, 0) })
		Pace.last?.let { body.addView(text(getString(R.string.frame_took, it.moving, (it.movingSize * 100f).roundToInt(), it.resting, (it.restingSize * 100f).roundToInt()), 13f, MUTE)) }
		updateLink = link(R.string.update_check) {}.also { body.addView(it) }
		otherLink = link(R.string.update_by_hand) {}.also { body.addView(it) }
		updateNote = text(updateText, 13f, MUTE).also { body.addView(it) }
		showUpdate()
		toggle(R.string.update_auto, journal.auto) { on -> journal.auto = on; if (on) askNotices() }
		if (Build.MANUFACTURER.equals("xiaomi", ignoreCase = true)) {
			body.addView(link(R.string.update_help) { helpOpen = !helpOpen; render() })
			if (helpOpen) {
				body.addView(note(R.string.update_steps))
				body.addView(link(R.string.update_settings) { startActivity(Intent(Settings.ACTION_APPLICATION_DETAILS_SETTINGS, "package:$packageName".toUri())) })
			}
		}
		body.addView(link(R.string.update_log) { logOpen = !logOpen; render() })
		if (logOpen) body.addView(text(journal.lines.ifEmpty { getString(R.string.update_log_none) }, 12f, MUTE).apply { setTextIsSelectable(true) })
	}

	/** Says how setting a wallpaper went, over the button. */
	private fun say(res: Int) {
		status?.text = getString(res)
		status?.visibility = View.VISIBLE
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
		choice(R.string.city_title, listOf(chosen), 0) { picking = !picking; typed = "" }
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
			say(R.string.live_not_set)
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
				showTabs()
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

	/** A title and under it its words, one of them chosen; a tap chooses another and redraws the part. */
	private fun choice(title: Int, options: List<String>, chosen: Int, pick: (Int) -> Unit) {
		body.addView(text(getString(title), 15f, MUTE).apply { setPadding(0, dp(S2), 0, 0) })
		val row = HorizontalScrollView(this)
		row.isHorizontalScrollBarEnabled = false
		val words = options(options, chosen, pick = pick)
		row.addView(words)
		body.addView(row)
		row.post { words.getChildAt(chosen)?.let { reveal(row, it) } }
	}

	/** The chosen word may be past the row's edge. */
	private fun reveal(row: HorizontalScrollView, word: View) {
		if (word.right > row.scrollX + row.width) row.scrollTo(word.right - row.width, 0)
		else if (word.left < row.scrollX) row.scrollTo(word.left, 0)
	}

	private fun options(options: List<String>, chosen: Int, pad: Int = S4, pick: (Int) -> Unit): LinearLayout =
		LinearLayout(this).apply {
			orientation = LinearLayout.HORIZONTAL
			gravity = Gravity.CENTER_VERTICAL
			options.forEachIndexed { i, name ->
				addView(text(name, 15f, if (i == chosen) PAGE else INK).apply {
					minHeight = dp(TARGET)
					gravity = Gravity.CENTER_VERTICAL
					isSelected = i == chosen
					// the pill is lower than the target a finger needs
					if (i == chosen) background = InsetDrawable(pill(INK), 0, dp(6), 0, dp(6))
					// after the background, which brings a padding of its own
					setPadding(dp(pad), 0, dp(pad), 0)
					setOnClickListener { pick(i); render() }
				}, LinearLayout.LayoutParams(WRAP_CONTENT, WRAP_CONTENT))
			}
		}

	private fun pill(color: Int) = GradientDrawable().apply { setColor(color); cornerRadius = dp(TARGET) / 2f }

	private fun toggle(title: Int, on: Boolean, set: (Boolean) -> Unit) {
		body.addView(Switch(this).apply {
			text = getString(title)
			setTextColor(INK)
			setTextSize(TypedValue.COMPLEX_UNIT_SP, 15f)
			minHeight = dp(TARGET)
			isChecked = on
			val states = arrayOf(intArrayOf(android.R.attr.state_checked), intArrayOf())
			thumbTintList = ColorStateList(states, intArrayOf(INK, MUTE))
			trackTintList = ColorStateList(states, intArrayOf(INK, MUTE))
			setOnCheckedChangeListener { _, now -> set(now); render() }
		}, LinearLayout.LayoutParams(MATCH_PARENT, WRAP_CONTENT))
	}

	/**
	 * A slider for [level], its value beside its title. The preview follows the finger: [moved] on every
	 * step, [left] once it is let go.
	 */
	private fun slider(level: Level, title: Int, moved: () -> Unit = {}, left: () -> Unit = {}) {
		val value = text(said(level), 15f, INK).apply { layoutParams = LinearLayout.LayoutParams(WRAP_CONTENT, WRAP_CONTENT) }
		body.addView(LinearLayout(this).apply {
			setPadding(0, dp(S2), 0, 0)
			addView(text(getString(title), 15f, MUTE), LinearLayout.LayoutParams(0, WRAP_CONTENT, 1f))
			addView(value)
		})
		val span = level.max - level.min
		body.addView(SeekBar(this).apply {
			contentDescription = getString(title)
			stateDescription = value.text
			max = STEPS
			progress = ((prefs[level] - level.min) / span * STEPS).roundToInt()
			thumbTintList = ColorStateList.valueOf(INK)
			progressTintList = ColorStateList.valueOf(INK)
			progressBackgroundTintList = ColorStateList.valueOf(MUTE)
			setOnSeekBarChangeListener(object : SeekBar.OnSeekBarChangeListener {
				override fun onProgressChanged(bar: SeekBar, progress: Int, fromUser: Boolean) {
					if (!fromUser) return
					prefs[level] = level.min + span * progress / STEPS
					value.text = said(level)
					stateDescription = value.text
					moved()
				}
				override fun onStartTrackingTouch(bar: SeekBar) {}
				// what depends on the value, such as the way back to the usual ones, shows once it is set
				override fun onStopTrackingTouch(bar: SeekBar) { left(); render() }
			})
		}, LinearLayout.LayoutParams(MATCH_PARENT, dp(TARGET - S2)))
	}

	/** A slider's value in words: an hour, or a percentage of its scale. */
	private fun said(level: Level): String {
		val v = prefs[level]
		return when (level) {
			Level.Sunrise, Level.Evening -> {
				val at = Calendar.getInstance().apply { set(Calendar.HOUR_OF_DAY, v.toInt() / 60); set(Calendar.MINUTE, v.toInt() % 60) }
				DateFormat.getTimeFormat(this).format(at.time)
			}
			Level.Vignette, Level.Grain -> getString(R.string.percent, (v / level.max * 100f).roundToInt())
			else -> getString(R.string.percent, (v * 100f).roundToInt())
		}
	}

	private fun note(res: Int) = text(getString(res), 13f, MUTE)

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
