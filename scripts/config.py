"""Machine-specific paths. Defaults are portable; override any key in config.local.json at the repo root
(not committed). See config.example.json."""
import json, os

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
_HOME = os.path.expanduser('~')
DEFAULTS = {
    'raw_folders': [os.path.join(ROOT, 'samples')],          # GUI's first-launch raw folders
    'out_dir': os.path.join(_HOME, 'Pictures', 'F828 DNG'),  # GUI's first-launch output folder
    'models_dir': os.path.join(_HOME, '.cache', 'f828-rgbe', 'models'),  # neural denoise model (scripts/get_model.py)
    'dcps': [],                     # [[label, path], ...] your own F828 DCPs: 3-channel copies are made for every projection
    # [[label, path], ...] the looks offered for embedding in the DNG (Profile menu); paths may be relative to the repo.
    # "Calibrated" (no table, the DNG's own matrices) is always first. Real / Standard SOOC = the in-camera JPEG modes.
    'looks': [['Real SOOC', 'data/looks/Sony DSC-F828 - Real SOOC.dcp'], ['Standard SOOC', 'data/looks/Sony DSC-F828 - Standard SOOC.dcp']],
    'passport_ref': os.path.join(ROOT, 'reference', 'passport_M0.txt'),     # chart reference Lab (CGATS)
    'sg_ref': os.path.join(ROOT, 'reference', 'colorchecker_sg_M0.txt'),
    # [key, name, source]: lights the colour matrices are optimised for. source = 'CIE:<illuminant>' (colour-science
    # names) or a spectrum file (relative to the repo). The first one ('daylight') is the default.
    'lights': [['daylight', 'CIE D65 daylight', 'CIE:D65'], ['d50', 'CIE D50', 'CIE:D50'], ['tungsten', 'CIE A tungsten', 'CIE:A'],
               ['fluorescent', 'CIE F2 cool white fluorescent', 'CIE:FL2'], ['led', 'CIE LED-B3 white LED', 'CIE:LED-B3']],
    'public_spectra': '',           # optional .npz of reflectances for the optimised matrices; default: the chart measurements
}
_local = os.path.join(ROOT, 'config.local.json')
CFG = {**DEFAULTS, **(json.load(open(_local)) if os.path.isfile(_local) else {})}


def get(k):
    v = CFG[k]
    return os.path.expanduser(v) if isinstance(v, str) else v


def looks():
    """[(label, absolute path)] of the embeddable looks."""
    return [(l, p if os.path.isabs(os.path.expanduser(p)) else os.path.join(ROOT, p)) for l, p in CFG['looks']]
