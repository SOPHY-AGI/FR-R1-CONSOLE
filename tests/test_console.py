import json
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
from pathlib import Path
from unittest.mock import patch
from http.server import ThreadingHTTPServer

import robot_bridge
from fr_r1 import NAMES, packet, standing


class ConsoleTests(unittest.TestCase):
    def test_simulation_api_and_hardware_rejection(self):
        with tempfile.TemporaryDirectory() as folder:
            with patch.object(robot_bridge, "OUTPUT", Path(folder) / "pose.json"):
                with ThreadingHTTPServer(("127.0.0.1", 0), robot_bridge.Handler) as server:
                    thread = threading.Thread(target=server.serve_forever, daemon=True)
                    thread.start()
                    base = f"http://127.0.0.1:{server.server_port}"
                    try:
                        pose = packet(standing(), "test")
                        request = urllib.request.Request(
                            base + "/api/pose", data=json.dumps(pose).encode(),
                            headers={"Content-Type": "application/json"}, method="POST")
                        with urllib.request.urlopen(request, timeout=3) as response:
                            self.assertEqual(json.load(response), pose)
                        with urllib.request.urlopen(base + "/api/state", timeout=3) as response:
                            state = json.load(response)
                        self.assertEqual(state["pose"], pose)
                        self.assertEqual(len(state["points"]), 28)
                        self.assertEqual(set(state["pose"]["positions_rad"]), set(NAMES))
                        request = urllib.request.Request(base + "/api/joint/write",
                                                         data=b"{}", method="POST")
                        with self.assertRaises(urllib.error.HTTPError) as error:
                            urllib.request.urlopen(request, timeout=3)
                        self.assertEqual(error.exception.code, 403)
                    finally:
                        server.shutdown()
                        thread.join(timeout=3)
