# FiguRobot Technical Handover

> For developers taking over development or maintenance. Records reverse-engineering findings, communication protocols, software architecture, service management and troubleshooting experience.

## 1. Hardware Architecture

```
PC (Windows)
  │  USB data cable
  ▼
Control box (Rockchip RK3568 development board, lckfb, Ubuntu 20.04 aarch64)
  ├─ motion_main process → /dev/ttyACM2 (1M baud, Dynamixel protocol) → 32 servos
  ├─ rk_serial_stm32    → /dev/ttyACM0 (Modbus protocol) → STM32 (power/status/LED/emergency stop)
  └─ state_manager      → state machine (wake-up, serial authorization, IPC)
```

- **Control box ADB serial number:** `654abf5e47bfded4`
- **Robot serial number:** `FR03202606301006`
- **Two serial ports** (same CH342 dual-serial chip; use stable names under `/dev/serial/by-id/`):
  - `usb-1a86_USB_Single_Serial_5C84392272-if00` → ttyACM0（STM32）
  - `usb-1a86_USB_Single_Serial_5C84392271-if00` → ttyACM2 (servos)
- **Servos:** In-house millimeter-scale micro digital servos (6 mm diameter), Dynamixel-compatible protocol, IDs 1–32 except 18, 31 total as recorded in this handover.

## 2. Motor Communication Protocol (Dynamixel Protocol 2.0 Variant)

### Frame Format

```
Header      Reserved   ID      Length       Instruction   Param...     CRC
FF 00 FD    00         ID      Len_L Len_H  INST          P1...PN      CRC_L CRC_H
```

- `Length` = length of Instruction + Param + CRC = Param length + 3
- CRC16 (IBM/ANSI, polynomial 0x8005, initial 0xFFFF), calculated from Header through Param (excluding CRC).
- Broadcast ID = `0xFE` (254).

### Instruction Set

| Value | Instruction | Description |
|---|---|---|
| 0x01 | Ping | Detect online devices |
| 0x02 | Read | Read register |
| 0x03 | Write | Write register |
| 0x20 | Control Table Backup | Save configuration |
| 0x55 | Status | Status response packet |
| 0x82 | Sync Read | Batch read |
| 0x83 | Sync Write | Batch write |

### Key Registers

| Address | Name | Length | Description |
|---|---|---|---|
| 0x0B | Operating Mode | 1 | 3=position control, 5=torque control |
| 0x40 | Torque Enable | 1 | 1=enable, 0=disable |
| 0x74 | Goal Position | 4 | Target position (little-endian u32) |
| 0x84 | Present Position | 4 | Current position (little-endian u32) |
| 0x90 | Present Input Voltage | 2 | Voltage, units of 0.1 V |
| 0x92 | Present Temperature | 1 | Temperature |

### Angle Conversion

```
angle = raw × 360.0 / 4095     (raw: 0–4095 → 0–360°)
Software limits: clamp(raw, 50, 3600) ≈ [4.39°, 316.48°]
```

### Error Codes (Status Packet Error Byte)

The official demo `servo_figurobot_v2.py` defines only these **enumerated values** in `_ERROR_NAMES` (not a Dynamixel bitmask):

| Value | Meaning |
|---|---|
| 0x01 | Result Fail |
| 0x02 | Instruction Error |
| 0x03 | CRC Error |
| 0x04 | Data Range Error |
| 0x05 | Data Length Error |
| 0x06 | Data Limit Error |
| 0x07 | Access Error |
| 0x10 | **Undefined** (all 27 servos reported it together in testing but could still be driven; meaning pending official confirmation) |

> ⚠️ **Important:** When servos report `0x10`, Read/SyncRead may return no data (only Ping responds), appearing offline. In the recorded tests this **did not prevent motion playback** and was not a communication/power fault.

## 3. Software Architecture

### Control Box (/userdata/, Python 3.8 packaged with PyInstaller)

| Program | Path | Responsibility |
|---|---|---|
| motion_main | `/userdata/motion_main/dist/Main` | Main motion controller; listens on Unix socket for playback commands |
| rk_serial_stm32 | `/userdata/rk_serial_stm32/dist/main` | STM32 bridge (Modbus) |
| state_manager | `/userdata/state_manager/` | State machine, KWS wake-up |
| robotConnectServer | — | Network provisioning service |

- **Motion playback core:** Unix socket `/tmp/motion_main_socket`; commands (**strict format; missing parameters are silently ignored**):
  - `:Play <motion_name> <frame_rate>` (three fields; legacy example `:Play 你好 30`)
  - `:PlayIdle <motion_name> <frame_rate>` (three fields)
  - `:Motion_Reset` (including colon), `:ListMotions`, `:Exit`, `:no_robot`, `:has_robot`
  - `:Play`/`:PlayIdle`/`:Motion_Reset` require serial authorization (`serial_active`); otherwise return `{"type":"error","message":"serial not ready"}`.
- Motion CSVs are under `/sdcard/.config/Figurobot/csv_folder/`; motion list `motionList.json`.
- Zero offsets: `/userdata/data/zero.ini` (INI format, `N\id=X` + `N\zeroValue=Y`).

### PC Side (This Project)

| File | Responsibility |
|---|---|
| `robot_bridge.py` | adb → HTTP API (port 8888) |
| `serial_exec.py` | Device-side serial execution script (bridge pushes it to `/tmp/`) |
| `figurobot-console.html` | Frontend console with Three.js 3D skeleton |

## 4. Service Management (Important)

`motion_main` and `rk_serial_stm32` are **systemd user services** (not system services). Restart as user lckfb:

```bash
# After accessing the control box through adb shell
su - lckfb -c 'XDG_RUNTIME_DIR=/run/user/1000 systemctl --user restart motion_main'
su - lckfb -c 'XDG_RUNTIME_DIR=/run/user/1000 systemctl --user restart rk_serial_stm32'
su - lckfb -c 'XDG_RUNTIME_DIR=/run/user/1000 systemctl --user status motion_main'
```

Configuration files:
- motion_main：`/userdata/.figurobot/motion_main/config.json`
- rk_serial_stm32：`/userdata/.figurobot/rk_serial_stm32/config.json`

## 5. Known Issues and Pitfalls

1. **Serial node drift:** After reconnecting, `/dev/ttyACM1` can become `ttyACM2`, breaking a hardcoded motion_main configuration. Use stable `/dev/serial/by-id/` names.
2. **Shell quoting bug:** Do not transfer Python scripts using `python3 -c {code!r}` (bash single quotes do not accept `\'`). This project transfers code via **base64 encoding + `echo | base64 -d | python3`**.
3. **`os.environ` assignment:** Values must be strings; explicitly convert floats with `str()`.
4. **SYNC_READ does not respond in abnormal state:** Read pose in two steps: individual Ping for online/error, then single-ID Read for position.
5. **motion_main exclusive serial access:** `serial_mode: exclusive`; motion playback competes for the serial port and conflicts with live joint control. Temporarily stopping motion_main is recommended for pose readback.
6. **`dev_mode` configuration:** `dev_mode=true` causes motion_main to skip socket listening (non-edit mode); do not use it.

## 6. Troubleshooting Workflow

| Symptom | Investigation |
|---|---|
| Web page cannot connect to bridge | Check port 8888 and adb devices |
| Motion does not play | Command format must be `:Play <motion_name> <frame_rate>` (three fields); missing frame rate is silently ignored. The bridge handles this; select the motion directly. |
| Unexpected movement after power-on | Automatic standby motion (idle_interval=5); disable with Standby toggle. |
| All joints offline or reporting 0x10 | Stop motion_main and Ping; 0x10 is officially undefined and did not prevent driving in testing; meaning pending official confirmation. |
| Self-test error | Inspect rk_serial_stm32 logs (hardware self-test matches hardcoded device names). |

## 7. Standby Toggle Implementation

The Standby toggle modifies `idle_interval` in motion_main `config.json`:
- Automatic standby (default): `idle_interval=5`; random Idle motion after five seconds without a command.
- Quiet standby: `idle_interval=86400`; largely prevents unsolicited motion.

Bridge API: `GET /api/standby` (read status), `POST /api/standby {quiet: bool}` (toggle, modify configuration and restart motion_main). Does not clear the Idle motion library.

## 8. Reverse-Engineering Artifacts and References

- Decompiled artifacts: `.workbuddy/robot_bin/` (Main / rk_serial_main / robot_server / state_manager).
- Official demo source (original filesystem path): `发货资料分类_20260708/控制盒/demo/motor/python_motion_demo_*/python_motion_demo/servo_figurobot_v2.py`
- Official documentation (original filesystem path): `发货资料分类_20260708/共用资料/文档/` (protocol.pdf, servo_useage_position_*.pdf, servo_useage_torque.md).
