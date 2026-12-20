package io.github.winerar.mountains.gl

import android.graphics.Bitmap
import android.opengl.GLES30
import android.opengl.GLUtils
import androidx.core.graphics.createBitmap
import io.github.winerar.mountains.motion.Shot
import io.github.winerar.mountains.scene.CLOCK_W
import io.github.winerar.mountains.scene.DECK_Q0
import io.github.winerar.mountains.scene.DECK_Q1
import io.github.winerar.mountains.scene.DECK_SPAN
import io.github.winerar.mountains.scene.Place
import io.github.winerar.mountains.scene.Time
import io.github.winerar.mountains.scene.VFOV_DEGREES
import java.nio.ByteBuffer
import java.nio.ByteOrder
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
	private var program = 0
	private val tex = IntArray(6)       // colour, the next colour while fading, depth, clouds, the next clouds, the clock
	private var srcW = 1
	private var srcH = 1
	private var hasNext = false
	private val quad: ByteBuffer = ByteBuffer.allocateDirect(8 * 4).order(ByteOrder.nativeOrder()).apply {
		asFloatBuffer().put(floatArrayOf(-1f, -1f, 1f, -1f, -1f, 1f, 1f, 1f))
	}
	private val u = HashMap<String, Int>()

	fun start() {
		program = link(VERTEX, FRAGMENT)
		GLES30.glGenTextures(6, tex, 0)
		for (name in listOf("col", "nxt", "dep", "src", "view", "f", "yaw", "zoom", "pin", "vign", "grain", "seed", "awake", "bloom", "T", "fade", "px", "time", "life", "snow", "horizon", "eye", "mist", "weather", "grade", "cld", "cldn", "deck", "deckQ", "clk", "clkBox", "clkOn")) {
			u[name] = GLES30.glGetUniformLocation(program, name)
		}
	}

	/** Shows [color] with [depth] and its cloud deck [clouds] (none: a clear sky); all are recycled by the caller. */
	fun frame(color: Bitmap, depth: Bitmap, clouds: Bitmap?) {
		srcW = color.width
		srcH = color.height
		upload(tex[0], color, GLES30.GL_LINEAR)
		upload(tex[2], depth, GLES30.GL_NEAREST)
		mipmaps(tex[0])
		deck(tex[3], clouds)
		hasNext = false
	}

	/** Loads the frame to fade to, from the same camera, and its deck; [fade] in [draw] blends to them. */
	fun next(color: Bitmap, clouds: Bitmap?) {
		upload(tex[1], color, GLES30.GL_LINEAR)
		mipmaps(tex[1])
		deck(tex[4], clouds)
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
		hasNext = false
	}

	/** A deck's plan wraps round across, as its pattern does; a missing one is a clear sky. */
	private fun deck(id: Int, clouds: Bitmap?) {
		val b = clouds ?: createBitmap(1, 1).apply { eraseColor(0xff000000.toInt()) }
		upload(id, b, GLES30.GL_LINEAR)
		GLES30.glTexParameteri(GLES30.GL_TEXTURE_2D, GLES30.GL_TEXTURE_WRAP_S, GLES30.GL_REPEAT)
		mipmaps(id)
		if (clouds == null) b.recycle()
	}

	/** [seconds] runs the water, mist and snow; it may turn over now and then. [clock] shows the clock's face, 0 to 1. */
	fun draw(width: Int, height: Int, shot: Shot, fade: Float, seed: Float, place: Place, time: Time, seconds: Float, clock: Float) {
		GLES30.glViewport(0, 0, width, height)
		GLES30.glUseProgram(program)
		bind(0, tex[0], "col"); bind(1, if (hasNext) tex[1] else tex[0], "nxt"); bind(2, tex[2], "dep")
		bind(3, tex[3], "cld"); bind(4, if (hasNext) tex[4] else tex[3], "cldn"); bind(5, tex[5], "clk")
		val focal = (srcH / 2f) / tan(Math.toRadians(VFOV_DEGREES / 2.0).toFloat())
		GLES30.glUniform2f(u.getValue("src"), srcW.toFloat(), srcH.toFloat())
		// the screen shows the frame's whole height; its width is the screen's share of it
		GLES30.glUniform2f(u.getValue("view"), srcH * width.toFloat() / height, srcH.toFloat())
		GLES30.glUniform1f(u.getValue("f"), focal)
		GLES30.glUniform1f(u.getValue("px"), srcH / 900f)
		// closer on the lock screen, about the summit, which moves from where the lock screen has it to its own place
		GLES30.glUniform1f(u.getValue("zoom"), shot.zoom)
		val (sx, sy) = place.peakAt
		val atY = place.lockY + (sy - place.lockY) * shot.home
		GLES30.glUniform4f(u.getValue("pin"), sx * srcH, sy * srcH, sx * srcH, atY * srcH)
		GLES30.glUniform3f(u.getValue("T"), shot.tx, shot.ty, shot.tz)
		GLES30.glUniform1f(u.getValue("yaw"), shot.yaw)
		GLES30.glUniform1f(u.getValue("awake"), shot.awake)
		GLES30.glUniform1f(u.getValue("bloom"), shot.bloom)
		GLES30.glUniform1f(u.getValue("vign"), 0.25f)
		GLES30.glUniform1f(u.getValue("grain"), 0.02f)
		GLES30.glUniform1f(u.getValue("seed"), seed)
		GLES30.glUniform1f(u.getValue("fade"), if (hasNext) fade else 0f)
		GLES30.glUniform1f(u.getValue("time"), seconds)
		GLES30.glUniform1f(u.getValue("life"), shot.life)
		GLES30.glUniform1f(u.getValue("snow"), shot.snow)
		// the scene's own few clouds at dawn and dusk, more as the weather has them
		GLES30.glUniform3f(u.getValue("weather"), maxOf(shot.sky.clouds, place.frame(time).clouds), shot.sky.fog, shot.sky.wind)
		GLES30.glUniform2f(u.getValue("deck"), Math.toRadians(place.pitch.toDouble()).toFloat(), place.deckAbove)
		GLES30.glUniform3f(u.getValue("deckQ"), DECK_Q0, DECK_Q1, DECK_SPAN)
		GLES30.glUniform1i(u.getValue("grade"), shot.grade)
		GLES30.glUniform1f(u.getValue("horizon"), place.horizon)
		GLES30.glUniform1f(u.getValue("eye"), place.eye)
		// the clock stands in the sky over the summit, its digits' feet behind it
		val (cx, cy) = place.clockAt
		GLES30.glUniform4f(u.getValue("clkBox"), cx * srcH, cy * srcH, CLOCK_W / 2f * srcH, CLOCK_W / 4f * srcH)
		GLES30.glUniform1f(u.getValue("clkOn"), clock * shot.home * shot.first)
		// mist is thickest at dawn and dusk, thinnest in the midday sun
		val thick = when (time) { Time.Day -> 0.55f; Time.Sunrise, Time.Evening -> 1f; Time.Twilight -> 0.85f; Time.Night -> 0.7f }
		val m = place.mist
		GLES30.glUniform4f(u.getValue("mist"), if (m.distance > 0f) 10f / m.distance else 0f, m.y, m.height, m.amount * thick)
		GLES30.glBindBuffer(GLES30.GL_ARRAY_BUFFER, 0)
		GLES30.glEnableVertexAttribArray(0)
		GLES30.glVertexAttribPointer(0, 2, GLES30.GL_FLOAT, false, 0, quad)
		GLES30.glDrawArrays(GLES30.GL_TRIANGLE_STRIP, 0, 4)
	}

	private fun bind(unit: Int, id: Int, name: String) {
		GLES30.glActiveTexture(GLES30.GL_TEXTURE0 + unit)
		GLES30.glBindTexture(GLES30.GL_TEXTURE_2D, id)
		GLES30.glUniform1i(u.getValue(name), unit)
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
		const val VERTEX = """#version 300 es
in vec2 p; out vec2 sp;
void main() { sp = p; gl_Position = vec4(p, 0., 1.); }
"""

		// The same lens as web/parallax.html. Bitmaps come top row first: v runs down.
		const val FRAGMENT = """#version 300 es
precision highp float;
in vec2 sp; out vec4 o;
uniform sampler2D col, nxt, dep;
uniform vec2 src, view;
uniform vec4 pin;    // the frame point (the summit) that shows at a screen point, both in frame pixels
uniform float f, yaw, zoom, vign, grain, seed, awake, bloom, fade, px;
uniform float time, life, snow, horizon, eye;
uniform vec4 mist;
uniform vec3 T, weather;   // clouds, fog, wind
uniform sampler2D cld, cldn;   // the cloud deck's plan, and the next frame's
uniform vec2 deck;     // the camera's tilt up (radians), the deck's base over it (metres)
uniform vec3 deckQ;    // the plan's rows: deck height per metre ahead at its bottom and top; and its span across, metres
uniform int grade;
uniform sampler2D clk;   // the clock's face: white digits on clear
uniform vec4 clkBox;     // its middle and half size in the frame, frame pixels, y up
uniform float clkOn;
const vec3 LUM = vec3(.2126, .7152, .0722);
vec2 uvOf(vec2 q) { return vec2((q.x + src.x * .5) / src.x, 1. - (q.y + src.y * .5) / src.y); }
vec3 depAt(vec2 q) { return texture(dep, uvOf(q)).rgb; }
float disp(vec2 q) { vec2 rg = depAt(q).rg; return (rg.r * 255. * 256. + rg.g * 255.) / 65535.; }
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
float hash(vec2 p) { p = fract(p * vec2(.1031, .1030)); p += dot(p, p.yx + 33.33); return fract((p.x + p.y) * p.x); }
float noise(vec2 x) {
  vec2 i = floor(x), u = fract(x); u = u * u * (3. - 2. * u);
  return mix(mix(hash(i), hash(i + vec2(1, 0)), u.x), mix(hash(i + vec2(0, 1)), hash(i + 1.), u.x), u.y);
}
float fbm(vec2 x) {
  float s = 0., a = .5;
  for (int i = 0; i < 4; i++) { s += a * noise(x); x = x * 2.03 + vec2(1.7, 9.2); a *= .5; }
  return s;
}
// how much of the pixel at q the mountain covers: the depth map's blue is 255 on water, 0 in the sky
// and the coverage, out of 127, elsewhere
float cover(vec2 q) { float b = depAt(q).b; return b > .5 ? 1. : min(b * 255. / 127., 1.); }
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
  float wind = weather.z;
  // the air comes and goes over a minute or two: a mirror calm, a light air that ruffles a patch
  // here and there, a breeze over the whole lake. The hour of time goes round a circle, so the
  // hour's turn is seamless; a real wind never falls calm
  float ta = time * 6.2832 / 3600.;
  float air = smoothstep(.22, .78, noise(vec2(cos(ta), sin(ta)) * 6.4 + 17.));
  air = mix(air, 1., smoothstep(.35, .8, wind));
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
  // a tilt toward the eye raises the mirrored ray: the image under the horizon moves down
  float th = atan(he, z), sh = sin(th + 2. * g.y), s0 = sin(th);
  float r1 = .02 + .98 * pow(1. - clamp(sh, 0., 1.), 5.), r0 = .02 + .98 * pow(1. - s0, 5.);
  vec2 shift = vec2(2. * f * g.x * (s0 + .25), -2. * f * g.y);
  return vec4(shift, clamp(r1 / r0, .55, 1.7), min(.6 * f * lost, 24. * px));
}

void main() {
  // this screen pixel, in frame pixels from the centre, y up
  // a little over the full frame, so the camera's moves never bring its edge in
  vec2 q = (pin.xy + (sp * view * .5 - pin.zw) / zoom) / 1.1 - vec2(yaw * f * .01745, 0.);
  // the frame pixel that lands here: p' = (p - f T.xy v/10) / (1 - Tz v/10), a few steps to solve
  vec2 p = q; float v = 0.;
  // ground nearer than about 170 m moves as if it were there: the step in would walk through it
  // most pixels settle in two steps: the rest are not needed (on the lake each costs ten fetches)
  for (int i = 0; i < 5; i++) {
    v = moveDisp(p); float vc = min(v, .06);
    vec2 np = q * (1. - T.z * vc / 10.) + f * T.xy * vc / 10.;
    bool still = dot(np - p, np - p) < .0025 * px * px;
    p = np;
    if (still) break;
  }
  // sky the move has opened behind a ridge: no frame pixel lands here. The solve swings between the
  // ridge and the sky and stops on either: on the sky, away from where that sky is (the clouds and the
  // clock, drawn from p, tore along the ridge); on the ridge, its edge drawn again over the sky. The sky
  // stays where it is, and where the frame has the ridge there, comes from the nearest sky round it
  bool wp = wet(p);
  if (!wp && disp(p) == 0.) v = 0.;
  bool hole = v == 0.
    ? disp(q) > 0. && !wet(q)
    : !wp && length((p - f * T.xy * min(v, .06) / 10.) / (1. - T.z * min(v, .06) / 10.) - q) > .15 * px;
  vec2 landed = p;
  if (v == 0.) p = q;
  vec3 c = colAt(p);
  float cov = cover(p);
  if (hole) {
    bool found = false;
    // the first sky round it is right at the ridge, in the jpeg's ringing round the edge: each pixel of
    // the gap copied the edge from a little further on, echoes of the ridge over the sky. A few pixels
    // on, the same way, the sky is clean
    for (int r = 1; r <= 4; r++)
      for (int k = 0; k < 8; k++) {
        vec2 d = vec2(cos(float(k) * .7854), sin(float(k) * .7854)), t = q + d * 2. * float(r) * px;
        if (!found && disp(t) == 0.) { vec2 o = t + d * 4. * px; c = colAt(disp(o) == 0. ? o : t); found = true; }
      }
    if (found) { v = 0.; p = q; cov = 0.; }
    else if (v == 0.) { p = landed; c = colAt(p); cov = cover(p); }
  }
  // the frame's sky right at the mountain is the jpeg's ringing round the hard edge matte.py left
  // there, the mountain's colours bled a pixel or two into it: the sky a little further out is clean,
  // and the edge's softness is drawn here, from the mountain's coverage
  if (v == 0.) {
    vec2 away = vec2(0);
    // two or three pixels wide: within one only, the rest drew a faint line along the ridge, where the
    // move has opened sky and the gap's edge meets it
    float near = 1.;
    for (int k = 0; k < 8; k++) {
      vec2 d = vec2(cos(float(k) * .7854), sin(float(k) * .7854));
      if (disp(p + d * px) > 0.) away -= d;
      else if (disp(p + d * 2.5 * px) > 0.) { away -= d * .5; near = 0.; }
    }
    if (dot(away, away) > 0.) {
      vec2 o = p + normalize(away) * (near > 0. ? 1.5 : 2.5) * px;
      if (disp(o) == 0.) c = colAt(o);
    }
  }
  // the mountain's edge pixels hold its own colour and how much of the pixel it covers (matte.py): the
  // rest is the sky that is behind it now, the frame's sky at this screen point, which the moves leave
  // where it is; where the mountain stands over it in the frame too, the sky round it
  if (cov > 0. && cov < 1.) {
    vec3 bs = vec3(0); float nb = 0.;
    if (disp(q) == 0.) { bs = colAt(q); nb = 1.; }
    else for (int k = 0; k < 8; k++) {
      vec2 t = q + vec2(cos(float(k) * .7854), sin(float(k) * .7854)) * 2. * px;
      if (disp(t) == 0.) { bs += colAt(t); nb += 1.; }
    }
    if (nb > 0.) c = mix(bs / nb, c, cov);
  }
  // where the sky behind this pixel is: an edge pixel's mountain point has moved with the mountain,
  // the sky behind it has not
  vec2 ps = v == 0. ? p : q;
  // the sky high above the mountains: what mist and snowflakes are lit by
  vec3 sky = colAt(vec2(0., .35 * src.y));
  bool water = wet(p);
  // where the water's mirror shows this pixel, rippled when the water moves
  vec2 mir = p;
  if (life > 0.) {
    vec3 c0 = colAt(p);
    // open sky: no land within a few pixels. A ridge's edge blends sky and rock, and must stay still
    bool open = v == 0.;
    for (int k = 0; k < 6 && open; k++) {
      float ak = float(k) * 1.0472;
      if (disp(p + vec2(cos(ak), sin(ak)) * 4. * px) > 0.) open = false;
    }
    if (water) {
      // ripples shake the reflection
      vec4 rp = ripple(p);
      // a ripple never reaches over the shore: toward it, the shift shrinks
      vec2 r = p + rp.xy;
      if (!wet(r)) r = p + rp.xy * .5;
      if (!wet(r)) r = p;
      mir = r;
      // the unseen wavelets stretch the mirror up and down, as rough water does: each pixel takes the
      // reflection over a tall streak, a little to the sides too, at taps jittered from pixel to
      // pixel so a long streak is a smear and not a stack of copies. A bright light breaks up into
      // glints along its streak, each wavelet catching it for a moment
      vec3 m = colAt(r) * 2.; float mw = 2.;
      float j = hash(floor(p / px) + 3.7), gl = 0.;
      for (int k = 0; k < 6; k++) {
        float o = (float(k) + j) / 6. - .5;
        vec2 t = r + vec2(o * .3, o * 2.) * rp.w;
        if (wet(t)) { vec3 ct = colAt(t); m += ct; mw += 1.; gl = max(gl, dot(ct, vec3(.3, .5, .2))); }
      }
      vec3 mm = m / mw;
      float glint = step(.93, hash(floor(p / px) + floor(time * 6.) * 7.1)) * smoothstep(1.5 * px, 6. * px, rp.w);
      mm += max(gl - dot(mm, vec3(.3, .5, .2)) - .08, 0.) * glint * 2.5 * vec3(1., .95, .85);
      c += (mm * mix(1., rp.z, .85) - c0) * life;
    }
    // stars twinkle fast in a dark open sky, lit windows breathe slowly: a point brighter than its
    // neighbours. A gap of daylight between dark branches is no star, nor is a sunlit rock
    vec3 nb = (colAt(p + vec2(2. * px, 0)) + colAt(p - vec2(2. * px, 0)) + colAt(p + vec2(0, 2. * px)) + colAt(p - vec2(0, 2. * px))) * .25;
    bool star = open && dot(nb, LUM) < .12;
    bool lamp = v > 0. && c0.r > c0.b * 1.4 && dot(nb, LUM) < .25;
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
      vec2 cell = floor(p / (1.5 * px));
      float h = hash(cell * 1.37 + .5), h2 = hash(cell + 17.1);
      if (h > .982) {
        float ang = dot(T.xy, vec2(2.1, 1.7)) + T.z * .25 + yaw * .7 + time * .2;
        c += pow(max(sin(h2 * 80. + ang * (3. + h2 * 4.)), 0.), 40.) * 1.3 * l0 * life;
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
        c = mix(c, mc, d);
      }
    }
  }
  // the weather. The deck of clouds: where this pixel's ray meets its base, its plan, baked from the
  // same camera, holds the deck as the frame would show it there, and how much
  // it hides behind it. The wind drifts it across, whole turns of its pattern an hour, so the hour's
  // turn of the clock is seamless. The lake mirrors it
  float cl = weather.x, fg = weather.y, lsk = dot(sky, LUM), veil = 0.;
  if (cl > 0.) {
    float over = smoothstep(.5, 1., cl);
    // overcast: no sun on the ground, the colours and the shadows go flat; lit windows stay warm
    if (v > 0. || water) {
      float l = dot(c, LUM);
      vec3 dull = mix(vec3(l), c, .45) * .8 + lsk * .14;
      c = mix(c, dull, over * .75 * (lsk > .1 ? 1. : .3));
    }
    // an edge pixel, part sky, is clouded in part; the lake, where it mirrors the sky
    float sk = water ? (disp(p) == 0. ? 1. : 0.) : 1. - cov;
    if (sk > 0.) {
      // the ray, tilted with the camera: right, up and ahead, level
      vec3 d = normalize(vec3(ps.x, water ? 2. * horizon * src.y - ps.y : ps.y, f));
      float cp = cos(deck.x), sp = sin(deck.x);
      vec3 w = vec3(d.x, d.y * cp + d.z * sp, d.z * cp - d.y * sp);
      // how far it goes to the base, the earth curving away below: a t^2 + w.y t = deck height
      float a = (w.x * w.x + w.z * w.z) / 1.272e7;
      float t = 2. * deck.y / (w.y + sqrt(w.y * w.y + 4. * a * deck.y));
      float turns = 1. + floor(weather.z * 3. + .5);
      vec2 uv = vec2(w.x * t / deckQ.z + .5 - fract(time * turns / 3600.), 1. - (deck.y / max(w.z * t, 1.) - deckQ.x) / (deckQ.y - deckQ.x));
      // far off, a pixel spans many texels across. The plan's top half is the deck's colour times its
      // opacity (so the two blur alike far off), the bottom half the opacity
      float lod = log2(max(t / f * float(textureSize(cld, 0).x) / deckQ.z, 1.));
      float vy = clamp(uv.y, .002, .998) * .5;
      vec3 cc = mix(textureLod(cld, vec2(uv.x, vy), lod).rgb, textureLod(cldn, vec2(uv.x, vy), lod).rgb, fade);
      float al = mix(textureLod(cld, vec2(uv.x, vy + .5), lod).r, textureLod(cldn, vec2(uv.x, vy + .5), lod).r, fade);
      // where the deck is all but clear its colour is the jpeg's noise over next to nothing: the overcast
      // sheet, which shows there too, would light it up into sparks
      cc = mix(vec3(lsk), min(cc / max(al, .04), vec3(1.)), smoothstep(.02, .08, al));
      al *= smoothstep(1., .97, uv.y);
      // the deck is baked with a few clouds (.5); with fewer the thin ones go and the thick ones shrink
      float kc = min(cl / .5, 1.), a2 = clamp((al - 1. + kc) / kc, 0., 1.);
      // the overcast sheet: grey of the sky's own brightness, its undulating base darker
      vec3 c0 = colAt(p);
      // its undulations from the plan blurred: the deck's sharp clouds would print their outlines on it
      float ab = mix(textureLod(cld, vec2(uv.x, vy + .5), lod + 3.).r, textureLod(cldn, vec2(uv.x, vy + .5), lod + 3.).r, fade);
      // The deck's clouds show on it as much as they are there: a cloud's thin rim, whose colour is the
      // jpeg's noise divided up, would be a bright outline round it
      // An overcast's base is near even, the more so as it snows: the plan's blotches, blurred, laid a
      // pattern of soft grey patches over the whole sky
      vec3 sheet = vec3(mix(lsk, dot(c0, LUM), .5)) * vec3(.96, .98, 1.02) * (1.03 - .12 * (1. - snow) * ab);
      cc = mix(cc, sheet, over * (1. - a2 * .2 * (1. - over)));
      a2 = max(a2, over * (.85 + .15 * ab));
      c = mix(c, cc, a2 * sk * (water ? .85 : .95));
      veil = a2 * sk;
    }
  }
  if (fg > 0.) {
    // fog: the farther, the more is lost in it, as light in air; the sky goes white with it
    vec3 fc = mix(sky, vec3(lsk), .75) * 1.15 + .015;
    float range = 600. * pow(40., 1. - fg);
    float k = v > 0. ? (1. - exp(-10. / v / range)) * min(fg * 3., 1.) : smoothstep(0., .7, fg) * .95;
    c = mix(c, fc, k);
    veil = max(veil, k * (1. - cov));
  }
  // the clock on the home screen, in the sky behind the mountains: the summit stands in front of
  // its digits and the lake mirrors them; it turns with the pages half as far as the sky, so the
  // summit slides across it. Its ink is the sky's own colour, lightened; at night it glows a little.
  // A cloud or fog in front only dims it: the ink goes white, with no shade behind (any read as an
  // outline round the digits). Drawn over the fog: a clock lost in it would be no clock
  if (clkOn > 0.) {
    vec2 drift = vec2(yaw * f * .008727, 0.);
    float ls = dot(sky, LUM);
    vec3 ink = ls < .5 ? sky * .25 + .75 : sky * .35 + .62;
    float sk = 1. - cov;
    if (sk > 0.) {
      float a = clkAt(ps + drift, 0.), b = clkAt(ps + drift, 4.), g = b * (1. - smoothstep(.1, .4, ls));
      vec3 lit = mix(ink, vec3(1.), veil);
      c = mix(c, lit, a * (ls < .5 ? .92 : .85) * sk * clkOn) + lit * g * .25 * sk * clkOn;
    }
    if (water) {
      vec2 m = vec2(mir.x, 2. * horizon * src.y - mir.y);
      if (disp(m) == 0.) c = mix(c, mix(ink, vec3(1.), veil) * .8, clkAt(m + drift, 0.) * .55 * (1. - .3 * veil) * clkOn);
    }
  }
  // falling snow, in sheets 4, 10, 25 and 70 m off: a flake hides behind anything nearer, the near
  // ones are bigger, smear along their path in a frame's time and are blurred by the lens as the
  // ground is. Flakes differ: small grains, and loose clumps of a few lumps
  // that tumble as they fall. The wind carries them aslant, harder in gusts that sweep through the
  // sheets one after another, and the fall comes in curtains, thicker and thinner. Nearer than the
  // lens can focus, a metre or two off, a few pass as large soft discs
  if (snow > 0.) {
    float l0 = clamp(dot(sky, LUM) * 1.3 + .1, .12, 1.);
    // and lit by what is around it: at night the windows and lamps light the flakes, and warm
    vec3 amb = textureLod(col, clamp(uvOf(q), vec2(0), vec2(1)), 5.).rgb;
    float la = min(dot(amb, LUM) * 5., 1.);
    // a flake seen against the bright sky it falls from is grey, against the ground white
    vec3 flake = vec3(.8, .82, .86) * max(l0, la) * mix(vec3(1), amb / max(dot(amb, LUM), 1e-3), .4 * smoothstep(0., .15, la - l0));
    float wind = weather.z;
    for (int i = 0; i < 5; i++) {
      float vl = i == 0 ? 2.5 : i == 1 ? 1. : i == 2 ? .4 : i == 3 ? .14 : 6.;
      if (v > vl) continue;
      // the camera's own moves (its breathing, the pages, the step in on unlock) are a scene's metres:
      // taken at a sheet a metre or four off they would fling the flakes up and back. They shift every
      // sheet as they would one 25 m off, so the fall alone is what moves a flake
      vec2 at = q * (1. - min(T.z * .04, .7)) + f * T.xy * .04;
      bool bokeh = i == 4;
      float cs = (bokeh ? 260. : 14. + 26. * vl) * px;
      // metres a second: a flake falls about 1 m/s, the wind carries it across, in gusts; on screen
      // that is f v / 10. A gust reaches the far sheets a little later. The sideways path is the
      // gusts' integral, so a flake never jumps as the wind changes
      // seen at the phone's 30 frames a second, a sheet a few metres off falling at its true pace jumps
      // tens of pixels a frame: the eye loses the flakes, they seem to blink and fly every way. The
      // near sheets fall no faster on screen than one 12 m off; the out-of-focus discs drift slowly
      float sp = f * (bokeh ? .05 : min(vl, .8)) / 10., tg = time - float(i) * .8;
      float drift = .15 + 1.4 * wind, gust = .45 * drift;
      float across = drift * tg + gust * (-cos(.31 * tg) / .31 - .5 * cos(.83 * tg + 1.) / .83);
      float side = drift + gust * (sin(.31 * tg) + .5 * sin(.83 * tg + 1.));
      vec2 g = (at - vec2(across, -tg) * sp) / cs + float(i) * 17.3;
      vec2 id = floor(g), fr = fract(g) - .5;
      float h = hash(id), h2 = hash(id + 31.7), h3 = hash(id + 57.1);
      // curtains of snow, falling and drifting with the flakes: a flake is in the thick of one or not
      // for all its way, never lit or put out as it falls through an edge
      float curtain = .55 + .9 * noise(id * cs / (500. * px) + float(i) * 3.1);
      if (h > (bokeh ? .18 : .62) * snow * curtain) continue;
      // each flake sways on its own beat
      float ph = time * (.8 + h3) + h * 20.;
      vec2 ctr = (vec2(h2, fract(h2 * 13.7)) - .5) * .5 + vec2(sin(ph) * .12, sin(ph * .7) * .04);
      vec2 vel = vec2(side + cos(ph) * .12 * (.8 + h3) * cs / sp, -1.) * sp;
      vec2 l = (fr - ctr) * cs;
      // the smear: the frame's whole 1/30 s of the path, so each frame's streak meets the next one's
      float len = bokeh ? 0. : length(vel) / 30.; vec2 dir = normalize(vel);
      l -= dir * clamp(dot(l, dir), -len * .5, len * .5);
      float r = (.5 + 1.1 * vl) * px * (.6 + .8 * h2);
      float a;
      if (bokeh) {
        // out of focus: a faint disc a little brighter at its rim, as a lens draws one
        float rb = (10. + 14. * h2) * px, d = length(l);
        a = (1. - smoothstep(rb - 1.5 * px, rb + 1.5 * px, d)) * (.6 + .4 * smoothstep(rb * .4, rb, d)) * .22;
      } else if (h3 < .55 || r < 1.5 * px) {
        a = 1. - smoothstep(r * .45, r + px, length(l));
      } else {
        // a clump: lumps of different sizes round the middle, turning
        float rot = time * (h3 - .75) * 3. + h * 6.28;
        a = 0.;
        for (int k = 0; k < 4; k++) {
          float ak = rot + float(k) * 1.9 + h2 * 3.;
          vec2 o = vec2(cos(ak), sin(ak) * .7) * r * (.35 + .45 * fract(h * float(k + 3) * 7.1));
          float rk = r * (.45 + .35 * fract(h2 * float(k + 5) * 3.3));
          a = max(a, 1. - smoothstep(rk * .4, rk + px, length(l - o)));
        }
        // a lacy edge, not a disc
        vec2 lr = mat2(.8, -.6, .6, .8) * l;
        a *= .72 + .28 * noise(lr / (1.6 * px) + h * 50.);
      }
      // the smear spreads a flake's light, it does not add to it
      if (!bokeh) a *= min(1., r / (r + len * .5) * 1.6);
      c = mix(c, flake * (.8 + .35 * h2), a * (.55 + .4 * h) * snow);
    }
  }
  // a soft glow around the brightest light
  if (bloom > 0.) {
    vec3 bl = vec3(0);
    for (int i = 0; i < 12; i++) {
      float a = float(i) * 2.39996, r = (4. + 22. * sqrt(float(i) / 12.)) * px;
      // from the half size picture: four times fewer bytes to fetch for a glow that is soft anyway, and
      // from this frame alone while the next fades in
      vec2 uv = clamp(uvOf(p + vec2(cos(a), sin(a)) * r), vec2(0), vec2(1));
      bl += max(textureLod(col, uv, 1.).rgb - .82, 0.) * (1. - r / (30. * px));
    }
    c += bloom * bl / 12. * 6. * vec3(1., .86, .72);
  }
  if (grade > 0) c = graded(c);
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
	}
}
