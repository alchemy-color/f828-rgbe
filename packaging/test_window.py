"""Starts the built app as a user does: a page opens by itself, a second start uses the same one, and the app ends when the page is closed."""
import json, os, subprocess, sys, time, urllib.request

cmd = sys.argv[1:]; URL = 'http://127.0.0.1:8828'


def up():
    try: return json.load(urllib.request.urlopen(URL + '/api/config', timeout=2))
    except Exception: return None


def wait(f, s, what):
    t = time.time()
    while time.time() - t < s:
        r = f()
        if r: return r
        time.sleep(.5)
    raise SystemExit('FAILED: ' + what)


p = subprocess.Popen(cmd); c = wait(up, 90, 'the app did not start'); print('started; folders', c['folders'], '| show:', c['show'], '| window:', c['window'])
assert c['folders'] == [] and c['window']
q = subprocess.Popen(cmd); assert q.wait(60) == 0 and p.poll() is None; print('a second start ends, the first stays')
page = urllib.request.urlopen(URL + '/api/alive'); page.read(3); time.sleep(3)
if os.name == 'nt':
    n = subprocess.run(['tasklist'], capture_output=True, text=True).stdout.count('msedge.exe'); print('Edge processes', n); assert n
    subprocess.run(['taskkill', '/F', '/IM', 'msedge.exe'], capture_output=True)
    import ctypes as C, threading      # the folder dialog: really on the screen, and cancelled the way a person would
    from ctypes import wintypes as T
    u = C.WinDLL('user32'); u.FindWindowW.restype = u.GetWindow.restype = T.HWND; u.GetWindow.argtypes = [T.HWND, C.c_uint]; u.IsWindowVisible.argtypes = [T.HWND]; u.PostMessageW.argtypes = [T.HWND, C.c_uint, T.WPARAM, T.LPARAM]; got = []
    ask = lambda: got.append(json.load(urllib.request.urlopen(urllib.request.Request(URL + '/api/choose_folder', json.dumps({'prompt': 'Folder é test'}).encode()), timeout=80)))
    threading.Thread(target=ask, daemon=True).start(); h = wait(lambda: u.FindWindowW('#32770', 'Folder é test'), 40, 'no folder dialog'); wait(lambda: u.IsWindowVisible(h), 10, 'the folder dialog is hidden')
    r = T.RECT(); u.GetWindowRect(T.HWND(h), C.byref(r)); time.sleep(2); u.PostMessageW(h, 0x10, 0, 0); wait(lambda: got, 20, 'the folder dialog did not close'); print('folder dialog', r.right - r.left, 'x', r.bottom - r.top, got[0]); assert got[0].get('path') is None and 'error' not in got[0], got
else:
    import threading; got = []      # the folder dialog (zenity): on the screen, and a folder chosen in it comes back
    out = lambda *a: subprocess.run(a, capture_output=True, text=True).stdout.strip()
    ask = lambda: got.append(json.load(urllib.request.urlopen(urllib.request.Request(URL + '/api/choose_folder', json.dumps({'prompt': 'Folder é test'}).encode()), timeout=80)))
    wait(lambda: out('xdotool', 'search', '--onlyvisible', '--name', '^F828 RGBE$'), 60, 'no app window'); time.sleep(5)      # opening, it takes the keyboard
    threading.Thread(target=ask, daemon=True).start(); w = wait(lambda: out('xdotool', 'search', '--onlyvisible', '--name', 'Folder é test'), 40, 'no folder dialog').split()[0]; time.sleep(3)
    os.makedirs('out', exist_ok=True); subprocess.run(['import', '-window', 'root', 'out/window.png']); subprocess.run(['xdotool', 'windowactivate', '--sync', w]); subprocess.run(['xdotool', 'type', '--delay', '60', '/tmp']); time.sleep(2); subprocess.run(['import', '-window', 'root', 'out/window2.png'])
    for _ in range(3):      # the first may only take the suggestion
        if not got: subprocess.run(['xdotool', 'windowactivate', w], capture_output=True); subprocess.run(['xdotool', 'key', 'Return']); time.sleep(3)
    wait(lambda: got, 20, 'the folder dialog did not close'); print('folder dialog', got[0]); assert os.path.isdir(got[0].get('path', '')), got
    subprocess.run(['pkill', '-f', 'user-data-dir=.*F828 RGBE/window'])
time.sleep(8); assert p.poll() is None, 'the app ended while a page was open'
page.close(); wait(lambda: p.poll() is not None, 60, 'the app did not end with its page'); print('ended with its page', p.returncode)
