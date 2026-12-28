"""Self-check terpadu untuk AutoCarTown (AutoFishing + AutoRace + Shortcut Global)."""
import math
import controller
from autofishing.vision import FishingVision, RING_HALF_BOX as FISH_HALF
from autorace.vision import RaceVision, RING_HALF_BOX as RACE_HALF
from autorace.runner import _estimate_angular_speed
from autonascar.vision import NascarVision, LONG_NOTE_MIN_WIDTH


def _make_ring(half_box: int, green_start: float, green_span: float, needle_deg: float | None) -> bytes:
    size = half_box * 2
    buf = bytearray([152, 128, 38, 255] * (size * size))
    cx = cy = half_box
    for y in range(size):
        dy = y - cy
        for x in range(size):
            dx = x - cx
            dist = math.hypot(dx, dy)
            off = (y * size + x) * 4
            if dist <= 125:
                buf[off], buf[off + 1], buf[off + 2] = 79, 180, 102
            elif 140 <= dist <= 178:
                deg = (math.degrees(math.atan2(dy, dx)) + 90.0) % 360.0
                in_green = ((deg - green_start) % 360.0) <= green_span
                if needle_deg is not None and abs(((deg - needle_deg + 180.0) % 360.0) - 180.0) <= 0.9:
                    buf[off], buf[off + 1], buf[off + 2] = 56, 128, 240
                elif in_green:
                    buf[off], buf[off + 1], buf[off + 2] = 0, 255, 0
                else:
                    buf[off], buf[off + 1], buf[off + 2] = 60, 60, 60
    return bytes(buf)


def run_tests() -> None:
    # 1. Verifikasi AutoFishing (Shift! Default vs Trigger + Cast line)
    fvis = FishingVision()
    r_def = fvis.analyze_shift_raw(_make_ring(FISH_HALF, 20.0, 32.0, 258.0))
    r_trg = fvis.analyze_shift_raw(_make_ring(FISH_HALF, 20.0, 32.0, 22.0))
    assert r_def["active"] and not r_def["trigger"], r_def
    assert r_trg["active"] and r_trg["trigger"], r_trg
    assert fvis.analyze_cast_raw(bytes([152, 128, 38, 255] * 25))[0] is False
    assert fvis.analyze_cast_raw(bytes([78, 127, 95, 255] * 25))[0] is True
    assert fvis.analyze_action_button_raw(bytes([66, 170, 217, 255] * 25))[0] == "try_again"
    assert fvis.analyze_action_button_raw(bytes([78, 127, 95, 255] * 25))[0] == "cast"
    assert fvis.analyze_action_button_raw(bytes([152, 128, 38, 255] * 25))[0] is None

    # 2. Verifikasi AutoRace (latency_ms=23.0 + perpindahan garis hijau jarak dekat + OLS omega)
    rvis = RaceVision()
    assert rvis.latency_ms == 23.0, f"latency_ms berubah: {rvis.latency_ms}"
    for g_deg in (33.0, 38.0, 31.0):
        res = rvis.analyze_gauge_raw(_make_ring(RACE_HALF, g_deg, 6.0, 240.0))
        exp_min = (g_deg - 180.0) % 360.0
        g_min, g_max = res["green_rpm_range"]
        assert abs(g_min - exp_min) <= 1.0 and (g_max - g_min) <= 7.5, res
    # Uji OLS pada transisi 60 FPS yang mengandung noise kuantisasi 0.5 deg (true ~190 deg/s)
    ols_samples = [(0.000, 150.0), (0.0167, 153.0), (0.0333, 156.5), (0.0500, 159.5), (0.0667, 162.5)]
    omega_est = _estimate_angular_speed(ols_samples)
    assert 184.0 <= omega_est <= 196.0, f"OLS omega meleset: {omega_est}"

    # 3. Verifikasi shortcut global & stop modul tanpa mematikan script
    orig_down = controller.is_key_down
    orig_fail = controller.is_failsafe_triggered
    try:
        keys: dict[int, bool] = {}
        controller.is_key_down = lambda vk: keys.get(vk, False)
        controller.is_failsafe_triggered = lambda: False

        # Ctrl+Alt+F -> start fishing rising-edge
        for k in controller.START_FISHING_COMBO:
            keys[k] = True
        assert controller.is_combo_pressed_once(controller.START_FISHING_COMBO) is True
        assert controller.is_combo_pressed_once(controller.START_FISHING_COMBO) is False
        keys.clear()
        assert controller.is_combo_pressed_once(controller.START_FISHING_COMBO) is False

        # Ctrl+Alt+S -> stop modul (kembali standby) tanpa memicu exit script
        for k in controller.STOP_MODULE_COMBO:
            keys[k] = True
        assert controller.should_stop_module() is True
        assert controller.is_combo_pressed_once(controller.EXIT_SCRIPT_COMBO) is False
        keys.clear()

        # Ctrl+Alt+Q saat modul aktif -> stop modul DAN tetap terbaca oleh main.py untuk keluar script
        for k in controller.EXIT_SCRIPT_COMBO:
            keys[k] = True
        assert controller.should_stop_module() is True
        assert controller.is_combo_pressed_once(controller.EXIT_SCRIPT_COMBO) is True
    finally:
        controller.is_key_down = orig_down
        controller.is_failsafe_triggered = orig_fail

    # 4. Verifikasi AutoNascar (Short Note vs Long Note hijau, bridging rim lingkaran putih, & Held Blue bar)
    nvis = NascarVision()
    w, h = nvis.scan_width, nvis.scan_height

    def make_track_buf(notes: list[tuple[int, int, tuple[int, int, int]]]) -> bytes:
        arr = bytearray([59, 59, 59, 255] * (w * h))
        for x_l, x_r, (r, g, b) in notes:
            for abs_x in range(max(nvis.scan_left, x_l), min(nvis.scan_left + w, x_r + 1)):
                # Simulasikan garis lingkaran putih/cyan menutupi x=936..940 dan x=978..982
                if 936 <= abs_x <= 940 or 978 <= abs_x <= 982:
                    pr, pg, pb = (150, 250, 255)
                else:
                    pr, pg, pb = (r, g, b)
                i = abs_x - nvis.scan_left
                for row in (0, h - 1):
                    off = (row * w + i) * 4
                    arr[off], arr[off + 1], arr[off + 2] = pb, pg, pr
        return bytes(arr)

    # Short Note (~32 px) tepat di tengah lingkaran putih (943..975) -> tidak terbelah garis lingkaran!
    s_scan = nvis.analyze_track_raw(make_track_buf([(943, 975, (97, 175, 74))]))
    assert len(s_scan["green_segments"]) == 1, s_scan
    sl, sr = s_scan["green_segments"][0]
    assert (sr - sl + 1) < LONG_NOTE_MIN_WIDTH and abs(((sl + sr) * 0.5) - 959.0) <= 2.0, s_scan

    # Long Note hijau (~180 px) memenuhi lingkaran putih (942..1120) -> 1 segmen utuh >= LONG_NOTE_MIN_WIDTH
    l_scan = nvis.analyze_track_raw(make_track_buf([(942, 1120, (97, 175, 74))]))
    assert len(l_scan["green_segments"]) == 1 and (l_scan["green_segments"][0][1] - l_scan["green_segments"][0][0] + 1) >= LONG_NOTE_MIN_WIDTH, l_scan

    # Held Blue Long Note (915..972) diikuti Green Note berikutnya (1015..1120) -> TIDAK boleh bergabung!
    hb_scan = nvis.analyze_track_raw(make_track_buf([(915, 972, (108, 180, 248)), (1015, 1120, (97, 175, 74))]))
    assert len(hb_scan["held_segments"]) == 1 and hb_scan["held_segments"][0][1] <= nvis.long_release_x, hb_scan
    assert len(hb_scan["green_segments"]) == 1 and hb_scan["green_segments"][0][0] >= 1010, hb_scan

    print("[PASS] Semua pengujian AutoCarTown (AutoFishing, AutoRace, AutoNascar, & Shortcut Global) lulus!")


if __name__ == "__main__":
    run_tests()
