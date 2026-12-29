"""The EXIF of an F828 .SRF (a TIFF), read directly: the tags the converter and the app need, named as ExifTool names them.
The same tags as readMeta() in web/srf.js."""
import struct

NAMES = {0x829a: 'ExposureTime', 0x829d: 'FNumber', 0x8822: 'ExposureProgram', 0x8827: 'ISO', 0x9003: 'DateTimeOriginal', 0x9004: 'CreateDate',
         0x9204: 'ExposureCompensation', 0x9207: 'MeteringMode', 0x9208: 'LightSource', 0x9209: 'Flash', 0x920a: 'FocalLength', 0xa403: 'WhiteBalance', 0xa405: 'FocalLengthIn35mmFormat'}
NAMES0 = {0x100: 'ImageWidth', 0x101: 'ImageHeight', 0x10f: 'Make', 0x110: 'Model', 0x132: 'ModifyDate'}
LIGHT = {0: 'Unknown', 1: 'Daylight', 2: 'Fluorescent', 3: 'Tungsten (Incandescent)', 4: 'Flash', 9: 'Fine Weather', 10: 'Cloudy', 11: 'Shade',
         12: 'Daylight Fluorescent', 13: 'Day White Fluorescent', 14: 'Cool White Fluorescent', 15: 'White Fluorescent', 17: 'Standard Light A'}
SIZE = {1: 1, 2: 1, 3: 2, 4: 4, 5: 8, 7: 1, 9: 4, 10: 8}


def read(path):
    """{name: value}; {} when it is not a TIFF."""
    with open(path, 'rb') as f:
        head = f.read(8); e = {b'II': '<', b'MM': '>'}.get(head[:2])
        if not e or len(head) < 8: return {}
        def at(o, n): f.seek(o); return f.read(n)
        def ifd(o, names):
            n = struct.unpack(e + 'H', at(o, 2))[0]; b = at(o + 2, 12 * n); out = {}
            for i in range(len(b) // 12):
                tag, typ, cnt = struct.unpack_from(e + 'HHI', b, 12 * i)
                if tag not in names or typ not in SIZE: continue
                n = SIZE[typ] * cnt; v = b[12 * i + 8:12 * i + 12]
                if n > 4: v = at(struct.unpack(e + 'I', v)[0], min(n, 1024))
                if typ == 2: out[names[tag]] = v[:cnt].split(b'\0')[0].decode('latin-1').strip(); continue
                if typ in (5, 10): a, d = struct.unpack_from(e + ('ii' if typ == 10 else 'II'), v); out[names[tag]] = a / d if d else 0
                else: out[names[tag]] = struct.unpack_from(e + {1: 'B', 7: 'B', 3: 'H', 4: 'I', 9: 'i'}[typ], v)[0]
            return out
        i0 = ifd(struct.unpack(e + 'I', head[4:])[0], {**NAMES0, 0x8769: 'exif'}); x = i0.pop('exif', None)
        d = {**i0, **(ifd(x, NAMES) if x else {})}
    if 'LightSource' in d: d['LightSource'] = LIGHT.get(d['LightSource'], str(d['LightSource']))
    return d
