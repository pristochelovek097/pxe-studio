"""UDP listener for Linux netconsole (kernel log over UDP)."""

from __future__ import annotations

import socket
import threading
import time
from collections import deque


class NetconsoleServer:
    def __init__(self, port: int = 6666, on_line=None, maxlen: int = 500):
        self.port = int(port)
        self.on_line = on_line
        self.lines: deque[dict] = deque(maxlen=maxlen)
        self._lock = threading.Lock()
        self._sock: socket.socket | None = None
        self._thread: threading.Thread | None = None
        self._stop = threading.Event()
        self.running = False
        self.error = ""
        self.bound_port = 0

    def start(self) -> bool:
        if self.running:
            return True
        self.error = ""
        s = None
        try:
            s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
            s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            s.bind(("0.0.0.0", self.port))
            s.settimeout(0.5)
            self.bound_port = s.getsockname()[1]
            self._sock = s
        except Exception as e:  # noqa: BLE001
            self.error = str(e)
            try:
                s.close()
            except Exception:
                pass
            return False
        self._stop.clear()
        self.running = True
        self._thread = threading.Thread(target=self._loop, name="netconsole", daemon=True)
        self._thread.start()
        return True

    @staticmethod
    def parse(data: bytes) -> str:
        txt = data.decode("utf-8", "replace").strip("\r\n\x00")
        # Linux netconsole: <level>,<seq>,<timestamp>,<device>,<message>
        parts = txt.split(",", 4)
        if len(parts) == 5 and parts[0].strip().isdigit():
            return parts[4]
        return txt

    def _loop(self) -> None:
        while not self._stop.is_set():
            try:
                data, addr = self._sock.recvfrom(65535)
            except socket.timeout:
                continue
            except OSError:
                break
            if not data:
                continue
            text = self.parse(data)
            if not text:
                continue
            line = {"t": time.time(), "ip": addr[0], "text": text[:2000]}
            with self._lock:
                self.lines.append(line)
            if self.on_line is not None:
                try:
                    self.on_line(line)
                except Exception:
                    pass

    def snapshot(self) -> list[dict]:
        with self._lock:
            return list(self.lines)

    def clear(self) -> None:
        with self._lock:
            self.lines.clear()

    def stop(self) -> None:
        self._stop.set()
        if self._sock is not None:
            try:
                self._sock.close()
            except Exception:
                pass
            self._sock = None
        self.running = False
