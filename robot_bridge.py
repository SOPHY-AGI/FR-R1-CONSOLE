"""Local FR-R1 simulation console. No ADB, serial, or real motor commands."""
import argparse
import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from fr_r1 import SPEC, link_points, packet, standing, validate_packet, write_pose

ROOT = Path(__file__).resolve().parent
STATE = packet(standing())
LOCK = threading.Lock()
OUTPUT = ROOT / "data" / "fr-r1-pose.json"


class Handler(BaseHTTPRequestHandler):
    def reply(self, status, obj):
        raw = json.dumps(obj, allow_nan=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(raw)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(raw)

    def do_GET(self):
        if self.path == "/":
            raw = (ROOT / "figurobot-console.html").read_bytes()
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(raw)))
            self.end_headers()
            self.wfile.write(raw)
        elif self.path == "/api/spec":
            self.reply(200, SPEC)
        elif self.path == "/api/pose":
            with LOCK:
                self.reply(200, STATE)
        elif self.path == "/api/status":
            self.reply(200, {"model": "FR-R1", "mode": "simulation_only",
                             "hardware_available": False})
        elif self.path == "/api/state":
            with LOCK:
                self.reply(200, {"pose": STATE, "points": link_points(STATE["positions_rad"])})
        elif self.path == "/api/kinematics":
            with LOCK:
                self.reply(200, link_points(STATE["positions_rad"]))
        else:
            self.reply(404, {"error": "Unknown simulation endpoint"})

    def do_POST(self):
        global STATE
        if self.path != "/api/pose":
            self.reply(403, {"error": "No hardware command endpoints are available"})
            return
        try:
            size = int(self.headers.get("Content-Length", "0"))
            if not 0 < size <= 65536:
                raise ValueError("Invalid body length")
            candidate = validate_packet(json.loads(self.rfile.read(size)))
            with LOCK:
                write_pose(OUTPUT, candidate)
                STATE = candidate
            self.reply(200, candidate)
        except (ValueError, TypeError, OSError) as error:
            self.reply(400, {"error": str(error)})


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, default=8888)
    args = parser.parse_args()
    write_pose(OUTPUT, STATE)
    print(f"FR-R1 simulation console: http://127.0.0.1:{args.port}")
    print("Physical control disabled; manufacturer SDK/address mapping unavailable.")
    with ThreadingHTTPServer(("127.0.0.1", args.port), Handler) as server:
        server.serve_forever()


if __name__ == "__main__":
    main()
