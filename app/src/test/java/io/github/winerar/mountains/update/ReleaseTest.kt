package io.github.winerar.mountains.update

import org.junit.Assert.assertArrayEquals
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test
import java.io.ByteArrayOutputStream
import java.security.MessageDigest

class ReleaseTest {
	private val sha = "da59f6e1f43a95f6c4b103c880cc4b11b1b67c8d551965552cb1db903eca430c"

	// the releases API's answer, cut down to the fields around the asset, in its own order
	private fun answer(tag: String = "v0.1.20", digest: String = "\"sha256:$sha\"", link: String = "https://github.com/winerar/mountains/releases/download/v0.1.20/mountains-0.1.20.apk") =
		"""{"url":"https://api.github.com/repos/winerar/mountains/releases/1","tag_name":"$tag","name":"mountains 0.1.20",
		"author":{"login":"github-actions[bot]","id":41898282},"draft":false,"prerelease":false,
		"assets":[{"url":"https://api.github.com/repos/winerar/mountains/releases/assets/2","id":2,"name":"mountains-0.1.20.apk",
		"uploader":{"login":"github-actions[bot]","id":41898282},"content_type":"application/vnd.android.package-archive",
		"state":"uploaded","size":3223679,"digest":$digest,"download_count":1,"browser_download_url":"$link"}],
		"body":"Built from dfc17d9"}"""

	@Test
	fun readsTheRelease() {
		val r = Release.parse(answer())!!
		assertEquals(20, r.code)
		assertEquals("0.1.20", r.name)
		assertEquals(3_223_679L, r.size)
		assertEquals(sha, r.sha256)
		assertEquals("https://github.com/winerar/mountains/releases/download/v0.1.20/mountains-0.1.20.apk", r.url)
	}

	@Test
	fun noChecksumNoUpdate() {
		assertNull(Release.parse(answer(digest = "null")))
		assertNull(Release.parse(answer(digest = "\"sha1:0123\"")))
	}

	@Test
	fun onlyFromThisRepository() {
		assertNull(Release.parse(answer(link = "https://example.com/mountains-0.1.20.apk")))
		assertNull(Release.parse(answer(link = "https://github.com/someone/mountains/releases/download/v0.1.20/mountains-0.1.20.apk")))
		assertNull(Release.parse(answer(link = "https://github.com/winerar/mountains/releases/download/../x.apk")))
	}

	@Test
	fun brokenAnswersAreNone() {
		assertNull(Release.parse(answer(tag = "latest")))
		assertNull(Release.parse("{\"message\":\"Not Found\"}"))
		assertNull(Release.parse("<html>"))
	}

	private fun note(link: String = "https://github.com/winerar/mountains/releases/download/v0.1.58/mountains-0.1.58.apk") =
		"{\"code\":58,\"name\":\"0.1.58\",\"url\":\"$link\",\"size\":5487235,\"sha256\":\"$sha\"}\n"

	@Test
	fun readsCiNote() {
		val r = Release.note(note())!!
		assertEquals(58, r.code)
		assertEquals("0.1.58", r.name)
		assertEquals(5_487_235L, r.size)
		assertEquals(sha, r.sha256)
	}

	@Test
	fun noteOnlyFromThisRepository() {
		assertNull(Release.note(note(link = "https://example.com/mountains-0.1.58.apk")))
		assertNull(Release.note("Not Found"))
		assertNull(Release.note(note().replace(sha, "1234")))
	}

	@Test
	fun onlyTheVeryFileIsSaved() {
		val file = ByteArray(200_000) { (it % 251).toByte() }
		val r = Release(1, "0.1.1", "", file.size.toLong(), Release.hex(MessageDigest.getInstance("SHA-256").digest(file)))
		val out = ByteArrayOutputStream()
		var last = 0
		assertTrue(r.save(file.inputStream(), out) { last = it })
		assertArrayEquals(file, out.toByteArray())
		assertEquals(100, last)
		assertFalse(r.save(file.copyOf(file.size - 1).inputStream(), ByteArrayOutputStream()) {})
		assertFalse(r.save(file.copyOf(file.size + 1).inputStream(), ByteArrayOutputStream()) {})
		assertFalse(r.save(file.copyOf().also { it[7] = 9 }.inputStream(), ByteArrayOutputStream()) {})
	}

	@Test
	fun hexIsLowercaseAndPadded() {
		assertEquals("00ff0a", Release.hex(byteArrayOf(0, -1, 10)))
	}
}
