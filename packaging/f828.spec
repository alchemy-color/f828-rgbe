# PyInstaller recipe: pyinstaller packaging/f828.spec  ->  dist/F828 RGBE/
# The app's own files go in as they are (app/gui, app/scripts, app/docs ...); only the libraries they import are collected.
import ast, glob, importlib.util, os, sys
from PyInstaller.utils.hooks import collect_all, collect_data_files

ROOT = os.path.dirname(SPECPATH); at = lambda *p: os.path.join(ROOT, *p)
SCRIPTS = ['f828_to_3ch', 'demosaic', 'par', 'net', 'srf_exif', 'config', 'wbcal', 'lens', 'dcp_read', 'decoder', 'neural_dn', 'upscale', 'blotch', 'sharpen', 'emerald_dn',
           'chart_eval', 'ssf_estimate', 'make_profiles']
own = [at('gui', 'server.py'), at('gui', 'system.py')] + [at('scripts', s + '.py') for s in SCRIPTS]
local = {os.path.basename(p)[:-3] for p in glob.glob(at('scripts', '*.py')) + glob.glob(at('gui', '*.py'))}
SKIP = {'matplotlib', 'fitz', 'pymupdf', 'skimage', 'tifffile', 'tkinter', 'IPython', 'pytest'}      # figures and research only
need = set()
for p in own:
    for n in ast.walk(ast.parse(open(p, encoding='utf-8').read())):
        if isinstance(n, ast.Import): need |= {a.name for a in n.names}
        elif isinstance(n, ast.ImportFrom) and n.module and not n.level: need.add(n.module); need |= {f'{n.module}.{a.name}' for a in n.names if a.name != '*'}
def module(m):                                        # `from PIL import ImageDraw` names a module, `from math import pi` does not
    try: return importlib.util.find_spec(m) is not None
    except (ImportError, ValueError, AttributeError): return False
need = sorted(m for m in need if m.split('.')[0] not in local | SKIP and module(m))

data = [(p, os.path.join('app', os.path.relpath(os.path.dirname(p), ROOT))) for p in own + [at('gui', 'index.html'), at('gui', 'icon.svg')]]
for d in ('docs/*.js', 'docs/*.css', 'docs/*.json', 'docs/help/*', 'docs/models/*', 'profiles/*.dcp', 'data/looks/*', 'results/*.json', 'results/real/*.json', 'reference/*', 'samples/*.json', 'samples/*.csv'):
    data += [(p, os.path.join('app', os.path.dirname(d))) for p in glob.glob(at(*d.split('/')))]
data += [(at('LICENSE'), '.')]
ob, oh, od = [], [], []
for m in ('onnxruntime', 'rawpy'):
    d, b, h = collect_all(m, filter_submodules=lambda n: not n.startswith(('onnxruntime.tools', 'onnxruntime.transformers', 'onnxruntime.quantization', 'onnxruntime.training')))
    od += d; ob += b; oh += h

a = Analysis([at('packaging', 'launch.py')], pathex=[at('gui')], datas=data + od + collect_data_files('colour'), binaries=ob, hiddenimports=need + oh, excludes=sorted(SKIP))
exe = EXE(PYZ(a.pure), a.scripts, [('X utf8=1', None, 'OPTION')], exclude_binaries=True, name='F828 RGBE' if os.name == 'nt' else 'f828-rgbe', icon=at('packaging', 'icon.ico'), console=sys.platform == 'darwin', upx=False)
coll = COLLECT(exe, a.binaries, a.datas, name='F828 RGBE', upx=False)
