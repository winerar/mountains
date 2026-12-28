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

The frames are in `app/src/main/assets/frames/`: `PLACE-day.jpg`, `PLACE-overcast.jpg`, `PLACE-overcastsunrise.jpg` and `PLACE-overcastevening.jpg` (the day, the sunrise and the evening with no sun on the land, shown when clouds close the sky; their sky is the clear frame's), `PLACE-sunrise.jpg`, `PLACE-evening.jpg`, `PLACE-twilight.jpg`, `PLACE-night.jpg` and one `PLACE-depth.png` they share (its blue marks still water, for the ripples); Zermatt also has `zermatt-TIME-snowy.jpg`, the same frame with fresh snow on the trees, which the phone mixes in after a snowfall and lets fade over a day or two, and `zermatt-storm.jpg`, a noon so dark with snow or fog that the lights are on, all 1440×2400, 43.3° high unless `Places.kt` gives the place its own `vfov` (Ararat's is a longer lens, Fitz Roy's a wider one), graded `realistic`; the day frames have their highlights lifted so sunlit snow is near white. The views and the light are in `bake.json`.

The tools started in `cube-launcher` under `tools/terrain`; their history came along. Data and renders go to `data/`, which git ignores.

## Needs

- Python 3 with `numpy`, `pillow`, `rasterio` and `mgrs`:
  ```
  pip install numpy pillow rasterio mgrs
  ```
- For `buildings.py` also `ezdxf`, `pyproj`, `scipy`, `shapely` and `pyogrio`.
- Blender 5 or later (`bake.py` finds it under Program Files, by the variable `BLENDER`, or on the path).
- For `preview.py` alone: Node with `playwright` and its Chromium.
- Behind a proxy with its own CA, set `CURL_CA_BUNDLE` for GDAL.

## A place, step by step

```
./prep.sh matterhorn 45.9763 7.6586 13000 14 8,9   # name lat lon radius_m zoom months
python3 -I bake.py zermatt --draft --only day      # a place of bake.json, half size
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
- `sculpt.py`: gives back towers the data cut off, at their true heights, shaped from photos: flat granite faces, almost vertical walls from the foot up, then the faces close into the summit; an ice mushroom on top where asked. Towers come from a list like `peaks/fitzroy.txt` (top, foot, plan size and turn, where the faces start to close, rime); each stands where the list says, so take positions from OpenStreetMap's peaks: where the data cut a tower off, its own highest point can be hundreds of metres away. It also writes `NAME-rock.png` (red: bare granite, green: summit ice), which the renderer paints as warm pale stone with dark streaks down the cracks and keeps free of snow. It keeps the data as `NAME-raw.png` and starts from it each run.
- `ortho.py`: the ground's colour at 2 m from swisstopo's SWISSIMAGE, in place of the satellite's 13 m: `python3 -I ortho.py data matterhorn 45.95,7.63,46.04,7.80`. It brings the photo to the satellite's colours (a gain and an offset per channel, fitted where both see the same ground), keeps the satellite's colour where the flight's shadows lie (a north face's ice would read as dark rock), and fades out over 100 m at its edge. Writes `NAME-ortho.png` (alpha: how much of the photo to take) and `NAME-ortho.json`; `ortho=0` turns it off.
- `canopy.py`: every tree where it stands, from swisstopo's lidar: swissSURFACE3D less swissALTI3D gives each tree's height, and a top that falls away on every side is a tree's (a roof's ridge runs level one way; footprints from `buildings.py` are left out). One tree to each of the renderer's 4.2 m cells, the tallest; and how much of each cell the crowns cover, which sets the woods' density from afar: `python3 -I canopy.py data matterhorn 45.985,7.70,46.035,7.79` (87 000 trees round Zermatt, median 17 m). Writes `NAME-canopy.png` and `NAME-canopy.json`; `canopy=0` turns it off.
- `mvs.py`: lays a photogrammetry point cloud (from `sfm.py`) into the height map, for towers and walls the open data cuts off: `python3 -I mvs.py data fitzroy --peaks peaks/fitzroy.txt`. It first fits the cloud onto the data's own open slopes (a shift, a turn and tilt, a scale: GPS puts it tens of metres out), then each texel with enough points (`--min`, 4) takes the 90th percentile of their heights, lone spikes are dropped and the cloud's edge fades into the data. `--peaks` prints each summit beside its true height; `--dry` only reports. Run it after `sculpt.py` and before `lakes.py`. On a synthetic cloud (2.5 million points, shifted 30 m, turned 0.25°, tilted 0.12°, scaled 0.3%) it finds the turn, tilt and scale, and puts a tower 150 m taller within 10 m of its top.
- `blender/pond.py`: ponds on a plain the height map knows nothing of, with a dam round them, from a place's `ponds` in `bake.json` (metres right and ahead of the camera): `python3 -I blender/pond.py data ararat`. It writes them as the place's detailed survey, which `blender/prep.py` then takes for any other lake. A place with `"flora": "plain"` gets reeds (`reeds`), poplars and willows; `snowline` leaves snow only from about that height up, `hazetop` keeps the haze low.
- `blender/tarn.py`: a mountain lake from its OpenStreetMap outline, its beach, and the runnels, crags and scree of the slopes round it, where the height map has only 30 m a sample, from a place's `tarn` in `bake.json`: `python3 -I blender/tarn.py data fitzroy`, before `prep.py`. Where `data/NAME-photo.npz` has the slopes measured from photographs (heights and the rock's colour), they are that instead.
- `lakes.py`: lays every WorldCover lake flat at its own level so the water mirrors the mountains. Long water that falls (a river) is left alone. Run it after `sculpt.py`.
- `buildings.py`: the real buildings and streets of a village, for Switzerland. It takes swissBUILDINGS3D 2.0 sheets (DXF, from data.geo.admin.ch, collection `ch.swisstopo.swissbuildings3d_2`) and, if given, the roads of swissTLM3D (`swissTLM3D_TLM_STRASSE.shp` from the national shapefile archive): `python3 -I buildings.py data/matterhorn data/matterhorn 1348-11.dxf 1348-12.dxf --box 45.995,7.735,46.035,7.770 --roads swissTLM3D_TLM_STRASSE.shp`. It writes `NAME-bld.png` (roof heights and the distance to the nearest wall, every 0.5 m), `NAME-bld2.png` (each building's foot and its way, from its walls), `NAME-lane.png` (streets as wide as their class, paths, and yards between houses) and `NAME-bld.json`. Each building is set on the renderer's own ground at its lowest corner. Where these exist the renderer draws them instead of the invented houses and streets; `bld=0` turns them off.
- `probe.py`: compares summit heights from Terrain Tiles and Copernicus GLO-30 with the real heights. Use it to judge a place before choosing it.
- `blender/`: the renderer. `prep.py` makes a scene of a place's data, `scene.py` draws it with Cycles, `clouds.py` models and lights the cloud deck and `plan.py` makes the phone's plan of it. `blender/tex/` holds its textures and scanned rocks, `blender/tex/ATTRIBUTION.md` names each source (window.png and rail.png are shared under CC BY-SA 4.0; the code is not affected).
- `copernicus.py`: heights from Copernicus GLO-90 and SRTM (30 m) in place of the tiles', where the tiles have holes: `python3 -I copernicus.py data ararat`, after `dem.py` and before `sculpt.py`.
- `flakes.py`: the shapes of the falling snowflakes, clumps of crystals drawn from the side, into `app/src/main/assets/flakes.png` for the phone's shader.
- `blender/fog.py`: three banks of fog from the side, drawn once by Cycles into `app/src/main/assets/fog.png`; the shader lets them drift at three distances.
- `look.py`: the look laid over a baked frame: `python3 -I look.py FRAME.png DEPTH.png OUT.png`.
- `stars.py`: the night sky Blender's frames stand under, from d3-celestial's catalogue: every star to magnitude 8 in its place and colour, and the Milky Way. It writes `blender/stars/sky.npz`; `blender/scene.py` turns it to a December evening over the view.
- `bake.py` with `bake.json`: a place's frames for the app in one go: `python3 -I bake.py zermatt`. `bake.json` holds each place's view and the light of each time of day. Blender draws the depth map, the times (and each again with fresh snow on the trees where the place has trees) and the cloud plans into `data/bake/PLACE/`; then come the realistic look and the copy into `app/src/main/assets/frames/`. A frame whose options, scripts and data have not changed is kept, so a stopped bake picks up where it was. `--draft` renders at half size and leaves the app alone; `--only day,day-snowy` takes some frames.
- `watch.py`: bakes on request on a computer left running; see "Baking on request".
- `preview.py`: the live wallpaper in a browser, the phone's own shader from `Parallax.kt` over the app's frames: `python3 -I preview.py data/preview.html`. With `--shots PREFIX QUERY...` it also saves the phone's screen for each query (`scene`, `stage`, `clouds`, `fog`, `snow`, `t`), so a change to the live shader can be seen without a phone: `python3 -I preview.py data/p.html --shots data/clouds "scene=2&stage=2&clouds=0.55&t=100"`.
- `qa.py`: looks for the artifacts that crept into bakes before: thin spikes out of the skyline or out of the ground (from the depth map), a rim of light or shade along the skyline, colour in a cloud plan where the deck is clear, and what moved since a revision (`--against HEAD` by default). `python3 -I qa.py riffelsee` prints a line per finding and boxes them in `data/qa/PLACE.jpg`; `bake.py` runs it at the end. What is really there, a summit or a hut on a ridge, goes into the place's `qaKnown` in `bake.json`.
- `pose.py`: finds where a photograph was taken from and how, from its skyline alone: `python3 -I pose.py data matterhorn PHOTO.jpg LAT LON --above 1.7`. It searches round LAT LON (`--radius`, `--step`) for the place, heading, tilt, roll and field of view (`--fov 10,80`) that lay the height map's horizon (with `detail.py`'s survey where there is one, the earth's curve as the renderer takes it) on the photo's, and prints them, the miss by fifths of the frame, and the view as `bake.json` has it; `--out` draws both skylines on the photo. Ground nearer than `--near` (100 m) is left out: the height map is too coarse there. On a frame of the Riffelsee it finds the camera within 3 m and the field of view within 0.2°. A photo needs a clear sky over its skyline.
- `skyline.py`: lays a photograph's skyline on a render's and says where they part, in render pixels: `python3 -I skyline.py PHOTO.jpg RENDER.png OUT.png [x0 x1]`. It finds the scale and shift that fit best over the columns x0..x1 (shares of the width), prints the error by fifths of the frame, and draws both lines on the render (red the photo, green the render). Use it to check the data's ridges against photos from a known place.

## Baking on a Windows computer

Install Blender (blender.org, 5.3 or later) and Python, then in a new terminal, in this folder:

```
winget install Python.Python.3.12
py -3.12 -I -m pip install numpy pillow scipy
```

Put the place's files in `data\` (`matterhorn.png`, `matterhorn-color.png` and the rest), then:

```
py -3.12 -I bake.py zermatt
```

Each frame's log (`data\bake\zermatt\day.png.log`) names the card it was drawn on.

### Photogrammetry

`commons.py` and `sfm.py` make the point cloud `mvs.py` takes: photos of a massif from many places, turned by COLMAP into a cloud of points on its faces, set on the earth by where the photos were taken. Once, on the computer with the NVIDIA card: unpack COLMAP's Windows release with CUDA (`COLMAP-*-windows-cuda.zip` from github.com/colmap/colmap/releases) to, say, `C:\colmap`. Then:

```
py -3.12 -I commons.py photos\fitzroy "Mount Fitz Roy" "Fitz Roy massif" "Cerro Torre" "Laguna de los Tres"
py -3.12 -I sfm.py data fitzroy photos\fitzroy --colmap C:\colmap\COLMAP.bat --sparse
py -3.12 -I sfm.py data fitzroy photos\fitzroy --colmap C:\colmap\COLMAP.bat
```

`commons.py` takes a category's free-licence originals (2000 px and more) with their authors and licences (`sources.csv`) and, where Commons knows where the camera stood, its place (`refs.csv`). Your own photos go in the same folder; phones' GPS is read from the EXIF, so send them as files, not through a messenger that strips it. `--sparse` stops after the cameras: a quick look at how many photos joined up (`DATA/NAME-sparse.ply`). The full run measures the depth of every pixel on the card, an hour or more for a hundred photos, and writes `data/fitzroy-mvs.ply`; bring that file here for `mvs.py`. COLMAP's work stays in `data/sfm/fitzroy/` and can be deleted. Which photos to take: `docs/fitzroy-photos.md`.

### Baking on request

`watch.py` leaves that computer to bake on its own: `py -3.12 -I watch.py`. Every minute it fetches the working branch, and when the branch's `bake-request.json` carries a new `id` it renders what that asks for, a place as `bake.py` bakes it or single frames of one, and pushes the result as a single commit with no history to the branch `bake-results` (`result.json` holds the log). `blender/` and `bake.json` are taken from the branch; the Python beside them is the folder's own, which a `git pull` changes, by hand or by `keep.py`.

## A place's view and light (`bake.json`)

`view`:

| param | meaning |
|---|---|
| `dem` | place name in `data/` |
| `view` | camera: lat, lon, metres above ground |
| `look` | aim point: lat, lon, metres relative to the ground there |
| `alt`, `lookalt` | camera and aim heights in metres above sea level, instead of above the ground |
| `fov` | horizontal field of view, degrees |
| `near` | the half metre ground of `near.py` with this tag |
| `snowcover` | `1` lays `drift.py`'s snow on it |

`times`, one line for each time of day:

| param | meaning |
|---|---|
| `sunaz`, `sunel` | sun azimuth from north, clockwise, and elevation, in degrees. Below −6° the moon takes over. |
| `haze` | aerosol amount: 1 is clear mountain air, 2–3 a golden evening |
| `moon` | the moon's light as a share of the sun's (default 0.0025) |
| `ridge` | a far ridge towards the sun, outside the data: `height,distance` in metres. It hides a low sun from everything below its line of sight, so at sunrise only the summit glows |
| `lights` | lit windows in the village, 0..1 |
| `overcast` | `1`: no sun on the land, under a closed deck of clouds |

`blender` holds what `scene.py` takes besides: see the head of `bake.py`.

## The look (`look.py`)

Laid over every baked frame before it goes into the app: clarity, a polariser that deepens clear blue sky and its reflection, a little vibrance, a faint bloom and grain. The app's own colour looks (`grade` in `Parallax.kt`) come on top, live.

## Views

The Riffelsee stands on `detail.py data matterhorn 45.981 7.705 5200 3` and `near.py data matterhorn riffel 45.983381 7.762643 1000`; the lake is 2756.6 m in the survey, and the camera 20 m out over it, so the foreground is the lake and not the shore at its feet. Zermatt, from the north end of the village, stands on `near.py data matterhorn zermatt 46.0250 7.7543 1000`. Ararat is seen from the Armash ponds: `docs/ararat-plan.md`. For Fitz Roy the data is `prep.sh fitzroy -49.285 -72.99 13000 14 1,2`, then `sculpt.py` with `peaks/fitzroy.txt`, then `lakes.py`; its view is `view=-49.2918,-72.8304,0&alt=960&look=-49.2728,-73.0464,0&lookalt=1330&fov=16` from the plateau east of El Chaltén, or, as the app has it, from the east shore of the Laguna de los Tres: `docs/fitzroy-plan.md`.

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

