import time
import controller
from autonascar.vision import NascarVision, LONG_NOTE_MIN_WIDTH

WAIT_START_TIMEOUT_SEC = 20.0   # Waktu maksimum menunggu countdown / track muncul setelah shortcut ditekan
RACE_END_INACTIVE_SEC = 1.30    # Jika track & tombol SPACE hilang >1.3s (layar hasil), otomatis selesai
SHORT_TAP_HOLD_SEC = 0.022      # Durasi ketuk SPACE untuk Short Note (22 ms)
SHORT_COOLDOWN_SEC = 0.085      # Debounce setelah tap Short Note agar tidak mengetuk titik yang sama 2x
RELEASE_COOLDOWN_SEC = 0.045    # Debounce singkat setelah melepas Long Note
BLUE_TRANSITION_GRACE = 0.075   # Masa transisi awal (75 ms) saat bar hijau baru ditekan berubah ke biru
MIN_LONG_HOLD_SEC = 0.060       # Durasi tahan minimum Long Note
MAX_LONG_HOLD_SEC = 4.000       # Batas aman maksimum tahan tombol


def _press_input(vis: NascarVision) -> None:
    if vis.input_mode == "mouse":
        controller.mouse_down(*vis.space_click_pos)
    else:
        controller.space_down()


def _release_input(vis: NascarVision) -> None:
    if vis.input_mode == "mouse":
        controller.mouse_up()
    else:
        controller.space_up()


def _tap_input(vis: NascarVision) -> None:
    if vis.input_mode == "mouse":
        controller.left_click(*vis.space_click_pos, hold_sec=SHORT_TAP_HOLD_SEC)
    else:
        controller.tap_space(hold_sec=SHORT_TAP_HOLD_SEC)


def run_nascar(vis: NascarVision) -> None:
    """
    Menjalankan sesi Auto NASCAR:
      1. Menunggu countdown / kemunculan track & tombol SPACE.
      2. Mengetuk Short Note saat titik memenuhi lingkaran putih, serta menahan & melepas
         Long Note secara presisi dari awal hingga ujung bar hampir keluar lingkaran putih.
      3. Berhenti otomatis kembali ke Standby saat balapan selesai (atau saat Ctrl+Alt+S ditekan).
    """
    print("-" * 70)
    print(f"[AutoNascar] Menunggu track balapan / countdown (Input: {vis.input_mode.upper()})...")
    print("  [Ctrl + Alt + S] atau [F9] / Pojok Kiri -> Hentikan & kembali Standby")
    print("-" * 70)

    holding = False
    short_hits = 0
    long_hits = 0

    with controller.high_precision_timer():
        try:
            # -------------------------------------------------------------
            # TAHAP 1: TUNGGU TRACK & TOMBOL SPACE MUNCUL (COUNTDOWN)
            # -------------------------------------------------------------
            wait_deadline = time.perf_counter() + WAIT_START_TIMEOUT_SEC
            while not vis.is_race_ui_active():
                if controller.should_stop_module():
                    controller.wait_keys_released(controller.STOP_MODULE_COMBO)
                    print("[AutoNascar] Dibatalkan pengguna. Kembali ke Standby.")
                    return
                if time.perf_counter() >= wait_deadline:
                    print("[AutoNascar] Track NASCAR tidak terdeteksi (timeout 20s). Kembali ke Standby.")
                    return
                time.sleep(0.02)

            if vis.input_mode == "mouse":
                controller.hover_at(*vis.space_click_pos, force_jiggle=True)

            print("[AutoNascar] Track aktif! Memainkan Short Note & Long Note secara otomatis...")

            # -------------------------------------------------------------
            # TAHAP 2: HIGH-SPEED RHYTHM LOOP (~250+ FPS)
            # -------------------------------------------------------------
            hold_started_at = 0.0
            cooldown_until = 0.0
            inactive_since: float | None = None
            loop_iter = 0

            while True:
                loop_iter += 1
                if (loop_iter & 15) == 0 and controller.should_stop_module():
                    controller.wait_keys_released(controller.STOP_MODULE_COMBO)
                    print(
                        f"\n[AutoNascar] Dihentikan pengguna "
                        f"(Short: {short_hits} | Long: {long_hits}). Kembali ke Standby."
                    )
                    return

                # Cek apakah sesi balapan sudah selesai (hanya saat tidak sedang menahan bar)
                if not holding and (loop_iter & 15) == 0:
                    now_chk = time.perf_counter()
                    if not vis.is_race_ui_active():
                        if inactive_since is None:
                            inactive_since = now_chk
                        elif (now_chk - inactive_since) >= RACE_END_INACTIVE_SEC:
                            print(
                                f"\n[AutoNascar] Balapan selesai! "
                                f"(Short: {short_hits} | Long: {long_hits}). Kembali ke Standby."
                            )
                            return
                    else:
                        inactive_since = None

                scan = vis.scan_track()
                now = time.perf_counter()

                # ---------------------------------------------------------
                # STATE A: SEDANG MENAHAN LONG NOTE -> PANTAU UJUNG KANAN BAR
                # ---------------------------------------------------------
                if holding:
                    hold_elapsed = now - hold_started_at
                    if hold_elapsed >= MAX_LONG_HOLD_SEC:
                        _release_input(vis)
                        holding = False
                        cooldown_until = now + RELEASE_COOLDOWN_SEC
                        continue

                    # Pilih segmen aktif yang sedang berada di dalam / melintasi lingkaran target.
                    # Selama 75 ms pertama boleh membaca hijau/biru; setelah itu khusus biru langit
                    # agar note hijau berikutnya di belakang tidak ikut tersambung.
                    candidates = list(scan["held_segments"])
                    if hold_elapsed <= BLUE_TRANSITION_GRACE:
                        candidates.extend(scan["green_segments"])

                    active_seg: tuple[int, int] | None = None
                    for seg_l, seg_r in candidates:
                        if seg_l <= (vis.target_x + 22) and seg_r >= (vis.target_x - 26):
                            if active_seg is None or seg_r > active_seg[1]:
                                active_seg = (seg_l, seg_r)

                    if hold_elapsed >= MIN_LONG_HOLD_SEC:
                        if active_seg is None or active_seg[1] <= vis.long_release_x:
                            _release_input(vis)
                            holding = False
                            cooldown_until = time.perf_counter() + RELEASE_COOLDOWN_SEC
                            tail_info = active_seg[1] if active_seg is not None else "lewat"
                            print(f"  [NASCAR Long #{long_hits}] RELEASE (ujung bar X={tail_info}, durasi={hold_elapsed:.2f}s)")
                    continue

                # ---------------------------------------------------------
                # STATE B: IDLE -> PANTAU NOTE HIJAU YANG MASUK LINGKARAN PUTIH
                # ---------------------------------------------------------
                if now < cooldown_until:
                    continue

                for seg_l, seg_r in scan["green_segments"]:
                    # Abaikan note yang sudah lewat terlalu jauh di kiri atau masih jauh di kanan
                    if seg_r < (vis.target_x - 20) or seg_l > (vis.target_x + 24):
                        continue

                    width = seg_r - seg_l + 1
                    if width >= LONG_NOTE_MIN_WIDTH:
                        # LONG NOTE: tekan & tahan saat ujung kiri bar memenuhi lingkaran putih
                        if seg_l <= vis.long_press_x:
                            _press_input(vis)
                            holding = True
                            hold_started_at = time.perf_counter()
                            long_hits += 1
                            print(f"  [NASCAR Long #{long_hits}] HOLD (kepala bar X={seg_l}, lebar>={width}px)")
                        break
                    else:
                        # SHORT NOTE: ketuk sekali saat titik tengah memenuhi lingkaran putih
                        center_x = (seg_l + seg_r) * 0.5
                        if (vis.target_x - 18) <= center_x <= vis.short_tap_x:
                            _tap_input(vis)
                            short_hits += 1
                            cooldown_until = time.perf_counter() + SHORT_COOLDOWN_SEC
                            print(f"  [NASCAR Short #{short_hits}] TAP (pusat titik X={center_x:.1f})")
                        break
        finally:
            if holding:
                _release_input(vis)
