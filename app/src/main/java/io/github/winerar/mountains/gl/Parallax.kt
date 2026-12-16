package io.github.winerar.mountains.gl

import android.graphics.Bitmap
import android.opengl.GLES30
import android.opengl.GLUtils
import io.github.winerar.mountains.motion.Shot
import io.github.winerar.mountains.scene.Place
import io.github.winerar.mountains.scene.Time
import io.github.winerar.mountains.scene.VFOV_DEGREES
import java.nio.ByteBuffer
import java.nio.ByteOrder
import kotlin.math.tan

/**
 * Draws a baked frame from a camera a few metres off the one it was baked from, using the
 * frame's depth map: near things move more than far ones. Also the lens: depth of field
 * around a focus, a glow round the brightest light, a dim screen-off look, a vignette and
 * grain. And some life: ripples on still water, drifting clouds and valley mist, glittering
 * snow, twinkling stars and lights, falling snow. One full-screen triangle pair and one
 * fragment shader. Use it on the GL thread.
 */
class Parallax {
	private var program = 0
	private val tex = IntArray(3)       // colour, the next colour while fading, depth
	private var srcW = 1
	private var srcH = 1
	private var hasNext = false
	private val quad: ByteBuffer = ByteBuffer.allocateDirect(8 * 4).order(ByteOrder.nativeOrder()).apply {
		asFloatBuffer().put(floatArrayOf(-1f, -1f, 1f, -1f, -1f, 1f, 1f, 1f))
	}
	private val u = HashMap<String, Int>()

	fun start() {
		program = link(VERTEX, FRAGMENT)
		GLES30.glGenTextures(3, tex, 0)
		for (name in listOf("col", "nxt", "dep", "src", "view", "f", "yaw", "zoom", "aperture", "focus", "vign", "grain", "seed", "awake", "bloom", "T", "fade", "px", "time", "life", "snow", "horizon", "mist")) {
			u[name] = GLES30.glGetUniformLocation(program, name)
		}
	}

	/** Shows [color] with [depth]; both are recycled by the caller. */
	fun frame(color: Bitmap, depth: Bitmap) {
		srcW = color.width
		srcH = color.height
		upload(tex[0], color, GLES30.GL_LINEAR)
		upload(tex[2], depth, GLES30.GL_NEAREST)
		hasNext = false
	}

	/** Loads the frame to fade to, from the same camera; [fade] in [draw] blends to it. */
	fun next(color: Bitmap) {
		upload(tex[1], color, GLES30.GL_LINEAR)
		hasNext = true
	}

	/** The faded-to frame becomes the frame. */
	fun settle() {
		if (!hasNext) return
		val t = tex[0]; tex[0] = tex[1]; tex[1] = t
		hasNext = false
	}

	/** [seconds] runs the water, mist and snow; it may turn over now and then. */
	fun draw(width: Int, height: Int, shot: Shot, focus: Float, fade: Float, seed: Float, place: Place, time: Time, seconds: Float) {
		GLES30.glViewport(0, 0, width, height)
		GLES30.glUseProgram(program)
		bind(0, tex[0], "col"); bind(1, if (hasNext) tex[1] else tex[0], "nxt"); bind(2, tex[2], "dep")
		val focal = (srcH / 2f) / tan(Math.toRadians(VFOV_DEGREES / 2.0).toFloat())
		GLES30.glUniform2f(u.getValue("src"), srcW.toFloat(), srcH.toFloat())
		// the screen shows the frame's whole height; its width is the screen's share of it
		GLES30.glUniform2f(u.getValue("view"), srcH * width.toFloat() / height, srcH.toFloat())
		GLES30.glUniform1f(u.getValue("f"), focal)
		GLES30.glUniform1f(u.getValue("px"), srcH / 900f)
		GLES30.glUniform1f(u.getValue("zoom"), 1.04f)
		GLES30.glUniform3f(u.getValue("T"), shot.tx, shot.ty, shot.tz)
		GLES30.glUniform1f(u.getValue("yaw"), shot.yaw)
		GLES30.glUniform1f(u.getValue("aperture"), shot.aperture)
		GLES30.glUniform1f(u.getValue("focus"), focus)
		GLES30.glUniform1f(u.getValue("awake"), shot.awake)
		GLES30.glUniform1f(u.getValue("bloom"), shot.bloom)
		GLES30.glUniform1f(u.getValue("vign"), 0.25f)
		GLES30.glUniform1f(u.getValue("grain"), 0.02f)
		GLES30.glUniform1f(u.getValue("seed"), seed)
		GLES30.glUniform1f(u.getValue("fade"), if (hasNext) fade else 0f)
		GLES30.glUniform1f(u.getValue("time"), seconds)
		GLES30.glUniform1f(u.getValue("life"), shot.life)
		GLES30.glUniform1f(u.getValue("snow"), shot.snow)
		GLES30.glUniform1f(u.getValue("horizon"), place.horizon)
		// mist is thickest at dawn and dusk, thinnest in the midday sun
		val thick = when (time) { Time.Day -> 0.55f; Time.Sunrise -> 1f; Time.Night -> 0.7f }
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
uniform float f, yaw, zoom, aperture, focus, vign, grain, seed, awake, bloom, fade, px;
uniform float time, life, snow, horizon;
uniform vec4 mist;
uniform vec3 T;
const vec3 LUM = vec3(.2126, .7152, .0722);
vec2 uvOf(vec2 q) { return vec2((q.x + src.x * .5) / src.x, 1. - (q.y + src.y * .5) / src.y); }
vec3 depAt(vec2 q) { return texture(dep, uvOf(q)).rgb; }
float disp(vec2 q) { vec2 rg = depAt(q).rg; return (rg.r * 255. * 256. + rg.g * 255.) / 65535.; }
bool wet(vec2 q) { return depAt(q).b > .5; }
vec3 colAt(vec2 q) {
  vec2 uv = clamp(uvOf(q), vec2(.5) / src, 1. - vec2(.5) / src);
  vec3 c = texture(col, uv).rgb;
  if (fade > 0.) c = mix(c, texture(nxt, uv).rgb, fade);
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

// still water: a few wave trains on the lake's plane, the eye about 2 m above it; waves
// shorter than two pixels are left out, so the far water stays a mirror
vec2 ripple(vec2 p) {
  float dy = max(horizon * src.y - p.y, 2. * px);
  float z = 2. * f / dy;
  vec2 w = vec2(p.x * z / f, z);
  float foot = z * z / (2. * f);
  // gusts: slow patches where the wind ruffles the lake
  float gust = smoothstep(.3, .8, noise(w * vec2(.12, .05) + vec2(time * .06, time * .015)));
  vec2 g = vec2(0);
  for (int i = 0; i < 4; i++) {
    float L = .3 * pow(1.9, float(i)), a = 1.3 + float(i) * 1.7;
    vec2 d = vec2(cos(a), sin(a));
    float k = 6.2832 / L, ph = dot(w, d) * k - time * sqrt(9.81 * k);
    g += d * cos(ph) * .0016 * smoothstep(2. * foot, 4. * foot, L);
  }
  // a tilt of the surface turns the mirrored ray twice as much
  return 2. * f * g * (.15 + gust);
}

void main() {
  // this screen pixel, in frame pixels from the centre, y up
  vec2 q = sp * view * .5 / zoom - vec2(yaw * f * .01745, 0.);
  // the frame pixel that lands here: p' = (p - f T.xy v/10) / (1 - Tz v/10), a few steps to solve
  vec2 p = q; float v = 0.;
  for (int i = 0; i < 5; i++) { v = disp(p); p = q * (1. - min(T.z * v / 10., .7)) + f * T.xy * v / 10.; }
  vec3 c = colAt(p);
  // depth of field: the blur circle grows with the distance from the focus, in disparity, as a lens does
  float ap = aperture * px, cmax = 9. * px, coc0 = 0.;
  if (ap > .5) {
    coc0 = min(ap * abs(v - focus), cmax);
    vec3 acc = c; float wsum = 1.;
    for (int i = 1; i < 24; i++) {
      float r = sqrt(float(i) / 24.) * cmax; float a = float(i) * 2.39996;
      vec2 s = p + vec2(cos(a), sin(a)) * r;
      float vi = disp(s); float ci = min(ap * abs(vi - focus), cmax);
      // a tap counts if its own blur reaches here; a sharp thing behind is not smeared over a blurred front
      float w = smoothstep(r - px, r, ci) * (vi + .002 < v ? smoothstep(r - px, r, coc0) : 1.);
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
    if (water) {
      // ripples shake the reflection; a ripple never reaches over the shore
      vec2 r = p + ripple(p);
      if (!wet(r)) r = p;
      c += (colAt(r) - c0) * sharp;
    } else if (v == 0.) {
      // clouds drift with the wind: two phases of a flow, each fading in as the other resets
      vec2 fl = (vec2(1., 0.) + (vec2(noise(p / (150. * px) + 3.1), noise(p / (150. * px) + 7.7)) - .5) * .8) * 26. * px;
      float ph = fract(time / 30.), ph2 = fract(ph + .5);
      vec2 a = p - fl * ph, b = p - fl * ph2;
      vec3 ca = disp(a) > 0. ? c0 : colAt(a), cb = disp(b) > 0. ? c0 : colAt(b);
      c += (mix(ca, cb, abs(1. - 2. * ph)) - c0) * life;
    }
    // stars twinkle fast, lit windows breathe slowly: any point brighter than its neighbours
    vec3 nb = (colAt(p + vec2(2. * px, 0)) + colAt(p - vec2(2. * px, 0)) + colAt(p + vec2(0, 2. * px)) + colAt(p - vec2(0, 2. * px))) * .25;
    float spike = smoothstep(.02, .08, dot(c0 - nb, LUM));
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
  // falling snow, in three sheets 6, 17 and 45 m off: a flake hides behind anything nearer,
  // the near ones fall faster across the screen and are blurred by the lens as the ground is
  if (snow > 0.) {
    vec3 flake = vec3(.86, .89, .93) * clamp(dot(sky, LUM) * 1.3 + .1, .12, 1.);
    for (int i = 0; i < 3; i++) {
      float vl = i == 0 ? 1.6 : i == 1 ? .6 : .22;
      if (v > vl) continue;
      vec2 at = q * (1. - min(T.z * vl / 10., .7)) + f * T.xy * vl / 10.;
      float cs = (16. + 40. * vl) * px;
      vec2 fall = vec2(.25, -1.) * f * vl / 10. * time;
      vec2 g = (at - fall) / cs + float(i) * 17.3;
      vec2 id = floor(g), fr = fract(g) - .5;
      float h = hash(id), h2 = hash(id + 31.7);
      if (h > .6 * snow) continue;
      vec2 ctr = (vec2(h2, fract(h2 * 13.7)) - .5) * .55 + vec2(sin(time * 1.3 + h * 20.) * .1, 0.);
      float r = (.7 + 1.3 * vl) * px * (.7 + .6 * h2);
      // a flake is a small bright thing: the lens spreads it into a soft disc, but less than the ground
      float rr = r + (ap > .5 ? min(ap * abs(vl - focus), cmax) * .35 : 0.);
      float d = length((fr - ctr) * cs);
      float a = (1. - smoothstep(rr * .55, rr + px, d)) * min(1., r * r / (rr * rr) * 1.5);
      c = mix(c, flake, a * .85 * snow);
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
  // screen off: a dim, cold silhouette
  float l = dot(c, LUM);
  c = mix(pow(max(l, 0.), 1.4) * vec3(.5, .6, .8) * .22, c, awake);
  vec2 n = sp * vec2(view.x / view.y, 1.);
  c *= 1. - vign * smoothstep(.4, 1.5, dot(n, n));
  c += (hash(gl_FragCoord.xy + seed) - .5) * grain;
  o = vec4(c, 1.);
}
"""
	}
}
