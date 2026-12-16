#!/bin/sh
# DSC01867: sunlit white walls, camera set to Daylight. Run from the repo root.
set -e
mkdir -p out
# For DaVinci Resolve (and most apps): Bayer DNG, camera white balance, R,G,B colour matrix, lens corrections.
python scripts/f828_to_3ch.py samples/DSC01867.SRF out/DSC01867_resolve.dng --mode bayer --wb asshot
# For Lightroom / Camera Raw: linear DNG, plus neural denoise at 50 % (needs: python scripts/get_model.py).
if python -c "import sys; sys.path.insert(0, 'scripts'); import neural_dn; sys.exit(0 if neural_dn.available() else 1)"; then
  python scripts/f828_to_3ch.py samples/DSC01867.SRF out/DSC01867_lightroom_nr50.dng --mode linear --wb asshot --denoise 0.5
else
  python scripts/f828_to_3ch.py samples/DSC01867.SRF out/DSC01867_lightroom.dng --mode linear --wb asshot
fi
ls -l out
