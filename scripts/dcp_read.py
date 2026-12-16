"""Minimal DCP (DNG Camera Profile) reader: matrices, tables, tone curve."""
import struct, sys, numpy as np
TAGS = {50721:'ColorMatrix1',50722:'ColorMatrix2',50723:'CameraCalibration1',50724:'CameraCalibration2',
        50725:'ReductionMatrix1',50726:'ReductionMatrix2',50778:'CalibrationIlluminant1',50779:'CalibrationIlluminant2',
        50964:'ForwardMatrix1',50965:'ForwardMatrix2',50936:'ProfileName',50937:'HueSatMapDims',50938:'HueSatMap1',
        50939:'HueSatMap2',50940:'ToneCurve',50981:'LookTableDims',50982:'LookTable',50941:'EmbedPolicy',
        50708:'UniqueCameraModel',51108:'LookTableEncoding',51109:'BaselineExposureOffset',51110:'DefaultBlackRender',
        51107:'HueSatMapEncoding'}
FMT = {1:('B',1),2:('s',1),3:('H',2),4:('I',4),5:('II',8),7:('B',1),9:('i',4),10:('ii',8),11:('f',4),12:('d',8)}
def read(path):
    b = open(path,'rb').read(); e = '<' if b[:2]==b'II' else '>'
    off = struct.unpack(e+'I', b[4:8])[0]; n = struct.unpack(e+'H', b[off:off+2])[0]; out = {}
    for i in range(n):
        tag, typ, cnt, val = struct.unpack(e+'HHI4s', b[off+2+12*i: off+14+12*i])
        f, sz = FMT[typ]; tot = sz*cnt
        data = val if tot <= 4 else b[struct.unpack(e+'I', val)[0]:][:tot]
        if typ == 2: v = data[:cnt].split(b'\0')[0].decode('latin1')
        elif typ in (5, 10):
            a = struct.unpack(e+f[0]*(2*cnt), data); v = np.array(a[0::2], float)/np.array(a[1::2], float)
        else: v = np.array(struct.unpack(e+f*cnt, data[:tot]))
        out[TAGS.get(tag, tag)] = v
    for k in ('ColorMatrix1','ColorMatrix2','ReductionMatrix1','ReductionMatrix2'):
        if k in out: out[k] = out[k].reshape(-1, 3)
    for k in ('ForwardMatrix1','ForwardMatrix2'):
        if k in out: out[k] = out[k].reshape(3, -1)
    for k in ('CameraCalibration1','CameraCalibration2'):
        if k in out: m = int(round(len(out[k])**.5)); out[k] = out[k].reshape(m, m)
    return out
if __name__ == '__main__':
    np.set_printoptions(precision=4, suppress=True)
    for p in sys.argv[1:]:
        d = read(p); print('==', p.split('/')[-1])
        for k, v in d.items():
            if k in ('HueSatMap1','HueSatMap2','LookTable'): print(f'  {k}: {len(v)//3} entries, max|dH|={np.abs(v[0::3]).max():.2f} sat x[{v[1::3].min():.3f},{v[1::3].max():.3f}]')
            elif k == 'ToneCurve': print(f'  ToneCurve: {len(v)//2} pts', '(linear)' if len(v)==4 else '')
            else: print(f'  {k}:', v if not isinstance(v, np.ndarray) or v.size < 2 else '\n'+str(v))
