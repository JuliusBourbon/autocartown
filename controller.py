import contextlib
import ctypes
import time

# Aktifkan DPI Awareness agar koordinat Win32 1:1 dengan pixel fisik mss
try:
    ctypes.windll.shcore.SetProcessDpiAwareness(2)
except Exception:
    try:
        ctypes.windll.user32.SetProcessDPIAware()
    except Exception:
        pass

_user32 = ctypes.windll.user32
_winmm = ctypes.windll.winmm

MOUSEEVENTF_MOVE = 0x0001
MOUSEEVENTF_LEFTDOWN = 0x0002
MOUSEEVENTF_LEFTUP = 0x0004

# Virtual Key Codes Windows
VK_CONTROL = 0x11
VK_ALT = 0x12
VK_SPACE = 0x20
VK_F = 0x46
VK_N = 0x4E
VK_Q = 0x51
VK_R = 0x52
VK_S = 0x53
VK_F6 = 0x75
VK_F7 = 0x76
VK_F8 = 0x77  # Pause / Resume saat Auto Fishing aktif
VK_F9 = 0x78  # Alternatif cepat untuk menghentikan modul aktif

KEYEVENTF_KEYUP = 0x0002
_SPACE_SCAN = _user32.MapVirtualKeyW(VK_SPACE, 0) or 0x39

# Shortcut Global AutoCarTown
START_FISHING_COMBO = (VK_CONTROL, VK_ALT, VK_F)  # Ctrl + Alt + F -> Mulai loop Auto Fishing
START_RACE_COMBO = (VK_CONTROL, VK_ALT, VK_R)     # Ctrl + Alt + R -> Jalankan 1x Auto Race
START_NASCAR_COMBO = (VK_CONTROL, VK_ALT, VK_N)   # Ctrl + Alt + N -> Jalankan Auto NASCAR
STOP_MODULE_COMBO = (VK_CONTROL, VK_ALT, VK_S)    # Ctrl + Alt + S -> Hentikan modul aktif (kembali Standby)
EXIT_SCRIPT_COMBO = (VK_CONTROL, VK_ALT, VK_Q)    # Ctrl + Alt + Q -> Keluar dari main.py sepenuhnya

FAILSAFE_CORNER_PX = 3


class _POINT(ctypes.Structure):
    _fields_ = [("x", ctypes.c_long), ("y", ctypes.c_long)]


_prev_key_state: dict[int, bool] = {}
_prev_combo_state: dict[tuple[int, ...], bool] = {}


@contextlib.contextmanager
def high_precision_timer():
    """
    Memaksa resolusi scheduler Windows menjadi 1 ms (default Windows adalah 15.6 ms)
    agar reaksi lampu hijau dan klik jarum presisi hingga milidetik.
    """
    _winmm.timeBeginPeriod(1)
    try:
        yield
    finally:
        _winmm.timeEndPeriod(1)


def get_cursor_pos() -> tuple[int, int]:
    """Membaca koordinat kursor mouse saat ini (pixel fisik layar)."""
    pt = _POINT()
    _user32.GetCursorPos(ctypes.byref(pt))
    return int(pt.x), int(pt.y)


def is_failsafe_triggered() -> bool:
    """True jika kursor didorong ke pojok kiri-atas layar (0, 0)."""
    x, y = get_cursor_pos()
    return x <= FAILSAFE_CORNER_PX and y <= FAILSAFE_CORNER_PX


def is_key_down(vk_code: int) -> bool:
    return (_user32.GetAsyncKeyState(vk_code) & 0x8000) != 0


def is_key_pressed_once(vk_code: int) -> bool:
    """Deteksi penekanan tombol sekali (rising-edge) agar tidak berulang saat ditahan."""
    down = is_key_down(vk_code)
    was_down = _prev_key_state.get(vk_code, False)
    _prev_key_state[vk_code] = down
    return down and not was_down


def is_combo_down(vk_codes: tuple[int, ...]) -> bool:
    return all(is_key_down(k) for k in vk_codes)


def is_combo_pressed_once(vk_codes: tuple[int, ...]) -> bool:
    """Deteksi kombinasi tombol sekali tekan (rising-edge) agar tidak terpicu ganda saat ditahan."""
    down = is_combo_down(vk_codes)
    was_down = _prev_combo_state.get(vk_codes, False)
    _prev_combo_state[vk_codes] = down
    return down and not was_down


def wait_keys_released(vk_codes: tuple[int, ...], timeout_sec: float = 0.4) -> None:
    """Tunggu modifier (Ctrl/Alt) dilepas user sebelum klik agar Roblox tidak menerima Ctrl/Alt+Click."""
    deadline = time.perf_counter() + timeout_sec
    while time.perf_counter() < deadline:
        if not any(is_key_down(k) for k in vk_codes):
            return
        time.sleep(0.01)


def should_stop_module() -> bool:
    """
    True jika user ingin menghentikan modul yang sedang berjalan dan kembali ke Standby
    (Ctrl+Alt+S, F9, pojok kiri-atas layar), ATAU jika user menekan Ctrl+Alt+Q untuk keluar script.
    """
    return (
        is_combo_pressed_once(STOP_MODULE_COMBO)
        or is_key_pressed_once(VK_F9)
        or is_combo_down(EXIT_SCRIPT_COMBO)
        or is_failsafe_triggered()
    )


def hover_at(x: int, y: int, force_jiggle: bool = False) -> None:
    """Memarkir kursor di atas tombol target disertai micro-move 1px agar UI Roblox mengenali hover."""
    cx, cy = get_cursor_pos()
    if force_jiggle or abs(cx - x) > 4 or abs(cy - y) > 4:
        _user32.SetCursorPos(int(x), int(y))
        _user32.mouse_event(MOUSEEVENTF_MOVE, 1, 0, 0, 0)
        _user32.mouse_event(MOUSEEVENTF_MOVE, -1, 0, 0, 0)


def left_click(x: int, y: int, hold_sec: float = 0.015) -> None:
    """Klik kiri cepat untuk tombol QTE yang kursornya sudah di-prehover (Shift! di autofishing)."""
    _user32.SetCursorPos(int(x), int(y))
    _user32.mouse_event(MOUSEEVENTF_MOVE, 1, 0, 0, 0)
    _user32.mouse_event(MOUSEEVENTF_LEFTDOWN, 0, 0, 0, 0)
    if hold_sec > 0:
        time.sleep(hold_sec)
    _user32.mouse_event(MOUSEEVENTF_LEFTUP, 0, 0, 0, 0)


def instant_click(x: int, y: int, hold_sec: float = 0.004) -> None:
    """Klik kiri super cepat (4 ms) untuk GO! di autorace agar Activated pada LEFTUP tidak tertunda."""
    left_click(x, y, hold_sec=hold_sec)


def space_down() -> None:
    """Menekan & menahan tombol SPACE (disertai hardware scan code 0x39 untuk Roblox)."""
    _user32.keybd_event(VK_SPACE, _SPACE_SCAN, 0, 0)


def space_up() -> None:
    """Melepas tombol SPACE."""
    _user32.keybd_event(VK_SPACE, _SPACE_SCAN, KEYEVENTF_KEYUP, 0)


def tap_space(hold_sec: float = 0.022) -> None:
    """Mengetuk tombol SPACE sekali dengan presisi untuk Short Note NASCAR."""
    space_down()
    if hold_sec > 0:
        time.sleep(hold_sec)
    space_up()


def mouse_down(x: int, y: int) -> None:
    """Menekan & menahan klik kiri mouse (opsi alternatif input NASCAR)."""
    _user32.SetCursorPos(int(x), int(y))
    _user32.mouse_event(MOUSEEVENTF_MOVE, 1, 0, 0, 0)
    _user32.mouse_event(MOUSEEVENTF_LEFTDOWN, 0, 0, 0, 0)


def mouse_up() -> None:
    """Melepas klik kiri mouse."""
    _user32.mouse_event(MOUSEEVENTF_LEFTUP, 0, 0, 0, 0)


def ui_click(x: int, y: int) -> None:
    """
    Klik kiri tombol UI statis Roblox ('Cast line' / 'Start').
    Melakukan pendekatan bertahap + RawInput move + hover ~55 ms agar GuiButton
    Roblox masuk ke state Hover -> Press -> Activated secara pasti.
    """
    tx, ty = int(x), int(y)
    sx, sy = get_cursor_pos()

    steps = 5
    approach_x = tx - 4
    for i in range(1, steps + 1):
        ix = int(sx + (approach_x - sx) * (i / steps))
        iy = int(sy + (ty - sy) * (i / steps))
        _user32.SetCursorPos(ix, iy)
        time.sleep(0.008)

    for _ in range(4):
        _user32.mouse_event(MOUSEEVENTF_MOVE, 1, 0, 0, 0)
        time.sleep(0.004)
    _user32.SetCursorPos(tx, ty)
    _user32.mouse_event(MOUSEEVENTF_MOVE, 0, 1, 0, 0)
    _user32.mouse_event(MOUSEEVENTF_MOVE, 0, -1, 0, 0)

    time.sleep(0.055)
    _user32.mouse_event(MOUSEEVENTF_LEFTDOWN, 0, 0, 0, 0)
    time.sleep(0.045)
    _user32.mouse_event(MOUSEEVENTF_LEFTUP, 0, 0, 0, 0)
