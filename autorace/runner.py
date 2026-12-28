import time
import controller
from autorace.vision import RaceVision

TARGET_SHIFTS = 3              # Jumlah klik GO! saat jarum menyentuh zona hijau setelah lampu hijau
START_FOCUS_RETRY_SEC = 0.85   # Jika klik Start ke-1 hanya memindahkan fokus jendela, klik ulang sekali
SHIFT_COOLDOWN_SEC = 0.16      # Debounce minimum antar-shift
MAX_SUBFRAME_WAIT_SEC = 0.020  # Cakupan interpolasi sub-frame (20 ms > 1 frame 60 FPS = 16.7 ms)
MAX_FRAME_AGE_SEC = 0.024      # Batas aman ekstrapolasi umur frame duplikat
OLS_WINDOW_SEC = 0.095         # Jendela histori transisi frame terbaru (~5-6 frame)
OLS_MAX_SAMPLES = 6


def _estimate_angular_speed(samples: list[tuple[float, float]], default_speed: float = 190.0) -> float:
    """
    Menghitung kecepatan sudut jarum (deg/s) via regresi linear (OLS) dari
    sampel transisi frame Roblox yang sudah dideduplikasi (bebas frame duplikat).
    """
    n = len(samples)
    if n < 2:
        return default_speed
    t0 = samples[0][0]
    if (samples[-1][0] - t0) < 0.012:
        return default_speed

    mean_t = sum(t - t0 for t, _ in samples) / n
    mean_r = sum(r for _, r in samples) / n
    num = sum(((t - t0) - mean_t) * (r - mean_r) for t, r in samples)
    den = sum(((t - t0) - mean_t) ** 2 for t, _ in samples)
    if den <= 1e-9:
        return default_speed
    return max(80.0, min(600.0, num / den))


def run_once(vis: RaceVision) -> None:
    """Menjalankan 1x siklus Auto Race (Start -> Lampu Hijau -> 3x Shift) lalu kembali Standby."""
    bx, by = vis.button_pos
    latency_sec = vis.latency_ms / 1000.0
    vis.reset_green_lock()

    with controller.high_precision_timer():
        # -----------------------------------------------------------------
        # TAHAP 1: TUNGGU LAYAR BALAP & KLIK TOMBOL "Start"
        # -----------------------------------------------------------------
        print("[AutoRace 1/3] Menunggu tombol 'Start' terlihat di layar...")
        while True:
            if controller.should_stop_module():
                controller.wait_keys_released(controller.STOP_MODULE_COMBO)
                print("[AutoRace] Dibatalkan pengguna. Kembali ke Standby.")
                return
            gauge = vis.check_gauge()
            if gauge["active"]:
                break
            time.sleep(0.03)

        tree = vis.check_tree_lights()
        if not tree["green_on"]:
            if not tree["yellow_on"] and gauge["is_start_label"]:
                print("[AutoRace 1/3] Mengklik tombol 'Start'...")
                controller.ui_click(bx, by)
                controller.hover_at(bx, by, force_jiggle=True)

                retry_deadline = time.perf_counter() + START_FOCUS_RETRY_SEC
                retried = False
                while True:
                    if controller.should_stop_module():
                        controller.wait_keys_released(controller.STOP_MODULE_COMBO)
                        print("[AutoRace] Dibatalkan pengguna. Kembali ke Standby.")
                        return

                    tree = vis.check_tree_lights()
                    if tree["green_on"] or tree["yellow_on"]:
                        break

                    g_now = vis.check_gauge()
                    if g_now["active"] and not g_now["is_start_label"]:
                        break

                    if not retried and time.perf_counter() >= retry_deadline:
                        print("[AutoRace 1/3] Fokus jendela aktif -> Mengklik ulang tombol 'Start'...")
                        controller.ui_click(bx, by)
                        controller.hover_at(bx, by, force_jiggle=True)
                        retried = True
                        break

                    time.sleep(0.005)

        # -----------------------------------------------------------------
        # TAHAP 2: TUNGGU LAMPU HIJAU MENYALA -> KLIK "GO!" SECEPAT MUNGKIN
        # -----------------------------------------------------------------
        controller.hover_at(bx, by, force_jiggle=True)
        print("[AutoRace 2/3] Kursor siap di atas 'GO!' -- Menunggu LAMPU HIJAU menyala...")

        poll_counter = 0
        while True:
            lit, green_rgb = vis.is_green_light_on()
            if lit:
                controller.instant_click(bx, by, hold_sec=0.004)
                t_launch = time.perf_counter()
                print(f"[AutoRace 2/3] LAMPU HIJAU MENYALA RGB{green_rgb} -> Klik 'GO!' instan!")
                break

            poll_counter += 1
            if (poll_counter & 31) == 0 and controller.should_stop_module():
                controller.wait_keys_released(controller.STOP_MODULE_COMBO)
                print("[AutoRace] Dibatalkan pengguna. Kembali ke Standby.")
                return

        # -----------------------------------------------------------------
        # TAHAP 3: KLIK "GO!" SAAT JARUM MENCAPAI ZONA HIJAU SEBANYAK 3x
        # -----------------------------------------------------------------
        print(f"[AutoRace 3/3] Memantau jarum tachometer untuk {TARGET_SHIFTS}x Shift zona hijau...")
        vis.reset_green_lock()
        shifts_done = 0
        shift_armed = False
        cooldown_until = t_launch + 0.10
        prev_rpm: float | None = None
        inactive_since: float | None = None
        rpm_samples: list[tuple[float, float]] = []
        last_change_t = 0.0

        while shifts_done < TARGET_SHIFTS:
            if controller.should_stop_module():
                controller.wait_keys_released(controller.STOP_MODULE_COMBO)
                print("[AutoRace] Dibatalkan pengguna. Kembali ke Standby.")
                return

            now = time.perf_counter()
            if now < cooldown_until:
                vis.reset_green_lock()
                time.sleep(0.004)
                continue

            t_before = time.perf_counter()
            g = vis.check_gauge()
            t_after = time.perf_counter()
            t_mid = (t_before + t_after) * 0.5

            if not g["active"]:
                if inactive_since is None:
                    inactive_since = t_after
                elif (t_after - inactive_since) > 3.0:
                    print("[AutoRace] Gauge sudah hilang dari layar (>3s). Mengakhiri sesi.")
                    break
                time.sleep(0.005)
                continue

            inactive_since = None
            needle_rpm = g["needle_rpm"]
            green_range = g["green_rpm_range"]

            # Hanya rekam saat needle_rpm benar-benar berubah (deduplikasi frame 60 FPS vs polling 100 Hz)
            if needle_rpm is not None:
                if not rpm_samples or needle_rpm < (rpm_samples[-1][1] - 3.0):
                    rpm_samples = [(t_mid, needle_rpm)]
                    last_change_t = t_mid
                elif needle_rpm > rpm_samples[-1][1]:
                    rpm_samples.append((t_mid, needle_rpm))
                    last_change_t = t_mid
                    cutoff = t_mid - OLS_WINDOW_SEC
                    while len(rpm_samples) > OLS_MAX_SAMPLES or (
                        len(rpm_samples) > 2 and rpm_samples[0][0] < cutoff
                    ):
                        rpm_samples.pop(0)

            if not shift_armed:
                if (
                    needle_rpm is not None
                    and green_range is not None
                    and needle_rpm < (green_range[0] - 10.0)
                    and (prev_rpm is None or needle_rpm >= (prev_rpm - 1.5))
                ):
                    shift_armed = True
                    controller.hover_at(bx, by)

            if shift_armed and needle_rpm is not None and green_range is not None:
                g_min, g_max = green_range
                target_center = (g_min + g_max) * 0.5
                omega = _estimate_angular_speed(rpm_samples)

                # Ekstrapolasi posisi jarum hidup saat ini (kompensasi waktu grab & frame duplikat)
                frame_age = max(0.0, min(MAX_FRAME_AGE_SEC, t_after - last_change_t))
                live_rpm = needle_rpm + (omega * frame_age)
                deg_to_center = target_center - live_rpm

                should_fire = False
                slept_ms = 0.0

                if g["trigger"] or live_rpm >= (g_min - 0.5):
                    should_fire = True
                elif 0.0 < deg_to_center <= 14.0:
                    time_to_center = deg_to_center / omega
                    wait_sec = time_to_center - latency_sec
                    if wait_sec <= 0.0:
                        should_fire = True
                    elif wait_sec <= MAX_SUBFRAME_WAIT_SEC:
                        time.sleep(wait_sec)
                        slept_ms = wait_sec * 1000.0
                        should_fire = True

                if should_fire:
                    controller.instant_click(bx, by, hold_sec=0.002)
                    shifts_done += 1
                    shift_armed = False
                    cooldown_until = time.perf_counter() + SHIFT_COOLDOWN_SEC
                    vis.reset_green_lock()
                    rpm_samples.clear()
                    prev_rpm = None
                    print(
                        f"  -> [Race Shift {shifts_done}/{TARGET_SHIFTS}] "
                        f"Zona:{g_min:.1f}..{g_max:.1f} | Jarum:{needle_rpm:.1f} (Live:{live_rpm:.1f}) "
                        f"| Speed:{omega:.0f} deg/s | Age:{frame_age*1000:.1f}ms | SubWait:{slept_ms:.1f}ms -> Klik 'GO!'"
                    )
                    continue

            if needle_rpm is not None:
                prev_rpm = needle_rpm

        print("-" * 70)
        print(f"[AutoRace] Selesai ({shifts_done}/{TARGET_SHIFTS} Shift). Kembali ke Standby.")
        print("-" * 70)
