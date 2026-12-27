"""Self-check terpadu untuk AutoCarTown (AutoFishing + AutoRace + Shortcut Global)."""
import math
import controller
from autofishing.vision import FishingVision, RING_HALF_BOX as FISH_HALF
from autorace.vision import RaceVision, RING_HALF_BOX as RACE_HALF
from autorace.runner import _estimate_angular_speed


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

    # 2. Verifikasi AutoRace (latency_ms=20.0 + perpindahan garis hijau jarak dekat + omega)
    rvis = RaceVision()
    assert rvis.latency_ms == 20.0, f"latency_ms berubah: {rvis.latency_ms}"
    for g_deg in (33.0, 38.0, 31.0):
        res = rvis.analyze_gauge_raw(_make_ring(RACE_HALF, g_deg, 6.0, 240.0))
        exp_min = (g_deg - 180.0) % 360.0
        g_min, g_max = res["green_rpm_range"]
        assert abs(g_min - exp_min) <= 1.0 and (g_max - g_min) <= 7.5, res
    assert abs(_estimate_angular_speed([(0.0, 100.0), (0.05, 115.0)]) - 300.0) < 1.0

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

    print("[PASS] Semua pengujian AutoCarTown (AutoFishing, AutoRace, & Shortcut Global) lulus!")


if __name__ == "__main__":
    run_tests()
