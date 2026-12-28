import ctypes
import gc
import threading
import tkinter as tk
from tkinter import font as tkfont

# Chroma-key nyaris hitam agar area latar 100% transparan (hanya teks yang melayang di layar)
_KEY_COLOR = "#010203"
_SHADOW_COLOR = "#0A0C10"
_LABEL_COLOR = "#C8D1DC"
_KEY_TEXT_COLOR = "#FFFFFF"
_SEP_COLOR = "#7D8794"

# Konfigurasi gaya & teks shortcut kontekstual untuk setiap state (gaya single-line NVIDIA App)
# Format tiap segmen: (teks, warna, bold)
_MODE_SEGMENTS: dict[str, list[tuple[str, str, bool]]] = {
    "standby": [
        ("autofishing ", _LABEL_COLOR, False),
        ("Ctrl+Alt+F", _KEY_TEXT_COLOR, True),
        ("  |  ", _SEP_COLOR, False),
        ("autorace ", _LABEL_COLOR, False),
        ("Ctrl+Alt+R", _KEY_TEXT_COLOR, True),
        ("  |  ", _SEP_COLOR, False),
        ("autonascar ", _LABEL_COLOR, False),
        ("Ctrl+Alt+N", _KEY_TEXT_COLOR, True),
        ("  |  ", _SEP_COLOR, False),
        ("exitscript ", _LABEL_COLOR, False),
        ("Ctrl+Alt+Q", _KEY_TEXT_COLOR, True),
    ],
    "autofishing": [
        ("● AUTOFISHING", "#4ADE80", True),
        ("  |  ", _SEP_COLOR, False),
        ("pause ", _LABEL_COLOR, False),
        ("F8", _KEY_TEXT_COLOR, True),
        ("  |  ", _SEP_COLOR, False),
        ("stopautofishing ", _LABEL_COLOR, False),
        ("Ctrl+Alt+S", _KEY_TEXT_COLOR, True),
        ("  |  ", _SEP_COLOR, False),
        ("exitscript ", _LABEL_COLOR, False),
        ("Ctrl+Alt+Q", _KEY_TEXT_COLOR, True),
    ],
    "autofishing_paused": [
        ("● PAUSED", "#FACC15", True),
        ("  |  ", _SEP_COLOR, False),
        ("resume ", _LABEL_COLOR, False),
        ("F8", _KEY_TEXT_COLOR, True),
        ("  |  ", _SEP_COLOR, False),
        ("stopautofishing ", _LABEL_COLOR, False),
        ("Ctrl+Alt+S", _KEY_TEXT_COLOR, True),
        ("  |  ", _SEP_COLOR, False),
        ("exitscript ", _LABEL_COLOR, False),
        ("Ctrl+Alt+Q", _KEY_TEXT_COLOR, True),
    ],
    "autorace": [
        ("● AUTORACE", "#FBBF24", True),
        ("  |  ", _SEP_COLOR, False),
        ("stopautorace ", _LABEL_COLOR, False),
        ("Ctrl+Alt+S", _KEY_TEXT_COLOR, True),
        ("  |  ", _SEP_COLOR, False),
        ("exitscript ", _LABEL_COLOR, False),
        ("Ctrl+Alt+Q", _KEY_TEXT_COLOR, True),
    ],
    "autonascar": [
        ("● AUTONASCAR", "#38BDF8", True),
        ("  |  ", _SEP_COLOR, False),
        ("stopautonascar ", _LABEL_COLOR, False),
        ("Ctrl+Alt+S", _KEY_TEXT_COLOR, True),
        ("  |  ", _SEP_COLOR, False),
        ("exitscript ", _LABEL_COLOR, False),
        ("Ctrl+Alt+Q", _KEY_TEXT_COLOR, True),
    ],
}

# Win32 extended window styles untuk overlay click-through & tidak mencuri fokus
_GWL_EXSTYLE = -20
_WS_EX_TRANSPARENT = 0x00000020
_WS_EX_TOOLWINDOW = 0x00000080
_WS_EX_LAYERED = 0x00080000
_WS_EX_NOACTIVATE = 0x08000000
_HWND_TOPMOST = -1
_SWP_NOMOVE = 0x0002
_SWP_NOSIZE = 0x0001
_SWP_NOACTIVATE = 0x0010
_SWP_FRAMECHANGED = 0x0020


def _apply_clickthrough(hwnd: int) -> None:
    user32 = ctypes.windll.user32
    get_style = getattr(user32, "GetWindowLongPtrW", user32.GetWindowLongW)
    set_style = getattr(user32, "SetWindowLongPtrW", user32.SetWindowLongW)
    ex_style = get_style(hwnd, _GWL_EXSTYLE)
    new_style = ex_style | _WS_EX_LAYERED | _WS_EX_TRANSPARENT | _WS_EX_TOOLWINDOW | _WS_EX_NOACTIVATE
    set_style(hwnd, _GWL_EXSTYLE, new_style)
    user32.SetWindowPos(
        hwnd,
        _HWND_TOPMOST,
        0,
        0,
        0,
        0,
        _SWP_NOMOVE | _SWP_NOSIZE | _SWP_NOACTIVATE | _SWP_FRAMECHANGED,
    )


class ShortcutOverlay:
    """
    Text overlay transparan & click-through bergaya NVIDIA App di pojok kanan-atas layar
    (aman dari semua sensor warna mss & UI Roblox). Berjalan di thread daemon tersendiri
    agar tidak menambah latensi pada loop AutoRace / AutoFishing.
    """

    def __init__(self, initial_mode: str = "standby", top_y: int = 30, right_margin: int = 16):
        self._mode = initial_mode
        self._rendered_mode: str | None = None
        self._top_y = top_y
        self._right_margin = right_margin
        self._stop_event = threading.Event()
        self._lock = threading.Lock()
        self._thread = threading.Thread(target=self._run_tk, name="ShortcutOverlay", daemon=True)
        self._thread.start()

    def set_mode(self, mode: str) -> None:
        with self._lock:
            self._mode = mode

    def close(self) -> None:
        self._stop_event.set()
        if self._thread.is_alive():
            self._thread.join(timeout=1.0)

    def _run_tk(self) -> None:
        try:
            root = tk.Tk()
            root.overrideredirect(True)
            root.attributes("-topmost", True)
            root.attributes("-transparentcolor", _KEY_COLOR)
            root.configure(bg=_KEY_COLOR)

            font_reg = tkfont.Font(family="Segoe UI", size=10, weight="normal")
            font_bold = tkfont.Font(family="Segoe UI", size=10, weight="bold")

            canvas = tk.Canvas(root, bg=_KEY_COLOR, highlightthickness=0, bd=0)
            canvas.pack(fill="both", expand=True)

            root.update_idletasks()
            hwnd = ctypes.windll.user32.GetParent(root.winfo_id()) or root.winfo_id()
            _apply_clickthrough(hwnd)

            screen_w = ctypes.windll.user32.GetSystemMetrics(0)
            tick_count = 0

            def render_mode(mode_name: str) -> None:
                segments = _MODE_SEGMENTS.get(mode_name, _MODE_SEGMENTS["standby"])
                canvas.delete("all")

                pad_x = 8
                y_center = 13
                cur_x = pad_x
                for text, color, is_bold in segments:
                    fnt = font_bold if is_bold else font_reg
                    # Bayangan gelap 1px di sekeliling teks agar terbaca tajam di atas latar terang maupun gelap
                    for dx, dy in ((1, 1), (-1, 1), (1, -1), (0, 1)):
                        canvas.create_text(cur_x + dx, y_center + dy, text=text, fill=_SHADOW_COLOR, font=fnt, anchor="w")
                    canvas.create_text(cur_x, y_center, text=text, fill=color, font=fnt, anchor="w")
                    cur_x += fnt.measure(text)

                win_w = cur_x + pad_x
                win_h = 26
                win_x = max(0, screen_w - win_w - self._right_margin)
                root.geometry(f"{win_w}x{win_h}+{win_x}+{self._top_y}")
                canvas.config(width=win_w, height=win_h)

            def poll_update() -> None:
                nonlocal tick_count
                if self._stop_event.is_set():
                    root.quit()
                    return

                with self._lock:
                    target_mode = self._mode

                if target_mode != self._rendered_mode:
                    render_mode(target_mode)
                    self._rendered_mode = target_mode

                tick_count += 1
                if tick_count % 25 == 0:
                    root.attributes("-topmost", True)

                root.after(80, poll_update)

            poll_update()
            root.mainloop()
            # Hancurkan seluruh objek Tk di thread pembuatnya agar bebas error Tcl_AsyncDelete saat exit
            root.destroy()
            del render_mode, poll_update, font_reg, font_bold, canvas, root
            gc.collect()
        except Exception as exc:
            print(f"[Overlay] Gagal menampilkan overlay ({exc}); script tetap berjalan normal.")
