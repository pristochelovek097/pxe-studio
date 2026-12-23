"""Browser VM sandbox: boot a Linux menu entry in QEMU and stream its screen.

This is an optional "try it right here" mode for the web UI.  It boots a Linux
entry directly with QEMU's ``-kernel`` / ``-initrd`` (no PXE ROM required) on an
isolated user-mode network.  The guest reaches the PXE Studio HTTP server via
the slirp gateway ``10.0.2.2``, so TempOS, its NFS overlay and the iSCSI target
keep working without touching the host network configuration.

The QEMU screen is captured through QMP (``screendump``), converted from PPM to
PNG in pure Python and polled by the web UI as an image stream.  Keyboard and
USB-tablet mouse input are forwarded through QMP as well.
"""

from __future__ import annotations

import copy
import json
import os
import re
import shutil
import socket
import struct
import subprocess
import threading
import time
import zlib
from pathlib import Path

# Reserved virtual MAC for the sandbox guest (QEMU OUI).  It keeps its TempOS
# overlay separate from real computers shown in the "Компьютеры" tab.
SANDBOX_MAC = "52:54:00:53:41:4e"
DEFAULT_MEM_MB = 2304
MIN_MEM_MB = 512
MAX_MEM_MB = 16384
QMP_TIMEOUT = 8.0
SLIRP_HOST = "10.0.2.2"


class SandboxError(RuntimeError):
    """User-facing sandbox error."""


# ---------------------------------------------------------------------------
# QMP client over a UNIX socket
# ---------------------------------------------------------------------------


class _QMP:
    def __init__(self, path: str | Path, timeout: float = QMP_TIMEOUT):
        self._sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        self._sock.settimeout(timeout)
        self._sock.connect(str(path))
        self._buf = b""
        greeting = self._read_message()
        if "QMP" not in greeting:
            raise SandboxError("QEMU QMP не ответил приветствием")
        self.cmd("qmp_capabilities")

    def _read_message(self) -> dict:
        while b"\n" not in self._buf:
            chunk = self._sock.recv(65536)
            if not chunk:
                raise SandboxError("QMP-соединение закрыто")
            self._buf += chunk
        line, self._buf = self._buf.split(b"\n", 1)
        return json.loads(line.decode("utf-8", "replace"))

    def cmd(self, execute: str, arguments: dict | None = None):
        msg: dict = {"execute": execute}
        if arguments is not None:
            msg["arguments"] = arguments
        self._sock.sendall((json.dumps(msg, separators=(",", ":")) + "\n").encode("utf-8"))
        while True:
            reply = self._read_message()
            if "return" in reply:
                return reply["return"]
            if "error" in reply:
                err = reply.get("error") or {}
                raise SandboxError(str(err.get("desc") or err.get("class") or "ошибка QMP"))
            # asynchronous QMP events are ignored

    def close(self) -> None:
        try:
            self._sock.close()
        except OSError:
            pass


# ---------------------------------------------------------------------------
# PPM -> PNG in pure Python (stdlib only)
# ---------------------------------------------------------------------------


def parse_ppm(raw: bytes) -> tuple[int, int, bytes]:
    """Parse a binary P6 PPM image (as written by QEMU's screendump)."""
    if not raw.startswith(b"P6"):
        raise ValueError("Ожидался PPM P6")
    pos = 2
    tokens: list[bytes] = []
    while len(tokens) < 3:
        while pos < len(raw) and raw[pos] in b" \t\r\n":
            pos += 1
        if pos < len(raw) and raw[pos:pos + 1] == b"#":
            nl = raw.find(b"\n", pos)
            pos = len(raw) if nl < 0 else nl + 1
            continue
        start = pos
        while pos < len(raw) and raw[pos] not in b" \t\r\n#":
            pos += 1
        if pos == start:
            raise ValueError("Повреждён заголовок PPM")
        tokens.append(raw[start:pos])
    try:
        w, h, maxval = int(tokens[0]), int(tokens[1]), int(tokens[2])
    except ValueError:
        raise ValueError("Повреждён заголовок PPM")
    if w <= 0 or h <= 0 or w > 16384 or h > 16384 or maxval != 255:
        raise ValueError("Некорректные параметры PPM")
    if raw[pos:pos + 2] == b"\r\n":
        pos += 2
    else:
        pos += 1
    size = w * h * 3
    pixels = raw[pos:pos + size]
    if len(pixels) != size:
        raise ValueError("Неполные данные PPM")
    return w, h, pixels


def _png_chunk(kind: bytes, data: bytes) -> bytes:
    return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data) & 0xFFFFFFFF)


def pixels_to_png(w: int, h: int, pixels: bytes, level: int = 1) -> bytes:
    """Encode RGB24 pixel data as a PNG image."""
    stride = w * 3
    rows = bytearray((stride + 1) * h)
    for y in range(h):
        dst = y * (stride + 1)
        rows[dst] = 0  # filter type 0 (None)
        rows[dst + 1:dst + 1 + stride] = pixels[y * stride:(y + 1) * stride]
    ihdr = struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0)
    idat = zlib.compress(bytes(rows), level)
    return b"\x89PNG\r\n\x1a\n" + _png_chunk(b"IHDR", ihdr) + _png_chunk(b"IDAT", idat) + _png_chunk(b"IEND", b"")


def ppm_to_png(raw: bytes) -> bytes:
    w, h, pixels = parse_ppm(raw)
    return pixels_to_png(w, h, pixels)


# ---------------------------------------------------------------------------
# keyboard mapping (browser KeyboardEvent.code / key -> QEMU QKeyCode)
# ---------------------------------------------------------------------------

_KEY_ALIASES = {
    "win": "meta_l", "super": "meta_l", "meta": "meta_l", "cmd": "meta_l",
    "control": "ctrl",
}

_CODE_NAMED = {
    "Enter": "ret", "NumpadEnter": "kp_enter", "Backspace": "backspace",
    "Tab": "tab", "Escape": "esc", "Delete": "delete", "Insert": "insert",
    "Home": "home", "End": "end", "PageUp": "pgup", "PageDown": "pgdn",
    "ArrowUp": "up", "ArrowDown": "down", "ArrowLeft": "left", "ArrowRight": "right",
    "CapsLock": "caps_lock", "NumLock": "num_lock", "ScrollLock": "scroll_lock",
    "Minus": "minus", "Equal": "equal", "BracketLeft": "bracket_left",
    "BracketRight": "bracket_right", "Backslash": "backslash",
    "Semicolon": "semicolon", "Quote": "apostrophe", "Backquote": "grave_accent",
    "Comma": "comma", "Period": "dot", "Slash": "slash", "Space": "spc",
    "NumpadDecimal": "kp_decimal", "NumpadAdd": "kp_add",
    "NumpadSubtract": "kp_subtract", "NumpadMultiply": "kp_multiply",
    "NumpadDivide": "kp_divide", "PrintScreen": "sysrq", "ContextMenu": "menu",
}
for _i in range(1, 13):
    _CODE_NAMED[f"F{_i}"] = f"f{_i}"

_NAMED = {
    "Enter": "ret", "Backspace": "backspace", "Tab": "tab", "Escape": "esc",
    "Esc": "esc", "Delete": "delete", "Insert": "insert", "Home": "home",
    "End": "end", "PageUp": "pgup", "PageDown": "pgdn", "ArrowUp": "up",
    "ArrowDown": "down", "ArrowLeft": "left", "ArrowRight": "right",
    "CapsLock": "caps_lock", "NumLock": "num_lock", "ScrollLock": "scroll_lock",
    "ContextMenu": "menu", "PrintScreen": "sysrq",
}
for _i in range(1, 13):
    _NAMED[f"F{_i}"] = f"f{_i}"

_CHAR_BASE = {
    " ": "spc", "-": "minus", "=": "equal", "[": "bracket_left", "]": "bracket_right",
    "\\": "backslash", ";": "semicolon", "'": "apostrophe", "`": "grave_accent",
    ",": "comma", ".": "dot", "/": "slash",
}
_CHAR_SHIFT = {
    "!": "1", "@": "2", "#": "3", "$": "4", "%": "5", "^": "6", "&": "7", "*": "8",
    "(": "9", ")": "0", "_": "minus", "+": "equal", "{": "bracket_left",
    "}": "bracket_right", "|": "backslash", ":": "semicolon", '"': "apostrophe",
    "~": "grave_accent", "<": "comma", ">": "dot", "?": "slash",
}
_MODS = ("ctrl", "alt", "shift", "meta_l")


def _norm_mods(mods) -> list[str]:
    out: list[str] = []
    if isinstance(mods, str):
        mods = [mods]
    for m in mods or []:
        key = str(m).strip().lower()
        key = _KEY_ALIASES.get(key, key)
        if key in ("ctrl", "alt", "shift", "meta_l") and key not in out:
            out.append(key)
    return out


def resolve_key(code: str = "", key: str = "", mods=None) -> tuple[list[str], str]:
    """Return (modifier qcodes, base qcode) for a browser key event."""
    mods_n = _norm_mods(mods)
    need_shift = False
    qcode = ""

    code = str(code or "")
    key = str(key or "")
    if code:
        if len(code) == 4 and code.startswith("Key") and code[3].isalpha():
            qcode = code[3].lower()
        elif len(code) == 6 and code.startswith("Digit") and code[5].isdigit():
            qcode = code[5]
        elif code.startswith("Numpad") and code[6:].isdigit():
            qcode = "kp_" + code[6:]
        elif code in _CODE_NAMED:
            qcode = _CODE_NAMED[code]
        elif code in ("ShiftLeft", "ShiftRight", "ControlLeft", "ControlRight",
                      "AltLeft", "AltRight", "MetaLeft", "MetaRight", "OSLeft", "OSRight"):
            return [], ""  # pure modifier, sent along with the next key

    if not qcode and key:
        if len(key) == 1:
            ch = key
            if "a" <= ch <= "z":
                qcode = ch
            elif "A" <= ch <= "Z":
                qcode = ch.lower()
                need_shift = True
            elif "0" <= ch <= "9":
                qcode = ch
            elif ch in _CHAR_BASE:
                qcode = _CHAR_BASE[ch]
            elif ch in _CHAR_SHIFT:
                qcode = _CHAR_SHIFT[ch]
                need_shift = True
            else:
                raise SandboxError(f"Символ «{ch}» не поддерживается экранной клавиатурой")
        else:
            k = key if key in _NAMED else (key[:1].upper() + key[1:] if key else "")
            if k in _NAMED:
                qcode = _NAMED[k]
            elif key in ("Shift", "Control", "Alt", "Meta", "OS"):
                return [], ""
            else:
                raise SandboxError(f"Клавиша «{key}» не поддерживается")

    if not qcode:
        return [], ""
    if need_shift and "shift" not in mods_n:
        mods_n.append("shift")
    return mods_n, qcode


# ---------------------------------------------------------------------------
# sandbox manager
# ---------------------------------------------------------------------------


class SandboxManager:
    """Owns at most one QEMU virtual machine started from the web UI."""

    def __init__(self, app):
        self.app = app
        self.dir = Path(app.data_dir) / "sandbox"
        self.lock = threading.RLock()
        self.proc: subprocess.Popen | None = None
        self.qmp: _QMP | None = None
        self.entry_id = ""
        self.entry_title = ""
        self.started = 0.0
        self.mem_mb = 0
        self.error = ""
        self.width = 0
        self.height = 0

    # -- helpers ---------------------------------------------------------
    @staticmethod
    def qemu_bin() -> str:
        return shutil.which("qemu-system-x86_64") or shutil.which("qemu-system-x86_64-spice") or ""

    @staticmethod
    def kvm_ok() -> bool:
        return os.path.exists("/dev/kvm") and os.access("/dev/kvm", os.R_OK | os.W_OK)

    @property
    def qmp_path(self) -> Path:
        return self.dir / "qmp.sock"

    @property
    def log_path(self) -> Path:
        return self.dir / "qemu.log"

    def _log_tail_locked(self) -> str:
        try:
            raw = self.log_path.read_bytes()[-4096:]
        except OSError:
            return ""
        lines = [ln.strip() for ln in raw.decode("utf-8", "replace").splitlines() if ln.strip()]
        return lines[-1][:240] if lines else ""

    def _is_running_locked(self) -> bool:
        return bool(self.proc is not None and self.proc.poll() is None and self.qmp is not None)

    def _check_alive_locked(self) -> None:
        proc = self.proc
        if proc is None:
            return
        if proc.poll() is None:
            return
        rc = proc.returncode
        tail = self._log_tail_locked()
        if self.qmp is not None:
            try:
                self.qmp.close()
            except Exception:
                pass
            self.qmp = None
        self.proc = None
        self.started = 0.0
        self.width = 0
        self.height = 0
        if not self.error:
            msg = f"QEMU завершился (код {rc})"
            if tail:
                msg += f": {tail}"
            self.error = msg
        self._cleanup_files_locked()

    def _cleanup_files_locked(self) -> None:
        for name in ("qmp.sock", "screen.ppm", "qemu.pid"):
            try:
                (self.dir / name).unlink()
            except OSError:
                pass

    def _stop_locked(self) -> bool:
        proc = self.proc
        was_running = proc is not None and proc.poll() is None
        if self.qmp is not None:
            try:
                self.qmp.cmd("quit")
            except Exception:
                pass
            try:
                self.qmp.close()
            except Exception:
                pass
            self.qmp = None
        if proc is not None:
            try:
                proc.wait(timeout=2.5)
            except Exception:
                try:
                    proc.terminate()
                    proc.wait(timeout=2.0)
                except Exception:
                    try:
                        proc.kill()
                        proc.wait(timeout=1.0)
                    except Exception:
                        pass
        self.proc = None
        self.started = 0.0
        self.width = 0
        self.height = 0
        self._cleanup_files_locked()
        return was_running

    def _resolve_entry(self, entry_id: str) -> tuple[dict, Path, Path | None]:
        with self.app.lock:
            cfg = copy.deepcopy(self.app.config)
        entries = cfg.get("entries") or []
        wanted = str(entry_id or "").strip()
        if not wanted:
            wanted = str(cfg.get("tempos_entry_id") or "")
        entry = None
        if wanted:
            entry = next((e for e in entries if e.get("id") == wanted), None)
            if entry is None:
                raise SandboxError("Загрузочная запись не найдена")
            if entry.get("type") != "linux":
                raise SandboxError("В песочнице можно запускать только Linux-записи (ядро + initrd)")
            if not entry.get("enabled", True):
                raise SandboxError("Выбранная запись выключена в меню загрузки")
        if entry is None:
            entry = next((e for e in entries
                          if e.get("type") == "linux" and e.get("enabled", True)
                          and e.get("kernel") and e.get("initrd")), None)
        if entry is None:
            raise SandboxError("Нет включённой Linux-записи с ядром и initrd для запуска в песочнице")
        kernel = str(entry.get("kernel") or "").strip()
        initrd = str(entry.get("initrd") or "").strip()
        if not kernel:
            raise SandboxError("У записи не указано ядро")
        kp = self.app.tftp_root / kernel
        if not kp.is_file():
            raise SandboxError(f"Ядро «{kernel}» не найдено в TFTP-корне")
        ip = (self.app.tftp_root / initrd) if initrd else None
        if ip is not None and not ip.is_file():
            raise SandboxError(f"initrd «{initrd}» не найден в TFTP-корне")
        return entry, kp, ip

    def _sandbox_cmdline(self, entry: dict, port: int) -> str:
        cmd = str(entry.get("cmdline") or "")
        server_ip = self.app.server_ip() or ""
        # Helpers in the UI use {http}, {server}, {port}; iPXE scripts get
        # concrete URLs.  Inside QEMU slirp the host is always 10.0.2.2.
        if server_ip:
            cmd = cmd.replace(f"http://{server_ip}:{port}", f"http://{SLIRP_HOST}:{port}")
            cmd = cmd.replace(f"http://{server_ip}/", f"http://{SLIRP_HOST}/")
        cmd = cmd.replace("{http}", f"http://{SLIRP_HOST}:{port}")
        cmd = cmd.replace("{server}", SLIRP_HOST)
        cmd = cmd.replace("{port}", str(port))
        return re.sub(r"\s+", " ", cmd).strip()

    # -- public API ------------------------------------------------------
    def status(self) -> dict:
        with self.lock:
            self._check_alive_locked()
            self._cleanup_stale_socket_locked()
            qemu = self.qemu_bin()
            return {
                "running": self._is_running_locked(),
                "entry_id": self.entry_id,
                "entry_title": self.entry_title,
                "started": self.started,
                "mem_mb": self.mem_mb,
                "error": self.error,
                "available": bool(qemu),
                "qemu_bin": qemu,
                "kvm": self.kvm_ok(),
                "mac": SANDBOX_MAC,
                "width": self.width,
                "height": self.height,
            }

    def _cleanup_stale_socket_locked(self) -> None:
        # If QEMU is not running but a stale socket is left around, remove it.
        if self.proc is None and self.qmp is None and self.qmp_path.exists():
            try:
                self.qmp_path.unlink()
            except OSError:
                pass

    def start(self, entry_id: str = "", mem_mb: int = 0) -> dict:
        qemu = self.qemu_bin()
        if not qemu:
            raise SandboxError("QEMU не установлен (нужен пакет qemu-system-x86_64)")
        try:
            mem = int(mem_mb or 0) or DEFAULT_MEM_MB
        except (TypeError, ValueError):
            mem = DEFAULT_MEM_MB
        if mem < MIN_MEM_MB or mem > MAX_MEM_MB:
            raise SandboxError(f"Память должна быть от {MIN_MEM_MB} до {MAX_MEM_MB} МБ")
        entry, kernel_path, initrd_path = self._resolve_entry(entry_id)
        cmdline = self._sandbox_cmdline(entry, int(self.app.http_port))
        self.dir.mkdir(parents=True, exist_ok=True)

        args = [
            qemu, "-name", "PXEStudio-Sandbox",
            "-machine", "pc,vmport=off",
            "-m", str(mem), "-smp", "2",
            "-kernel", str(kernel_path),
        ]
        if initrd_path is not None:
            args += ["-initrd", str(initrd_path)]
        if cmdline:
            args += ["-append", cmdline]
        if self.kvm_ok():
            args += ["-accel", "kvm", "-cpu", "host"]
        else:
            args += ["-accel", "tcg", "-cpu", "max"]
        args += [
            "-netdev", "user,id=n0",
            "-device", f"e1000,netdev=n0,mac={SANDBOX_MAC}",
            "-vga", "std", "-usb", "-device", "usb-tablet",
            "-display", "none",
            "-qmp", f"unix:{self.qmp_path},server=on,wait=off",
            "-pidfile", str(self.dir / "qemu.pid"),
        ]

        with self.lock:
            self._stop_locked()
            self.error = ""
            self.entry_id = str(entry.get("id") or "")
            self.entry_title = str(entry.get("title") or self.entry_id)
            self.mem_mb = mem
            self.width = self.height = 0
            for name in ("qmp.sock", "screen.ppm", "qemu.pid"):
                try:
                    (self.dir / name).unlink()
                except OSError:
                    pass
            try:
                with open(self.log_path, "wb") as logf:
                    self.proc = subprocess.Popen(
                        args, stdin=subprocess.DEVNULL, stdout=logf, stderr=subprocess.STDOUT,
                        cwd=str(self.dir), close_fds=True,
                    )
            except OSError as e:
                self.error = f"Не удалось запустить QEMU: {e}"
                raise SandboxError(self.error)
            deadline = time.monotonic() + 8.0
            qmp: _QMP | None = None
            while time.monotonic() < deadline:
                if self.proc.poll() is not None:
                    tail = self._log_tail_locked()
                    self.error = f"QEMU завершился при запуске (код {self.proc.returncode})" + (f": {tail}" if tail else "")
                    self.proc = None
                    self.started = 0.0
                    self._cleanup_files_locked()
                    raise SandboxError(self.error)
                if self.qmp_path.exists():
                    try:
                        qmp = _QMP(self.qmp_path)
                        break
                    except (OSError, SandboxError, ValueError):
                        time.sleep(0.1)
                        continue
                time.sleep(0.1)
            if qmp is None:
                tail = self._log_tail_locked()
                self._stop_locked()
                self.error = "QEMU не открыл QMP-сокет" + (f": {tail}" if tail else "")
                raise SandboxError(self.error)
            self.qmp = qmp
            self.started = time.time()
        self.app.add_log("system", f"Песочница: запущен виртуальный ПК «{self.entry_title}» "
                                   f"({mem} МБ, {'KVM' if self.kvm_ok() else 'TCG'})")
        return self.status()

    def stop(self) -> dict:
        with self.lock:
            was_running = self._stop_locked()
        if was_running:
            self.app.add_log("system", "Песочница: виртуальный ПК остановлен")
        return self.status()

    def reset(self) -> dict:
        with self.lock:
            self._check_alive_locked()
            if not self._is_running_locked() or self.qmp is None:
                raise SandboxError("Песочница не запущена")
            self.qmp.cmd("system_reset")
            self.started = time.time()
            self.width = self.height = 0
        self.app.add_log("system", "Песочница: виртуальный ПК перезагружен")
        return self.status()

    def screen_png(self) -> tuple[bytes, int, int]:
        with self.lock:
            self._check_alive_locked()
            if not self._is_running_locked() or self.qmp is None:
                raise SandboxError("Песочница не запущена")
            ppm = self.dir / "screen.ppm"
            try:
                self.qmp.cmd("screendump", {"filename": str(ppm)})
                raw = ppm.read_bytes()
            except (OSError, SandboxError) as e:
                self._check_alive_locked()
                raise SandboxError(str(e) or "Не удалось получить экран")
            finally:
                try:
                    ppm.unlink()
                except OSError:
                    pass
            w, h, pixels = parse_ppm(raw)
            png = pixels_to_png(w, h, pixels, level=1)
            self.width, self.height = w, h
        return png, w, h

    def send_key(self, code: str = "", key: str = "", mods=None) -> None:
        mods_n, qcode = resolve_key(code, key, mods)
        if not qcode:
            return
        events = [{"type": "qcode", "data": m} for m in mods_n] + [{"type": "qcode", "data": qcode}]
        with self.lock:
            self._check_alive_locked()
            if not self._is_running_locked() or self.qmp is None:
                raise SandboxError("Песочница не запущена")
            self.qmp.cmd("send-key", {"keys": events, "hold-time": 25})

    def mouse(self, action: str = "click", x=0.5, y=0.5, button: str = "left") -> None:
        action = str(action or "").strip().lower()
        if action not in ("move", "down", "up", "click", "wheel"):
            raise SandboxError("Неизвестное действие мыши")
        try:
            fx = min(1.0, max(0.0, float(x)))
            fy = min(1.0, max(0.0, float(y)))
        except (TypeError, ValueError):
            fx = fy = 0.5
        btn = str(button or "left").strip().lower()
        if btn not in ("left", "right", "middle", "wheel-up", "wheel-down"):
            btn = "left"

        def pos_events() -> list[dict]:
            return [
                {"type": "abs", "data": {"axis": "x", "value": int(round(fx * 32767))}},
                {"type": "abs", "data": {"axis": "y", "value": int(round(fy * 32767))}},
            ]

        def btn_ev(down: bool) -> dict:
            return {"type": "btn", "data": {"down": bool(down), "button": btn}}

        events: list[dict] = []
        if action == "move":
            events = pos_events()
        elif action == "down":
            events = pos_events() + [btn_ev(True)]
        elif action == "up":
            events = pos_events() + [btn_ev(False)]
        elif action == "click":
            events = pos_events() + [btn_ev(True), btn_ev(False)]
        elif action == "wheel":
            wheel_btn = btn if btn in ("wheel-up", "wheel-down") else ("wheel-down" if fy >= 0 else "wheel-up")
            events = [{"type": "btn", "data": {"down": True, "button": wheel_btn}},
                      {"type": "btn", "data": {"down": False, "button": wheel_btn}}]

        with self.lock:
            self._check_alive_locked()
            if not self._is_running_locked() or self.qmp is None:
                raise SandboxError("Песочница не запущена")
            self.qmp.cmd("input-send-event", {"events": events})
