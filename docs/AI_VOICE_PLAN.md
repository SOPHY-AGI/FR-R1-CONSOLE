# Figurobot Voice AI Integration Technical Plan

> Goals: (1) integrate the DeepSeek API; (2) build a local memory store on the control box; (3) enable voice conversation through its audio card; (4) integrate the Xiaomi smart speaker ecosystem.
> Date: 2026-08-18

---

## 0. Current State (Verified in Testing)

| Item | Current state |
|---|---|
| Control box | Rockchip RK3xxx, Ubuntu 20.04 aarch64, user `lckfb` |
| **Audio cards** | Three: `card0`=rk809 onboard codec; `card1`=HDMI; **`card2`=Yundea A31-1 USB (robot microphone + speaker, configured as default)** |
| Microphone | `card2` capture: **16 kHz mono S16_LE** (standard speech recognition sample rate) |
| Speaker | `card2` playback: 48 kHz stereo S16_LE |
| Audio playback | motion_main uses `ffplay` for mp3/aac; `aplay`/`arecord` and `pulseaudio`+`pactl` are available |
| Existing AI | `app_config.json` contains `"llm_type": "ticos"`, the official Ticos Agent cloud service |
| AI architecture | motion_main starts/stops `ticos-agent` through `start_ticos`/`stop_ticos`; `ticos_client` connects remotely via WebSocket and supports `input_audio` / `response.audio_transcript.delta` / `model.enable_memory_generation` |
| Motion control | Unix socket `/tmp/motion_main_socket`, `:Play <motion_name> <frame_rate>`, 105 built-in motions |
| Existing bridge | PC-side `robot_bridge.py` (port 8888, adb→HTTP), web console `figurobot-console.html` |

**Key conclusion:** The robot already has **the microphone, speaker, audio playback and AI conversation framework**. The current AI uses the official Ticos cloud service; the objective is to replace the Ticos AI backend with DeepSeek and add a local memory store.

---

## 1. Overall Architecture

```
                 ┌─────────────────────────────────────────────┐
                 │       Control box (Ubuntu aarch64)           │
                 │                                               │
  Mic (card2) ──► ASR ──► DeepSeek API ──► Text reply             │
  16 kHz input        │         ▲                │              │
                      │         │                ▼                │
                      │    Memory (SQLite/vector) TTS ──► Speaker (card2)
                      │         ▲                │   48 kHz output
                      │         └────────────────┘                │
                      │          Retrieve/write memory          │
                      └───────────────┬───────────────────────────┘
                                      │ function calling (tools)
                                      ▼
                            motion_main socket ──► Playback/pose/reset
```

Clear layers separate two responsibilities:
1. **Conversation brain** (new `voice_agent.py`, running on the control box): ASR → DeepSeek → memory → TTS.
2. **Body** (reuse motion_main): the conversation layer uses function calling so DeepSeek decides when to play a motion.

---

## 2. Audio Control (Existing, Reuse Directly)

The control box audio card has been confirmed functional; no hardware modifications are needed:

```bash
# Recording test (microphone, 16 kHz mono)
arecord -D plughw:2,0 -f S16_LE -r 16000 -c 1 -d 3 /tmp/test.wav

# Playback test (speaker, 48 kHz)
aplay -D plughw:2,0 /tmp/test.wav

# Through pulseaudio (Yundea is already the default audio card)
pactl set-default-sink alsa_output.usb-Yundea_Technology_Yundea_A31-1-*.analog-stereo
pactl set-default-source alsa_input.usb-Yundea_Technology_Yundea_A31-1-*.mono-fallback
```

**Note:** Motion music and spoken replies share the same audio card. Implement mutual exclusion in `voice_agent`: stop the motion with the documented `:Play` mechanism before TTS playback, or schedule playback separately.

---

## 3. DeepSeek API Integration

DeepSeek provides an **OpenAI-compatible interface**. The two models considered in this plan:

| Model | Purpose |
|---|---|
| `deepseek-chat` (V3) | Everyday conversation and tool calling; low latency (primary conversation model) |
| `deepseek-reasoner` (R1) | Complex reasoning; slower and more expensive (optional) |

### 3.1 Basic Integration (Python)

```python
import os
from openai import OpenAI

client = OpenAI(
    api_key=os.environ["DEEPSEEK_API_KEY"],
    base_url="https://api.deepseek.com",
)

def chat(messages, tools=None):
    resp = client.chat.completions.create(
        model="deepseek-chat",
        messages=messages,
        tools=tools,            # Function calling lets DeepSeek control the robot
        stream=False,
    )
    return resp.choices[0].message
```

### 3.2 Key Point: DeepSeek Has No Voice Interface

In this design, DeepSeek provides **text only** (chat completions + function calling), without an ASR/TTS/Realtime voice interface. Assemble the voice pipeline separately:

```
Microphone → [ASR] → Text → DeepSeek → Text → [TTS] → Speaker
```

See section 5 for ASR and TTS options.

### 3.3 Controlling the Robot with DeepSeek Function Calling

Define tools that let DeepSeek request dancing, waving, resetting and reading poses. The example below retains its original Chinese tool descriptions and motion-name examples for compatibility with the documented Chinese-language system:

```python
TOOLS = [
    {"type": "function", "function": {
        "name": "play_motion",
        "description": "让机器人播放一个动作，如跳舞、挥手",
        "parameters": {
            "type": "object",
            "properties": {
                "name": {"type": "string", "description": "动作名，如 挥手1、科目三"},
                "frame_rate": {"type": "integer", "description": "帧率，默认 30"}
            },
            "required": ["name"]
        }
    }},
    {"type": "function", "function": {
        "name": "read_pose",
        "description": "读取机器人当前关节姿态",
        "parameters": {"type": "object", "properties": {}}
    }},
]
```

When `tool_calls` are received, execute them through the `robot_bridge.py` HTTP API or directly through socket commands, then return the results to DeepSeek.

---

## 4. Local Memory Store

### 4.1 Design Goals

Persist three kinds of information across sessions:

1. **Conversation history** — Most recent N turns, for continuity of context.
2. **User profile** — Name, preferences, common commands (long-term).
3. **Semantic memory** — Key facts (e.g., a user requested a wave the next time they meet), retrievable across sessions.

### 4.2 Technology Selection (Recommended Combination)

| Type | Approach | Rationale |
|---|---|---|
| Structured storage | **SQLite** (built into control box, no additional dependencies) | Store profiles, conversation summaries, fact triples |
| Semantic retrieval | **SQLite + FTS5 full-text index** or **chromadb vector database** | Start with FTS5 at no cost; add vector database + local embedding model when semantic understanding is required |
| Storage location | `/userdata/data/robot_memory/` | Alongside other control box data, persistent across system sessions |

### 4.3 Database Schema (Initial Version)

```sql
CREATE TABLE conversation (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    ts  TEXT DEFAULT (datetime('now','localtime')),
    role TEXT,          -- user / assistant / system
    content TEXT
);

CREATE TABLE profile (
    key   TEXT PRIMARY KEY,   -- e.g. user_name, user_city
    value TEXT
);

CREATE TABLE facts (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    ts  TEXT,
    fact TEXT,          -- Triple or natural-language fact
    UNIQUE(fact)
);

-- FTS5 full-text index, supporting semantic keyword retrieval
CREATE VIRTUAL TABLE facts_fts USING fts5(fact);
```

### 4.4 Memory Injection Strategy

Before each turn, retrieve relevant memory and insert it into the system prompt. The original Chinese prompt below is retained as a behavioral example:

```python
def build_system_prompt():
    profile = load_profile()          # User profile
    facts   = retrieve_facts(query)   # Semantic memory (FTS5 or vector retrieval)
    recent  = load_recent_history()   # Recent conversation
    return f"""你是 Figurobot 机器人。
用户信息：{profile}
相关记忆：{facts}
请自然、简短地回应用户。"""
```

After each turn, use DeepSeek to extract facts worth remembering (`memory_generation`) and insert them into the `facts` table.

---

## 5. Voice Conversation Pipeline (ASR + TTS Selection)

### 5.1 ASR (Speech to Text)

| Option | Advantages and disadvantages | Recommendation |
|---|---|---|
| **Local sherpa-onnx / whisper.cpp** | Offline, free, private; runs on aarch64 but CPU-intensive | **First choice** (robot should support offline use) |
| Cloud (iFlytek/Baidu/Tencent ASR) | High recognition accuracy; requires Internet access, API key and payment | Alternative |
| Xiaomi XiaoAI ASR | Open platform available | Only for the XiaoAI integration route |

**Recommendation:** Streaming Chinese ASR with `sherpa-onnx`, approximately 100 MB model; official precompiled aarch64 packages are available. The 16 kHz mono microphone matches the default input.

### 5.2 TTS (Text to Speech)

| Option | Advantages and disadvantages | Recommendation |
|---|---|---|
| **edge-tts** (free Microsoft service) | Free, good audio quality, natural Chinese speech; requires Internet | **First choice** (control box must be online) |
| Local piper / sherpa-onnx TTS | Offline; average Chinese voice quality | Alternative |
| iFlytek / Alibaba Cloud TTS | Highest audio quality; paid | When high-quality audio is needed |

**Recommendation:** `edge-tts`, install using `pip install edge-tts`, generate mp3 and play with `ffplay` (same playback method as motion_main).

### 5.3 Complete Conversation Loop

```python
import subprocess, edge_tts

def voice_loop():
    while True:
        # 1. Record audio (16 kHz microphone)
        subprocess.run(["arecord", "-D", "plughw:2,0", "-f", "S16_LE",
                        "-r", "16000", "-c", "1", "-d", "5", "/tmp/input.wav"])
        # 2. ASR transcription
        text = asr_transcribe("/tmp/input.wav")       # sherpa-onnx
        # 3. DeepSeek conversation with memory and tools
        reply, tool_calls = chat_with_memory(text)
        # 4. Execute motions for any tool calls
        for tc in tool_calls:
            run_tool(tc)                              # Send motion playback through socket
        # 5. TTS synthesis and playback
        await edge_tts.Communicate(reply, "zh-CN-XiaoxiaoNeural").save("/tmp/reply.mp3")
        subprocess.run(["ffplay", "-nodisp", "-autoexit", "/tmp/reply.mp3"])
```

---

## 6. Implementation Steps (Phased)

### Phase A: Verify the Audio Pipeline (Partially Complete)
- [x] Confirm card2 microphone and speaker are functional.
- [ ] Test `arecord` recording and `aplay` playback round trip.

### Phase B: DeepSeek Text Conversation + Memory Store (Control Box)
1. Install Python dependencies on the control box: `pip install openai edge-tts`.
2. Write `voice_agent.py`: DeepSeek conversation + SQLite memory (sections 3 and 4).
3. Implement text-in/text-out conversation first; test locally with curl on the control box.

### Phase C: Voice Integration (ASR + TTS)
1. Install `sherpa-onnx` (ASR) + `edge-tts` (TTS).
2. Connect the entire recording → ASR → DeepSeek → TTS → playback pipeline.
3. Add a wake phrase (e.g. the original `你好小图`) to trigger recording instead of continuous recording.

### Phase D: Body Control through Function Calling
1. Define motion tools for DeepSeek (section 3.3).
2. Execute tools through `/tmp/motion_main_socket` using `:Play`.
3. Implement the workflow where asking for the Subject Three dance makes the robot dance.

### Phase E: Xiaomi Speaker Integration (See Section 7, Choose an Approach)

---

## 7. Xiaomi Smart Speaker / XiaoAI Integration

### 7.1 Integration Boundaries

> **Third-party hardware cannot directly become XiaoAI.** XiaoAI is Xiaomi's closed voice assistant brand and cannot be installed on another robot. Two primary integration routes are feasible:

### Option 1: Let XiaoAI Control the Robot (Recommended, Officially Supported)

Register Figurobot as a **Xiaomi IoT platform** device. A user can then ask the XiaoAI speaker to make the robot dance; XiaoAI interprets the request and sends a command to the robot.

**Procedure:**
1. Register a Xiaomi enterprise developer account: https://iot.mi.com
2. Create a product (select a smart robot or similar category).
3. Choose an integration method:
   - **Cloud-to-cloud** (for Figurobot with existing cloud capabilities): implement Xiaomi IoT OAuth and device control API.
   - **Local direct connection** (Xiaomi module/SDK): integrate the Xiaomi SDK on the control box.
4. Define device capabilities (e.g. play motion, with motion name as parameter).
5. Certify and publish; users can bind the device in Mi Home and use XiaoAI voice control.

**Key point:** This is primarily a **manufacturer-side** process (registration, certification). Cloud-to-cloud requires a publicly reachable Figurobot cloud endpoint; local direct connection requires the Xiaomi SDK on the control box (aarch64 compatibility must be verified).

### Option 2: Robot as an Independent Voice Assistant (DeepSeek, Independent of Xiaomi)

This is the system described in sections 3–6. The robot has its own wake phrase (e.g. `你好小图`), model (DeepSeek) and memory. It and the XiaoAI speaker are **two independent devices** that can coexist without replacing each other.

### Option 3 (Advanced): Home Assistant as an Intermediary

To use DeepSeek while including the Xiaomi speaker, **Home Assistant + Xiaomi Miot Auto** can act as a middleware layer: Xiaomi speaker commands → HA → robot; robot state → HA → Mi Home. This is an advanced approach for later development.

---

## 8. Risks and Considerations

| Risk | Description | Mitigation |
|---|---|---|
| **Audio contention** | Motion music and voice replies share card2 | Stop motion before voice_agent playback, or use a mutex |
| **DeepSeek lacks voice interfaces** | Separate ASR/TTS required; longer pipeline and higher latency | Streaming ASR + concise replies |
| **Control box performance** | Local ASR (whisper/sherpa) consumes CPU; aarch64 may struggle | Prefer lightweight sherpa-onnx; use cloud ASR if necessary |
| **Internet dependency** | DeepSeek and edge-tts both require Internet | Accept online operation (robot has Wi-Fi) |
| **Memory privacy** | Conversation stored in local SQLite | Keep memory local and avoid external transfer |
| **Xiaomi integration requirements** | IoT platform requires enterprise developer and product certification | For personal projects use option 2; for official XiaoAI control use option 1 |
| **Potential fd leaks** | motion_main previously reported `Too many open files` 150,000 times | Close agent sockets after use; monitor for the error |

---

## 9. Deliverables

| File | Description |
|---|---|
| `voice_agent.py` | New: control box conversation brain (ASR→DeepSeek→memory→TTS→playback) |
| `memory_store.py` | New: SQLite memory wrapper |
| `robot_bridge.py` | Extend: expose `/api/chat` and `/api/motion` for voice_agent |
| `figurobot-console.html` | Optional: voice conversation panel (conversation flow + memory) |
| This file | Technical plan, synchronized with code |

---

## 10. Recommended Next Steps

In priority order:
1. **Phase B first** (DeepSeek text conversation + memory) — highest value, lowest risk; test on PC before moving to control box.
2. **Phase C next** (voice pipeline) — enable the robot to speak.
3. **Phase D** (function calling) — enable conversation-driven motion, closing the voice-to-motion loop.
4. **Phase E** (Xiaomi integration) — consider last, after deciding between XiaoAI control and an independent assistant.
