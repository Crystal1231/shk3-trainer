# -*- coding: utf-8 -*-
"""极简 ISO9660 目录浏览/提取（只读）"""
import sys, io, struct

def read_sector(f, lba, n=1):
    f.seek(lba * 2048)
    return f.read(2048 * n)

def list_dir(f, lba, size):
    data = read_sector(f, lba, (size + 2047) // 2048)
    pos = 0; out = []
    while pos < len(data):
        L = data[pos]
        if L == 0:
            # 跳到下一个扇区边界
            pos = (pos // 2048 + 1) * 2048
            continue
        rec = data[pos:pos + L]
        ext = struct.unpack_from('<I', rec, 2)[0]
        dlen = struct.unpack_from('<I', rec, 10)[0]
        flags = rec[25]
        nlen = rec[32]
        name = rec[33:33 + nlen]
        if name == b'\x00': nm = '.'
        elif name == b'\x01': nm = '..'
        else: nm = name.decode('latin-1')
        out.append((nm, ext, dlen, flags, 0))
        pos += L
    return out

def walk(f, lba, size, prefix='', depth=0, maxdepth=4):
    for nm, ext, dlen, flags, _ in list_dir(f, lba, size):
        if nm in ('.', '..'): continue
        path = prefix + '/' + nm
        isdir = bool(flags & 2)
        print('%s %10d %s%s' % ('D' if isdir else 'F', dlen, path, '/' if isdir else ''))
        if isdir and depth < maxdepth:
            walk(f, ext, dlen, path, depth + 1, maxdepth)

if __name__ == '__main__':
    p = sys.argv[1]
    with open(p, 'rb') as f:
        pvd = read_sector(f, 16)
        root = pvd[156:156 + 34]
        lba = struct.unpack_from('<I', root, 2)[0]
        size = struct.unpack_from('<I', root, 10)[0]
        walk(f, lba, size)
