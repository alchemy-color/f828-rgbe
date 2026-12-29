# Sources

## Data used
- **Lelong et al. (2008).** Sensors 8(5):3557. doi:10.3390/s8053557. Fig. 3b: measured relative
  sensitivities of the DSC-F828 (R, G, B, "cyan" = emerald), ONERA Toulouse. Open access, CC BY. Traced in
  `results/ssf_f828_lelong2008.json` / `results/lelong2008_trace.png`.
- **lensfun** database (DSC-F828 entry): distortion coefficients, refitted smoothly over focal length, for the
  distortion correction (`scripts/lens.py`). Chromatic aberration is measured in this project. https://lensfun.github.io
- **dcraw / LibRaw** colour data for the F828 (ColorMatrix, black/white levels): dechifro.org/dcraw/dcraw.c,
  github.com/LibRaw/LibRaw `colordata.cpp`.
- **colour-science** (CIE standard illuminants, colour-matching functions, ΔE00). https://www.colour-science.org
- **darktable-ai** `rawdenoise-nind` model (included in `docs/models/`, GPL-3.0): github.com/darktable-org/darktable-ai,
  based on github.com/trougnouf/rawnind_jddc (B. Brummer, UCLouvain; arXiv:2501.08924).
- **LiteRAWFormer**, the general 2× upscaler (converted to ONNX in `docs/models/`, MIT): github.com/Luciennnnnnn/LiteRAWFormer.
- **ONNX Runtime** runs the networks in both apps (MIT): https://onnxruntime.ai. The downloadable apps are packed with PyInstaller and AppImage.

## Measurements in this repo
- `reference/passport_M0.txt`, `reference/colorchecker_sg_M0.txt`: spectral reflectance (380–730 nm) of the
  ColorChecker Passport and ColorChecker SG used in the chart shots, measured with an i1Pro 3 (M0).
- `samples/chart_shoot_daylight.csv`: the daylight at the chart shoot (6471 K), i1Pro 3.
- `samples/chart_raw_patches.json`: raw patch values of the chart shots DSC00294, 296 and 297; `samples/charts.json`: where
  the patches were. The photos of the charts are not published.
- `results/chart_patches.json`: patch values of the calibration shots (Passport and SG
  under a D50 LED and Std. A tungsten); `results/dr_bracket.json`: patch luminance and noise through two exposure brackets.

## Further reading
- Sony's patents on four-colour CFAs place the emerald peak between 480 and 570 nm.
- dpreview review of the DSC-F828 (manufacturer's colour claims, no measurements).
- discuss.pixls.us threads on RGBE support in RawTherapee and Filmulator.
- Sample F828 raws: raw.pixls.us (Sony / DSC-F828).
- Searched without finding F828 curves: Jiang et al. 2013, SPECTACLE, Tominaga 2021, Solomatov & Akkaynak 2023.
