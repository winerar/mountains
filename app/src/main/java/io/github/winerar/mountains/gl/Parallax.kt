package io.github.winerar.mountains.gl

import android.graphics.Bitmap
import android.opengl.GLES30
import android.opengl.GLUtils
import androidx.core.graphics.createBitmap
import io.github.winerar.mountains.motion.Shot
import io.github.winerar.mountains.scene.CLOCK_LOW
import io.github.winerar.mountains.scene.CLOCK_W
import io.github.winerar.mountains.scene.CLOCK_Y
import io.github.winerar.mountains.scene.DECK_SPAN
import io.github.winerar.mountains.scene.Gloom
import io.github.winerar.mountains.scene.OVER
import io.github.winerar.mountains.scene.Place
import io.github.winerar.mountains.scene.Sky
import io.github.winerar.mountains.scene.Time
import io.github.winerar.mountains.scene.clockRoom
import io.github.winerar.mountains.wallpaper.Face
import java.nio.ByteBuffer
import java.nio.ByteOrder
import kotlin.math.roundToInt
import kotlin.math.tan

/**
 * Draws a baked frame from a camera a few metres off the one it was baked from, using the
 * frame's depth map: near things move more than far ones. Also the lens: a glow round the
 * brightest light, a dim screen-off look, a vignette and grain. And some life: ripples on still water, valley mist, glittering
 * snow, twinkling stars and lights, falling snow. The weather: a deck of clouds baked as light over
 * its plan and drifted with the wind, the flat light under an overcast, fog. And a colour look over it all. One full-screen triangle pair and one fragment
 * shader. Use it on the GL thread.
 */
class Parallax {
	private var glowProgram = 0
	private var hoodProgram = 0
	private var upProgram = 0
	private val fbo = IntArray(2)       // for what is drawn once a picture, and the scene of each frame
	private val stage = IntArray(1)     // the scene's texture
	private var stageW = 0
	private var stageH = 0
	/** Clocks of the graphics chip, each waiting to tell; none where the driver has no such thing. */
	private var clocks = IntArray(0)
	private val running = ArrayDeque<Int>()
	private val tex = IntArray(13)      // colour, the next colour while fading, depth, clouds, the next clouds, the clock, the glow, the next glow, the snowflakes, the near reeds, the next reeds, the fog's banks, the depths round about
	private var srcW = 1
	private var srcH = 1
	private var hasNext = false
	/** How much of the sun's light is in the frame, and in the next: none in one baked under an overcast. */
	private var sunny = 1f
	private var sunnyNext = 1f
	private val quad: ByteBuffer = ByteBuffer.allocateDirect(8 * 4).order(ByteOrder.nativeOrder()).apply {
		asFloatBuffer().put(floatArrayOf(-1f, -1f, 1f, -1f, -1f, 1f, 1f, 1f))
	}
	/** The scene's shader without what is not to be drawn, and where its uniforms are, by what is left out. */
	private val scenes = HashMap<List<String>, Pair<Int, Map<String, Int>>>()

	/**
	 * The shader for [place], [fading] into the next frame or not, built when first asked for. What a place never
	 * has is left out: a phone's chip sets room aside for all there is in a shader, drawn or not, and does fewer
	 * pixels at once.
	 */
	private fun scene(place: Place, fading: Boolean): Pair<Int, Map<String, Int>> {
		val without = listOfNotNull("SETTLED".takeIf { !fading }, if (place.summer) "SNOWLESS" else "RAINLESS", "REEDLESS".takeIf { place.reeds == null })
		return scenes.getOrPut(without) {
			val version = FRAGMENT.lineSequence().first()
			val p = link(VERTEX, version + without.joinToString("") { "\n#define $it" } + FRAGMENT.removePrefix(version))
			p to UNIFORMS.associateWith { GLES30.glGetUniformLocation(p, it) }
		}
	}

	/** [place], if known, has its shader built here, where a driver that will not build it is caught. [flakes]: the snowflakes' shapes, flakes.py's sheet; [banks]: the fog's, blender/fog.py's. Both are recycled by the caller. */
	fun start(flakes: Bitmap, banks: Bitmap, place: Place?) {
		if (place != null) scene(place, fading = false)
		glowProgram = link(VERTEX, GLOW)
		hoodProgram = link(VERTEX, HOOD)
		upProgram = link(VERTEX, ENLARGE)
		GLES30.glGenTextures(1, stage, 0)
		if (GLES30.glGetString(GLES30.GL_EXTENSIONS).orEmpty().contains("GL_EXT_disjoint_timer_query")) {
			clocks = IntArray(4)
			GLES30.glGenQueries(clocks.size, clocks, 0)
		}
		GLES30.glGenTextures(tex.size, tex, 0)
		GLES30.glGenFramebuffers(2, fbo, 0)
		upload(tex[8], flakes, GLES30.GL_LINEAR)
		mipmaps(tex[8])
		upload(tex[11], banks, GLES30.GL_LINEAR)
		GLES30.glTexParameteri(GLES30.GL_TEXTURE_2D, GLES30.GL_TEXTURE_WRAP_S, GLES30.GL_REPEAT)
	}

	/** Shows [color], [sunlit] or baked under an overcast, with [depth], its cloud deck [clouds] (none: a clear sky) and its near [reeds]; all are recycled by the caller. */
	fun frame(color: Bitmap, depth: Bitmap, clouds: Bitmap?, reeds: Bitmap?, sunlit: Boolean) {
		sunny = if (sunlit) 1f else 0f
		srcW = color.width
		srcH = color.height
		upload(tex[0], color, GLES30.GL_LINEAR)
		upload(tex[2], depth, GLES30.GL_NEAREST)
		hood(depth)
		mipmaps(tex[0])
		glow(tex[6], tex[0], color, sunny)
		deck(tex[3], clouds)
		if (reeds != null) upload(tex[9], reeds, GLES30.GL_LINEAR)
		hasNext = false
	}

	/** Loads the frame to fade to, from the same camera, its deck and its reeds; [fade] in [draw] blends to them. */
	fun next(place: Place, color: Bitmap, clouds: Bitmap?, reeds: Bitmap?, sunlit: Boolean) {
		// built now, not in the fade's first frame, which it would hold up
		scene(place, fading = true)
		sunnyNext = if (sunlit) 1f else 0f
		upload(tex[1], color, GLES30.GL_LINEAR)
		mipmaps(tex[1])
		glow(tex[7], tex[1], color, sunnyNext)
		deck(tex[4], clouds)
		if (reeds != null) upload(tex[10], reeds, GLES30.GL_LINEAR)
		hasNext = true
	}

	/** The clock's face, white on clear, as Dial draws it; recycled by the caller. */
	fun clock(face: Bitmap) {
		upload(tex[5], face, GLES30.GL_LINEAR)
		// its smallest copies are the glow round the digits at night
		mipmaps(tex[5])
	}

	/** The faded-to frame becomes the frame. */
	fun settle() {
		if (!hasNext) return
		var t = tex[0]; tex[0] = tex[1]; tex[1] = t
		t = tex[3]; tex[3] = tex[4]; tex[4] = t
		t = tex[6]; tex[6] = tex[7]; tex[7] = t
		t = tex[9]; tex[9] = tex[10]; tex[10] = t
		sunny = sunnyNext
		hasNext = false
	}

	/** Draws the glow of the frame in [of] into [id], a quarter its size: it is soft. */
	private fun glow(id: Int, of: Int, frame: Bitmap, sunny: Float) {
		into(id, frame.width / 4, frame.height / 4, GLES30.GL_LINEAR)
		GLES30.glUseProgram(glowProgram)
		GLES30.glBindTexture(GLES30.GL_TEXTURE_2D, of)
		GLES30.glUniform1i(GLES30.glGetUniformLocation(glowProgram, "col"), 0)
		GLES30.glUniform2f(GLES30.glGetUniformLocation(glowProgram, "src"), frame.width.toFloat(), frame.height.toFloat())
		GLES30.glUniform1f(GLES30.glGetUniformLocation(glowProgram, "sunny"), sunny)
		GLES30.glActiveTexture(GLES30.GL_TEXTURE2)
		GLES30.glBindTexture(GLES30.GL_TEXTURE_2D, tex[2])
		GLES30.glUniform1i(GLES30.glGetUniformLocation(glowProgram, "dep"), 2)
		quad()
		GLES30.glBindFramebuffer(GLES30.GL_FRAMEBUFFER, 0)
	}

	/** Draws the farthest and the nearest depth round about each patch of [depth], which is in its texture already. */
	private fun hood(depth: Bitmap) {
		into(tex[12], (depth.width + 7) / 8, (depth.height + 7) / 8, GLES30.GL_NEAREST)
		GLES30.glUseProgram(hoodProgram)
		GLES30.glBindTexture(GLES30.GL_TEXTURE_2D, tex[2])
		GLES30.glUniform1i(GLES30.glGetUniformLocation(hoodProgram, "dep"), 0)
		quad()
		GLES30.glBindFramebuffer(GLES30.GL_FRAMEBUFFER, 0)
	}

	/** Makes [id] a picture of [w] by [h] and has the next [quad] draw into it. */
	private fun into(id: Int, w: Int, h: Int, filter: Int) {
		GLES30.glActiveTexture(GLES30.GL_TEXTURE0)
		GLES30.glBindTexture(GLES30.GL_TEXTURE_2D, id)
		for ((k, v) in listOf(
			GLES30.GL_TEXTURE_MIN_FILTER to filter, GLES30.GL_TEXTURE_MAG_FILTER to filter,
			GLES30.GL_TEXTURE_WRAP_S to GLES30.GL_CLAMP_TO_EDGE, GLES30.GL_TEXTURE_WRAP_T to GLES30.GL_CLAMP_TO_EDGE,
		)) GLES30.glTexParameteri(GLES30.GL_TEXTURE_2D, k, v)
		GLES30.glTexImage2D(GLES30.GL_TEXTURE_2D, 0, GLES30.GL_RGBA8, w, h, 0, GLES30.GL_RGBA, GLES30.GL_UNSIGNED_BYTE, null)
		GLES30.glBindFramebuffer(GLES30.GL_FRAMEBUFFER, fbo[0])
		GLES30.glFramebufferTexture2D(GLES30.GL_FRAMEBUFFER, GLES30.GL_COLOR_ATTACHMENT0, GLES30.GL_TEXTURE_2D, id, 0)
		GLES30.glViewport(0, 0, w, h)
	}

	private fun quad() {
		GLES30.glBindBuffer(GLES30.GL_ARRAY_BUFFER, 0)
		GLES30.glEnableVertexAttribArray(0)
		GLES30.glVertexAttribPointer(0, 2, GLES30.GL_FLOAT, false, 0, quad)
		GLES30.glDrawArrays(GLES30.GL_TRIANGLE_STRIP, 0, 4)
	}

	/** A deck's plan wraps round across, as its pattern does; a missing one is a clear sky. */
	private fun deck(id: Int, clouds: Bitmap?) {
		val b = clouds ?: createBitmap(1, 1).apply { eraseColor(0xff000000.toInt()) }
		upload(id, b, GLES30.GL_LINEAR)
		GLES30.glTexParameteri(GLES30.GL_TEXTURE_2D, GLES30.GL_TEXTURE_WRAP_S, GLES30.GL_REPEAT)
		mipmaps(id)
		if (clouds == null) b.recycle()
	}

	/** [seconds] runs the water, mist and snow; it may turn over now and then. [drift]: how far the clouds have gone, in lengths of their pattern. [was]: the light before [time], while one
	 * fades into the other. [clock]: how the clock's face shows, null not at all. [size]: how large the scene is drawn before
	 * it is enlarged to the screen, as a share of the baked frame's own fineness: drawn finer it cost half as much again and showed no more. */
	fun draw(width: Int, height: Int, size: Float, shot: Shot, fade: Float, seed: Float, place: Place, was: Time, time: Time, seconds: Float, drift: Float, clock: Face?) {
		val share = minOf(srcH / OVER / height, 1f) * size
		val timed = clocks.firstOrNull { it !in running }
		if (timed != null) GLES30.glBeginQuery(TIME_ELAPSED, timed)
		stage((width * share).roundToInt().coerceAtLeast(1), (height * share).roundToInt().coerceAtLeast(1))
		val (program, u) = scene(place, hasNext)
		GLES30.glUseProgram(program)
		fun bind(unit: Int, id: Int, name: String) {
			GLES30.glActiveTexture(GLES30.GL_TEXTURE0 + unit)
			GLES30.glBindTexture(GLES30.GL_TEXTURE_2D, id)
			GLES30.glUniform1i(u.getValue(name), unit)
		}
		bind(0, tex[0], "col"); bind(1, if (hasNext) tex[1] else tex[0], "nxt"); bind(2, tex[2], "dep")
		bind(3, tex[3], "cld"); bind(4, if (hasNext) tex[4] else tex[3], "cldn"); bind(5, tex[5], "clk")
		bind(6, tex[6], "glow"); bind(7, if (hasNext) tex[7] else tex[6], "glown"); bind(8, tex[8], "flk")
		bind(9, tex[9], "rds"); bind(10, if (hasNext) tex[10] else tex[9], "rdsn"); bind(11, tex[11], "bnk"); bind(12, tex[12], "hod")
		val focal = (srcH / 2f) / tan(Math.toRadians(place.vfov / 2.0).toFloat())
		GLES30.glUniform2f(u.getValue("src"), srcW.toFloat(), srcH.toFloat())
		// the screen shows the frame's whole height; its width is the screen's share of it
		GLES30.glUniform2f(u.getValue("view"), srcH * width.toFloat() / height, srcH.toFloat())
		GLES30.glUniform1f(u.getValue("f"), focal)
		GLES30.glUniform1f(u.getValue("px"), srcH / 900f)
		// closer on the lock screen, about the summit, which moves from where the lock screen has it to its own place
		GLES30.glUniform1f(u.getValue("zoom"), shot.zoom)
		val (sx, sy) = place.peakAt
		val atX = place.lockX ?: sx
		val atY = sy + (place.lockY - sy) * shot.near
		GLES30.glUniform4f(u.getValue("pin"), sx * srcH, sy * srcH, (sx + (atX - sx) * shot.near) * srcH, atY * srcH)
		GLES30.glUniform3f(u.getValue("T"), shot.tx, shot.ty, shot.tz)
		GLES30.glUniform1f(u.getValue("yaw"), shot.yaw)
		GLES30.glUniform1f(u.getValue("awake"), shot.awake)
		GLES30.glUniform1f(u.getValue("bloom"), shot.bloom)
		GLES30.glUniform1f(u.getValue("vign"), shot.tune.vignette)
		GLES30.glUniform1f(u.getValue("grain"), shot.tune.grain)
		GLES30.glUniform1f(u.getValue("seed"), seed)
		GLES30.glUniform1f(u.getValue("fade"), if (hasNext) fade else 0f)
		GLES30.glUniform1f(u.getValue("sunny"), if (hasNext) sunny + (sunnyNext - sunny) * fade else sunny)
		GLES30.glUniform1f(u.getValue("time"), seconds)
		GLES30.glUniform1f(u.getValue("drift"), drift)
		GLES30.glUniform1f(u.getValue("life"), shot.life)
		GLES30.glUniform1f(u.getValue("snow"), if (place.summer) 0f else shot.snow)
		GLES30.glUniform1f(u.getValue("rain"), if (place.summer) shot.snow else 0f)
		// the scene's own few clouds at dawn and dusk, more as the weather has them
		// the rain has a veil of its own, thinner than the snow's: the fog Sky adds for snow is taken out again
		val falls = if (place.summer) Sky.SNOW_FOG * shot.sky.snow else 0f
		GLES30.glUniform3f(u.getValue("weather"), maxOf(shot.sky.clouds, place.frame(time).clouds), (shot.sky.fog - falls) / (1f - falls), shot.sky.wind)
		GLES30.glUniform3f(u.getValue("deck"), Math.toRadians(place.pitch.toDouble()).toFloat(), place.deckAbove, if (place.behindDeck > 0f) 10f / place.behindDeck else 0f)
		GLES30.glUniform3f(u.getValue("deckQ"), place.deckRows.first, place.deckRows.second, DECK_SPAN)
		GLES30.glUniform1i(u.getValue("grade"), shot.grade)
		val t = shot.tune
		GLES30.glUniform1f(u.getValue("gradeK"), t.look)
		GLES30.glUniform4f(u.getValue("tune"), t.brightness, t.contrast, t.saturation, t.warmth)
		// one hour's overcast turns into the next's with the frames
		val k = if (hasNext) fade else 1f
		val a = was.gloom
		val b = time.gloom
		fun mixed(get: (Gloom) -> Float) = get(a) + (get(b) - get(a)) * k
		GLES30.glUniform4f(u.getValue("low"), mixed { it.low.r }, mixed { it.low.g }, mixed { it.low.b }, mixed { it.strength })
		GLES30.glUniform3f(u.getValue("tint"), mixed { it.tint.r }, mixed { it.tint.g }, mixed { it.tint.b })
		GLES30.glUniform1f(u.getValue("skyAt"), place.skyAt)
		GLES30.glUniform1f(u.getValue("murk"), place.murk)
		GLES30.glUniform1f(u.getValue("smeared"), if (place.smeared) 1f else 0f)
		GLES30.glUniform1f(u.getValue("horizon"), place.horizon)
		GLES30.glUniform2f(u.getValue("reedy"), place.reeds?.first ?: 0f, place.reeds?.second ?: 0f)
		GLES30.glUniform1f(u.getValue("eye"), place.eye)
		// the clock stands at one place of the screen in every view, whatever the pages turn: the shader turns
		// it half as far as the sky, which is taken out here
		val drift = shot.yaw * 0.008727f * focal / srcH
		val dial = clock?.size ?: 1f
		val room = clockRoom(width.toFloat() / height, dial)
		val cx = (clock?.x ?: 0f).coerceIn(-room, room) - drift
		val cy = maxOf(clock?.y ?: CLOCK_Y, if (clock?.front == true) -1f else CLOCK_LOW)
		GLES30.glUniform4f(u.getValue("clkBox"), cx * srcH, cy * srcH, CLOCK_W / 2f * dial * srcH, CLOCK_W / 4f * dial * srcH)
		GLES30.glUniform1f(u.getValue("clkOn"), (clock?.ink ?: 0f) * shot.home * shot.first)
		GLES30.glUniform1f(u.getValue("clkFront"), if (clock?.front == true) 1f else 0f)
		// mist is thickest at dawn and dusk, thinnest in the midday sun
		val thick = when (time) { Time.Day, Time.Overcast, Time.Storm -> 0.55f; Time.Sunrise, Time.Evening, Time.OvercastSunrise, Time.OvercastEvening -> 1f; Time.Twilight -> 0.85f; Time.Night -> 0.7f }
		val m = place.mist
		GLES30.glUniform4f(u.getValue("mist"), if (m.distance > 0f) 10f / m.distance else 0f, m.y, m.height, m.amount * thick * t.mist)
		quad()
		GLES30.glBindFramebuffer(GLES30.GL_FRAMEBUFFER, 0)
		// what the screen held is drawn over whole: a phone's chip need not fetch it
		GLES30.glInvalidateFramebuffer(GLES30.GL_FRAMEBUFFER, 1, intArrayOf(GLES30.GL_COLOR), 0)
		GLES30.glViewport(0, 0, width, height)
		GLES30.glUseProgram(upProgram)
		GLES30.glActiveTexture(GLES30.GL_TEXTURE0)
		GLES30.glBindTexture(GLES30.GL_TEXTURE_2D, stage[0])
		GLES30.glUniform1i(GLES30.glGetUniformLocation(upProgram, "scene"), 0)
		GLES30.glUniform2f(GLES30.glGetUniformLocation(upProgram, "size"), stageW.toFloat(), stageH.toFloat())
		quad()
		if (timed != null) {
			GLES30.glEndQuery(TIME_ELAPSED)
			running.addLast(timed)
		}
	}

	/** What an earlier frame took the graphics chip, in ms, once each; null if none has told since. */
	fun took(): Float? {
		val q = running.firstOrNull() ?: return null
		val r = IntArray(1)
		GLES30.glGetQueryObjectuiv(q, GLES30.GL_QUERY_RESULT_AVAILABLE, r, 0)
		if (r[0] == 0) return null
		running.removeFirst()
		GLES30.glGetQueryObjectuiv(q, GLES30.GL_QUERY_RESULT, r, 0)
		// the chip slept or changed its pace meanwhile: the time means nothing
		val broken = IntArray(1)
		GLES30.glGetIntegerv(GPU_DISJOINT, broken, 0)
		return if (broken[0] != 0) null else r[0].toUInt().toFloat() / 1e6f
	}

	/** Has the scene drawn into its own picture, [w] by [h], made anew only when its size changes. */
	private fun stage(w: Int, h: Int) {
		if (w != stageW || h != stageH) {
			GLES30.glActiveTexture(GLES30.GL_TEXTURE0)
			GLES30.glBindTexture(GLES30.GL_TEXTURE_2D, stage[0])
			for ((k, v) in listOf(
				GLES30.GL_TEXTURE_MIN_FILTER to GLES30.GL_LINEAR, GLES30.GL_TEXTURE_MAG_FILTER to GLES30.GL_LINEAR,
				GLES30.GL_TEXTURE_WRAP_S to GLES30.GL_CLAMP_TO_EDGE, GLES30.GL_TEXTURE_WRAP_T to GLES30.GL_CLAMP_TO_EDGE,
			)) GLES30.glTexParameteri(GLES30.GL_TEXTURE_2D, k, v)
			GLES30.glTexImage2D(GLES30.GL_TEXTURE_2D, 0, GLES30.GL_RGBA8, w, h, 0, GLES30.GL_RGBA, GLES30.GL_UNSIGNED_BYTE, null)
			GLES30.glBindFramebuffer(GLES30.GL_FRAMEBUFFER, fbo[1])
			GLES30.glFramebufferTexture2D(GLES30.GL_FRAMEBUFFER, GLES30.GL_COLOR_ATTACHMENT0, GLES30.GL_TEXTURE_2D, stage[0], 0)
			stageW = w
			stageH = h
		}
		GLES30.glBindFramebuffer(GLES30.GL_FRAMEBUFFER, fbo[1])
		GLES30.glInvalidateFramebuffer(GLES30.GL_FRAMEBUFFER, 1, intArrayOf(GLES30.GL_COLOR_ATTACHMENT0), 0)
		GLES30.glViewport(0, 0, w, h)
	}

	private fun upload(id: Int, bitmap: Bitmap, filter: Int) {
		GLES30.glBindTexture(GLES30.GL_TEXTURE_2D, id)
		GLES30.glTexParameteri(GLES30.GL_TEXTURE_2D, GLES30.GL_TEXTURE_MIN_FILTER, filter)
		GLES30.glTexParameteri(GLES30.GL_TEXTURE_2D, GLES30.GL_TEXTURE_MAG_FILTER, filter)
		GLES30.glTexParameteri(GLES30.GL_TEXTURE_2D, GLES30.GL_TEXTURE_WRAP_S, GLES30.GL_CLAMP_TO_EDGE)
		GLES30.glTexParameteri(GLES30.GL_TEXTURE_2D, GLES30.GL_TEXTURE_WRAP_T, GLES30.GL_CLAMP_TO_EDGE)
		GLUtils.texImage2D(GLES30.GL_TEXTURE_2D, 0, bitmap, 0)
	}

	/** Smaller copies of a colour frame: falling snow reads the light around it from them. */
	private fun mipmaps(id: Int) {
		GLES30.glBindTexture(GLES30.GL_TEXTURE_2D, id)
		GLES30.glTexParameteri(GLES30.GL_TEXTURE_2D, GLES30.GL_TEXTURE_MIN_FILTER, GLES30.GL_LINEAR_MIPMAP_LINEAR)
		GLES30.glGenerateMipmap(GLES30.GL_TEXTURE_2D)
	}

	private fun link(vs: String, fs: String): Int {
		val p = GLES30.glCreateProgram()
		GLES30.glAttachShader(p, compile(GLES30.GL_VERTEX_SHADER, vs))
		GLES30.glAttachShader(p, compile(GLES30.GL_FRAGMENT_SHADER, fs))
		GLES30.glBindAttribLocation(p, 0, "p")
		GLES30.glLinkProgram(p)
		val ok = IntArray(1)
		GLES30.glGetProgramiv(p, GLES30.GL_LINK_STATUS, ok, 0)
		check(ok[0] != 0) { GLES30.glGetProgramInfoLog(p) }
		return p
	}

	private fun compile(type: Int, src: String): Int {
		val s = GLES30.glCreateShader(type)
		GLES30.glShaderSource(s, src)
		GLES30.glCompileShader(s)
		val ok = IntArray(1)
		GLES30.glGetShaderiv(s, GLES30.GL_COMPILE_STATUS, ok, 0)
		check(ok[0] != 0) { GLES30.glGetShaderInfoLog(s) }
		return s
	}

	private companion object {
		val UNIFORMS = listOf("col", "nxt", "dep", "hod", "src", "view", "f", "yaw", "zoom", "pin", "vign", "grain", "seed", "awake", "bloom", "T", "fade", "px", "time", "drift", "life", "snow", "reedy", "horizon", "eye", "mist", "weather", "low", "tint", "skyAt", "murk", "smeared", "tune", "gradeK", "grade", "cld", "cldn", "deck", "deckQ", "clk", "clkBox", "clkOn", "clkFront", "glow", "glown", "flk", "bnk", "rds", "rdsn", "sunny", "rain")

		const val VERTEX = """#version 300 es
in vec2 p; out vec2 sp;
void main() { sp = p; gl_Position = vec4(p, 0., 1.); }
"""

		// GL_EXT_disjoint_timer_query's, which android.opengl does not name
		const val TIME_ELAPSED = 0x88BF
		const val GPU_DISJOINT = 0x8FBB

		// The scene enlarged to the screen by a bicubic (Catmull-Rom's) in five reads, its corners left out:
		// between two pixels a plain blend is soft
		const val ENLARGE = """#version 300 es
precision highp float;
uniform sampler2D scene; uniform vec2 size;
in vec2 sp; out vec4 o;
void main() {
  vec2 at = (sp * .5 + .5) * size, mid = floor(at - .5) + .5, t = at - mid;
  vec2 a = t * (-.5 + t * (1. - .5 * t)), b = 1. + t * t * (-2.5 + 1.5 * t), c = t * (.5 + t * (2. - 1.5 * t)), d = t * t * (-.5 + .5 * t);
  // the two in the middle in one read, as the sampler blends them
  vec2 m = b + c, l = (mid - 1.) / size, n = (mid + c / m) / size, h = (mid + 2.) / size;
  vec4 s = vec4(texture(scene, n).rgb, 1.) * m.x * m.y;
  s += vec4(texture(scene, vec2(l.x, n.y)).rgb, 1.) * a.x * m.y + vec4(texture(scene, vec2(h.x, n.y)).rgb, 1.) * d.x * m.y;
  s += vec4(texture(scene, vec2(n.x, l.y)).rgb, 1.) * m.x * a.y + vec4(texture(scene, vec2(n.x, h.y)).rgb, 1.) * m.x * d.y;
  o = vec4(s.rgb / s.a, 1.);
}
"""

		// The same lens as web/parallax.html. Bitmaps come top row first: v runs down.
		const val FRAGMENT = """#version 300 es
precision highp float;
in vec2 sp; out vec4 o;
uniform sampler2D col, nxt, dep, glow, glown;
uniform vec2 src, view;
uniform vec4 pin;    // the frame point (the summit) that shows at a screen point, both in frame pixels
uniform float f, yaw, zoom, vign, grain, seed, awake, bloom, px;
uniform float time, life, horizon, eye;
uniform float drift;   // how far the wind has taken the clouds, in lengths of their plan
// what is not to be drawn is left out of the code whole, see scene()
#ifdef SETTLED
const float fade = 0.;
#else
uniform float fade;
#endif
// snow or rain falling, how thick
#ifdef SNOWLESS
const float snow = 0.;
#else
uniform float snow;
#endif
#ifdef RAINLESS
const float rain = 0.;
#else
uniform float rain;
#endif
uniform sampler2D rds, rdsn;   // the near reeds, a layer of their own, and the next frame's
#ifdef REEDLESS
const vec2 reedy = vec2(0);
#else
uniform vec2 reedy;   // their disparity at the frame's left and right, 0 where there are none
#endif
uniform vec4 mist;
uniform vec3 T, weather;   // clouds, fog, wind
uniform sampler2D cld, cldn;   // the cloud deck's plan, and the next frame's
uniform vec3 deck;     // the camera's tilt up (radians), the deck's base over it (metres), and the disparity below which land stands behind it (0: none does)
uniform vec3 deckQ;    // the plan's rows: deck height per metre ahead at its bottom and top; and its span across, metres
uniform int grade;
uniform float gradeK;    // how much of the look is laid over
uniform vec4 tune;       // the user's own brightness, contrast, saturation and warmth, -1 to 1, 0 as baked
uniform sampler2D clk;   // the clock's face: white digits on clear
uniform vec4 low;        // under an overcast, the low sun's colour in the gap over the horizon, and how strong
uniform float skyAt;     // where in the frame the sky is looked at for the light of the clouds and the fog, a share of its height over the middle
uniform float murk;      // how much light cloudy water gives back itself, against a whole mirror's: 0 clear water
uniform float smeared;   // 1: the wind smears the lake's mirror in the frame
uniform vec3 tint;       // and what its light takes on at this hour
uniform vec4 clkBox;     // its middle and half size in the frame, frame pixels, y up
uniform float clkOn, clkFront;   // how solid, and 1 where it stands before the mountains
uniform sampler2D bnk;   // three banks of fog from the side, one over another: how much each hides, and how bright
uniform sampler2D flk;   // the snowflakes' shapes, four by four: how much of the light behind it each hides
uniform float sunny;     // 1 a frame with the sun's light in it, 0 one baked under an overcast
uniform sampler2D hod;   // the farthest and the nearest depth round about, for every patch of eight by eight
const vec3 LUM = vec3(.2126, .7152, .0722);
vec2 uvOf(vec2 q) { return vec2((q.x + src.x * .5) / src.x, 1. - (q.y + src.y * .5) / src.y); }
vec3 depAt(vec2 q) { return texture(dep, uvOf(q)).rgb; }
float dispOf(vec2 rg) { return (rg.r * 255. * 256. + rg.g * 255.) / 65535.; }
float disp(vec2 q) { return dispOf(depAt(q).rg); }
// the farthest and the nearest within nine pixels of the frame at least: most of the picture has no edge near,
// and looking for one there, sixteen places round every point, was a good part of all the work
vec2 hood(vec2 q) {
  vec4 t = texelFetch(hod, clamp(ivec2(uvOf(q) * src / 8.), ivec2(0), textureSize(hod, 0) - 1), 0);
  return vec2(dispOf(t.rg), dispOf(t.ba));
}
bool wet(vec2 q) { return depAt(q).b > .5; }
// the water holds its mirror's depths: the near shore's image just over the far mountain's. A step
// there would open a gap as the camera moves, its edge pixel smeared across it; smoothed up and
// down, the step stretches instead
float moveDisp(vec2 q) {
  if (!wet(q)) return disp(q);
  float s = 0., n = 0.;
  for (int k = -2; k <= 2; k++) { vec2 t = q + vec2(0., float(k) * 5. * px); if (wet(t)) { s += disp(t); n += 1.; } }
  return s / n;
}
vec3 colAt(vec2 q) {
  vec2 uv = clamp(uvOf(q), vec2(.5) / src, 1. - vec2(.5) / src);
  // always the full picture: drift, ripples and blur sample far apart in neighbouring pixels, and the
  // GPU would take that for a zoomed out view and fetch a small mipmap, the ridge's dark rock in it
  vec3 c = textureLod(col, uv, 0.).rgb;
  if (fade > 0.) c = mix(c, textureLod(nxt, uv, 0.).rgb, fade);
  return c;
}
vec3 deckAt(vec2 uv, float lod) {
  vec3 c = textureLod(cld, uv, lod).rgb;
  if (fade > 0.) c = mix(c, textureLod(cldn, uv, lod).rgb, fade);
  return c;
}
float hash(vec2 p) { p = fract(p * vec2(.1031, .1030)); p += dot(p, p.yx + 33.33); return fract((p.x + p.y) * p.x); }
float noise(vec2 x) {
  vec2 i = floor(x), u = fract(x); u = u * u * (3. - 2. * u);
  return mix(mix(hash(i), hash(i + vec2(1, 0)), u.x), mix(hash(i + vec2(0, 1)), hash(i + 1.), u.x), u.y);
}
// shreds of cloud: noise in four sizes, x coming round every n of its largest cells
float shreds(vec2 x, float n) {
  float s = 0., a = .5;
  for (int k = 0; k < 4; k++) {
    vec2 i = floor(x), u = fract(x); u = u * u * (3. - 2. * u);
    float l = mod(i.x, n), m = mod(i.x + 1., n);
    s += a * mix(mix(hash(vec2(l, i.y)), hash(vec2(m, i.y)), u.x), mix(hash(vec2(l, i.y + 1.)), hash(vec2(m, i.y + 1.)), u.x), u.y);
    x *= 2.; n *= 2.; a *= .5;
  }
  return s;
}
float fbm(vec2 x) {
  float s = 0., a = .5;
  for (int i = 0; i < 4; i++) { s += a * noise(x); x = x * 2.03 + vec2(1.7, 9.2); a *= .5; }
  return s;
}
// how much of the pixel at q the mountain covers: the depth map's blue is 0 in the sky and the coverage,
// out of 127, on land; on water it goes on from 128, the sky's image, to 255, wholly the land's
float cover(vec2 q) { float b = depAt(q).b; return b > .5 ? 1. : min(b * 255. / 127., 1.); }
// the same for a ridge nearer than thr: what is behind it, sky or a farther mountain, covers nothing
float imaged(vec2 q) { return clamp((depAt(q).b * 255. - 128.) / 127., 0., 1.); }
float coverOver(vec2 q, float thr) { return disp(q) > thr ? cover(q) : 0.; }
vec2 ring(int k) { float a = float(k) * .7854; return vec2(cos(a), sin(a)); }
float clkAt(vec2 k, float lod) {
  vec2 uv = vec2((k.x - clkBox.x) / clkBox.z, (clkBox.y - k.y) / clkBox.w) * .5 + .5;
  return textureLod(clk, uv, lod).a;
}
// the colour looks: 1 cinema, 2 film, 3 vivid, 4 black and white through a red filter, 5 faded
vec3 graded(vec3 c) {
  float l = dot(c, LUM);
  vec3 s = clamp(c, 0., 1.), sc = s * s * (3. - 2. * s);
  if (grade == 1) {
    // teal shadows, warm highlights, a firmer curve
    c = mix(c, vec3(l), .12) * mix(vec3(.86, 1.01, 1.1), vec3(1.1, 1., .86), smoothstep(.08, .65, l));
    s = clamp(c, 0., 1.); c = mix(c, s * s * (3. - 2. * s), .45);
  } else if (grade == 2) {
    // a print: blacks lifted green, highlights rolled off cream, a little less colour
    c = mix(c, vec3(l), .1);
    s = clamp(c / (1. + .3 * c) * 1.3, 0., 1.);
    c = mix(vec3(.035, .045, .035), vec3(1., .95, .86), mix(s, s * s * (3. - 2. * s), .5));
  } else if (grade == 3) {
    c = max(mix(vec3(l), c, 1.4), 0.);
    c = mix(c, sc, .2);
  } else if (grade == 4) {
    float m = dot(s, vec3(.62, .33, .05));
    m = mix(m, m * m * (3. - 2. * m), .6);
    c = vec3(m) * vec3(1.02, 1., .97);
  } else if (grade == 5) {
    c = mix(vec3(l), c, .55);
    c = .13 + c * .72;
    c *= mix(vec3(.97, 1., 1.03), vec3(1.04, 1., .93), smoothstep(.2, .8, l));
  }
  return c;
}

// value noise with its gradient
vec3 noised(vec2 x) {
  vec2 i = floor(x), u = fract(x), s = u * u * (3. - 2. * u), ds = 6. * u * (1. - u);
  float a = hash(i), b = hash(i + vec2(1, 0)), c = hash(i + vec2(0, 1)), d = hash(i + 1.);
  return vec3(a + (b - a) * s.x + (c - a) * s.y + (a - b - c + d) * s.x * s.y, ds * (vec2(b - a, c - a) + (a - b - c + d) * s.yx));
}
// the air comes and goes over a minute or two: a mirror calm, a light air that ruffles a patch
// here and there, a breeze over the whole lake. The hour of time goes round a circle, so the
// hour's turn is seamless; a real wind never falls calm
float airs() {
  float ta = time * 6.2832 / 3600.;
  return mix(smoothstep(.22, .78, noise(vec2(cos(ta), sin(ta)) * 6.4 + 17.)), 1., smoothstep(.35, .8, weather.z));
}
// how far the wind has moved what shows at q of strand k of the near reeds, in frame pixels, m of them to a
// metre: reeds bend like rods held at the foot, the tips most, leaning with each gust that runs through the
// stand and swinging back past upright. The gust is one for them all; how far each strand gives to it, how soon and
// at what pace it swings is its own, so neighbours cross and part. Leaves tremble.
// up is how high over the foot, and below it their image in the water does the same. wind is swayed's
float swayed() { return (.3 + .7 * weather.z) * mix(.4, 1., airs()); }
vec2 sway(vec2 q, float m, float up, float k, float wind) {
  float h = min(abs(up) / m, 3.), x = q.x / m, own = hash(vec2(k, 4.7));
  float gust = noise(vec2((x - time * (1.5 + 5. * wind)) * .22 - own * .25, time * .13));
  gust = mix(gust, smoothstep(.2, .8, gust), .6);
  // along a strand the paces are the same and only the beats differ: paces of their own would drift apart, and
  // tear one leaf from the next
  float pace = 3.7 + 2. * hash(vec2(k, 1.3)), beat = noise(vec2(x * 1.7 + k * 7.3, 3.1)) * 4. + noise(vec2(x * 5.3 + k * 3.9, 8.7)) * .7 - h * .5 + k * 2.4;
  float swing = .65 * sin(time * pace + beat) + .35 * sin(time * pace * 1.54 + beat * 1.6 + 2.);
  float bend = pow(h / 2.4, 1.7) * wind * ((.5 + own) * (.6 * gust - .1) + (.1 + .32 * gust) * swing);
  vec2 leaf = vec2(x + k * 5., h) * 4.5;
  vec2 tremble = vec2(sin(time * 15. + noise(leaf) * 9.), sin(time * 12. + noise(leaf + 31.) * 9.)) * .009 * wind * (.3 + gust) * min(h, 1.);
  // a rod that leans is lower
  return vec2(bend + tremble.x, (tremble.y - .6 * bend * bend / max(h, .3)) * (up < 0. ? -1. : 1.)) * m * life;
}
// strand k of the reeds there, its colour times how much it hides. The picture holds the six two by two, each the
// frame's left and right ends side by side (SIDE and ROWS in bake.py)
vec4 reedAt(vec2 q, float k) {
  vec2 uv = uvOf(q); uv.y = (uv.y - .53) / .31;
  uv.x = uv.x < .5 ? min(uv.x / .52, .5) : max(1. - (1. - uv.x) / .52, .5);
  if (uv.y <= 0. || uv.y >= 1. || uv.x <= .001 || uv.x >= .999) return vec4(0);
  uv = (uv + vec2(mod(k, 2.), floor(k / 2.))) / vec2(2., 3.);
  vec4 c = textureLod(rds, uv, 0.); c.rgb *= c.a;
  if (fade > 0.) { vec4 n = textureLod(rdsn, uv, 0.); c = mix(c, vec4(n.rgb * n.a, n.a), fade); }
  return c;
}
// still water: the lake's plane, eye metres below the lens. Wave trains spread about the wind
// and a ruffle of noise give the surface's slope; slopes shift the mirrored image (mostly up and
// down, as a grazing mirror does), and Fresnel makes a facet tilted toward the eye darker, one
// tilted away brighter. Waves too short for a pixel are left out, and blur the mirror instead.
// Returns the shift in frame pixels, the Fresnel shade, and the blur's reach.
vec4 ripple(vec2 p) {
  float he = eye > 0. ? eye : 2.;
  float dy = max(horizon * src.y - p.y, 2. * px);
  float z = he * f / dy;
  vec2 w = vec2(p.x * z / f, z), fp = vec2(z / f, z * z / (f * he));
  vec2 wd = vec2(.48, -.88);
  float wind = weather.z, air = airs();
  // gusts: cat's paws, patches of ruffled water that drift with the wind between calm streaks,
  // fewer and smaller in a light air
  float gust = smoothstep(.3 + .35 * (1. - air), .85 + .1 * (1. - air), noise((w - wd * time * 1.2) * vec2(.06, .035)));
  float calm = 1. - .55 * smoothstep(.55, .25, noise(w * vec2(.02, .012) + 4.1));
  float rough = (.25 + 1.5 * wind) * mix(1.2 * gust, .3 + 1.2 * gust, air) * smoothstep(0., .35, air + .25 * gust) * calm;
  vec2 g = vec2(0); float lost = 0., aw = atan(wd.y, wd.x);
  // a lake's wind waves are short and short-crested: a span or two long, their crests bent and
  // broken, so no wave keeps one line across the lake
  vec2 wq = w + (vec2(noise(w * .35 + 1.3), noise(w * .35 + 7.9)) - .5) * 1.4;
  for (int i = 0; i < 7; i++) {
    float fi = float(i), h = fract(fi * .618034 + .21);
    float L = .12 * pow(1.55, fi) * (.85 + .3 * h);
    float a = aw + (h - .5) * 2.4;
    vec2 d = vec2(cos(a), sin(a));
    float k = 6.2832 / L, ph = dot(wq, d) * k - time * sqrt(9.81 * k) + h * 40.;
    float s = .006 / (1. + .25 * fi), fd = length(d * fp);
    float keep = smoothstep(2. * fd, 5. * fd, L);
    // narrow crests over broad troughs, as wind waves are: the slope of a wave with its second harmonic
    g += d * (cos(ph) + .35 * cos(2. * ph + 1.)) * s * keep; lost += s * s * (1. - keep);
  }
  // the ruffle: noise drifting with the wind, at two scales across one another
  for (int j = 0; j < 2; j++) {
    float sc = j == 0 ? 2.6 : 6.1, fd = length(fp) * sc;
    mat2 rot = j == 0 ? mat2(1) : mat2(.8, -.6, .6, .8);
    vec3 n = noised(rot * (w - wd * time * (.5 + .4 * float(j))) * sc);
    float s = j == 0 ? .0035 : .002, keep = 1. - smoothstep(.15, .4, fd);
    g += (n.yz * rot) * sc / 6. * s * keep;
    lost += s * s * (1. - keep);
  }
  g *= rough; lost = sqrt(lost) * rough;
  // rain: each drop sends out a ring, a few short waves that widen and die within a second. One drop to
  // a cell of a grid on the water at a time, three grids across one another. Where the rings are finer
  // than a pixel they roughen the mirror instead
  float drop = 0.; vec2 rings = vec2(0);
  if (rain > 0.) {
    const float wave = .03;
    for (int j = 0; j < 3; j++) {
      float fj = float(j), cs = .46 - .07 * fj, ca = cos(.6 + fj * 1.1), sa = sin(.6 + fj * 1.1);
      mat2 grid = mat2(ca, sa, -sa, ca);
      vec2 cell = grid * w / cs + fj * 7.3, id = floor(cell);
      float beat = time * (1.1 + .4 * hash(id + fj * 13.1)) + hash(id + 5.7) * 9., n = mod(floor(beat), 251.), t = fract(beat);
      vec2 key = id + vec2(n * 3.7, n * 9.1);
      if (hash(key) > .15 + .85 * rain) continue;
      vec2 l = ((fract(cell) - .5) - (vec2(hash(key + 23.), hash(key + 61.)) - .5) * .3) * grid * cs;
      float r = length(l), off = r - t * .3 * cs;
      vec2 out2 = l / max(r, 1e-3);
      float fd = length(out2 * fp), keep = smoothstep(fd, 3. * fd, wave);
      rings += out2 * cos(off * 6.2832 / wave) * exp(-off * off / 4e-4) * (1. - t) * (1. - t) * smoothstep(0., .08, t) * .05 * keep;
      // the splash itself, a bright bead for a moment
      vec2 bead = l / max(fp, vec2(.012));
      drop += exp(-dot(bead, bead)) * (1. - smoothstep(.04, .14, t)) * min(.012 / fp.x, 1.);
    }
    lost = length(vec2(lost, .012 * rain * smoothstep(5., 30., z)));
  }
  // a tilt toward the eye raises the mirrored ray: the image under the horizon moves down
  float th = atan(he, z), sh = sin(th + 2. * (g.y + rings.y)), s0 = sin(th);
  float r1 = .02 + .98 * pow(1. - clamp(sh, 0., 1.), 5.), r0 = .02 + .98 * pow(1. - s0, 5.);
  // a ring shows by its shade: its steep little waves threw the mirror so far that rows of pixels of the
  // reeds stood in the open water, and holes of sky in the reeds
  g += rings * .02;
  vec2 shift = vec2(2. * f * g.x * (s0 + .25), -2. * f * g.y);
  // by the shore of a glacier's lake it is the bed that shows, not a mirror: waves only make it quiver, and
  // moved as far as an image its stones came apart in blocks
  vec4 moved = vec4(shift, clamp(r1 / r0, .55, 1.7) + .5 * drop, min(.6 * f * lost, 24. * px));
  if (smeared > 0.) moved.xyw *= mix(.1, 1., smoothstep(12., 30., z));
  return moved;
}

// what of the frame shows at q, a point of the screen in frame pixels: its place p and depth v there; the
// nearest and farthest depths about; and in a gap the move has opened, the gap's filling and the depths
// either side
vec2 p, D; float v, lo, hi, rim, rimBack; bool hole; vec3 fill;
void solve(vec2 q) {
  // the frame pixel that lands here: a point of depth v moves to q from q + D v; a few steps to solve
  D = (f * T.xy - q * T.z) / 10.;
  p = q; v = 0.; lo = 1.; hi = 0.;
  // ground nearer than about 170 m moves as if it were there: the step in would walk through it
  // most pixels settle in two steps: the rest are not needed (on the lake each costs ten fetches)
  for (int i = 0; i < 5; i++) {
    v = moveDisp(p); float vc = min(v, .06);
    lo = min(lo, vc); hi = max(hi, vc);
    vec2 np = q + D * vc;
    bool still = dot(np - p, np - p) < .0025 * px * px;
    p = np;
    if (still) break;
  }
  hole = false; rim = 0.; rimBack = 0.; fill = vec3(0);
  // a stone standing in the lake is a ridge before the water: it covers the water it moves over, and
  // bares some behind it; and so does its image, or the shore's, before the image of what is farther.
  // Water with no such edge near is left to the steps above
  bool land = !wet(p) || !wet(q), beside = wet(p) || wet(q);
  for (int k = 1; k <= 4 && beside; k++) {
    vec2 t = q + D * .015 * float(k);
    float s = min(disp(t), .06);
    if (!wet(t)) land = true;
    hi = max(hi, s); lo = min(lo, s);
  }
  land = land || hi > 2. * lo + .005;
  if (land) {
    v = disp(p);
    float vc = min(v, .06), len = length(D);
    lo = min(lo, vc); hi = max(hi, vc);
    // at a ridge the steps swing between it and what is behind and never settle
    bool off = beside || length(q + D * vc - p) > .3 * px;
    // or they settle behind a nearer ridge that has moved over this point
    for (int k = 0; k < 4 && len > 0.; k++) {
      float u = vc + exp2(float(k)) * 1.5 * px / len;
      if (u > .06) break;
      float s = min(disp(q + D * u), .06);
      if (s >= u) { off = true; hi = max(hi, s); }
    }
    if (off && len > 0.) {
      // the start has to be in front of all of it: begun inside a ridge, each row of pixels began
      // elsewhere, and the gap beside it came out in stripes
      for (int i = 0; i < 5; i++) {
        float s = min(disp(q + D * hi), .06);
        if (s <= hi + 2e-5) break;
        hi = s;
      }
      // from the nearest depth to the farthest: the first surface met is the one in front
      float a = hi, b = hi, sa = hi, sb = hi; bool met = false;
      float steps = clamp(ceil((hi - lo) * len / px), 6., 32.);
      for (float i = 0.; i <= steps; i++) {
        b = mix(hi, lo, i / steps); sb = min(disp(q + D * b), .06);
        if (sb >= b - 2e-5) { met = true; break; }
        a = b; sa = sb;
      }
      for (int i = 0; i < 8 && met && (a - b) * len > .1; i++) {
        float m = (a + b) * .5, sm = min(disp(q + D * m), .06);
        if (sm >= m - 2e-5) { b = m; sb = sm; } else { a = m; sa = sm; }
      }
      p = q + D * b; v = disp(p);
      // passed under the ridge's edge: the move has opened what the frame does not hold. What stands
      // behind goes on into the gap, mirrored about the edge, so it meets its own side without a seam
      if (met && sa < sb && (sb - b) * len > .8 * px) {
        vec2 edge = q + D * a, in2 = edge - (q + D * sa);
        float il = length(in2);
        vec2 at = edge + in2 + (il > 0. ? in2 / il : vec2(0)) * 1.3 * px;
        if (disp(at) > (sa + sb) * .5) at = edge;
        hole = true; rim = sb; rimBack = sa; fill = colAt(at);
        v = sa > 0. ? disp(at) : 0.; p = v > 0. || wet(at) ? at : q;
      }
    }
  }
}

void main() {
  // this screen pixel, in frame pixels from the centre, y up
  // a little over the full frame, so the camera's moves never bring its edge in
  vec2 q = (pin.xy + (sp * view * .5 - pin.zw) / zoom) / 1.1 - vec2(yaw * f * .01745, 0.);
  vec2 still = q;
  // ripples tilt the mirror: this pixel shows what a still lake would a little way off. Looked for anew
  // from there, so that edges, clouds and fog in the water move with it, not the colour alone: a ridge's
  // outline stood still in moving water. The waves lie on the lake itself, at its own distance
  vec4 rp = vec4(0, 0, 1, 0);
  // in a loop, for the solving to be in the code once: written out four times it was a quarter of it all,
  // and kept a phone's chip waiting
  for (int k = 0; k < 4; k++) {
    solve(q);
    if (k == 0) {
      if (life <= 0. || !wet(p)) break;
      rp = ripple(still + D * min(10. * max(horizon * src.y - still.y, 0.) / ((eye > 0. ? eye : 2.) * f), .06));
    } else if (wet(p)) break;
    // a ripple never reaches over the shore: toward it, the shift shrinks
    q = still + rp.xy * (k == 0 ? 1. : k == 1 ? .4 : 0.) * life;
  }
  // a farther mountain's last pixels before a nearer ridge have some of its colour in them, from the
  // render's soft edge and the jpeg: bared by the move, they were a pale line where the ridge had stood
  // And so were the lake's last pixels behind a stone, a dotted arc beside it
  bool lake = wet(p);
  if ((v > 0. || lake) && !hole) {
    vec2 dn = D / max(length(D), 1e-6), a = p - dn * .6 * px, b = p - dn * 1.3 * px;
    if (max(disp(a), disp(b)) > 1.5 * v && !(lake && wet(a) && wet(b))) {
      vec2 t = p + dn * 1.3 * px;
      if (lake ? wet(t) : disp(t) > 0. && disp(t) < 1.5 * v) p = t;
    }
  }
  // the sky stays where it is
  if (v == 0. && !wet(p)) p = q;
  vec3 c = hole ? fill : colAt(p);
  float cov = hole ? (v > 0. ? 1. : 0.) : cover(p);
  // the frame's sky right at the mountain is the jpeg's ringing round the hard edge matte.py left
  // there, the mountain's colours bled a pixel or two into it: the sky a little further out is clean,
  // and the edge's softness is drawn here, from the mountain's coverage
  if (v == 0. && !hole && hood(p).y > 0.) {
    vec2 away = vec2(0);
    // two or three pixels wide: within one only, the rest drew a faint line along the ridge, where the
    // move has opened sky and the gap's edge meets it
    float near = 1.;
    for (int k = 0; k < 8; k++) {
      vec2 d = vec2(cos(float(k) * .7854), sin(float(k) * .7854));
      if (disp(p + d * px) > 0.) away -= d;
      else if (disp(p + d * 2.5 * px) > 0.) { away -= d * .5; near = 0.; }
    }
    // where the ridge bends, a step that short lands on it again, or on the ringing a pixel or two off
    // it: the edge's pale colour was left, a line along the ridge. On out the same way, to sky with
    // two pixels of sky between it and the ridge, it is clean
    if (dot(away, away) > 0.) {
      vec2 a = normalize(away); bool done = false;
      for (int k = 0; k < 6; k++) {
        vec2 o = p + a * ((near > 0. ? 1.5 : 2.5) + 1.5 * float(k)) * px;
        bool clear = disp(o) == 0. && disp(o - a * 1.25 * px) == 0. && disp(o - a * 2.5 * px) == 0.;
        if (!done && clear) { c = colAt(o); done = true; }
      }
    }
  }
  // the sky as it shows here: at a gap the frame's own pixel is the mountain that stood there
  vec3 back = c;
  // a ridge's edge, drawn over what is behind it: the depth map says ridge or not for a whole pixel of
  // the frame, twice the screen's on the lock screen, and an edge drawn by it alone is a staircase. How
  // much of the pixel the ridge covers (matte.py) is read between the pixels instead
  vec2 hp = hood(p), hq = hood(q);
  bool plain = !hole && hp.x >= .67 * v && max(max(v, hi), hq.y) <= 1.5 * min(min(v, lo), hq.x);
  if (!plain && !wet(p) && !wet(q)) {
    // the ridge: the one the gap is beside, or this pixel's own, or one that ends just over there
    bool own = false;
    for (int k = 0; k < 8 && !hole && !own; k++) own = disp(p + ring(k) * 2.5) < .67 * v;
    float mx = max(v, hi), mn = min(v, lo);
    for (int k = 0; k < 8 && !hole && !own; k++) {
      float d = disp(q + ring(k) * 3. * px);
      mx = max(mx, d); mn = min(mn, d);
    }
    float vn = hole ? rim : own ? v : mx, thr = hole ? (rim + rimBack) * .5 : max(vn * .67, v * (own ? 0. : 1.2));
    if ((hole || own || mx > 1.5 * mn) && vn > thr) {
      // where the ridge's edge that falls here is in the frame, by its own depth there
      vec2 pn = q + D * min(vn, .06);
      bool sure = hole || own;
      for (int i = 0; i < 3 && !sure; i++) {
        float m = disp(pn);
        for (int k = 0; k < 8 && m <= thr; k++) m = max(m, disp(pn + ring(k) * 1.5));
        if (m <= thr) break;
        vec2 t = q + D * min(m, .06);
        sure = length(t - pn) < .7;
        vn = m; pn = t;
      }
      vec2 in2 = vec2(0); float n = 0.;
      for (int k = 0; k < 8; k++) if (disp(pn + ring(k) * 2.5) > thr) { in2 += ring(k); n += 1.; }
      if (sure && n == 8. && !own && !hole) {
        // moved here by a pixel or so, the ridge covers this point whole, its edge just past it: left to what
        // is behind, it was a dotted line of sky inside the ridge
        c = colAt(pn); v = vn; p = pn; cov = 1.;
      } else if (sure && n > 0. && n < 8. && dot(in2, in2) > .01) {
        in2 = normalize(in2);
        vec2 g = floor(pn - .5) + .5, w = pn - g;
        float a = mix(mix(coverOver(g, thr), coverOver(g + vec2(1, 0), thr), w.x),
          mix(coverOver(g + vec2(0, 1), thr), coverOver(g + 1., thr), w.x), w.y);
        // the last pixels on either side have the other's colour in them, from the jpeg: a pale rim
        // round the ridge. Both sides' colours come from a little further in
        vec2 pi2 = pn + in2 * 2.5 * min((8. - n) / 4., 1.);
        vec3 front = colAt(disp(pi2) > thr ? pi2 : pn);
        if (own) {
          vec2 po = pn - in2 * 4.;
          float vo = disp(po);
          // the lake behind a stone's edge is the lake: taken for the sky it mirrors, as far off, the fog hid it
          // whole and drew a white line round every stone
          bool water = wet(po);
          if (vo <= thr) { back = colAt(po); if (a <= .5) { v = vo; if (water) p = po; } }
          else a = 1.;
          cov = vo == 0. && !water ? a : 1.;
        } else {
          cov = v == 0. ? a : 1.;
          if (a > .5) { v = vn; p = pn; }
        }
        c = mix(back, front, a);
      }
    }
  }
  // the sky behind an edge pixel has not moved with the mountain
  vec2 ps = q;
  // the sky high above the mountains: what mist and snowflakes are lit by
  vec3 sky = colAt(vec2(0., skyAt * src.y));
  bool water = wet(p);
  if (water) v = disp(p);
  // how much of the sky the water shows here, and that sky: ripples mix it with a reed's image or a ridge's
  float wsk = water ? 1. - imaged(p) : 0.;
  // milky water hides most of its mirror where it is looked down on: the fog and the clouds in it with the
  // rest, or they lay on a turquoise lake with the mountains' outline cut out of them
  float mirror = 1.;
  if (water && murk > 0.) {
    float r = .02 + .98 * pow(1. - clamp(sin(atan(-p.y, f) - deck.x), 0., 1.), 5.);
    mirror = r / (r + murk); wsk *= mirror;
  }
  vec3 wback = c;
  // a pixel of the water that is part reed's image holds the reed's own colour (matte.py): the sky's image
  // beside it goes behind
  if (wsk > 0. && v > 0.) {
    vec4 s = vec4(0);
    for (int k = 0; k < 8; k++) { vec2 t = p + ring(k) * 3. * px; if (wet(t) && disp(t) == 0.) s += vec4(colAt(t), 1.); }
    if (s.a > 0.) { wback = s.rgb / s.a; c = mix(c, wback, wsk); } else wsk = 0.;
  }
  if (life > 0.) {
    vec3 c0 = colAt(p);
    // open sky: no land within a few pixels. A ridge's edge blends sky and rock, and must stay still
    // By day there are no stars to look for, and no lamp that is not warm
    bool open = v == 0. && dot(sky, LUM) < .3, warm = v > 0. && c0.r > c0.b * 1.4;
    for (int k = 0; k < 6 && open; k++) {
      float ak = float(k) * 1.0472;
      if (disp(p + vec2(cos(ak), sin(ak)) * 4. * px) > 0.) open = false;
    }
    if (water) {
      // the unseen wavelets stretch the mirror up and down, as rough water does: each pixel takes the
      // reflection over a tall streak, a little to the sides too, at taps jittered from pixel to
      // pixel so a long streak is a smear and not a stack of copies. A bright light breaks up into
      // glints along its streak, each wavelet catching it for a moment
      vec3 m = c * 2., ms = wback * 2. * wsk; float mw = 2., mws = 2. * wsk;
      float j = hash(floor(p / px) + 3.7), gl = 0.;
      // a streak shorter than a pixel is no streak
      for (int k = 0; k < 6 && rp.w > .7 * px; k++) {
        float o = (float(k) + j) / 6. - .5;
        vec2 t = p + vec2(o * .3, o * 2.) * rp.w;
        if (wet(t)) { vec3 ct = colAt(t); float a = 1. - imaged(t); vec3 cs = disp(t) == 0. ? ct : wback; m += mix(ct, cs, a); mw += 1.; ms += cs * a; mws += a; gl = max(gl, dot(ct, vec3(.3, .5, .2))); }
      }
      vec3 mm = m / mw;
      float glint = step(.93, hash(floor(p / px) + floor(time * 6.) * 7.1)) * smoothstep(1.5 * px, 6. * px, rp.w);
      // by day there is no light in the water to break up, only snow
      if (dot(sky, LUM) < .3) mm += max(gl - dot(mm, vec3(.3, .5, .2)) - .08, 0.) * glint * 2.5 * vec3(1., .95, .85);
      float facet = mix(1., rp.z, .85);
      c = mix(c, mm * facet, life);
      ms = mix(wback * wsk, ms / mw * facet, life); wsk = mix(wsk, mws / mw, life);
      wback = ms / max(wsk, 1e-3);
    }
    // stars twinkle fast in a dark open sky, lit windows breathe slowly: a point brighter than its
    // neighbours. A gap of daylight between dark branches is no star, nor is a sunlit rock
    vec3 nb = c0;
    if (open || warm) nb = (colAt(p + vec2(2. * px, 0)) + colAt(p - vec2(2. * px, 0)) + colAt(p + vec2(0, 2. * px)) + colAt(p - vec2(0, 2. * px))) * .25;
    bool star = open && dot(nb, LUM) < .12;
    bool lamp = warm && dot(nb, LUM) < .25;
    float spike = star || lamp ? smoothstep(.02, .08, dot(c0 - nb, LUM)) : 0.;
    if (spike > 0.) {
      float h = hash(floor(p / (2. * px)) + 5.3);
      float tw = v == 0.
        ? .35 * sin(time * (4. + 6. * h) + h * 40.) + .3 * sin(time * (9. + 5. * h) + h * 17.)
        : .12 * sin(time * (.6 + .8 * h) + h * 30.) + .06 * sin(time * (2.3 + h) + h * 9.);
      c += (c0 - nb) * tw * spike * life;
    }
    // snow nearby glitters: a crystal flashes when the sun, it and the eye line up, so as the camera moves
    float l0 = dot(c0, LUM);
    if (!water && v > .004 && l0 > .55) {
      vec2 cell = floor(p / (1.5 * px)), at = fract(p / (1.5 * px)) - .5;
      float h = hash(cell * 1.37 + .5), h2 = hash(cell + 17.1);
      if (h > .982) {
        float ang = dot(T.xy, vec2(2.1, 1.7)) + T.z * .25 + yaw * .7 + time * .2;
        c += pow(max(sin(h2 * 80. + ang * (3. + h2 * 4.)), 0.), 40.) * 1.3 * l0 * life
          * smoothstep(.5, .15, length(at)) * (1. - smoothstep(.45, .9, weather.x));
      }
    }
    // valley mist: a band of drifting wisps lying a couple of kilometres off, over what is farther;
    // the lake shows it mirrored
    if (mist.w > 0.) {
      float ys = water ? 2. * horizon * src.y - p.y : p.y;
      float yc = mist.y * src.y, hh = mist.z * src.y;
      float band = smoothstep(yc - hh, yc - hh * .2, ys) * (1. - smoothstep(yc, yc + hh, ys));
      float cover = smoothstep(mist.x * 1.3, mist.x * .8, v);
      if (band * cover > 0.) {
        vec2 m = q * (1. - T.z * mist.x / 10.) + f * T.xy * mist.x / 10.;
        // wisps: a slow noise, torn by a finer one drifting faster
        vec2 mm = m / (60. * px) * vec2(.5, 1.3);
        float d = fbm(mm + vec2(time * .015, 0.)) + .35 * (noise(mm * 3.1 + vec2(time * .05, time * .01)) - .5);
        d = smoothstep(.42, .82, d) * band * cover * mist.w * life;
        vec3 mc = mix(sky, vec3(dot(sky, LUM)), .5) * 1.25 + .015;
        // under an overcast the mist is lit by it, not by the blue behind it
        mc = mix(mc, vec3(.985, 1., 1.02) * min(dot(sky, LUM) * 1.75 + .02, .66), smoothstep(.45, .9, weather.x));
        c = mix(c, mc, d);
      }
    }
  }
  // the weather. The deck of clouds: where this pixel's ray meets its base, its plan, baked from the
  // same camera, holds the deck as the frame would show it there, and how much
  // it hides behind it. The wind drifts it across (drift). The lake mirrors it
  float cl = weather.x, fg = weather.y, lsk = dot(sky, LUM), veil = 0.;
  // the light under a cloud or in a fog: grey, and brighter than the deep blue overhead it hides
  vec3 grey = mix(sky, vec3(lsk), lsk > .12 ? .93 : .8) * vec3(.985, 1., 1.02);
  grey *= min(lsk * 1.75 + .02, .66) / max(dot(grey, LUM), 1e-3);
  grey *= mix(vec3(1.), tint, smoothstep(.45, .9, cl));
  // this pixel's ray, tilted with the camera: right, up and ahead, level
  vec2 pr = (v == 0. || v < deck.z) && !water ? ps : p;
  vec3 ray = normalize(vec3(pr.x, water ? 2. * horizon * src.y - pr.y : pr.y, f));
  float cp = cos(deck.x), sp = sin(deck.x);
  vec3 w = vec3(ray.x, ray.y * cp + ray.z * sp, ray.z * cp - ray.y * sp);
  if (cl > 0.) {
    float over = smoothstep(.45, .9, cl);
    // an edge pixel, part sky, is clouded in part; the lake, where it mirrors the sky
    float sk = water ? wsk : 1. - cov;
    if (water) back = wback;
    // its land and its sky apart: clouds laid over the two mixed left the blue behind them in the
    // pixel, a thin line round the mountain
    if (cov == 0. && !water) back = c;
    vec3 land = max(c - back * sk, 0.);
    // overcast: no sun on the ground. While the sun is up there is a frame baked so; the twilight and the night make do: the sunlit slopes and the shaded ones even out, by the frame
    // blurred, which is how much light falls about here; the colours go flat; lit windows stay warm
    if (sunny > 0. && (v > 0. || water)) {
      float l = dot(land, LUM), lit = dot(textureLod(col, clamp(uvOf(p), vec2(0), vec2(1)), 5.).rgb, LUM);
      vec3 even = vec3(.97, 1., 1.05) * pow(clamp(.5 / max(lit, .05), .4, 2.2), .5) * .86;
      float dull = over * (lsk > .1 ? .9 : .25) * sunny;
      land = mix(land, mix(vec3(l), land, .35) * even, dull);
      if (water) back = mix(back, mix(vec3(dot(back, LUM)), back, .35) * even, dull);
    }
    // the land takes the hour's light from the clouds over it: by the frames alone, baked under one grey
    // sky, an overcast morning, noon and evening could not be told apart
    land *= mix(vec3(1.), tint * mix(vec3(1.), low.rgb / dot(low.rgb, LUM), .07 * low.a), over);
    // a mountain far behind the deck, whose clouds pass before its slopes
    bool before = v < deck.z;
    // in the water, thin reeds' mirror images stand before it: the depth map's whole pixels of them
    // were cut out of the clouds as specks
    float open = before ? 1. : 0.;
    if (water && deck.z > 0.) {
      open = 0.;
      for (int k = 0; k < 8; k++) if (disp(p + ring(k) * 2. * px) < deck.z) open += .125;
      before = open > 0.;
    }
    vec4 passing = vec4(0);
    if (sk > 0. || before) {
      // how far it goes to the base, the earth curving away below: a t^2 + w.y t = deck height
      float a = (w.x * w.x + w.z * w.z) / 1.272e7;
      float t = 2. * deck.y / (w.y + sqrt(w.y * w.y + 4. * a * deck.y));
      // across, less drawn in with distance than it is ahead: the plan's columns are seen straight on, and
      // a true perspective would lean every cloud off the middle outward
      float z = max(w.z * t, 1.), squash = sqrt(4. * deck.y / z);
      vec2 uv = vec2(w.x * t * squash / deckQ.z + .5 - drift, 1. - (deck.y / z - deckQ.x) / (deckQ.y - deckQ.x));
      // far off, a pixel spans many texels across. The plan is the deck's colour times its opacity (so the
      // two blur alike far off), under it the opacity, each cloud's turn to come as the sky fills, and the
      // light of a heavy overcast's base; and last, a quarter as high, twice the light the high wisps add
      float lod = log2(max(t * squash / f * float(textureSize(cld, 0).x) / deckQ.z, 1.));
      float vy = clamp(uv.y, .002, .998) * 4. / 9.;
      vec3 cc = deckAt(vec2(uv.x, vy), lod);
      vec3 pl = deckAt(vec2(uv.x, vy + 4. / 9.), lod);
      vec2 hi = vec2(uv.x, (8. + clamp(uv.y, .008, .992)) / 9.);
      vec3 wisps = deckAt(hi, lod) * .5 * smoothstep(1., .97, uv.y);
      float al = pl.r;
      // where the deck is all but clear its colour is the jpeg's noise over next to nothing: the overcast
      // sheet, which shows there too, would light it up into sparks
      cc = mix(vec3(lsk), min(cc / max(al, .04), vec3(1.)), smoothstep(.02, .08, al));
      al *= smoothstep(1., .97, uv.y);
      // the deck is baked with a few clouds (.5); with fewer they go one by one, each whole, by their turn: cut
      // down to its heart a cloud lost its billows. And so they do as the overcast closes over them
      float few = max(.75 - 1.5 * cl, 1.15 * smoothstep(.35, 1., over)), a2 = al;
      if (few > 0.) a2 *= smoothstep(few - .05, few + .05, pl.g);
      // the overcast: the plan's heavy base, its bellies dark and the thin places between them light, and
      // lightest toward the horizon. It closes in patches, the thick ones first
      // the clouds of the deck are drawn out as much as the plan is drawn in here, the overcast is not: high
      // up, drawn in to a half, its bellies hung down as drips
      float ax = uv.x;
      if (over > 0. && squash > 1.) { ax = w.x * t / deckQ.z + .5 - drift; pl.b = deckAt(vec2(ax, vy + 4. / 9.), max(lod - log2(squash), 0.)).b; }
      float torn = pl.b;
      if (over > 0. && over < 1.) {
        // the plan has its great lumps only, and cut by them alone the patches had the smooth edge of marble
        float cells = floor(deckQ.z / (deck.y * .35));
        float shred = (shreds(vec2(ax * cells, 4. * sqrt(deck.y * z) / deckQ.z * cells), cells) - .47) * smoothstep(1., .75, over);
        torn += shred * 1.1; pl.b = clamp(pl.b + shred * .45, 0., 1.);
      }
      // all but closed, it has no holes left: the sky a little through its light places made them darker than their rims
      float shut = smoothstep(.55, .72, over);
      float sh = over > 0. ? smoothstep(0., .4, over * 1.6 + shut * .4 - torn) * smoothstep(-.03, .01, w.y) : 0.;
      float full = water ? .85 : .95;
      if (over > 0.) {
        vec3 sheet = grey * mix(.4 + .95 * pl.b, 1.12, smoothstep(.2, .02, w.y) * .75);
        // where it is thin, at a patch's edge, the light comes through: grey over the blue, it was a stain. And
        // while there is sky between the patches, the light from there is on them too
        sheet = mix(sheet * mix(1.35, 1., over), grey * mix(1.4, 1.3, over), smoothstep(0., .9, 1. - sh));
        // before the sun is up over the clouds or as it goes under them it shines through the gap over the
        // horizon, and lights the bellies from below, less and less overhead
        float under = low.a * (.85 * smoothstep(.2, .03, w.y) + .22 * smoothstep(.5, .1, w.y) * smoothstep(.35, .75, pl.b));
        sheet = mix(sheet, low.rgb * (.45 + .6 * pl.b), min(under, .9));
        // the frame's own low sun comes through it, faint
        sheet *= mix(vec3(1.), back / max(dot(back, LUM), 1e-3), .45 * clamp((back.r - back.b) * 2., 0., 1.));
        // over the deep blue its edges are light; before a sky as pale as they are they were an outline, lighter
        // than the cloud and the sky both
        float behind = dot(back, LUM), pale = smoothstep(.85, .65, over)
          * max(smoothstep(.3, .5, behind) * smoothstep(.3, .1, back.b - back.r), .8 * smoothstep(.45, .65, behind));
        sheet = mix(sheet, back, pale * smoothstep(.65, 1., dot(sheet, LUM) / max(behind, 1e-3)));
        // it draws over the deck's own clouds, which lose their sun as it closes: standing white before a grey
        // sky they looked pasted on
        cc = mix(cc, grey * (.55 + 1.05 * dot(cc, LUM)), smoothstep(0., .6, over));
        back = mix(mix(back + wisps, cc, before ? 0. : a2 * full), sheet, sh * (water ? .85 : 1.));
        a2 *= 1. - sh;
      } else back = mix(back + wisps, cc, before ? 0. : a2 * full);
      if (before) passing = vec4(cc, a2 * full * open);
      veil = max(max(a2, sh) * sk, passing.a);
    }
    c = mix(land + back * sk, passing.rgb, passing.a);
  }
  if (fg > 0. || rain > 0.) {
    // fog lies in the valley and thins upward: the way through it to this point, or out of its top
    // where there is only sky, so a mountain fades into the same air as the sky beside it. With snow
    // or rain falling it fills the air higher up
    float top = mix(450., 1600., min((snow + rain) * 1.4, 1.)), wy = abs(w.y) < 1e-3 ? 1e-3 : w.y;
    // a mirror smeared by the wind keeps no outline of the mountains in the fog
    bool soft = water && smeared > 0.;
    // (but for what stands near, a stone or its image: no fog is before it)
    if (soft && v < .05) {
      float s = v, n = 1.;
      for (int k = 0; k < 12; k++) {
        vec2 t = p + vec2(0., (float(k) - 5.5) * 9. * px);
        float d = disp(t);
        if (d < .05 && wet(t)) { s += d; n += 1.; }
      }
      v = s / n;
    }
    float way0 = v > 0. ? 10. / v : 60000.;
    float way = (1. - exp(-clamp(way0 * wy / top, -2., 40.))) * top / wy;
    float bank = .75 + .5 * noise(vec2(pr.x / (220. * px) + time * .01, pr.y / (70. * px)));
    // a haze first, thinner than the banks that lie in it; rain is a thinner veil yet
    float range = 600. * pow(30., 1. - fg);
    float tau = way * bank * (min(fg * 4., 1.) / range + rain / 26000.);
    if (v > 0. && !soft) {
      // the higher a slope, the less of it is hidden, however thick the weather: a mountain is a pale shape
      // over a foot lost in the fog, not gone. Slow gaps drift by, and it stands out more, then less
      float high = way0 * wy;
      float gap = noise(vec2(w.x * 5. - time * .011, w.y * 9. + 3.)) + .4 * noise(vec2(w.x * 14. - time * .019, w.y * 22.));
      float most = mix(mix(3., 1.3, smoothstep(300., 1900., high)), .75, smoothstep(2600., 4000., high));
      tau /= 1. + tau / (most * mix(1.25, .85, smoothstep(.4, 1., gap)));
      // so high, its snow is as pale as the fog before it: with the weather shading it, it shows
      c *= 1. - .34 * smoothstep(1900., 3800., high) * min(tau, 1.) * (water ? 1. : cov);
    }
    float k = (1. - exp(-tau)) * mirror;
    // with the sun on it, it is all but white; and the thicker, the whiter: the light goes round in it, and
    // what blue of the sky it had is lost. Darker than the snow under it, it was smoke
    vec3 fog = mix(grey, vec3(dot(grey, LUM)), .7 * fg) * (1.06 + .16 * sunny + .3 * fg * (1. - sunny));
    // it lies in the ground's own light: blue in the shade of dawn and under the moon, and no brighter there
    // than that light makes it
    vec3 amb = mix(textureLod(col, vec2(.5, .6), 7.).rgb, textureLod(nxt, vec2(.5, .6), 7.).rgb, fade);
    // a dull noon's light is cold: what is warm there are a storm's lamps, too weak to colour the fog
    amb = mix(amb, min(amb, vec3(amb.b)), (1. - sunny) * max(1. - low.a * 3., 0.));
    float al = max(dot(amb, LUM), 1e-3), dark = smoothstep(.22, .1, lsk);
    // at night what light the ground has is a village's, warm; the fog over it is the moon's, and warm only
    // about the lamps
    fog *= mix(mix(vec3(1.), amb / al, .6), vec3(.72, .98, 1.35), dark);
    // and no darker than the moonlit snow it lies on
    float lit = dot(fog, LUM); fog *= clamp(lit, .85 * al * dark, mix(2.6, 1.3, dark) * al) / lit;
    if (dark > 0.) {
      vec3 near = mix(textureLod(col, uvOf(p), 6.).rgb, textureLod(nxt, uvOf(p), 6.).rgb, fade);
      fog += max(near.r - near.b, 0.) * vec3(1., .62, .3) * .8 * dark;
    }
    c = mix(c, fog, k);
    veil = max(veil, k * (1. - cov));
    // the banks, far to near, each before what is farther and as high as it stands there: a summit stays
    // out over them. They drift, the near ones past the far, whole turns of the pattern an hour
    if (fg > 0.) for (int i = 2; i >= 0; i--) {
      float far = 700. * pow(3., float(i)), size = 512. * exp2(float(i) - 1.);
      float there = v > 0. ? smoothstep(far * .8, far * 1.3, 10. / v) : 1.;
      if (there == 0.) continue;
      vec2 at = vec2(w.x * far / size * .25 - fract(time * float(6 - 2 * i) / 3600.), clamp(w.y * far / size + .12, .01, .99));
      vec2 b = textureLod(bnk, vec2(at.x, (float(i) + 1. - at.y) / 3.), 0.).rg;
      b.r *= there * smoothstep(.05, .5, fg) * mirror;
      c = mix(c, fog * (.55 + .9 * b.g), b.r);
      veil = max(veil, b.r * (1. - cov));
    }
    // and low over a lake its own breath, in scraps, the far ones thicker; the water shows them too. From a
    // village high over its river there is none to see
    if (fg > 0. && eye > 0. && eye < 10.) for (int i = 3; i >= 0; i--) {
      float n = float(i), far = 16. * pow(2.1, n), size = 4.5 * pow(1.9, n);
      float rise = (p.y - horizon * src.y) / f * far, x = p.x / f * far / size;
      for (int k = water ? 0 : 1; k < 2; k++) {
        // how high over the water the ray passes there: down to the lake, or up from it
        float y = k == 1 ? rise + eye : -rise - eye;
        float there = smoothstep(-.02, .25, y) * smoothstep(1., .45, y / size) * (water || v == 0. ? 1. : smoothstep(far * .85, far * 1.15, 10. / v));
        if (there == 0.) continue;
        float scrap = (.45 + .13 * n) * smoothstep(.1, .8, fg) * smoothstep(.25, .6, noise(vec2(x * .5 + n * 7. - time * .006, n)));
        // whole turns of the pattern an hour
        vec2 b = textureLod(bnk, vec2(x * .22 + n * .37 - fract(time * (9. - 2. * n) / 3600.), (float(i % 3) + 1. - clamp(y / size + .1, .01, .99)) / 3.), 1.).rg;
        b.r *= there * scrap * (k == 0 ? .7 * mirror : 1.);
        c = mix(c, fog * (.6 + .8 * b.g), b.r);
        veil = max(veil, b.r * (1. - cov));
      }
    }
  }
  // the clock on the home screen, in the sky behind the mountains: what stands as high hides
  // its digits, and the lake mirrors them; it keeps its place on the screen as the pages turn. Its ink is the sky's own colour, lightened; at night it glows a little.
  // A cloud or fog in front only dims it: the ink goes white, with no shade behind (any read as an
  // outline round the digits). Drawn over the fog: a clock lost in it would be no clock
  if (clkOn > 0.) {
    vec2 drift = vec2(yaw * f * .008727, 0.);
    float ls = dot(sky, LUM);
    // by day all but white: tinted like the sky, it was lost where the sky is pale
    vec3 ink = ls < .5 ? sky * .25 + .75 : sky * .1 + .9;
    float sk = max(1. - cov, clkFront);
    if (sk > 0.) {
      float a = clkAt(ps + drift, 0.), b = clkAt(ps + drift, 4.), g = b * (1. - smoothstep(.1, .4, ls));
      vec3 lit = mix(ink, vec3(1.), veil);
      c = mix(c, lit, a * .95 * sk * clkOn) + lit * g * .25 * sk * clkOn;
    }
    if (water && clkFront == 0.) {
      vec2 m = vec2(p.x, 2. * horizon * src.y - p.y);
      if (disp(m) == 0.) c = mix(c, mix(ink, vec3(1.), veil) * .8, clkAt(m + drift, 0.) * .55 * (1. - .3 * veil) * clkOn * wsk);
    }
  }
  // the near reeds, over all that. Ground nearer than 170 m moves as if it were there, as in solve
  if (reedy.x > 0. && still.y < .03 * src.y && still.y > -.43 * src.y) {
    vec2 r = still + (f * T.xy - still * T.z) * .006;
    float m = mix(reedy.x, reedy.y, smoothstep(-.1, .1, r.x / src.y)) * f / 10., up = r.y - horizon * src.y + eye * m;
    // under the foot it is their image, and ripples with the water
    float under = life * smoothstep(0., .3 * m, -up);
    r += rp.xy * under;
    // the unseen wavelets stretch it, as they do the mirror
    bool drawn = under > 0. && rp.w > .7 * px;
    float j = hash(floor(still / px) + 9.1);
    vec4 rd = vec4(0);
    // the open water between the two stands, farther from both than the most that a reed so high sways (sway), has none
    float wind = swayed(), most = (pow(min(abs(up) / m, 3.) / 2.4, 1.7) * 1.17 + .012) * wind * m * life + .15 * rp.w * under;
    // the nearest first: what it hides is not looked for
    for (int k = 5; k >= 0 && abs(r.x) + most > .24 * src.x - 2. && rd.a < .999; k--) {
      vec2 at = r - sway(r, m, up, float(k), wind); vec4 one = vec4(0);
      if (drawn) for (int n = 0; n < 3; n++) {
        float o = (float(n) + j) / 3. - .5;
        one += reedAt(at + vec2(o * .3, o * 2.) * rp.w * under, float(k)) / 3.;
      } else one = reedAt(at, float(k));
      rd += one * (1. - rd.a);
    }
    rd.rgb *= mix(1., rp.z, .85 * under) / max(rd.a, 1e-3);
    // under a deck that the frame was not baked under, no sun on them
    float dull = smoothstep(.45, .9, weather.x) * (lsk > .1 ? .9 : .25) * sunny;
    rd.rgb = mix(rd.rgb, mix(vec3(dot(rd.rgb, LUM)), rd.rgb, .5) * .9, dull);
    c = mix(c, rd.rgb, rd.a);
  }
  // falling snow, in five sheets 2.5, 10, 25, 70 and 160 m off: a flake hides behind anything nearer, the
  // near ones fall faster across the screen, smear a little along their path in a frame's time and are
  // out of the lens's focus, which stays on the mountain: a few large ones, soft.
  // Flakes differ: far off they are grains, nearer clumps of crystals caught together, each of its own
  // shape (flakes.py) and tumbling as it falls. Each is one
  // in a cell of a grid, and rows of them showed: so every sheet's grid is turned its own way, a flake
  // stands anywhere in its cell that holds it whole, and the two far sheets, the thickest, are two grids each
  if (snow > 0.) {
    float l0 = clamp(dot(grey, LUM) * 1.25 + .05, .12, .92);
    // white against a mountain, all but lost against the bright cloud it falls from; and lit by what is
    // around it: at night the windows and lamps light the flakes, and warm
    vec3 amb = textureLod(col, clamp(uvOf(q), vec2(0), vec2(1)), 5.).rgb;
    float la = min(dot(amb, LUM) * 5., 1.) * (1. - smoothstep(.1, .25, lsk));
    vec3 flake = vec3(.97, .985, 1.) * max(l0, la) * mix(vec3(1), amb / max(dot(amb, LUM), 1e-3), .4 * smoothstep(0., .15, la - l0));
    // white in the blue of a dusk they looked yellow, and were darker than the sky behind them: they take on
    // the light of what is there
    float lc = dot(c, LUM);
    vec3 lent = c / max(lc, 1e-3) * max(dot(flake, LUM), min(1.3 * lc, .97));
    flake = mix(flake, lent, .75 * smoothstep(.6, .3, lsk) * smoothstep(.02, .1, lc) * (1. - smoothstep(0., .1, la - l0)));
    for (int i = 0; i < 7; i++) {
      bool disc = i == 0;
      float vl = disc ? 4. : i == 1 ? 1. : i == 2 ? .4 : i < 5 ? .14 : .0625;
      if (v > vl) continue;
      vec2 at = still * (1. - min(T.z * vl / 10., .7)) + f * T.xy * vl / 10.;
      float cs = (disc ? 46. : 6.5 + 30. * min(vl, 1.) + 5. * vl) * px;
      // metres a second: a flake falls about 1 m/s and drifts with the wind; on screen that is f v / 10
      float sp = f * vl / 10.;
      float turn = .5 + float(i) * .77, ct = cos(turn), st = sin(turn);
      mat2 grid = mat2(ct, st, -st, ct);
      vec2 g = grid * (at - vec2(.25, -1.) * sp * time) / cs + float(i) * 17.3;
      vec2 id = floor(g), fr = fract(g) - .5;
      float h = hash(id);
      if (h > (disc || i > 2 ? .4 : .45) * snow) continue;
      float h2 = hash(id + 31.7), h3 = hash(id + 57.1);
      // each flake sways on its own beat
      float ph = time * (.8 + h3) + h * 20.;
      vec2 vel = vec2(.25 + cos(ph) * .12 * (.8 + h3) * cs / sp, -1.) * sp;
      // the smear: the frame's 1/30 s of the path, a little less, as a shutter would
      float len = length(vel) / 30. * .15; vec2 dir = normalize(vel);
      // many small and few large; a clump is mostly air between its arms, so larger for the same snow in it
      float r = px * (disc ? 2.6 + 3.8 * h3 : i == 1 ? 1.1 + 3.4 * h2 * h2 : i == 2 ? .6 + 1.7 * h2 * h2 : (.3 + vl) * (.7 + .7 * h2 * h2));
      bool clump = r > 1.1 * px;
      float room = max(.5 - .12 - (r + px + len * .5) / cs, 0.);
      vec2 ctr = (vec2(hash(id + 91.3), hash(id + 143.9)) * 2. - 1.) * room;
      vec2 l = (fr - ctr) * grid * cs - vec2(sin(ph) * .12, sin(ph * .7) * .04) * cs;
      float a;
      if (clump) {
        float rot = time * (h3 - .5) * 2.4 + h * 44., cr = cos(rot), sr = sin(rot);
        // seen edge on and full face by turns
        vec2 lie = vec2(1., .62 + .38 * abs(cos(time * (.5 + h2) + h3 * 9.)));
        vec2 cell = floor(vec2(fract(h * 91.7), fract(h2 * 57.3)) * 4.);
        // the copy of the shape as small as it is drawn; the nearest a little out of focus
        float lod = log2(max(64. / r * view.y / 2400., 1.)) + (disc ? 1. : 0.);
        a = 0.;
        for (int k = 0; k < 3; k++) {
          // what falls past close by smears a little
          vec2 t = mat2(cr, -sr, sr, cr) * (l - dir * len * (disc ? float(k - 1) * .4 : 0.)) / (r * lie);
          if (max(abs(t.x), abs(t.y)) < 1.) a += textureLod(flk, (cell + .5 + t * .5) * .25, lod).r;
          if (!disc) { a *= 3.; break; }
        }
        // light goes round inside a clump and comes out of its gaps too: more solid than its ice
        a = 1. - pow(1. - min(a / 3., 1.), disc ? 3.2 : 4.);
      } else {
        l -= dir * clamp(dot(l, dir), -len * .5, len * .5);
        // the smear spreads a flake's light, it does not add to it
        a = (1. - smoothstep(r * .3, r + .6 * px, length(l))) * min(1., r / (r + len * .5) * 1.6);
      }
      c = mix(c, flake * (.85 + .25 * h2), a * (.6 + .4 * h3) * min(snow * 1.3, 1.) * (v == 0. ? 1. - .4 * smoothstep(.1, .3, lsk) : 1.));
    }
  }
  // falling rain, in five sheets 3 to 80 m off: a drop is seen as the streak it leaves in a frame's time,
  // of the sky's light, bright against the land and all but lost against the cloud. Every column of a
  // sheet falls at its own pace, so no rows of streaks show
  if (rain > 0.) {
    vec3 light = grey * 1.3 + .03;
    for (int i = 0; i < 5; i++) {
      float fi = float(i), d = i == 0 ? 3. : i == 1 ? 7. : i == 2 ? 15. : i == 3 ? 35. : 80.;
      if (v > 10. / d) continue;
      float m = f / d, len = .2 * m;   // frame pixels to a metre there, and the streak's length
      vec2 at = still * (1. - min(T.z / d, .7)) + f * T.xy / d;
      // the wind slants it, a gust a little more
      float slant = .04 + .16 * weather.z + .02 * sin(time * .7 + fi * 2.);
      at.x += at.y * slant;
      float col1 = at.x / (.144 * m) + fi * 31.7, cx = floor(col1);
      float h0 = hash(vec2(cx, fi * 7.7 + 3.1));
      float row = at.y / (.54 * m) + time * (7. + 2.5 * h0) / .54 + h0 * 53., cy = floor(row);
      vec2 id = vec2(cx, mod(cy, 1021.) + fi * 11.);
      float h = hash(id);
      if (h > .2 + .75 * rain) continue;
      float h2 = hash(id + 41.3), h3 = hash(id + 77.9);
      vec2 l = vec2(fract(col1) - .15 - .7 * h2, fract(row) - .22 - .56 * h3) * vec2(.144, .54) * m;
      // no thinner than the screen can show, but fainter for it; the nearest is out of focus, and wide
      float thin = .0011 * m * (.7 + .6 * h2), r = max(thin * (i == 0 ? 1.8 : 1.), .4 * px);
      float a = exp(-l.x * l.x / (r * r)) * smoothstep(.5, .2, abs(l.y) / len) * min(1.6 * thin / r, 1.);
      c = mix(c, light, a * (i == 0 ? .3 : .5) * (.6 + .4 * h3) * (v == 0. ? .6 : 1.));
    }
  }
  // a soft glow around the brightest light, drawn once a frame of the day (GLOW)
  if (bloom > 0.) {
    vec2 uv = uvOf(p);
    vec3 bl = texture(glow, uv).rgb;
    if (fade > 0.) bl = mix(bl, texture(glown, uv).rgb, fade);
    // the glow of a bright clear sky does not come through the overcast over it: it tinted the clouds
    c += bloom * bl * (1. - .9 * veil * smoothstep(.45, .9, weather.x));
  }
  if (grade > 0) c = mix(c, graded(c), gradeK);
  if (tune != vec4(0)) {
    c *= exp2(tune.x * .8) * vec3(1. + .14 * tune.w, 1., 1. - .18 * tune.w);
    c = max(mix(vec3(.42), c, 1. + .45 * tune.y), 0.);
    c = max(mix(vec3(dot(c, LUM)), c, 1. + tune.z), 0.);
  }
  // screen off: a dim, cold silhouette
  float l = dot(c, LUM);
  c = mix(pow(max(l, 0.), 1.4) * vec3(.5, .6, .8) * .22, c, awake);
  vec2 n = sp * vec2(view.x / view.y, 1.);
  // cinema and film darken the corners more; film's grain is coarser and stronger
  c *= 1. - vign * (grade == 1 || grade == 2 ? 1.6 : 1.) * smoothstep(.4, 1.5, dot(n, n));
  c += grade == 2
    ? (noise(gl_FragCoord.xy / 1.3 + seed * 37.) - .5) * grain * 1.8
    : (hash(gl_FragCoord.xy + seed) - .5) * grain;
  o = vec4(c, 1.);
}
"""

		// The glow a lens spreads round a frame's brightest light: twelve wide taps for every pixel, and the
		// same as long as the frame is. So it is drawn once, small, as the frame loads
		const val GLOW = """#version 300 es
precision highp float;
in vec2 sp; out vec4 o;
uniform sampler2D col, dep;
uniform vec2 src;
uniform float sunny;
void main() {
  // the frame's rows run down, and so do this picture's
  vec2 uv = sp * .5 + .5;
  float px = src.y / 900.;
  vec3 bl = vec3(0);
  for (int i = 0; i < 12; i++) {
    float a = float(i) * 2.39996, r = (4. + 22. * sqrt(float(i) / 12.)) * px;
    vec2 t = clamp(uv + vec2(cos(a), -sin(a)) * r / src, vec2(0), vec2(1));
    // the sky of a frame baked under an overcast is a clear one, not to be seen, and lights nothing:
    // its sunset lay red along the mountain's edges
    vec2 d = texture(dep, t).rg;
    if (sunny > 0. || d.r + d.g > 0.) bl += max(textureLod(col, t, 1.).rgb - .82, 0.) * (1. - r / (30. * px));
  }
  o = vec4(bl / 12. * 6. * vec3(1., .86, .72), 1.);
}
"""

		// for every patch of eight by eight of the depth map, the farthest and the nearest in it and ten pixels
		// round it, as the map's own bytes: drawn once, as the place loads
		const val HOOD = """#version 300 es
precision highp float;
out vec4 o;
uniform sampler2D dep;
void main() {
  ivec2 at = ivec2(gl_FragCoord.xy) * 8, end = textureSize(dep, 0) - 1;
  vec2 far = vec2(1.), near = vec2(0.);
  for (int y = -10; y < 18; y++) for (int x = -10; x < 18; x++) {
    vec2 d = texelFetch(dep, clamp(at + ivec2(x, y), ivec2(0), end), 0).rg;
    if (d.r < far.r || d.r == far.r && d.g < far.g) far = d;
    if (d.r > near.r || d.r == near.r && d.g > near.g) near = d;
  }
  o = vec4(far, near);
}
"""
	}
}
