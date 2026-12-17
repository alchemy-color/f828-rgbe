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
1. **Demosaic** RGBE to four planes (bilinear per plane), or **half size**: one exact R,G,B,E per 2×2 cell.
2. **Project** 4 → 3 with a 3×4 matrix P (below) on the raw normalised by a reference neutral *n_ref* (the camera
   neutral at 5500 K): the DNG stores P·(raw / n_ref). **White balance is not baked in.** Each row of P is scaled so a
   clipped raw pixel lands exactly on the white level in all 3 channels: the raw app sees the clip and recovers
   highlights as with the SRF (before, G stopped at 44 % of white and clipped areas went magenta).
3. **Calibrate** (`wbcal.py`): AsShotNeutral for the photo, plus ColorMatrix / ForwardMatrix pairs at Standard A
   (2856 K) and D65, so the raw app interpolates white balance like for any camera.
4. **Optional:** neural denoise of the 3-channel image; profile tables copied from a DCP (Adobe projection only).
5. **Write** the DNG: Bayer mode re-mosaics to RGGB (most compatible), linear mode writes 3 samples per pixel.
   IFD0 holds an sRGB preview (thumbnails in Finder / Resolve's browser), the SubIFD the raw; lens opcodes,
   BaselineExposure, Orientation (rotation) and the options in ImageDescription. BaselineExposure matches Camera
   Raw's exposure for the native SRF (−1.28 EV against "raw = output", measured on DSC00297 pixel by pixel) plus the EV option.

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
used. The Tech view shows both.

## 5. What the emerald channel is worth
- **Luther condition** (misfit to the CIE colour-matching functions): 4 channels ≈ 22 %, R,G,B only ≈ 32 %. On
  paper, emerald makes the camera a third more colorimetric.
- **Simulation** (noise-free, the 190 measured chart reflectances, best white-preserving matrix per illuminant),
  ΔE00 mean:

  | Illuminant | 4 channels | R,G,B only | optimised 3-D | Adobe projection |
  |---|---|---|---|---|
  | D65 | 0.82 | 1.36 | 1.31 | 1.63 |
  | D50 | 0.64 | 1.14 | 1.11 | 1.42 |
  | A | 0.51 | 1.00 | 1.07 | 1.29 |
  | F2 | 0.50 | 0.93 | 0.96 | 1.24 |
  | LED-B3 | 0.22 | 0.71 | 0.74 | 0.98 |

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

## 7. Lens corrections (`scripts/lens.py`, `results/lens_f828.json`)
- **Distortion:** lensfun's F828 data, refitted as a smooth function of 1/focal length: −1.6 % at 7.1 mm (barrel),
  ≈ 0 at 15 mm, +0.1 % at 41 mm.
- **Lateral CA:** measured by phase correlation of the high-passed R and B planes against G, per tile, on 37 raws;
  radial model d = r(k1 + k3 r²), smoothed over 1/f. Blue reaches ≈ 1.1 px at the corners at 7.1 mm, red ≈ 0.4 px.
- Written as **OpcodeList3 / WarpRectilinear** (DNG 1.3) with one plane per channel. Camera Raw / Lightroom apply
  both; Apple applies the distortion only; Resolve ignores opcodes. Axial (purple) fringing is not corrected.

## 8. Neural denoise (`scripts/neural_dn.py`)
- Model: darktable's `rawdenoise-nind`, linear variant (UtNet2 trained on RawNIND, B. Brummer), ONNX, lin
  Rec.2020 in/out, 512 px tiles.
- The white-balanced 3-channel image → XYZ (the DNG's ForwardMatrix) → lin Rec.2020, scaled so the 99.5th percentile
  of green ≈ 1; 48 px overlapping tiles with feathered seams; per-tile, per-channel gain matching (the model's output
  gain is arbitrary); back to camera space; blended with the original by *amount*.
- CPU only: Core ML returns NaN for this model. ≈ 14 s for a full 8 MP photo on an Apple-silicon Mac.
- On an ISO 64 photo the high-frequency noise halves (high-pass σ 0.0051 → 0.0025) with the mean unchanged.
- Works with Bayer and Linear output; Linear keeps every denoised value.

## 9. Embedded looks (`scripts/jpeg_look.py`, `data/looks/`)
The Profile option embeds a look in the DNG for Camera Raw and Lightroom; Resolve reads the matrices only. With a look,
the DNG's matrices are refitted to Adobe's 4-colour ForwardMatrix on every projection, the colour the look tables were
built for. Every look is dual-illuminant: Std. A (slot 1) and D65 (slot 2), blended by the DNG SDK in 1/CCT.
Calibration shots (2026-12-17): a Passport under a Yuji D50 LED (measured 4776 K) and under a 2536 K tungsten bulb (GE, Std. A
type), each light measured with an i1Pro 3, and a ColorChecker SG under each of the two lamps (one lamp each: the
fall-off, up to ±17 %, is flattened with a smooth gain map fitted to the SG's ~25 greys; flare was 0.2–0.45 % of clip and
is left alone, subtracting it made the fit worse), plus earlier Passports and an SG in daylight (6471 K).
- **Calibrated**: no table, the DNG's own matrices. Each slot gets a white-preserving 3×3 correction, fitted jointly to
  all the chart shots through the slot blend (`scripts/chart_patches.py` → `results/chart_patches.json`,
  `wbcal.chart_correction`): the tungsten shot sets slot 1, the daylight shots slot 2, the 4776 K shot a blend of both.
  Without it, the Adobe projection's matrices are Adobe's bare matrix, which turns every hue by about +5° (daylight) when
  Adobe's tables are left out. ΔE00 to the charts (Adobe projection): daylight 2.5–3.2 → 1.6–2.4 (leave-one-shot-out
  1.7–2.5); tungsten: Passport 4.9 → 2.7, SG 4.1 → 2.2. Fitted on the tungsten Passport alone, the SG goes 4.1 → 2.5:
  the correction carries over to a chart it never saw. D50 SG: 2.4 → 1.5. With every chart held out in turn: 1.5–2.7.
  The Passports add little now: fitted on the three SGs alone, they score within 0.1–0.2 of the full fit. Camera Raw renders of the profile: 2.3 (4776 K), 1.3 (tungsten).
- **Calibrated linear**: the same matrices with an identity ProfileToneCurve (scene-linear) instead of Camera Raw's default curve.
- **Real SOOC / Standard SOOC**: the F828's own JPEG in that colour mode. Fitted from raw + JPEG pairs: the JPEG is a plain
  crop of the raw, matched block by block (12×12 px, flat blocks only). A monotone tone curve on the greys of an
  11-frame bracket (1/15–0.6 s, Yuji D50; tungsten: 0.5–1.3 s Real, 0.5–1.6 s Standard; plus one SG frame per light and mode), +1.5 EV profile exposure offset, then two smooth 36 × 8 hue/saturation tables
  (HueSatMap 1 / 2) fitted jointly through the DNG's slot blend, each light weighted equally. Blocks darker than 15 % are
  left out: there the camera's noise reduction removes chroma the raw still has.
  **Closed loop with Camera Raw** (`scripts/acr_feedback.py`, `results/real/acr_feedback.json`): Camera Raw renders of
  the looks showed it departs from this model in a consistent way: greys darker at both ends (×0.80 in deep shadows,
  ×0.97 in the mids, ×0.93 in the whites) and, under tungsten, 4 % less saturation. The written tone curve and the
  tungsten table pre-compensate it; the highlight part fades out above 70 % so the top end keeps its roll-off.
  Standard under tungsten got one more pass (`acr_feedback.table_feedback`): a smooth per-hue correction of its tungsten
  table from a Camera Raw render of the SG against the camera JPEG; blues/cyans/purples rendered darker, more saturated
  and up to 11° off. Predicted ΔE00 to the JPEG 3.55 → 2.7 (fitted on half the patches: the other half 3.5 → 2.85); Camera Raw render: 2.76.
- **Online preview.** The online converter shows the DNG through the chosen profile, as Camera Raw opens it: the DNG's
  BaselineExposure (+ the look's offset), the HueSatMaps blended by the scene's colour temperature, Adobe's RGB tone.
  Calibrated has no curve of its own, so Camera Raw uses its default; that curve was measured from renders of the same DNG
  with Calibrated and Calibrated linear (`results/real/acr_default_curve.json`, measured to 0.29 linear, a smooth
  roll-off above). Against Camera Raw renders of the two SGs: 0.6–1.3 ΔE00 on patches inside sRGB.
  Error to the camera JPEG (ΔE00 mean / 95th pct):

  | Look | Yuji D50 (4776 K) | 2536 K tungsten |
  |---|---|---|
  | Real (tone curve alone) | 2.09 / 7.02 | 3.17 / 9.39 |
  | Real | 1.67 / 3.80 | 1.69 / 3.80 |
  | Standard (tone curve alone) | 1.80 / 6.68 | 3.35 / 13.14 |
  | Standard | 1.49 / 4.27 | 1.78 / 5.23 |

  Standard has its own curve (from its D50 frames): more contrast than Real (deeper shadows, earlier highlight
  roll-off). Real is slightly *less* saturated than Adobe's matrix. The camera's greys follow the same curve under both
  lights (within 0.08 EV). Under tungsten blue gets ~⅓ of green's signal: it is the noisy channel there.

**Black level.** LibRaw's per-channel black for the F828 is the *mean* of the masked columns right of the image, and a
few of them catch light in bright frames: its R/G black grows with exposure (G 552 at 1/15 s, 954 at 0.6 s against a
true 496), over-subtracting R and G so shadows turn blue. The converter takes the median of the same columns
(492–498 in every file checked); all fits were redone with it.

## 10. Known limits
- Bilinear demosaicing inside the converter (Bayer mode re-mosaics an already interpolated image). Half size is exact.
- About 1 % of pixels in saturated or deep-shadow colours fall outside the 3-channel space and are clipped at 0
  (shown as "Negative in 3ch" in the app).
- Column noise in deep shadows (in the raw).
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
