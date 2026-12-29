# Building the apps yourself

You need Python 3.12 and this repository (`git clone https://github.com/alchemy-color/f828-rgbe`, or *Code › Download ZIP*).
Build on the system you want the app for, from the repository's main folder. These are the commands [GitHub runs](../.github/workflows/build.yml).

If you only want to run the app, building is not needed: see *Desktop app from source* in the [README](../README.md#quick-start).

## Mac (Apple silicon, macOS 14 or newer)
Needs Apple's command line tools: `xcode-select --install`.
```bash
python3.12 -m venv build-env && source build-env/bin/activate
pip install -r packaging/requirements.txt onnxruntime pyinstaller
pyinstaller --noconfirm packaging/f828.spec
bash packaging/macapp.sh
```
-> `F828 RGBE.app`, and the same zipped. An app you built yourself opens without the security warning.

## Windows (PowerShell)
```powershell
py -3.12 -m venv build-env; build-env\Scripts\Activate.ps1
pip install -r packaging/requirements.txt onnxruntime-directml pyinstaller
pyinstaller --noconfirm packaging/f828.spec
```
-> `dist\F828 RGBE\F828 RGBE.exe`. Keep the whole folder together.

## Linux (Intel/AMD)
```bash
python3.12 -m venv build-env && source build-env/bin/activate
pip install -r packaging/requirements.txt onnxruntime pyinstaller
pyinstaller --noconfirm packaging/f828.spec
```
-> `dist/F828 RGBE/f828-rgbe`. For one file: `sudo apt install desktop-file-utils`, then `bash packaging/appimage.sh`
(it downloads [appimagetool](https://github.com/AppImage/appimagetool)) -> `F828-RGBE-Linux-x86_64.AppImage`.

## Check it
Add `--selftest samples/DSC01867.SRF out` to the program (on a Mac: `"F828 RGBE.app/Contents/Resources/server/f828-rgbe"`).
It converts the sample raw four ways and writes `out/report.json`, or `out/error.txt` if something is wrong.
