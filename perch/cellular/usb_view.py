"""View the XIAO camera over USB at http://127.0.0.1:8765/ (requires pyserial)."""
import argparse
import base64
import binascii
import re
import json
from urllib.parse import urlsplit, parse_qs
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
import secrets
import threading
import time

import serial
from serial.tools.list_ports import comports


class Camera:
    def __init__(self, port, device_id):
        self.port = port
        self.device_id = device_id
        self.connection = None
        self.lock = threading.Lock()
        self.last_use = 0

    def open(self):
        devices = [p for p in comports() if (p.vid, p.pid) == (0x303a, 0x1001)]
        device = next((p for p in devices if (
            p.serial_number == self.device_id if self.device_id else p.device == self.port)), None)
        if device is None:
            raise OSError("XIAO is disconnected")
        self.device_id = device.serial_number
        connection = serial.Serial(port=None, baudrate=115200, timeout=.08, write_timeout=.5)
        connection.dtr = connection.rts = False
        connection.port = device.device
        connection.open()
        self.connection = connection

    def close(self):
        if self.connection is not None:
            self.connection.close()
            self.connection = None

    def release_idle(self):
        if self.lock.acquire(blocking=False):
            try:
                if time.monotonic() - self.last_use > 3:
                    self.close()
            finally:
                self.lock.release()

    def frame(self, command=b'VIEW', key=b''):
        with self.lock:
            try:
                if self.connection is None:
                    self.open()
                return self.read_frame(command, key)
            except (OSError, ValueError):
                self.close()
                raise
            finally:
                self.last_use = time.monotonic()

    def read_frame(self, command=b'VIEW', key=b''):
        port = self.connection
        token = secrets.token_hex(4).encode("ascii")
        marker = b"@BIRDFRAME " + token + b" "
        candidate_marker = b"@BIRDCANDIDATE " + token + b" "
        candidate = -1.0
        port.reset_input_buffer()
        port.write(command + b" " + token + (b" " + key if key else b"") + b"\n")
        data = bytearray()
        deadline = time.monotonic() + (1.25 if command == b"STAT" else 3.5)
        while time.monotonic() < deadline and len(data) < 280000:
            data.extend(port.read(min(8192, port.in_waiting or 1)))
            while (end := data.find(b"\n")) >= 0:
                line = data[:end].rstrip(b"\r")
                del data[:end + 1]
                if line == b"@BIRDMISS " + token:
                    return None
                if command == b"STAT" and line.startswith(b"@BIRDSTATUS " + token + b" "):
                    body = line.split(b" ", 2)[2]
                    if json.loads(body).get("v") != 2:
                        raise ValueError("Unknown portal status")
                    return body
                if line.startswith(candidate_marker):
                    candidate = float(line[len(candidate_marker):])
                    continue
                if not line.startswith(marker):
                    continue
                size, crc, age, score, payload = line[len(marker):].split(b" ", 4)
                jpeg = base64.b64decode(payload, validate=True)
                if len(jpeg) != int(size) or binascii.crc32(jpeg) != int(crc, 16):
                    raise ValueError("Incomplete camera frame")
                return jpeg, int(age), float(score), candidate
        raise TimeoutError("Camera frame timed out")


class Viewer(ThreadingHTTPServer):
    def service_actions(self):
        self.camera.release_idle()


class Page(BaseHTTPRequestHandler):
    def do_GET(self):
        if self.headers.get("Sec-Fetch-Site") == "cross-site" and self.path != "/":
            self.send_error(403)
            return
        if self.path == "/":
            self.send_content("text/html; charset=utf-8", self.server.page)
        elif self.path == "/status":
            try:
                body = self.server.camera.frame(b"STAT")
            except (OSError, ValueError):
                self.send_error(503, "Status unavailable")
                return
            self.send_content("application/json", body)
        elif urlsplit(self.path).path in ("/bird.jpg", "/transfer.jpg"):
            parts = urlsplit(self.path)
            key = parse_qs(parts.query).get("v", [""])[0]
            hit = parts.path == "/bird.jpg"
            if not re.fullmatch(r"[0-9a-f]{8}" if hit else r"[0-9a-f]{8}-[0-9a-f]{8}", key):
                self.send_error(400)
                return
            try:
                photo = self.server.camera.frame(b"LAST" if hit else b"SHOT", key.encode("ascii"))
            except (OSError, ValueError):
                self.send_error(503, "Snapshot unavailable")
                return
            if not photo:
                self.send_error(404)
                return
            self.send_content("image/jpeg", photo[0])
        elif self.path == "/frame.jpg":
            try:
                jpeg, age, score, candidate = self.server.camera.frame()
            except (OSError, ValueError):
                self.send_error(503, "Waiting for XIAO USB")
                return
            self.send_content("image/jpeg", jpeg, {"X-Bird-Age": str(age), "X-Bird-Score": str(score),
                                                   "X-Bird-Candidate": str(candidate)})
        else:
            self.send_error(404)

    def send_content(self, kind, body, headers=None):
        self.send_response(200)
        self.send_header("Content-Type", kind)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("Cross-Origin-Resource-Policy", "same-origin")
        for name, value in (headers or {}).items():
            self.send_header(name, value)
        self.end_headers()
        try:
            self.wfile.write(body)
        except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError):
            pass

    def log_message(self, format, *args):
        pass


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", required=True, help="XIAO serial port")
    parser.add_argument("--device-id", help="USB serial number, survives port renumbering")
    parser.add_argument("--listen-port", type=int, default=8765)
    args = parser.parse_args()
    with Viewer(("127.0.0.1", args.listen_port), Page) as server:
        server.camera = Camera(args.port, args.device_id)
        server.page = (Path(__file__).parent / "main" / "preview.html").read_bytes()
        print(f"USB camera: http://127.0.0.1:{args.listen_port}/", flush=True)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass
        finally:
            server.camera.close()
