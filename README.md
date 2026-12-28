# 侠客英雄传3 · 江湖导航图 + 内存修改器 / Heroes of Xake 3 · Map Overlay + Memory Trainer

给 DOSBox-X 版《侠客英雄传3》用的 Windows 外挂小工具。一个窗口搞定两件事：**实时江湖导航图** + **内存修改器**。

A Windows companion tool for the DOSBox-X edition of *Heroes of Xake 3* (侠客英雄传3). One window does two jobs: a **real-time world map overlay** and a **memory trainer**.

![preview](docs/preview.png)

| 语言 Language | 跳转 Jump |
| --- | --- |
| 中文 | [→ 中文说明](#中文说明) |
| English | [→ English Guide](#english-guide) |

---

## 中文说明

### 功能

| 模块 | 说明 |
| --- | --- |
| 实时定位 | 自动找到 DOSBox-X 进程，读出当前地图号、格坐标 (hx, hy)，在地图上打红色光点 |
| 江湖导航图 | 左列从下到上 MAP001 / MAP002 / MAP003（大南岭 / 渠中岭 / 翠北岭），右列 MAP104（东海）；底图是从游戏光盘数据重建的真实地形 |
| 地点标注 | 28 个城镇 / 码头 / 门派 / 名山，全部按真实出口坐标落点，自动避让排版；当前所在地点红字高亮 |
| 修改器 | 不遇敌、步步遇敌（与不遇敌互斥）、锁血、锁内力、锁钱（可输入数值）、游戏加速 1.0～3.0 倍滑块、总置顶开关 |
| 状态行 | 连接 PID、当前地图、遇敌步数、队伍 HP、内力、银两 |

### 运行环境

| 项目 | 要求 |
| --- | --- |
| 操作系统 | Windows 10 / 11 x64（大量直接调用 user32 / gdi32） |
| Python | 3.8+，只用标准库（ctypes 直调 Win32 GDI 自绘窗口，无第三方依赖） |
| 游戏 | DOSBox-X 2023.10.06 运行的《侠客英雄传3》简繁双语版，且已进入存档 |
| 显示 | 窗口 1336×924；游戏未运行时显示“未连接”，可正常预览地图 |

### 使用

1. 把本仓库文件复制到游戏根目录（与 `GameData` 同级），或任意目录——脚本按自身所在目录找 `maps_disp/`。
2. 双击 `启动-江湖导航图.bat`（等价于 `pythonw shk3_map.py`）。
3. 先开游戏进存档，窗口自动连接，状态行显示 PID；未连接时显示红色提示。
4. 修改器开关直接点面板上的复选框，**游戏运行中勾选才生效**。

### 文件说明

| 文件 | 作用 |
| --- | --- |
| `shk3_map.py` | 主程序：导航图 + 修改器 |
| `shk3_map_learned.json` | 地点坐标校准缓存（28 处全部为实测 pin，永久锁定） |
| `shk3_map_ui.json` | 运行后生成，记录「总置顶」开关状态 |
| `maps_disp/*.bmp` | 导航图底图（每格 2 像素，由 `_render_map.py` 生成） |
| `_render_map.py` / `_yin.py` / `_iso.py` | 从光盘镜像 `SHK3_1.iso` 的 `SHK3.YIN` 重建地图底图的工具链 |
| `启动-江湖导航图.bat` | 双击启动（优先 pythonw，无窗口控制台） |
| `trainer_error.log` | 运行后生成，出错时才写入 |

### 修改器面板

| 开关 | 写入 | 说明 |
| --- | --- | --- |
| 不遇敌 | `0xa226a`（遇敌步数）= 0 | 每步清零，永不触发战斗 |
| 步步遇敌 | `0xa226a` = 9999 | 与不遇敌互斥，勾一个自动取消另一个 |
| 锁血 | 队伍 `0xa171f + 29*m` = HP 上限 `0xa1731 + 29*m` | 6 个队员逐个锁 |
| 锁内力 | 队伍 `0xa1727 + 29*m` = 内力上限 `0xa1739 + 29*m` | 6 个队员逐个锁 |
| 锁钱 | `0x999b4` = 输入框数值 | 默认 999999，点击输入框直接键入数字，回车确认 |
| 速度 | 后台线程 120Hz 递增 `[0x51775]` | 滑块 1.0～3.0 倍；只改计时计数，不改代码不改 PIT，音乐不变调 |
| 总置顶 | 窗口 `SetWindowPos` | 开关状态存 `shk3_map_ui.json`，下次启动恢复 |

所有线性地址都要加基址 `K`：`K = MemBase + 0x120100`，`MemBase` 由 BIOS 复位向量 `EA5BE000F0` 定位，再经「游戏模式 `0x98258` == 8 + 队伍结构 + 银两/地图合理性」自校准。地址来自 [fullmetal451/shk3-remaster](https://github.com/fullmetal451/shk3-remaster) 对 `SHK3_.EXE` 的逆向文档。

### 导航图数据

- 地图号 `0xa1368`，主角格 `0x98254`(hx) / `0x98240`(hy)，宽高 `0xa184e`(W) / `0xa1850`(H)。
- 底图重建：`SHK3.YIN` 里取出 `MAPxxx.MAP`（图块 + 调色板）和 `MAPxxx.FLG`（每格 8 字节：低 16 位地面图块、高 16 位上层图块），按原版色盘渲染成 8px/格 的 PNG，再 4×4 平均缩成 2px/格 的 BMP。
- 重新生成（需自备正版光盘镜像）：

  ```bat
  set SHK3_ISO=D:\路径\GameData\DOS\SHK3JT\CD1\SHK3_1.iso
  python _render_map.py
  ```

  不带参数默认生成 MAP001 / MAP002 / MAP003 / MAP104；输出到 `maps/*.png`（高清）和 `maps_disp/*.bmp`（导航图底图）。
- 地点校准：`shk3_map_learned.json` 中 `pin` 条目为实测坐标（走到入口处，由玩家报方位后写入），程序启动即加载，不会覆盖。

### 已知限制

- 只支持 Windows（大量直接调用 user32 / gdi32）。
- 只适配 DOSBox-X 模拟器 + 简繁双语版的光盘数据（`SHK3_.EXE` SHA256 `76252b57...`）。
- 游戏没运行时导航图显示未连接状态，修改器开关可点但不会写内存。

### 相关仓库

| 仓库 | 内容 |
| --- | --- |
| [shk3-hd](https://github.com/Crystal1231/shk3-hd) | 配套高清启动包：xBR / 像素风 / CRT 三套 DOSBox-X 配置 |

### 声明

仅供学习研究与个人怀旧使用。《侠客英雄传3》游戏本体、地图素材版权归原权利方所有；`maps_disp/` 里的底图由游戏光盘数据重建而来，请勿用于商业用途。

---

## English Guide

### Features

| Module | Description |
| --- | --- |
| Live position | Finds the DOSBox-X process automatically, reads the current map ID and tile coordinates (hx, hy), and draws a red dot on the map |
| Map overlay | Left column bottom-to-top: MAP001 / MAP002 / MAP003 (大南岭 / 渠中岭 / 翠北岭); right column: MAP104 (East Sea). Backgrounds are real terrain rebuilt from the game's CD data |
| Place labels | 28 towns, docks, sects and mountains, all placed at their real exit coordinates with automatic label de-collision; the current location is highlighted in red |
| Trainer | No encounters, encounter every step (mutually exclusive with no encounters), lock HP, lock MP, lock gold (editable value), 1.0–3.0× speed slider, always-on-top toggle |
| Status lines | Connected PID, current map, encounter step counter, party HP, MP, gold |

### Requirements

| Item | Requirement |
| --- | --- |
| OS | Windows 10 / 11 x64 (calls user32 / gdi32 directly) |
| Python | 3.8+, standard library only (ctypes + Win32 GDI, no third-party packages) |
| Game | *Heroes of Xake 3* simplified/traditional edition running under DOSBox-X 2023.10.06, with a save loaded |
| Display | Window 1336×924; shows "未连接" (not connected) when the game is not running, map preview still works |

### Usage

1. Copy the repo files into the game root (next to `GameData`) or any folder — the script looks for `maps_disp/` relative to itself.
2. Double-click `启动-江湖导航图.bat` (same as `pythonw shk3_map.py`).
3. Start the game and load a save first; the window connects automatically and the status line shows the PID. A red hint appears while disconnected.
4. Toggle trainer options with the checkboxes in the panel; **they only take effect while the game is running**.

### Files

| File | Purpose |
| --- | --- |
| `shk3_map.py` | Main program: map overlay + trainer |
| `shk3_map_learned.json` | Calibration cache (28 entries, all measured pins, permanently locked) |
| `shk3_map_ui.json` | Created at runtime; stores the always-on-top state |
| `maps_disp/*.bmp` | Overlay backgrounds (2 px per tile, generated by `_render_map.py`) |
| `_render_map.py` / `_yin.py` / `_iso.py` | Toolchain that rebuilds map bitmaps from `SHK3.YIN` inside `SHK3_1.iso` |
| `启动-江湖导航图.bat` | Launcher (prefers pythonw, no console window) |
| `trainer_error.log` | Created at runtime; written only on errors |

### Trainer panel

| Toggle | Writes to | Notes |
| --- | --- | --- |
| No encounters | `0xa226a` (encounter step counter) = 0 | Reset every step, battles never trigger |
| Encounter every step | `0xa226a` = 9999 | Mutually exclusive with no encounters |
| Lock HP | Party `0xa171f + 29*m` = max HP `0xa1731 + 29*m` | Applied to all 6 party slots |
| Lock MP | Party `0xa1727 + 29*m` = max MP `0xa1739 + 29*m` | Applied to all 6 party slots |
| Lock gold | `0x999b4` = value in the input box | Default 999999; click the box and type digits, Enter to confirm |
| Speed | Background thread increments `[0x51775]` at 120 Hz | Slider 1.0–3.0×; only the timer tick counter is bumped, no code or PIT patching, music pitch unaffected |
| Always on top | Window `SetWindowPos` | State persisted in `shk3_map_ui.json`, restored on next launch |

All linear addresses are offset by base `K = MemBase + 0x120100`. `MemBase` is located via the BIOS reset vector `EA5BE000F0`, then self-calibrated using "game mode `0x98258` == 8 + party structure + plausible gold/map values". Addresses come from the reverse-engineering docs of [fullmetal451/shk3-remaster](https://github.com/fullmetal451/shk3-remaster) for `SHK3_.EXE`.

### Map data

- Map ID `0xa1368`, hero tile `0x98254` (hx) / `0x98240` (hy), map size `0xa184e` (W) / `0xa1850` (H).
- Rebuild: extract `MAPxxx.MAP` (tiles + palette) and `MAPxxx.FLG` (8 bytes per tile: low 16 bits ground tile, high 16 bits overlay tile) from `SHK3.YIN`, render with the original palette to 8 px/tile PNG, then average 4×4 down to 2 px/tile BMP.
- Regenerate (bring your own legitimate CD image):

  ```bat
  set SHK3_ISO=D:\path\GameData\DOS\SHK3JT\CD1\SHK3_1.iso
  python _render_map.py
  ```

  With no arguments it builds MAP001 / MAP002 / MAP003 / MAP104; output goes to `maps/*.png` (hi-res) and `maps_disp/*.bmp` (overlay backgrounds).
- Calibration: entries marked `pin` in `shk3_map_learned.json` are measured coordinates (player reports the direction at each entrance); they are loaded at startup and never overwritten.

### Known limitations

- Windows only (heavy use of user32 / gdi32).
- Only tested against DOSBox-X and the bilingual edition's CD data (`SHK3_.EXE` SHA256 `76252b57...`).
- With the game closed the overlay shows "not connected"; trainer toggles are clickable but write nothing.

### Related repo

| Repo | Contents |
| --- | --- |
| [shk3-hd](https://github.com/Crystal1231/shk3-hd) | Companion HD launcher pack: xBR / pixel-perfect / CRT DOSBox-X configs |

### License / Disclaimer

For study, research and personal nostalgia only. *Heroes of Xake 3*, its game data and artwork belong to their respective rights holders; the bitmaps in `maps_disp/` are rebuilt from the game's CD data and must not be used commercially.
