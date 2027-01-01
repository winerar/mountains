# mountains: rules for agents

A live wallpaper of real mountains drawn close to a photograph, and the tools that bake its
frames. Personal APK, built by CI, installed from GitHub Releases on the user's phones
(Xiaomi 14 and 13, HyperOS, Android 13 and up). README.md has the tools and the views.

## Commands

```sh
scripts/setup-sdk.sh        # once per machine: Android SDK 36 into /opt/android-sdk
scripts/build.sh [debug]    # build the APK and print its path and size
scripts/check.sh            # strings, lint, tests, release build: run before every commit
```

## Map

- `app/.../motion/Motion.kt` the stages (screen off, lock, home), the eased moves between
  them, the pages' turn and the breathing. Plain arithmetic, tested on the JVM.
- `app/.../scene/Places.kt` the baked views and the light for a time of day.
- `app/.../gl/` EGL on the wallpaper's surface and the parallax shader. The shader is the
  same as `web/parallax.html`: change both together.
- `app/.../wallpaper/` the WallpaperService, its GL thread (`Painter`), and setting it.
- `app/.../settings/` the one screen, plain views.
- The Python at the root and `blender/` (the renderer) are the tools, `web/parallax.html` the
  preview; data goes to `data/`, ignored.

## Rules (the goals are light, fast, smooth)

- No UI toolkit, no dependency beyond androidx.core without a reason in the commit message.
- Frames only while seen and while something moves; nothing runs while hidden.
- Every user-visible string is a resource in `values/`, `values-es/` and `values-ru/`, lowercase.
- Comments say why, not what. No dead code.
- A task for Blender: look first for what Blender or a ready add-on does already (free to ship its
  pictures in a public app), and only then write our own.

## Git

- Work on a branch; merge to `main` only when the user says so. `main` builds the release.
- Run `scripts/check.sh` before every commit.
- Never commit a keystore, passwords or `local.properties`.
