package io.github.winerar.mountains.update

import android.app.PendingIntent
import android.content.Context
import android.content.Intent
import android.content.pm.PackageInstaller
import android.content.pm.PackageManager
import android.content.pm.SigningInfo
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

	/** Downloads [r] and checks it; [progress] hears the share done, 0..100. */
	fun fetch(r: Release, progress: (Int) -> Unit): File {
		val f = file
		val sha = MessageDigest.getInstance("SHA-256")
		var got = 0L
		try {
			val c = open(r.url)
			try {
				if (c.responseCode != 200) throw Failed(Fail.Network)
				c.inputStream.use { input ->
					f.outputStream().use { out ->
						val buf = ByteArray(64 * 1024)
						var shown = -1
						while (true) {
							val n = input.read(buf)
							if (n < 0) break
							got += n
							// a file larger than the release says is not that release
							if (got > r.size) throw Failed(Fail.Checksum)
							sha.update(buf, 0, n)
							out.write(buf, 0, n)
							val p = (got * 100 / r.size).toInt()
							if (p != shown) { shown = p; progress(p) }
						}
					}
				}
			} finally {
				c.disconnect()
			}
		} catch (e: Failed) {
			f.delete(); throw e
		} catch (_: Exception) {
			f.delete(); throw Failed(Fail.Network)
		}
		val why = when {
			got != r.size || !MessageDigest.isEqual(Release.hex(sha.digest()).toByteArray(), r.sha256.toByteArray()) -> Fail.Checksum
			else -> check(f)
		}
		if (why != null) { f.delete(); throw Failed(why) }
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

	/**
	 * Hands the checked APK to Android's installer. Its answers, the confirmation it needs and
	 * then how it went, come to the settings screen as an [INSTALLED] broadcast.
	 */
	fun install(f: File) {
		try {
			val installer = context.packageManager.packageInstaller
			val params = PackageInstaller.SessionParams(PackageInstaller.SessionParams.MODE_FULL_INSTALL).apply {
				setAppPackageName(context.packageName)
				setSize(f.length())
			}
			val id = installer.createSession(params)
			installer.openSession(id).use { s ->
				s.openWrite("base.apk", 0, f.length()).use { out ->
					f.inputStream().use { it.copyTo(out) }
					s.fsync(out)
				}
				// to this app alone; mutable: the installer writes its answer into it
				val back = Intent(INSTALLED).setPackage(context.packageName)
				val pending = PendingIntent.getBroadcast(context, id, back, PendingIntent.FLAG_UPDATE_CURRENT or PendingIntent.FLAG_MUTABLE)
				s.commit(pending.intentSender)
			}
		} catch (_: Exception) {
			throw Failed(Fail.Install)
		}
	}

	/** An update left behind by an earlier run: once installed, or abandoned, it is of no use. */
	fun clean() { file.delete() }

	private fun open(url: String): HttpURLConnection = (URL(url).openConnection() as HttpURLConnection).apply {
		connectTimeout = 15_000
		readTimeout = 30_000
		setRequestProperty("User-Agent", "mountains-wallpaper")
	}

	companion object {
		/** The installer's answer to the settings screen, with its status. */
		const val INSTALLED = "io.github.winerar.mountains.INSTALLED"
	}
}
