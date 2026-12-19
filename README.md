# FR-R1-CONSOLE

Local control surface for the official FR-R1 reference design. Replaces the legacy Figurobot console skeleton and prototype hardware assumptions with the manufacturer model. Simulation only.

## Run

```sh
python robot_bridge.py
```

Open http://127.0.0.1:8888. The browser presents all 27 manufacturer joints with their actual angle bounds, front/side FK previews, standing and zero presets, and JSON pose import/export. The standard-library server is bound to localhost; no ADB, hardware or network dependencies are needed.

The simulation API is GET /api/spec, /api/status, /api/pose, /api/kinematics and /api/state; POST /api/pose accepts validated FR-R1 pose packets and writes data/fr-r1-pose.json. All hardware endpoints are unavailable. MIMIC may publish packets using --console 8888. The previous physical console and voice assistant are historical material on the archive branch, not part of the FR-R1 target. Upstream reference: [figurobot-console](https://github.com/donghuixin/figurobot-console).

## Manufacturer model and pose contract

The reference is pinned to [SOPHY-AGI/FR-R1 @ 396383b](https://github.com/SOPHY-AGI/FR-R1/tree/396383ba58f9a6c4532922c023bce26d6a616b64). See [reference/fr-r1](reference/fr-r1/README.md). The active code loads the manufacturer JSON directly. Joint order is left leg (6), right leg (6), torso (3), left arm (5), right arm (5), head (2). Pose packets contain all 27 canonical joint names, in radians, and the exact source revision. No electrical ID or tick assumption is used.

Physical control is intentionally unavailable pending the manufacturer's SDK and verified FR-R1 hardware calibration. The former prototype-oriented implementation is preserved on the [archive/legacy-figurobot](https://github.com/SOPHY-AGI/FR-R1-CONSOLE/tree/archive/legacy-figurobot) branch for historical reference, not as a supported target.

## Actual mesh preview (optional)

Install MuJoCo and clone the pinned FR-R1 reference with its mesh assets (Git LFS may be required). Run:

```sh
pip install mujoco
python fr_r1_viewer.py --mjcf ../FR-R1/robots/FR-R1/mjcf/FR-R1.xml --pose data/fr-r1-pose.json
```

The viewer verifies the canonical names, axes, limits and simulation indices before applying poses. It uses forward kinematics, not physical control or dynamic rehearsal.

## Tests

```sh
python -m unittest discover -s tests
```
