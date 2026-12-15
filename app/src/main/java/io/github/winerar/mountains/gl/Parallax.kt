package io.github.winerar.mountains.gl

import android.graphics.Bitmap
import android.opengl.GLES30
import android.opengl.GLUtils
import io.github.winerar.mountains.motion.Shot
import io.github.winerar.mountains.scene.VFOV_DEGREES
import java.nio.ByteBuffer
import java.nio.ByteOrder
import kotlin.math.tan

/**
 * Draws a baked frame from a camera a few metres off the one it was baked from, using the
 * frame's depth map: near things move more than far ones. Also the lens: depth of field
 * around a focus, a glow round the brightest light, a dim screen-off look, a vignette and
 * grain. One full-screen triangle pair and one fragment shader. Use it on the GL thread.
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
		for (name in listOf("col", "nxt", "dep", "src", "view", "f", "yaw", "zoom", "aperture", "focus", "vign", "grain", "seed", "awake", "bloom", "T", "fade", "px")) {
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

	fun draw(width: Int, height: Int, shot: Shot, focus: Float, fade: Float, seed: Float) {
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
uniform vec3 T;
vec2 uvOf(vec2 q) { return vec2((q.x + src.x * .5) / src.x, 1. - (q.y + src.y * .5) / src.y); }
float disp(vec2 q) { vec2 rg = texture(dep, uvOf(q)).rg; return (rg.r * 255. * 256. + rg.g * 255.) / 65535.; }
vec3 colAt(vec2 q) {
  vec2 uv = clamp(uvOf(q), vec2(.5) / src, 1. - vec2(.5) / src);
  vec3 c = texture(col, uv).rgb;
  if (fade > 0.) c = mix(c, texture(nxt, uv).rgb, fade);
  return c;
}
float hash(vec2 p) { p = fract(p * vec2(.1031, .1030)); p += dot(p, p.yx + 33.33); return fract((p.x + p.y) * p.x); }
void main() {
  // this screen pixel, in frame pixels from the centre, y up
  vec2 q = sp * view * .5 / zoom - vec2(yaw * f * .01745, 0.);
  // the frame pixel that lands here: p' = (p - f T.xy v/10) / (1 - Tz v/10), a few steps to solve
  vec2 p = q; float v = 0.;
  for (int i = 0; i < 5; i++) { v = disp(p); p = q * (1. - min(T.z * v / 10., .7)) + f * T.xy * v / 10.; }
  vec3 c = colAt(p);
  // depth of field: the blur circle grows with the distance from the focus, in disparity, as a lens does
  float ap = aperture * px, cmax = 9. * px;
  if (ap > .5) {
    float coc0 = min(ap * abs(v - focus), cmax);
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
  float l = dot(c, vec3(.2126, .7152, .0722));
  c = mix(pow(l, 1.4) * vec3(.5, .6, .8) * .22, c, awake);
  vec2 n = sp * vec2(view.x / view.y, 1.);
  c *= 1. - vign * smoothstep(.4, 1.5, dot(n, n));
  c += (hash(gl_FragCoord.xy + seed) - .5) * grain;
  o = vec4(c, 1.);
}
"""
	}
}
