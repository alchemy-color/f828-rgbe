<p align="center"><img src="gui/icon.svg" width="72" alt=""></p>

# F828 RGBE

**Open the raws of the Sony DSC-F828, the camera with Sony's four-colour "emerald" sensor, in any raw app, with
calibrated colour.**

The F828 (2003) has an RGBE colour filter: red, green, blue and **emerald**, a blue-green. Its `.SRF` raws have four
colour planes, so DaVinci Resolve, RawTherapee and most raw libraries open them wrongly or not at all; only Adobe
Camera Raw handles them natively. This project converts them into standard **3-channel DNGs** that open everywhere,
with colour fitted to this camera, and documents how the fourth channel can and cannot be used.

### ▶ [Convert in your browser](https://alchemy-color.github.io/f828-rgbe/) — no installation, nothing is uploaded

**Your photos stay on your computer.** The converter runs entirely in the page (or on your Mac with the desktop app):
raws are never uploaded, and nothing about you or your photos is captured, stored or logged. No accounts, cookies,
analytics or trackers.

The sample raw DSC01867 (sunlit white walls) with each embedded profile, as Camera Raw opens the DNG (rendered with
the converter's preview, within about 1 ΔE00 of Camera Raw):

| Real SOOC | Standard SOOC | Calibrated | Calibrated linear |
|---|---|---|---|
| ![](docs/img/DSC01867_dng_real.jpg) | ![](docs/img/DSC01867_dng_standard.jpg) | ![](docs/img/DSC01867_dng_calibrated.jpg) | ![](docs/img/DSC01867_dng_linear.jpg) |

## Features
- **Any raw app.** Bayer (RGGB) DNGs for Resolve and nearly everything else, or linear 3-channel DNGs for
  Camera Raw, Lightroom and LibRaw.
- **Looks like the SRF.** The four channels are mixed into Camera Raw's own colour space, so the DNG renders like the
  SRF does in Camera Raw, in every app.
- **Calibrated profiles, embedded.** *Calibrated* (corrected on ColorChecker shots under daylight, a D50 LED and
  tungsten: ΔE00 1.5–2.7), *Calibrated linear* (scene-linear, for grading), and *Real* / *Standard SOOC*, fitted to the
  F828's own JPEG in those colour modes. The online preview shows the DNG through the chosen profile.
- **Real white balance.** The data is not white-balanced. Each DNG carries As Shot white balance and a two-illuminant
  calibration, so presets and the temperature slider work in every app. The F828's own presets are matched.
- **Lens corrections.** Distortion and lateral chromatic aberration for every focal length, written as a DNG opcode
  (applied by Camera Raw, Lightroom and Apple Photos).
- **Neural denoise (optional).** darktable's RawNIND model cleans the image before it is written, so the DNG
  is clean in every app. Or use Adobe's: Bayer DNGs are ordinary mosaic raws, so Lightroom and Photoshop can run their
  AI **Denoise** (Enhance) on them (not on Linear 3ch DNGs, which are already demosaiced).
- **A Lightroom-style app.** Folders, filmstrip, loupe with zoom, info overlay and white-balance picker, histogram,
  rotation, batch conversion, file names that record every option, and a Tech view of the sensor's spectral curves.
- **Camera Raw profiles** for the converted DNGs, to install as well as embed.

## Quick start
**Online:** open https://alchemy-color.github.io/f828-rgbe/, drop your `.SRF` files, press **Convert**. Same colour,
white balance, lens corrections and DNGs as the desktop app (verified identical tags, pixel values within 1/65535);
neural denoise runs in the page too (WebGPU; about 4 s a photo on a recent Mac, same result as the desktop app).
**Adobe Standard** can't be shipped with the page (it is Adobe's): load your own copy from Camera Raw's
`CameraProfiles/Adobe Standard` folder and the page embeds it; the file is read in the page and never uploaded. The
desktop app finds it by itself. The Exposure slider only changes the preview; white balance is stored as the DNG's
As Shot (starting) white, and the pixels are not white-balanced. Other colour mixes
(R,G,B only, per-light optima, emerald denoise) remain available from the command line (`--proj`).

**Desktop app** (Python):
```bash
git clone https://github.com/alchemy-color/f828-rgbe && cd f828-rgbe
python3 -m venv .venv && . .venv/bin/activate
pip install -r requirements.txt
python gui/server.py          # then open http://127.0.0.1:8795
```
The app opens on the sample raws in `samples/`. Add your own folders with **+** in **Folders**.

Command line:
```bash
python scripts/f828_to_3ch.py samples/DSC01867.SRF out.dng --mode bayer --wb asshot
python scripts/f828_to_3ch.py in.SRF out.dng --mode linear --denoise 0.5 --rotate 90
```
Optional neural denoise model (57.7 MB, GPL-3.0, from darktable):
```bash
python scripts/get_model.py
```
More in [examples/](examples/). Tested on macOS with Python 3.11–3.13; the folder chooser uses macOS dialogs
(elsewhere, type paths into `config.local.json`, see [config.example.json](config.example.json)).

## What's in the repo
| Path | What |
|---|---|
| `gui/` | the desktop app: `server.py` (local web server) + `index.html` |
| `docs/index.html`, `app.js`, `srf.js`, `convert.js`, `denoise.js` | the browser converter (GitHub Pages): SRF decryption, colour pipeline, neural denoise (onnxruntime-web), DNG writer in JavaScript; `calib.json` from `scripts/export_web.py` |
| `scripts/f828_to_3ch.py` | the converter (CLI and module) |
| `scripts/wbcal.py` | white balance presets and the dual-illuminant calibration |
| `scripts/ssf_estimate.py` | spectral sensitivities estimated from the chart shots; optimised matrices per illuminant |
| `scripts/chart_eval.py` | colour error on the charts (ΔE00) |
| `scripts/lens.py` | distortion + lateral CA model and the DNG opcode |
| `scripts/neural_dn.py`, `get_model.py` | optional neural denoise |
| `scripts/emerald_dn.py` | experimental emerald-denoise projection |
| `scripts/trace_lelong.py` | traces the only published F828 sensitivity curves (Lelong et al. 2008) |
| `scripts/make_profiles.py` | Camera Raw profiles for the converted DNGs → `profiles/` |
| `samples/` | DSC01867 (sunlit white walls, camera JPEG alongside), two ColorChecker Passport shots, and `chart_raw_patches.json`: the raw patch values of a ColorChecker SG shot (the photo itself is not published) |
| `reference/` | i1Pro 3 spectral measurements of the X-Rite ColorChecker Passport and ColorChecker SG used in the shots |
| `results/` | sensitivities, chart scores, lens data, figures |
| `docs/` | [TECHNICAL.md](docs/TECHNICAL.md) (method and results), [SOURCES.md](docs/SOURCES.md) |

## Status and limits
- **Coming:** the calibration will be updated with dedicated chart and spectrometer measurements under more lights:
  **D50** (Yuji LED), **Standard Illuminant A** (tungsten) and **common household LEDs**. Today the colour is fitted
  from two daylight chart shots, and the other lights are simulated with CIE illuminants.
- The spectral sensitivities are **estimated** from two chart shots (no monochromator measurement exists for this
  sensor). Their shapes agree with the curves Lelong et al. measured in 2008.
- The F828's deep shadows show the sensor's own column noise (faint vertical lines); it is in the raw.
- Vignetting is not corrected. DaVinci Resolve ignores the lens opcode.
- Denoised DNGs hold processed pixels (as with any pre-denoiser).

## Licence
Code, documents, chart measurements and sample raws: [MIT](LICENSE).
The neural denoise model is darktable's `rawdenoise-nind` (GPL-3.0, B. Brummer, UCLouvain): the browser converter
loads an unmodified copy of its linear variant from `docs/models/` (see [its notice](docs/models/README.md)); the desktop
app downloads the original with `get_model.py`. The traced Lelong et al. 2008 curves are derived from a CC BY article (see
[SOURCES](docs/SOURCES.md)). Sony, DSC-F828, Adobe, Camera Raw, Lightroom and DaVinci Resolve are trademarks of
their owners; this project is not affiliated with them.
