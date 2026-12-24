# mountains

A live wallpaper of real mountains, drawn close to a photograph: an Android app (`app/`) and the tools that bake its frames. The tools fetch open data for a real place, render it with a WebGL2 shader in headless Chromium, and grade the frames; the app shows the baked frames with a small parallax shader.

## The app

A live wallpaper for Android 13 and up: the Matterhorn from Zermatt or the Riffelsee, by day, at sunrise, at sunset, in the blue hour and at night under the stars, following the clock. Morning and evening differ as they do there: the Matterhorn faces the rising sun, and the setting sun goes down behind it. It moves like the phone: the screen off shows a dim silhouette from further back; the lock screen is in focus on the peak with the near ground soft; unlocking steps the camera in and sharpens everything; the home screens turn the view, near things moving more than far ones. The scene lives: ripples run over the Riffelsee in gusts, clouds drift, wisps of mist hang in the valley, snow glitters as the camera moves, stars twinkle and windows breathe. The weather is up to you: clouds, fog and snowfall, snow always under an overcast sky; or real weather, the weather now from [Open-Meteo](https://open-meteo.com), where the phone is if you allow the coarse location, else in Zermatt; the time of day always follows the phone's clock. Only that place, rounded to a tenth of a degree (about 10 km), leaves the phone, and only to Open-Meteo. Six looks colour it all: natural, cinema (teal shadows, warm highlights), film (lifted blacks, cream highlights, coarser grain), vivid, black and white through a red filter (a dark sky), and faded. It draws only while seen (60 frames a second for a move, 30 while the scene lives, 20 for the breathing alone, none with the screen off).

```sh
scripts/setup-sdk.sh        # once per machine: Android SDK 36 into /opt/android-sdk
scripts/build.sh [debug]    # build the APK and print its path and size
scripts/check.sh            # strings, lint, tests, release build: run before every commit
```

CI builds every push; a push to `main` publishes the signed APK as a GitHub release. Signing comes from the repository's secrets `KEYSTORE_BASE64`, `KEYSTORE_PASSWORD`, `KEY_ALIAS` and `KEY_PASSWORD`.

The settings screen checks the latest release and offers "update to …". The APK is installed only if its SHA-256 matches the digest GitHub lists for the release asset, it is the same app with a higher version, and it is signed with the same key as the installed app; the first update asks to allow installs from mountains, and Android asks to confirm it. From then on the app is the installer of its own last version, and Android may install the next ones without asking.

Twice a day (`update/Watch.kt`) the app looks by itself: where nobody has to confirm, and the phone is at rest on an unmetered network, it installs the update and says so in a notification; elsewhere it only says there is one. "install by hand" opens the APK in the system's installer, for the HyperOS builds that never show the session's dialog. The settings list what to allow on a Xiaomi phone, and the update log keeps the last 40 steps: `session N status 0` is a success, `-1` a dialog asked for.

The frames are in `app/src/main/assets/frames/`: `PLACE-day.jpg`, `PLACE-overcast.jpg`, `PLACE-overcastsunrise.jpg` and `PLACE-overcastevening.jpg` (the day, the sunrise and the evening with no sun on the land, shown when clouds close the sky; their sky is the clear frame's), `PLACE-sunrise.jpg`, `PLACE-evening.jpg`, `PLACE-twilight.jpg`, `PLACE-night.jpg` and one `PLACE-depth.png` they share (its blue marks still water, for the ripples); Zermatt also has `zermatt-TIME-snowy.jpg`, the same frame with fresh snow on the trees (`tsnow=1`), which the phone mixes in after a snowfall and lets fade over a day or two, all 960×1600 at `fov=26.9` (43.3° high, as every frame must be), graded `realistic`; the day frames have their highlights lifted so sunlit snow is near white. The queries are under "Views matched to photos" below, with `w=960&h=1600&fov=26.9`; the depth map is the same query with `depth=1`.

The tools started in `cube-launcher` under `tools/terrain`; their history came along. Data and renders go to `data/`, which git ignores.

## Needs

- Python 3 with `numpy`, `pillow`, `rasterio` and `mgrs`:
  ```
  pip install numpy pillow rasterio mgrs
  ```
- For `buildings.py` also `ezdxf`, `pyproj`, `scipy`, `shapely` and `pyogrio`.
- Node with `playwright` and its Chromium. The shader runs on the GPU, or on SwiftShader when there is none.
- Behind a proxy with its own CA, set `CURL_CA_BUNDLE` for GDAL.

## A place, step by step

```
./prep.sh matterhorn 45.9763 7.6586 13000 14 8,9   # name lat lon radius_m zoom months
python3 -m http.server 8765 &                     # from this folder
node shoot.js data/frame.png "dem=matterhorn&w=590&h=1310&fov=22&view=45.9862,7.7537,20&look=45.9763,7.6586,-300&sunaz=160&sunel=45&clouds=0.4"
```

`prep.sh` writes four files to `data/`:

| file | what | source |
|---|---|---|
| `NAME.png` + `NAME.json` | heights, terrarium encoding: R·256 + G + B/256 − 32768 | AWS Terrain Tiles |
| `NAME-cover.png` | land cover class per ~13 m: 10 tree, 20 shrub, 30 grass, 60 bare, 70 snow/ice, 80 water… | ESA WorldCover 2021, 10 m |
| `NAME-color.png` | cloud-free true colour, the median of up to 5 summer scenes per tile, with cloud and shadow masked by the scene classification | Sentinel-2 L2A on AWS |

The colour step needs months when the snow is lowest: `8,9` in the north, `1,2` in the south.

## Scripts

- `dem.py`: merges terrarium tiles around a place into one PNG. At zoom 14 a tile is about 6.6 m per pixel.
- `cover.py`: cuts WorldCover onto the same grid at half its size.
- `color.py`: builds the Sentinel-2 composite on the same grid.
- `detail.py`: finer heights over part of a place from a national survey, today swissALTI3D (2 m, Switzerland only). Run it after `prep.sh`: `python3 -I detail.py data matterhorn 45.9763 7.6586 3500 3` (radius in metres, step = detail pixels per base pixel). It writes `NAME-detail.png`, `NAME-detail-w.png` (red: a weight that fades out at the edges of the survey; green: still water, found where the survey is flat to the centimetre), and `NAME-detail.json`. The renderer picks them up when they exist and invents less relief where they apply.
- `near.py`: the ground round a camera at half a metre, from swissALTI3D (0.5 m, Switzerland only), on the place's own grid: `python3 -I near.py data matterhorn zermatt 46.0250 7.7543 1000` (tag, camera, radius in metres; an optional step, default 13, gives about 0.51 m). It writes `NAME-near-TAG.png` (terrarium heights) and `NAME-near-TAG.json`; `near=TAG` uses it, fading it out towards its edges and off lakes. Inside it the renderer invents no relief: the nearest rock, scree and banks are the surveyed ones.
- `sculpt.py`: gives back towers the data cut off, at their true heights, shaped from photos: flat granite faces, almost vertical walls from the foot up, then the faces close into the summit; an ice mushroom on top where asked. Towers come from a list like `peaks/fitzroy.txt` (top, foot, plan size and turn, where the faces start to close, rime); each snaps to the highest point of the data within 250 m, so take positions from the data's own tops. It also writes `NAME-rock.png` (red: bare granite, green: summit ice), which the renderer paints as warm pale stone with dark streaks down the cracks and keeps free of snow. It keeps the data as `NAME-raw.png` and starts from it each run.
- `ortho.py`: the ground's colour at 2 m from swisstopo's SWISSIMAGE, in place of the satellite's 13 m: `python3 -I ortho.py data matterhorn 45.95,7.63,46.04,7.80`. It brings the photo to the satellite's colours (a gain and an offset per channel, fitted where both see the same ground), keeps the satellite's colour where the flight's shadows lie (a north face's ice would read as dark rock), and fades out over 100 m at its edge. Writes `NAME-ortho.png` (alpha: how much of the photo to take) and `NAME-ortho.json`; `ortho=0` turns it off.
- `canopy.py`: every tree where it stands, from swisstopo's lidar: swissSURFACE3D less swissALTI3D gives each tree's height, and a top that falls away on every side is a tree's (a roof's ridge runs level one way; footprints from `buildings.py` are left out). One tree to each of the renderer's 4.2 m cells, the tallest; and how much of each cell the crowns cover, which sets the woods' density from afar: `python3 -I canopy.py data matterhorn 45.985,7.70,46.035,7.79` (87 000 trees round Zermatt, median 17 m). Writes `NAME-canopy.png` and `NAME-canopy.json`; `canopy=0` turns it off.
- `mvs.py`: lays a photogrammetry point cloud (from `sfm.py`) into the height map, for towers and walls the open data cuts off: `python3 -I mvs.py data fitzroy --peaks peaks/fitzroy.txt`. It first fits the cloud onto the data's own open slopes (a shift, a turn and tilt, a scale: GPS puts it tens of metres out), then each texel with enough points (`--min`, 4) takes the 90th percentile of their heights, lone spikes are dropped and the cloud's edge fades into the data. `--peaks` prints each summit beside its true height; `--dry` only reports. Run it after `sculpt.py` and before `lakes.py`. On a synthetic cloud (2.5 million points, shifted 30 m, turned 0.25°, tilted 0.12°, scaled 0.3%) it finds the turn, tilt and scale, and puts a tower 150 m taller within 10 m of its top.
- `blender/pond.py`: ponds on a plain the height map knows nothing of, with a dam round them, from a place's `ponds` in `bake.json` (metres right and ahead of the camera): `python3 -I blender/pond.py data ararat`. It writes them as the place's detailed survey, which `blender/prep.py` then takes for any other lake. A place with `"flora": "plain"` gets reeds (`reeds`), poplars and willows, and `gullies` cut in its cones; `snowline` leaves snow only from about that height up, `hazetop` keeps the haze low.
- `lakes.py`: lays every WorldCover lake flat at its own level so the water mirrors the mountains. Long water that falls (a river) is left alone. Run it after `sculpt.py`.
- `buildings.py`: the real buildings and streets of a village, for Switzerland. It takes swissBUILDINGS3D 2.0 sheets (DXF, from data.geo.admin.ch, collection `ch.swisstopo.swissbuildings3d_2`) and, if given, the roads of swissTLM3D (`swissTLM3D_TLM_STRASSE.shp` from the national shapefile archive): `python3 -I buildings.py data/matterhorn data/matterhorn 1348-11.dxf 1348-12.dxf --box 45.995,7.735,46.035,7.770 --roads swissTLM3D_TLM_STRASSE.shp`. It writes `NAME-bld.png` (roof heights and the distance to the nearest wall, every 0.5 m), `NAME-bld2.png` (each building's foot and its way, from its walls), `NAME-lane.png` (streets as wide as their class, paths, and yards between houses) and `NAME-bld.json`. Each building is set on the renderer's own ground at its lowest corner. Where these exist the renderer draws them instead of the invented houses and streets; `bld=0` turns them off.
- `probe.py`: compares summit heights from Terrain Tiles and Copernicus GLO-30 with the real heights. Use it to judge a place before choosing it.
- `shoot.js`: opens a page from `web/` and saves the canvas. `PAGE` picks the page (`terrain.html` by default) and `PORT` picks the server port.
- `web/terrain.html`: the renderer. `web/tex/` holds its facade textures, cut from photographs on Wikimedia Commons; `web/tex/ATTRIBUTION.md` names each source. Those textures are shared under their sources' licences (CC BY-SA 4.0 for the derived ones); the code is not affected.
- `flakes.py`: the shapes of the falling snowflakes, clumps of crystals drawn from the side, into `app/src/main/assets/flakes.png` for the phone's shader.
- `look.py`: the look laid over a baked frame: `python3 -I look.py FRAME.png DEPTH.png OUT.png`.
- `stars.py`: the night sky Blender's frames stand under, from d3-celestial's catalogue: every star to magnitude 8 in its place and colour, and the Milky Way. It writes `blender/stars/sky.npz`; `blender/scene.py` turns it to a December evening over the view.
- `bake.py` with `bake.json`: a place's frames for the app in one go: `python3 -I bake.py zermatt`. `bake.json` holds each place's view and the light of each time of day. It renders the five times (and each again with fresh snow on the trees where the place has trees) and the depth map, two browsers at a time, into `data/bake/PLACE/`; then the realistic look, and the copy into `app/src/main/assets/frames/`. A frame whose query and renderer have not changed is kept, so a stopped bake picks up where it was; one whose browser lost the WebGL context is rendered once more. `--draft` renders at half size without antialiasing and leaves the app alone; `--only day,day-snowy` takes some frames. A full bake of Zermatt takes about eight hours on SwiftShader.
- `watch.py`: bakes on request on a computer left running; see "Baking on request".
- `preview.py`: the live wallpaper in a browser, the phone's own shader from `Parallax.kt` over the app's frames: `python3 -I preview.py data/preview.html`. With `--shots PREFIX QUERY...` it also saves the phone's screen for each query (`scene`, `stage`, `clouds`, `fog`, `snow`, `t`), so a change to the live shader can be seen without a phone: `python3 -I preview.py data/p.html --shots data/clouds "scene=2&stage=2&clouds=0.55&t=100"`.
- `qa.py`: looks for the artifacts that crept into bakes before: thin spikes out of the skyline or out of the ground (from the depth map), a rim of light or shade along the skyline, colour in a cloud plan where the deck is clear, and what moved since a revision (`--against HEAD` by default). `python3 -I qa.py riffelsee` prints a line per finding and boxes them in `data/qa/PLACE.jpg`; `bake.py` runs it at the end. What is really there, a summit or a hut on a ridge, goes into the place's `qaKnown` in `bake.json`.
- `lab.py`: a quick look at the cloud deck on the phone without a bake: `python3 -I lab.py riffelsee:twilight zermatt:evening`. It renders the deck's plans small with `cloudtex=1`, which compiles only the sky and the clouds (under a minute on SwiftShader), lays them over the app's clear frames in the phone's shader (`preview.py --plans`), and puts the screens' upper halves side by side in `data/lab/lab.jpg`. The app's assets are left alone.
- `pose.py`: finds where a photograph was taken from and how, from its skyline alone: `python3 -I pose.py data matterhorn PHOTO.jpg LAT LON --above 1.7`. It searches round LAT LON (`--radius`, `--step`) for the place, heading, tilt, roll and field of view (`--fov 10,80`) that lay the height map's horizon (with `detail.py`'s survey where there is one, the earth's curve as the renderer takes it) on the photo's, and prints them, the miss by fifths of the frame, and the terrain.html query for the view; `--out` draws both skylines on the photo. Ground nearer than `--near` (100 m) is left out: the height map is too coarse there. On a frame of the Riffelsee it finds the camera within 3 m and the field of view within 0.2°. A photo needs a clear sky over its skyline.
- `skyline.py`: lays a photograph's skyline on a render's and says where they part, in render pixels: `python3 -I skyline.py PHOTO.jpg RENDER.png OUT.png [x0 x1]`. It finds the scale and shift that fit best over the columns x0..x1 (shares of the width), prints the error by fifths of the frame, and draws both lines on the render (red the photo, green the render). Use it to check the data's ridges against photos from a known place.

## Baking on a Windows computer

On a graphics card a frame takes minutes instead of the hour SwiftShader needs. Once, in this folder:

```
winget install OpenJS.NodeJS.LTS
winget install Python.Python.3.12
```

Then in a new terminal, so the new PATH holds:

```
npm install
npx playwright install chromium
py -3.12 -I -m pip install numpy pillow scipy
```

`npx playwright install chromium` downloads Playwright's own Chromium into its cache (`%LOCALAPPDATA%\ms-playwright`); Chrome is not needed and nothing is installed system-wide. Put the place's files in `data\` (`matterhorn.png`, `matterhorn-color.png` and the rest), then:

```
py -3.12 -I bake.py zermatt --gpu
```

Each frame's log (`data\bake\zermatt\day.png.log`) names the card it was drawn on; if the browser gets no card, shoot.js stops and says so rather than falling back to the processor The bake prints it too. On a laptop with two cards the browser asks for the faster one; if it still names the built-in Intel or AMD, add Playwright's `chrome.exe` (under `%LOCALAPPDATA%\ms-playwright\chromium-*\chrome-win64\`) in Windows Settings, System, Display, Graphics, as High performance.

The browser keeps its profile in `data\chrome-gpu-8765`, and with it the compiled shader: only the first frame after a change to the renderer waits for the compiler. The browser draws through Vulkan, which hands the shader to the card's own driver: Direct3D's compiler stalls on a shader this size, and OpenGL lost the context on a laptop's NVIDIA card. `$env:ANGLE="d3d11"` (or `"gl"`) before the bake tries another. On an RTX 4070 Laptop the first frame, compiler included, takes under two minutes.

### Photogrammetry

`commons.py` and `sfm.py` make the point cloud `mvs.py` takes: photos of a massif from many places, turned by COLMAP into a cloud of points on its faces, set on the earth by where the photos were taken. Once, on the computer with the NVIDIA card: unpack COLMAP's Windows release with CUDA (`COLMAP-*-windows-cuda.zip` from github.com/colmap/colmap/releases) to, say, `C:\colmap`. Then:

```
py -3.12 -I commons.py photos\fitzroy "Mount Fitz Roy" "Fitz Roy massif" "Cerro Torre" "Laguna de los Tres"
py -3.12 -I sfm.py data fitzroy photos\fitzroy --colmap C:\colmap\COLMAP.bat --sparse
py -3.12 -I sfm.py data fitzroy photos\fitzroy --colmap C:\colmap\COLMAP.bat
```

`commons.py` takes a category's free-licence originals (2000 px and more) with their authors and licences (`sources.csv`) and, where Commons knows where the camera stood, its place (`refs.csv`). Your own photos go in the same folder; phones' GPS is read from the EXIF, so send them as files, not through a messenger that strips it. `--sparse` stops after the cameras: a quick look at how many photos joined up (`DATA/NAME-sparse.ply`). The full run measures the depth of every pixel on the card, an hour or more for a hundred photos, and writes `data/fitzroy-mvs.ply`; bring that file here for `mvs.py`. COLMAP's work stays in `data/sfm/fitzroy/` and can be deleted. Which photos to take: `docs/fitzroy-photos.md`.

### Baking on request

`watch.py` leaves that computer to bake on its own: `py -3.12 -I watch.py`. Every minute it fetches the working branch, and when the branch's `bake-request.json` carries a new `id` it renders what that asks for, a place as `bake.py` bakes it or frames with their own queries, and pushes the result as a single commit with no history to the branch `bake-results` (`result.json` holds the log). Only `web/` and `bake.json` are taken from the branch, and they run in the browser; the Python that runs is the folder's own, which only a `git pull` by hand changes. `--cpu` tries it without a card.

## Renderer parameters

| param | meaning |
|---|---|
| `dem` | place name in `data/` |
| `w`, `h` | frame size |
| `ss` | supersampling: `ss`² jittered passes, averaged |
| `aa` | antialiasing where it shows: after the first pass, pixels whose brightness jumps against a neighbour (and those next to them) get `aa` samples in all. `aa=6` costs about half a frame more, `ss=2` three frames more. `aat` is the jump, 0..255 (default 10). |
| `view` | camera: lat, lon, metres above ground |
| `look` | aim point: lat, lon, metres relative to the ground there |
| `alt`, `lookalt` | camera and aim heights in metres above sea level, instead of above the ground. Use them with `detail.py`, whose ground can be metres off the base heights. |
| `fov` | horizontal field of view, degrees |
| `sunaz`, `sunel` | sun azimuth from north, clockwise, and elevation, in degrees. Below −6° the moon takes over. |
| `exp` | exposure on top of the automatic exposure |
| `moon` | the moon's light as a share of the sun's (default 0.0025); it shines once the sun is 6° down |
| `haze` | aerosol amount: 1 is clear mountain air, 2–3 a golden evening |
| `clouds`, `cloudalt` | cloud cover 0..1 and the layer height. The layer height defaults to 2500 m above the camera. |
| `fog`, `fogtop` | valley cloud: density, and the top of the layer in metres above sea level |
| `hs` | house style where `buildings.py` has run: 0 the first look, 1 Valais chalets, 2 chalets and hotels by real height, 3 chalets as photographed, 4 (the frames) four kinds from photographed walls: old log chalets in dark brown, newer ones in honey boards over whitewash, plastered houses, stone; with solid eaves and balconies |
| `near` | the half metre ground of `near.py` with this tag |
| `tsnow` | snow on the trees, 0..1: 1 just after a snowfall (the tiers white, dark beneath), 0.5 a day on (the rims), 0 shaken off |
| `strip` | rows drawn per call (default 32); fewer keeps each call short on a software GPU |
| `bld` | `0` leaves out the real buildings and streets of `buildings.py` and draws invented ones |
| `ortho` | `0` leaves out `ortho.py`'s 2 m ground colour: the satellite's alone |
| `canopy` | `0` leaves out `canopy.py`'s lidar trees: invented ones where the land cover says wood |
| `snow` | snow line for fresh snow, in metres. By default only snow and ice from the land cover are used. |
| `wind` | waves on water: 1 a breeze, 0.1 nearly a mirror. Small lakes from `detail.py` are always calm. |
| `lights` | lit windows in the village, 0..1. Where `buildings.py` has run, the houses and streets are the real ones: walls plumb under each roof edge, the roofs as surveyed, windows only where a whole one fits on a flat stretch of wall, the streets of swissTLM3D cleared to asphalt in places, paths of trodden snow, lamps along the streets. Elsewhere houses stand wherever the land cover map says built-up, one plot in 20 m, some empty: each on a level pad, turned along the slope, its stone basement showing downhill; a stone ground floor, weathered larch above (sun-burnt near black to silver grey), a low gable roof with 1.2 m eaves and their shadow, a chimney, snow on the roof; windows in a whole number along each wall, framed, the sky in the glass; balconies on the wooden floors; the snow darker at the foot of the walls. Streets run between the plots, main ones every 60 m and lanes every 100 m, trodden grey snow in ruts and cleared asphalt here and there; at night lamps along them light pools on the ground. At night each window is lit or dark as a whole. |
| `depth` | `depth=1` writes the distance instead of the colour: disparity 10/t (1 at 10 m, 0 for the sky) in 16 bits, red the high byte and green the low; still water gives the distance its mirror shows, and blue marks it. Bake it beside each frame for parallax on the phone. |
| `ridge` | a far ridge towards the sun, outside the data: `height,distance` in metres. It hides a low sun from everything below its line of sight, so at sunrise only the summit glows. Matterhorn from the east: `4200,18000`. |
| `beds` | 1 (default) layered rock with ledges, as in the Alps; 0 massive granite, as at Fitz Roy |
| `zone` | metres the mountain belts sit above the Alps' (default 0): pines among the spruces from 1800 m, grass to 2600 m without land cover, lichen to 3400 m. Higher for a drier or more southern range. |
| `moraine` | the band of gentle ground strewn with knolls and boulders, from,to in metres (default `2600,3000`, Zermatt's); `0,0` for none |
| `water` | the water's own colour under its reflection, r,g,b (default `.02,.03,.035`, a clear alpine lake); a plain's ponds are greener and murkier |
| `seed` | varies clouds, fog and grain |
| `nocolor` | ignore the satellite colour |

### How it draws

- **Atmosphere.** Rayleigh, Mie and ozone over a round earth, with an isotropic term for multiple scattering. The sky goes into a small table first. The same integral gives the aerial perspective, so sunsets, haze and twilight follow from physics. Exposure is set from the sky's brightness, like a camera.
- **Relief.** The data, then detail it does not have:
  - an unsharp mask on the heights, at two radii, which gives back crests the data smoothed away;
  - gullies that run down the slope and branch, after clayjohn's eroded-terrain noise;
  - tilted rock beds that form ledges and walls;
  - blocks, cracks and fine grain;
  - smooth drifts under snow;
  - a moraine on gentle ground between 2600 and 3000 m, off the water: low knolls and boulders of grey gneiss, snow on their tops, rock on their sides and on the wind-scoured crowns.
- **Surfaces.** Land cover chooses the material. The satellite gives each one its hue, with the shading of the satellite's own sun divided out. Procedural texture gives detail: rock beds, water streaks, lichen, scree, grass clumps, and a small-scale normal for the light only.
- **Snow.** Snow lies where it can: on gentle ground, more on shady faces and in hollows. Shadows in it stay soft and blue, and it glitters up close.
- **Trees.** Within about 1 km, trees are solids: tiers of drooping branches, a ragged outline, a trunk. They cast shade on each other and on the ground, and light comes through them when the sun is behind. Further off, the forest is a rough canopy in the heights. After a snowfall (`tsnow`) snow lies in clumps on the upper sides of the tiers, and specks it over the far forest's crowns.
- **Water.** Lakes are flat. Waves fade into a mirror with distance. A reflection ray marches the terrain. On top come Fresnel, the lake's own colour from the satellite (milky turquoise for glacial lakes), shallows near the shore, and the sun's path.
- **Weather and light.** Clouds cast shadows on the land. Valley fog has a billowing top lit from above and shadowed by the mountains.
- **Night and tone.** Stars (a few hundred in view, most faint, white to blue to orange, only where the sky is dark), the moon opposite the sun, and a blue night vision for the eye. AgX tone mapping.

## The look (`look.py`)

Laid over every baked frame before it goes into the app: clarity, a polariser that deepens clear blue sky and its reflection, a little vibrance, a faint bloom and grain. The app's own colour looks (`grade` in `Parallax.kt`) come on top, live.

## Views matched to photos

Riffelsee, Matterhorn (detail from `detail.py data matterhorn 45.981 7.705 5200 3`, the near ground from `near.py data matterhorn riffel 45.983381 7.762643 1000`); the lake is 2756.6 m in the survey:
```
dem=matterhorn&w=480&h=900&fov=24&view=45.983381,7.762643,0&alt=2758.4&look=45.9763,7.6586,0&lookalt=3208&wind=0.1&snow=2650&near=riffel
  day:     &sunaz=100&sunel=38&haze=0.5&exp=0.85
  sunrise: &sunaz=80&sunel=0.3&ridge=4200,18000&haze=1.3&clouds=0.45&cloudalt=6000
  evening: &sunaz=262&sunel=0.8&haze=1.8&clouds=0.5&cloudalt=6000&exp=0.85   (the sun just behind the mountain)
  twilight: &sunaz=240&sunel=-4.5&haze=0.6
  night:   &sunaz=240&sunel=-18&haze=0.4&moon=0.006
```
The camera stands 20 m out over the water, so the foreground is the lake, not the shore at its feet. `snow=2650` lies just below the lake, so the shores are white: a winter (or early-summer) look. For summer, lift it above the camera, e.g. `snow=3000`.
Fitz Roy from the plateau east of El Chaltén, over the forest (day; sunrise: `sunaz=118&sunel=-0.4&ridge=1300,40000&haze=1.4&clouds=0.5&cloudalt=4200`):
```
dem=fitzroy&w=480&h=900&fov=16&view=-49.2918,-72.8304,0&alt=960&look=-49.2728,-73.0464,0&lookalt=1330&snow=1700&beds=0&sunaz=60&sunel=30&haze=0.8&clouds=0.3&cloudalt=4500
```
Matterhorn from the north end of Zermatt in winter, over the village (the near ground from `near.py data matterhorn zermatt 46.0250 7.7543 1000`). The camera is the same for all five; each is baked again with `tsnow=1` for the snowy trees:
```
dem=matterhorn&w=480&h=900&fov=24&view=46.0250,7.7543,2&alt=1650&look=45.9763,7.6586,0&lookalt=2300&snow=1300&hs=4&near=zermatt
```
- day: `sunaz=165&sunel=20&haze=0.6&exp=0.85`
- sunrise, only the top lit (from Zermatt the evening sun is behind the mountain): `sunaz=105&sunel=0.5&ridge=4150,20000&haze=1.0&clouds=0.3&cloudalt=6000&lights=0.5`
- evening, the sun just set behind the mountain, the clouds lit from below: `sunaz=228&sunel=-1&haze=0.8&clouds=0.55&cloudalt=5500&lights=0.8`
- twilight, the blue hour as in photos of the lit village: `sunaz=240&sunel=-4.5&haze=0.6&lights=1&exp=1.45`
- night, under the stars and a bright moon: `sunaz=240&sunel=-18&haze=0.4&lights=1&moon=0.006`

Laguna de los Tres, Fitz Roy (`prep.sh fitzroy -49.285 -72.99 13000 14 1,2`, then `sculpt.py` with `peaks/fitzroy.txt`, then `lakes.py`):
```
dem=fitzroy&w=480&h=900&fov=36&view=-49.2782,-72.9872,0&alt=1215&look=-49.2728,-73.0464,0&lookalt=1737&snow=1900&beds=0&wind=0.25
  day:     &sunaz=70&sunel=32&haze=0.6
  sunrise: &sunaz=118&sunel=1.5&haze=1.4&clouds=0.35&cloudalt=4500
```

## Data quality, Dec 2026

Summit height in the data against the real height (`probe.py`). Terrain Tiles is as good as or better than Copernicus almost everywhere.

| good: within ~60 m | weak |
|---|---|
| Mont Blanc −16, Grossglockner −5, Rainier +1, Grand Teton −2, Half Dome +2, Denali −23, Aoraki/Cook +14, Elbrus −10, Ushba −59, Fuji −16, Kilimanjaro −8, Aconcagua −15, K2 −36, Robson −5, Assiniboine −43, Eiger +73 | Matterhorn −124, Jungfrau −95, Everest −100, Ama Dablam −142, Machapuchare −127, Tre Cime −179, Cerro Torre −251, Fitz Roy −537 |

With `detail.py` the Matterhorn comes out at 4477 m (real 4478) and keeps its true summit shape. Fitz Roy and the Torres are 140–550 m short in Terrain Tiles and in Copernicus alike; `sculpt.py` with `peaks/fitzroy.txt` puts them back. Other 1–2 m surveys that could feed it later: USGS 3DEP 1 m lidar (Rainier, Tetons), LINZ in New Zealand (Aoraki/Cook).

Even good data is about 6–7 m per pixel. A viewpoint works best when its nearest ground is a few hundred metres away, or when the foreground is water or forest. Bare ground a few metres from the camera looks blurred.

## Licences of the data

- Terrain Tiles: open data from many sources (SRTM, GMTED, national surveys). See the attribution list of the Terrain Tiles dataset on the AWS Open Data registry.
- ESA WorldCover: © ESA WorldCover project 2021, CC BY 4.0.
- swissALTI3D: © swisstopo, free geodata (OGD), attribution required.
- swissBUILDINGS3D 2.0 and swissTLM3D (buildings, streets): © swisstopo, free geodata (OGD), attribution required.
- SWISSIMAGE (ground colour) and swissSURFACE3D (trees): © swisstopo, free geodata (OGD), attribution required.
- Sentinel-2: contains modified Copernicus Sentinel data, free and open.
- Photos from Wikimedia Commons (`commons.py`): only measured, never shipped; each one's author and licence stay in `sources.csv` beside it.

## Camera moves on the phone

A baked frame plus its depth map is enough for small camera moves without rendering the mountains again: a pixel at disparity v moves to (p - f·T.xy·v/10) / (1 - T.z·v/10) when the camera moves by T metres. `web/parallax.html` tries it with the app's own shader, built in with `FRAG` and `SCENES` at the top of the script: three states (screen off: a dim silhouette from further back; lock; home), a smooth step in when the phone unlocks, a slow breathing at rest, a glow around the brightest light (`GLOW`, drawn once a frame of the day), a turn with parallax when swiping home screens, and depth of field from the same map (the lock screen focused on the peak, sharpening on unlock; a tap moves the focus), with vignette and grain. The same shader adds the life: ripples on the water the depth map's blue marks (`horizon` is the lake's mirror line), a flow that drifts the sky, a band of mist (`Mist` in `Places.kt`), glitter, twinkling points and falling snow in sheets by distance; then the weather (`weather`: clouds on a plane over the land, mirrored in the lake, the flat light under an overcast, fog by distance) and the colour look (`grade`).

