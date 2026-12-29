<p align="center"><img src="gui/icon.svg" width="72" alt=""></p>

# F828 RGBE

**Open the raws of the Sony DSC-F828, the camera with Sony's four-colour "emerald" sensor, in any raw app, with
calibrated colour.**

The F828 (2003) has an RGBE colour filter: red, green, blue and **emerald**, a blue-green. Its `.SRF` raws have four
colour planes, so DaVinci Resolve, RawTherapee and most raw libraries open them wrongly or not at all; only Adobe
Camera Raw handles them natively. This project converts them into standard **3-channel DNGs** that open everywhere,
with colour fitted to this camera, and documents how the fourth channel can and cannot be used.

### ▶ [Convert in your browser](https://alchemy-color.github.io/f828-rgbe/) — no installation, nothing is uploaded

### ⬇ [Download the app](https://github.com/alchemy-color/f828-rgbe/releases) — Mac, Windows, Linux (beta)

**Your photos stay on your computer.** The converter runs entirely in the page (or on your computer with the desktop app):
raws are never uploaded, and nothing about you or your photos is captured, stored or logged. No accounts, cookies,
analytics or trackers.

The sample raw DSC01867 (sunlit white walls, shot at −1 EV) with each embedded profile, rendered with the converter's
preview (within about 1 ΔE00 of Camera Raw) and its Auto exposure: +0.4 EV for Real, +1.7 for Calibrated:

| Real SOOC | Standard SOOC | Calibrated | Calibrated linear |
|---|---|---|---|
| ![Real SOOC](docs/img/DSC01867_dng_real.jpg "Real SOOC: the F828's own JPEG in Real colour mode") | ![Standard SOOC](docs/img/DSC01867_dng_standard.jpg "Standard SOOC: the F828's own JPEG in Standard mode, more contrast") | ![Calibrated](docs/img/DSC01867_dng_calibrated.jpg "Calibrated: measured colour, Camera Raw's default tone curve") | ![Calibrated linear](docs/img/DSC01867_dng_linear.jpg "Calibrated linear: measured colour, no tone curve (scene-linear, for grading)") |

<p align="center"><img src="docs/img/app.jpg" width="900" alt="The converter: photo, histogram, white balance, profile and lens settings, filmstrip" title="The online converter with the sample raw. The desktop app looks the same, with your folders on the left"></p>

## Features
- **Any raw app.** Bayer DNGs for Resolve, darktable and nearly everything else, or linear 3-channel DNGs for
  Camera Raw, Lightroom and LibRaw. Apps other than Camera Raw and Lightroom read the colour matrices, not the looks.
- **Looks like the SRF.** The four channels are mixed into Camera Raw's own colour space, so the DNG renders like the
  SRF does in Camera Raw.
- **Dual-illuminant profiles, embedded.** Every profile carries a tungsten (Std. A) and a daylight (D65) calibration,
  blended by the photo's colour temperature, so colour holds from tungsten to daylight. *Calibrated* (corrected on
  ColorChecker shots under daylight, a D50 LED and tungsten: ΔE00 1.5–2.7), *Calibrated linear* (scene-linear, for
  grading), and *Real* / *Standard SOOC*, fitted to the F828's own JPEG in those colour modes, with a colour table per
  light. The online preview shows the DNG through the chosen profile.
- **The profiles as files.** All four can be downloaded from the apps as `.dcp`, to switch between them in Camera Raw or
  Lightroom after converting ([how](#profiles-as-dcp-files)).
- **Sharp.** Emerald and green together carry the fine detail, on half of the pixels, as green does in an ordinary camera
  ([how](docs/TECHNICAL.md#3-the-converter-scriptsf828_to_3chpy)).
- **Lens fixes.** Chromatic aberration is corrected per sensor colour, purple fringing in the pixels, and
  distortion with a DNG instruction.
- **More highlight range than the SRF.** About 1 EV more before clipping in daylight, 0.4 EV under tungsten, where
  Camera Raw on the SRF flattens and fringes; shadows are the same ([Dynamic range](#dynamic-range)).
- **Real white balance.** The data is not white-balanced. Each DNG carries As Shot white balance and the dual-illuminant
  calibration, so presets and the temperature slider work in every app. The F828's own presets are matched; Temp and
  Tint sliders and a grey picker set your own, per photo, with copy / paste.
- **Neural denoise (optional).** The image is cleaned before it is written, so the DNG is clean in every app: by the F828's own
  4-channel network, or by darktable's RawNIND model at 1× with Sharpen at 0, where fine texture the model smooths away is put back. The start
  settings preserve most of the noise and texture. Separate **Luma**, **Chroma** and **Blotches** sliders
  (blotches: large soft patches of colour noise). Or use Adobe's: Bayer DNGs are ordinary mosaic raws, so Lightroom and Photoshop can run their
  AI **Denoise** (Enhance) on them, which Camera Raw greys out for the SRF (not on Linear 3ch DNGs either, which are
  already demosaiced).
- **Size 2× (optional), made for this sensor.** The **4-channel** upscaler is a small network trained for the F828: it reads all
  four raw colours, knows the sensor's noise at each ISO (64 to 800), and makes a clean 32 MP DNG in 5 to 10 seconds on an M1 Max. Denoise has its own
  settings at each size. Bayer files grow to 65 MB. **Before / after** compares the plain 8 MP picture with
  your denoise and upscale settings, up to 800 %; a tag shows which side is 1× and which is 2×.
- **Sharpen.** One slider, tuned for each size, ISO and denoise setting: edges and texture get crisper without
  halos, for a little more grain. It starts at 50. At 1× the picture is made by the 4-channel network at 2×, which denoises it too, and
  shrunk: much finer detail than an ordinary 8 MP conversion ([scores](docs/TECHNICAL.md#where-the-sliders-start-and-why)). Denoised or sharpened files also tell Camera Raw to sharpen less and to expect less noise; from 50 up, its default sharpening adds almost nothing.
- **Black and white.** A switch at the top of the panel saves true monochrome DNGs: one 16-bit channel, at 8 or 32 MP. A lens filter section (yellow, orange, red, green, or any mix) takes the place of white balance.
- **A simple app.** The preview runs on the graphics card, so sliders follow at once. Filmstrip, zoom, histogram, white
  balance picker, rotation, batch saving with progress, and file names that record every option. A visual **Help** page,
  and a **Tech** page with the sensor's curves, colour accuracy, dynamic range and lens measurements.

## Samples
<img src="docs/img/samples.jpg" width="900" alt="Before and after crops: chromatic aberration, purple fringing, sharpen, lens filter in black and white, denoise at three settings" title="Crops at 200 % of the 8 MP picture; the black and white pair is scaled down">

Distortion is corrected too: at the wide end the corners move by up to 34 pixels. The 2× upscale is shown [below](#from-four-colours-to-three-what-happens-to-the-detail).

### 2×, scaled back to 8 MP
<img src="docs/img/downscaled.jpg" width="820" alt="Two crops: plain 8 MP on the left, the 2x picture scaled back to 8 MP on the right" title="The sample raw at 200 %. Left: no denoise, no sharpening. Right: 2x with the starting settings, scaled back">

[The whole photo](docs/img/DSC01867_2x_to_1x.jpg) (8 MP JPEG): saved at 2× with the starting settings, rendered with Real SOOC, then halved
with Lanczos-3 in linear light. Of the five scalers compared, it kept the most detail with the least aliasing:

| Halving with | Detail kept (at ¾ of the finest) | False detail let in (at 1¼) | Edge overshoot |
|---|---|---|---|
| **Lanczos-3** | **88 %** | **12 %** | 8 % |
| Catmull-Rom (bicubic) | 76 % | 23 % | 5 % |
| Box (average of 4) | 83 % | 56 % | 0 % |
| Hamming | 75 % | 44 % | 0 % |
| Bilinear | 57 % | 17 % | 0 % |

### What Denoise does
Noise removed / fine texture kept, at 1× with Sharpen 50, against the plain conversion:

| Luma | ISO 64 | ISO 400 | ISO 800 |
|---|---|---|---|
| **25** (start) | −10 % / 95 % | −27 % / 94 % | −30 % / 91 % |
| 50 | −16 % / 94 % | −40 % / 89 % | −47 % / 85 % |
| 100 | −26 % / 91 % | −60 % / 80 % | −69 % / 73 % |

Brightness noise, from pairs of real F828 frames of the same subject (two subjects, five areas); texture is measured against averaged frames.
The plain conversion itself keeps 92–97 %.

F828 RGBE is free. If it's useful to you, you can buy me a coffee:

<a href="https://www.buymeacoffee.com/alchemycolor"><img src="https://img.buymeacoffee.com/button-api/?text=Buy%20me%20a%20coffee&emoji=&slug=alchemycolor&button_colour=FFDD00&font_colour=000000&font_family=Cookie&outline_colour=000000&coffee_colour=ffffff" alt="Buy me a coffee" height="40"></a>

## From four colours to three: what happens to the detail
Turning four colours into three sounds like losing something. For detail it hardly is, if the pattern is read the right way:

![The sensor's four-colour pattern, the green and emerald pixels that carry fine detail, and the RGB Bayer pattern of the DNG](results/emerald_detail.png "Left: the F828's 2x2 cell, emerald and red over blue and green. Middle: green and emerald form a checkerboard. Right: the DNG's ordinary RGB Bayer pattern")

- **Emerald sits where a normal camera has its second green.** An ordinary Bayer cell is two greens, a red and a blue. Sony
  replaced one green with emerald, so each colour is left with only a quarter of the pixels.
- **Read one by one, the four planes are soft.** A plane with a quarter of the pixels can only draw half the resolution. Filled
  in separately, about 56–59 % of the finest detail is left.
- **Read together, green and emerald are nearly one plane.** Their peaks are only about 10 nm apart, so in fine detail they rise
  and fall together; what differs is a slow offset that follows colour. Take that offset off and emerald becomes the missing green:
  a checkerboard on half of the pixels, as in any Bayer camera. 99–102 % of the finest detail is back.
- **Red and blue borrow it.** Only their *difference* to that sharp green is interpolated, so fine brightness detail reaches
  all channels. Fine *colour* detail stays coarser, as in every Bayer camera.
- **The mix itself costs no sharpness.** Four to three is a 3×4 matrix on each pixel, after the detail is in place. What it
  costs is noise, because some channels are subtracted.
- **The DNG's greens land on the sensor's green and emerald pixels.** Your raw app looks for detail in green, and finds it where
  it was recorded.
- **Where it stops.** Emerald isn't quite green: at hard edges between saturated colours the offset jumps and small errors can
  show. Detail that the lens and the anti-alias filter blurred (roughly one pixel) was never in the raw.

The 4-channel upscaler goes a step further. It reads the raw mosaic itself, all four colours before any mixing, and does
demosaic, denoise and enlargement in one step, so it never has to repair an earlier step's guesses. On simulated F828 raws with
a known answer it kept 44 % of the finest 32 MP detail, against 26 % for a general upscaler working on the finished picture.
More in [TECHNICAL §3](docs/TECHNICAL.md#from-four-colours-to-three-detail).

<img src="docs/img/upscale.jpg" width="820" alt="Two crops of the sample photo: 8 MP enlarged on the left, the 4-channel upscale on the right" title="The sample raw at 200 %: plain 8 MP enlarged (left) and the 4-channel upscale at Luma 80 (right)">

## Dynamic range

**More highlight range than the SRF.** The F828's green channel clips first. Camera Raw sees that in the SRF and fills
the area in itself: flat cloud tops, cyan and orange fringes. Each DNG channel mixes all four raw channels, so red,
blue and emerald, still unclipped, carry the detail on, and the DNG only reaches white once they clip too: **about
1 EV later in daylight, 0.4 EV under tungsten** (measured on the Passport's white patch through each bracket; under
tungsten red clips sooner). Over that extra range green is a little low, so the brightest neutrals can lean magenta;
in the photo below that does not show. The shadows are the same in both: with Adobe's matrices the DNG's noise
matches the SRF's.

<img src="docs/img/DSC00082_highlights.jpg" width="720" alt="Sky crops from Camera Raw: DNG with cloud texture, SRF with flat tops and colour fringes, and a map of clipped raw channels" title="Same photo in Camera Raw, exposure lowered on both: the DNG (top, F828 Standard SOOC) keeps cloud texture where the SRF (middle, Adobe Color) flattens and fringes. Bottom: where the raw clipped">

**The sensor, measured** at ISO 64 on two Passport brackets (a D50 LED, 1/15–0.6 s, and Std. A tungsten, 0.5–1.6 s;
843 unclipped patch readings; both give the same noise) and the raw's covered (optical black) columns:

| | SRF | DNG, daylight | DNG, tungsten |
|---|---|---|---|
| Full well / read noise, from the brackets | 7,200 e⁻ / 6.3 e⁻ (all four channels) | | |
| Engineering DR (raw, clip ÷ read noise) | 10.2 EV | | |
| Image luminance, highlights to SNR 1 | 9.1 EV | 10.0 EV | 9.5 EV |
| … to SNR 4 (usable shadows) | 6.9 EV | 7.9 EV | 7.3 EV |
| … to SNR 10 (clean) | 5.3 EV | 6.3 EV | 5.8 EV |

**The sensor is close to ISO invariant.** Counted in electrons, the shadow noise hardly changes with the ISO setting:

| ISO | 64 | 100 | 200 | 400 | 800 |
|---|---|---|---|---|---|
| Read noise, e⁻ (1/30 s and faster) | 6.1 | 6.2 | 6.3 | 6.5 | 7.2 |

Measured later from pairs of frames, hence 6.1 e⁻ at ISO 64 here and 6.3 e⁻ from the brackets above.

So with the same aperture and shutter speed, an ISO 64 raw brightened afterwards should be about as clean as ISO 800, with about 3 stops
more room in the highlights. This follows from the noise measurements; it has not been checked with matching photos. At 1/25 s and slower the
shadow noise is about 1.4 times higher at every ISO.

<img src="docs/img/dr.png" width="820" alt="Left: luminance signal-to-noise ratio against brightness relative to raw clip, chart patches from both brackets and a noise model. Right: dynamic range at SNR 1, 4 and 10 for the SRF and the DNG in daylight and tungsten" title="Left: each grey mark is a chart patch from one exposure (circles daylight, triangles tungsten); the line is the shot + read noise model; black dots mark SNR 1, 4 and 10. Vertical lines: where the SRF and the DNG clip. Right: the dynamic range each gives">

Luminance SNR is per value of the half-size image (one per 2×2 colour block, 2 MP), from the noise between neighbours,
so chart texture and lens shading don't count as noise.

## How the emerald channel is used
Emerald is a fourth colour between blue and green (peak ≈ 510 nm, next to green's 520 nm):

![The four estimated sensor sensitivities](results/emerald_sensor.png "Estimated from 166 chart patches under measured daylight. Emerald (teal) peaks at about 510 nm, just before green")

It is not dropped. By default each DNG channel is a fixed mix of all four sensor channels: the mix Camera Raw itself
uses for SRFs (Adobe's 4-colour ForwardMatrix, turned towards R,G,B). Emerald adds to DNG green and blue, and is
subtracted from red, which cancels red's small blue-green response:

![Share of each sensor channel in each DNG channel](results/emerald_share.png "Share of each DNG channel's response that comes from each sensor channel; minus = subtracted")

![Each DNG channel split into what red, green, blue and emerald add](results/emerald_mix.png "Black: the DNG channel's spectral response. Coloured: what each sensor channel adds; below zero = subtracted. Emerald in solid teal")

Shares are of each channel's response (area under the curves), so they ignore which way a term pushes; a minus marks
the term that is subtracted. What emerald is worth: on paper it makes the camera a third more colorimetric; on real
charts R,G,B alone is just as accurate and less noisy ([TECHNICAL §5](docs/TECHNICAL.md#5-what-the-emerald-channel-is-worth)).
The default keeps Camera Raw's mix so the DNGs look like the SRFs; `--proj rgb-…` drops emerald.
Figures: `scripts/emerald_figs.py`.

## Quick start
**Online:** open https://alchemy-color.github.io/f828-rgbe/, drop your `.SRF` files or a folder, select photos and press
**Save**. The DNGs are the desktop app's (identical tags, pixels within 1/65535), neural denoise and both upscalers included (WebGPU; about 10 s a photo on an M1 Max).
- Defaults: **Real SOOC** profile (the camera's own JPEG look), Auto exposure in the preview, Denoise on and Sharpen 50. Without
  WebGPU the online app starts at 1× with both off, because the network is slow on the processor.
- The preview shows the DNG through the chosen profile, as Camera Raw opens it. Its Exposure slider is preview only;
  white balance goes into the DNG as its As Shot (starting) value.
- **Adobe Standard** is Adobe's and can't be shipped: choose *Adobe Standard: load yours* and pick `Sony DSC-F828 Adobe Standard.dcp`
  from Camera Raw's `CameraProfiles/Adobe Standard` folder. It is read in the page, never uploaded. The desktop app
  finds it by itself.

**Mac, Windows and Linux (beta):** download the app from [Releases](https://github.com/alchemy-color/f828-rgbe/releases). Nothing else to install.
- **Mac** (Apple silicon, macOS 14 or newer): unzip and open `F828 RGBE.app`. It is not signed, so macOS blocks it the first time: open *System Settings › Privacy & Security* and choose *Open Anyway*.
- **Windows:** unzip and open `F828 RGBE.exe`. It is not signed, so Windows may warn: *More info*, then *Run anyway*. Denoise and 2× use the graphics card (DirectML); without a usable one, a photo takes about a minute.
- **Linux:** make the `.AppImage` executable and open it (Ubuntu 22.04 or newer, or similar). Denoise and 2× run on the processor: about 10 to 60 s per photo.
- On Windows and Linux the window is Edge's or Chrome's (else your usual browser), but everything runs on your computer. Closing it ends the app.
- To build them yourself: [packaging/BUILD.md](packaging/BUILD.md).

**Desktop app from source** (Mac, Windows, Linux; Python):
```bash
git clone https://github.com/alchemy-color/f828-rgbe && cd f828-rgbe
python3 -m venv .venv && . .venv/bin/activate
pip install -r requirements.txt
python gui/server.py          # then open http://127.0.0.1:8795
```
On Windows the second line is `py -m venv .venv; .venv\Scripts\Activate.ps1`; for the graphics card, install `onnxruntime-directml` in place of `onnxruntime`.

The app opens on the sample raws in `samples/`. Add your own folders with **+** in **Folders**.

### Profiles as DCP files
Each DNG already carries the profile you chose. To switch between Calibrated, Calibrated linear, Real SOOC and Standard
SOOC later, install them in Camera Raw / Lightroom:
1. Download them: the button next to **Profile**, or the **Help** page. On the desktop, **⋯ › Install in Camera Raw** does
   steps 1 and 2.
2. Put them in Camera Raw's profile folder:
   - Mac: `~/Library/Application Support/Adobe/CameraRaw/CameraProfiles`
   - Windows: `%APPDATA%\Adobe\CameraRaw\CameraProfiles`
3. Restart Lightroom or Photoshop.

They apply to the converted DNGs, not to the original SRFs.

### Command line
```bash
python scripts/f828_to_3ch.py samples/DSC01867.SRF out.dng --mode bayer --wb asshot
python scripts/f828_to_3ch.py in.SRF out.dng --mode linear --denoise 0.5 --rotate 90
```
Neural denoise works out of the box: `requirements.txt` installs `onnxruntime`, and the model is in `docs/models/`. So do `--decoder` (4-channel 2×)
and `--upscale` (the general one). `--chroma` and `--blotch` are the other two denoise sliders, `--sharpen` sharpens (0 to 1; 0.5 with `--decoder`). `--mode bw` writes a black and white DNG, `--filter red` (or yellow, orange, green, or `R,G`) puts a lens filter on it.

More in [examples/](examples/). Runs on macOS, Windows and Linux with Python 3.11–3.13; your own default folders can go into
`config.local.json` (see [config.example.json](config.example.json)).

## What's in the repo
| Path | What |
|---|---|
| `gui/` | the desktop app: `server.py` (local web server) + `index.html`; `system.py` holds what differs between Mac, Windows and Linux |
| `docs/index.html`, `app.js`, `srf.js`, `convert.js`, `gpu.js`, `denoise.js`, `decoder.js`, `blotch.js`, `sharpen.js`, `pool.js`, `worker.js` | the browser converter (GitHub Pages): SRF decryption, colour pipeline, graphics-card preview, work shared by all processor cores, neural denoise and upscaling (onnxruntime-web), DNG writer in JavaScript; `calib.json` from `scripts/export_web.py` |
| `docs/pages.js`, `docs/style.css`, `docs/help/` | Help, Tech and the design, shared by both apps |
| `scripts/f828_to_3ch.py` | the converter (CLI and module) |
| `scripts/demosaic.py` | the full-size demosaic |
| `scripts/srf_exif.py`, `net.py` | reads the raw's EXIF; opens the networks on the graphics chip (Core ML, DirectML) or the processor |
| `scripts/lens.py` | distortion and chromatic aberration → `results/lens_f828.json` |
| `scripts/wbcal.py` | white balance presets and the dual-illuminant calibration |
| `scripts/ssf_estimate.py` | spectral sensitivities estimated from the chart shots; optimised matrices per illuminant |
| `scripts/chart_eval.py` | colour error on the charts (ΔE00) |
| `packaging/` | the Mac, Windows and Linux downloads, built and tested by GitHub Actions |
| `scripts/neural_dn.py`, `get_model.py` | optional neural denoise |
| `scripts/decoder.py` | the 4-channel 2× upscaler (raw mosaic → 32 MP) |
| `scripts/upscale.py` | the general 2× upscaler |
| `scripts/blotch.py` | the Blotches slider: large-scale colour noise |
| `scripts/sharpen.py` | the Sharpen slider |
| `scripts/emerald_dn.py` | experimental emerald-denoise projection |
| `scripts/emerald_figs.py` | the emerald figures above |
| `scripts/trace_lelong.py` | traces the only published F828 sensitivity curves (Lelong et al. 2008) |
| `scripts/make_profiles.py` | Camera Raw profiles for the converted DNGs → `profiles/` |
| `samples/` | DSC01867 (sunlit white walls, with a Lightroom-edited JPEG), the light measured at the chart shoot (`chart_shoot_daylight.csv`), chart positions (`charts.json`), and `chart_raw_patches.json`: the raw patch values of the ColorChecker Passport and SG shots (photos of the charts are not published) |
| `reference/` | i1Pro 3 spectral measurements of the X-Rite ColorChecker Passport and ColorChecker SG used in the shots |
| `results/` | sensitivities, chart scores, figures |
| `docs/` | [TECHNICAL.md](docs/TECHNICAL.md) (method and results), [SOURCES.md](docs/SOURCES.md) |

## Status and limits
- **Colour** is calibrated under daylight, a D50 LED and tungsten; other lights are interpolated between the two
  calibration slots (Std. A and D65).
- **Spectral sensitivities** are estimated from chart shots: no monochromator measurement exists for this sensor.
  Their shapes agree with the curves Lelong et al. measured in 2008.
- **Demosaicing** happens before the four colours are mixed, and Bayer DNGs re-mosaic the result. About 1 % of pixels, in extreme colours, fall outside the
  3-channel space and are clipped.
- **Highlights past raw clip** (up to 1 EV in daylight, see [Dynamic range](#dynamic-range)) keep their detail, but
  green there is estimated low, so the brightest neutrals can lean magenta.
- **Lens corrections:** lateral CA is corrected in the pixels (red, blue and emerald realigned to green before the four
  colours are mixed), so it works in every app. Distortion is a WarpRectilinear opcode: Camera Raw / Lightroom and Apple
  RAW apply it, Resolve is untested. Vignetting still needs flat fields.
- **Shoot date:** copied from the source EXIF into the exported DNG.
- **Purple fringing:** on by default in the apps, `--defringe` in the CLI; it takes blue-violet halos next
  to much brighter areas out of the DNG's red and blue.
- **Saving:** the apps convert the selected photos, next to the raws or to a folder you choose, in a subfolder if you like.
  Existing files are never overwritten: same settings = skipped, different ones get a number. Online this needs Chrome or
  Edge, and *Next to raw* also needs raws opened with *Folder*; other browsers download the DNGs instead.
- **Noise:** deep shadows show the sensor's column noise (faint vertical lines); it is in the raw. Denoised DNGs hold
  processed pixels.
- **Comparing with the SRF in Camera Raw:** its As Shot white balance on SRFs is off, and its SRF shadows are a little
  deeper. Set white balance on the same grey in both ([details](docs/TECHNICAL.md#10-known-limits)).
- Other colour mixes (R,G,B only, per-light optima, emerald denoise) are command-line only (`--proj`).

## Licence
Code, documents, chart measurements and sample raws: [MIT](LICENSE).
The 4-channel upscaling model (`docs/models/decoder_x2.onnx`) was trained for this project and is MIT too.
The standard one is [LiteRAWFormer](https://github.com/Luciennnnnnn/LiteRAWFormer) (MIT), converted to ONNX.
The neural denoise model is darktable's `rawdenoise-nind` (GPL-3.0, B. Brummer, UCLouvain): both apps use an
unmodified copy of its linear variant in `docs/models/` (see [its notice](docs/models/README.md)); `get_model.py`
downloads the original archive. The traced Lelong et al. 2008 curves are derived from a CC BY article (see
[SOURCES](docs/SOURCES.md)). Sony, DSC-F828, Adobe, Camera Raw, Lightroom, Photoshop and DaVinci Resolve are trademarks of
their owners; this project is not affiliated with them.
