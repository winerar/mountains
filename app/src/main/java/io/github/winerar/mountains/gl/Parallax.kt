package io.github.winerar.mountains.gl

import android.graphics.Bitmap
import android.opengl.GLES30
import android.opengl.GLUtils
import io.github.winerar.mountains.motion.Shot
import io.github.winerar.mountains.scene.Mist
import io.github.winerar.mountains.scene.Time
import java.nio.ByteBuffer
import java.nio.ByteOrder
import kotlin.math.tan

/**
 * Draws a baked frame from a camera a few metres off the one it was baked from, using the
 * frame's depth map: near things move more than far ones. Also the lens: depth of field
 * around a focus, a glow round the brightest light, a dim screen-off look, a vignette and
 * grain. And some life: ripples on still water, drifting clouds and valley mist, glittering
 * snow, twinkling stars and lights, falling snow. The weather: clouds, the flat light under
 * them, fog. And a colour look over it all. One full-screen triangle pair and one fragment
 * shader. Two layers of frames: the home view and the lock screen's own, drawn one over the
 * other while unlocking cross-fades them. Use it on the GL thread.
 */
class Parallax {
	private class Layer {
		val tex = IntArray(3)       // colour, the next colour while fading, depth
		var w = 1
		var h = 1
		var hasNext = false
	}

	/**
	 * How a layer is laid on the screen. The frame point [pinX], [pinY] (its summit) shows at the
	 * screen point [atX], [atY], both as shares of the frame's height from the centre, y up, and
	 * the frame is magnified [zoom] times about it; [alpha] is how much of it covers what is below.
	 * [vfov] is the frame's vertical field of view, [focus] the disparity the lens is focused on;
	 * [horizon], [eye] and [mist] are the view's, as [io.github.winerar.mountains.scene.Place] has them.
	 */
	class Framing(
		val vfov: Float, val focus: Float, val zoom: Float,
		val pinX: Float, val pinY: Float, val atX: Float, val atY: Float, val alpha: Float,
		val horizon: Float, val eye: Float, val mist: Mist,
	)

	private var program = 0
	private val layers = arrayOf(Layer(), Layer())
	private val quad: ByteBuffer = ByteBuffer.allocateDirect(8 * 4).order(ByteOrder.nativeOrder()).apply {
		asFloatBuffer().put(floatArrayOf(-1f, -1f, 1f, -1f, -1f, 1f, 1f, 1f))
	}
	private val u = HashMap<String, Int>()

	fun start() {
		program = link(VERTEX, FRAGMENT)
		for (l in layers) GLES30.glGenTextures(3, l.tex, 0)
		for (name in listOf("col", "nxt", "dep", "src", "view", "f", "yaw", "zoom", "pin", "alpha", "aperture", "focus", "vign", "grain", "seed", "awake", "bloom", "T", "fade", "px", "time", "life", "snow", "horizon", "eye", "mist", "weather", "grade")) {
			u[name] = GLES30.glGetUniformLocation(program, name)
		}
	}

	/** Shows [color] with [depth] in [layer] (0 home, 1 lock); both are recycled by the caller. */
	fun frame(layer: Int, color: Bitmap, depth: Bitmap) {
		val l = layers[layer]
		l.w = color.width
		l.h = color.height
		upload(l.tex[0], color, GLES30.GL_LINEAR)
		upload(l.tex[2], depth, GLES30.GL_NEAREST)
		mipmaps(l.tex[0])
		l.hasNext = false
	}

	/** Loads the frame to fade to, from the same camera; [fade] in [draw] blends to it. */
	fun next(layer: Int, color: Bitmap) {
		val l = layers[layer]
		upload(l.tex[1], color, GLES30.GL_LINEAR)
		mipmaps(l.tex[1])
		l.hasNext = true
	}

	/** The faded-to frames become the frames. */
	fun settle() {
		for (l in layers) {
			if (!l.hasNext) continue
			val t = l.tex[0]; l.tex[0] = l.tex[1]; l.tex[1] = t
			l.hasNext = false
		}
	}

	/** Clears the screen before the layers are drawn over it. */
	fun clear(width: Int, height: Int) {
		GLES30.glViewport(0, 0, width, height)
		GLES30.glDisable(GLES30.GL_BLEND)
		GLES30.glClearColor(0f, 0f, 0f, 1f)
		GLES30.glClear(GLES30.GL_COLOR_BUFFER_BIT)
	}

	/** Draws [layer] laid as [framing]; [seconds] runs the water, mist and snow, and may turn over now and then. */
	fun draw(width: Int, height: Int, layer: Int, framing: Framing, shot: Shot, fade: Float, seed: Float, time: Time, seconds: Float) {
		val l = layers[layer]
		val srcH = l.h
		GLES30.glViewport(0, 0, width, height)
		GLES30.glUseProgram(program)
		if (framing.alpha < 1f) {
			GLES30.glEnable(GLES30.GL_BLEND)
			GLES30.glBlendFunc(GLES30.GL_SRC_ALPHA, GLES30.GL_ONE_MINUS_SRC_ALPHA)
		} else GLES30.glDisable(GLES30.GL_BLEND)
		bind(0, l.tex[0], "col"); bind(1, if (l.hasNext) l.tex[1] else l.tex[0], "nxt"); bind(2, l.tex[2], "dep")
		val focal = (srcH / 2f) / tan(Math.toRadians(framing.vfov / 2.0).toFloat())
		GLES30.glUniform2f(u.getValue("src"), l.w.toFloat(), srcH.toFloat())
		// the screen shows the frame's whole height; its width is the screen's share of it
		GLES30.glUniform2f(u.getValue("view"), srcH * width.toFloat() / height, srcH.toFloat())
		GLES30.glUniform1f(u.getValue("f"), focal)
		GLES30.glUniform1f(u.getValue("px"), srcH / 900f)
		// a little over the full frame: the camera's moves never bring its edge in
		GLES30.glUniform1f(u.getValue("zoom"), 1.04f * framing.zoom)
		GLES30.glUniform4f(u.getValue("pin"), framing.pinX * srcH, framing.pinY * srcH, framing.atX * srcH, framing.atY * srcH)
		GLES30.glUniform1f(u.getValue("alpha"), framing.alpha)
		GLES30.glUniform3f(u.getValue("T"), shot.tx, shot.ty, shot.tz)
		GLES30.glUniform1f(u.getValue("yaw"), shot.yaw)
		GLES30.glUniform1f(u.getValue("aperture"), shot.aperture)
		GLES30.glUniform1f(u.getValue("focus"), framing.focus)
		GLES30.glUniform1f(u.getValue("awake"), shot.awake)
		GLES30.glUniform1f(u.getValue("bloom"), shot.bloom)
		GLES30.glUniform1f(u.getValue("vign"), 0.25f)
		GLES30.glUniform1f(u.getValue("grain"), 0.02f)
		GLES30.glUniform1f(u.getValue("seed"), seed)
		GLES30.glUniform1f(u.getValue("fade"), if (l.hasNext) fade else 0f)
		GLES30.glUniform1f(u.getValue("time"), seconds)
		GLES30.glUniform1f(u.getValue("life"), shot.life)
		GLES30.glUniform1f(u.getValue("snow"), shot.snow)
		GLES30.glUniform3f(u.getValue("weather"), shot.sky.clouds, shot.sky.fog, shot.sky.wind)
		GLES30.glUniform1i(u.getValue("grade"), shot.grade)
		GLES30.glUniform1f(u.getValue("horizon"), framing.horizon)
		GLES30.glUniform1f(u.getValue("eye"), framing.eye)
		// mist is thickest at dawn and dusk, thinnest in the midday sun
		val thick = when (time) { Time.Day -> 0.55f; Time.Sunrise, Time.Evening -> 1f; Time.Twilight -> 0.85f; Time.Night -> 0.7f }
		val m = framing.mist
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
uniform vec4 pin;    // the frame point that shows at a screen point, both in frame pixels
uniform float alpha;
uniform float f, yaw, zoom, aperture, focus, vign, grain, seed, awake, bloom, fade, px;
uniform float time, life, snow, horizon, eye;
uniform vec4 mist;
uniform vec3 T, weather;   // clouds, fog, wind
uniform int grade;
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
// the distance the lens sees: still water holds what its mirror shows, but the lens blurs it by
// how far its surface is, eye metres below and dy pixels under the horizon
float lensV(vec2 q) {
  vec3 d = depAt(q);
  if (d.b > .5 && eye > 0.) return 10. * max(horizon * src.y - q.y, 0.) / (f * eye);
  return (d.r * 255. * 256. + d.g * 255.) / 65535.;
}
// sky with no land within a couple of pixels: an edge pixel there is half rock
bool clear(vec2 q, float r) {
  return disp(q) == 0. && disp(q + vec2(r, 0)) == 0. && disp(q - vec2(r, 0)) == 0. && disp(q + vec2(0, r)) == 0. && disp(q - vec2(0, r)) == 0.;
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
// puffs: folded noise, round on top and creased between, as a cloud's cauliflower edge
float billow(vec2 x) {
  float s = 0., a = .5;
  for (int i = 0; i < 5; i++) { s += a * abs(2. * noise(x) - 1.); x = x * 2.07 + vec2(4.1, 2.3); a *= .5; }
  return s;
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
  vec2 q = pin.xy + (sp * view * .5 - pin.zw) / zoom - vec2(yaw * f * .01745, 0.);
  // the frame pixel that lands here: p' = (p - f T.xy v/10) / (1 - Tz v/10), a few steps to solve
  vec2 p = q; float v = 0.;
  // ground nearer than about 170 m moves as if it were there: the step in would walk through it
  for (int i = 0; i < 5; i++) { v = moveDisp(p); float vc = min(v, .06); p = q * (1. - T.z * vc / 10.) + f * T.xy * vc / 10.; }
  vec3 c = colAt(p);
  // depth of field: the blur circle grows with the distance from the focus, in disparity, as a lens does
  float ap = aperture * px, cmax = 9. * px, coc0 = 0.;
  if (ap > .5) {
    float vd = lensV(p);
    coc0 = min(ap * abs(vd - focus), cmax);
    vec3 acc = c; float wsum = 1.;
    for (int i = 1; i < 24; i++) {
      float r = sqrt(float(i) / 24.) * cmax; float a = float(i) * 2.39996;
      vec2 s = p + vec2(cos(a), sin(a)) * r;
      float vi = lensV(s); float ci = min(ap * abs(vi - focus), cmax);
      // a tap counts if its own blur reaches here; a sharp thing behind is not smeared over a blurred front
      float w = smoothstep(r - px, r, ci) * (vi + .002 < vd ? smoothstep(r - px, r, coc0) : 1.);
      acc += colAt(s) * w; wsum += w;
    }
    c = acc / wsum;
  }
  // the sky high above the mountains: what mist and snowflakes are lit by
  vec3 sky = colAt(vec2(0., .35 * src.y));
  bool water = wet(p);
  if (life > 0.) {
    // the live parts are sharp: where the lens blurs, they fade
    float sharp = life / (1. + coc0 / px);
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
      c += (mm * mix(1., rp.z, .85) - c0) * sharp;
    } else if (open) {
      // clouds drift with the wind: two phases of a flow, each fading in as the other resets
      vec2 fl = (vec2(1., 0.) + (vec2(noise(p / (150. * px) + 3.1), noise(p / (150. * px) + 7.7)) - .5) * .8) * 26. * px;
      float ph = fract(time / 30.), ph2 = fract(ph + .5);
      vec2 a = p - fl * ph, b = p - fl * ph2;
      vec3 ca = clear(a, 3. * px) ? colAt(a) : c0, cb = clear(b, 3. * px) ? colAt(b) : c0;
      c += (mix(ca, cb, abs(1. - 2. * ph)) - c0) * life;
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
      c += (c0 - nb) * tw * spike * sharp;
    }
    // snow nearby glitters: a crystal flashes when the sun, it and the eye line up, so as the camera moves
    float l0 = dot(c0, LUM);
    if (!water && v > .004 && l0 > .55) {
      vec2 cell = floor(p / (1.5 * px));
      float h = hash(cell * 1.37 + .5), h2 = hash(cell + 17.1);
      if (h > .982) {
        float ang = dot(T.xy, vec2(2.1, 1.7)) + T.z * .25 + yaw * .7 + time * .2;
        c += pow(max(sin(h2 * 80. + ang * (3. + h2 * 4.)), 0.), 40.) * 1.3 * l0 * sharp;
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
  // the weather. Clouds lie on a plane high over the land, so they crowd toward the horizon; the
  // lake mirrors them. They are lit like the sky around them: grey by day, rose at sunset
  float cl = weather.x, fg = weather.y, lsk = dot(sky, LUM);
  if (cl > 0.) {
    float over = smoothstep(.5, 1., cl);
    // overcast: no sun on the ground, the colours and the shadows go flat; lit windows stay warm
    if (v > 0. || water) {
      float l = dot(c, LUM);
      vec3 dull = mix(vec3(l), c, .45) * .8 + lsk * .14;
      c = mix(c, dull, over * .75 * (lsk > .1 ? 1. : .3));
    }
    // how much of this pixel is sky: a ridge's edge pixel is part sky, and is clouded in part
    float sk = 0.;
    for (int k = 0; k < 4; k++) {
      float ak = float(k) * 1.5708;
      sk += disp(p + vec2(cos(ak), sin(ak)) * 1.5 * px) == 0. ? .25 : 0.;
    }
    if (v == 0.) sk = max(sk, .5);
    if (sk > 0.) {
      float ys = (water ? 2. * horizon * src.y - p.y : p.y) - horizon * src.y;
      // a layer some 1.6 km up: a ray from the eye meets it the further off the lower it runs, so the
      // clouds shrink and crowd toward the horizon as real ones do
      float e = max(ys, 0.) / f + .012, dist = 1.6 / e;
      // the depth squeezed less than a flat sheet's: clouds have height, and a billow seen from below is round
      vec2 w = vec2(p.x / f * dist, dist * .45) * .4 + vec2(1., .15) * time * (.004 + .04 * weather.z);
      // billows: the shape warped by a broad flow, then eaten at its edges by finer ones
      w += .45 * vec2(fbm(w * .45 + vec2(time * .002, 0.)), fbm(w * .45 + vec2(5.2, 1.3))) - .2;
      float base = fbm(w), d = base + .32 * (billow(w * 3.1 + vec2(time * .006, 3.)) - .45);
      float thr = mix(.7, .3, cl);
      float a = 1. - exp(-max(d - thr, 0.) * mix(26., 40., cl));
      // the light comes from the brighter side of the sky over the horizon, low and warm at dawn and
      // dusk; the side of a billow toward it is lit, the far side and a thick cloud's base in shade
      float hy = horizon * src.y + .05 * src.y;
      vec3 hl = colAt(vec2(-.4 * src.x, hy)), hr = colAt(vec2(.4 * src.x, hy));
      float ll = dot(hl, LUM), lr = dot(hr, LUM);
      vec3 sunC = lr > ll ? hr : hl;
      float ls = max(ll, lr);
      // sunlight: near white by day, the glow's own colour when the sun is low
      vec3 sunL = mix(vec3(1.), sunC / max(ls, .01), .6) * min(ls * 1.8, 1.15);
      float side = (lr - ll) / (lr + ll + .01);
      float lit = clamp(.55 + (base - fbm(w + normalize(vec2(side, .6)) * .22)) * 5., 0., 1.);
      float thick = smoothstep(thr, thr + .35, d);
      vec3 c0 = colAt(p);
      float l0 = dot(c0, LUM);
      vec3 amb = mix(vec3(l0), c0, .7) * .9 + lsk * .05;
      vec3 cc = amb * mix(1.05, .55, thick) + sunL * lit * mix(.8, .35, thick) * (1. - .5 * over);
      // the overcast sheet: grey of the sky's own brightness, its undulating base darker
      cc = mix(cc, vec3(mix(lsk, l0, .5)) * vec3(.96, .98, 1.02) * (1.15 - .45 * thick), over * .8);
      // far off, the air between pales them into the sky
      cc = mix(c0, cc, .35 + .65 * exp(-dist / 60.));
      c = mix(c, cc, a * sk * (water ? .85 : .95));
    }
  }
  if (fg > 0.) {
    // fog: the farther, the more is lost in it, as light in air; the sky goes white with it
    vec3 fc = mix(sky, vec3(lsk), .75) * 1.15 + .015;
    float range = 600. * pow(40., 1. - fg);
    float k = v > 0. ? (1. - exp(-10. / v / range)) * min(fg * 3., 1.) : smoothstep(0., .7, fg) * .95;
    c = mix(c, fc, k);
  }
  // falling snow, in four sheets 4, 10, 25 and 70 m off: a flake hides behind anything nearer, the
  // near ones fall faster across the screen, smear a little along their path in a frame's time and
  // are blurred by the lens as the ground is. Flakes differ: small grains, and loose clumps of a few
  // lumps that tumble as they fall
  if (snow > 0.) {
    float l0 = clamp(dot(sky, LUM) * 1.3 + .1, .12, 1.);
    // and lit by what is around it: at night the windows and lamps light the flakes, and warm
    vec3 amb = textureLod(col, clamp(uvOf(q), vec2(0), vec2(1)), 5.).rgb;
    float la = min(dot(amb, LUM) * 5., 1.);
    vec3 flake = vec3(.88, .9, .94) * max(l0, la) * mix(vec3(1), amb / max(dot(amb, LUM), 1e-3), .4 * smoothstep(0., .15, la - l0));
    for (int i = 0; i < 4; i++) {
      float vl = i == 0 ? 2.5 : i == 1 ? 1. : i == 2 ? .4 : .14;
      if (v > vl) continue;
      vec2 at = q * (1. - min(T.z * vl / 10., .7)) + f * T.xy * vl / 10.;
      float cs = (14. + 26. * vl) * px;
      // metres a second: a flake falls about 1 m/s and drifts with the wind; on screen that is f v / 10
      float sp = f * vl / 10.;
      vec2 g = (at - vec2(.25, -1.) * sp * time) / cs + float(i) * 17.3;
      vec2 id = floor(g), fr = fract(g) - .5;
      float h = hash(id), h2 = hash(id + 31.7), h3 = hash(id + 57.1);
      if (h > .62 * snow) continue;
      // each flake sways on its own beat
      float ph = time * (.8 + h3) + h * 20.;
      vec2 ctr = (vec2(h2, fract(h2 * 13.7)) - .5) * .5 + vec2(sin(ph) * .12, sin(ph * .7) * .04);
      vec2 vel = vec2(.25 + cos(ph) * .12 * (.8 + h3) * cs / sp, -1.) * sp;
      vec2 l = (fr - ctr) * cs;
      // the smear: the frame's 1/30 s of the path, a little less, as a shutter would
      float len = length(vel) / 30. * .3; vec2 dir = normalize(vel);
      l -= dir * clamp(dot(l, dir), -len * .5, len * .5);
      float r = (.5 + 1.1 * vl) * px * (.6 + .8 * h2);
      float rr = r + (ap > .5 ? min(ap * abs(vl - focus), cmax) * .35 : 0.);
      float a;
      if (h3 < .55 || r < 1.5 * px) {
        a = 1. - smoothstep(rr * .45, rr + px, length(l));
      } else {
        // a clump: lumps of different sizes round the middle, turning
        float rot = time * (h3 - .75) * 3. + h * 6.28;
        a = 0.;
        for (int k = 0; k < 4; k++) {
          float ak = rot + float(k) * 1.9 + h2 * 3.;
          vec2 o = vec2(cos(ak), sin(ak) * .7) * r * (.35 + .45 * fract(h * float(k + 3) * 7.1));
          float rk = rr * (.45 + .35 * fract(h2 * float(k + 5) * 3.3));
          a = max(a, 1. - smoothstep(rk * .4, rk + px, length(l - o)));
        }
        // a lacy edge, not a disc
        vec2 lr = mat2(.8, -.6, .6, .8) * l;
        a *= .72 + .28 * noise(lr / (1.6 * px) + h * 50.);
      }
      // the lens and the smear spread a flake's light, they do not add to it
      a *= min(1., r * r / (rr * (rr + len * .5)) * 1.6);
      c = mix(c, flake * (.8 + .35 * h2), a * (.55 + .4 * h) * snow);
    }
  }
  // a soft glow around the brightest light
  if (bloom > 0.) {
    vec3 bl = vec3(0);
    for (int i = 0; i < 12; i++) {
      float a = float(i) * 2.39996, r = (4. + 22. * sqrt(float(i) / 12.)) * px;
      bl += max(colAt(p + vec2(cos(a), sin(a)) * r) - .82, 0.) * (1. - r / (30. * px));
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
  // a layer laid over another: its frame's edge, shrunk into the screen while unlocking, fades out
  vec2 room = src * .5 - abs(p);
  o = vec4(c, alpha * smoothstep(0., 120. * px, min(room.x, room.y)));
}
"""
	}
}
