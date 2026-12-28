# -*- coding: utf-8 -*-
"""从 DOS 版 SHK3.YIN 提取 MAP/FLG，按原版图块与调色板重建高清地图 PNG（8px/格）。

用法: python _render_map.py MAP001 MAP002 ...
输出: maps/<NAME>.png
"""
import os, struct, sys, zlib
from _yin import Yin, find_iso_file

try:
    sys.stdout.reconfigure(encoding='utf-8', errors='replace')
except Exception:
    pass

_HERE = os.path.dirname(os.path.abspath(__file__))


def _find_iso():
    """定位游戏光盘镜像：优先环境变量 SHK3_ISO，其次脚本目录或其上级的 GameData 默认布局。"""
    cands = []
    if os.environ.get('SHK3_ISO'):
        cands.append(os.environ['SHK3_ISO'])
    rel = os.path.join('GameData', 'DOS', 'SHK3JT', 'CD1', 'SHK3_1.iso')
    for base in (_HERE, os.path.dirname(_HERE)):
        cands.append(os.path.join(base, rel))
    for c in cands:
        if os.path.isfile(c):
            return c
    return None


ISO = _find_iso()
OUT = os.path.join(_HERE, 'maps')


def write_png(path, w, h, rows):
    raw = bytearray()
    for r in rows:
        raw.append(0)
        raw += r

    def chunk(t, d):
        return struct.pack('>I', len(d)) + t + d + struct.pack('>I', zlib.crc32(t + d) & 0xffffffff)

    png = (b'\x89PNG\r\n\x1a\n'
           + chunk(b'IHDR', struct.pack('>IIBBBBB', w, h, 8, 2, 0, 0, 0))
           + chunk(b'IDAT', zlib.compress(bytes(raw), 6))
           + chunk(b'IEND', b''))
    with open(path, 'wb') as f:
        f.write(png)


def build_palette(map_bytes, man_pal):
    """原版全局色盘：0–63 黑；64–191 = MAP 头前 128 色（位移 6..389）；192–255 = MAN.PAL。"""
    pal = [(0, 0, 0)] * 256
    raw = map_bytes[6:6 + 576]
    for i in range(128):
        r, g, b = raw[i * 3], raw[i * 3 + 1], raw[i * 3 + 2]
        pal[64 + i] = (min(255, r * 255 // 63), min(255, g * 255 // 63), min(255, b * 255 // 63))
    for i in range(64):
        r, g, b = man_pal[i * 3], man_pal[i * 3 + 1], man_pal[i * 3 + 2]
        pal[192 + i] = (min(255, r * 255 // 63), min(255, g * 255 // 63), min(255, b * 255 // 63))
    return pal


def render(y, name, man_pal, out_dir):
    m = y.read(name + '.MAP')
    f = y.read(name + '.FLG')
    nt, W, H = struct.unpack_from('<HHH', m, 0)
    assert len(f) >= W * H * 8, (name, len(f), W * H * 8)
    pal = build_palette(m, man_pal)
    pal_b = [bytes(p) for p in pal]
    tb = 582
    tiles = [None] * nt
    for t in range(nt):
        base = tb + t * 64
        tiles[t] = [m[base + r * 8: base + r * 8 + 8] for r in range(8)]
    # 统计色号范围（验证调色板假设）
    used = set()
    for t in tiles:
        for row in t:
            used.update(row)
    idx = [struct.unpack_from('<I', f, i * 8)[0] for i in range(W * H)]
    rows = []
    for gy in range(H):
        buf = [bytearray(W * 8) for _ in range(8)]
        rowbase = gy * W
        for gx in range(W):
            v = idx[rowbase + gx]
            g = v & 0xffff
            u = v >> 16
            o = gx * 8
            if g:
                tt = tiles[g]
                for r in range(8):
                    buf[r][o:o + 8] = tt[r]
            if u:
                ut = tiles[u]
                for r in range(8):
                    ur = ut[r]
                    seg = buf[r]
                    for k in range(8):
                        c = ur[k]
                        if c:
                            seg[o + k] = c
        for r in range(8):
            rows.append(b''.join(map(pal_b.__getitem__, buf[r])))
    path = os.path.join(out_dir, name + '.png')
    write_png(path, W * 8, H * 8, rows)
    return path, W, H, nt, min(used), max(used), rows


def write_bmp24(path, w, h, rows_rgb):
    """写 24 位 BMP（bottom-up）；rows_rgb 为 top-down 的 RGB 行。"""
    stride = (w * 3 + 3) & ~3
    pad = stride - w * 3
    data = bytearray()
    for r in reversed(rows_rgb):
        b = bytearray(r)
        b[0::3] = r[2::3]
        b[2::3] = r[0::3]
        data += b
        if pad:
            data += b'\x00' * pad
    hdr = (b'BM' + struct.pack('<IHHI', 54 + len(data), 0, 0, 54)
           + struct.pack('<IiiHHIIiiII', 40, w, h, 1, 24, 0, len(data), 0, 0, 0, 0))
    with open(path, 'wb') as f:
        f.write(hdr + bytes(data))


def downscale_cells(rows, W, H, cell_px=2):
    """把 8px/格 的原图按 4x4 区域平均缩成 cell_px/格，返回 (w, h, rows_rgb)。"""
    scale = 8 // cell_px
    sw, sh = W * 8, H * 8
    tw, th = W * cell_px, H * cell_px
    # 水平方向先做 4 列平均：每行 -> tw*3 字节
    hrows = []
    for y in range(sh):
        r = rows[y]
        out = bytearray(tw * 3)
        for tx in range(tw):
            o = tx * scale * 3
            b0 = g0 = r0 = 0
            for k in range(scale):
                b0 += r[o + k * 3]
                g0 += r[o + k * 3 + 1]
                r0 += r[o + k * 3 + 2]
            out[tx * 3] = b0 // scale
            out[tx * 3 + 1] = g0 // scale
            out[tx * 3 + 2] = r0 // scale
        hrows.append(out)
    # 垂直方向做 scale 行平均
    out_rows = []
    for ty in range(th):
        base = ty * scale
        rs = hrows[base:base + scale]
        row = bytearray(tw * 3)
        for i in range(tw * 3):
            s = 0
            for k in range(scale):
                s += rs[k][i]
            row[i] = s // scale
        out_rows.append(bytes(row))
    return tw, th, out_rows


def main():
    if not ISO:
        raise SystemExit('找不到 SHK3_1.iso：请设置环境变量 SHK3_ISO 指向光盘镜像，'
                         '或把本脚本放到游戏根目录（含 GameData/DOS/SHK3JT/CD1/SHK3_1.iso）下运行')
    os.makedirs(OUT, exist_ok=True)
    disp = os.path.join(_HERE, 'maps_disp')
    os.makedirs(disp, exist_ok=True)
    lba, sz = find_iso_file(ISO)
    y = Yin(ISO, lba, sz)
    man = y.read('MAN.PAL')
    names = sys.argv[1:] or ['MAP001', 'MAP002', 'MAP003', 'MAP104']
    for nm in names:
        p, W, H, nt, lo, hi, rows = render(y, nm, man, OUT)
        tw, th, drows = downscale_cells(rows, W, H, 2)
        bp = os.path.join(disp, nm + '.bmp')
        write_bmp24(bp, tw, th, drows)
        print('%s: %dx%d cells -> %dx%d px PNG, %dx%d px BMP, tiles=%d, idx %d..%d' % (
            nm, W, H, W * 8, H * 8, tw, th, nt, lo, hi))


if __name__ == '__main__':
    main()
