"""What differs between macOS, Windows and Linux: settings folder, folder dialog, showing a file, finding a dropped raw."""
import os, shutil, subprocess, sys

HOME = os.path.expanduser('~')
WIN, MAC = os.name == 'nt', sys.platform == 'darwin'
APPDATA = os.environ.get('APPDATA') or os.path.join(HOME, 'AppData', 'Roaming')
SETTINGS = os.path.join(HOME, 'Library/Application Support') if MAC else APPDATA if WIN else os.environ.get('XDG_CONFIG_HOME') or os.path.join(HOME, '.config')
SETTINGS = os.path.join(SETTINGS, 'F828 RGBE')
_ADOBE = os.path.join(HOME, 'Library/Application Support') if MAC else APPDATA if WIN else None
ACR_PROFILES = _ADOBE and os.path.join(_ADOBE, 'Adobe', 'CameraRaw', 'CameraProfiles', 'F828 RGBE 3ch')      # None: there is no Camera Raw
SHOW = 'Show in Finder' if MAC else 'Show in Explorer' if WIN else 'Show in folder'


def page(p):
    """A path as the page uses it: with / on every system."""
    return p.replace('\\', '/') if WIN and p else p


def folder(p):
    """A folder as it came from the page. D: alone would mean the folder Windows was last in on that drive."""
    p = os.path.expanduser(p.strip()); return page(p + '/' if WIN and p[1:] == ':' else p)


def env():
    """For programs started from the packaged app: without the libraries it brings along (PyInstaller, AppImage)."""
    e = dict(os.environ)
    if getattr(sys, 'frozen', False):
        for k in ('LD_LIBRARY_PATH', 'GTK_PATH', 'GIO_MODULE_DIR'):
            o = e.pop(k + '_ORIG', None); e.pop(k, None)
            if o: e[k] = o
    return e


def _run(a, **k):
    if WIN: k['creationflags'] = subprocess.CREATE_NO_WINDOW
    return subprocess.run(a, capture_output=True, text=True, encoding='utf-8', errors='replace', stdin=subprocess.DEVNULL, env={**env(), **k.pop('more', {})}, **k)


_PS = """[Console]::OutputEncoding = [Text.Encoding]::UTF8; Add-Type -AssemblyName System.Windows.Forms
$o = New-Object Windows.Forms.Form -Property @{TopMost = $true; ShowInTaskbar = $false; Opacity = 0}; $o.Show(); $o.Activate()
$d = New-Object Windows.Forms.FolderBrowserDialog -Property @{Description = $env:F828_PROMPT; ShowNewFolderButton = $true}
if ($d.ShowDialog($o) -eq 'OK') { [Console]::Write($d.SelectedPath) }; $o.Close()"""


def choose(prompt):
    """Native folder dialog, in front. -> (path or None, error or None); cancelled = (None, None); (None, 'type') = there is no dialog, the page asks for the path."""
    if MAC:
        p = prompt.replace('\\', '').replace('"', "'")
        r = _run(['osascript', '-e', 'activate', '-e', f'POSIX path of (choose folder with prompt "{p}")'], timeout=600)
        if r.returncode == 0: return r.stdout.strip().rstrip('/'), None
        return None, None if '-128' in r.stderr else r.stderr.strip() or 'The folder dialog failed'
    if WIN:
        r = _run(['powershell', '-NoProfile', '-STA', '-ExecutionPolicy', 'Bypass', '-Command', _PS], timeout=600, more={'F828_PROMPT': prompt})
        if r.returncode: return None, 'type'
        return (folder(r.stdout) if r.stdout.strip() else None), None
    for a in (['zenity', '--file-selection', '--directory', '--title', prompt], ['kdialog', '--title', prompt, '--getexistingdirectory', HOME]):
        if not shutil.which(a[0]): continue
        r = _run(a, timeout=600)
        if r.returncode == 0 and r.stdout.strip(): return r.stdout.rstrip('\n').rstrip('/') or '/', None
        if r.returncode == 1: return None, None
    return None, 'type'


def show(p):
    """A file or folder in Finder, Explorer or the file manager."""
    f = os.path.isfile(p)
    if MAC: subprocess.run(['open', '-R', p] if f else ['open', p])
    elif WIN: subprocess.Popen(f'explorer /select,"{os.path.normpath(p)}"' if f else ['explorer', os.path.normpath(p)])
    else: subprocess.Popen(['xdg-open', os.path.dirname(p) if f else p], env=env(), stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def find(name):
    """Files of this name anywhere on the disk, where the system has an index of them (Spotlight)."""
    if not MAC: return []
    try: return _run(['mdfind', f'kMDItemFSName == "{name}"c'], timeout=8).stdout.splitlines()
    except (OSError, subprocess.TimeoutExpired): return []
