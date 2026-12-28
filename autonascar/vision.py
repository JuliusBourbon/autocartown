import json
import os
import sys
import time
from mss import MSS

# Izinkan eksekusi langsung (`python autonascar\vision.py calibrate`) menemukan controller.py di root
_ROOT_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if _ROOT_DIR not in sys.path:
    sys.path.insert(0, _ROOT_DIR)

import controller

# =====================================================================
# KONFIGURASI KOORDINAT & TIMING DEFAULT (1920x1080 Physical Pixels)
# =====================================================================
# Diukur langsung dari screenshot penuh 1920x1080 & video 80 FPS nascar.mp4:
# - Lingkaran putih target berpusat di (959, 860), diameter ~48 px (x: 935..983).
# - Short Note (titik hijau): diameter ~32 px, bergerak kanan -> kiri (~295 px/detik).
# - Long Note (bar hijau): panjang >= 150 px; berubah menjadi biru langit saat SPACE ditahan!
# - Tombol hijau SPACE berpusat di (960, 955), titik cek hijau polos di (960, 916).
DEFAULT_CONFIG = {
    "target_x": 959,            # Pusat horizontal lingkaran putih target
    "target_y": 860,            # Pusat vertikal lingkaran putih & jalur note
    "space_btn_x": 960,         # Koordinat X tombol hijau SPACE
    "space_btn_y": 955,         # Koordinat Y pusat klik tombol SPACE (jika input_mode = "mouse")
    "space_check_y": 916,       # Titik cek warna hijau di bagian atas tombol SPACE (bebas teks)
    "track_bg_x": 750,          # Titik cek background abu-abu gelap track (bebas note)
    "track_bg_y": 820,

    # Mode input: "space" (rekomendasi: tanpa menggerakkan kursor mouse) atau "mouse"
    "input_mode": "space",

    # Penyesuaian presisi posisi trigger relatif terhadap target_x (dalam pixel; ~3 px = ~10 ms):
    # - short_offset_x  : ketuk Short Note saat titik tengahnya mencapai target_x + offset (+4 px kompensasi latensi)
    # - press_offset_x  : mulai tahan Long Note saat ujung kirinya mencapai target_x + offset (-13 px = bar memenuhi lingkaran putih)
    # - release_offset_x: lepas Long Note saat ujung kanannya mencapai target_x + offset (+15 px = dot ekor di tengah / ujung hampir keluar)
    "short_offset_x": 4,
    "press_offset_x": -13,
    "release_offset_x": 15,
}

CONFIG_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "config.json")

SCAN_LEFT_DX = -44     # Mulai scan dari x = 915 (44 px di kiri pusat lingkaran putih)
SCAN_RIGHT_DX = 165    # Sampai x = 1124 (165 px di kanan pusat lingkaran putih, lebar total 210 px)
SCAN_DY = 10           # Gabungkan 3 baris (y-10, y ekuator, y+10): ujung bulat presisi penuh & bebas celah titik putih
LONG_NOTE_MIN_WIDTH = 62  # Short Note ~32 px, Long Note >= 150 px -> batas pembeda aman 62 px


def load_config() -> dict:
    cfg = dict(DEFAULT_CONFIG)
    if os.path.exists(CONFIG_PATH):
        try:
            with open(CONFIG_PATH, "r", encoding="utf-8") as f:
                cfg.update(json.load(f))
        except Exception as exc:
            print(f"[AutoNascar Vision] Gagal membaca config.json ({exc}), memakai default.")
    return cfg


def save_config(cfg: dict) -> None:
    with open(CONFIG_PATH, "w", encoding="utf-8") as f:
        json.dump(cfg, f, indent=2)


# =====================================================================
# KLASIFIKASI WARNA RGB
# =====================================================================

def is_incoming_green(r: int, g: int, b: int) -> bool:
    """Warna hijau cerah note (Short maupun Long) yang datang dari kanan ~(97, 175, 74)."""
    return (g >= 135) and (g >= r + 35) and (g >= b + 40) and (r <= 145)


def is_held_blue(r: int, g: int, b: int) -> bool:
    """
    Warna biru langit Long Note saat sedang aktif ditahan ~(108, 180, 248).
    Syarat b >= g + 30 membedakan bodi bar biru dari garis tepi lingkaran cyan ~(145, 250, 255).
    """
    return (b >= 185) and (g >= 135) and (b >= r + 55) and (b >= g + 30)


def is_space_button_green(r: int, g: int, b: int) -> bool:
    """Warna hijau tombol SPACE (baik normal ~(96, 174, 75) maupun menyala saat ditahan ~(124, 212, 92))."""
    return (g >= 145) and (g >= r + 40) and (g >= b + 55) and (55 <= r <= 155)


def is_track_charcoal(r: int, g: int, b: int) -> bool:
    """Warna abu-abu gelap papan track atas ~(60, 58, 60); berubah jadi abu terang ~(203, 212, 217) saat hasil balapan muncul."""
    return (42 <= r <= 90) and (42 <= g <= 90) and (42 <= b <= 90) and (abs(r - b) <= 18)


# =====================================================================
# SENSOR JALUR NOTE NASCAR
# =====================================================================

class NascarVision:
    def __init__(self, config: dict | None = None):
        self.sct = MSS()
        self.cfg = dict(config) if config is not None else load_config()
        self._rebuild_geometry()

    def _rebuild_geometry(self) -> None:
        self.target_x = int(self.cfg["target_x"])
        self.target_y = int(self.cfg["target_y"])
        self.input_mode = str(self.cfg.get("input_mode", "space")).lower()
        self.space_click_pos = (int(self.cfg["space_btn_x"]), int(self.cfg["space_btn_y"]))

        self.short_tap_x = self.target_x + int(self.cfg.get("short_offset_x", 4))
        self.long_press_x = self.target_x + int(self.cfg.get("press_offset_x", -13))
        self.long_release_x = self.target_x + int(self.cfg.get("release_offset_x", 15))

        self.scan_left = self.target_x + SCAN_LEFT_DX
        self.scan_width = SCAN_RIGHT_DX - SCAN_LEFT_DX + 1
        self.scan_height = (SCAN_DY * 2) + 1
        self.track_monitor = {
            "left": self.scan_left,
            "top": self.target_y - SCAN_DY,
            "width": self.scan_width,
            "height": self.scan_height,
        }
        self._row_top_off = 0
        self._row_mid_off = SCAN_DY * self.scan_width * 4
        self._row_bot_off = (self.scan_height - 1) * self.scan_width * 4

        # Posisi X garis tepi kiri & kanan lingkaran target (radius ~24 px di ekuator)
        self._rim_ranges = (
            (self.target_x - 27, self.target_x - 17),
            (self.target_x + 17, self.target_x + 27),
        )

        self._space_check_mon = {
            "left": int(self.cfg["space_btn_x"]),
            "top": int(self.cfg["space_check_y"]),
            "width": 1,
            "height": 1,
        }
        self._track_bg_mon = {
            "left": int(self.cfg["track_bg_x"]),
            "top": int(self.cfg["track_bg_y"]),
            "width": 1,
            "height": 1,
        }

    def _in_rim_band(self, abs_x: int) -> bool:
        for r_min, r_max in self._rim_ranges:
            if r_min <= abs_x <= r_max:
                return True
        return False

    def _extract_segments(self, mask: list[bool]) -> list[tuple[int, int]]:
        """
        Mengubah mask boolean horizontal menjadi daftar segmen [(left_x, right_x), ...].
        Menjembatani celah garis lingkaran putih/cyan (~7 px) secara mulus tanpa menggabungkan
        dua note berbeda yang berdekatan di luar garis lingkaran.
        """
        n = len(mask)
        bridged = list(mask)

        # Jembatani celah sempit (<= 2 px) atau celah garis tepi lingkaran target (<= 9 px pada area rim)
        idx = 0
        while idx < n:
            if bridged[idx]:
                idx += 1
                continue
            gap_start = idx
            while idx < n and not bridged[idx]:
                idx += 1
            gap_end = idx - 1
            gap_len = gap_end - gap_start + 1
            if gap_start > 0 and idx < n:
                overlaps_rim = any(self._in_rim_band(self.scan_left + g) for g in range(gap_start, gap_end + 1))
                max_allowed = 9 if overlaps_rim else 2
                if gap_len <= max_allowed:
                    for g in range(gap_start, gap_end + 1):
                        bridged[g] = True

        segments: list[tuple[int, int]] = []
        in_seg = False
        seg_start = 0
        for i, val in enumerate(bridged):
            if val and not in_seg:
                seg_start = i
                in_seg = True
            elif not val and in_seg:
                if (i - seg_start) >= 6:
                    segments.append((self.scan_left + seg_start, self.scan_left + i - 1))
                in_seg = False
        if in_seg and (n - seg_start) >= 6:
            segments.append((self.scan_left + seg_start, self.scan_left + n - 1))
        return segments

    def analyze_track_raw(self, bgra: bytes) -> dict:
        """
        Memindai pita horizontal track dan mengembalikan daftar segmen:
          - green_segments: [(left_x, right_x), ...] untuk note hijau yang baru datang
          - held_segments : [(left_x, right_x), ...] untuk Long Note biru yang sedang ditahan
        """
        w = self.scan_width
        top_base = self._row_top_off
        mid_base = self._row_mid_off
        bot_base = self._row_bot_off

        green_mask = [False] * w
        blue_mask = [False] * w

        for i in range(w):
            i4 = i * 4
            o1 = top_base + i4
            om = mid_base + i4
            o2 = bot_base + i4

            r1, g1, b1 = bgra[o1 + 2], bgra[o1 + 1], bgra[o1]
            rm, gm, bm = bgra[om + 2], bgra[om + 1], bgra[om]
            r2, g2, b2 = bgra[o2 + 2], bgra[o2 + 1], bgra[o2]

            if is_incoming_green(rm, gm, bm) or is_incoming_green(r1, g1, b1) or is_incoming_green(r2, g2, b2):
                green_mask[i] = True
            if is_held_blue(rm, gm, bm) or is_held_blue(r1, g1, b1) or is_held_blue(r2, g2, b2):
                blue_mask[i] = True

        return {
            "green_segments": self._extract_segments(green_mask),
            "held_segments": self._extract_segments(blue_mask),
        }

    def scan_track(self) -> dict:
        img = self.sct.grab(self.track_monitor)
        return self.analyze_track_raw(img.raw)

    def is_race_ui_active(self) -> bool:
        """True selama tombol hijau SPACE dan papan track gelap masih tampil di layar."""
        s_raw = self.sct.grab(self._space_check_mon).raw
        t_raw = self.sct.grab(self._track_bg_mon).raw
        space_ok = is_space_button_green(s_raw[2], s_raw[1], s_raw[0])
        track_ok = is_track_charcoal(t_raw[2], t_raw[1], t_raw[0])
        return space_ok and track_ok

    def get_pixel_rgb(self, x: int, y: int) -> tuple[int, int, int]:
        raw = self.sct.grab({"left": int(x), "top": int(y), "width": 1, "height": 1}).raw
        return raw[2], raw[1], raw[0]


# =====================================================================
# CLI MODE KALIBRASI (`python autonascar\vision.py calibrate`)
# =====================================================================

def run_calibration() -> None:
    vis = NascarVision()
    print("=" * 74)
    print("AUTONASCAR CALIBRATION -- Live Track & Note Inspector")
    print("=" * 74)
    print(f"  Target Circle Center : ({vis.target_x}, {vis.target_y})")
    print(f"  SPACE Button         : {vis.space_click_pos} (Check Y: {vis.cfg['space_check_y']})")
    print(f"  Input Mode           : {vis.input_mode.upper()}")
    print(f"  Trigger X            : ShortTap<={vis.short_tap_x} | LongPress<={vis.long_press_x} | LongRelease<={vis.long_release_x}")
    print("-" * 74)
    print("  [F6] Simpan posisi kursor saat ini sebagai TENGAH LINGKARAN PUTIH TARGET")
    print("  [F7] Simpan posisi kursor saat ini sebagai bagian atas hijau tombol SPACE")
    print("  [F9] atau [Ctrl+C] Keluar")
    print("=" * 74)

    try:
        while True:
            mx, my = controller.get_cursor_pos()
            m_rgb = vis.get_pixel_rgb(mx, my)

            if controller.is_key_pressed_once(controller.VK_F6):
                vis.cfg["target_x"] = mx
                vis.cfg["target_y"] = my
                vis.cfg["track_bg_y"] = my - 40
                save_config(vis.cfg)
                vis._rebuild_geometry()
                print(f"\n[+] Pusat lingkaran putih disimpan ke autonascar/config.json: ({mx}, {my})")

            if controller.is_key_pressed_once(controller.VK_F7):
                vis.cfg["space_btn_x"] = mx
                vis.cfg["space_check_y"] = my
                vis.cfg["space_btn_y"] = my + 39
                save_config(vis.cfg)
                vis._rebuild_geometry()
                print(f"\n[+] Titik tombol SPACE disimpan: ({mx}, {my})")

            if controller.should_stop_module():
                print("\nKalibrasi ditutup.")
                break

            active = vis.is_race_ui_active()
            scan = vis.scan_track()
            ui_str = "RACE AKTIF" if active else "TIDAK AKTIF"
            print(
                f"\r  Mouse:({mx:4d},{my:4d}) RGB{str(m_rgb):<14} | [{ui_str:<11}] "
                f"Green:{str(scan['green_segments']):<22} HeldBlue:{str(scan['held_segments']):<18}",
                end="",
                flush=True,
            )
            time.sleep(0.04)
    except KeyboardInterrupt:
        print("\nKalibrasi selesai.")


if __name__ == "__main__":
    mode = sys.argv[1].lower() if len(sys.argv) > 1 else "calibrate"
    if mode == "calibrate":
        run_calibration()
    else:
        v = NascarVision()
        print("Race UI Active :", v.is_race_ui_active())
        print("Track Scan     :", v.scan_track())
