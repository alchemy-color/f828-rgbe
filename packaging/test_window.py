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
    sys.path.insert(0, 'gui'); import system as Y      # the dialog itself needs a person: only that its script is sound
    t = Y._PS.split('if ($d')[0]; r = Y._run(['powershell', '-NoProfile', '-STA', '-ExecutionPolicy', 'Bypass', '-Command', t + '[Console]::Write($d.Description + "é")'], timeout=90, more={'F828_PROMPT': 'Choose é'})
    print('dialog script:', r.stdout, r.stderr); assert r.returncode == 0 and r.stdout.endswith('Choose éé')
else:
    subprocess.run(['pkill', '-f', 'user-data-dir=.*F828 RGBE/window'])
time.sleep(8); assert p.poll() is None, 'the app ended while a page was open'
page.close(); wait(lambda: p.poll() is not None, 60, 'the app did not end with its page'); print('ended with its page', p.returncode)
