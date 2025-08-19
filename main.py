import sys
import ctypes
from ctypes import wintypes
import win32con
import win32gui
import win32api
import win32process
from pathlib import Path
import tomli

# --- Utilities ---
user32 = ctypes.windll.user32

MONITORINFOF_PRIMARY = 1

class RECT(ctypes.Structure):
    _fields_ = [("left", ctypes.c_long), ("top", ctypes.c_long), ("right", ctypes.c_long), ("bottom", ctypes.c_long)]

class MONITORINFO(ctypes.Structure):
    _fields_ = [("cbSize", ctypes.c_ulong), ("rcMonitor", RECT), ("rcWork", RECT), ("dwFlags", ctypes.c_ulong)]

GetForegroundWindow = user32.GetForegroundWindow
GetWindowRect = user32.GetWindowRect
GetWindowRect.argtypes = [wintypes.HWND, ctypes.POINTER(RECT)]
MonitorFromWindow = user32.MonitorFromWindow
MonitorFromWindow.argtypes = [wintypes.HWND, wintypes.DWORD]
GetMonitorInfoW = user32.GetMonitorInfoW
GetMonitorInfoW.argtypes = [wintypes.HMONITOR, ctypes.POINTER(MONITORINFO)]
EnumDisplayMonitors = user32.EnumDisplayMonitors

MONITOR_DEFAULTTONEAREST = 2

_prev_bounds = {}  # hwnd -> (left, top, right, bottom)

# --- Configuration ---
DEFAULT_CFG = {
    "modifiers": {"ctrl": True, "alt": True, "shift": False, "win": False},
    "grid": {"cols": 3, "rows": 3, "gap": 8},
    "hotkeys": {
        "halves": {"left": "H", "right": "L", "up": "K", "down": "J"},
        "quarters": {"tl": "Y", "tr": "U", "bl": "B", "br": "N"},
        "grid": ["1","2","3","4","5","6","7","8","9"],
        "monitor": {"prev": "LEFT", "next": "RIGHT"},
        "other": {"maximize": "M", "quit": "Q"},
    },
}

GRID_COLS = 3
GRID_ROWS = 3
GAP = 8
MOD = win32con.MOD_CONTROL | win32con.MOD_ALT


def load_config(path: Path) -> dict:
    cfg = DEFAULT_CFG.copy()
    if path.exists():
        try:
            with path.open('rb') as f:
                file_cfg = tomli.load(f)
            # shallow merge
            for k, v in file_cfg.items():
                if isinstance(v, dict) and k in cfg:
                    cfg[k].update(v)
                else:
                    cfg[k] = v
        except Exception:
            pass
    return cfg


def compute_mod(mod_cfg: dict) -> int:
    m = 0
    if mod_cfg.get("ctrl"): m |= win32con.MOD_CONTROL
    if mod_cfg.get("alt"): m |= win32con.MOD_ALT
    if mod_cfg.get("shift"): m |= win32con.MOD_SHIFT
    if mod_cfg.get("win"): m |= win32con.MOD_WIN
    return m or (win32con.MOD_CONTROL | win32con.MOD_ALT)


def get_vk(key: str) -> int:
    key = (key or '').strip()
    upper = key.upper()
    special = {
        "LEFT": win32con.VK_LEFT, "RIGHT": win32con.VK_RIGHT,
        "UP": win32con.VK_UP, "DOWN": win32con.VK_DOWN,
        "ESC": win32con.VK_ESCAPE, "TAB": win32con.VK_TAB,
    }
    if upper in special:
        return special[upper]
    if len(upper) == 1:
        return ord(upper)
    raise ValueError(f"Unknown key: {key}")


def hwnd_rect(hwnd):
    r = RECT()
    if not GetWindowRect(hwnd, ctypes.byref(r)):
        raise ctypes.WinError()
    return r.left, r.top, r.right, r.bottom


def get_monitors():
    mons = []
    def _cb(hMon, hdc, lprc, lparam):
        info = MONITORINFO()
        info.cbSize = ctypes.sizeof(MONITORINFO)
        if GetMonitorInfoW(hMon, ctypes.byref(info)):
            mons.append((hMon, info))
        return 1
    EnumDisplayMonitors(0, 0, ctypes.WINFUNCTYPE(ctypes.c_int, wintypes.HMONITOR, wintypes.HDC, ctypes.POINTER(RECT), ctypes.c_double)(_cb), 0)
    return mons


def work_area_for(hwnd):
    hmon = MonitorFromWindow(hwnd, MONITOR_DEFAULTTONEAREST)
    info = MONITORINFO()
    info.cbSize = ctypes.sizeof(MONITORINFO)
    GetMonitorInfoW(hmon, ctypes.byref(info))
    r = info.rcWork
    # apply global gap
    return r.left + GAP, r.top + GAP, r.right - GAP, r.bottom - GAP


def set_window_pos(hwnd, l, t, r, b):
    w = max(50, r - l)
    h = max(50, b - t)
    win32gui.SetWindowPos(hwnd, None, l, t, w, h, win32con.SWP_NOZORDER | win32con.SWP_NOACTIVATE)


def snap_rect(area, grid_x, grid_y, cell_w, cell_h, span_x=1, span_y=1):
    ax, ay, ar, ab = area
    x = ax + grid_x * cell_w
    y = ay + grid_y * cell_h
    r = x + cell_w * span_x
    b = y + cell_h * span_y
    return x, y, r, b


def snap_half(hwnd, direction):
    ax, ay, ar, ab = work_area_for(hwnd)
    midx = (ax + ar) // 2
    midy = (ay + ab) // 2
    if direction == 'left':
        set_window_pos(hwnd, ax, ay, midx, ab)
    elif direction == 'right':
        set_window_pos(hwnd, midx, ay, ar, ab)
    elif direction == 'top':
        set_window_pos(hwnd, ax, ay, ar, midy)
    elif direction == 'bottom':
        set_window_pos(hwnd, ax, midy, ar, ab)


def snap_quarter(hwnd, corner):
    ax, ay, ar, ab = work_area_for(hwnd)
    midx = (ax + ar) // 2
    midy = (ay + ab) // 2
    if corner == 'tl':
        set_window_pos(hwnd, ax, ay, midx, midy)
    elif corner == 'tr':
        set_window_pos(hwnd, midx, ay, ar, midy)
    elif corner == 'bl':
        set_window_pos(hwnd, ax, midy, midx, ab)
    elif corner == 'br':
        set_window_pos(hwnd, midx, midy, ar, ab)


def snap_grid(hwnd, index, cols=3, rows=3):
    ax, ay, ar, ab = work_area_for(hwnd)
    cell_w = (ar - ax) // cols
    cell_h = (ab - ay) // rows
    i = max(1, min(index, cols * rows)) - 1
    gx = i % cols
    gy = i // cols
    l, t, r, b = snap_rect((ax, ay, ar, ab), gx, gy, cell_w, cell_h)
    set_window_pos(hwnd, l, t, r, b)


def toggle_maximize(hwnd):
    ax, ay, ar, ab = work_area_for(hwnd)
    try:
        prev = _prev_bounds[hwnd]
    except KeyError:
        _prev_bounds[hwnd] = hwnd_rect(hwnd)
        set_window_pos(hwnd, ax, ay, ar, ab)
    else:
        set_window_pos(hwnd, *prev)
        _prev_bounds.pop(hwnd, None)


def move_to_monitor(hwnd, direction):
    mons = get_monitors()
    if not mons:
        return
    # find current monitor by center
    l, t, r, b = hwnd_rect(hwnd)
    cx, cy = (l + r) // 2, (t + b) // 2
    cur_index = 0
    for idx, (_, info) in enumerate(mons):
        wr = info.rcWork
        if wr.left <= cx <= wr.right and wr.top <= cy <= wr.bottom:
            cur_index = idx
            break
    if direction == 'next':
        target = (cur_index + 1) % len(mons)
    else:
        target = (cur_index - 1) % len(mons)
    tw = mons[target][1].rcWork
    # keep size, move to same relative position
    w = r - l
    h = b - t
    # apply gap on target monitor
    nx = max(tw.left + GAP, min(tw.right - GAP - w, tw.left + GAP))
    ny = max(tw.top + GAP, min(tw.bottom - GAP - h, tw.top + GAP))
    set_window_pos(hwnd, nx, ny, nx + w, ny + h)

# --- Hotkeys ---
# Map IDs to actions
_actions = {}


def register_hotkey(id_, vk, mod):
    if not user32.RegisterHotKey(None, id_, mod, vk):
        raise ctypes.WinError()

def setup_hotkeys(cfg):
    global MOD
    MOD = compute_mod(cfg.get("modifiers", {}))
    cols = int(cfg.get("grid", {}).get("cols", GRID_COLS))
    rows = int(cfg.get("grid", {}).get("rows", GRID_ROWS))
    idc = 1
    # halves
    hk_half = cfg["hotkeys"]["halves"]
    register_hotkey(idc, get_vk(hk_half.get('left','H')), MOD); _actions[idc] = lambda: snap_half(GetForegroundWindow(), 'left'); idc += 1
    register_hotkey(idc, get_vk(hk_half.get('right','L')), MOD); _actions[idc] = lambda: snap_half(GetForegroundWindow(), 'right'); idc += 1
    register_hotkey(idc, get_vk(hk_half.get('up','K')), MOD); _actions[idc] = lambda: snap_half(GetForegroundWindow(), 'top'); idc += 1
    register_hotkey(idc, get_vk(hk_half.get('down','J')), MOD); _actions[idc] = lambda: snap_half(GetForegroundWindow(), 'bottom'); idc += 1
    # quarters
    hk_q = cfg["hotkeys"]["quarters"]
    register_hotkey(idc, get_vk(hk_q.get('tl','Y')), MOD); _actions[idc] = lambda: snap_quarter(GetForegroundWindow(), 'tl'); idc += 1
    register_hotkey(idc, get_vk(hk_q.get('tr','U')), MOD); _actions[idc] = lambda: snap_quarter(GetForegroundWindow(), 'tr'); idc += 1
    register_hotkey(idc, get_vk(hk_q.get('bl','B')), MOD); _actions[idc] = lambda: snap_quarter(GetForegroundWindow(), 'bl'); idc += 1
    register_hotkey(idc, get_vk(hk_q.get('br','N')), MOD); _actions[idc] = lambda: snap_quarter(GetForegroundWindow(), 'br'); idc += 1
    # 1..9 grid
    hk_grid = cfg["hotkeys"].get("grid", [])
    for i, k in enumerate(hk_grid):
        try:
            vk = get_vk(k)
        except Exception:
            continue
        register_hotkey(idc, vk, MOD)
        _actions[idc] = (lambda idx=i+1, c=cols, r=rows: lambda: snap_grid(GetForegroundWindow(), idx, c, r))()
        idc += 1
    # monitor left/right
    hk_mon = cfg["hotkeys"]["monitor"]
    register_hotkey(idc, get_vk(hk_mon.get('prev','LEFT')), MOD); _actions[idc] = lambda: move_to_monitor(GetForegroundWindow(), 'prev'); idc += 1
    register_hotkey(idc, get_vk(hk_mon.get('next','RIGHT')), MOD); _actions[idc] = lambda: move_to_monitor(GetForegroundWindow(), 'next'); idc += 1
    # maximize toggle (M)
    register_hotkey(idc, get_vk(cfg["hotkeys"]["other"].get('maximize','M')), MOD); _actions[idc] = lambda: toggle_maximize(GetForegroundWindow()); idc += 1
    # quit (Q)
    register_hotkey(idc, get_vk(cfg["hotkeys"]["other"].get('quit','Q')), MOD); _actions[idc] = lambda: sys.exit(0); idc += 1


def message_loop():
    msg = wintypes.MSG()
    while True:
        b = user32.GetMessageW(ctypes.byref(msg), 0, 0, 0)
        if b == 0:  # WM_QUIT
            break
        if msg.message == win32con.WM_HOTKEY:
            fn = _actions.get(msg.wParam)
            if fn:
                try:
                    fn()
                except Exception:
                    pass
        user32.TranslateMessage(ctypes.byref(msg))
        user32.DispatchMessageW(ctypes.byref(msg))


def main():
    global GRID_COLS, GRID_ROWS, GAP
    cfg = load_config(Path(__file__).with_name('config.toml'))
    GRID_COLS = int(cfg.get('grid',{}).get('cols', GRID_COLS))
    GRID_ROWS = int(cfg.get('grid',{}).get('rows', GRID_ROWS))
    GAP = int(cfg.get('grid',{}).get('gap', GAP))
    print("WinTiler running. Quit hotkey per config (default Ctrl+Alt+Q).")
    setup_hotkeys(cfg)
    try:
        message_loop()
    finally:
        # Unregister all
        for id_ in list(_actions.keys()):
            user32.UnregisterHotKey(None, id_)


if __name__ == '__main__':
    main()
