package io.github.winerar.mountains.update

/**
 * A release of this app on GitHub, as the releases API describes it. CI names each one
 * v0.1.N, where N is also the build's version code, and attaches one APK, whose SHA-256
 * GitHub works out itself and lists beside it.
 */
data class Release(val code: Int, val name: String, val url: String, val size: Long, val sha256: String) {
	companion object {
		const val API = "https://api.github.com/repos/winerar/mountains/releases/latest"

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

		fun hex(bytes: ByteArray): String = bytes.joinToString("") { "%02x".format(it.toInt() and 0xff) }
	}
}
