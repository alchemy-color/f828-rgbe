#!/bin/bash
# dist/F828 RGBE (PyInstaller) -> one AppImage file
set -euo pipefail
d=AppDir; rm -rf $d; mkdir -p $d/usr; mv "dist/F828 RGBE" $d/usr/app
cp packaging/icon.png $d/f828-rgbe.png
printf '[Desktop Entry]\nType=Application\nName=F828 RGBE\nComment=Sony DSC-F828 raws to DNG\nExec=f828-rgbe\nIcon=f828-rgbe\nCategories=Graphics;Photography;\nTerminal=false\n' > $d/f828-rgbe.desktop
printf '#!/bin/sh\nexec "$(dirname "$(readlink -f "$0")")/usr/app/f828-rgbe" "$@"\n' > $d/AppRun; chmod +x $d/AppRun
curl -fsSL -o appimagetool https://github.com/AppImage/appimagetool/releases/download/1.9.0/appimagetool-x86_64.AppImage
sha256sum appimagetool; chmod +x appimagetool
ARCH=x86_64 ./appimagetool --appimage-extract-and-run $d F828-RGBE-Linux-x86_64.AppImage
