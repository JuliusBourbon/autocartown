import time
import controller
from autofishing.vision import FishingVision

# =====================================================================
# PARAMETER TIMING & DEBOUNCE (Dipertahankan sama persis dengan autofishing)
# =====================================================================
SHIFT_COOLDOWN_SEC = 0.14      # Cooldown minimum setelah klik Shift! agar tidak double-click
CAST_CONFIRM_FRAMES = 3        # Pembacaan stabil (~0.09s) sebelum klik tombol Cast line
CAST_RETRY_SEC = 1.20          # Jika tombol Cast line masih belum hilang setelah 1.2s, coba klik ulang
IDLE_POLL_INTERVAL = 0.03      # Interval pantau saat Waiting / Cast line (~33 Hz, hemat CPU)
SHIFT_POLL_INTERVAL = 0.001    # Interval pantau saat gauge Shift! aktif (Turbo ~300-500 Hz)


def run_loop(vis: FishingVision, on_state_change=None) -> None:
    """
    Menjalankan loop Auto Fishing terus-menerus hingga user menekan shortcut stop modul
    (Ctrl+Alt+S / F9 / pojok kiri-atas layar) atau keluar script (Ctrl+Alt+Q).
    Kembali ke mode Standby di main.py tanpa mematikan script.
    """
    vis.reset_shift_zone()
    if on_state_change:
        on_state_change("autofishing")
    print("-" * 70)
    print("[AutoFishing] AKTIF (Looping)")
    print("  [F8]             Pause / Resume Auto Fishing")
    print("  [Ctrl + Alt + S] atau [F9] / Pojok Kiri -> Hentikan loop & kembali Standby")
    print("-" * 70)

    paused = False
    shift_armed = True
    shift_was_active = False
    shift_cooldown_until = 0.0
    shift_streak = 0

    cast_armed = True
    cast_confirm_count = 0
    cast_retry_at = 0.0
    last_btn_type: str | None = None
    total_casts = 0

    while True:
        if controller.should_stop_module():
            controller.wait_keys_released(controller.STOP_MODULE_COMBO)
            print(f"\n[AutoFishing] Loop dihentikan (Total Cast: {total_casts}). Kembali ke Standby.")
            return

        if controller.is_key_pressed_once(controller.VK_F8):
            paused = not paused
            if on_state_change:
                on_state_change("autofishing_paused" if paused else "autofishing")
            state_label = "PAUSED (Tekan F8 untuk lanjut)" if paused else "AKTIF"
            print(f"\n[AutoFishing] {state_label}")
            time.sleep(0.15)
            continue

        if paused:
            time.sleep(0.05)
            continue

        # -------------------------------------------------------------
        # PRIORITAS 1: MINIGAME "Shift!" (Bisa muncul berkali-kali)
        # -------------------------------------------------------------
        shift_info = vis.check_shift()
        if shift_info["active"]:
            cast_confirm_count = 0
            now = time.perf_counter()

            just_appeared = not shift_was_active
            shift_was_active = True

            if not shift_armed and shift_info["zone_changed"] and (now >= shift_cooldown_until - 0.08):
                if not shift_info["trigger"]:
                    shift_armed = True

            if not shift_armed and (now >= shift_cooldown_until) and not shift_info["trigger"]:
                shift_armed = True

            if shift_armed:
                controller.hover_at(*vis.shift_click_pos, force_jiggle=just_appeared)

                if shift_info["trigger"]:
                    controller.left_click(*vis.shift_click_pos, hold_sec=0.025)
                    shift_armed = False
                    shift_cooldown_until = time.perf_counter() + SHIFT_COOLDOWN_SEC
                    shift_streak += 1
                    deg_str = f"{shift_info['needle_deg']:.1f}deg" if shift_info["needle_deg"] is not None else "?"
                    print(f"  [Fishing Shift #{shift_streak}] TRIGGER jarum di zona hijau ({deg_str}) -> Klik kiri 1x")

            time.sleep(SHIFT_POLL_INTERVAL)
            continue

        if shift_was_active or not shift_armed or shift_streak > 0:
            shift_was_active = False
            shift_armed = True
            shift_cooldown_until = 0.0
            if shift_streak > 0:
                print(f"  [Fishing] Sesi Shift! selesai ({shift_streak}x klik). Menunggu tombol Cast line...")
                shift_streak = 0

        # -------------------------------------------------------------
        # PRIORITAS 2: TOMBOL "Cast line" / "Try again" (Posisi Sama)
        # -------------------------------------------------------------
        btn_type, btn_rgb = vis.check_action_button()
        if btn_type is not None:
            now = time.perf_counter()
            # Jika tombol berubah jenis (misal Try again -> Cast line), langsung buka kunci klik
            if last_btn_type is not None and btn_type != last_btn_type:
                cast_armed = True
                cast_confirm_count = 0
            last_btn_type = btn_type

            if not cast_armed and now >= cast_retry_at:
                cast_armed = True
                cast_confirm_count = CAST_CONFIRM_FRAMES

            if cast_armed:
                cast_confirm_count += 1
                if cast_confirm_count >= CAST_CONFIRM_FRAMES:
                    controller.ui_click(*vis.cast_click_pos)
                    time.sleep(0.03)
                    controller.hover_at(vis.shift_click_pos[0], vis.shift_click_pos[1] + 40)

                    cast_armed = False
                    cast_confirm_count = 0
                    cast_retry_at = time.perf_counter() + CAST_RETRY_SEC
                    if btn_type == "try_again":
                        print(f"  [Fishing TryAgain] TRIGGER tombol Try again RGB{btn_rgb} -> Klik kiri 1x")
                    else:
                        total_casts += 1
                        print(f"  [Fishing Cast #{total_casts}] TRIGGER tombol Cast line RGB{btn_rgb} -> Klik kiri 1x")
                    time.sleep(0.35)
                    continue
        else:
            cast_confirm_count = 0
            cast_armed = True
            last_btn_type = None

        time.sleep(IDLE_POLL_INTERVAL)
