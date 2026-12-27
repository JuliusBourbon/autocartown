import time
import controller
from overlay import ShortcutOverlay
from autofishing.vision import FishingVision
from autofishing.runner import run_loop as run_autofishing
from autorace.vision import RaceVision
from autorace.runner import run_once as run_autorace


def print_banner(fishing_vis: FishingVision, race_vis: RaceVision) -> None:
    print(" ")
    print("AutoCarTown Is Running")
    print(" ")
    # print(f"  [AutoFishing] Shift:{fishing_vis.shift_click_pos} | Cast/TryAgain:{fishing_vis.cast_click_pos}")
    # print(f"  [AutoRace]    Start/GO:{race_vis.button_pos} | Latency:{race_vis.latency_ms:.1f} ms")
    print("Shortcut:")
    print("    [Ctrl + Alt + F]  Mulai Auto Fishing (loop terus-menerus)")
    print("    [Ctrl + Alt + R]  Jalankan Auto Race (1x balapan: Start -> GO! -> 3x Shift)")
    print("    [Ctrl + Alt + S]  Hentikan modul aktif (atau [F9] / pojok kiri-atas) -> Standby")
    print("    [F8]              Pause / Resume saat Auto Fishing sedang berjalan")
    print("    [Ctrl + Alt + Q]  Keluar dari script sepenuhnya (atau Ctrl+C di terminal)")
    # print("-" * 72)
    # print("  Kalibrasi per modul (opsional):")
    # print("    python autofishing\\vision.py calibrate")
    # print("    python autorace\\vision.py calibrate")
    print(" ")


def main() -> None:
    fishing_vis = FishingVision()
    race_vis = RaceVision()
    hud = ShortcutOverlay(initial_mode="standby")

    print_banner(fishing_vis, race_vis)
    print("[Standby] Menunggu shortcut ([Ctrl+Alt+F] Fishing | [Ctrl+Alt+R] Race | [Ctrl+Alt+Q] Keluar)...")

    try:
        while True:
            if controller.is_combo_pressed_once(controller.EXIT_SCRIPT_COMBO):
                print("\n[AutoCarTown] Keluar dari script (Ctrl + Alt + Q).")
                break

            if controller.is_combo_pressed_once(controller.START_FISHING_COMBO):
                controller.wait_keys_released(controller.START_FISHING_COMBO)
                run_autofishing(fishing_vis, on_state_change=hud.set_mode)
                hud.set_mode("standby")
                if not controller.is_combo_down(controller.EXIT_SCRIPT_COMBO):
                    print("[Standby] Menunggu shortcut ([Ctrl+Alt+F] Fishing | [Ctrl+Alt+R] Race | [Ctrl+Alt+Q] Keluar)...")

            elif controller.is_combo_pressed_once(controller.START_RACE_COMBO):
                controller.wait_keys_released(controller.START_RACE_COMBO)
                hud.set_mode("autorace")
                print("\n>>> Memulai Auto Race (1x)...")
                run_autorace(race_vis)
                hud.set_mode("standby")
                if not controller.is_combo_down(controller.EXIT_SCRIPT_COMBO):
                    print("[Standby] Menunggu shortcut ([Ctrl+Alt+F] Fishing | [Ctrl+Alt+R] Race | [Ctrl+Alt+Q] Keluar)...")

            time.sleep(0.03)
    finally:
        hud.close()


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        print("\n[AutoCarTown] Dihentikan (Ctrl+C).")
