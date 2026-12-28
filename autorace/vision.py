import json
import math
import os
import sys
import time
from mss import MSS

# Izinkan eksekusi langsung (`python autorace\vision.py calibrate`) menemukan controller.py di root
_ROOT_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if _ROOT_DIR not in sys.path:
    sys.path.insert(0, _ROOT_DIR)

import controller

# =====================================================================
# KONFIGURASI KOORDINAT & TIMING DEFAULT (1920x1080 Windowed Maximized)
# =====================================================================
WINDOW_Y_OFFSET = 23

DEFAULT_CONFIG = {
    "gauge_center_x": 1658,
    "gauge_center_y": 793 + WINDOW_Y_OFFSET,   # 816
    "ring_radius": 150,                         # Tengah cincin luar (140..179)

    "light_left_x": 1618,                       # Kolom lampu kiri
    "light_right_x": 1696,                      # Kolom lampu kanan
    "yellow_row1_y": 276 + WINDOW_Y_OFFSET,     # 299 (baris lampu kuning ke-1)
    "green_light_y": 502 + WINDOW_Y_OFFSET,     # 525 (baris lampu hijau ke-4)

    # Estimasi latensi klik + render Roblox (ms) setelah kompensasi frame_age.
    # Nilai 23.0 ms + frame_age (5-15 ms) menghasilkan total kompensasi ~28-38 ms ke tengah zona hijau.
    "latency_ms": 23.0,
}

CONFIG_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "config.json")

RING_STEPS = 720
RING_HALF_BOX = 165
BTN_CHECK_DY = -74


def load_config() -> dict:
    cfg = dict(DEFAULT_CONFIG)
    if os.path.exists(CONFIG_PATH):
        try:
            with open(CONFIG_PATH, "r", encoding="utf-8") as f:
                cfg.update(json.load(f))
        except Exception as exc:
            print(f"[AutoRace Vision] Gagal membaca config.json ({exc}), memakai default.")
    return cfg


def save_config(cfg: dict) -> None:
    with open(CONFIG_PATH, "w", encoding="utf-8") as f:
        json.dump(cfg, f, indent=2)


def deg_to_rpm(deg: float) -> float:
    return (deg - 180.0) % 360.0


# =====================================================================
# ATURAN KLASIFIKASI WARNA RGB
# =====================================================================

def is_action_button_green(r: int, g: int, b: int) -> bool:
    return (65 <= r <= 140) and (145 <= g <= 220) and (45 <= b <= 115) and (g > r + 35)


def is_yellow_light_lit(r: int, g: int, b: int) -> bool:
    return (r >= 195) and (g >= 160) and (b <= 75)


def is_green_light_lit(r: int, g: int, b: int) -> bool:
    return (g >= 140) and (g >= r + 40) and (g >= b + 50) and (r <= 155) and (b <= 125)


def is_neon_green(r: int, g: int, b: int) -> bool:
    return (g >= 195) and (r <= 90) and (b <= 90)


def is_needle_orange(r: int, g: int, b: int) -> bool:
    return (r >= 140) and (75 <= g <= 215) and (b <= 105) and (r > b + 45)


# =====================================================================
# SENSOR UTAMA DRAG RACE
# =====================================================================

class RaceVision:
    def __init__(self, config: dict | None = None):
        self.sct = MSS()
        self.cfg = dict(config) if config is not None else load_config()
        self._locked_green_rpm: tuple[float, float] | None = None
        self._rebuild_geometry()

    def _rebuild_geometry(self) -> None:
        cx = int(self.cfg["gauge_center_x"])
        cy = int(self.cfg["gauge_center_y"])
        radius = int(self.cfg["ring_radius"])
        self.latency_ms = float(self.cfg.get("latency_ms", 23.0))
        self.button_pos = (cx, cy)

        lx = int(self.cfg["light_left_x"])
        rx = int(self.cfg["light_right_x"])
        gy = int(self.cfg["green_light_y"])
        min_lx = min(lx, rx)
        span_x = abs(rx - lx) + 1
        self.green_light_monitor = {"left": min_lx, "top": gy, "width": span_x, "height": 1}
        self._green_left_off = (lx - min_lx) * 4
        self._green_right_off = (rx - min_lx) * 4

        y1 = int(self.cfg["yellow_row1_y"])
        top_y = min(y1, gy)
        h_y = abs(gy - y1) + 1
        self.tree_monitor = {"left": min_lx, "top": top_y, "width": span_x, "height": h_y}
        tree_stride = span_x * 4
        self._tree_y1_left_off = ((y1 - top_y) * tree_stride) + ((lx - min_lx) * 4)
        self._tree_y1_right_off = ((y1 - top_y) * tree_stride) + ((rx - min_lx) * 4)
        self._tree_g_left_off = ((gy - top_y) * tree_stride) + ((lx - min_lx) * 4)
        self._tree_g_right_off = ((gy - top_y) * tree_stride) + ((rx - min_lx) * 4)

        box_size = RING_HALF_BOX * 2
        self.ring_monitor = {
            "left": cx - RING_HALF_BOX,
            "top": cy - RING_HALF_BOX,
            "width": box_size,
            "height": box_size,
        }
        stride = box_size * 4
        self._btn_check_offset = ((RING_HALF_BOX + BTN_CHECK_DY) * stride) + (RING_HALF_BOX * 4)

        self._start_text_offsets = tuple(
            (RING_HALF_BOX * stride) + ((RING_HALF_BOX + dx) * 4)
            for dx in (-76, -73, -70, -68)
        )

        ring_offsets = []
        band_offsets = []
        for idx in range(RING_STEPS):
            deg = idx * (360.0 / RING_STEPS)
            rad = math.radians(deg - 90.0)
            cos_a = math.cos(rad)
            sin_a = math.sin(rad)

            px = int(round(RING_HALF_BOX + radius * cos_a))
            py = int(round(RING_HALF_BOX + radius * sin_a))
            ring_offsets.append((py * stride) + (px * 4))

            concentric = []
            for dr in (-5, 0, 5):
                bx = int(round(RING_HALF_BOX + (radius + dr) * cos_a))
                by = int(round(RING_HALF_BOX + (radius + dr) * sin_a))
                concentric.append((by * stride) + (bx * 4))
            band_offsets.append(tuple(concentric))

        self._ring_byte_offsets = tuple(ring_offsets)
        self._band_byte_offsets = tuple(band_offsets)

    def reset_green_lock(self) -> None:
        self._locked_green_rpm = None

    def analyze_green_light_raw(self, bgra: bytes) -> tuple[bool, tuple[int, int, int], tuple[int, int, int]]:
        lo = self._green_left_off
        ro = self._green_right_off
        l_rgb = (bgra[lo + 2], bgra[lo + 1], bgra[lo])
        r_rgb = (bgra[ro + 2], bgra[ro + 1], bgra[ro])
        lit = is_green_light_lit(*l_rgb) and is_green_light_lit(*r_rgb)
        return lit, l_rgb, r_rgb

    def is_green_light_on(self) -> tuple[bool, tuple[int, int, int]]:
        img = self.sct.grab(self.green_light_monitor)
        lit, l_rgb, _ = self.analyze_green_light_raw(img.raw)
        return lit, l_rgb

    def analyze_tree_raw(self, bgra: bytes) -> dict:
        yl = self._tree_y1_left_off
        yr = self._tree_y1_right_off
        gl = self._tree_g_left_off
        gr = self._tree_g_right_off

        y_l_rgb = (bgra[yl + 2], bgra[yl + 1], bgra[yl])
        y_r_rgb = (bgra[yr + 2], bgra[yr + 1], bgra[yr])
        g_l_rgb = (bgra[gl + 2], bgra[gl + 1], bgra[gl])
        g_r_rgb = (bgra[gr + 2], bgra[gr + 1], bgra[gr])

        yellow_on = is_yellow_light_lit(*y_l_rgb) and is_yellow_light_lit(*y_r_rgb)
        green_on = is_green_light_lit(*g_l_rgb) and is_green_light_lit(*g_r_rgb)
        return {
            "yellow_on": yellow_on,
            "green_on": green_on,
            "yellow_rgb": y_l_rgb,
            "green_rgb": g_l_rgb,
        }

    def check_tree_lights(self) -> dict:
        img = self.sct.grab(self.tree_monitor)
        return self.analyze_tree_raw(img.raw)

    def analyze_gauge_raw(self, bgra: bytes) -> dict:
        off_btn = self._btn_check_offset
        btn_r, btn_g, btn_b = bgra[off_btn + 2], bgra[off_btn + 1], bgra[off_btn]
        if not is_action_button_green(btn_r, btn_g, btn_b):
            self._locked_green_rpm = None
            return {
                "active": False,
                "is_start_label": False,
                "trigger": False,
                "needle_deg": None,
                "needle_rpm": None,
                "green_rpm_range": None,
            }

        non_green_left = 0
        for toff in self._start_text_offsets:
            tr, tg, tb = bgra[toff + 2], bgra[toff + 1], bgra[toff]
            if not is_action_button_green(tr, tg, tb):
                non_green_left += 1
        is_start_label = non_green_left >= 2

        green_rpms: list[float] = []
        orange_rpms: list[float] = []
        orange_degs: list[float] = []

        for idx, off in enumerate(self._ring_byte_offsets):
            deg = idx * (360.0 / RING_STEPS)
            b, g, r = bgra[off], bgra[off + 1], bgra[off + 2]
            if is_neon_green(r, g, b):
                green_rpms.append(deg_to_rpm(deg))
            else:
                for boff in self._band_byte_offsets[idx]:
                    if is_needle_orange(bgra[boff + 2], bgra[boff + 1], bgra[boff]):
                        orange_rpms.append(deg_to_rpm(deg))
                        orange_degs.append(deg)
                        break

        needle_rpm = None
        needle_deg = None
        if orange_rpms:
            mid = len(orange_rpms) // 2
            needle_rpm = orange_rpms[mid]
            needle_deg = orange_degs[mid]

        if len(green_rpms) >= 5:
            cur_min = min(green_rpms)
            cur_max = max(green_rpms)
            if (cur_max - cur_min) <= 25.0:
                needle_overlapping = (
                    needle_rpm is not None
                    and (cur_min - 3.5) <= needle_rpm <= (cur_max + 3.5)
                )
                if not needle_overlapping or self._locked_green_rpm is None:
                    self._locked_green_rpm = (cur_min, cur_max)

        trigger = False
        if self._locked_green_rpm is not None and needle_rpm is not None:
            g_min, g_max = self._locked_green_rpm
            if g_min <= needle_rpm <= (g_max + 1.0):
                trigger = True

        return {
            "active": True,
            "is_start_label": is_start_label,
            "trigger": trigger,
            "needle_deg": needle_deg,
            "needle_rpm": needle_rpm,
            "green_rpm_range": self._locked_green_rpm,
        }

    def check_gauge(self) -> dict:
        img = self.sct.grab(self.ring_monitor)
        return self.analyze_gauge_raw(img.raw)

    def get_pixel_rgb(self, x: int, y: int) -> tuple[int, int, int]:
        img = self.sct.grab({"left": int(x), "top": int(y), "width": 1, "height": 1})
        raw = img.raw
        return raw[2], raw[1], raw[0]


def run_calibration() -> None:
    vis = RaceVision()
    print("=" * 72)
    print("AUTORACE CALIBRATION -- Live Inspector & Quick Setup")
    print("=" * 72)
    print(f"  Tombol Start/GO! : ({vis.cfg['gauge_center_x']}, {vis.cfg['gauge_center_y']}) | Radius: {vis.cfg['ring_radius']}")
    print(f"  Lampu Hijau Kiri : ({vis.cfg['light_left_x']}, {vis.cfg['green_light_y']})")
    print(f"  Lampu Hijau Kanan: ({vis.cfg['light_right_x']}, {vis.cfg['green_light_y']})")
    print(f"  Kompensasi Waktu : {vis.latency_ms} ms")
    print("-" * 72)
    print("  [F6] Simpan posisi kursor sebagai PUSAT tombol 'Start / GO!'")
    print("  [F7] Simpan posisi kursor sebagai titik tengah LAMPU HIJAU KIRI")
    print("  [F9] atau [Ctrl+C] Keluar")
    print("=" * 72)

    try:
        while True:
            mx, my = controller.get_cursor_pos()
            m_rgb = vis.get_pixel_rgb(mx, my)

            if controller.is_key_pressed_once(controller.VK_F6):
                vis.cfg["gauge_center_x"] = mx
                vis.cfg["gauge_center_y"] = my
                save_config(vis.cfg)
                vis._rebuild_geometry()
                print(f"\n[+] Pusat Start/GO! disimpan ke autorace/config.json: ({mx}, {my})")

            if controller.is_key_pressed_once(controller.VK_F7):
                vis.cfg["light_left_x"] = mx
                vis.cfg["light_right_x"] = mx + 78
                vis.cfg["green_light_y"] = my
                vis.cfg["yellow_row1_y"] = my - 226
                save_config(vis.cfg)
                vis._rebuild_geometry()
                print(f"\n[+] Lampu Hijau Kiri disimpan: ({mx}, {my}), Kanan: ({mx + 78}, {my})")

            if controller.should_stop_module():
                print("\nKalibrasi ditutup.")
                break

            tree = vis.check_tree_lights()
            gauge = vis.check_gauge()

            t_str = f"Y1:{'ON ' if tree['yellow_on'] else 'off'} G:{'GO!!' if tree['green_on'] else 'off '} RGB{tree['green_rgb']}"
            if gauge["active"]:
                lbl = "START" if gauge["is_start_label"] else "GO!  "
                st = "TRIGGER" if gauge["trigger"] else "DEFAULT"
                nr = f"{gauge['needle_rpm']:5.1f}" if gauge["needle_rpm"] is not None else "  -  "
                g_str = f"{lbl}[{st}] RPM:{nr} Zone:{gauge['green_rpm_range']}"
            else:
                g_str = "TIDAK AKTIF"

            print(f"\r  Mouse:({mx:4d},{my:4d}) RGB{str(m_rgb):<14} | Tree: {t_str:<32} | {g_str:<36}", end="", flush=True)
            time.sleep(0.04)
    except KeyboardInterrupt:
        print("\nKalibrasi selesai.")


if __name__ == "__main__":
    mode = sys.argv[1].lower() if len(sys.argv) > 1 else "calibrate"
    if mode == "calibrate":
        run_calibration()
    else:
        v = RaceVision()
        print("Tree Lights :", v.check_tree_lights())
        print("Gauge Status:", v.check_gauge())
