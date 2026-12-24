package io.github.winerar.mountains.update

import java.io.InputStream
import java.io.OutputStream
import java.security.MessageDigest

/**
 * A release of this app on GitHub, as the releases API describes it. CI names each one
 * v0.1.N, where N is also the build's version code, and attaches one APK, whose SHA-256
 * GitHub works out itself and lists beside it.
 */
data class Release(val code: Int, val name: String, val url: String, val size: Long, val sha256: String) {
	/**
	 * Copies the release's file from [from] to [to]; true if it is the very file, by its size and its
	 * SHA-256. [progress] hears the share done, 0..100.
	 */
	fun save(from: InputStream, to: OutputStream, progress: (Int) -> Unit): Boolean {
		val sha = MessageDigest.getInstance("SHA-256")
		val buf = ByteArray(64 * 1024)
		var got = 0L
		var shown = -1
		while (true) {
			val n = from.read(buf)
			if (n < 0) break
			got += n
			// a file larger than the release says is not that release
			if (got > size) return false
			sha.update(buf, 0, n)
			to.write(buf, 0, n)
			val p = (got * 100 / size.coerceAtLeast(1L)).toInt()
			if (p != shown) { shown = p; progress(p) }
		}
		return got == size && hex(sha.digest()) == sha256
	}

	companion object {
		const val API = "https://api.github.com/repos/winerar/mountains/releases/latest"

		/**
		 * CI's note on the latest release, beside its APK. Asked first: github.com does not limit
		 * how often a phone may ask, while the API allows 60 an hour to an address, and a mobile
		 * network puts many phones behind one.
		 */
		const val NOTE = "https://github.com/winerar/mountains/releases/latest/download/update.json"

		/** Where the APK may come from: this repository's own releases, nowhere else. */
		const val FROM = "https://github.com/winerar/mountains/releases/download/"

		/**
		 * The release in the API's answer, or null if the answer is not one, or its APK has no
		 * checksum or comes from anywhere but [FROM]: an update that cannot be checked is none.
		 */
		fun parse(json: String): Release? {
			val tag = Regex("\"tag_name\"\\s*:\\s*\"v([0-9]+)\\.([0-9]+)\\.([0-9]+)\"").find(json) ?: return null
			val code = tag.groupValues[3].toIntOrNull() ?: return null
			// each asset ends with its download link; what comes before it, back to the link of the
			// asset before, is that asset's: its size and its digest
			val key = "\"browser_download_url\""
			var from = 0
			while (true) {
				val at = json.indexOf(key, from)
				if (at < 0) return null
				val link = Regex("\\G\\s*:\\s*\"([^\"]+)\"").find(json, at + key.length)?.groupValues?.get(1) ?: return null
				val part = json.substring(from, at)
				from = at + key.length
				if (!link.startsWith(FROM) || !link.endsWith(".apk") || ".." in link) continue
				val sha = Regex("\"digest\"\\s*:\\s*\"sha256:([0-9a-f]{64})\"").findAll(part).lastOrNull()?.groupValues?.get(1) ?: return null
				val size = Regex("\"size\"\\s*:\\s*([0-9]+)").findAll(part).lastOrNull()?.groupValues?.get(1)?.toLongOrNull() ?: return null
				return Release(code, tag.groupValues.subList(1, 4).joinToString("."), link, size, sha)
			}
		}

		/**
		 * The release in CI's note: {"code":58,"name":"0.1.58","url":"…","size":…,"sha256":"…"};
		 * null if it is not one or its APK comes from anywhere but [FROM].
		 */
		fun note(json: String): Release? {
			fun field(k: String, v: String) = Regex("\"$k\"\\s*:\\s*$v").find(json)?.groupValues?.get(1)
			val code = field("code", "([0-9]+)")?.toIntOrNull() ?: return null
			val name = field("name", "\"([0-9]+\\.[0-9]+\\.[0-9]+)\"") ?: return null
			val url = field("url", "\"([^\"]+)\"") ?: return null
			val size = field("size", "([0-9]+)")?.toLongOrNull() ?: return null
			val sha = field("sha256", "\"([0-9a-f]{64})\"") ?: return null
			if (!url.startsWith(FROM) || !url.endsWith(".apk") || ".." in url) return null
			return Release(code, name, url, size, sha)
		}

		fun hex(bytes: ByteArray): String = bytes.joinToString("") { "%02x".format(it.toInt() and 0xff) }
	}
}
