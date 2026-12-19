# FiguRobot Web Console

A web-based **Figurobot (Ling Tong Robotics, "Nian" NIA-F01 series) humanoid robot console** with a frosted-glass-style interface. It connects to the robot control box over ADB for motion playback, joint pose readback, power-on safety assessment and 3D skeleton visualization.

> ⚠️ This is an unofficial project for personal study and derivative development. Use it in a safe environment and read the current pose before powering on to confirm safety. English control names below describe the existing interface, which may still display Chinese labels.

## Features

- 🎬 **Motion library playback** — Load and play the robot's 105 built-in motions (waving, dancing, emotional expressions, etc.).
- 📐 **Pose readback** — Read the current position and angle of all 32 joint IDs.
- 🛡️ **Power-on safety assessment** — Assess the current pose automatically and identify conditions such as out-of-range or offline joints.
- 🦴 **3D skeleton visualization** — Three.js humanoid skeleton with color-coded joint spheres indicating safety status.
- 🔄 **Pose reset** — Return to a safe pose with one click (Motion_Reset).
- 🌙 **Standby toggle** — Enable or disable automatic standby motions to prevent unexpected movement after power-on.
- 🔧 **Joint Control tab** — Individually control the 27 installed motors, with live slider control, individual enable/disable, position readback, deviation highlighting, and preset import/export.
- 🧯 **Software rate limiting during dragging** — Limit targets to 50–3600 ticks and reduce impact by limiting transmission frequency and per-step angle.

## Hardware Architecture

```
PC (Windows)
  │  USB (ADB)
  ▼
Control box (Rockchip RK3568, Ubuntu 20.04 aarch64)
  ├── motion_main      → serial (ttyACM2) → 32× Dynamixel-compatible servos
  └── rk_serial_stm32  → serial (ttyACM0) → STM32 (power/status management)
```

## Quick Start

### Prerequisites

1. **Python 3**（3.8+）
2. **Android platform-tools (adb)** — Place in `tools/platform-tools/` or add to the system PATH.
3. **Robot connected via USB** and recognized as an ADB device (Rockchip device).

### Startup

Double-click `start_console.bat` (Windows), or start manually:

```bash
# 1. Start the bridge service (HTTP API, port 8888)
python robot_bridge.py --port 8888

# 2. Open the console in a browser
#    Double-click figurobot-console.html or serve it using a local static server
```

Open the page and select Connect Bridge in the upper-left corner to begin control.

## Joint Control

The main console contains Motion Control and Joint Control tabs. Joint Control is used to debug individual servo poses when a motion is not playing.

### Basic Workflow

1. Select Connect Bridge and confirm that the robot is online.
2. Open Joint Control and select Readback or Scan Joints to confirm online status.
3. Enable Takeover Mode. It disables automatic standby motions and resets the pose; it does not automatically enable every joint.
4. Select Enable for each motor that needs debugging.
5. Drag that motor's slider; the page continuously sends target angles to that motor.
6. Exit Takeover Mode after debugging. The system disables all joints and restores automatic standby.

### Independent Motor Control

- The 27 installed motor IDs are `1,2,3,4,6,7,8,9,11,12,13,14,15,16,17,19,20,21,22,23,24,25,26,27,28,29,30`.
- Uninstalled IDs: `5,10,18,31,32`. The UI displays placeholders to prevent accidental operation.
- Each installed motor has an independent slider, numeric input, actual-angle readback, Send, and Enable/Disable buttons.
- Batch Send / Enable All / Disable All remain debugging shortcuts, but individual motor operation is recommended by default.

### Direct Slider Control and Software Rate Limiting

Direct slider control is enabled by default. When enabled, dragging a slider immediately controls that motor rather than waiting until the slider is released.

Current limiting strategy:

- Angle input range: `0–360°`
- Software write limits: `50–3600 tick`, approximately `4.4°–316.5°`
- Default transmission rate: `8 Hz`; selectable `4 / 6 / 8 / 10 / 12 Hz`
- Default maximum per-frame step: `6°`; selectable `3 / 6 / 10 / 15°`
- Real-time pose readback yields automatically during slider writes to reduce contention on the half-duplex bus.

> Note: Software rate limiting here does not mean limiting hardware current registers. It reduces impact through position, frequency and step-size limits. Real current/torque limiting on DYNAMIXEL-compatible servos generally involves control-table registers such as `Current Limit(38)`, `Goal Current(102)` or `Goal PWM(100)`, depending on the model and operating mode. The bridge does not expose these registers, so this project does not write hardware current limits blindly.

### Presets

- Save and Export stores the current 27 target angles locally in the browser and downloads JSON.
- Import JSON loads an existing pose preset.
- Loading a preset requires confirmation. In Takeover Mode the targets are sent in a batch; outside Takeover Mode only the target fields are populated.

## Directory Structure

```
├── figurobot-console.html   # Web console (frontend with Three.js 3D skeleton)
├── robot_bridge.py          # Bridge service (adb → HTTP API)
├── serial_exec.py           # Device-side serial execution script (pushed by bridge)
├── start_console.bat        # Windows one-click launcher
├── tools/platform-tools/    # Optional adb tools directory
└── docs/
    └── HANDOVER.md          # Technical handover (protocol, architecture, troubleshooting)
```

## Bridge Service API

| Method | Path | Description |
|---|---|---|
| GET  | `/api/status`  | Connection status and device information |
| GET  | `/api/motions` | Motion list |
| POST | `/api/play`    | Play a motion; legacy action identifier example: `{"action":"你好"}` |
| POST | `/api/reset`   | Reset pose |
| POST | `/api/pose`    | Read all joint poses and assess safety |
| GET/POST | `/api/standby` | Read or toggle automatic standby motions |
| POST | `/api/joint/scan` | Scan online joints |
| POST | `/api/joint/read` | Read a single joint position `{"id":1}` |
| POST | `/api/joint/write` | Write a single target position `{"id":1,"position":2048}` |
| POST | `/api/joint/enable` | Enable/disable single-joint torque `{"id":1,"enable":true}` |

## Frequently Asked Questions

### The robot keeps moving unexpectedly after power-on

This is motion_main's **automatic standby motion mechanism**: `idle_interval=5` means a random Idle motion (waving, looking around, etc.) plays after five seconds without commands. It is not a fault.

- The Standby toggle on the left of the console enables or disables this feature. When disabled, unsolicited motion largely stops.
- The feature changes `idle_interval` (5 ↔ 86400) and restarts motion_main.

### All joints show offline or report error `0x10`

The official demo error table defines only 0x01–0x07; `0x10` is absent from the official documentation. In testing, all 27 servos reported `0x10` together but **could still play motions normally** (indicating that power was available). The actual meaning requires confirmation from the manufacturer; the original observations did not show an effect on normal use.

### Serial device node changes

After reconnecting USB, `/dev/ttyACM1` may become `ttyACM2`. The motion_main configuration on the control box must use the stable symlink
`/dev/serial/by-id/usb-1a86_USB_Single_Serial_5C84392271-if00` (motor channel).

### Port 8888 is occupied

```bash
# Find and terminate the process occupying the port on Windows
netstat -ano | findstr :8888
taskkill /F /PID <pid>
```

## Disclaimer

This tool directly controls physical robot joint motors. Incorrect operation can damage motors or cause personal injury. Always:
1. Read the pose and verify safety before powering on.
2. Maintain sufficient clearance around the robot during motion.
3. Do not manually increase the supply voltage.

## License

MIT License — for study and research only; not affiliated with official Figurobot.

## Official FR-R1 integration reference

See [FR-R1 manufacturer reference](reference/fr-r1/README.md) for the version-pinned 27-joint model specification and separate legacy bus evidence. These are offline reference data only; the existing control paths, calibration and identifiers remain unchanged pending SDK and hardware-revision verification.
