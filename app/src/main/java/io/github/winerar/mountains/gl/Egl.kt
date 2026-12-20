package io.github.winerar.mountains.gl

import android.opengl.EGL14
import android.opengl.EGLConfig
import android.opengl.EGLContext
import android.opengl.EGLDisplay
import android.opengl.EGLExt
import android.opengl.EGLSurface
import android.view.Surface

/**
 * An OpenGL ES 3 context drawing on a wallpaper's surface. A WallpaperService has no
 * GLSurfaceView, so this is the few EGL calls it would make. Use it on one thread only.
 */
class Egl {
	private var display: EGLDisplay = EGL14.EGL_NO_DISPLAY
	private var context: EGLContext = EGL14.EGL_NO_CONTEXT
	private var config: EGLConfig? = null
	private var surface: EGLSurface = EGL14.EGL_NO_SURFACE

	val ready get() = surface != EGL14.EGL_NO_SURFACE

	/** Makes the context once; true if the device gives one. */
	fun start(): Boolean {
		if (context != EGL14.EGL_NO_CONTEXT) return true
		display = EGL14.eglGetDisplay(EGL14.EGL_DEFAULT_DISPLAY)
		val version = IntArray(2)
		if (!EGL14.eglInitialize(display, version, 0, version, 1)) return false
		val attribs = intArrayOf(
			EGL14.EGL_RED_SIZE, 8, EGL14.EGL_GREEN_SIZE, 8, EGL14.EGL_BLUE_SIZE, 8, EGL14.EGL_ALPHA_SIZE, 8,
			EGL14.EGL_RENDERABLE_TYPE, EGLExt.EGL_OPENGL_ES3_BIT_KHR,
			EGL14.EGL_SURFACE_TYPE, EGL14.EGL_WINDOW_BIT,
			EGL14.EGL_NONE,
		)
		val configs = arrayOfNulls<EGLConfig>(1)
		val count = IntArray(1)
		if (!EGL14.eglChooseConfig(display, attribs, 0, configs, 0, 1, count, 0) || count[0] == 0) return false
		config = configs[0]
		context = EGL14.eglCreateContext(display, config, EGL14.EGL_NO_CONTEXT, intArrayOf(EGL14.EGL_CONTEXT_CLIENT_VERSION, 3, EGL14.EGL_NONE), 0)
		return context != EGL14.EGL_NO_CONTEXT
	}

	/** Draws from now on to [window]; true once it is current. */
	fun attach(window: Surface): Boolean {
		detach()
		surface = EGL14.eglCreateWindowSurface(display, config, window, intArrayOf(EGL14.EGL_NONE), 0)
		if (surface == EGL14.EGL_NO_SURFACE) return false
		if (EGL14.eglMakeCurrent(display, surface, surface, context)) return true
		// not current, not ready: frames would draw to nothing
		EGL14.eglDestroySurface(display, surface)
		surface = EGL14.EGL_NO_SURFACE
		return false
	}

	/** Stops drawing to the window, which the system is about to take away. */
	fun detach() {
		if (surface == EGL14.EGL_NO_SURFACE) return
		EGL14.eglMakeCurrent(display, EGL14.EGL_NO_SURFACE, EGL14.EGL_NO_SURFACE, EGL14.EGL_NO_CONTEXT)
		EGL14.eglDestroySurface(display, surface)
		surface = EGL14.EGL_NO_SURFACE
	}

	fun swap() {
		if (ready) EGL14.eglSwapBuffers(display, surface)
	}

	fun stop() {
		detach()
		if (context != EGL14.EGL_NO_CONTEXT) EGL14.eglDestroyContext(display, context)
		if (display != EGL14.EGL_NO_DISPLAY) EGL14.eglTerminate(display)
		context = EGL14.EGL_NO_CONTEXT
		display = EGL14.EGL_NO_DISPLAY
	}
}
