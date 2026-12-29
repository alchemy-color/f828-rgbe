#!/bin/bash
# dist/F828 RGBE (PyInstaller) -> one AppImage file
set -euo pipefail
d=AppDir; rm -rf $d; mkdir -p $d/usr; mv "dist/F828 RGBE" $d/usr/app
cp packaging/icon.png $d/f828-rgbe.png
printf '[Desktop Entry]\nType=Application\nName=F828 RGBE\nComment=Sony DSC-F828 raws to DNG\nExec=f828-rgbe\nIcon=f828-rgbe\nCategories=Graphics;Photography;\nTerminal=false\n' > $d/f828-rgbe.desktop
printf '#!/bin/sh\nexec "$(dirname "$(readlink -f "$0")")/usr/app/f828-rgbe" "$@"\n' > $d/AppRun; chmod +x $d/AppRun
curl -fsSL -o appimagetool https://github.com/AppImage/appimagetool/releases/download/1.9.0/appimagetool-x86_64.AppImage
echo '46fdd785094c7f6e545b61afcfb0f3d98d8eab243f644b4b17698c01d06083d1  appimagetool' | sha256sum -c; chmod +x appimagetool
ARCH=x86_64 ./appimagetool --appimage-extract-and-run $d F828-RGBE-Linux-x86_64.AppImage
