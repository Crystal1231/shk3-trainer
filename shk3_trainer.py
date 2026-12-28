# -*- coding: utf-8 -*-
"""
《侠客英雄传3》内存修改器（DOSBox-X 版）
功能：不遇敌 / 步步遇敌 / 锁血 / 锁内力 / 锁钱 / 游戏加速(1x~3x 滑块)

原理：
  1. 通过 BIOS 复位向量 EA5BE000F0 定位 DOSBox-X 模拟内存基址 MemBase
  2. 游戏是 32 位保护模式程序，其线性地址经扩展器映射到 MemBase + 固定偏移；
     用「游戏模式 [0x98258]==8 + 队伍结构 + 银两/地图合理」自校准得到偏移 K
  3. 物理地址 = K + 线性地址。地址来源：GitHub fullmetal451/shk3-remaster
     对 SHK3_.EXE (SHA256 76252b57...) 的 Ghidra / Capstone 逆向文档：
       队伍 0xa171e，6 人 x 29 字节：
         +0x01 HP(i16)  +0x09 内力(i16)  +0x0b HP上限(u16)
         +0x0d 内力上限(u16)  +0x13 旗标(bit0=在队)
       银两 0x999b4 (i32)
       遇敌步数 0xa226a (u16)，每走一步 +1，0x14292 拿它与门槛+rand(0..69) 比较开战
       游戏模式 0x98258 (正常游玩恒为 8)
       计时计数 [0x51775]（120Hz 计时中断每次 +1，所有游戏等待都是 while([0x51775]<n)）
  4. 加速：按滑块倍率，用后台线程额外递增 [0x51775]，使游戏节拍等效加快；
     不改动游戏代码、不改 PIT 硬件、音乐按采样数驱动故不变调。
"""
import ctypes
import ctypes.wintypes as wt
import struct
import sys
import time
import threading
import traceback
import os

LOG_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'trainer_error.log')

def log_error(tag, exc_text):
    try:
        with open(LOG_PATH, 'a', encoding='utf-8') as f:
            f.write('[%s] %s\n%s\n' % (time.strftime('%Y-%m-%d %H:%M:%S'), tag, exc_text))
    except Exception:
        pass

# ---------------- Win32 常量 ----------------
PROCESS_QUERY_INFORMATION = 0x0400
PROCESS_VM_READ = 0x0010
PROCESS_VM_WRITE = 0x0020
PROCESS_VM_OPERATION = 0x0008
MEM_COMMIT = 0x1000
READABLE = (0x02, 0x04, 0x08, 0x20, 0x40, 0x80)

WM_CREATE, WM_DESTROY, WM_TIMER, WM_COMMAND, WM_SETFONT = 0x0001, 0x0002, 0x0113, 0x0111, 0x0030
WM_HSCROLL = 0x0114
BM_GETCHECK, BM_SETCHECK = 0x00F0, 0x00F1
ES_AUTOHSCROLL = 0x0080
WS_VISIBLE, WS_CHILD = 0x10000000, 0x40000000
BS_AUTOCHECKBOX, BS_PUSHBUTTON = 0x0003, 0x0000
TBS_HORZ, TBS_AUTOTICKS = 0x0000, 0x0001
TBM_GETPOS, TBM_SETRANGE, TBM_SETPOS, TBM_SETLINESIZE, TBM_SETPAGESIZE = 0x0400, 0x0406, 0x0405, 0x0404, 0x0407

ID_NOENC, ID_STEPENC, ID_LOCKHP, ID_LOCKMP, ID_LOCKGOLD = 101, 102, 103, 104, 105
ID_GOLDVAL, ID_REFRESH, ID_STATUS, ID_HINT = 106, 107, 108, 109
ID_SPEEDLBL, ID_SPEEDBAR = 110, 111

# ---------------- Win32 函数签名（64 位安全） ----------------
k32, u32, g32 = ctypes.windll.kernel32, ctypes.windll.user32, ctypes.windll.gdi32
winmm, comctl32 = ctypes.windll.winmm, ctypes.windll.comctl32
winmm.timeBeginPeriod.argtypes = [ctypes.c_uint]; winmm.timeBeginPeriod.restype = ctypes.c_uint
winmm.timeEndPeriod.argtypes = [ctypes.c_uint]; winmm.timeEndPeriod.restype = ctypes.c_uint
comctl32.InitCommonControls.argtypes = []; comctl32.InitCommonControls.restype = None
k32.OpenProcess.argtypes = [wt.DWORD, wt.BOOL, wt.DWORD]; k32.OpenProcess.restype = wt.HANDLE
k32.CloseHandle.argtypes = [wt.HANDLE]; k32.CloseHandle.restype = wt.BOOL
k32.ReadProcessMemory.argtypes = [wt.HANDLE, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_size_t, ctypes.POINTER(ctypes.c_size_t)]
k32.ReadProcessMemory.restype = wt.BOOL
k32.WriteProcessMemory.argtypes = [wt.HANDLE, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_size_t, ctypes.POINTER(ctypes.c_size_t)]
k32.WriteProcessMemory.restype = wt.BOOL
k32.VirtualQueryEx.argtypes = [wt.HANDLE, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_size_t]
k32.VirtualQueryEx.restype = ctypes.c_size_t
k32.CreateToolhelp32Snapshot.argtypes = [wt.DWORD, wt.DWORD]; k32.CreateToolhelp32Snapshot.restype = wt.HANDLE
k32.Process32FirstW.argtypes = [wt.HANDLE, ctypes.c_void_p]; k32.Process32FirstW.restype = wt.BOOL
k32.Process32NextW.argtypes = [wt.HANDLE, ctypes.c_void_p]; k32.Process32NextW.restype = wt.BOOL
k32.GetModuleHandleW.argtypes = [ctypes.c_wchar_p]; k32.GetModuleHandleW.restype = wt.HMODULE
u32.GetWindowThreadProcessId.argtypes = [wt.HWND, ctypes.POINTER(wt.DWORD)]; u32.GetWindowThreadProcessId.restype = wt.DWORD
u32.GetWindowTextLengthW.argtypes = [wt.HWND]; u32.GetWindowTextLengthW.restype = ctypes.c_int
u32.GetWindowTextW.argtypes = [wt.HWND, ctypes.c_wchar_p, ctypes.c_int]; u32.GetWindowTextW.restype = ctypes.c_int
u32.SetWindowTextW.argtypes = [wt.HWND, ctypes.c_wchar_p]; u32.SetWindowTextW.restype = wt.BOOL
u32.EnumWindows.argtypes = [ctypes.c_void_p, wt.LPARAM]; u32.EnumWindows.restype = wt.BOOL
u32.CreateWindowExW.argtypes = [wt.DWORD, ctypes.c_wchar_p, ctypes.c_wchar_p, wt.DWORD,
                                ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int,
                                wt.HWND, wt.HMENU, wt.HINSTANCE, ctypes.c_void_p]
u32.CreateWindowExW.restype = wt.HWND
u32.DefWindowProcW.argtypes = [wt.HWND, wt.UINT, wt.WPARAM, wt.LPARAM]; u32.DefWindowProcW.restype = ctypes.c_ssize_t
u32.SendMessageW.argtypes = [wt.HWND, wt.UINT, wt.WPARAM, wt.LPARAM]; u32.SendMessageW.restype = ctypes.c_ssize_t
u32.SetTimer.argtypes = [wt.HWND, ctypes.c_uint, wt.UINT, ctypes.c_void_p]; u32.SetTimer.restype = ctypes.c_uint
u32.KillTimer.argtypes = [wt.HWND, ctypes.c_uint]; u32.KillTimer.restype = wt.BOOL
u32.PostQuitMessage.argtypes = [ctypes.c_int]; u32.PostQuitMessage.restype = None
u32.RegisterClassW.argtypes = [ctypes.c_void_p]; u32.RegisterClassW.restype = wt.ATOM
u32.LoadCursorW.argtypes = [wt.HINSTANCE, ctypes.c_void_p]; u32.LoadCursorW.restype = ctypes.c_void_p
u32.GetMessageW.argtypes = [ctypes.c_void_p, wt.HWND, wt.UINT, wt.UINT]; u32.GetMessageW.restype = ctypes.c_int
u32.TranslateMessage.argtypes = [ctypes.c_void_p]; u32.TranslateMessage.restype = wt.BOOL
u32.DispatchMessageW.argtypes = [ctypes.c_void_p]; u32.DispatchMessageW.restype = ctypes.c_ssize_t
u32.ShowWindow.argtypes = [wt.HWND, ctypes.c_int]; u32.ShowWindow.restype = wt.BOOL
u32.UpdateWindow.argtypes = [wt.HWND]; u32.UpdateWindow.restype = wt.BOOL
u32.FindWindowW.argtypes = [ctypes.c_wchar_p, ctypes.c_wchar_p]; u32.FindWindowW.restype = wt.HWND
u32.SetForegroundWindow.argtypes = [wt.HWND]; u32.SetForegroundWindow.restype = wt.BOOL
g32.CreateFontW.argtypes = [ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int,
                            ctypes.c_int, wt.DWORD, wt.DWORD, wt.DWORD, wt.DWORD,
                            wt.DWORD, wt.DWORD, wt.DWORD, wt.DWORD, ctypes.c_wchar_p]
g32.CreateFontW.restype = ctypes.c_void_p

class MBI(ctypes.Structure):
    _fields_ = [('BaseAddress', ctypes.c_void_p), ('AllocationBase', ctypes.c_void_p),
                ('AllocationProtect', wt.DWORD), ('RegionSize', ctypes.c_size_t),
                ('State', wt.DWORD), ('Protect', wt.DWORD), ('Type', wt.DWORD)]

class PROCESSENTRY32W(ctypes.Structure):
    _fields_ = [('dwSize', wt.DWORD), ('cntUsage', wt.DWORD), ('th32ProcessID', wt.DWORD),
                ('th32DefaultHeapID', ctypes.c_void_p), ('th32ModuleID', wt.DWORD),
                ('cntThreads', wt.DWORD), ('th32ParentProcessID', wt.DWORD),
                ('pcPriClassBase', wt.LONG), ('dwFlags', wt.DWORD), ('szExeFile', ctypes.c_wchar * 260)]

# ---------------- 内存读写 ----------------
def rpm(h, addr, size):
    buf = ctypes.create_string_buffer(size)
    n = ctypes.c_size_t()
    return buf.raw[:n.value] if k32.ReadProcessMemory(h, ctypes.c_void_p(addr), buf, size, ctypes.byref(n)) else None

def wpm(h, addr, data):
    buf = ctypes.create_string_buffer(data, len(data))
    n = ctypes.c_size_t()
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
    snap = k32.CreateToolhelp32Snapshot(0x2, 0)
    res = []
    e = PROCESSENTRY32W(); e.dwSize = ctypes.sizeof(e)
    if k32.Process32FirstW(snap, ctypes.byref(e)):
        while True:
            if e.szExeFile.lower() == 'dosbox.exe':
                titles = win_title(e.th32ProcessID)
                score = 2 if any('SHK3' in t.upper() for t in titles) else 1
                res.append((score, e.th32ProcessID))
            if not k32.Process32NextW(snap, ctypes.byref(e)):
                break
    k32.CloseHandle(snap)
    res.sort(reverse=True)
    return [pid for _, pid in res]

def find_membase(h):
    """BIOS 复位向量 EA 5B E0 00 F0 位于物理 0xFFFF0"""
    sig = b'\xea\x5b\xe0\x00\xf0'
    addr = 0; mbi = MBI()
    while k32.VirtualQueryEx(h, ctypes.c_void_p(addr), ctypes.byref(mbi), ctypes.sizeof(mbi)):
        b = mbi.BaseAddress or 0
        if mbi.State == MEM_COMMIT and mbi.Protect in READABLE and mbi.RegionSize >= 0x100000:
            buf = ctypes.create_string_buffer(mbi.RegionSize); n = ctypes.c_size_t()
            if k32.ReadProcessMemory(h, ctypes.c_void_p(b), buf, mbi.RegionSize, ctypes.byref(n)):
                data = buf.raw[:n.value]; pos = 0
                while True:
                    i = data.find(sig, pos)
                    if i < 0: break
                    cand = b + i - 0xFFFF0
                    bda = rpm(h, cand + 0x413, 2)
                    if bda and 64 <= struct.unpack('<H', bda)[0] <= 2048:
                        return cand
                    pos = i + 1
        addr = b + mbi.RegionSize
        if addr >= 0x800000000000: break
    return None

# ---------------- 游戏状态 ----------------
K_HINT = 0x120100   # 线性地址到 MemBase 偏移的常用值（加速首次定位）

class State:
    def __init__(self):
        self.pid = None; self.h = None; self.base = None; self.K = None
        self.last_status = ''
        self.connect()

    def connect(self):
        if self.h: k32.CloseHandle(self.h)
        self.pid = self.h = self.base = self.K = None
        self.last_status = ''
        for pid in find_dosbox_pids():
            h = k32.OpenProcess(PROCESS_QUERY_INFORMATION | PROCESS_VM_READ |
                                PROCESS_VM_WRITE | PROCESS_VM_OPERATION, False, pid)
            if not h: continue
            base = find_membase(h)
            if base:
                self.pid, self.h, self.base = pid, h, base
                self.K = self._calibrate()
                if self.K: return
            k32.CloseHandle(self.h if self.h else h)
            self.pid = self.h = self.base = self.K = None

    @staticmethod
    def party_ok(data):
        """宽松校验：战斗/剧情中非在队成员会有残留值（如内力>上限、HP=0），
        只校验在队成员的核心字段，避免在正常游戏中误判断连。"""
        if not data or len(data) < 174: return False
        inparty = 0
        for m in range(6):
            r = data[29 * m:29 * (m + 1)]
            lv = r[0]
            if not (0 <= lv <= 99): return False
            hp, atk, dfn, spd, mp = struct.unpack_from('<5h', r, 1)
            hpmax, mpmax = struct.unpack_from('<2H', r, 11)
            if not (0 <= hp <= hpmax <= 9999): return False
            if not (0 <= hpmax <= 9999 and 0 <= mpmax <= 9999): return False
            if not (-1 <= mp <= 9999 and 0 <= atk <= 9999 and 0 <= dfn <= 9999 and 0 <= spd <= 9999): return False
            if r[0x13] & 1:
                inparty += 1
                if not (1 <= lv <= 99 and 0 < hp <= hpmax): return False
        return inparty >= 1

    def _valid(self, K):
        gm = rpm(self.h, K + 0x98258, 1)
        if not gm or gm[0] != 8: return False
        if not self.party_ok(rpm(self.h, K + 0xa171e, 174)): return False
        gold = rpm(self.h, K + 0x999b4, 4)
        mp = rpm(self.h, K + 0xa1368, 4)
        if not gold or not mp: return False
        if not (0 <= struct.unpack('<i', gold)[0] <= 99999999): return False
        if not (0 <= struct.unpack('<i', mp)[0] <= 300): return False
        return True

    def _calibrate(self):
        guess = self.base + K_HINT
        if self._valid(guess): return guess
        region = rpm(self.h, self.base, 0x1000000)
        if not region: return None
        for i in range(0x10000, len(region) - 1):
            if region[i] == 8:
                K = self.base + i - 0x98258
                if K > self.base and self._valid(K):
                    return K
        return None

    def rd(self, linear, fmt):
        d = rpm(self.h, self.K + linear, struct.calcsize(fmt))
        return struct.unpack(fmt, d)[0] if d and len(d) == struct.calcsize(fmt) else None

    def wr(self, linear, fmt, val):
        return wpm(self.h, self.K + linear, struct.pack(fmt, val))

    def refresh(self, no_enc, step_enc, lock_hp, lock_mp, lock_gold, gold_value):
        if not self.h or not self.K:
            self.connect()
            if not self.h or not self.K:
                self.set_status('未找到正在运行的《侠客英雄传3》\n'
                                '请先启动游戏并进入角色，再点「重新连接」。')
                return
        party = rpm(self.h, self.K + 0xa171e, 174)
        if not party or len(party) < 174:
            # 已校准过则保留连接，仅等待游戏载入角色数据
            self.set_status('已连接 DOSBox-X (PID %d)\n等待进入游戏 / 读取存档…\n'
                            '（看到角色与菜单后自动生效）' % self.pid)
            return

        gold = self.rd(0x999b4, '<i')
        enc = self.rd(0xa226a, '<H')
        map_no = self.rd(0xa1368, '<i')
        p0 = party[:29]
        hp = struct.unpack_from('<h', p0, 1)[0]
        mp = struct.unpack_from('<h', p0, 9)[0]
        hpmax = struct.unpack_from('<H', p0, 11)[0]
        mpmax = struct.unpack_from('<H', p0, 13)[0]

        if no_enc:
            self.wr(0xa226a, '<H', 0)
        elif step_enc:
            self.wr(0xa226a, '<H', 9999)

        if lock_hp or lock_mp:
            for m in range(6):
                r = party[29 * m:29 * (m + 1)]
                if not (r[0x13] & 1):
                    continue
                hpm, mpm = struct.unpack_from('<2H', r, 11)
                if lock_hp and 0 < hpm <= 9999:
                    self.wr(0xa171f + 29 * m, '<H', hpm)
                if lock_mp and 0 < mpm <= 9999:
                    self.wr(0xa1727 + 29 * m, '<H', mpm)

        if lock_gold:
            self.wr(0x999b4, '<i', gold_value)
        else:
            gold_value = gold

        text = ('已连接 DOSBox-X   PID %d   偏移 %s\n'
                '地图 %s   遇敌步数 %s\n'
                '主角 HP %s / %s     内力 %s / %s\n'
                '银两 %s') % (self.pid, hex(self.K - self.base),
                             map_no, enc, hp, hpmax, mp, mpmax, gold)
        self.set_status(text)

    def set_status(self, text):
        if text != self.last_status:
            self.last_status = text
            u32.SetWindowTextW(hwnds[ID_STATUS], text)

# ---------------- 加速线程 ----------------
speed = 1.0            # 倍率，1.0 ~ 3.0
stop_evt = threading.Event()

def booster_loop():
    """以 120Hz 节奏额外递增 [0x51775]，等效倍率 = 1 + (speed-1)"""
    acc = 0.0
    nxt = time.perf_counter()
    try:
        while not stop_evt.wait(max(0.0, nxt - time.perf_counter())):
            nxt += 1.0 / 120.0
            now = time.perf_counter()
            if nxt < now - 0.05:
                nxt = now
            s = speed
            if s > 1.001 and ST.h and ST.K:
                acc += (s - 1.0)
                add = int(acc)
                if add > 0:
                    acc -= add
                    addr = ST.K + 0x51775
                    d = rpm(ST.h, addr, 4)
                    if d and len(d) == 4:
                        wpm(ST.h, addr, struct.pack('<I', struct.unpack('<I', d)[0] + add))
    except Exception:
        log_error('booster_loop', traceback.format_exc())

# ---------------- GUI ----------------
ST = State()
hwnds = {}
font = None

def mk_ctrl(parent, cls, text, x, y, w, h, cid, style=WS_VISIBLE | WS_CHILD):
    hw = u32.CreateWindowExW(0, cls, text, style, x, y, w, h,
                             parent, ctypes.c_void_p(cid), None, None)
    if font: u32.SendMessageW(hw, WM_SETFONT, font, 1)
    return hw

def checked(cid):
    return u32.SendMessageW(hwnds[cid], BM_GETCHECK, 0, 0) == 1

def get_gold_edit():
    buf = ctypes.create_unicode_buffer(32)
    u32.GetWindowTextW(hwnds[ID_GOLDVAL], buf, 32)
    try: return max(0, min(int(buf.value.strip()), 999999999))
    except ValueError: return 999999

def sync_speed():
    global speed
    pos = u32.SendMessageW(hwnds[ID_SPEEDBAR], TBM_GETPOS, 0, 0)
    speed = pos / 10.0   # 10..30 -> 1.0x..3.0x
    u32.SetWindowTextW(hwnds[ID_SPEEDLBL], '速度 %.1f 倍' % speed)

WNDPROC = ctypes.WINFUNCTYPE(ctypes.c_ssize_t, wt.HWND, wt.UINT, wt.WPARAM, wt.LPARAM)

def wndproc(hwnd, msg, wp, lp):
    global font
    try:
        return _wndproc(hwnd, msg, wp, lp)
    except Exception:
        log_error('wndproc msg=%s' % hex(msg), traceback.format_exc())
        return 0

def _wndproc(hwnd, msg, wp, lp):
    if msg == WM_CREATE:
        font = g32.CreateFontW(-16, 0, 0, 0, 400, 0, 0, 0, 1, 0, 0, 0, 0, 'Microsoft YaHei')
        title_font = g32.CreateFontW(-19, 0, 0, 0, 700, 0, 0, 0, 1, 0, 0, 0, 0, 'Microsoft YaHei')
        hwnds['title'] = mk_ctrl(hwnd, 'Static', '侠客英雄传3 内存修改器（DOSBox-X）', 18, 14, 390, 30, 100)
        u32.SendMessageW(hwnds['title'], WM_SETFONT, title_font, 1)
        hwnds[ID_STATUS] = mk_ctrl(hwnd, 'Static', '正在连接…', 18, 50, 390, 100, ID_STATUS)
        y0 = 158
        hwnds[ID_NOENC] = mk_ctrl(hwnd, 'Button', '不遇敌（遇敌步数清零）', 22, y0, 210, 28, ID_NOENC, WS_VISIBLE | WS_CHILD | BS_AUTOCHECKBOX)
        hwnds[ID_STEPENC] = mk_ctrl(hwnd, 'Button', '步步遇敌（每步触发战斗）', 22, y0 + 34, 210, 28, ID_STEPENC, WS_VISIBLE | WS_CHILD | BS_AUTOCHECKBOX)
        hwnds[ID_LOCKHP] = mk_ctrl(hwnd, 'Button', '锁血（在队成员 HP 补满）', 22, y0 + 68, 210, 28, ID_LOCKHP, WS_VISIBLE | WS_CHILD | BS_AUTOCHECKBOX)
        hwnds[ID_LOCKMP] = mk_ctrl(hwnd, 'Button', '锁内力（在队成员内力补满）', 22, y0 + 102, 210, 28, ID_LOCKMP, WS_VISIBLE | WS_CHILD | BS_AUTOCHECKBOX)
        hwnds[ID_LOCKGOLD] = mk_ctrl(hwnd, 'Button', '锁钱：', 22, y0 + 136, 70, 28, ID_LOCKGOLD, WS_VISIBLE | WS_CHILD | BS_AUTOCHECKBOX)
        hwnds[ID_GOLDVAL] = mk_ctrl(hwnd, 'Edit', '999999', 96, y0 + 136, 110, 28, ID_GOLDVAL, WS_VISIBLE | WS_CHILD | ES_AUTOHSCROLL)
        hwnds[ID_REFRESH] = mk_ctrl(hwnd, 'Button', '重新连接', 268, y0 + 136, 130, 28, ID_REFRESH, WS_VISIBLE | WS_CHILD | BS_PUSHBUTTON)
        hwnds[ID_SPEEDLBL] = mk_ctrl(hwnd, 'Static', '速度 1.0 倍', 22, y0 + 178, 90, 26, ID_SPEEDLBL)
        hwnds[ID_SPEEDBAR] = mk_ctrl(hwnd, 'msctls_trackbar32', '', 112, y0 + 174, 286, 32, ID_SPEEDBAR,
                                     WS_VISIBLE | WS_CHILD | TBS_HORZ | TBS_AUTOTICKS)
        u32.SendMessageW(hwnds[ID_SPEEDBAR], TBM_SETRANGE, 1, (30 << 16) | 10)  # 10..30
        u32.SendMessageW(hwnds[ID_SPEEDBAR], TBM_SETPAGESIZE, 0, 10)
        u32.SendMessageW(hwnds[ID_SPEEDBAR], TBM_SETLINESIZE, 0, 5)
        u32.SendMessageW(hwnds[ID_SPEEDBAR], TBM_SETPOS, 1, 10)
        sync_speed()
        hwnds[ID_HINT] = mk_ctrl(hwnd, 'Static',
                                 '先启动游戏并进入角色（读档或新游戏），再勾选功能。\n'
                                 '加速拖动滑块调 1~3 倍；锁血/锁内力对全队生效；关闭窗口即全部失效。',
                                 18, y0 + 214, 390, 46, ID_HINT)
        u32.SetTimer(hwnd, 1, 25, None)
        return 0
    elif msg == WM_COMMAND:
        cid = wp & 0xFFFF
        if cid in (ID_NOENC, ID_STEPENC):
            other = ID_STEPENC if cid == ID_NOENC else ID_NOENC
            if checked(cid): u32.SendMessageW(hwnds[other], BM_SETCHECK, 0, 0)
        elif cid == ID_REFRESH:
            ST.connect()
        return 0
    elif msg == WM_HSCROLL:
        sync_speed()
        return 0
    elif msg == WM_TIMER:
        try:
            ST.refresh(checked(ID_NOENC), checked(ID_STEPENC),
                       checked(ID_LOCKHP), checked(ID_LOCKMP),
                       checked(ID_LOCKGOLD), get_gold_edit())
        except Exception:
            log_error('WM_TIMER', traceback.format_exc())
        return 0
    elif msg == WM_DESTROY:
        log_error('WM_DESTROY', '窗口销毁，正常退出')
        u32.KillTimer(hwnd, 1); stop_evt.set(); u32.PostQuitMessage(0)
        return 0
    return u32.DefWindowProcW(hwnd, msg, wp, lp)

class WNDCLASSW(ctypes.Structure):
    _fields_ = [('style', wt.UINT), ('lpfnWndProc', WNDPROC),
                ('cbClsExtra', ctypes.c_int), ('cbWndExtra', ctypes.c_int),
                ('hInstance', wt.HINSTANCE), ('hIcon', ctypes.c_void_p),
                ('hCursor', ctypes.c_void_p), ('hbrBackground', ctypes.c_void_p),
                ('lpszMenuName', ctypes.c_wchar_p), ('lpszClassName', ctypes.c_wchar_p)]

def main():
    # 单实例保护：已有窗口时置前并退出，避免多个实例叠加加速/互相改内存
    existing = u32.FindWindowW('Shk3TrainerWin', None)
    if existing:
        u32.ShowWindow(existing, 9)      # SW_RESTORE
        u32.SetForegroundWindow(existing)
        log_error('START', '已有实例，置前后退出 PID=%s' % os.getpid())
        return 0
    log_error('START', '修改器启动 PID=%s' % os.getpid())
    comctl32.InitCommonControls()
    winmm.timeBeginPeriod(1)
    threading.Thread(target=booster_loop, daemon=True).start()
    cls = WNDCLASSW()
    cls.style = 0; cls.lpfnWndProc = WNDPROC(wndproc)
    cls.cbClsExtra = cls.cbWndExtra = 0
    cls.hInstance = k32.GetModuleHandleW(None)
    cls.hIcon = None
    cls.hCursor = u32.LoadCursorW(None, ctypes.c_void_p(32512))
    cls.hbrBackground = ctypes.c_void_p(6)
    cls.lpszMenuName = None; cls.lpszClassName = 'Shk3TrainerWin'
    if not u32.RegisterClassW(ctypes.byref(cls)) and k32.GetLastError() != 1410:
        return 1
    hwnd = u32.CreateWindowExW(0, 'Shk3TrainerWin', '侠客英雄传3 内存修改器',
                               0x00C80000, 200, 120, 430, 448,
                               None, None, cls.hInstance, None)
    if not hwnd: return 1
    u32.ShowWindow(hwnd, 5); u32.UpdateWindow(hwnd)
    msg = wt.MSG()
    while True:
        ret = u32.GetMessageW(ctypes.byref(msg), None, 0, 0)
        if ret > 0:
            u32.TranslateMessage(ctypes.byref(msg))
            u32.DispatchMessageW(ctypes.byref(msg))
        elif ret == 0:
            log_error('EXIT', '收到 WM_QUIT，正常退出 PID=%s' % os.getpid())
            break
        else:
            log_error('EXIT', 'GetMessage 返回 %s，异常退出 PID=%s' % (ret, os.getpid()))
            break
    if ST.h: k32.CloseHandle(ST.h)
    winmm.timeEndPeriod(1)
    return 0

if __name__ == '__main__':
    try:
        sys.exit(main())
    except Exception:
        log_error('main', traceback.format_exc())
        raise
