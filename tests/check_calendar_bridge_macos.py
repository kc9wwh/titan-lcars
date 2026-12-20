#!/usr/bin/env python3
"""Compile the macOS Calendar Bridge and smoke-test native-messaging framing.

macOS only; prints a skip message and exits 0 on other platforms or when
swiftc is unavailable. Uses a temporary Unix socket via TITAN_CAL_SOCKET; no
Calendar permission prompt and no real EventKit access are needed.
"""
import json
import os
import shutil
import socket
import struct
import subprocess
import sys
import tempfile
import threading
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / "macos/calendar-bridge/TitanCalendarBridge.swift"


def frame(obj):
    data = json.dumps(obj).encode()
    return struct.pack("<I", len(data)) + data


def read_frame(stream):
    header = stream.read(4)
    if len(header) != 4:
        return None
    length = struct.unpack("<I", header)[0]
    return json.loads(stream.read(length))


def main():
    if sys.platform != "darwin":
        print("calendar bridge check: skipped (not macOS)")
        return 0
    swiftc = shutil.which("swiftc")
    if not swiftc:
        print("calendar bridge check: skipped (swiftc not installed)")
        return 0
    with tempfile.TemporaryDirectory(prefix="titan-bridge-") as folder:
        binary = Path(folder) / "TitanCalendarBridge"
        subprocess.run([swiftc, "-O", "-framework", "EventKit", "-framework", "Foundation",
                        str(SOURCE), "-o", str(binary)], check=True)
        # Socket path must stay under the 104-byte sun_path limit.
        sock_path = os.path.join(folder, "s.sock")
        if len(sock_path.encode()) >= 104:
            sock_path = "/tmp/titan-cal-test-%d.sock" % os.getpid()
        server = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        server.bind(sock_path)
        server.listen(1)
        server.settimeout(10)
        seen = {}

        def serve():
            try:
                conn, _ = server.accept()
                conn.settimeout(10)
                line = b""
                while not line.endswith(b"\n"):
                    chunk = conn.recv(4096)
                    if not chunk:
                        break
                    line += chunk
                seen["request"] = json.loads(line)
                conn.sendall(json.dumps({"ok": True, "code": "ok"}).encode() + b"\n")
                conn.close()
            except Exception as exc:  # pragma: no cover - diagnostic path
                seen["error"] = repr(exc)

        thread = threading.Thread(target=serve, daemon=True)
        thread.start()
        env = dict(os.environ, TITAN_CAL_SOCKET=sock_path)
        payload = frame({"v": 1, "cmd": "status"})
        result = subprocess.run([str(binary), "--native-host"], input=payload,
                                capture_output=True, env=env, timeout=15)
        thread.join(timeout=10)
        server.close()
        try:
            os.unlink(sock_path)
        except OSError:
            pass
        assert result.returncode == 0, result.stderr
        assert seen.get("request") == {"v": 1, "cmd": "status"}, seen
        header = result.stdout[:4]
        assert len(header) == 4, result.stdout
        length = struct.unpack("<I", header)[0]
        reply = json.loads(result.stdout[4:4 + length])
        assert reply == {"ok": True, "code": "ok"}, reply
        # Missing bridge socket: graceful framed error, no crash.
        missing = subprocess.run([str(binary), "--native-host"],
                                 input=frame({"v": 1, "cmd": "status"}),
                                 capture_output=True,
                                 env=dict(os.environ, TITAN_CAL_SOCKET=os.path.join(folder, "missing.sock")),
                                 timeout=15)
        assert missing.returncode == 0, missing.stderr
        mlen = struct.unpack("<I", missing.stdout[:4])[0]
        merr = json.loads(missing.stdout[4:4 + mlen])
        assert merr.get("ok") is False and merr.get("code") == "bridge_unavailable", merr
    print("calendar bridge check: compile and framing passed")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
