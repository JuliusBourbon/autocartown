# AutoCarTown

A lightweight Windows helper tool for automating fishing, drag racing, and NASCAR rhythm minigames in Roblox (*Meet or Fish / Car Town*).

Instead of modifying the game, AutoCarTown simply watches colors on your screen and clicks for you at the right moment. Launch it once, keep it running in standby, and trigger what you need using simple keyboard shortcuts.

---

## Features

- **Auto Fishing**
  - Automatically clicks **Cast line** to start and continue fishing.
  - Watches the circular gauge and clicks **Shift!** whenever the needle enters the green zone — even when the green zone moves to a new spot or appears multiple times in a row.
  - Automatically clicks **Try again** if a "busy" popup appears so your fishing loop keeps going smoothly.
  - Runs continuously until you pause or stop it.

- **Auto Race (One-Shot)**
  - Clicks **Start** to begin the countdown.
  - Waits for the green light to turn on, then immediately clicks **GO!**.
  - Tracks the moving needle and clicks **GO!** on the green shift line **3 times**, then automatically returns to standby.

- **Auto NASCAR**
  - Waits for the 3-second countdown and rhythm track to appear.
  - Taps **SPACE** right when a short note (dot) fills the white circle for a clean hit.
  - Holds **SPACE** as soon as a long note (bar) fills the white circle, and releases right as the end of the bar is about to leave the circle.
  - Automatically returns to standby once the race finishes and the results screen appears.

- **Minimal On-Screen Overlay**
  - Displays a clean, transparent text bar at the top-right corner of your screen showing only the shortcuts you can use in the current mode.
  - Completely click-through, so it never blocks your mouse or interrupts gameplay.

- **One-Click Launcher**
  - Includes `run_autocartown.bat` to open and run the tool with a double-click. You can copy it to your Desktop or move the project folder — it will automatically find where the project is located.

---

## Requirements

- **Windows 10 / 11** (pre-configured for a `1920x1080` screen with Roblox maximized)
- **Python 3.10+**
- One small screen-capture package (`mss`):

```powershell
pip install mss
```

---

## How to Use

1. Open the game on your primary monitor.
2. Double-click **`run_autocartown.bat`** (or run `python main.py` in a terminal).
3. Once you see the shortcut text appear at the top-right of your screen, use the shortcuts below:

| Shortcut | Action |
| :--- | :--- |
| **`Ctrl + Alt + F`** | Start **Auto Fishing** (runs continuously) |
| **`Ctrl + Alt + R`** | Run **Auto Race** once (*Start → Green Light → 3x Shift*) |
| **`Ctrl + Alt + N`** | Start **Auto NASCAR** (plays short & long notes until race ends) |
| **`Ctrl + Alt + S`** *(or `F9`)* | Stop the active mode and return to **Standby** |
| **`F8`** | Pause or resume **Auto Fishing** |
| **`Ctrl + Alt + Q`** | Exit AutoCarTown completely |

> **Emergency Stop:** You can also push your mouse cursor all the way into the **top-left corner** of your screen at any time to immediately stop the active mode.

---

## Adjusting for Different Screen Sizes (Optional)

If buttons or lights are in slightly different positions on your screen, you can recalibrate them in a few seconds without editing code:

- **Fishing calibration:**
  ```powershell
  python autofishing\vision.py calibrate
  ```
  Hover over the center of the **Shift!** circle and press **`F6`**, or hover over the green **Cast line** button and press **`F7`**.

- **Racing calibration:**
  ```powershell
  python autorace\vision.py calibrate
  ```
  Hover over the center of the **Start / GO!** circle and press **`F6`**, or hover over the left green countdown light and press **`F7`**.

- **Fine-tuning race shift timing:** If race shifts feel slightly early or late on your PC, adjust `"latency_ms"` in `autorace/vision.py` (higher clicks slightly earlier; lower clicks slightly later).

- **NASCAR calibration:**
  ```powershell
  python autonascar\vision.py calibrate
  ```
  Hover over the center of the white target circle and press **`F6`**, or hover over the top green part of the **SPACE** button and press **`F7`**.

---

## Note

Built for personal use and learning automation. Keep the game window visible on your primary display while a mode is active.
