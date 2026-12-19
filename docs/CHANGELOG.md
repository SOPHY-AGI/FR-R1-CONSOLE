# Changelog

## 2026-08-20

### Troubleshooting and Fixes

#### 1. Entire servo bus offline and abnormal left arm (see `INCIDENT_2026-08-20_servo_bus_offline.md` for handover)

**Symptoms:** The console could not connect to the robot, none of the 27 servos responded to PING, and the left arm hung limp.

**Investigation:** Software checks all appeared normal: ADB online, bridge connected, motion_main healthy (62 fd), no serial node drift, disk at 58%, STM32 battery HIGH/hardware READY. Restarting motion_main still left zero joints online.

**Conclusion:** Physical/power fault at the servo bus level (loss of torque power or disconnected bus/cable), not a software problem. A complete power cycle was recommended.

#### 2. Improved joint control API error handling

- `robot_bridge.py`: `/api/joint/write|read|enable` returns `{ok:false, error}` on serial failure instead of silently returning `ok:true`.
- `figurobot-console.html`: `api()` consistently parses JSON error details (`data.error || data.message`) for clearer error reports.

### Outstanding Issues

1. ticos_client WebSocket reconnects approximately every 3 s (root fd leak unresolved; LimitNOFILE=65535 is a workaround).
2. Camera periodically reports `CAMERA_ERROR` (rkisp sensor inactive).

## 2026-08-18

### New Features

#### 1. AI voice assistant powered by DeepSeek

The robot integrates the DeepSeek API as an independent voice assistant (wake phrase: `你好小图`), coexisting with closed ecosystems such as Xiaomi XiaoAI.

- `voice_agent.py` — Main assistant: recording → ASR → DeepSeek conversation → local memory → TTS → speaker playback; supports `--once`/`--text` modes.
- `memory_store.py` — Local SQLite memory store (three tables: conversation history, user profile, semantic facts; Chinese retrieval uses LIKE substring matching).
- `config.json` — Configuration template containing the DeepSeek API key; **do not commit it**.
- `deploy_voice_agent.sh` — One-click deployment to the control box.

**Key design:**
- DeepSeek controls the body through **function calling** (`play_motion`/`read_pose`/`reset_motion` via the motion_main socket); asking for the Subject Three dance makes the robot dance.
- Memory persists between sessions (a new instance can still remember a user's name, for example Xiao Ming).
- Microphone/speaker: control box card2 (Yundea A31-1 USB, 16 kHz mono recording).

#### 2. Web console AI conversation panel

`figurobot-console.html` adds an AI Chat card with conversation bubbles, text input and a microphone button (browser Web Speech API).

Pipeline: web page → bridge `/api/chat` → adb → control box `voice_agent --once` → DeepSeek + memory → reply + motion + TTS.

#### 3. Three-level adaptive real-time pose readback

- Backend `robot_bridge.py`: `read_pose(fast)` uses PING for online/error status + **one SYNC_READ for all positions** (one frame read all 27 servos in testing) + individual READ fallback for missed responses. New `fast` mode skips PING.
- Frontend: real-time toggle in the pose panel adapts between off, 1 s (idle), and 2.5 s (motion playback, to avoid serial contention with motion_main).

### Troubleshooting and Fixes

#### 1. Abnormal servo state (primary issue resolved by full power cycle)

**Symptoms:** All 27 servos reported undefined error `0x10`, motion was unresponsive, and communication later became garbled (PING responded but data was corrupted).

**Investigation:**
- Confirmed that `0x10` was never officially defined (both the official demo and compiled motion_main `_ERROR_NAMES` define only 0x01–0x07).
- Ruled out hypotheses involving battery charge, incorrect commands and chip damage.

**Root cause:** The servos remained in an abnormal state for a long time (accumulating `0x10`), with communication gradually deteriorating.

**Resolution:** **Completely disconnect power from the entire robot**, including the servos. Their internal state reset, `0x10` cleared to `00`, and all 27 servos recovered. Restarting only the control box or reconnecting USB was ineffective.

#### 2. Disk full (log flooding)

The 12G root partition reached 100% due to uncontrolled log flooding:
- `kern.log` repeated `rkisp...Not active sensor` (inactive camera sensor; endless kernel errors, 6.69 million lines).
- `syslog` repeated `Too many open files` (motion_main file descriptor exhaustion, 25 million lines).

Clearing the flooded logs freed approximately 7.7G. **Note:** The underlying camera error remains unresolved; logs will grow again.

#### 3. motion_main crash

The full disk left `~/.config/ticos/session_config` as an empty, zero-byte file → ticos_client `json.load` crashed. Repaired.

#### 4. Incorrect pid.yaml path

motion_main config.json `pid_yaml_path` pointed to a nonexistent path; repaired using a symlink.

### Outstanding Issues

1. **Camera error flood:** `rkisp-vir0: rkisp_enum_frameintervals Not active sensor` (camera sensor inactive; repeated opens of `/dev/video4` trigger it). Disable camera polling or repair camera hardware to prevent recurring disk exhaustion.
2. **motion_main fd exhaustion:** `Too many open files` (socket.accept fails); soft limit 1024, related to repeated socket connections.
3. **Robot microphone ASR:** Microphone hardware confirmed working (pulseaudio recording normal), but ASR (sherpa-onnx) is not integrated; browser Web Speech API temporarily substitutes for voice input.

### Technical Notes

- **SYNC_READ acceleration:** One broadcast frame reads all 27 servo positions rather than individual READs (saves approximately 26 transmissions).
- **Serial node drift:** `/dev/ttyACM` numbers can change after reconnection; use stable `/dev/serial/by-id/` names.
- **One-way motion_main socket:** Commands such as `:Play` are fire-and-forget with no acknowledgment; an empty bridge response is normal.
- **Independent robot microphone:** card2 = Yundea A31-1 USB audio card; record through pulseaudio (`arecord -D pulse`), as direct `plughw:2,0` access is occupied.
