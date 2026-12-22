"""Read-only TFTP server (RFC 1350 + options RFC 2347/2348/2349).

Serves the TFTP root directory; each RRQ is handled in its own thread with
its own ephemeral UDP socket (the TFTP transfer identifier).
"""

from __future__ import annotations

import os
import socket
import struct
import threading
import time

OP_RRQ = 1
OP_WRQ = 2
OP_DATA = 3
OP_ACK = 4
OP_ERROR = 5
OP_OACK = 6

ERR_UNDEFINED = 0
ERR_NOT_FOUND = 1
ERR_ACCESS = 2
ERR_ILLEGAL = 4
ERR_UNKNOWN_TID = 5


class TftpError(Exception):
    def __init__(self, code: int, message: str):
        super().__init__(message)
        self.code = code
        self.message = message


def _error_packet(code: int, message: str) -> bytes:
    return struct.pack("!HH", OP_ERROR, code) + message.encode("ascii", "replace")[:200] + b"\x00"


def parse_request(data: bytes) -> tuple[int, str, str, list[tuple[str, bytes]]]:
    if len(data) < 4:
        raise ValueError("short packet")
    opcode = struct.unpack("!H", data[:2])[0]
    i = 2

    def next_str() -> bytes:
        nonlocal i
        if i >= len(data):
            return b""
        j = data.find(b"\x00", i)
        if j == -1:
            j = len(data)
        s = data[i:j]
        i = j + 1
        return s

    filename = next_str().decode("utf-8", "replace")
    mode = next_str().decode("ascii", "replace").lower()
    opts: list[tuple[str, bytes]] = []
    while i < len(data):
        key = next_str()
        if not key:
            break
        val = next_str()
        opts.append((key.decode("ascii", "replace").lower(), val))
    return opcode, filename, mode, opts


class TFTPServer(threading.Thread):
    def __init__(
        self,
        root_provider,
        host: str = "0.0.0.0",
        port: int = 69,
        on_request=None,
        on_complete=None,
        blksize_max: int = 1468,
        default_timeout: float = 2.0,
    ):
        super().__init__(daemon=True, name="pxe-tftp")
        self.root_provider = root_provider
        self.host = host
        self.port = port
        self.on_request = on_request or (lambda ip, name: None)
        self.on_complete = on_complete or (lambda *a: None)
        self.blksize_max = blksize_max
        self.default_timeout = default_timeout
        self.sock: socket.socket | None = None
        self.bound_port: int | None = None
        self._stop = threading.Event()

    # -- lifecycle ---------------------------------------------------------

    def bind(self) -> None:
        sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        try:
            sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            sock.bind((self.host, self.port))
        except Exception:
            sock.close()
            raise
        self.sock = sock
        self.bound_port = sock.getsockname()[1]

    def stop(self) -> None:
        self._stop.set()
        if self.sock:
            try:
                self.sock.close()
            except OSError:
                pass

    def run(self) -> None:
        sock = self.sock
        if sock is None:
            return
        while not self._stop.is_set():
            try:
                data, addr = sock.recvfrom(65535)
            except OSError:
                if self._stop.is_set():
                    break
                continue
            if len(data) < 4:
                continue
            try:
                opcode = struct.unpack("!H", data[:2])[0]
            except struct.error:
                continue
            if opcode == OP_RRQ:
                t = threading.Thread(target=self._handle_rrq_safe, args=(data, addr), daemon=True)
                t.start()
            elif opcode == OP_WRQ:
                try:
                    sock.sendto(_error_packet(ERR_ACCESS, "Read-only server"), addr)
                except OSError:
                    pass

    # -- path resolution ---------------------------------------------------

    def resolve(self, name: str) -> tuple[str, str, int]:
        """Return (real_path, normalized_name, size)."""
        if not name or "\x00" in name:
            raise TftpError(ERR_NOT_FOUND, "File not found")
        n = name.replace("\\", "/")
        while n.startswith("/"):
            n = n[1:]
        parts = []
        for part in n.split("/"):
            if part in ("", "."):
                continue
            if part == "..":
                raise TftpError(ERR_ACCESS, "Access violation")
            parts.append(part)
        if not parts:
            raise TftpError(ERR_NOT_FOUND, "File not found")
        root = os.path.realpath(self.root_provider())

        def locate(rel_parts: list[str]) -> str | None:
            candidate = os.path.join(root, *rel_parts)
            real = os.path.realpath(candidate)
            try:
                if os.path.commonpath([root, real]) != root:
                    return None
            except ValueError:
                return None
            if os.path.isfile(real):
                return real
            return None

        real = locate(parts)
        if real is None and parts[0] == "pxelinux.cfg":
            # PXELINUX asks for pxelinux.cfg/01-<mac>, then hex-IP prefixes and
            # finally pxelinux.cfg/default. Serve our single generated config
            # for every lookup so the client never has to walk the whole chain.
            real = locate(["pxelinux.cfg", "default"])
            if real is not None:
                parts = ["pxelinux.cfg", "default"]
        if real is None:
            raise TftpError(ERR_NOT_FOUND, "File not found")
        try:
            size = os.path.getsize(real)
        except OSError:
            raise TftpError(ERR_ACCESS, "Access violation")
        return real, "/".join(parts), size

    # -- transfer ----------------------------------------------------------

    def _handle_rrq_safe(self, data: bytes, addr: tuple[str, int]) -> None:
        ip = addr[0]
        display = "?"
        started = time.monotonic()
        size = 0
        err: str | None = None
        sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        try:
            sock.bind(("0.0.0.0", 0))
            opcode, filename, mode, opts = parse_request(data)
            display = filename
            real, normalized, size = self.resolve(filename)
            display = normalized
            try:
                self.on_request(ip, normalized)
            except Exception:
                pass
            if mode not in ("octet", "netascii", "binary"):
                raise TftpError(ERR_ILLEGAL, "Unsupported transfer mode")

            blksize, timeout, oack = self._negotiate(opts, size)
            if oack is not None:
                sock.sendto(oack, addr)
                if not self._wait_ack(sock, addr, 0, oack, timeout, 5):
                    raise TftpError(ERR_UNDEFINED, "Transfer cancelled")
            sent = self._send_file(sock, addr, real, blksize, timeout)
            self.on_complete(ip, normalized, sent, None, time.monotonic() - started)
        except TftpError as e:
            err = e.message
            try:
                sock.sendto(_error_packet(e.code, e.message), addr)
            except OSError:
                pass
            if display != "?":
                try:
                    self.on_complete(ip, display, 0, err, time.monotonic() - started)
                except Exception:
                    pass
        except Exception as e:  # noqa: BLE001 - never crash the server
            err = str(e)
            try:
                sock.sendto(_error_packet(ERR_UNDEFINED, "Server error"), addr)
            except OSError:
                pass
            if display != "?":
                try:
                    self.on_complete(ip, display, 0, err, time.monotonic() - started)
                except Exception:
                    pass
        finally:
            sock.close()

    def _negotiate(self, opts: list[tuple[str, bytes]], size: int):
        blksize = 512
        timeout = self.default_timeout
        accepted: list[tuple[str, bytes]] = []
        for key, val in opts:
            try:
                sval = val.decode("ascii").strip()
            except UnicodeDecodeError:
                continue
            if key == "blksize":
                try:
                    n = int(sval)
                except ValueError:
                    continue
                if 8 <= n <= 65464:
                    blksize = min(n, self.blksize_max)
                    accepted.append(("blksize", str(blksize).encode()))
            elif key == "tsize":
                if sval == "0":
                    accepted.append(("tsize", str(size).encode()))
            elif key == "timeout":
                try:
                    n = int(sval)
                except ValueError:
                    continue
                if 1 <= n <= 255:
                    timeout = float(n)
                    accepted.append(("timeout", str(n).encode()))
            # windowsize is intentionally ignored: classic stop-and-wait works
            # with every PXE ROM and remains RFC-compliant.
        if not accepted:
            return blksize, timeout, None
        body = bytearray(struct.pack("!H", OP_OACK))
        for key, val in accepted:
            body += key.encode() + b"\x00" + val + b"\x00"
        return blksize, timeout, bytes(body)

    def _wait_ack(self, sock: socket.socket, addr, expected: int, packet: bytes, timeout: float, retries: int) -> bool:
        """Send packet and wait for ACK(expected), retransmitting on timeout."""
        for _ in range(retries):
            if self._stop.is_set():
                return False
            try:
                sock.sendto(packet, addr)
            except OSError:
                return False
            deadline = time.monotonic() + timeout
            while True:
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    break
                sock.settimeout(remaining)
                try:
                    resp, raddr = sock.recvfrom(2048)
                except socket.timeout:
                    break
                except OSError:
                    return False
                if raddr[0] != addr[0] or raddr[1] != addr[1]:
                    continue
                if len(resp) < 4:
                    continue
                opcode = struct.unpack("!H", resp[:2])[0]
                if opcode == OP_ERROR:
                    return False
                if opcode == OP_ACK and len(resp) >= 4:
                    block = struct.unpack("!H", resp[2:4])[0]
                    if block == (expected & 0xFFFF):
                        return True
                    if block == ((expected - 1) & 0xFFFF):
                        # Duplicate ACK for previous block: keep waiting.
                        continue
                    # ACK for something unexpected: ignore.
                    continue
        return False

    def _send_file(self, sock: socket.socket, addr, path: str, blksize: int, timeout: float) -> int:
        sent_total = 0
        block = 1
        with open(path, "rb") as f:
            while True:
                if self._stop.is_set():
                    raise TftpError(ERR_UNDEFINED, "Server shutting down")
                chunk = f.read(blksize)
                packet = struct.pack("!HH", OP_DATA, block & 0xFFFF) + chunk
                if not self._wait_ack(sock, addr, block, packet, timeout, 5):
                    raise TftpError(ERR_UNDEFINED, "Timeout waiting for ACK")
                sent_total += len(chunk)
                if len(chunk) < blksize:
                    return sent_total
                block = (block + 1) & 0xFFFF
