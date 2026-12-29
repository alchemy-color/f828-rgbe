"""Download the original archive of the neural denoise model (darktable's rawdenoise-nind, GPL-3.0) into config models_dir.
Not needed to use the converter: the repository includes the model (docs/models/model_linear.onnx).

    python scripts/get_model.py

57.7 MB from github.com/darktable-org/darktable-ai (release-5.6.0), checked against its published sha256."""
import hashlib, os, sys, urllib.request, zipfile
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import config

URL = 'https://github.com/darktable-org/darktable-ai/releases/download/release-5.6.0/rawdenoise-nind.dtmodel'
SHA256 = 'd71b5f1e727c85a359e6f74dca9e2016c9d8fc3e2f7ac3e9b347d80ceca969af'

if __name__ == '__main__':
    d = os.path.join(config.get('models_dir'), 'rawdenoise-nind'); os.makedirs(d, exist_ok=True)
    pkg = os.path.join(d, 'rawdenoise-nind.dtmodel')
    if not os.path.isfile(pkg):
        print('downloading', URL); urllib.request.urlretrieve(URL, pkg + '.part'); os.replace(pkg + '.part', pkg)
    h = hashlib.sha256(open(pkg, 'rb').read()).hexdigest()
    if h != SHA256: sys.exit(f'checksum mismatch: {h}')
    with zipfile.ZipFile(pkg) as z:
        for n in z.namelist():
            if n.endswith(('.onnx', 'config.json')):
                open(os.path.join(d, os.path.basename(n)), 'wb').write(z.read(n))
    print('model ready in', d)
