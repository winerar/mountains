package io.github.winerar.mountains.update

/** What the check in the background does with what it found. */
enum class Plan {
	/** Nothing new, or the user knows already. */
	Nothing,
	/** Installs it: nobody has to confirm. */
	Install,
	/** Says there is one: installing would ask, and nobody is looking. */
	Tell,
	/** Comes back in a while: an update closes the app, and the wallpaper with it for a moment. */
	Later;

	companion object {
		/**
		 * For the release [code] over the version [mine]. [auto]: the user lets updates install
		 * themselves. [own]: this app installed its own last version, without which Android asks.
		 * [tried], [told]: the last release tried in the background and the last one told of, once
		 * each: one that Android would not take must not be downloaded again twice a day.
		 */
		fun of(code: Int, mine: Int, auto: Boolean, own: Boolean, tried: Int, told: Int, free: Boolean, inUse: Boolean): Plan = when {
			code <= mine -> Nothing
			!auto || !own || code <= tried -> if (code <= told) Nothing else Tell
			inUse || !free -> Later
			else -> Install
		}
	}
}
