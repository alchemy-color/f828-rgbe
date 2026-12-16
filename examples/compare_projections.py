"""One photo through every colour method -> DNGs + a contact sheet of the app's preview render.

    python examples/compare_projections.py samples/DSC01867.SRF
"""
import os, sys, importlib.util
ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..'); sys.path.insert(0, os.path.join(ROOT, 'scripts'))
from PIL import Image, ImageDraw
import io, f828_to_3ch as F, wbcal
spec = importlib.util.spec_from_file_location('srv', os.path.join(ROOT, 'gui', 'server.py')); S = importlib.util.module_from_spec(spec); spec.loader.exec_module(S)

src = sys.argv[1] if len(sys.argv) > 1 else os.path.join(ROOT, 'samples', 'DSC01867.SRF')
os.makedirs('out', exist_ok=True)
img, _ = F.load4(src, half=True); n = wbcal.neutral(img, wbcal.exif_wb(src) or 'daylight')
tiles = []
for proj in ('rgb-daylight', 'adobe', 'daylight', 'edn-daylight'):
    F.convert(src, f'out/{os.path.basename(src)[:-4]}_{proj}.dng', 'bayer', 'asshot', proj=proj)
    jpg, _ = S.render(img, n, proj, None, width=600); im = Image.open(io.BytesIO(jpg))
    ImageDraw.Draw(im).text((10, 10), proj, fill=(255, 255, 255)); tiles.append(im)
w, h = tiles[0].size; sheet = Image.new('RGB', (2 * w, 2 * h))
for i, t in enumerate(tiles): sheet.paste(t, ((i % 2) * w, (i // 2) * h))
sheet.save('out/projections.jpg', quality=88); print('out/projections.jpg')
