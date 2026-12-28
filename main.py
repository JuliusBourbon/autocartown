import time
import controller
from overlay import ShortcutOverlay
from autofishing.vision import FishingVision
from autofishing.runner import run_loop as run_autofishing
from autorace.vision import RaceVision
from autorace.runner import run_once as run_autorace
from autonascar.vision import NascarVision
from autonascar.runner import run_nascar as run_autonascar


def print_banner() -> None:
    print(" ")
    print("AutoCarTown Is Running")
    print(" ")
    print("Shortcut:")
    print("    [Ctrl + Alt + F]  Mulai Auto Fishing (loop terus-menerus)")
    print("    [Ctrl + Alt + R]  Jalankan Auto Race (1x balapan: Start -> GO! -> 3x Shift)")
    print("    [Ctrl + Alt + N]  Jalankan Auto NASCAR (Short Note & Long Note sampai balapan selesai)")
    print("    [Ctrl + Alt + S]  Hentikan modul aktif (atau [F9] / pojok kiri-atas) -> Standby")
    print("    [F8]              Pause / Resume saat Auto Fishing sedang berjalan")
    print("    [Ctrl + Alt + Q]  Keluar dari script sepenuhnya (atau Ctrl+C di terminal)")
    print(" ")


def main() -> None:
    fishing_vis = FishingVision()
    race_vis = RaceVision()
    nascar_vis = NascarVision()
    hud = ShortcutOverlay(initial_mode="standby")

    print_banner()
    print("[Standby] Menunggu shortcut ([Ctrl+Alt+F] Fishing | [Ctrl+Alt+R] Race | [Ctrl+Alt+N] NASCAR | [Ctrl+Alt+Q] Keluar)...")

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
                    print("[Standby] Menunggu shortcut ([Ctrl+Alt+F] Fishing | [Ctrl+Alt+R] Race | [Ctrl+Alt+N] NASCAR | [Ctrl+Alt+Q] Keluar)...")

            elif controller.is_combo_pressed_once(controller.START_RACE_COMBO):
                controller.wait_keys_released(controller.START_RACE_COMBO)
                hud.set_mode("autorace")
                print("\n>>> Memulai Auto Race (1x)...")
                run_autorace(race_vis)
                hud.set_mode("standby")
                if not controller.is_combo_down(controller.EXIT_SCRIPT_COMBO):
                    print("[Standby] Menunggu shortcut ([Ctrl+Alt+F] Fishing | [Ctrl+Alt+R] Race | [Ctrl+Alt+N] NASCAR | [Ctrl+Alt+Q] Keluar)...")

            elif controller.is_combo_pressed_once(controller.START_NASCAR_COMBO):
                controller.wait_keys_released(controller.START_NASCAR_COMBO)
                hud.set_mode("autonascar")
                print("\n>>> Memulai Auto NASCAR...")
                run_autonascar(nascar_vis)
                hud.set_mode("standby")
                if not controller.is_combo_down(controller.EXIT_SCRIPT_COMBO):
                    print("[Standby] Menunggu shortcut ([Ctrl+Alt+F] Fishing | [Ctrl+Alt+R] Race | [Ctrl+Alt+N] NASCAR | [Ctrl+Alt+Q] Keluar)...")

            time.sleep(0.03)
    finally:
        hud.close()


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        print("\n[AutoCarTown] Dihentikan (Ctrl+C).")
