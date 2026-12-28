# -*- coding: utf-8 -*-
"""读取 DOS 版 SHK3.YIN 资料包目录（经 ISO 或直接文件）"""
import struct, sys
try:
    sys.stdout.reconfigure(encoding='utf-8', errors='replace')
except Exception:
    pass
from _iso import read_sector, list_dir

def find_iso_file(iso_path, want='SHK3.YIN'):
    with open(iso_path, 'rb') as f:
        pvd = read_sector(f, 16)
        root = pvd[156:156 + 34]
        lba = struct.unpack_from('<I', root, 2)[0]
        size = struct.unpack_from('<I', root, 10)[0]
        for nm, ext, dlen, flags, _ in list_dir(f, lba, size):
            if nm.upper() == want.upper():
                return ext, dlen
    raise SystemExit('not found: ' + want)

class Yin:
    def __init__(self, iso_path, yin_lba, yin_size):
        self.f = open(iso_path, 'rb')
        self.base = yin_lba * 2048
        self.size = yin_size
        self.f.seek(self.base)
        hdr = self.f.read(2)
        n = struct.unpack('<H', hdr)[0]
        self.n = n
        raw = self.f.read(n * 13)
        self.names = []
        for i in range(n):
            s = raw[i * 13:(i + 1) * 13]
            self.names.append(bytes((b - 0x64) & 0xff if b else 0 for b in s).split(b'\x00')[0].decode('latin-1'))
        self.sizes = list(struct.unpack('<%dI' % n, self.f.read(4 * n)))
        self.offs = list(struct.unpack('<%dI' % n, self.f.read(4 * n)))

    def read(self, name):
        idx = self.names.index(name)
        self.f.seek(self.base + self.offs[idx])
        return self.f.read(self.sizes[idx])

if __name__ == '__main__':
    import os
    iso = sys.argv[1] if len(sys.argv) > 1 else os.environ.get('SHK3_ISO')
    if not iso:
        raise SystemExit('用法: python _yin.py <SHK3_1.iso 路径>  (或设置环境变量 SHK3_ISO)')
    lba, sz = find_iso_file(iso)
    y = Yin(iso, lba, sz)
    print('files:', y.n, 'yin size:', sz, 'base', y.base)
    maps = [(i, nm, y.sizes[i], y.offs[i]) for i, nm in enumerate(y.names) if nm.upper().startswith('MAP') or nm.upper().endswith('.PAL') or nm.upper().startswith('MAN')]
    print('map-ish files:', len(maps))
    for i, nm, s, o in maps[:120]:
        print('%4d %-16s %8d @%d' % (i, nm, s, o))
