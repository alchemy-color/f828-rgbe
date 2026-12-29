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
    return subprocess.run(a, capture_output=True, text=True, encoding='utf-8', errors='replace', stdin=subprocess.DEVNULL, env=env(), **k)


def _pick(prompt):
    """Windows' own folder picker (IFileOpenDialog), in front of the window it was asked from. -> path or None."""
    import ctypes as C
    ole, user, void, dword = C.OleDLL('ole32'), C.WinDLL('user32'), C.c_void_p, C.c_ulong
    def guid(s): a, b, c, *d = s.split('-'); return (C.c_ubyte * 16).from_buffer_copy(b''.join(bytes.fromhex(x)[::-1] for x in (a, b, c)) + bytes.fromhex(''.join(d)))
    def call(o, n, *a, types=()):                    # method n of a COM object; raises OSError on failure
        table = C.cast(o, C.POINTER(C.POINTER(void)))[0]; return C.WINFUNCTYPE(C.HRESULT, void, *types)(table[n])(o, *a)
    def release(o): C.WINFUNCTYPE(C.c_ulong, void)(C.cast(o, C.POINTER(C.POINTER(void)))[0][2])(o)
    user.GetForegroundWindow.restype = void
    try: user.SetThreadDpiAwarenessContext.argtypes = [void]; user.SetThreadDpiAwarenessContext(void(-4))      # sharp on high-density screens
    except AttributeError: pass
    ole.CoInitializeEx(None, 2); d = void()
    try:
        ole.CoCreateInstance(guid('dc1c5a9c-e88a-4dde-a5a1-60f82a20aef7'), None, 1, guid('d57c7288-d4ad-4768-be02-9d969532d960'), C.byref(d))
        o = dword(); call(d, 10, C.byref(o), types=[void]); call(d, 9, o.value | 0x20 | 0x40, types=[dword]); call(d, 17, prompt, types=[C.c_wchar_p])      # folders only, real ones
        try: call(d, 3, user.GetForegroundWindow(), types=[void])
        except OSError as e:
            if e.winerror & 0xffffffff == 0x800704C7: return None      # cancelled
            raise
        item, s = void(), void(); call(d, 20, C.byref(item), types=[void])
        try: call(item, 5, 0x80058000, C.byref(s), types=[dword, void]); return C.wstring_at(s)
        finally: ole.CoTaskMemFree.restype = None; ole.CoTaskMemFree(s); release(item)
    finally:
        if d: release(d)
        ole.CoUninitialize.restype = None; ole.CoUninitialize()


def choose(prompt):
    """Native folder dialog, in front. -> (path or None, error or None); cancelled = (None, None); (None, 'type') = there is no dialog, the page asks for the path."""
    if MAC:
        p = prompt.replace('\\', '').replace('"', "'")
        r = _run(['osascript', '-e', 'activate', '-e', f'POSIX path of (choose folder with prompt "{p}")'], timeout=600)
        if r.returncode == 0: return r.stdout.strip().rstrip('/'), None
        return None, None if '-128' in r.stderr else r.stderr.strip() or 'The folder dialog failed'
    if WIN:
        try: p = _pick(prompt)
        except Exception as e: print('folder dialog:', e, flush=True); return None, 'type'
        return (folder(p) if p else None), None
    for a in (['zenity', '--file-selection', '--directory', '--title', prompt, '--filename', os.path.join(HOME, '')], ['kdialog', '--title', prompt, '--getexistingdirectory', HOME]):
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
