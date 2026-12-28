# -*- coding: utf-8 -*-
"""
《侠客英雄传3》江湖导航图（DOSBox-X 版，外挂窗口）
功能：显示按官方攻略「全景略图」方位绘制的江湖示意图，标注城镇/码头/门派/名山，
      并实时显示主角所在地图、地点与格坐标，野外地图内按 (hx/W, hy/H) 精确定位光点。

原理（与 shk3_trainer.py 同源）：
  BIOS 复位向量 EA5BE000F0 定位 DOSBox-X 模拟内存基址 MemBase，
  线性地址经扩展器映射到 K = MemBase + 0x120100，物理地址 = K + 线性地址。
  实测可读：地图号 [0xa1368]、主角格 [0x98254]=hx / [0x98240]=hy、
            地图宽高 [0xa184e]=W / [0xa1850]=H、游戏模式 [0x98258]。
方位来源：游戏攻略1.txt《侠客英雄传3 全景略图》+ 逆向文档 dim-table.md 地图号/地名表。
"""
import ctypes
import ctypes.wintypes as wt
import struct
import time
import os
import json
import traceback
import threading

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
LOG_PATH = os.path.join(BASE_DIR, 'trainer_error.log')
LEARN_PATH = os.path.join(BASE_DIR, 'shk3_map_learned.json')

def log_error(tag, exc_text):
    try:
        with open(LOG_PATH, 'a', encoding='utf-8') as f:
            f.write('[%s] [MAP] %s\n%s\n' % (time.strftime('%Y-%m-%d %H:%M:%S'), tag, exc_text))
    except Exception:
        pass

# ---------------- Win32 ----------------
k32, u32, g32 = ctypes.windll.kernel32, ctypes.windll.user32, ctypes.windll.gdi32
k32.OpenProcess.argtypes = [wt.DWORD, wt.BOOL, wt.DWORD]; k32.OpenProcess.restype = wt.HANDLE
k32.CloseHandle.argtypes = [wt.HANDLE]; k32.CloseHandle.restype = wt.BOOL
k32.ReadProcessMemory.argtypes = [wt.HANDLE, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_size_t, ctypes.POINTER(ctypes.c_size_t)]
k32.WriteProcessMemory.argtypes = [wt.HANDLE, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_size_t, ctypes.POINTER(ctypes.c_size_t)]
k32.WriteProcessMemory.restype = wt.BOOL
k32.VirtualQueryEx.argtypes = [wt.HANDLE, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_size_t]
k32.CreateToolhelp32Snapshot.argtypes = [wt.DWORD, wt.DWORD]; k32.CreateToolhelp32Snapshot.restype = wt.HANDLE
k32.Process32FirstW.argtypes = [wt.HANDLE, ctypes.c_void_p]; k32.Process32FirstW.restype = wt.BOOL
k32.Process32NextW.argtypes = [wt.HANDLE, ctypes.c_void_p]; k32.Process32NextW.restype = wt.BOOL
u32.GetWindowThreadProcessId.argtypes = [wt.HWND, ctypes.POINTER(wt.DWORD)]; u32.GetWindowThreadProcessId.restype = wt.DWORD
u32.GetWindowTextLengthW.argtypes = [wt.HWND]; u32.GetWindowTextLengthW.restype = ctypes.c_int
u32.GetWindowTextW.argtypes = [wt.HWND, ctypes.c_wchar_p, ctypes.c_int]; u32.GetWindowTextW.restype = ctypes.c_int
u32.EnumWindows.argtypes = [ctypes.c_void_p, wt.LPARAM]; u32.EnumWindows.restype = wt.BOOL
u32.CreateWindowExW.argtypes = [wt.DWORD, ctypes.c_wchar_p, ctypes.c_wchar_p, wt.DWORD,
                                ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int,
                                wt.HWND, wt.HMENU, wt.HINSTANCE, ctypes.c_void_p]
u32.CreateWindowExW.restype = wt.HWND
u32.DefWindowProcW.argtypes = [wt.HWND, wt.UINT, wt.WPARAM, wt.LPARAM]; u32.DefWindowProcW.restype = ctypes.c_ssize_t
u32.SetTimer.argtypes = [wt.HWND, ctypes.c_uint, wt.UINT, ctypes.c_void_p]; u32.SetTimer.restype = ctypes.c_uint
u32.KillTimer.argtypes = [wt.HWND, ctypes.c_uint]; u32.KillTimer.restype = wt.BOOL
u32.PostQuitMessage.argtypes = [ctypes.c_int]; u32.PostQuitMessage.restype = None
u32.RegisterClassW.argtypes = [ctypes.c_void_p]; u32.RegisterClassW.restype = wt.ATOM
u32.LoadCursorW.argtypes = [wt.HINSTANCE, ctypes.c_void_p]; u32.LoadCursorW.restype = ctypes.c_void_p
u32.GetMessageW.argtypes = [ctypes.c_void_p, wt.HWND, wt.UINT, wt.UINT]; u32.GetMessageW.restype = ctypes.c_int
u32.TranslateMessage.argtypes = [ctypes.c_void_p]; u32.TranslateMessage.restype = wt.BOOL
u32.DispatchMessageW.argtypes = [ctypes.c_void_p]; u32.DispatchMessageW.restype = ctypes.c_ssize_t
u32.ShowWindow.argtypes = [wt.HWND, ctypes.c_int]; u32.ShowWindow.restype = wt.BOOL
u32.FindWindowW.argtypes = [ctypes.c_wchar_p, ctypes.c_wchar_p]; u32.FindWindowW.restype = wt.HWND
u32.SetForegroundWindow.argtypes = [wt.HWND]; u32.SetForegroundWindow.restype = wt.BOOL
u32.SetWindowPos.argtypes = [wt.HWND, wt.HWND, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int, wt.UINT]
u32.SetWindowPos.restype = wt.BOOL
u32.InvalidateRect.argtypes = [wt.HWND, ctypes.c_void_p, wt.BOOL]; u32.InvalidateRect.restype = wt.BOOL
u32.BeginPaint.argtypes = [wt.HWND, ctypes.c_void_p]; u32.BeginPaint.restype = wt.HDC
u32.EndPaint.argtypes = [wt.HWND, ctypes.c_void_p]; u32.EndPaint.restype = wt.BOOL
g32.CreateCompatibleDC.argtypes = [wt.HDC]; g32.CreateCompatibleDC.restype = wt.HDC
g32.CreateCompatibleBitmap.argtypes = [wt.HDC, ctypes.c_int, ctypes.c_int]; g32.CreateCompatibleBitmap.restype = wt.HBITMAP
g32.SelectObject.argtypes = [wt.HDC, ctypes.c_void_p]; g32.SelectObject.restype = ctypes.c_void_p
g32.DeleteObject.argtypes = [ctypes.c_void_p]; g32.DeleteObject.restype = wt.BOOL
g32.DeleteDC.argtypes = [wt.HDC]; g32.DeleteDC.restype = wt.BOOL
g32.BitBlt.argtypes = [wt.HDC, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int,
                       wt.HDC, ctypes.c_int, ctypes.c_int, wt.DWORD]
g32.BitBlt.restype = wt.BOOL
g32.CreateSolidBrush.argtypes = [wt.DWORD]; g32.CreateSolidBrush.restype = ctypes.c_void_p
g32.CreatePen.argtypes = [ctypes.c_int, ctypes.c_int, wt.DWORD]; g32.CreatePen.restype = ctypes.c_void_p
g32.Rectangle.argtypes = [wt.HDC, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int]; g32.Rectangle.restype = wt.BOOL
g32.Ellipse.argtypes = [wt.HDC, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int]; g32.Ellipse.restype = wt.BOOL
g32.MoveToEx.argtypes = [wt.HDC, ctypes.c_int, ctypes.c_int, ctypes.c_void_p]; g32.MoveToEx.restype = wt.BOOL
g32.LineTo.argtypes = [wt.HDC, ctypes.c_int, ctypes.c_int]; g32.LineTo.restype = wt.BOOL
g32.SetTextColor.argtypes = [wt.HDC, wt.DWORD]; g32.SetTextColor.restype = wt.DWORD
g32.SetBkMode.argtypes = [wt.HDC, ctypes.c_int]; g32.SetBkMode.restype = ctypes.c_int
g32.TextOutW.argtypes = [wt.HDC, ctypes.c_int, ctypes.c_int, ctypes.c_wchar_p, ctypes.c_int]; g32.TextOutW.restype = wt.BOOL
g32.GetTextExtentPoint32W.argtypes = [wt.HDC, ctypes.c_wchar_p, ctypes.c_int, ctypes.c_void_p]; g32.GetTextExtentPoint32W.restype = wt.BOOL
g32.CreateFontW.argtypes = [ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int,
                            ctypes.c_int, wt.DWORD, wt.DWORD, wt.DWORD, wt.DWORD,
                            wt.DWORD, wt.DWORD, wt.DWORD, wt.DWORD, ctypes.c_wchar_p]
g32.CreateFontW.restype = ctypes.c_void_p

WM_CREATE, WM_DESTROY, WM_TIMER, WM_PAINT = 0x0001, 0x0002, 0x0113, 0x000F
WM_LBUTTONDOWN, WM_LBUTTONUP, WM_MOUSEMOVE, WM_CHAR = 0x0201, 0x0202, 0x0200, 0x0102
UI_PATH = os.path.join(BASE_DIR, 'shk3_map_ui.json')
TOPMOST = False        # 是否总置顶（右下角复选框切换，持久化到 shk3_map_ui.json）

def load_ui():
    try:
        with open(UI_PATH, 'r', encoding='utf-8') as f:
            d = json.load(f)
        return d if isinstance(d, dict) else {}
    except Exception:
        return {}

def save_ui(d):
    try:
        with open(UI_PATH, 'w', encoding='utf-8') as f:
            json.dump(d, f, ensure_ascii=False, indent=1)
    except Exception:
        pass
PROCESS_ALL = 0x0400 | 0x0010 | 0x0020 | 0x0008
READABLE = (0x02, 0x04, 0x08, 0x20, 0x40, 0x80)
K_HINT = 0x120100

class MBI(ctypes.Structure):
    _fields_ = [('BaseAddress', ctypes.c_void_p), ('AllocationBase', ctypes.c_void_p),
                ('AllocationProtect', wt.DWORD), ('RegionSize', ctypes.c_size_t),
                ('State', wt.DWORD), ('Protect', wt.DWORD), ('Type', wt.DWORD)]

class PROCESSENTRY32W(ctypes.Structure):
    _fields_ = [('dwSize', wt.DWORD), ('cntUsage', wt.DWORD), ('th32ProcessID', wt.DWORD),
                ('th32DefaultHeapID', ctypes.c_void_p), ('th32ModuleID', wt.DWORD),
                ('cntThreads', wt.DWORD), ('th32ParentProcessID', wt.DWORD),
                ('pcPriClassBase', wt.LONG), ('dwFlags', wt.DWORD), ('szExeFile', ctypes.c_wchar * 260)]

class PAINTSTRUCT(ctypes.Structure):
    _fields_ = [('hdc', wt.HDC), ('fErase', wt.BOOL), ('rcPaint', wt.RECT),
                ('fRestore', wt.BOOL), ('fIncUpdate', wt.BOOL), ('rgbReserved', ctypes.c_byte * 32)]

class SIZE(ctypes.Structure):
    _fields_ = [('cx', wt.LONG), ('cy', wt.LONG)]

def rpm(h, addr, size):
    buf = ctypes.create_string_buffer(size); n = ctypes.c_size_t()
    return buf.raw[:n.value] if k32.ReadProcessMemory(h, ctypes.c_void_p(addr), buf, size, ctypes.byref(n)) else None

def wpm(h, addr, data):
    buf = ctypes.create_string_buffer(data, len(data)); n = ctypes.c_size_t()
    return bool(k32.WriteProcessMemory(h, ctypes.c_void_p(addr), buf, len(data), ctypes.byref(n)))

def win_title(pid):
    out = []
    CB = ctypes.WINFUNCTYPE(ctypes.c_bool, wt.HWND, wt.LPARAM)
    def cb(hwnd, lp):
        p = wt.DWORD(); u32.GetWindowThreadProcessId(hwnd, ctypes.byref(p))
        if p.value == pid:
            n = u32.GetWindowTextLengthW(hwnd)
            if n:
                b = ctypes.create_unicode_buffer(n + 1); u32.GetWindowTextW(hwnd, b, n + 1)
                out.append(b.value)
        return True
    u32.EnumWindows(CB(cb), 0)
    return out

def find_dosbox_pids():
    snap = k32.CreateToolhelp32Snapshot(0x2, 0); res = []
    e = PROCESSENTRY32W(); e.dwSize = ctypes.sizeof(e)
    if k32.Process32FirstW(snap, ctypes.byref(e)):
        while True:
            if e.szExeFile.lower() == 'dosbox.exe':
                titles = win_title(e.th32ProcessID)
                res.append((2 if any('SHK3' in t.upper() for t in titles) else 1, e.th32ProcessID))
            if not k32.Process32NextW(snap, ctypes.byref(e)): break
    k32.CloseHandle(snap); res.sort(reverse=True)
    return [pid for _, pid in res]

def find_membase(h):
    sig = b'\xea\x5b\xe0\x00\xf0'; addr = 0; mbi = MBI()
    while k32.VirtualQueryEx(h, ctypes.c_void_p(addr), ctypes.byref(mbi), ctypes.sizeof(mbi)):
        b = mbi.BaseAddress or 0
        if mbi.State == 0x1000 and mbi.Protect in READABLE and mbi.RegionSize >= 0x100000:
            buf = ctypes.create_string_buffer(mbi.RegionSize); n = ctypes.c_size_t()
            if k32.ReadProcessMemory(h, ctypes.c_void_p(b), buf, mbi.RegionSize, ctypes.byref(n)):
                data = buf.raw[:n.value]; pos = 0
                while True:
                    i = data.find(sig, pos)
                    if i < 0: break
                    cand = b + i - 0xFFFF0; bda = rpm(h, cand + 0x413, 2)
                    if bda and 64 <= struct.unpack('<H', bda)[0] <= 2048:
                        return cand
                    pos = i + 1
        addr = b + mbi.RegionSize
        if addr >= 0x800000000000: break
    return None

def party_ok(data):
    if not data or len(data) < 174: return False
    inparty = 0
    for m in range(6):
        r = data[29 * m:29 * (m + 1)]
        if not (0 <= r[0] <= 99): return False
        hp, atk, dfn, spd, mp = struct.unpack_from('<5h', r, 1)
        hpmax, mpmax = struct.unpack_from('<2H', r, 11)
        if not (0 <= hp <= hpmax <= 9999 and 0 <= mpmax <= 9999): return False
        if not (-1 <= mp <= 9999 and 0 <= atk <= 9999 and 0 <= dfn <= 9999 and 0 <= spd <= 9999): return False
        if r[0x13] & 1:
            inparty += 1
            if not (1 <= r[0] <= 99 and 0 < hp <= hpmax): return False
    return inparty >= 1

class GameState:
    def __init__(self):
        self.h = None; self.K = None; self.pid = None; self.last_map = None
        self.connect()

    def _valid(self, K):
        gm = rpm(self.h, K + 0x98258, 1)
        if not gm or gm[0] != 8: return False
        if not party_ok(rpm(self.h, K + 0xa171e, 174)): return False
        gold = rpm(self.h, K + 0x999b4, 4); mp = rpm(self.h, K + 0xa1368, 4)
        if not gold or not mp: return False
        if not (0 <= struct.unpack('<i', gold)[0] <= 99999999): return False
        if not (0 <= struct.unpack('<i', mp)[0] <= 300): return False
        return True

    def connect(self):
        if self.h: k32.CloseHandle(self.h)
        self.h = self.K = None; self.pid = None
        for pid in find_dosbox_pids():
            h = k32.OpenProcess(PROCESS_ALL, False, pid)
            if not h: continue
            self.h = h   # _valid 需要 self.h
            base = find_membase(h)
            if base:
                guess = base + K_HINT
                K = guess if self._valid(guess) else None
                if not K:
                    region = rpm(h, base, 0x1000000)
                    if region:
                        for i in range(0x10000, len(region) - 1):
                            if region[i] == 8:
                                cand = base + i - 0x98258
                                if cand > base and self._valid(cand):
                                    K = cand; break
                if K:
                    self.h, self.K, self.pid = h, K, pid
                    return True
            k32.CloseHandle(h)
            self.h = None
        return False

    def rd(self, linear, fmt):
        if not self.h or not self.K: return None
        d = rpm(self.h, self.K + linear, struct.calcsize(fmt))
        return struct.unpack(fmt, d)[0] if d and len(d) == struct.calcsize(fmt) else None

    def wr(self, linear, fmt, val):
        if not self.h or not self.K: return False
        return wpm(self.h, self.K + linear, struct.pack(fmt, val))

    def snapshot(self):
        if not self.h or not self.K:
            if not self.connect(): return None
        gm = self.rd(0x98258, '<B')
        if gm != 8: return None
        mp = self.rd(0xa1368, '<i')
        hx = self.rd(0x98254, '<I')
        hy = self.rd(0x98240, '<I')
        w = self.rd(0xa184e, '<H')
        h = self.rd(0xa1850, '<H')
        if mp is None or hx is None or hy is None or not w or not h: return None
        return dict(map_no=mp, hx=hx, hy=hy, w=w, h=h)

    def flg_and_pos(self):
        """读取当前地图 FLG 缓冲与全局 POS 出口表。
        FLG 真正基址 = (K - 0x120100) + [K + 0xa130c]；格(x,y) = base + (y*W+x)*8，
        高16位 = 类型(低字节) | POS编号(高字节)。
        POS 表 = K + 0xa13b4，每笔 6 bytes: uint16 x, uint16 y, uint8 dir, uint8 room(目的地图号)。
        返回 (raw_flg, W, H, pos_bytes) 或 None。
        """
        if not self.h or not self.K: return None
        ptr = self.rd(0xa130c, '<I')
        w = self.rd(0xa184e, '<H'); h = self.rd(0xa1850, '<H')
        if not ptr or not w or not h or w * h > 100000: return None
        flg_base = (self.K - K_HINT) + ptr
        raw = rpm(self.h, flg_base, w * h * 8)
        pos = rpm(self.h, self.K + 0xa13b4, 6 * 64)
        if not raw or len(raw) < w * h * 8 or not pos: return None
        return raw, w, h, pos

    def exits(self):
        """扫描当前地图所有类型1出口簇，返回 [(gx, gy, typ, pos, room), ...]。"""
        d = self.flg_and_pos()
        if not d: return []
        raw, w, h, pos = d
        clusters = {}
        for y in range(h):
            row = y * w
            for x in range(w):
                hi = struct.unpack_from('<H', raw, (row + x) * 8 + 6)[0]
                if not hi: continue
                typ = hi & 0xff; p = hi >> 8
                c = clusters.setdefault((typ, p), [0, 0, 0])
                c[0] += x; c[1] += y; c[2] += 1
        out = []
        for (typ, p), (sx, sy, n) in clusters.items():
            room = pos[p * 6 + 5] if p * 6 + 5 < len(pos) else None
            out.append((sx // n, sy // n, typ, p, room))
        return out

ST = GameState()


# ---------------- 内存修改器（与 shk3_trainer.py 同源，整合进本窗口右下角面板） ----------------
# 复选框开关：不遇敌 / 步步遇敌（互斥）、锁血、锁内力、锁钱
TR = {'noenc': False, 'stepenc': False, 'lockhp': False, 'lockmp': False,
      'lockgold': False, 'gold_text': '999999'}
TR_STATUS = ['未连接：请先启动游戏并进入角色，再点「重新连接」', '']
EDIT_GOLD = False          # 锁钱输入框是否处于编辑状态
DRAG_SLIDER = False        # 是否正在拖动速度滑块
SPEED = 1.0                # 加速倍率 1.0 ~ 3.0
_SPEED_STOP = threading.Event()
_SPEED_ACC = 0.0
UI_HITS = {}               # 控件命中矩形：name -> (x0, y0, x1, y1)，由 draw() 更新

def booster_loop():
    """以 120Hz 节奏额外递增 [0x51775]，使游戏节拍等效加快（不改代码/不动 PIT，音乐不变调）。"""
    global _SPEED_ACC
    nxt = time.perf_counter()
    try:
        while not _SPEED_STOP.wait(max(0.0, nxt - time.perf_counter())):
            nxt += 1.0 / 120.0
            now = time.perf_counter()
            if nxt < now - 0.05:
                nxt = now
            s = SPEED
            if s > 1.001 and ST.h and ST.K:
                _SPEED_ACC += (s - 1.0)
                add = int(_SPEED_ACC)
                if add > 0:
                    _SPEED_ACC -= add
                    addr = ST.K + 0x51775
                    d = rpm(ST.h, addr, 4)
                    if d and len(d) == 4:
                        wpm(ST.h, addr, struct.pack('<I', struct.unpack('<I', d)[0] + add))
    except Exception:
        log_error('booster_loop', traceback.format_exc())

def gold_value():
    try:
        return max(0, min(int(TR['gold_text'] or '0'), 999999999))
    except Exception:
        return 999999

def trainer_refresh():
    """每 30ms 调一次：按开关写内存（不遇敌/步步遇敌/锁血/锁内力/锁钱），并更新状态文字。"""
    global TR_STATUS
    if not ST.h or not ST.K:
        ST.connect()
    if not ST.h or not ST.K:
        TR_STATUS = ['未连接：请先启动游戏并进入角色，再点「重新连接」', '']
        return
    party = rpm(ST.h, ST.K + 0xa171e, 174)
    if not party or len(party) < 174:
        if ST.rd(0xa1368, '<i') is None:
            ST.connect()          # 游戏可能已退出，重连一次
        TR_STATUS = ['已连接 DOSBox-X，等待进入游戏 / 读取存档…' if ST.h else
                     '未连接：请先启动游戏并进入角色，再点「重新连接」', '']
        return
    gold = ST.rd(0x999b4, '<i')
    enc = ST.rd(0xa226a, '<H')
    map_no = ST.rd(0xa1368, '<i')
    p0 = party[:29]
    hp = struct.unpack_from('<h', p0, 1)[0]
    mp = struct.unpack_from('<h', p0, 9)[0]
    hpmax = struct.unpack_from('<H', p0, 11)[0]
    mpmax = struct.unpack_from('<H', p0, 13)[0]
    if TR['noenc']:
        ST.wr(0xa226a, '<H', 0)
    elif TR['stepenc']:
        ST.wr(0xa226a, '<H', 9999)
    if TR['lockhp'] or TR['lockmp']:
        for m in range(6):
            r = party[29 * m:29 * (m + 1)]
            if not (r[0x13] & 1):
                continue
            hpm, mpm = struct.unpack_from('<2H', r, 11)
            if TR['lockhp'] and 0 < hpm <= 9999:
                ST.wr(0xa171f + 29 * m, '<H', hpm)
            if TR['lockmp'] and 0 < mpm <= 9999:
                ST.wr(0xa1727 + 29 * m, '<H', mpm)
    if TR['lockgold']:
        ST.wr(0x999b4, '<i', gold_value())
    TR_STATUS = [
        '已连接 PID %s ｜ 地图 %s ｜ 遇敌步数 %s' % (ST.pid, map_no, enc),
        '主角 HP %s/%s ｜ 内力 %s/%s ｜ 银两 %s' % (hp, hpmax, mp, mpmax, gold)]

def set_speed_by_x(x):
    global SPEED
    r = UI_HITS.get('slider')
    if not r:
        return
    x0, x1 = r[0], r[2]
    t = max(0.0, min(1.0, (x - x0) / float(max(1, x1 - x0))))
    SPEED = round(1.0 + t * 2.0, 1)

def ui_click(hwnd, x, y):
    """点击控制面板：复选框切换、输入框激活、重新连接、滑块定位、总置顶。返回是否重绘。"""
    global EDIT_GOLD, DRAG_SLIDER
    hit = None
    for k, (a, b, c, d) in UI_HITS.items():
        if a <= x <= c and b <= y <= d:
            hit = k
            break
    was_edit = EDIT_GOLD
    EDIT_GOLD = False
    if not hit:
        return was_edit
    if hit in ('noenc', 'stepenc'):
        TR[hit] = not TR[hit]
        if TR[hit]:
            TR['stepenc' if hit == 'noenc' else 'noenc'] = False
    elif hit in ('lockhp', 'lockmp', 'lockgold'):
        TR[hit] = not TR[hit]
    elif hit == 'topmost':
        toggle_topmost(hwnd)
    elif hit == 'gold_edit':
        EDIT_GOLD = True
    elif hit == 'reconnect':
        ST.connect()
        TR_STATUS[0] = '已连接 DOSBox-X' if ST.h else '未连接：请先启动游戏并进入角色'
        TR_STATUS[1] = ''
    elif hit == 'slider':
        DRAG_SLIDER = True
        set_speed_by_x(x)
    return True

# ---------------- 地图号 → 地名 ----------------
MAP_NAME = {
    1:'大南岭',2:'渠中岭',3:'翠北岭',4:'东海',5:'翠英村',6:'杏源镇',7:'太和镇',
    8:'烟波镇',9:'江海镇',10:'天祥镇',11:'坤宁城',12:'铁山岛',13:'宁福园',
    14:'少林寺',15:'山神庙',16:'潮山派',17:'五毒教',18:'清风庄',19:'觅月门',
    20:'魔教',21:'王船会',22:'丐帮',23:'潮山',24:'莫愁岭',25:'大雪山',
    26:'武当山',27:'通天岭',28:'霸月山',29:'赤兀岭',30:'潮山禁地',34:'莫愁岭秘洞',
    35:'地牢',36:'大雪山秘洞',37:'光明圣教',38:'瀑布秘道',40:'海战',41:'炎魔基地',
    42:'沙漠旅店',43:'魔教',101:'南北码头',102:'南西码头',104:'东海',105:'翠英村',
    109:'龙盘关',110:'天祥镇',116:'潮山派',126:'武当山',129:'赤兀岭',137:'魔教',
    201:'中南码头',202:'中西码头',209:'江海镇军港',229:'赤兀岭',237:'魔教',
}

# ---------------- 画布与三大野外地图带 ----------------
# 每张野外地图按真实比例显示（每格 2 像素），底图为从游戏光盘数据重建的真实地形图。
# 布局：左边从下到上 1(大南岭)、2(渠中岭)、3(翠北岭)，右边是 4(东海) 海图。
CW, CH = 1336, 924
HEADER_H = 44
STATUS_H = 50
# (x0, y0, x1, y1, 名称) —— 绝对坐标；宽高 = 地图格数 × 2
BANDS = {
    3: (20, 100, 420, 350, '翠北岭 · MAP003'),
    2: (20, 356, 660, 606, '渠中岭 · MAP002'),
    1: (20, 612, 500, 912, '大南岭 · MAP001'),
    4: (676, 100, 1316, 500, '东海 · MAP104'),
}
BAND_OF = {1:1, 2:2, 3:3, 4:4, 104:4}

# 真实地图底图（由 _render_map.py 从 SHK3.YIN 的 MAP/FLG 重建并缩到每格 2 像素的 BMP）
MAPS_DIR = os.path.join(BASE_DIR, 'maps_disp')
DISP_MAPS = {3: 'MAP003.bmp', 2: 'MAP002.bmp', 1: 'MAP001.bmp', 4: 'MAP104.bmp'}
u32.LoadImageW.argtypes = [wt.HINSTANCE, ctypes.c_wchar_p, wt.UINT, ctypes.c_int, ctypes.c_int, wt.UINT]
u32.LoadImageW.restype = ctypes.c_void_p
_MAP_BMPS = {}

def get_map_bmp(bid):
    """按带号加载并缓存真实地图底图 HBITMAP（缺失返回 None，退回纯色底）。"""
    if bid in _MAP_BMPS:
        return _MAP_BMPS[bid]
    hb = None
    fn = DISP_MAPS.get(bid)
    if fn:
        p = os.path.join(MAPS_DIR, fn)
        if os.path.exists(p):
            hb = u32.LoadImageW(None, p, 0, 0, 0, 0x0010 | 0x2000)  # LR_LOADFROMFILE | LR_CREATEDIBSECTION
    _MAP_BMPS[bid] = hb
    return hb

def blit_bmp(dc, hb, x, y, w, h):
    bdc = g32.CreateCompatibleDC(dc)
    ob = g32.SelectObject(bdc, hb)
    g32.BitBlt(dc, x, y, w, h, bdc, 0, 0, 0x00CC0020)
    g32.SelectObject(bdc, ob)
    g32.DeleteDC(bdc)

# 地点标注：(名称, (地图号...), x, y, 类别)  方位依据官方攻略《全景略图》
# 类别：镇=城镇 港=码头 派=门派 山=名山/秘境
PLACES = [
    # —— 翠北岭（上）——
    ('少林寺',   (14,),        95, 175, '派'),
    ('天祥镇',   (10,110),    200, 185, '镇'),
    ('赤兀岭',   (29,129,229),300, 150, '山'),
    ('丐帮',     (22,),        95, 230, '派'),
    ('江海镇',   (9,),        460, 235, '镇'),
    # —— 渠中岭（中）——
    ('魔教',     (20,43,137),  55, 315, '派'),
    ('通天岭',   (27,),       145, 310, '山'),
    ('霸月山',   (28,),       225, 310, '山'),
    ('坤宁城',   (11,),       305, 310, '镇'),
    ('武当山',   (26,126),    425, 310, '派'),
    ('烟波镇',   (8,),        520, 315, '镇'),
    ('觅月门',   (19,33),     135, 370, '派'),
    ('沙漠旅店', (42,),        60, 405, '镇'),
    ('大雪山',   (25,36),     275, 405, '山'),
    ('莫愁岭',   (24,34),     380, 405, '山'),
    ('太和镇',   (7,),        520, 405, '镇'),
    ('南北码头', (101,),      490, 425, '港'),
    # —— 大南岭（下）——
    ('五毒教',   (17,32),      80, 495, '派'),
    ('南西码头', (102,),      130, 585, '港'),
    ('山神庙',   (15,),       275, 500, '山'),
    ('潮山',     (23,),       345, 530, '山'),
    ('杏源镇',   (6,),        425, 505, '镇'),
    ('翠英村',   (5,105),     510, 565, '镇'),
    # —— 东海（右）——
    ('铁山岛',   (12,),       690, 175, '山'),
    ('炎魔基地', (41,),       775, 155, '派'),
    ('江海镇码头', (209,),    620, 545, '港'),
    ('中南码头', (201,),      625, 400, '港'),
    ('中西码头', (202,),      625, 490, '港'),
]

# ---------------- 真实出口坐标学习缓存 ----------------
# 结构：{ "野外地图号": { 地点名: [[gx, gy, W, H, src], ...] } }
# src: 'flg'=游戏出口表确认  'cross'=实际走进确认  'guess'=推测借用（不算已校准）
# 同一个地点在同一张野外地图上可能有多个入口（如觅月门有 4 个），
# 全部记下来，绘制时按「已校准优先 + 离当前主角最近」的入口标注。
def load_learned():
    try:
        with open(LEARN_PATH, 'r', encoding='utf-8') as f:
            d = json.load(f)
        for bid, bucket in d.items():
            if not isinstance(bucket, dict): continue
            for name, val in list(bucket.items()):
                if not val: continue
                if isinstance(val[0], (int, float)):
                    val = [val]           # 兼容旧的单入口格式
                for rec in val:
                    if len(rec) < 5:
                        rec.append('guess' if (str(bid) == '2' and name == '大雪山') else 'flg')
        return d
    except Exception:
        return {}

def save_learned(d):
    try:
        with open(LEARN_PATH, 'w', encoding='utf-8') as f:
            json.dump(d, f, ensure_ascii=False, indent=1)
    except Exception:
        pass

LEARNED = load_learned()

def add_anchor(bid, name, gx, gy, w, h, src='flg'):
    """把一处真实入口加入缓存（按格坐标去重）；若已有同坐标的 guess 则升级为确认来源。

    已由用户确认固定的地点（src='pin'）不再追加或改写，保证相对位置长期稳定。
    """
    bucket = LEARNED.setdefault(str(bid), {})
    lst = bucket.setdefault(name, [])
    if any(len(v) >= 5 and v[4] == 'pin' for v in lst):
        return False
    val = [int(gx), int(gy), int(w), int(h), src]
    for v in lst:
        if v[:2] == val[:2]:
            if v[4] == 'guess' and src != 'guess':
                v[4] = src
                return True
            return False
    lst.append(val)
    return True

# 目的地图号 → 规范地点名（取 PLACES 中匹配到的第一个名字）
def dest_name(room):
    if room is None: return None
    for name, maps, _, _, _ in PLACES:
        if room in maps: return name
    nm = MAP_NAME.get(room)
    # 王船会（烟波镇内）、潮山派/潮山禁地（潮山内）、清风庄（杏源镇内）、龙盘关（江海镇内）、
    # 瀑布秘道（天祥镇内）均非大地图独立地点；海战、宁福园、光明圣教不是大地图可走到地点（通关实测无此地）
    return None if nm in ('王船会', '潮山派', '潮山禁地', '清风庄', '龙盘关', '瀑布秘道', '海战', '宁福园', '光明圣教') else nm

# 地点名 → 所属野外地图带（由手摆坐标所在带推定，仅作归属并列时的参考）
def home_band(px, py):
    for bid, (x0, y0, x1, y1, _) in BANDS.items():
        if x0 <= px <= x1 and y0 <= py <= y1:
            return bid
    return None

HOME_OF = {name: home_band(px, py) for name, maps, px, py, kind in PLACES}

def anchor_for(name, snap=None):
    """返回该地点最贴近玩家当前位置的真实入口 (bid, gx, gy, w, h, src)。

    用户已确认固定（src='pin'）的地点直接返回固定坐标，永不改动；
    其余多入口地点按「当前带内离主角最近」选取，不跨带跳转。
    """
    for bid in BANDS:
        for r in LEARNED.get(str(bid), {}).get(name, []):
            if len(r) >= 5 and r[4] == 'pin':
                return (bid, r[0], r[1], r[2], r[3], 'pin')
    by_band = {}
    for bid in BANDS:
        recs = [r for r in LEARNED.get(str(bid), {}).get(name, [])
                if r and len(r) >= 5 and r[2] and r[3]]
        if recs:
            by_band[bid] = recs
    if not by_band:
        return None
    ok = {b: rs for b, rs in by_band.items() if any(r[4] != 'guess' for r in rs)}
    if ok:
        by_band = ok
    cur_bid = BAND_OF.get(snap['map_no']) if snap else None
    home = HOME_OF.get(name)
    # 选带：玩家当前所在带 > 攻略归属带 > 记录最多的带
    if cur_bid and cur_bid in by_band:
        bid = cur_bid
    elif home and home in by_band:
        bid = home
    else:
        bid = max(by_band, key=lambda b: (
            len(by_band[b]), sum(1 for r in by_band[b] if r[4] == 'flg')))
    recs = by_band[bid]
    if snap and cur_bid == bid:
        # 玩家就在这张带里：选离他最近的一个真实入口
        r = min(recs, key=lambda q: (
            abs(q[0] - snap['hx']) + abs(q[1] - snap['hy']),
            0 if q[4] != 'guess' else 1))
        return (bid, r[0], r[1], r[2], r[3], r[4])
    # 玩家不在该带：取 8 格邻域最大簇中心，保持稳定
    best = None
    for r in recs:
        grp = [q for q in recs if abs(q[0] - r[0]) <= 8 and abs(q[1] - r[1]) <= 8]
        key = (len(grp),
               1 if any(q[4] == 'flg' for q in grp) else 0,
               -sum(abs(q[0] - r[0]) + abs(q[1] - r[1]) for q in grp))
        if best is None or key > best[0]:
            best = (key, grp)
    grp = best[1]
    x = int(round(sum(q[0] for q in grp) / len(grp)))
    y = int(round(sum(q[1] for q in grp) / len(grp)))
    w, h = grp[0][2], grp[0][3]
    src = 'flg' if any(q[4] == 'flg' for q in grp) else grp[0][4]
    return (bid, x, y, w, h, src)

_LAST_SCAN = {}   # bid -> 上次扫描时间戳
_LAST_EXITS = []  # 最近一次扫描到的出口簇，供状态栏「附近出口」显示
SCAN_INTERVAL = 2.0
_PREV_SNAP = None

def learn_exits(snap):
    """扫描当前野外地图的真实出口，把所有 目的地点→入口格坐标 追加记入 LEARNED。"""
    global _LAST_EXITS
    if not snap or snap['map_no'] not in BAND_OF: return False
    bid = BAND_OF[snap['map_no']]
    now = time.time()
    if now - _LAST_SCAN.get(bid, 0) < SCAN_INTERVAL: return False
    _LAST_SCAN[bid] = now
    ex = ST.exits()
    if not ex: return False
    _LAST_EXITS = ex
    changed = False
    for gx, gy, typ, p, room in ex:
        if typ not in (1, 4): continue
        name = dest_name(room)
        if not name: continue
        if add_anchor(bid, name, gx, gy, snap['w'], snap['h']):
            changed = True
    if changed: save_learned(LEARNED)
    return changed

def learn_crossing(snap):
    """玩家从野外地图走进某地点时，把踏入前所在的野外格坐标记为该地点的真实入口。"""
    global _PREV_SNAP
    prev = _PREV_SNAP
    _PREV_SNAP = snap
    if not prev or not snap: return False
    if prev['map_no'] not in BAND_OF: return False
    if snap['map_no'] == prev['map_no'] or snap['map_no'] in BAND_OF: return False
    name = dest_name(snap['map_no'])
    if not name: return False
    if add_anchor(BAND_OF[prev['map_no']], name, prev['hx'], prev['hy'], prev['w'], prev['h'], 'cross'):
        save_learned(LEARNED)
        return True
    return False

# ---------------- 绘制 ----------------
def rgb(r, g, b): return r | (g << 8) | (b << 16)

g32.GetStockObject.argtypes = [ctypes.c_int]; g32.GetStockObject.restype = ctypes.c_void_p

def rect(r, x0, y0, x1, y1, fill=None, line=None, lw=1):
    fb = g32.CreateSolidBrush(fill) if fill is not None else g32.GetStockObject(5)  # NULL_BRUSH=5
    gp = g32.CreatePen(0, lw, line) if line is not None else g32.GetStockObject(8)  # NULL_PEN=8
    of = g32.SelectObject(r, fb); op = g32.SelectObject(r, gp)
    g32.Rectangle(r, x0, y0, x1, y1)
    g32.SelectObject(r, of); g32.SelectObject(r, op)
    g32.DeleteObject(fb); g32.DeleteObject(gp)

def ellipse(r, x0, y0, x1, y1, fill=None, line=None, lw=1):
    fb = g32.CreateSolidBrush(fill) if fill is not None else g32.GetStockObject(5)
    gp = g32.CreatePen(0, lw, line) if line is not None else g32.GetStockObject(8)
    of = g32.SelectObject(r, fb); op = g32.SelectObject(r, gp)
    g32.Ellipse(r, x0, y0, x1, y1)
    g32.SelectObject(r, of); g32.SelectObject(r, op)
    g32.DeleteObject(fb); g32.DeleteObject(gp)

def line(r, x0, y0, x1, y1, color, lw=1):
    gp = g32.CreatePen(0, lw, color); op = g32.SelectObject(r, gp)
    g32.MoveToEx(r, x0, y0, None); g32.LineTo(r, x1, y1)
    g32.SelectObject(r, op); g32.DeleteObject(gp)

def text(r, x, y, s, color, font):
    g32.SetTextColor(r, color); g32.SetBkMode(r, 1)
    of = g32.SelectObject(r, font)
    g32.TextOutW(r, x, y, s, len(s))
    g32.SelectObject(r, of)

def text_outline(r, x, y, s, color, font, halo=None):
    """带浅色描边的文字：先沿 8 个方向画浅色光晕，再画主色，保证压在地图纹理上也清晰。"""
    if halo is None:
        halo = rgb(255, 253, 245)
    of = g32.SelectObject(r, font)
    g32.SetBkMode(r, 1)
    g32.SetTextColor(r, halo)
    for dx, dy in ((-1, 0), (1, 0), (0, -1), (0, 1), (-1, -1), (1, -1), (-1, 1), (1, 1)):
        g32.TextOutW(r, x + dx, y + dy, s, len(s))
    g32.SetTextColor(r, color)
    g32.TextOutW(r, x, y, s, len(s))
    g32.SelectObject(r, of)

def text_size(r, s, font):
    of = g32.SelectObject(r, font)
    sz = SIZE(); g32.GetTextExtentPoint32W(r, s, len(s), ctypes.byref(sz))
    g32.SelectObject(r, of)
    return sz.cx, sz.cy

F_TITLE = F_SUB = F_NAME = F_BAND = F_SMALL = None

def draw(hwnd):
    global F_TITLE, F_SUB, F_NAME, F_BAND, F_SMALL
    ps = PAINTSTRUCT(); hdc = u32.BeginPaint(hwnd, ctypes.byref(ps))
    mdc = g32.CreateCompatibleDC(hdc)
    bmp = g32.CreateCompatibleBitmap(hdc, CW, CH)
    ob = g32.SelectObject(mdc, bmp)
    try:
        snap = ST.snapshot()
        learn_crossing(snap)   # 记录实际跨图踏入的入口
        learn_exits(snap)      # 每次刷新顺带把当前野外地图的真实出口坐标学到手
        # 背景
        rect(mdc, 0, 0, CW, CH, rgb(244, 238, 222))
        # 标题栏
        rect(mdc, 0, 0, CW, HEADER_H, rgb(26, 58, 66))
        text(mdc, 16, 10, '侠客英雄传3 · 江湖导航图', rgb(255, 245, 220), F_TITLE)

        # 状态栏
        rect(mdc, 0, HEADER_H, CW, HEADER_H + STATUS_H, rgb(232, 224, 202), rgb(190, 175, 145))
        if snap:
            mname = MAP_NAME.get(snap['map_no'], '未知地图')
            status = '当前：%s（地图 %d）   格坐标 (%d, %d)   地图 %d×%d' % (
                mname, snap['map_no'], snap['hx'], snap['hy'], snap['w'], snap['h'])
            text(mdc, 16, HEADER_H + 4, status, rgb(28, 52, 60), F_SUB)
            if snap['map_no'] in BAND_OF and _LAST_EXITS:
                near_ex = []
                for gx, gy, typ, p, room in _LAST_EXITS:
                    if typ not in (1, 4): continue
                    if abs(gx - snap['hx']) + abs(gy - snap['hy']) > 14: continue
                    nm = dest_name(room)
                    if not nm: continue
                    dx, dy = gx - snap['hx'], gy - snap['hy']
                    arrow = '↑' if dy <= -2 else ('↓' if dy >= 2 else ('←' if dx < 0 else '→'))
                    near_ex.append('%s%s(%d,%d)' % (arrow, nm, gx, gy))
                near_ex.sort(key=lambda s: len(s))
                if near_ex:
                    text(mdc, 16, HEADER_H + 25, '前方/附近出口：' + '  '.join(near_ex[:3]), rgb(120, 60, 30), F_SMALL)
            else:
                near = nearest_place(snap['map_no'])
                if near:
                    text(mdc, 16, HEADER_H + 25, '附近地点：%s' % near, rgb(120, 60, 30), F_SMALL)
        else:
            text(mdc, 16, HEADER_H + 6, '未连接：请先启动游戏并进入角色，导航图会自动连接并实时更新', rgb(160, 50, 40), F_SUB)
            text(mdc, 16, HEADER_H + 28, '地点按游戏真实出口坐标标定，与「你」统一坐标系；走过新地点自动校准', rgb(90, 85, 75), F_SMALL)

        # 三大野外地图带 + 东海：底图为从游戏数据重建的真实地形图，按每格 2 像素铺设
        band_fill = {3: rgb(216, 230, 205), 2: rgb(228, 226, 198), 1: rgb(226, 215, 190), 4: rgb(198, 222, 238)}
        band_line = rgb(120, 110, 88)
        for bid, (x0, y0, x1, y1, bname) in BANDS.items():
            rect(mdc, x0, y0, x1, y1, band_fill[bid], None)
            hb = get_map_bmp(bid)
            if hb:
                blit_bmp(mdc, hb, x0, y0, x1 - x0, y1 - y0)
            rect(mdc, x0, y0, x1, y1, None, band_line, 2)
            tw, th = text_size(mdc, bname, F_BAND)
            rect(mdc, x0, y0, x0 + tw + 16, y0 + th + 8, rgb(250, 246, 234), band_line, 1)
            text(mdc, x0 + 8, y0 + 4, bname, rgb(70, 80, 65), F_BAND)

        # 地点标注：全部以真实坐标落点，圆点位置严格按 (gx/W, gy/H) 映射；
        # 标签与红框做避让，但圆点不动，保证相对位置始终准确。
        cur = snap['map_no'] if snap else None
        items = []
        for name, maps, px, py, kind in PLACES:
            anc = anchor_for(name, snap)
            is_cal = False
            if anc:
                bid, gx, gy, gw, gh, src = anc
                x0, y0, x1, y1, _ = BANDS[bid]
                px = x0 + int((gx / float(gw)) * (x1 - x0))
                py = y0 + int((gy / float(gh)) * (y1 - y0))
                is_cal = (src != 'guess')
            items.append((name, maps, px, py, kind, bool(anc), is_cal))

        # 统一排版：拥挤处优先占位；候选位置（左右两侧 × 多档上下偏移 + 正上/正下）
        # 按离圆点的代价从小到大尝试，选第一个不越界、不压其他标签/标题条/「你」框的位置。
        def _density(i):
            px0, py0 = items[i][2], items[i][3]
            return sum(1 for j, it in enumerate(items)
                       if j != i and abs(it[2] - px0) <= 55 and abs(it[3] - py0) <= 45)
        order = sorted(range(len(items)), key=lambda i: (
            -_density(i), items[i][3], items[i][2]))
        used_boxes = []
        # 预占四条地图带的标题条，避免地点标签压到带名
        for _bid, (_x0, _y0, _x1, _y1, _bname) in BANDS.items():
            _tw, _th = text_size(mdc, _bname, F_BAND)
            used_boxes.append((_x0, _y0, _x0 + _tw + 16, _y0 + _th + 8))
        # 预占「你」标签框，避免地点文字压住实时坐标提示
        if snap and snap['map_no'] in BAND_OF:
            _bid = BAND_OF[snap['map_no']]
            _x0, _y0, _x1, _y1, _ = BANDS[_bid]
            _fx = _x0 + int((snap['hx'] / float(snap['w'])) * (_x1 - _x0))
            _fy = _y0 + int((snap['hy'] / float(snap['h'])) * (_y1 - _y0))
            _tw, _th = text_size(mdc, '你 (999,999)', F_SMALL)
            _ly = _fy + 14 if (_fy + _th + 22 <= _y1 - 2) else _fy - _th - 16
            used_boxes.append((_fx + 12, _ly - 2, _fx + 14 + _tw + 8, _ly + _th + 6))
        label_of = {}
        for i in order:
            name, maps, px, py, kind, has_real, is_cal = items[i]
            active = cur in maps
            fnt = F_NAME if (active or is_cal) else F_SMALL
            tw, th = text_size(mdc, name, fnt)
            lw, lh = tw + 8, th + 6
            # 候选：优先同高左右，其次小幅上下，确保不出所在带、不压其他标签
            band_top, band_bottom = HEADER_H + STATUS_H + 2, CH - 10
            for _bid, (_bx0, _by0, _bx1, _by1, _) in BANDS.items():
                if _by0 <= py <= _by1:
                    band_top, band_bottom = _by0 + 2, _by1 - 2
                    break
            cands = []
            for k, dy in enumerate((0, -28, 28, -56, 56, -84, 84, -112, 112, -140, 140)):
                cost = abs(dy) + (0 if k == 0 else 3)
                cands.append((cost, px + 11, py - 9 + dy))
                cands.append((cost + 1, px - lw - 11, py - 9 + dy))
            cands.append((36, px - lw // 2, py - th - 14))
            cands.append((36, px - lw // 2, py + 12))
            chosen = None
            for cost, lx, ly in sorted(cands, key=lambda c: c[0]):
                box = (lx - 3, ly - 3, lx + lw, ly + th + 1)
                if box[0] < 22 or box[2] > CW - 20 or box[1] < band_top or box[3] > band_bottom:
                    continue
                if any(not (box[2] < o[0] or box[0] > o[2] or box[3] < o[1] or box[1] > o[3])
                       for o in used_boxes):
                    continue
                chosen = (lx, ly, box); break
            if not chosen:
                lx, ly = px + 11, py - 9
                chosen = (lx, ly, (lx - 3, ly - 3, lx + lw, ly + th + 1))
            lx, ly, box = chosen
            used_boxes.append(box)
            label_of[i] = (lx, ly, box, fnt, tw, th)

        # 先画圆点（真实坐标）
        for i, (name, maps, px, py, kind, has_real, is_cal) in enumerate(items):
            active = cur in maps
            col = {'镇': rgb(60, 95, 150), '港': rgb(30, 120, 140),
                   '派': rgb(140, 60, 60), '山': rgb(90, 110, 60)}[kind]
            if active:
                ellipse(mdc, px - 9, py - 9, px + 9, py + 9, rgb(235, 70, 50), rgb(120, 20, 10), 2)
                ellipse(mdc, px - 4, py - 4, px + 4, py + 4, rgb(255, 240, 120))
            else:
                ellipse(mdc, px - 4, py - 4, px + 4, py + 4, col, rgb(40, 40, 40), 1)
                if has_real:
                    ellipse(mdc, px - 7, py - 7, px + 7, py + 7, None, col, 1)

        # 引导线：标签被挤得离圆点较远时，从圆点连一条细线到标签框，避免张冠李戴
        for i, (name, maps, px, py, kind, has_real, is_cal) in enumerate(items):
            lx, ly, box, fnt, tw, th = label_of[i]
            ex = min(max(px, box[0]), box[2])
            ey = min(max(py, box[1]), box[3])
            if (ex - px) ** 2 + (ey - py) ** 2 > 24 * 24:
                line(mdc, px, py, ex, ey, rgb(70, 62, 52), 1)

        # 再画文字（无红框：已校准=深色粗体＋浅色描边，未校准=灰字；当前所在=红色粗体）
        for i, (name, maps, px, py, kind, has_real, is_cal) in enumerate(items):
            active = cur in maps
            lx, ly, box, fnt, tw, th = label_of[i]
            if active:
                text_outline(mdc, lx, ly, name, rgb(200, 25, 15), fnt, rgb(255, 250, 235))
            elif is_cal:
                text_outline(mdc, lx, ly, name, rgb(15, 25, 20), fnt, rgb(255, 253, 245))
            else:
                text_outline(mdc, lx, ly, name, rgb(70, 68, 62), fnt, rgb(242, 240, 232))

        # 实时光点（野外地图内按格坐标精确定位）
        if snap and snap['map_no'] in BAND_OF:
            bid = BAND_OF[snap['map_no']]
            x0, y0, x1, y1, _ = BANDS[bid]
            fx = x0 + int((snap['hx'] / float(snap['w'])) * (x1 - x0))
            fy = y0 + int((snap['hy'] / float(snap['h'])) * (y1 - y0))
            ellipse(mdc, fx - 11, fy - 11, fx + 11, fy + 11, None, rgb(220, 40, 30), 2)
            line(mdc, fx - 16, fy, fx + 16, fy, rgb(220, 40, 30), 2)
            line(mdc, fx, fy - 16, fx, fy + 16, rgb(220, 40, 30), 2)
            ellipse(mdc, fx - 5, fy - 5, fx + 5, fy + 5, rgb(255, 60, 40), rgb(255, 255, 255), 1)
            lbl = '你 (%d,%d)' % (snap['hx'], snap['hy'])
            tw2, th2 = text_size(mdc, lbl, F_SMALL)
            ly = fy + 14 if (fy + th2 + 22 <= y1 - 2) else fy - th2 - 16
            rect(mdc, fx + 13, ly, fx + 15 + tw2 + 8, ly + th2 + 5, rgb(255, 250, 230), rgb(220, 40, 30), 1)
            text(mdc, fx + 17, ly + 2, lbl, rgb(200, 30, 20), F_SMALL)

        # 右下角图例卡片（东海带下方的空白区）
        lx0, ly0 = 676, 512
        rect(mdc, lx0, ly0, 1316, ly0 + 236, rgb(250, 246, 234), rgb(190, 175, 145))
        text(mdc, lx0 + 14, ly0 + 10, '图例：', rgb(60, 55, 45), F_SMALL)
        ellipse(mdc, lx0 + 76, ly0 + 15, lx0 + 84, ly0 + 23, rgb(60, 95, 150));   text(mdc, lx0 + 90, ly0 + 10, '城镇', rgb(45,45,45), F_SMALL)
        ellipse(mdc, lx0 + 150, ly0 + 15, lx0 + 158, ly0 + 23, rgb(30, 120, 140)); text(mdc, lx0 + 164, ly0 + 10, '码头', rgb(45,45,45), F_SMALL)
        ellipse(mdc, lx0 + 224, ly0 + 15, lx0 + 232, ly0 + 23, rgb(140, 60, 60));  text(mdc, lx0 + 238, ly0 + 10, '门派', rgb(45,45,45), F_SMALL)
        ellipse(mdc, lx0 + 298, ly0 + 15, lx0 + 306, ly0 + 23, rgb(90, 110, 60));  text(mdc, lx0 + 312, ly0 + 10, '名山/秘境', rgb(45,45,45), F_SMALL)
        ellipse(mdc, lx0 + 420, ly0 + 14, lx0 + 432, ly0 + 26, rgb(235, 70, 50));  text(mdc, lx0 + 440, ly0 + 10, '当前所在', rgb(170,30,20), F_SMALL)

        text(mdc, lx0 + 14, ly0 + 48, '深色粗体＝已校准真实坐标', rgb(20, 30, 25), F_NAME)
        text(mdc, lx0 + 260, ly0 + 50, '灰字＝未校准', rgb(70, 68, 62), F_SMALL)

        ellipse(mdc, lx0 + 18, ly0 + 92, lx0 + 42, ly0 + 116, None, rgb(220, 40, 30), 2)
        line(mdc, lx0 + 10, ly0 + 104, lx0 + 50, ly0 + 104, rgb(220, 40, 30), 2)
        line(mdc, lx0 + 30, ly0 + 84, lx0 + 30, ly0 + 124, rgb(220, 40, 30), 2)
        ellipse(mdc, lx0 + 25, ly0 + 99, lx0 + 35, ly0 + 109, rgb(255, 60, 40), rgb(255, 255, 255), 1)
        text(mdc, lx0 + 60, ly0 + 96, '你＝当前角色位置（野外按格坐标实时定位）', rgb(200, 30, 20), F_SMALL)

        text(mdc, lx0 + 14, ly0 + 140, '底图＝游戏原始地图数据重建（每格 2 像素，真实比例）。', rgb(90, 85, 75), F_SMALL)
        text(mdc, lx0 + 14, ly0 + 168, '走到新野外地图或走进地点会自动记录坐标，无需重启。', rgb(90, 85, 75), F_SMALL)
        text(mdc, lx0 + 14, ly0 + 196, '带 3 翠北岭在上、带 2 渠中岭居中、带 1 大南岭在下；右侧为东海。', rgb(90, 85, 75), F_SMALL)

        # ---------- 右下角：内存修改器控制面板（整合自 shk3_trainer.py） ----------
        px0, py0, pw, ph = 676, 752, 640, 160
        rect(mdc, px0, py0, px0 + pw, py0 + ph, rgb(250, 246, 234), rgb(190, 175, 145))
        UI_HITS.clear()

        def cbox(x, y, key, label, on):
            rect(mdc, x, y, x + 18, y + 18, rgb(255, 255, 255), rgb(90, 85, 75), 2)
            if on:
                line(mdc, x + 4, y + 9, x + 8, y + 14, rgb(200, 30, 20), 3)
                line(mdc, x + 8, y + 14, x + 15, y + 4, rgb(200, 30, 20), 3)
            text(mdc, x + 24, y - 2, label, rgb(35, 35, 35), F_SMALL)
            tw, th = text_size(mdc, label, F_SMALL)
            UI_HITS[key] = (x - 4, y - 4, x + 24 + tw + 4, y + 22)

        ry = py0 + 12
        cbox(px0 + 14, ry, 'noenc', '不遇敌', TR['noenc'])
        cbox(px0 + 112, ry, 'stepenc', '步步遇敌', TR['stepenc'])
        cbox(px0 + 232, ry, 'lockhp', '锁血', TR['lockhp'])
        cbox(px0 + 322, ry, 'lockmp', '锁内力', TR['lockmp'])
        cbox(px0 + 560, ry, 'topmost', '总置顶', TOPMOST)

        ry2 = py0 + 46
        cbox(px0 + 14, ry2, 'lockgold', '锁钱', TR['lockgold'])
        ex0 = px0 + 76
        rect(mdc, ex0, ry2 - 2, ex0 + 76, ry2 + 20, rgb(255, 255, 255), rgb(90, 85, 75), 1)
        text(mdc, ex0 + 6, ry2, TR['gold_text'] + ('|' if EDIT_GOLD else ''), rgb(20, 20, 20), F_SMALL)
        UI_HITS['gold_edit'] = (ex0 - 4, ry2 - 6, ex0 + 80, ry2 + 24)

        # 重新连接按钮
        bx0 = px0 + 172
        rect(mdc, bx0, ry2 - 3, bx0 + 96, ry2 + 21, rgb(238, 232, 214), rgb(120, 110, 88), 1)
        text(mdc, bx0 + 12, ry2, '重新连接', rgb(30, 50, 58), F_SMALL)
        UI_HITS['reconnect'] = (bx0 - 2, ry2 - 6, bx0 + 98, ry2 + 24)

        # 速度标签 + 滑块（1.0 ~ 3.0 倍）
        text(mdc, px0 + 284, ry2, '速度 %.1f 倍' % SPEED, rgb(35, 35, 35), F_SMALL)
        sx0, sx1, sy = px0 + 396, px0 + 626, ry2 + 2
        rect(mdc, sx0, sy + 8, sx1, sy + 12, rgb(205, 195, 175), rgb(150, 140, 120), 1)
        for i in range(5):
            tx = sx0 + int((sx1 - sx0) * i / 4.0)
            line(mdc, tx, sy + 12, tx, sy + 17, rgb(150, 140, 120), 1)
        kx = sx0 + int((SPEED - 1.0) / 2.0 * (sx1 - sx0))
        rect(mdc, kx - 7, sy, kx + 7, sy + 20, rgb(70, 120, 160), rgb(30, 60, 90), 1)
        UI_HITS['slider'] = (sx0, sy - 6, sx1, sy + 24)

        # 状态与提示
        scol = rgb(20, 90, 55) if TR_STATUS[0].startswith('已连接 PID') else rgb(160, 50, 40)
        text(mdc, px0 + 14, py0 + 84, TR_STATUS[0], scol, F_SMALL)
        if TR_STATUS[1]:
            text(mdc, px0 + 14, py0 + 108, TR_STATUS[1], rgb(35, 35, 35), F_SMALL)
        text(mdc, px0 + 14, py0 + 132, '先启动游戏并进入角色再勾选；加速拖动滑块 1~3 倍；锁血/锁内力对全队生效；关闭窗口即全部失效。', rgb(100, 95, 85), F_SMALL)

        g32.BitBlt(hdc, 0, 0, CW, CH, mdc, 0, 0, 0x00CC0020)
    finally:
        g32.SelectObject(mdc, ob); g32.DeleteObject(bmp); g32.DeleteDC(mdc)
        u32.EndPaint(hwnd, ctypes.byref(ps))

def nearest_place(map_no):
    for name, maps, _, _, _ in PLACES:
        if map_no in maps: return name
    return None

def calibration_count():
    """返回 (已校准地点数, 总地点数)；有真实入口(非 guess)即算已校准。"""
    ok = 0
    for name, maps, _, _, _ in PLACES:
        for bid in BANDS:
            if any(len(rec) >= 5 and rec[4] != 'guess'
                   for rec in LEARNED.get(str(bid), {}).get(name, [])):
                ok += 1; break
    return ok, len(PLACES)

WNDPROC = ctypes.WINFUNCTYPE(ctypes.c_ssize_t, wt.HWND, wt.UINT, wt.WPARAM, wt.LPARAM)

def toggle_topmost(hwnd):
    """切换总置顶并持久化。"""
    global TOPMOST
    TOPMOST = not TOPMOST
    u32.SetWindowPos(hwnd, -1 if TOPMOST else -2, 0, 0, 0, 0, 0x0001 | 0x0002)  # HWND_TOPMOST / HWND_NOTOPMOST
    d = load_ui(); d['topmost'] = TOPMOST; save_ui(d)
    u32.InvalidateRect(hwnd, None, 1)

def _wndproc(hwnd, msg, wp, lp):
    global F_TITLE, F_SUB, F_NAME, F_BAND, F_SMALL, EDIT_GOLD, DRAG_SLIDER
    if msg == WM_CREATE:
        F_TITLE = g32.CreateFontW(-24, 0, 0, 0, 700, 0, 0, 0, 1, 0, 0, 0, 0, 'Microsoft YaHei')
        F_SUB   = g32.CreateFontW(-16, 0, 0, 0, 400, 0, 0, 0, 1, 0, 0, 0, 0, 'Microsoft YaHei')
        F_BAND  = g32.CreateFontW(-15, 0, 0, 0, 700, 0, 0, 0, 1, 0, 0, 0, 0, 'Microsoft YaHei')
        F_NAME  = g32.CreateFontW(-17, 0, 0, 0, 700, 0, 0, 0, 1, 0, 0, 0, 0, 'Microsoft YaHei')
        F_SMALL = g32.CreateFontW(-14, 0, 0, 0, 400, 0, 0, 0, 1, 0, 0, 0, 0, 'Microsoft YaHei')
        u32.SetTimer(hwnd, 1, 120, None)   # 重绘
        u32.SetTimer(hwnd, 2, 30, None)    # 修改器刷新（写内存/更新状态）
        return 0
    elif msg == WM_PAINT:
        draw(hwnd)
        return 0
    elif msg == WM_TIMER:
        if wp == 2:
            try:
                trainer_refresh()
            except Exception:
                log_error('trainer_refresh', traceback.format_exc())
        else:
            u32.InvalidateRect(hwnd, None, 0)
        return 0
    elif msg == WM_LBUTTONDOWN:
        x = lp & 0xffff
        y = (lp >> 16) & 0xffff
        if ui_click(hwnd, x, y):
            u32.InvalidateRect(hwnd, None, 0)
        return 0
    elif msg == WM_MOUSEMOVE:
        if DRAG_SLIDER:
            set_speed_by_x(lp & 0xffff)
            u32.InvalidateRect(hwnd, None, 0)
        return 0
    elif msg == WM_LBUTTONUP:
        DRAG_SLIDER = False
        return 0
    elif msg == WM_CHAR:
        if EDIT_GOLD:
            ch = chr(wp & 0xffff)
            if ch in '0123456789':
                if len(TR['gold_text']) < 9:
                    TR['gold_text'] += ch
            elif ch == '\b':
                TR['gold_text'] = TR['gold_text'][:-1]
            elif ch in ('\r', '\n', '\x1b'):
                EDIT_GOLD = False
            u32.InvalidateRect(hwnd, None, 0)
        return 0
    elif msg == WM_DESTROY:
        u32.KillTimer(hwnd, 1); u32.KillTimer(hwnd, 2)
        _SPEED_STOP.set()
        u32.PostQuitMessage(0)
        return 0
    return u32.DefWindowProcW(hwnd, msg, wp, lp)

def wndproc(hwnd, msg, wp, lp):
    try:
        return _wndproc(hwnd, msg, wp, lp)
    except Exception:
        log_error('wndproc msg=%s' % hex(msg), traceback.format_exc())
        return 0

class WNDCLASSW(ctypes.Structure):
    _fields_ = [('style', wt.UINT), ('lpfnWndProc', WNDPROC),
                ('cbClsExtra', ctypes.c_int), ('cbWndExtra', ctypes.c_int),
                ('hInstance', wt.HINSTANCE), ('hIcon', ctypes.c_void_p),
                ('hCursor', ctypes.c_void_p), ('hbrBackground', ctypes.c_void_p),
                ('lpszMenuName', ctypes.c_wchar_p), ('lpszClassName', ctypes.c_wchar_p)]

def main():
    global TOPMOST
    existing = u32.FindWindowW('Shk3MapWin', None)
    if existing:
        u32.ShowWindow(existing, 9); u32.SetForegroundWindow(existing)
        return 0
    log_error('START', '导航图启动 PID=%s' % os.getpid())
    threading.Thread(target=booster_loop, daemon=True).start()   # 加速线程
    cls = WNDCLASSW()
    cls.style = 0; cls.lpfnWndProc = WNDPROC(wndproc)
    cls.hInstance = k32.GetModuleHandleW(None)
    cls.hCursor = u32.LoadCursorW(None, ctypes.c_void_p(32512))
    cls.hbrBackground = ctypes.c_void_p(6)
    cls.lpszClassName = 'Shk3MapWin'
    if not u32.RegisterClassW(ctypes.byref(cls)) and k32.GetLastError() != 1410:
        return 1
    hwnd = u32.CreateWindowExW(0, 'Shk3MapWin', '侠客英雄传3 · 江湖导航图  by 酷到无言',
                               0x00C80000, 120, 60, CW + 16, CH + 39,
                               None, None, cls.hInstance, None)
    if not hwnd: return 1
    u32.ShowWindow(hwnd, 5)
    TOPMOST = bool(load_ui().get('topmost', False))
    if TOPMOST:
        u32.SetWindowPos(hwnd, -1, 0, 0, 0, 0, 0x0001 | 0x0002)  # 恢复上次的总置顶选择
    msg = wt.MSG()
    while True:
        ret = u32.GetMessageW(ctypes.byref(msg), None, 0, 0)
        if ret > 0:
            u32.TranslateMessage(ctypes.byref(msg)); u32.DispatchMessageW(ctypes.byref(msg))
        else:
            break
    if ST.h: k32.CloseHandle(ST.h)
    return 0

if __name__ == '__main__':
    try:
        main()
    except Exception:
        log_error('main', traceback.format_exc())
        raise
