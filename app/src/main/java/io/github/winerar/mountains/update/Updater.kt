package io.github.winerar.mountains.update

import android.app.PendingIntent
import android.content.Context
import android.content.Intent
import android.content.pm.PackageInstaller
import android.content.pm.PackageManager
import android.content.pm.SigningInfo
import android.os.Build
import androidx.core.content.FileProvider
import io.github.winerar.mountains.BuildConfig
import java.io.File
import java.net.HttpURLConnection
import java.net.URL
import java.security.MessageDigest

/**
 * Updates from GitHub, checked three ways before Android is asked to install them: the file's
 * SHA-256 is the one GitHub lists for it, it is this app at a newer version, and it is signed
 * with the key this app is signed with. Android checks the key again when it installs; checking
 * first means a bad file is thrown away here, with a reason, not offered to the installer.
 * The requests carry nothing about the phone. Call everything but [install] off the main thread.
 */
class Updater(private val context: Context) {
	enum class Fail { Network, Checksum, NotThisApp, NotNewer, Key, Install }

	class Failed(val why: Fail) : Exception(why.name)

	private val journal = Journal(context)

	private val file get() = File(context.cacheDir, "update.apk")

	/** What a check found: a newer release, none, or no answer, and why. */
	sealed class Look {
		class Newer(val release: Release) : Look()
		data object Newest : Look()
		/** [why]: the HTTP status, or 0 when GitHub was not reached at all. */
		class Unknown(val why: Int) : Look()
	}

	/** Asks CI's note first, then the API: releases from before the note have only the API. */
	fun look(): Look {
		var why = 0
		for ((url, read) in listOf(Release.NOTE to Release::note, Release.API to Release::parse)) {
			val r = try {
				val c = open(url)
				if (url == Release.API) c.setRequestProperty("Accept", "application/vnd.github+json")
				try {
					if (c.responseCode != 200) { why = c.responseCode; null }
					else read(c.inputStream.bufferedReader().use { it.readText() }) ?: run { why = 200; null }
				} finally {
					c.disconnect()
				}
			} catch (_: Exception) { null }
			if (r != null) return if (r.code > BuildConfig.VERSION_CODE) Look.Newer(r) else Look.Newest
		}
		return Look.Unknown(why)
	}

	/** Downloads [r] and checks it, unless it is here already; [progress] hears the share done, 0..100. */
	fun fetch(r: Release, progress: (Int) -> Unit): File {
		val f = file
		if (ready == r && f.length() == r.size) return f
		ready = null
		val why = try {
			val c = open(r.url)
			try {
				if (c.responseCode != 200) throw Failed(Fail.Network)
				val same = c.inputStream.use { from -> f.outputStream().use { r.save(from, it, progress) } }
				if (same) check(f) else Fail.Checksum
			} finally {
				c.disconnect()
			}
		} catch (e: Failed) {
			e.why
		} catch (_: Exception) {
			Fail.Network
		}
		journal.add("fetch ${r.name} ${why ?: "ok"}")
		if (why != null) { f.delete(); throw Failed(why) }
		ready = r
		return f
	}

	/** What is wrong with the APK in [f], or null if it is this app, newer, and signed as it is. */
	private fun check(f: File): Fail? {
		val pm = context.packageManager
		val apk = pm.getPackageArchiveInfo(f.path, PackageManager.GET_SIGNING_CERTIFICATES) ?: return Fail.NotThisApp
		if (apk.packageName != context.packageName) return Fail.NotThisApp
		if (apk.longVersionCode <= BuildConfig.VERSION_CODE) return Fail.NotNewer
		val mine = pm.getPackageInfo(context.packageName, PackageManager.GET_SIGNING_CERTIFICATES)
		val theirs = signers(apk.signingInfo) ?: return Fail.Key
		return if (theirs.isNotEmpty() && theirs == signers(mine.signingInfo)) null else Fail.Key
	}

	private fun signers(s: SigningInfo?): Set<String>? {
		s ?: return null
		val certs = if (s.hasMultipleSigners()) s.apkContentsSigners else s.signingCertificateHistory
		return certs?.map { Release.hex(MessageDigest.getInstance("SHA-256").digest(it.toByteArray())) }?.toSet()
	}

	/** Whether Android lets this app install at all; the user allows it once, in settings. */
	fun allowed(): Boolean = context.packageManager.canRequestPackageInstalls()

	/** Whether this app installed its own last version: from then on Android need not ask. */
	fun own(): Boolean = runCatching { context.packageManager.getInstallSourceInfo(context.packageName).installingPackageName }.getOrNull() == context.packageName

	/**
	 * Hands the checked APK to Android's installer, off the main thread. Its answers, the
	 * confirmation if it needs one and then how it went, come to [Installed].
	 */
	fun install(f: File) {
		abandon()
		val installer = context.packageManager.packageInstaller
		var id = -1
		try {
			val params = PackageInstaller.SessionParams(PackageInstaller.SessionParams.MODE_FULL_INSTALL).apply {
				setAppPackageName(context.packageName)
				setSize(f.length())
				// asked for, not promised: Android asks all the same until this app has installed itself once,
				// and Xiaomi's install protection always
				setRequireUserAction(PackageInstaller.SessionParams.USER_ACTION_NOT_REQUIRED)
				if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.UPSIDE_DOWN_CAKE) setRequestUpdateOwnership(true)
			}
			id = installer.createSession(params)
			session = id
			journal.add("session $id own ${own()}")
			installer.openSession(id).use { s ->
				s.openWrite("base.apk", 0, f.length()).use { out ->
					f.inputStream().use { it.copyTo(out) }
					s.fsync(out)
				}
				// to this app alone; mutable: the installer writes its answer into it
				val back = Intent(context, Installed::class.java)
				val pending = PendingIntent.getBroadcast(context, id, back, PendingIntent.FLAG_UPDATE_CURRENT or PendingIntent.FLAG_MUTABLE)
				stage = Stage.Asked
				s.commit(pending.intentSender)
			}
		} catch (e: Exception) {
			journal.add("session $id ${e.javaClass.simpleName} ${e.message.orEmpty()}")
			// a session left open keeps its copy of the APK until the system clears it, days later
			if (id >= 0) runCatching { installer.abandonSession(id) }
			throw Failed(Fail.Install)
		}
	}

	/**
	 * The way round the session, whose dialog some of Xiaomi's systems never show: the APK opened in
	 * the system's installer, as from a file manager. To be started by a screen in front.
	 */
	fun byHand(f: File): Intent {
		abandon()
		journal.add("by hand")
		val uri = try {
			FileProvider.getUriForFile(context, "${context.packageName}.files", f)
		} catch (e: IllegalArgumentException) {
			journal.add("by hand ${e.message.orEmpty()}")
			throw Failed(Fail.Install)
		}
		return Intent(Intent.ACTION_VIEW)
			.setDataAndType(uri, "application/vnd.android.package-archive")
			.addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION)
	}

	/** Gives up the sessions the installer still holds: each keeps its copy of the APK for days. */
	fun abandon() {
		confirm = null
		session = GIVEN_UP
		val installer = context.packageManager.packageInstaller
		installer.mySessions.forEach { runCatching { installer.abandonSession(it.sessionId) } }
	}

	/** An update left behind by an earlier run, the file and its session. Not while one is under way. */
	fun clean() {
		if (stage != Stage.Idle) return
		ready = null
		file.delete()
		abandon()
	}

	private fun open(url: String): HttpURLConnection = (URL(url).openConnection() as HttpURLConnection).apply {
		connectTimeout = 15_000
		readTimeout = 30_000
		setRequestProperty("User-Agent", "mountains-wallpaper")
	}

	/** [Loading]: the download and its checks, one at a time. [Asked]: the installer has it, and may never answer. */
	enum class Stage { Idle, Loading, Asked }

	companion object {
		/** Kept for the process, not a screen. */
		@Volatile var stage = Stage.Idle

		/** The session under way; [UNKNOWN] in a new process, whose first answer may be to a session of the last one. */
		@Volatile var session = UNKNOWN
		const val UNKNOWN = -1
		private const val GIVEN_UP = -2

		/** The release whose checked file is here. */
		@Volatile private var ready: Release? = null

		/** Starts an update; false if one is being downloaded. */
		@Synchronized fun claim(): Boolean {
			if (stage == Stage.Loading) return false
			stage = Stage.Loading
			return true
		}

		/** The installer's confirmation, until a settings screen in front opens it. */
		@Volatile var confirm: Intent? = null

		/** The settings screen alive now, told each answer of the installer (on the main thread); true if the user sees it. */
		var answer: ((Int) -> Boolean)? = null
	}
}
