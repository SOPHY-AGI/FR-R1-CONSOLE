# Incident Handover: Entire Servo Bus Offline and Abnormal Left Arm (2026-08-20)

> For the next investigator or hardware support team. Records the full diagnostic process and conclusions for the console connectivity and left-arm issue.

## 1. Symptoms

- User reported that the console **could not connect to the robot again** (pose panel showed zero online joints) and the **left arm looked abnormal** (hung limp).
- The web console read the pose through the bridge; **all 27 servos were offline and none responded to PING**.

## 2. Investigation (individual software checks all normal)

| Check | Command/location | Result |
|---|---|---|
| ADB device | `adb devices` | ✅ Online `654abf5e47bfded4` |
| Bridge service | `GET /api/status` | ✅ `connected: true` |
| motion_main process | `ps` | ✅ Running with **62 fd** (not exhausted) |
| fd limit | `/proc/<pid>/limits` | ✅ 65535 (previous LimitNOFILE fix still effective) |
| Serial nodes | `ls /dev/serial/by-id/` | ✅ No drift: `5C84392271-if00→ttyACM1` (servo), `5C84392272-if00→ttyACM0` (STM32) |
| Disk | `df -h /` | ✅ 58% (6.6G/12G) |
| STM32 power | `rk_serial_stm32.log` | ✅ Battery HIGH (≈8.75V), hardware READY, network ONLINE |
| Restart motion_main | `systemctl --user restart motion_main` | ✅ Restart succeeded, **but zero servos remained online** |

## 3. Root Cause Conclusion

- **The serial port opened and transmitted normally, but no device on the servo bus responded** (`ping_response_hex` empty).
- Restarting motion_main (reinitializing serial) still left zero devices online → the investigation ruled out a software problem.
- STM32 battery HIGH and hardware READY indicated that the control box and main power were operating.

**Conclusion: physical/power fault at the servo bus level** (servo torque power lost, or a bus/cable physically disconnected or shorted). The abnormal left arm appeared consistent with it hanging naturally after loss of servo torque.

> ⚠️ This incident involved **zero devices online (no PING response)**. It differs from the historical `0x10` error (online but reporting an error code); do not confuse them.

## 4. Recommended Remediation

1. **Complete power cycle** (first step and the previous standard remedy for servo anomalies):
   - Disconnect the robot's **main power** (not the USB data cable), wait ≥30 seconds, then restore power.
   - Read the pose again after power-on to verify.
2. If **other joints recover but the left arm remains abnormal**, suspect a left-arm servo hardware fault (jammed/damaged); inspect and replace as needed.
3. If **zero joints remain online**, inspect servo bus cables/connectors (CH9344 serial adapter to the daisy-chained servos), especially the left-arm section.

## 5. Outstanding Issues (not the primary cause of this incident)

1. **ticos_client WebSocket reconnects approximately every three seconds:** the previous source of the fd leak; `LimitNOFILE=65535` currently prevents the crash but does not resolve the root cause.
2. **Camera periodically reports `CAMERA_ERROR`:** the `rkisp` sensor is inactive, causing repeated kernel/health-check errors (previously caused log flooding).

## 6. Key Paths and Commands for Reproduction

```bash
ADB="tools/platform-tools/adb.exe"; S="654abf5e47bfded4"

# Read pose (observe number of online joints)
curl -s -X POST http://127.0.0.1:8888/api/pose -H "Content-Type: application/json" -d '{}'

# Serial nodes
adb -s $S shell "ls -l /dev/serial/by-id/"

# motion_main status / logs
adb -s $S shell "ps aux | grep motion_main"
adb -s $S shell "tail -40 /userdata/log/motion_main.log"

# STM32 power status
adb -s $S shell "tail -20 /userdata/log/rk_serial_stm32.log"

# Restart motion_main (systemd user service)
adb -s $S shell "su - lckfb -c 'XDG_RUNTIME_DIR=/run/user/1000 systemctl --user restart motion_main'"
```

## 7. Configuration Reference

- motion_main configuration: `/userdata/.figurobot/motion_main/config.json` (`serial.port` uses by-id `5C84392271`, `serial_mode: exclusive`).
- Hardware information: `/userdata/.figurobot/device/hardware.json` (SN `FR03202606301006`, MAC `9c:b8:b4:b3:09:46`).
- Motor IDs: 27 (1–30; excluded IDs 5/10/18/31/32 as recorded in the original document).
