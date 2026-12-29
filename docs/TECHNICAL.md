# Technical notes

## 1. The sensor and the file
- Sony ICX456, 8 MP, 2/3", RGBE colour filter. The 2×2 cell as the raw stores it: row 0 = **E R**, row 1 = **B G**
  (LibRaw `raw_pattern` [[3,0],[2,1]], colours R,G,B,E = 0..3).
- Black levels 535 / 595 / 492 / 492, white level 16368 (14-bit data).
- dcraw / LibRaw / Adobe carry the same 4×3 ColorMatrix pair (Std A and D65) and Adobe a 3×4 ForwardMatrix.
- No published white-balance multipliers in the SRF: the camera's WB setting is in EXIF only.

## 2. Why other apps fail
In a DNG with *n* colour planes, ColorMatrix is *n*×3, ForwardMatrix 3×*n*, AnalogBalance *n* values. Camera Raw
handles *n* = 4: it finds the 4-value camera neutral, white-balances in R,G,B,E and maps to XYZ with the 3×4
ForwardMatrix. Resolve, RawTherapee, Filmulator and many libraries assume three planes and a 3×3 matrix; LibRaw
decodes RGBE but inverts the 4×3 matrix by pseudo-inverse, which gives a cyan cast.

Every F828 Camera Raw profile tested (Adobe Standard and several calibrated ones) shares Adobe's matrices and keeps
its calibration in HueSatMap / LookTable tables applied *after* the ForwardMatrix. So Camera Raw's whole 4→3 step is
one linear 3×4 matrix, which a 3-channel file can reproduce.

## 3. The converter (`scripts/f828_to_3ch.py`)
1. **Demosaic** RGBE to four planes (`demosaic.py`), or **half size**: one exact R,G,B,E per 2×2 cell. Emerald and green
   sit on a checkerboard and see nearly the same light: emerald's slowly varying offset to green (7×7 pixels) is taken off,
   the holes are filled along the direction with the least change (with the second derivative of the red or blue there),
   and R, B and E follow as differences to that full-resolution green. Until version 5 each plane was interpolated
   bilinearly from its own quarter of the pixels. On photos reduced 3× and mosaicked again with noise, the finest detail
   kept rises from 56–59 % to 99–102 %, PSNR by 1.7 to 2.9 dB. Noise that bilinear blurred away shows again.
2. **Project** 4 → 3 with a 3×4 matrix P (below) on the raw normalised by a reference neutral *n_ref* (the camera
   neutral at 5500 K): the DNG stores P·(raw / n_ref). **White balance is not baked in.** Each row of P is scaled so a
   clipped raw pixel lands exactly on the white level in all 3 channels: the raw app sees the clip and recovers
   highlights as with the SRF (before, G stopped at 44 % of white and clipped areas went magenta).
3. **Calibrate** (`wbcal.py`): AsShotNeutral for the photo, plus ColorMatrix / ForwardMatrix pairs at Standard A
   (2856 K) and D65, so the raw app interpolates white balance like for any camera.
4. **Optional:** neural denoise of the 3-channel image; profile tables copied from a DCP (Adobe projection only).
5. **Write** the DNG: Bayer mode re-mosaics (most compatible), with green where the sensor has green and emerald, linear mode writes 3 samples per pixel.
   IFD0 holds an sRGB preview (thumbnails in Finder / Resolve's browser), the SubIFD the raw;
   BaselineExposure, Orientation (rotation) and the options in ImageDescription. BaselineExposure matches Camera
   Raw's exposure for the native SRF (−1.28 EV against "raw = output", measured on DSC00297 pixel by pixel).

### Projections P
| `--proj` | What the DNG's 3 channels are | Profile tables |
|---|---|---|
| `adobe` (default) | Adobe's ForwardMatrix row space, rotated close to R,G,B, white = 1,1,1 (M·P = FM exactly): renders like Camera Raw on the SRF | any F828 DCP |
| `rgb-<light>` (e.g. `rgb-daylight`, CIE D65) | the sensor's own R, G, B (E dropped), 3×3 matrix fitted per light: closest to measured colour, ~10 % more noise | matrix |
| `<light>` | the noise-limited 3-D subspace that keeps the most colour under that light | matrix |
| `edn-<light>` | full 4-channel colour with its noisy emerald direction smoothed (experimental) | matrix |

Lights are set in config; the repo uses CIE D65 (`daylight`), D50, A (`tungsten`), F2 (`fluorescent`) and LED-B3
(`led`). Each projection writes its own camera name (e.g. `Sony DSC-F828 3ch rgb daylight`) with matching profiles in
`profiles/`.

### From four colours to three: detail
![The sensor's pattern, the pixels that carry fine detail, and the DNG's RGB Bayer pattern](../results/emerald_detail.png "Left: the RGBE cell. Middle: green and emerald, a checkerboard. Right: the DNG")

- **Sampling.** Each of the four colours has a quarter of the pixels, two pixels apart: alone it resolves half of what the
  pixel grid can. Green and emerald together form a checkerboard, which reaches the full grid horizontally and vertically and
  falls short only on diagonals. That is what the two greens of a Bayer sensor do.
- **Why they can be joined.** The two curves overlap (peaks about 520 and 510 nm). For one surface, E is G plus an offset set by its
  colour, and colour mostly changes slowly across a photo. The offset is measured over 7×7 pixels and taken off.
- **Order matters.** Demosaic first, then mix. The 3×4 matrix works on one pixel at a time and cannot blur, but it needs all four
  values at that pixel: mixing before green and emerald are joined would spread the softness of the quarter planes over the
  three outputs.
- **What each DNG value is.** At a green or emerald site one ingredient was measured there and the rest interpolated. DNG green is 58 % green
  and 28 % emerald by response, so both kinds of site feed it real samples. The GRBG pattern puts DNG green on exactly those sites.
- **Cost.** Subtraction raises noise, not blur. Saturated edges, where the E − G offset jumps within a few pixels, are the weak spot.
- **The 4-channel upscaler** skips the order altogether: it sees the mosaic and learns the G–E relation from context, edges included.

## 4. Spectral sensitivities (`scripts/ssf_estimate.py`, `results/ssf_f828.json`)
No monochromator data exists for this sensor in the usual databases. The curves are **estimated** from 166 patches
(ColorChecker Passport + SG, shots DSC00296/297) under the daylight measured at the shoot (6471 K, i1Pro 3,
`samples/chart_shoot_daylight.csv`), with the charts' own spectral measurements (`reference/`).
- Model: two Gaussians per channel × a shared UV/IR-cut edge (smooth by construction).
- Peaks R ≈ 610, G 520, B 460, E 510 nm; cuts ≈ 385 and 710 nm. The emerald peak lies inside the 480–570 nm range
  of Sony's patents.
- Check: the Passport predicted from the SG alone to 7–8 % relative rms.

**Measured curves (Lelong et al. 2008).** The only published F828 curves (Sensors 8:3557, Fig. 3b) were traced from
the figure (`scripts/trace_lelong.py`): peaks R 589, G 519, B 477, E 509 nm. They predict the chart raws as well as
the estimate (relative rms 7.5–8.1 % vs 7.6–8.1 %), so the shapes agree; their channel heights do not match this
camera's white balance, and a refit combining both (`ssf_combine.py`) did not improve the charts, so the estimate is
used. The Tech page shows both.

## 5. What the emerald channel is worth
**How the default uses it.** The Adobe projection P (section 3) maps R,G,B,E to the DNG's three channels. Measured
on the estimated curves at the 5500 K reference neutral (share of each output's response, `scripts/emerald_figs.py`):

| DNG channel | red | green | blue | emerald |
|---|---|---|---|---|
| red | 74 % | 8 % | 3 % | −15 % |
| green | 8 % | 58 % | −6 % | 28 % |
| blue | 3 % | −5 % | 81 % | 10 % |

![Each DNG channel split into what each sensor channel adds](../results/emerald_mix.png "Black: the DNG channel's response. Coloured: what each sensor channel adds; below zero = subtracted")

- **Luther condition** (misfit to the CIE colour-matching functions): 4 channels ≈ 23 %, R,G,B only ≈ 33 %. On
  paper, emerald makes the camera a third more colorimetric.
- **Simulation** (noise-free, the 190 measured chart reflectances, best white-preserving matrix per illuminant),
  ΔE00 mean:

  | Illuminant | 4 channels | R,G,B only | optimised 3-D | Adobe projection |
  |---|---|---|---|---|
  | D65 | 0.81 | 1.34 | 1.31 | 1.61 |
  | D50 | 0.64 | 1.14 | 1.12 | 1.41 |
  | A | 0.53 | 1.01 | 1.07 | 1.28 |
  | F2 | 0.51 | 0.94 | 0.95 | 1.23 |
  | LED-B3 | 0.24 | 0.72 | 0.73 | 0.98 |

- **But only through noisy matrices.** The best 4-channel matrix leans on a large G−E difference: noise gain 3.8
  against 2.4 for Adobe's. Limited to 1.25× Adobe's noise, the best 3-D mix is no better than R,G,B alone.
- **Real charts** (ΔE00 mean / p90; fitted matrices leave-one-out; reference = the chart spectra under the light
  measured at the shoot; `scripts/chart_eval.py`, `results/chart_eval*.json`):

  | Shot | 3×3 on R,G,B only | 3×4 on R,G,B,E | Adobe matrix (Camera Raw) |
  |---|---|---|---|
  | DSC00296 Passport (39 patches) | 2.40 / 4.07 | 2.33 / 3.82 | 2.71 / 5.08 |
  | DSC00297 ColorChecker SG (127) | 1.99 / 3.15 | 2.07 / 3.35 | 2.51 / 4.15 |

  On real charts the emerald channel adds nothing over R,G,B, and both beat Adobe's matrix. R,G,B-only costs about
  10 % more noise than Adobe's projection. **Conclusion:** the F828 is a very good matrix
  camera, not a hidden colorimeter; dropping emerald is the most accurate practical choice.
  The converter still defaults to the Adobe projection: it renders like Camera Raw on the SRF (ΔE00 0.15 on the
  charts), so F828 profiles built on the native raw (Lumariver, DNG Profile Editor) keep their look on the DNGs.

**Emerald denoise (`edn-`)** keeps the full 4-channel matrix but takes its most-amplified chroma direction (mostly E)
from a luminance-guided smoothed copy. Less noise than the raw 4-channel matrix, still more than Adobe's, and colour
fringes at sharp edges: experimental.

## 6. White balance (`scripts/wbcal.py`)
- The DNG is not white-balanced; AsShotNeutral + dual calibration let Resolve / Camera Raw presets work.
- **Camera-matched presets.** "Daylight" = the raw neutral of DSC01867's sunlit white walls (camera set to Daylight;
  its JPEG shows them white): R,G,B,E = 0.4968, 1, 0.6164, 0.7614 (≈ 4825 K). Cloudy, Shade, Tungsten, Fluorescent and
  Flash keep Sony's mired spacing. **As shot** reads the camera's setting from EXIF (Auto → Daylight).
- Adobe's F828 ColorMatrix puts the red neutral about 8 % high (chart greys under the measured daylight: R 0.395–0.399;
  Adobe 0.431). Neutrals here come from the estimated curves.
- Check: the chart greys give the DNG white point 6454 K, Δuv 0.0013 from the spectrometer reading.
- In Resolve use **As Shot**: its "Daylight" preset is 5500 K, which renders 4800 K sunlight walls lilac.

## 7. Neural denoise (`scripts/neural_dn.py`)
- Model: darktable's `rawdenoise-nind`, linear variant (UtNet2 trained on RawNIND, B. Brummer), ONNX, lin
  Rec.2020 in/out, 512 px tiles.
- The white-balanced 3-channel image → XYZ (the DNG's ForwardMatrix) → lin Rec.2020, scaled so the 99.5th percentile
  of green ≈ 1; 48 px overlapping tiles with feathered seams; per-tile, per-channel gain matching (the model's output
  gain is arbitrary); back to camera space; blended with the original by *amount*.
- **Detail put back** (`keep_detail`): the model alone keeps only 43–50 % of the finest detail. What it removed is added
  back where its local energy (5×5 pixels, with that of the denoised picture's own texture) stands well above the noise at
  that brightness, measured in the photo's smoothest places. At full strength 93–96 % of the detail stays, and smooth
  areas are as clean as from the model alone (simulated photos, low and higher noise).
- On a Mac it runs on the graphics chip (Core ML, ML Program format; the older format returns NaN), about 1.5 s for a full
  8 MP photo on an M1 Max; on Windows on the graphics card (DirectML); elsewhere on the CPU (`F828_DN=cpu` forces it, same
  result; `scripts/net.py`). The systems are compared in section 9.
- Works with Bayer and Linear output; Linear keeps every denoised value.
- **Luma and Chroma** (`blend`): the change the model makes is split into brightness (0.25 R + 0.65 G + 0.1 B of the white-balanced
  channels, the same on all three) and the rest, each with its own amount. They start at 25 and 100.
- **Where the sliders start**: Luma 25 at every ISO, to preserve the noise; Blotches 25 at 1× and 0 at 2×. The reset button brings them back.
- **Blotches** (`scripts/blotch.py`): colour noise in lumps of about 4 to 60 pixels, which denoisers leave because it looks like
  colour. The colour differences of the half-size picture are split into four sizes; at each, variation no stronger than the
  sensor's own noise at that brightness, as measured at each ISO, is taken out, anything stronger stays. Between pairs of real frames
  the lumps at ISO 200 to 800 are 0.99 to 1.13 times as strong as it expects (dark ISO 64 frames: up to 1.75). Brightness
  is untouched. On simulated flat greys 50 leaves half of it and 100 a fifth; at 100 a 5 % tint in deep shadow mostly goes too.

## 8. Embedded looks (`scripts/jpeg_look.py`, `data/looks/`)
The Profile option embeds a look for Camera Raw and Lightroom; Resolve and darktable read the matrices only. With a look, the DNG's
matrices are refitted to Adobe's 4-colour ForwardMatrix, the colour the look tables were built for. Every profile is
dual-illuminant: Std. A (slot 1) and D65 (slot 2), blended by the DNG SDK in 1/CCT.

**Calibration shots** (2026-12-17), each light measured with an i1Pro 3: a Passport and a ColorChecker SG under a Yuji
D50 LED (4776 K) and under a 2536 K tungsten bulb (Std. A type), plus earlier Passports and an SG in daylight (6471 K).
The SGs were lit by one lamp: their fall-off (up to ±17 %) is flattened with a smooth gain map fitted to the ~25 greys.
Flare was 0.2–0.45 % of clip and is left alone (subtracting it made the fit worse). Neither matters for the SOOC looks,
which compare raw and JPEG of the same frame.

- **Calibrated**: no table, the DNG's own matrices. Each slot gets a white-preserving 3×3 correction, fitted jointly to
  all chart shots through the slot blend (`scripts/chart_patches.py`, `wbcal.chart_correction`). Without it, the matrix
  is Adobe's bare one, which turns hues by about +5°. ΔE00 to the charts, each chart held out of the fit in turn:

  | Chart | Adobe's matrix | Calibrated (held out) |
  |---|---|---|
  | Daylight Passports and SG | 2.5–2.6 | 1.7–2.2 |
  | D50 Passport / SG | 3.2 / 2.4 | 2.5 / 1.5 |
  | Tungsten Passport / SG | 4.9 / 4.1 | 2.7 / 2.4 |

  Fitted on the three SGs alone, the Passports score within 0.1–0.2 of the full fit. Camera Raw renders of the SGs:
  1.9 (D50), 1.8 (tungsten).
- **Calibrated linear**: the same matrices with an identity tone curve (scene-linear).
- **Real SOOC / Standard SOOC**: the F828's own JPEG in that colour mode, fitted from raw + JPEG pairs (the JPEG is a
  plain crop of the raw, matched in flat 12×12 px blocks): a monotone tone curve from the greys of exposure brackets
  under both lights, +1.5 EV exposure offset, and two smooth 36 × 8 hue/saturation tables fitted jointly through the
  slot blend. Blocks darker than 15 % are left out: the camera's noise reduction removes chroma there.
  Standard has its own curve: more contrast than Real (deeper shadows, earlier highlight roll-off). Above 65 % input
  both curves end in one smooth concave cubic to white (end slope 0.1): highlights compress gradually instead of
  reaching white early, at most about 0.01 off the camera's curve.
- **Adobe Standard**: Adobe's profile for the SRF, copied onto the 3-channel DNG (its 36 × 8 × 16 look table and
  Camera Raw's default curve). Not distributed: the desktop app reads it from the local Camera Raw install, the online
  converter from a file you load.

**Closed loop with Camera Raw** (`scripts/acr_feedback.py`). Camera Raw departs from the fitted model in a consistent
way: greys darker at both ends (×0.80 deep shadows, ×0.97 mids, ×0.93 whites) and, under tungsten, 4 % less saturation.
The written curve and tungsten table pre-compensate it (fading out above 70 % to keep the roll-off). Standard's
tungsten table got one more per-hue pass from a render of the SG (blues, cyans and purples were darker, more saturated
and up to 11° off): 3.55 → 2.76 ΔE00 to the JPEG in Camera Raw.

Error to the camera JPEG (ΔE00 mean / 95th percentile, model):

| Look | Yuji D50 (4776 K) | 2536 K tungsten |
|---|---|---|
| Real (tone curve alone) | 2.09 / 7.02 | 3.17 / 9.39 |
| Real | 1.67 / 3.80 | 1.69 / 3.80 |
| Standard (tone curve alone) | 1.80 / 6.68 | 3.35 / 13.14 |
| Standard | 1.49 / 4.27 | 1.78 / 5.23 |

**Preview.** Both apps render the DNG as Camera Raw opens it: BaselineExposure (+ the look's
offset), the tables blended by the scene's colour temperature, Adobe's RGB tone curve. Camera Raw's default curve
(used by Calibrated and Adobe Standard) was measured from renders of the same DNG with Calibrated and Calibrated linear
(`results/real/acr_default_curve.json`; measured to 0.29 linear, smooth roll-off above). Against Camera Raw renders of
the two SGs: 0.6–1.3 ΔE00 on patches inside sRGB. It runs on the graphics card (WebGL2; the processor path gives the
same pixels within 2/255).

Added preview exposure (the Exposure slider, or Auto exposure, the default) rolls highlights off instead of clipping.
The shoulder is built on the tone curve's output: unchanged up to 72 %, then an exponential that starts with the
curve's own slope and reaches white exactly at the photo's brightest raw value (99.95th percentile), so only clipped
raw is white; colours fade towards white near the top. Auto exposure sets mid-tones towards 18 % grey but keeps the
brightest 0.5 % below 92 % of the curve's output, so a sunlit wall keeps its texture instead of filling the shoulder.

**Black level.** LibRaw's per-channel black for the F828 is the *mean* of the masked columns right of the image, and a
few of them catch light in bright frames: its R/G black grows with exposure (G 552 at 1/15 s, 954 at 0.6 s against a
true 496), over-subtracting R and G so shadows turn blue. The converter takes the median of the same columns
(492–498 in every file checked); all fits were redone with it.

### Upscaling 2×, 4-channel (`scripts/decoder.py`)
At 2×, and at 1× when Sharpen is on (then shrunk). A network of 1.2 M parameters trained for this camera: the raw mosaic (R, G, B and E cells, divided by
the white balance) and the plain demosaic go in, the DNG's three channels at 2× come out. It adds detail to a bicubic enlargement of the
demosaic, so colour stays. Demosaic, denoise and enlargement are one step; the RawNIND denoise is not used with it.

- **Training.** From scratch, on 12 of the author's own photos from two modern cameras, halved to about 8 MP and turned into F828
  raws: colours through the estimated sensitivities at 2800–7500 K, a lens blur of 0.1–0.3 px and an anti-alias split of about
  1 px (matched to 31 real SRFs), and the sensor's noise from ISO 64 to 800, measured on the camera's own frames at each ISO.
- **Told the noise level**, from the ISO and the shutter speed (from 1/25 s the camera takes a dark frame off, which adds shadow noise).
- **Scores**, 12 crops of 6 other photos, simulated the same way (PSNR white-balanced, square-root encoded):

  | | PSNR | finest detail kept | false detail | colour error ΔE00 mean / p95 |
  |---|---|---|---|---|
  | Standard (LiteRAWFormer) | 31.8 dB | 26 % | 41 % | 1.63 / 3.90 |
  | **4-channel** | **34.2 dB** | **44 %** | **46 %** | **1.18 / 2.78** |

  At ISO 64. The 4-channel network by ISO:

  | | 64 | 100 | 200 | 400 | 800 |
  |---|---|---|---|---|---|
  | PSNR, dB | 34.2 | 33.9 | 33.3 | 32.4 | 31.3 |
  | finest detail kept | 44 % | 43 % | 40 % | 37 % | 33 % |
  | colour error, mean ΔE00 | 1.18 | 1.27 | 1.50 | 1.82 | 2.25 |

- **Luma / Chroma**: Chroma starts at 100, Luma at 25, so most of the noise stays. Below 100, part of what the network took out of smooth areas is put back; edges are left
  alone. **Blotches** (default 0) as in section 7, on what is left.
- **Lens.** Lateral CA is corrected in the demosaic it gets; what purple-fringing reduction changed at 8 MP is carried over.
- **Limits.** The scores are simulations: on real raws there is no known answer. Weak low-contrast texture is partly smoothed with the
  noise. Trained for the default colour mix only.
- **Both apps** give the same file: more than 99.9 % of the values within 1/65535, a few isolated pixels more. On an M1 Max about 5 s a photo in the desktop app, 10 s online.

### Sharpen (`scripts/sharpen.py`)
The last step before the file is written, at either size. At 1× (default colour mix) the 4-channel network makes the picture at 2×, it is
sharpened there by half the slider's amount and shrunk by averaging 2 × 2 pixels. The step works on brightness only (the channels of a pixel are scaled together, so
colour stays): on its square root, what a small blur takes away (0.9 pixel at 1×, 1.3 at 2×) is added back. It fades out where the local contrast
is no more than the noise that denoise left there, worked out from the sensor's noise at that ISO and brightness and the Luma amount, and it
stays close to the range of the pixels around it, which prevents halos.

The slider is set so that 50 makes the steepest edges of the simulated test pictures about as steep as in the originals, at every ISO. At 1×,
error against the originals (12 simulated pictures, dB, higher is better; Bayer after a raw app's demosaic, here Malvar's):

| 1× at 50 | sharpened at 1× | made at 2×, shrunk | Bayer: sharpened at 1× | Bayer: made at 2×, shrunk |
|---|---|---|---|---|
| ISO 64 | 34.9 | **37.3** | 34.0 | **34.8** |
| ISO 400 | 32.4 | **34.5** | 31.9 | **32.9** |
| ISO 800 | 30.5 | **32.5** | 30.2 | **31.4** |

So Linear files keep most of the gain and Bayer files part of it. Plain averages were level with or ahead of the other filters that keep
edges as steep (Lanczos 2 and 3); Mitchell was softer. At 2×, fine contrast on real photos (two still lifes, against an average of
ISO 64 frames) goes from 92 to 96 % at ISO 64, 83 to 88 % at ISO 400 and 79 to 83 % at ISO 800, for a little more grain. It starts at 50 at both sizes.

**Camera Raw.** Files that were denoised or sharpened carry lower `BaselineNoise` and `BaselineSharpness` tags, so Camera Raw's own sliders
stay where they are but do less. The sharpness tag falls to 0.01 at Sharpen 50 and stays there above it. Checked with Adobe DNG Converter: its default sharpening then adds practically nothing
(edge contrast in its rendering is a third lower than without the tag), and colour and tone stay. Not checked in Camera Raw itself.
`BaselineNoise` has only a small effect, and `NoiseReductionApplied` had none. Embedded Camera Raw settings were not used: they also changed the colours.

### Where the sliders start, and why
The aim is texture first. Five places in two still lifes against an average of ISO 64 frames (the tested frames left out of it),
and six simulated pictures with a known original. Match: how well the fine texture agrees with the average, 0 to 1. Noise is the
difference between two frames, x 1000.

| 1×, real frames | ISO 64 | 200 | 400 | 800 |
|---|---|---|---|---|
| Plain conversion: noise / texture kept / match | 5.8 / 92 % / 0.88 | 11.9 / 97 % / 0.81 | 16.1 / 97 % / 0.74 | 26.0 / 96 % / 0.61 |
| **Denoise on, Sharpen 50** | 4.9 / 94 % / 0.89 | 8.7 / 95 % / 0.83 | 11.8 / 94 % / 0.77 | 16.4 / 88 % / 0.69 |

| 1×, simulated | ISO 64 | 400 | 800 |
|---|---|---|---|
| Plain conversion: accuracy / finest contrast kept | 35.6 dB / 81 % | 32.9 dB / 81 % | 30.5 dB / 81 % |
| **Denoise on, Sharpen 50** | 38.5 dB / 98 % | 35.1 dB / 95 % | 32.9 dB / 93 % |

These tables were measured at Luma 50 (ISO 64) and 35 (above). Luma now starts at 25, a choice by eye to preserve more of the noise, so expect
more noise than the second row shows. At 2×, ISO 64, Luma 80 matched the average as well as 100 did and kept a little more texture; higher Luma
scored a little better at ISO 400 and 800 but took away texture. The still lifes are two scenes under one light.

### Black and white
`--mode bw`, or B&W in the apps: a DNG with one 16-bit channel and no colour data. It holds the brightness (0.25 R + 0.65 G + 0.10 B) of the
picture, white-balanced As shot in the apps. White is where every colour of the sensor clips. The picture always comes from the 4-channel
network, at 1× shrunk from 2×, and starts at Luma 0 and Sharpen 50. A copy of the network trained to give brightness directly was level with it
(0.00 to 0.02 dB better on simulated pictures), so there is no second model.

The lens filter (`--filter`, or the Lens filter section that replaces white balance in the apps) changes the three shares. Two sliders, blue to red and
magenta to green, move each share by a number of stops, and the shares are then set to add up to 1, so greys keep their brightness:

| Filter | R | G | B |
|---|---|---|---|
| None | 0.25 | 0.65 | 0.10 |
| Yellow | 0.40 | 0.55 | 0.05 |
| Orange | 0.65 | 0.34 | 0.02 |
| Red | 0.87 | 0.13 | 0.00 |
| Green | 0.14 | 0.81 | 0.05 |

The strengths are chosen by eye to act like the glass filters; they are not measured from real ones. A strong red or blue leans on the noisier channels, so
grain and noise go up. Adobe DNG Converter opens the files as grayscale; Camera Raw and Resolve are not tested.

### Upscaling 2×, standard (`scripts/upscale.py`)
The apps use the 4-channel network at 2×; this one is for the colour mixes it does not know, and `--upscale` on the command line.

Optional, off by default, the last step before the file is written (after denoise and purple fringing). Model:
LiteRAWFormer (1.9 M parameters, MIT), a raw super-resolution network from the NTIRE 2025 challenge, trained on DSLR raws.

- **How it is fed.** It expects four Bayer planes, but its training shrank each plane on its own, so the colours lie closer
  together than on a sensor. On a Bayer picture it did worse than bicubic (-3 to -5 dB). It gets every full-size plane of the
  demosaiced picture instead (R, G, G, B) and gives them back at twice the size.
- **Accuracy.** Three photos shrunk to half and enlarged again, against the original (PSNR, square-root encoded):
  37.0 / 38.9 / 42.6 dB, against 36.1 / 38.2 / 41.6 for bicubic. RealPLKSR gave 36.5 / 38.0 / 41.6 and
  a cross-hatch pattern in skies.
- **Colour.** The network shifts very dark tones (red up to 4 %), so the local mean is set back to the input's: within 0.4 % in
  the darkest tones, 0.1 % elsewhere.
- **Both apps** give the same file within 2/65535. The gain is real but moderate: detail the lens and sensor never caught
  does not come back.

## 9. The desktop app on Mac, Windows and Linux (`packaging/`)
One program for all three: a small web server on your own computer (`gui/server.py`, not reachable from outside) and a page. The Mac app shows
the page in its own window; on Windows and Linux it is a window of Edge or Chrome, or your usual browser. Closing it ends the server.
- **Differences** between the systems are in `gui/system.py` (folder dialogs, settings folder, Camera Raw's folder) and `scripts/net.py`
  (graphics chip or processor). The raw's EXIF is read by `scripts/srf_exif.py`, so ExifTool is not needed.
- **Every build is tested.** GitHub Actions packs the apps, and each packed app then converts the sample raw four ways: plain, denoised, 2×,
  black and white. The DNGs are compared with a Mac's running from source: the plain one is identical, and in the others no
  value is more than 1/65535 off. The window and the folder dialog are opened too.
- **Seconds per photo** on GitHub's test machines, plain / denoise / 2×: Mac 2 / 21 / 30, Windows 3 / 21–34 / 34–58, Linux 1 / 11–28 / 21–49. An M1 Max takes about 5 s for 2×.
- **Not tested:** a Windows PC with a dedicated graphics card, and everyday Linux desktops. The apps are not signed.

## 10. Known limits
- Bayer mode re-mosaics an already interpolated image. `--half` (CLI) is exact.
- About 1 % of pixels in saturated or deep-shadow colours fall outside the 3-channel space and are clipped at 0
  (shown as "Negative" under Details in the desktop app).
- Column noise in deep shadows (in the raw).
- **Lens corrections.** Lateral CA is corrected per sensor plane (R, B and E against G) in the
  demosaic, before the 4 → 3 mix: afterwards each DNG channel holds all four colours and a per-channel shift can no longer
  separate them. Model: a point at G radius r is found at r(1 + k1 + k3 r² + k5 r⁴), r = 1 at the half diagonal, fitted on
  177 raws at six focal lengths and interpolated in log f; on held-out photos at most 0.12 px is left. Emerald needs almost
  no shift. Distortion (lensfun, smoothed) is a DNG `WarpRectilinear` opcode, the same for all planes. `--no-lens` skips both.
- **Purple fringing** is blur, not a shift. An edge pixel is a mix of its two sides, so it cannot be more blue-violet
  than both. On the dark side of sharp edges, `--defringe` takes B and R above green down to the bright side's own colour
  excess, or the dark object's further in, whichever is larger. It looks for the fringe on a copy whose clipped green is
  rebuilt from red and blue, because thin wires against a blown sky show theirs only there. Slow gradients such as clouds
  are left alone and green is untouched. Limits: a few hairlines in the brightest sky keep a trace of pink, and tiny
  violet details on white can lose some colour.
- **Highlights past raw clip.** Raw green clips first. Each DNG channel mixes all four raw channels, so it keeps
  rising on the unclipped ones and reaches white only when they clip too: 0.95 EV later in daylight, 0.41 EV under
  tungsten (the Passport's white patch through each bracket). Detail survives there, but green is low (up to ~40 % at
  the top), so the brightest neutrals can lean magenta. Camera Raw on the SRF clips at green instead.
- **Blown areas in the previews.** Both apps rebuild clipped green from red and blue for display and fade to neutral where
  those clip too, and Auto exposure ignores blown areas. The DNG keeps the plain values: rebuilding is the raw app's job.
- The Daylight preset comes from one photo; a grey-card shot would confirm it.
- **Camera Raw's "As Shot" on the original SRF is off.** With the camera's custom white balance set on a white card,
  Camera Raw reads As Shot as 5450 K / +30 and renders a yellow image; a grey picked in the same frame gives
  4850 K / +42. The SRF stores the camera's multipliers (`WBRedAsShot` / `WBBlueAsShot`, e.g. 405 / 744 on 256), but they
  do not match the raw's grey (they apply to the camera's own processing, not to the raw channels), and they stay the
  same for every frame of a custom-WB session. So the converter does not use them: set white balance from a preset or a
  grey you pick (W). Comparing SRF and DNG? Pick white balance on the same grey patch in both.
- **Camera Raw renders the SRF with deeper shadows than the DNG.** Matched through the same Adobe Standard profile, the
  SRF render behaves as if about 0.8 % of full scale (~130 raw counts) more black were subtracted and the rest scaled up
  ~10 %, the same kind of error as LibRaw's mean black. The DNG uses the true black (the median of the masked columns),
  so its shadows sit ~2 L* higher and its highlights keep a little more room.
