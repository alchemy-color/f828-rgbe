"""The packaged desktop app (on Macs only its server: window.swift is the window): starts gui/server.py on this computer, shows it in a window of Edge or Chrome (else in the
usual browser), and ends when that page is closed. `--selftest <raw> <folder>` converts one raw through the app and leaves a report."""
import json, os, shutil, subprocess, sys, threading, time, urllib.request, webbrowser

FROZEN = getattr(sys, 'frozen', False)
APP = os.path.join(sys._MEIPASS, 'app') if FROZEN else os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path[:0] = [os.path.join(APP, 'gui'), os.path.join(APP, 'scripts')]
import system as Y

PORTS = range(8828, 8848)      # the first free one: the page keeps its own settings per address


def running(port):
    """Is this app already open there?"""
    try: return 'dcps' in json.load(urllib.request.urlopen(f'http://127.0.0.1:{port}/api/config', timeout=1))
    except Exception: return False


def window(url):
    """A window without the browser's bars, where Edge, Chrome or Chromium is installed."""
    if Y.WIN:
        roots = [os.environ.get(k) for k in ('ProgramFiles(x86)', 'ProgramFiles', 'LOCALAPPDATA')]
        found = [p for t in ('Microsoft/Edge/Application/msedge.exe', 'Google/Chrome/Application/chrome.exe') for r in roots if r and os.path.isfile(p := os.path.join(r, t))]
    else:
        found = [p for n in ('google-chrome', 'google-chrome-stable', 'chromium', 'chromium-browser', 'microsoft-edge', 'brave-browser') if (p := shutil.which(n)) and '/snap/' not in os.path.realpath(p)]
    for p in found:
        try:
            subprocess.Popen([p, f'--app={url}', f'--user-data-dir={os.path.join(Y.SETTINGS, "window")}', '--no-first-run', '--no-default-browser-check', '--window-size=1360,900'],
                             env=Y.env(), stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            return
        except OSError: pass
    old = dict(os.environ); os.environ.clear(); os.environ.update(Y.env())
    try: webbrowser.open(url)
    finally: os.environ.clear(); os.environ.update(old)


def serve(port):
    import server as S
    if FROZEN: S.DEFAULT['folders'] = []
    S._alive = 0; h = S.make(port); threading.Thread(target=h.serve_forever, daemon=True).start(); return S


def selftest(raw, out):
    """What a user does, through the app's own requests."""
    out = os.path.abspath(out); os.makedirs(out, exist_ok=True); os.environ['F828_GUI_CONF'] = os.path.join(out, 'gui.json'); port = 8990; t0 = time.time(); rep = {}
    S = serve(port); base = f'http://127.0.0.1:{port}'
    def ask(path, body=None, raw=False, headers={}):
        try: r = urllib.request.urlopen(urllib.request.Request(base + path, None if body is None else json.dumps(body).encode(), headers), timeout=1500).read()
        except urllib.error.HTTPError as e:
            if not headers: raise RuntimeError(f'{path}: {e.read().decode()}') from None
            raise
        return r if raw else json.loads(r)
    folder = os.path.join(out, 'Raws é 1'); os.makedirs(folder, exist_ok=True); shutil.copy2(raw, folder)      # a name that is not plain ASCII
    ask('/api/config', {'folders': [folder]}); L = ask('/api/list'); assert len(L) == 1, L; p = L[0]['path']; q = urllib.parse.quote(p); assert '\\' not in p, p
    rep['info'] = ask(f'/api/info?path={q}'); assert rep['info']['iso'] == 64, rep['info']
    assert ask(f'/api/thumb?path={q}', raw=True)[:2] == b'\xff\xd8'; assert b'</html>' in ask('/', raw=True)
    for f in ('/style.css', '/convert.js', '/gpu.js', '/pages.js', '/blotch.js', '/icon.svg'): assert len(ask(f, raw=True)) > 200, f
    assert len(ask(f'/api/linear?path={q}&wb=asshot&proj=adobe&w=1400', raw=True)) > 1e6
    c = ask('/api/config'); assert all(d['ok'] for d in c['dcps']), c['dcps']; rep['missing'] = [c[k] for k in ('denoise_missing', 'upscale_missing', 'decoder_missing')]; assert not any(rep['missing']), rep
    assert 'projections' in ask('/api/tech'); assert ask('/api/calib')['looks']
    for bad in ({'Origin': 'https://example.com'}, {'Host': 'example.com'}):      # another website may not ask
        try: ask('/api/list', headers=bad); raise AssertionError(f'answered {bad}')
        except urllib.error.HTTPError as e: assert e.code == 403
    import net; rep['gpu'] = net.gpu(); look = c['dcps'][0]['path']; one = {'mode': 'bayer', 'wb': 'asshot', 'proj': 'adobe', 'dcp': look, 'lens': True, 'items': [{'path': p}]}
    for name, o in (('plain', {}), ('denoise', {'denoise': .25, 'chroma': 1}), ('2x', {'mode': 'linear', 'upscale': '4ch', 'denoise': .25, 'chroma': 1, 'sharpen': .5}), ('bw', {'mode': 'bw', 'sharpen': .5, 'denoise': 0})):
        t = time.time(); r = ask('/api/convert', {**one, **o})['results'][0]; assert 'error' not in r, r
        rep[name] = {'sec': round(time.time() - t, 1), 'file': os.path.basename(r['dst'])}; os.replace(r['dst'], os.path.join(out, name + '.dng'))
    import decoder, neural_dn; rep['ran on'] = {'decoder': decoder.NET.kind or 'cpu', 'denoise': neural_dn.NET.kind or 'cpu'}
    r = urllib.request.urlopen(base + '/api/alive'); r.read(3); time.sleep(.3); a = S._alive; r.close(); time.sleep(5); assert (a, S._alive) == (1, 0), (a, S._alive)      # a closed page is noticed
    shutil.rmtree(folder); rep['total'] = round(time.time() - t0, 1); json.dump(rep, open(os.path.join(out, 'report.json'), 'w'), indent=1); print(json.dumps(rep, indent=1), flush=True)


def child(port):
    """The server alone, for the Mac app (window.swift); ends with it."""
    S = serve(port); S._alive = None
    while sys.stdin.buffer.read(1): pass
    os._exit(0)


def main():
    if len(sys.argv) > 2 and sys.argv[1] == '--serve': return child(int(sys.argv[2]))
    if len(sys.argv) > 1 and sys.argv[1] == '--selftest':
        try: selftest(*sys.argv[2:4])
        except BaseException:
            import traceback; e = traceback.format_exc(); os.makedirs(sys.argv[3], exist_ok=True); open(os.path.join(sys.argv[3], 'error.txt'), 'w', encoding='utf-8').write(e); print(e, flush=True); os._exit(1)
        os._exit(0)
    for port in PORTS:
        if running(port): return window(f'http://127.0.0.1:{port}/')
        try: S = serve(port); break
        except OSError: continue
    else: return
    window(f'http://127.0.0.1:{port}/'); seen, last = False, time.monotonic()
    while True:
        time.sleep(1); now = time.monotonic()
        if S._alive or S._busy: last = now; seen = seen or bool(S._alive)
        elif now - last > (12 if seen else 600): os._exit(0)      # closed (a reload comes back at once), or no page ever came


if __name__ == '__main__':
    if FROZEN:                                       # there is no terminal: messages go to a file
        os.makedirs(Y.SETTINGS, exist_ok=True)
        if sys.stdout is None or sys.stderr is None: sys.stdout = sys.stderr = open(os.path.join(Y.SETTINGS, 'log.txt'), 'w', encoding='utf-8', buffering=1)
    import urllib.error, urllib.parse
    main()
