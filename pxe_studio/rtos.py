"""PXE server running on FreeRTOS (ARM Cortex-M3, bare metal, QEMU).

This is a companion to the main Python PXE Studio: a tiny, self-contained PXE
server written in C on top of FreeRTOS + FreeRTOS+TCP.  It implements DHCP
(UDP/67), TFTP (UDP/69) and HTTP (TCP/80) and embeds the bootloaders, an iPXE
script and a small multiboot demo kernel inside its flash image.

The manager below owns the two QEMU processes started from the web UI:

* the RTOS server itself (``qemu-system-arm -machine mps2-an385``), whose
  serial console is streamed to the browser;
* a PXE demo client (``qemu-system-x86_64``) on an isolated QEMU socket
  network segment.  It boots via the NIC ROM: DHCP -> TFTP -> iPXE -> HTTP ->
  multiboot demo.  Its screen is captured through QMP and converted to PNG.

Everything is stdlib only; the heavy lifting (network, QMP, PNG) is reused from
:mod:`pxe_studio.sandbox`.
"""

from __future__ import annotations

import json
import os
import shutil
import socket
import subprocess
import threading
import time
from pathlib import Path

from . import sandbox
from .sandbox import _QMP

RTOS_IP = "192.168.50.1"
RTOS_MAC = "02:50:58:45:52:54"
RTOS_DEFAULT_MEM_MB = 512
RTOS_PLATFORMS = ("bios", "uefi")
SERIAL_TAIL = 80
CONSOLE_TAIL = 40
QMP_TIMEOUT = 8.0

_OVMF_PAIRS = (
    ("/usr/share/edk2/x64/OVMF_CODE.4m.fd", "/usr/share/edk2/x64/OVMF_VARS.4m.fd"),
    ("/usr/share/edk2/x64/OVMF_CODE.fd", "/usr/share/edk2/x64/OVMF_VARS.fd"),
    ("/usr/share/edk2-ovmf/x64/OVMF_CODE.fd", "/usr/share/edk2-ovmf/x64/OVMF_VARS.fd"),
    ("/usr/share/OVMF/OVMF_CODE.fd", "/usr/share/OVMF/OVMF_VARS.fd"),
)


class RtosError(RuntimeError):
    """User-facing RTOS server / demo client error."""


# ---------------------------------------------------------------------------
# pure helpers
# ---------------------------------------------------------------------------


def uefi_firmware() -> tuple[str, str]:
    """Return (OVMF_CODE, OVMF_VARS) paths; vars may be empty if unavailable."""
    for code, vars_path in _OVMF_PAIRS:
        if os.path.isfile(code):
            return code, (vars_path if os.path.isfile(vars_path) else "")
    return "", ""


def read_tail(path: Path, limit: int = SERIAL_TAIL, max_bytes: int = 65536,
              max_line: int = 300) -> list[str]:
    """Return the last ``limit`` non-empty lines of a (text) log file."""
    try:
        with open(path, "rb") as f:
            f.seek(0, os.SEEK_END)
            size = f.tell()
            f.seek(max(0, size - max_bytes))
            raw = f.read()
    except OSError:
        return []
    text = raw.decode("utf-8", "replace")
    lines = [ln.rstrip("\r") for ln in text.splitlines() if ln.strip()]
    lines = lines[-limit:]
    return [ln[:max_line] for ln in lines]


def parse_services(lines: list[str]) -> dict:
    """Detect RTOS service readiness from the server's serial log lines."""
    joined = "\n".join(lines)
    return {
        "dhcp": ("[dhcp] listening" in joined) or ("READY: DHCP/67" in joined),
        "tftp": ("[tftp] listening" in joined) or ("READY: DHCP/67" in joined),
        "http": ("[http] listening" in joined) or ("READY: DHCP/67" in joined),
        "ready": "READY: DHCP/67" in joined,
        "error": ("ASSERT FAILED" in joined) or ("FATAL:" in joined),
    }


def _compact_status(st: dict) -> dict:
    """State-stream snapshot without the bulky console buffers."""
    keep = (
        "server_running", "client_running", "port", "platform", "width", "height",
        "error", "ip", "mac", "pool", "elf", "elf_exists", "elf_bytes", "built_at",
        "sha256", "kernel_commit", "tcp_commit", "build_running", "build_error",
        "build_started", "build_finished", "available", "services", "uefi",
        "server_started", "client_started",
    )
    return {k: st.get(k) for k in keep}


def _pick_port() -> int:
    """Pick a free ephemeral TCP port on loopback for the QEMU socket netdev."""
    s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    try:
        s.bind(("127.0.0.1", 0))
        return int(s.getsockname()[1])
    finally:
        s.close()


def _kvm_ok() -> bool:
    return os.path.exists("/dev/kvm") and os.access("/dev/kvm", os.R_OK | os.W_OK)


# ---------------------------------------------------------------------------
# manager
# ---------------------------------------------------------------------------


class RtosManager:
    """Owns the FreeRTOS PXE server VM and the QEMU PXE demo client."""

    def __init__(self, app):
        self.app = app
        self.dir = Path(app.data_dir).expanduser().resolve() / "rtos"
        self.repo_root = Path(__file__).resolve().parent.parent
        self.lock = threading.RLock()
        self.server_proc: subprocess.Popen | None = None
        self.client_proc: subprocess.Popen | None = None
        self.client_qmp: _QMP | None = None
        self.port = 0
        self.server_started = 0.0
        self.client_started = 0.0
        self.client_platform = "bios"
        self.error = ""
        self.width = 0
        self.height = 0
        self._build_proc: subprocess.Popen | None = None
        self._build_thread: threading.Thread | None = None
        self.build_running = False
        self.build_error = ""
        self.build_started = 0.0
        self.build_finished = 0.0

    # -- paths / environment -------------------------------------------
    @property
    def elf_path(self) -> Path:
        return self.dir / "pxe-rtos.elf"

    @property
    def meta_path(self) -> Path:
        return self.dir / "build.json"

    @property
    def serial_path(self) -> Path:
        return self.dir / "server.log"

    @property
    def client_log_path(self) -> Path:
        return self.dir / "client.log"

    @property
    def qmp_path(self) -> Path:
        return self.dir / "qmp.sock"

    @property
    def screen_ppm(self) -> Path:
        return self.dir / "screen.ppm"

    @property
    def build_log_path(self) -> Path:
        return self.dir / "build.log"

    @staticmethod
    def arm_qemu() -> str:
        return shutil.which("qemu-system-arm") or ""

    @staticmethod
    def x86_qemu() -> str:
        return shutil.which("qemu-system-x86_64") or ""

    @classmethod
    def builder_bin(cls) -> str:
        return shutil.which("arm-none-eabi-gcc") or ""

    def _build_env(self) -> dict:
        env = dict(os.environ)
        env["RTOS_OUT"] = str(self.dir)
        return env

    # -- lifecycle helpers ---------------------------------------------
    @staticmethod
    def _alive(proc: subprocess.Popen | None) -> bool:
        return bool(proc is not None and proc.poll() is None)

    def _log_tail(self, path: Path, n: int = 1) -> str:
        lines = read_tail(path, limit=n)
        return lines[-1] if lines else ""

    def _cleanup_files(self) -> None:
        for name in ("qmp.sock", "screen.ppm", "client.pid", "server.pid"):
            try:
                (self.dir / name).unlink()
            except OSError:
                pass

    def _stop_client_locked(self) -> bool:
        proc = self.client_proc
        was_running = self._alive(proc)
        if self.client_qmp is not None:
            try:
                self.client_qmp.cmd("quit")
            except Exception:
                pass
            try:
                self.client_qmp.close()
            except Exception:
                pass
            self.client_qmp = None
        if proc is not None:
            try:
                proc.wait(timeout=2.0)
            except Exception:
                try:
                    proc.terminate()
                    proc.wait(timeout=1.5)
                except Exception:
                    try:
                        proc.kill()
                        proc.wait(timeout=1.0)
                    except Exception:
                        pass
        self.client_proc = None
        self.client_started = 0.0
        self.width = 0
        self.height = 0
        for name in ("qmp.sock", "screen.ppm", "client.pid"):
            try:
                (self.dir / name).unlink()
            except OSError:
                pass
        return was_running

    def _stop_server_locked(self) -> bool:
        was_running = self._alive(self.server_proc)
        proc = self.server_proc
        if proc is not None:
            try:
                proc.terminate()
                proc.wait(timeout=2.0)
            except Exception:
                try:
                    proc.kill()
                    proc.wait(timeout=1.0)
                except Exception:
                    pass
        self.server_proc = None
        self.server_started = 0.0
        self.port = 0
        try:
            (self.dir / "server.pid").unlink()
        except OSError:
            pass
        return was_running

    def _check_alive_locked(self) -> None:
        """Notice processes that exited on their own and record an error."""
        sp = self.server_proc
        if sp is not None and sp.poll() is not None:
            rc = sp.returncode
            tail = self._log_tail(self.serial_path)
            self.server_proc = None
            self.server_started = 0.0
            self.port = 0
            if self.client_proc is not None:
                self._stop_client_locked()
            if not self.error:
                self.error = f"QEMU RTOS-сервера завершился (код {rc})" + (f": {tail}" if tail else "")
            self._cleanup_files()
        cp = self.client_proc
        if cp is not None and cp.poll() is not None:
            rc = cp.returncode
            tail = self._log_tail(self.client_log_path)
            if self.client_qmp is not None:
                try:
                    self.client_qmp.close()
                except Exception:
                    pass
                self.client_qmp = None
            self.client_proc = None
            self.client_started = 0.0
            self.width = 0
            self.height = 0
            for name in ("qmp.sock", "screen.ppm", "client.pid"):
                try:
                    (self.dir / name).unlink()
                except OSError:
                    pass
            if not self.error:
                self.error = f"Демо-клиент QEMU завершился (код {rc})" + (f": {tail}" if tail else "")
        if not self._alive(self.server_proc) and self.client_proc is None:
            if self.port and self.server_proc is None:
                self.port = 0
        if self.server_proc is None and self.client_proc is None:
            for name in ("qmp.sock", "screen.ppm", "client.pid", "server.pid"):
                try:
                    (self.dir / name).unlink()
                except OSError:
                    pass

    def _build_meta_locked(self) -> dict:
        try:
            meta = json.loads(self.meta_path.read_text(encoding="utf-8"))
            return meta if isinstance(meta, dict) else {}
        except (OSError, ValueError):
            return {}

    # -- status ----------------------------------------------------------
    def status(self, full: bool = True) -> dict:
        with self.lock:
            self._check_alive_locked()
            meta = self._build_meta_locked()
            elf_exists = self.elf_path.is_file()
            elf_bytes = self.elf_path.stat().st_size if elf_exists else 0
            serial = read_tail(self.serial_path, limit=SERIAL_TAIL) if self.server_proc is not None else []
            services = parse_services(serial) if self.server_proc is not None else {
                "dhcp": False, "tftp": False, "http": False, "ready": False, "error": False,
            }
            ovmf_code, ovmf_vars = uefi_firmware()
            arm = self.arm_qemu()
            x86 = self.x86_qemu()
            builder = self.builder_bin()
            st = {
                "server_running": self._alive(self.server_proc),
                "client_running": self._alive(self.client_proc) and self.client_qmp is not None,
                "port": self.port,
                "platform": self.client_platform,
                "width": self.width,
                "height": self.height,
                "error": self.error,
                "ip": RTOS_IP,
                "mac": RTOS_MAC,
                "pool": "192.168.50.100–131",
                "mem_mb": RTOS_DEFAULT_MEM_MB,
                "elf": "pxe-rtos.elf",
                "elf_exists": elf_exists,
                "elf_bytes": elf_bytes,
                "built_at": str(meta.get("built_at") or ""),
                "sha256": str(meta.get("sha256") or "")[:16],
                "kernel_commit": str(meta.get("kernel_commit") or ""),
                "tcp_commit": str(meta.get("tcp_commit") or ""),
                "compiler": str(meta.get("compiler") or ""),
                "build_running": self.build_running,
                "build_error": self.build_error,
                "build_started": self.build_started,
                "build_finished": self.build_finished,
                "available": {
                    "arm_qemu": bool(arm),
                    "client_qemu": bool(x86),
                    "builder": bool(builder),
                    "kvm": _kvm_ok(),
                },
                "services": services,
                "uefi": bool(ovmf_code),
                "server_started": self.server_started,
                "client_started": self.client_started,
                "serial": serial if full else [],
            }
            if full:
                st["build_log"] = read_tail(self.build_log_path, limit=25, max_line=240)
                st["client_console"] = (read_tail(self.client_log_path, limit=CONSOLE_TAIL)
                                        if self._alive(self.client_proc) else [])
            return st

    def compact_status(self) -> dict:
        return _compact_status(self.status(full=False))

    # -- server ----------------------------------------------------------
    def start_server(self) -> dict:
        qemu = self.arm_qemu()
        if not qemu:
            raise RtosError("QEMU для ARM не установлен (нужен пакет qemu-system-arm)")
        with self.lock:
            if not self.elf_path.is_file():
                raise RtosError("PXE-сервер RTOS ещё не собран — нажмите «Собрать» (scripts/build-rtos.sh)")
            self.dir.mkdir(parents=True, exist_ok=True)
            self._stop_client_locked()
            self._stop_server_locked()
            self.error = ""
            self.width = self.height = 0
            self._cleanup_files()
            port = _pick_port()
            serial = self.serial_path
            try:
                serial.write_bytes(b"")
            except OSError:
                pass
            stderr_path = self.dir / "server.stderr"
            args = [
                qemu, "-name", "PXEStudio-RTOS",
                "-machine", "mps2-an385", "-cpu", "cortex-m3",
                "-kernel", str(self.elf_path),
                "-monitor", "none",
                "-serial", f"file:{serial}",
                "-display", "none",
                "-netdev", f"socket,id=n0,listen=127.0.0.1:{port}",
                "-net", "nic,model=lan9118,netdev=n0",
                "-pidfile", str(self.dir / "server.pid"),
            ]
            try:
                with open(stderr_path, "wb") as errf:
                    self.server_proc = subprocess.Popen(
                        args, stdin=subprocess.DEVNULL, stdout=errf, stderr=subprocess.STDOUT,
                        cwd=str(self.dir), close_fds=True,
                    )
            except OSError as e:
                self.error = f"Не удалось запустить QEMU ARM: {e}"
                raise RtosError(self.error)
            self.port = port
            self.server_started = time.time()
            deadline = time.monotonic() + 8.0
            ready = False
            while time.monotonic() < deadline:
                if self.server_proc.poll() is not None:
                    break
                lines = read_tail(serial, limit=120)
                if any("READY: DHCP/67" in ln for ln in lines):
                    ready = True
                    break
                time.sleep(0.08)
            if not ready:
                tail = self._log_tail(serial) or self._log_tail(stderr_path)
                rc = self.server_proc.poll()
                self._stop_server_locked()
                self.port = 0
                self.error = "RTOS-сервер не вышел на связь" + (f" (код {rc})" if rc is not None else "") + \
                             (f": {tail}" if tail else "")
                raise RtosError(self.error)
        self.app.add_log("system", f"RTOS-сервер (FreeRTOS): запущен, {RTOS_IP} "
                                   f"DHCP/67 TFTP/69 HTTP/80, демо-сегмент 127.0.0.1:{port}")
        return self.status()

    def stop_server(self) -> dict:
        with self.lock:
            client_was = self._stop_client_locked()
            was_running = self._stop_server_locked()
            self.error = ""
            self._cleanup_files()
        if was_running or client_was:
            self.app.add_log("system", "RTOS-сервер (FreeRTOS): остановлен")
        return self.status()

    # -- demo client -----------------------------------------------------
    @staticmethod
    def _normalize_platform(platform: str) -> str:
        p = str(platform or "bios").strip().lower()
        if p not in RTOS_PLATFORMS:
            raise RtosError("Платформа должна быть bios или uefi")
        return p

    def start_client(self, platform: str = "bios") -> dict:
        plat = self._normalize_platform(platform)
        qemu = self.x86_qemu()
        if not qemu:
            raise RtosError("QEMU для x86_64 не установлен (нужен пакет qemu-system-x86_64)")
        with self.lock:
            self._check_alive_locked()
            if not self._alive(self.server_proc) or not self.port:
                raise RtosError("Сначала запустите RTOS-сервер")
            self.dir.mkdir(parents=True, exist_ok=True)
            self._stop_client_locked()
            self.error = ""
            self.width = self.height = 0
            for name in ("qmp.sock", "screen.ppm", "client.pid"):
                try:
                    (self.dir / name).unlink()
                except OSError:
                    pass
            try:
                self.client_log_path.write_bytes(b"")
            except OSError:
                pass
            args = [
                qemu, "-name", "PXEStudio-RTOS-Client",
                "-machine", "pc,vmport=off",
                "-m", str(RTOS_DEFAULT_MEM_MB), "-smp", "1",
                "-display", "none", "-vga", "std", "-boot", "n",
                "-netdev", f"socket,id=n0,connect=127.0.0.1:{self.port}",
                "-device", "e1000,netdev=n0",
                "-qmp", f"unix:{self.qmp_path},server=on,wait=off",
                "-serial", f"file:{self.client_log_path}",
                "-pidfile", str(self.dir / "client.pid"),
            ]
            if plat == "uefi":
                code, vars_path = uefi_firmware()
                if not code:
                    raise RtosError("Прошивка OVMF не найдена (нужен пакет edk2-ovmf)")
                args += ["-drive", f"if=pflash,format=raw,readonly=on,file={code}"]
                if vars_path:
                    vars_copy = self.dir / "ovmf_vars.fd"
                    try:
                        shutil.copyfile(vars_path, vars_copy)
                        args += ["-drive", f"if=pflash,format=raw,file={vars_copy}"]
                    except OSError:
                        pass
            if _kvm_ok():
                args += ["-accel", "kvm", "-cpu", "host"]
            else:
                args += ["-accel", "tcg", "-cpu", "max"]
            stderr_path = self.dir / "client.stderr"
            try:
                with open(stderr_path, "wb") as errf:
                    self.client_proc = subprocess.Popen(
                        args, stdin=subprocess.DEVNULL, stdout=errf, stderr=subprocess.STDOUT,
                        cwd=str(self.dir), close_fds=True,
                    )
            except OSError as e:
                self.error = f"Не удалось запустить демо-клиент QEMU: {e}"
                raise RtosError(self.error)
            self.client_platform = plat
            deadline = time.monotonic() + QMP_TIMEOUT
            qmp: _QMP | None = None
            while time.monotonic() < deadline:
                if self.client_proc.poll() is not None:
                    break
                if self.qmp_path.exists():
                    try:
                        qmp = _QMP(self.qmp_path)
                        break
                    except (OSError, sandbox.SandboxError, ValueError):
                        time.sleep(0.1)
                        continue
                time.sleep(0.08)
            if qmp is None:
                tail = self._log_tail(self.client_log_path) or self._log_tail(stderr_path)
                rc = self.client_proc.poll()
                self._stop_client_locked()
                self.client_proc = None
                self.error = "Демо-клиент не открыл QMP" + (f" (код {rc})" if rc is not None else "") + \
                             (f": {tail}" if tail else "")
                raise RtosError(self.error)
            self.client_qmp = qmp
            self.client_started = time.time()
            label = "UEFI" if plat == "uefi" else "BIOS"
        self.app.add_log("system", f"RTOS-сервер: демо-клиент PXE ({label}) запущен")
        return self.status()

    def stop_client(self) -> dict:
        with self.lock:
            was_running = self._stop_client_locked()
            if self.error and not self._alive(self.server_proc):
                self.error = ""
        if was_running:
            self.app.add_log("system", "RTOS-сервер: демо-клиент PXE остановлен")
        return self.status()

    def reset_client(self) -> dict:
        with self.lock:
            self._check_alive_locked()
            if not (self._alive(self.client_proc) and self.client_qmp is not None):
                raise RtosError("Демо-клиент RTOS не запущен")
            try:
                self.client_qmp.cmd("system_reset")
            except (OSError, sandbox.SandboxError) as e:
                self._check_alive_locked()
                raise RtosError(f"Не удалось перезагрузить демо-клиент: {e}")
            self.client_started = time.time()
            self.width = self.height = 0
        self.app.add_log("system", "RTOS-сервер: демо-клиент PXE перезагружен")
        return self.status()

    def screen_png(self) -> tuple[bytes, int, int]:
        with self.lock:
            self._check_alive_locked()
            if not (self._alive(self.client_proc) and self.client_qmp is not None):
                raise RtosError("Демо-клиент RTOS не запущен")
            try:
                self.client_qmp.cmd("screendump", {"filename": str(self.screen_ppm)})
                raw = self.screen_ppm.read_bytes()
            except (OSError, sandbox.SandboxError) as e:
                self._check_alive_locked()
                raise RtosError(str(e) or "Не удалось получить экран демо-клиента")
            finally:
                try:
                    self.screen_ppm.unlink()
                except OSError:
                    pass
            w, h, pixels = sandbox.parse_ppm(raw)
            png = sandbox.pixels_to_png(w, h, pixels, level=1)
            self.width, self.height = w, h
        return png, w, h

    # -- PXE Studio boot-menu integration --------------------------------
    def publish_boot_files(self) -> list[str]:
        """Copy the demo payloads (ELF + EFI) into the main TFTP root.

        The regular PXE Studio boot menu can then serve them to iPXE/GRUB
        clients as a "FreeRTOS" entry.  Returns the list of published names.
        """
        tftp_root = Path(self.app.tftp_root)
        tftp_root.mkdir(parents=True, exist_ok=True)
        published: list[str] = []
        sources = [self.dir, self.repo_root / "rtos" / "build" / "assets"]
        for name in ("rtos-x86.elf", "rtos-demo.elf", "rtos-demo.efi"):
            src = next((d / name for d in sources if (d / name).is_file()), None)
            if src is None:
                continue
            dst = tftp_root / name
            try:
                if not dst.is_file() or dst.stat().st_size != src.stat().st_size or \
                        int(dst.stat().st_mtime) < int(src.stat().st_mtime):
                    shutil.copy2(src, dst)
                published.append(name)
            except OSError:
                continue
        return published

    # -- build -----------------------------------------------------------
    def build_start(self) -> dict:
        with self.lock:
            if self.build_running:
                raise RtosError("Сборка уже идёт")
            script = self.repo_root / "scripts" / "build-rtos.sh"
            if not script.is_file():
                raise RtosError("Не найден scripts/build-rtos.sh")
            if not self.builder_bin():
                raise RtosError("Не найден arm-none-eabi-gcc (нужен пакет gcc-arm-none-eabi)")
            if not shutil.which("gcc") or not shutil.which("ld"):
                raise RtosError("Не найдены gcc/ld (нужны для сборки демо-ядра x86)")
            self.dir.mkdir(parents=True, exist_ok=True)
            self.build_error = ""
            self.build_started = time.time()
            self.build_finished = 0.0
            try:
                logf = open(self.build_log_path, "wb")
            except OSError as e:
                raise RtosError(f"Не удалось открыть журнал сборки: {e}")
            try:
                self._build_proc = subprocess.Popen(
                    ["bash", str(script)],
                    stdin=subprocess.DEVNULL, stdout=logf, stderr=subprocess.STDOUT,
                    cwd=str(self.repo_root), env=self._build_env(), close_fds=True,
                )
            except OSError as e:
                logf.close()
                raise RtosError(f"Не удалось запустить сборку: {e}")
            finally:
                try:
                    logf.close()
                except Exception:
                    pass
            self.build_running = True
            proc = self._build_proc
            th = threading.Thread(target=self._build_wait, args=(proc,), name="rtos-build", daemon=True)
            self._build_thread = th
            th.start()
        self.app.add_log("system", "RTOS-сервер: сборка из исходников запущена")
        return self.status()

    def _build_wait(self, proc: subprocess.Popen) -> None:
        try:
            rc = proc.wait()
        except Exception:
            rc = -1
        with self.lock:
            self.build_running = False
            self.build_finished = time.time()
            self._build_proc = None
            if rc != 0:
                lines = read_tail(self.build_log_path, limit=6, max_line=240)
                self.build_error = "Сборка не удалась" + (f" (код {rc})" if rc >= 0 else "") + \
                                   (": " + " | ".join(lines[-2:]) if lines else "")
        if rc == 0:
            try:
                self.publish_boot_files()
            except Exception:
                pass
            self.app.add_log("system", "RTOS-сервер: сборка завершена, data/rtos/pxe-rtos.elf обновлён")
        else:
            self.app.add_log("error", f"RTOS-сервер: {self.build_error or 'сборка не удалась'}")

    def build_status(self) -> dict:
        with self.lock:
            return {
                "build_running": self.build_running,
                "build_error": self.build_error,
                "build_started": self.build_started,
                "build_finished": self.build_finished,
                "build_log": read_tail(self.build_log_path, limit=25, max_line=240),
            }

    # -- shutdown --------------------------------------------------------
    def stop(self) -> None:
        with self.lock:
            self._stop_client_locked()
            self._stop_server_locked()
            proc = self._build_proc
            if proc is not None and proc.poll() is None:
                try:
                    proc.terminate()
                    proc.wait(timeout=1.5)
                except Exception:
                    try:
                        proc.kill()
                    except Exception:
                        pass
            self._build_proc = None
