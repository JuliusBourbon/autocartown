import json
import math
import os
import sys
import time
from mss import MSS

# Izinkan eksekusi langsung (`python autofishing\vision.py calibrate`) menemukan controller.py di root
_ROOT_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if _ROOT_DIR not in sys.path:
    sys.path.insert(0, _ROOT_DIR)

import controller

# =====================================================================
# KONFIGURASI KOORDINAT DEFAULT (Layar 1920x1080, Windowed Maximized)
# =====================================================================
WINDOW_Y_OFFSET = 23

DEFAULT_CONFIG = {
    "shift_center_x": 1660,
    "shift_center_y": 794 + WINDOW_Y_OFFSET,  # 817 pada layar 1080p windowed
    "ring_radius": 150,                        # Tengah cincin (rentang cincin: 140..179)
    "cast_check_x": 1300,                      # Sisi kiri tombol Cast line (bebas teks putih)
    "cast_check_y": 935 + WINDOW_Y_OFFSET,     # 958 (aman untuk Windowed maupun Fullscreen F11)
    "cast_click_x": 1404,                      # Titik tengah klik tombol Cast line
    "cast_click_y": 935 + WINDOW_Y_OFFSET,     # 958
}

CONFIG_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "config.json")

RING_STEPS = 720
RING_HALF_BOX = 190
CAST_BTN_COLOR_REF = (95, 127, 78)
CAST_BTN_TOLERANCE = 20
SHIFT_BTN_CHECK_DY = -74


def load_config() -> dict:
    cfg = dict(DEFAULT_CONFIG)
    if os.path.exists(CONFIG_PATH):
        try:
            with open(CONFIG_PATH, "r", encoding="utf-8") as f:
                saved = json.load(f)
            cfg.update(saved)
        except Exception as exc:
            print(f"[AutoFishing Vision] Gagal membaca config.json ({exc}), memakai default.")
    return cfg


def save_config(cfg: dict) -> None:
    with open(CONFIG_PATH, "w", encoding="utf-8") as f:
        json.dump(cfg, f, indent=2)


# =====================================================================
# ATURAN KLASIFIKASI WARNA RGB
# =====================================================================

def is_shift_button_green(r: int, g: int, b: int) -> bool:
    """Warna hijau medium pada lingkaran tengah tombol 'Shift!' ~(102, 180, 79)."""
    return (65 <= r <= 140) and (145 <= g <= 220) and (45 <= b <= 115) and (g > r + 35)


def is_neon_green(r: int, g: int, b: int) -> bool:
    """Warna zona target hijau neon pada cincin 'Shift!' ~(0, 255, 0)."""
    return (g >= 195) and (r <= 90) and (b <= 90)


def is_needle_orange(r: int, g: int, b: int) -> bool:
    """Warna jarum penunjuk oranye ~(228, 128, 68)."""
    return (r >= 140) and (75 <= g <= 215) and (b <= 105) and (r > b + 45)


def is_cast_button_green(r: int, g: int, b: int) -> bool:
    """
    Deteksi warna hijau tombol 'Cast line' (normal, gradasi, hover gelap/terang, maupun hijau terang).
    Menolak warna biru air laut ~(38, 128, 152), banner abu-abu ~(194, 204, 216), & teks putih.
    """
    return (
        (45 <= r <= 155)
        and (75 <= g <= 225)
        and (35 <= b <= 120)
        and (g > r)
        and (g >= b + 18)
    )


def is_try_again_button_yellow(r: int, g: int, b: int) -> bool:
    """
    Deteksi warna kuning/emas tombol 'Try again' ~(217, 170, 66) saat server/garage sibuk
    (mencakup gradasi atas/bawah serta variasi warna saat di-hover).
    """
    return (
        (150 <= r <= 255)
        and (110 <= g <= 215)
        and (20 <= b <= 115)
        and (r > g + 25)
        and (g > b + 55)
    )


# =====================================================================
# SENSOR UTAMA (RING SCANNER & CAST LINE DETECTOR)
# =====================================================================

class FishingVision:
    def __init__(self, config: dict | None = None):
        self.sct = MSS()
        self.cfg = dict(config) if config is not None else load_config()
        self._active_green_indices: set[int] = set()
        self._rebuild_geometry()

    def _rebuild_geometry(self) -> None:
        cx = int(self.cfg["shift_center_x"])
        cy = int(self.cfg["shift_center_y"])
        radius = int(self.cfg["ring_radius"])

        self.shift_click_pos = (cx, cy)
        self.cast_click_pos = (int(self.cfg["cast_click_x"]), int(self.cfg["cast_click_y"]))

        box_left = cx - RING_HALF_BOX
        box_top = cy - RING_HALF_BOX
        box_size = RING_HALF_BOX * 2
        self.ring_monitor = {
            "left": box_left,
            "top": box_top,
            "width": box_size,
            "height": box_size,
        }
        stride = box_size * 4

        btn_local_x = RING_HALF_BOX
        btn_local_y = RING_HALF_BOX + SHIFT_BTN_CHECK_DY
        self._btn_check_offset = (btn_local_y * stride) + (btn_local_x * 4)

        ring_offsets = []
        band_offsets = []
        for idx in range(RING_STEPS):
            deg = idx * (360.0 / RING_STEPS)
            rad = math.radians(deg - 90.0)
            cos_a = math.cos(rad)
            sin_a = math.sin(rad)

            lx = int(round(RING_HALF_BOX + radius * cos_a))
            ly = int(round(RING_HALF_BOX + radius * sin_a))
            ring_offsets.append((ly * stride) + (lx * 4))

            concentric = []
            for dr in (-5, 0, 5):
                bx = int(round(RING_HALF_BOX + (radius + dr) * cos_a))
                by = int(round(RING_HALF_BOX + (radius + dr) * sin_a))
                concentric.append((by * stride) + (bx * 4))
            band_offsets.append(tuple(concentric))

        self._ring_byte_offsets = tuple(ring_offsets)
        self._band_byte_offsets = tuple(band_offsets)

        ccx = int(self.cfg["cast_check_x"])
        ccy = int(self.cfg["cast_check_y"])
        self.cast_monitor = {"left": ccx - 2, "top": ccy - 2, "width": 5, "height": 5}

    def reset_shift_zone(self) -> None:
        self._active_green_indices.clear()

    def analyze_shift_raw(self, bgra_bytes: bytes) -> dict:
        off_btn = self._btn_check_offset
        btn_r = bgra_bytes[off_btn + 2]
        btn_g = bgra_bytes[off_btn + 1]
        btn_b = bgra_bytes[off_btn]

        if not is_shift_button_green(btn_r, btn_g, btn_b):
            self._active_green_indices.clear()
            return {
                "active": False,
                "trigger": False,
                "zone_changed": False,
                "green_count": 0,
                "needle_deg": None,
            }

        current_green: set[int] = set()
        orange_indices: list[int] = []

        for idx, off in enumerate(self._ring_byte_offsets):
            b = bgra_bytes[off]
            g = bgra_bytes[off + 1]
            r = bgra_bytes[off + 2]
            if is_neon_green(r, g, b):
                current_green.add(idx)
            else:
                for boff in self._band_byte_offsets[idx]:
                    if is_needle_orange(bgra_bytes[boff + 2], bgra_bytes[boff + 1], bgra_bytes[boff]):
                        orange_indices.append(idx)
                        break

        if len(current_green) < 20:
            self._active_green_indices.clear()
            return {
                "active": False,
                "trigger": False,
                "zone_changed": False,
                "green_count": len(current_green),
                "needle_deg": None,
            }

        filled_green = set(current_green)
        for idx in range(RING_STEPS):
            if ((idx - 4) % RING_STEPS in current_green) and ((idx + 4) % RING_STEPS in current_green):
                filled_green.add(idx)

        zone_changed = False
        if not self._active_green_indices:
            self._active_green_indices = filled_green
            zone_changed = True
        else:
            overlap = len(filled_green & self._active_green_indices)
            if overlap < 15:
                self._active_green_indices = filled_green
                zone_changed = True
            else:
                self._active_green_indices |= filled_green

        trigger = any(idx in self._active_green_indices for idx in orange_indices)

        needle_deg = None
        if orange_indices:
            needle_deg = (orange_indices[len(orange_indices) // 2]) * (360.0 / RING_STEPS)

        return {
            "active": True,
            "trigger": trigger,
            "zone_changed": zone_changed,
            "green_count": len(self._active_green_indices),
            "needle_deg": needle_deg,
        }

    def check_shift(self) -> dict:
        img = self.sct.grab(self.ring_monitor)
        return self.analyze_shift_raw(img.raw)

    def analyze_action_button_raw(self, bgra_bytes: bytes) -> tuple[str | None, tuple[int, int, int]]:
        """
        Mengevaluasi area 5x5 tombol bawah-kanan untuk mendeteksi 'cast' (hijau) atau 'try_again' (kuning).
        Returns: (button_type, center_rgb) di mana button_type in ('cast', 'try_again', None).
        """
        green_hits = 0
        yellow_hits = 0
        center_rgb = (0, 0, 0)
        for idx in range(25):
            off = idx * 4
            b = bgra_bytes[off]
            g = bgra_bytes[off + 1]
            r = bgra_bytes[off + 2]
            if idx == 12:
                center_rgb = (r, g, b)
            if is_cast_button_green(r, g, b):
                green_hits += 1
            elif is_try_again_button_yellow(r, g, b):
                yellow_hits += 1

        if green_hits >= 12:
            return "cast", center_rgb
        if yellow_hits >= 12:
            return "try_again", center_rgb
        return None, center_rgb

    def check_action_button(self) -> tuple[str | None, tuple[int, int, int]]:
        img = self.sct.grab(self.cast_monitor)
        return self.analyze_action_button_raw(img.raw)

    def analyze_cast_raw(self, bgra_bytes: bytes) -> tuple[bool, tuple[int, int, int]]:
        btn_type, rgb = self.analyze_action_button_raw(bgra_bytes)
        return btn_type == "cast", rgb

    def check_cast_line(self) -> tuple[bool, tuple[int, int, int]]:
        btn_type, rgb = self.check_action_button()
        return btn_type == "cast", rgb

    def get_pixel_rgb(self, x: int, y: int) -> tuple[int, int, int]:
        img = self.sct.grab({"left": int(x), "top": int(y), "width": 1, "height": 1})
        raw = img.raw
        return raw[2], raw[1], raw[0]


def run_calibration() -> None:
    vis = FishingVision()
    print("=" * 68)
    print("AUTOFISHING CALIBRATION -- Live Inspector & Quick Setup")
    print("=" * 68)
    print(f"  Shift Center   : ({vis.cfg['shift_center_x']}, {vis.cfg['shift_center_y']}) | Radius: {vis.cfg['ring_radius']}")
    print(f"  Cast Check Pos : ({vis.cfg['cast_check_x']}, {vis.cfg['cast_check_y']})")
    print(f"  Cast Click Pos : ({vis.cfg['cast_click_x']}, {vis.cfg['cast_click_y']})")
    print("-" * 68)
    print("  [F6] Simpan posisi kursor sebagai PUSAT tombol 'Shift!'")
    print("  [F7] Simpan posisi kursor sebagai area hijau kiri tombol 'Cast line'")
    print("  [F9] atau [Ctrl+C] Keluar kalibrasi")
    print("=" * 68)

    try:
        while True:
            mx, my = controller.get_cursor_pos()
            m_rgb = vis.get_pixel_rgb(mx, my)

            if controller.is_key_pressed_once(controller.VK_F6):
                vis.cfg["shift_center_x"] = mx
                vis.cfg["shift_center_y"] = my
                save_config(vis.cfg)
                vis._rebuild_geometry()
                print(f"\n[+] Pusat Shift! disimpan ke autofishing/config.json: ({mx}, {my})")

            if controller.is_key_pressed_once(controller.VK_F7):
                vis.cfg["cast_check_x"] = mx
                vis.cfg["cast_check_y"] = my
                vis.cfg["cast_click_x"] = mx + 80
                vis.cfg["cast_click_y"] = my
                save_config(vis.cfg)
                vis._rebuild_geometry()
                print(f"\n[+] Koordinat Cast line disimpan: cek=({mx}, {my}), klik=({mx + 80}, {my})")

            if controller.is_key_pressed_once(controller.VK_F9):
                print("\nKalibrasi ditutup (F9).")
                break

            shift_info = vis.check_shift()
            btn_type, cast_rgb = vis.check_action_button()

            if shift_info["active"]:
                s_state = "TRIGGER!" if shift_info["trigger"] else "DEFAULT "
                n_str = f"{shift_info['needle_deg']:5.1f}deg" if shift_info["needle_deg"] is not None else "  -    "
                shift_str = f"AKTIF [{s_state}] GreenPts:{shift_info['green_count']:2d} Needle:{n_str}"
            else:
                shift_str = "TIDAK AKTIF (Default)"

            if btn_type == "cast":
                cast_str = f"CAST! RGB{cast_rgb}"
            elif btn_type == "try_again":
                cast_str = f"TRY AGAIN! RGB{cast_rgb}"
            else:
                cast_str = f"DEFAULT RGB{cast_rgb}"
            print(f"\r  Mouse:({mx:4d},{my:4d}) RGB{str(m_rgb):<15} | Shift: {shift_str:<42} | Btn: {cast_str:<26}", end="", flush=True)
            time.sleep(0.05)
    except KeyboardInterrupt:
        print("\nKalibrasi selesai.")


if __name__ == "__main__":
    mode = sys.argv[1].lower() if len(sys.argv) > 1 else "calibrate"
    if mode == "calibrate":
        run_calibration()
    else:
        v = FishingVision()
        print("Shift Status :", v.check_shift())
        print("Cast Status  :", v.check_cast_line())
