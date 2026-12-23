"""Application state: config, hosts discovery, files, services."""

from __future__ import annotations

import copy
import errno as _errno
import ipaddress
import json
import os
import re
import secrets
import socket
import tempfile
import threading
import time
import uuid
from collections import deque
from pathlib import Path

from . import __version__, bootmenu, firmware, iscsi, netconsole, netutil, rtos, sandbox, tempos
from .bootmenu import FIRMWARES, FIRMWARE_ORDER
from .dhcp import DHCPCore, DHCPService
from .tftp import TFTPServer

GENERATED_TOP = {"boot.ipxe"}
FIRMWARE_FILE_NAMES = {
    "undionly.kpxe", "ipxe.pxe", "pxelinux.0", "lpxelinux.0", "pxelinux.0",
    "ldlinux.c32", "menu.c32", "vesamenu.c32", "libutil.c32", "libcom32.c32",
    "memdisk", "pxelinux.0", "grub/i386-pc/core.0",
}
SIMPLE_FILE_REF = re.compile(r"^[A-Za-z0-9._+\-]+$")
MODES = ("proxy", "full", "discovery")


def fmt_size(n: int) -> str:
    n = float(n or 0)
    for unit in ("Б", "КБ", "МБ", "ГБ", "ТБ"):
        if n < 1024 or unit == "ТБ":
            if unit == "Б":
                return f"{int(n)} {unit}"
            return f"{n:.1f} {unit}".replace(".", ",")
        n /= 1024.0
    return f"{n:.1f} ТБ"


def sanitize_filename(name: str, fallback: str = "file") -> str:
    raw = (name or "").replace("\\", "/").split("/")[-1].strip()
    s = bootmenu.translit(raw)
    s = re.sub(r"[^A-Za-z0-9._+\-]+", "_", s)
    s = re.sub(r"_+", "_", s).strip("._-")
    if not s:
        s = fallback
    if len(s) > 120:
        stem, dot, ext = s.rpartition(".")
        if dot and 0 < len(ext) <= 12:
            s = stem[:120 - len(ext) - 1].rstrip("._-") + "." + ext
        else:
            s = s[:120].rstrip("._-")
    return s or fallback


def default_config() -> dict:
    return {
        "firmware": "ipxe",
        "mode": "proxy",
        "interface": "",
        "iface_ip": "",
        "menu_timeout": 15,
        "default_entry": "local",
        "tempos_entry_id": "",
        "tempos_ssd_entry_id": "",
        "tempos_cloud_entry_id": "",
        "tempos_cloud_boot_entry_id": "",
        "tempos_cloud_ttl": 3600,
        "iscsi_port": 3260,
        "platform": "both",
        "host_profiles": {},
        "netconsole_port": 6666,
        "iscsi_chap_user": "tempos",
        "iscsi_chap_secret": "",
        "tempos_ssd_size": "16G",
        "entries": [
            {"id": "local", "title": "Локальный диск", "type": "local", "enabled": True},
        ],
        "pool": {
            "start": "", "end": "", "netmask": "255.255.255.0",
            "gateway": "", "dns": "", "lease_time": 3600,
        },
    }


def _atomic_write_text(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix=".tmp-", dir=str(path.parent))
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as f:
            f.write(text)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, path)
    except Exception:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise


def file_category(name: str) -> str:
    low = name.lower()
    if low in FIRMWARE_FILE_NAMES:
        return "firmware"
    ext = low.rsplit(".", 1)[-1] if "." in low else ""
    if ext in ("iso", "img"):
        return "iso"
    if ext in ("zip", "7z", "gz", "xz", "tar", "zst", "rar"):
        return "archive"
    if low.startswith(("vmlinuz", "bzimage", "kernel")) or low in ("linux", "vmlinux"):
        return "kernel"
    if low.startswith(("initrd", "initramfs", "initrd.img")) or low == "initrd":
        return "initrd"
    return "other"


class App:
    def __init__(self, data_dir: str | os.PathLike, http_port: int = 8081, tftp_port: int = 69,
                 iscsi_port: int | None = None, background: bool = True):
        self.data_dir = Path(data_dir).expanduser().resolve()
        self.tftp_root = self.data_dir / "tftp"
        self.config_path = self.data_dir / "config.json"
        self.http_port = int(http_port)
        self.tftp_port = int(tftp_port)
        self.tftp_root.mkdir(parents=True, exist_ok=True)
        (self.tftp_root / "pxelinux.cfg").mkdir(parents=True, exist_ok=True)
        (self.tftp_root / "grub").mkdir(parents=True, exist_ok=True)

        self.lock = threading.RLock()
        self._event_cond = threading.Condition()
        self.rev = 0
        self.hosts: dict[str, dict] = {}
        self.logs: deque[dict] = deque(maxlen=700)
        self._log_seq = 0
        self.dhcp_service: DHCPService | None = None
        self.dhcp_core: DHCPCore | None = None
        self.dhcp_running = False
        self.dhcp_error: str | None = None
        self.dhcp_ports: list[int] = []
        self.tftp_server: TFTPServer | None = None
        self.tftp_running = False
        self.tftp_error: str | None = None
        self.iface_ip_error: str | None = None
        self.nat_info: dict | None = None
        self.nat_wan: str | None = None
        self._stopped = False

        self.config = self._load_config()
        self.tempos: tempos.TemposManager | None = None
        self.iscsi: iscsi.IscsiTargetServer | None = None
        self.netconsole: netconsole.NetconsoleServer | None = None
        self.sandbox: sandbox.SandboxManager | None = None
        self.rtos: rtos.RtosManager | None = None
        self._cloud_reaper_stop: threading.Event | None = None
        self._cloud_reaper_thread: threading.Thread | None = None
        self._iscsi_port = iscsi_port
        self.regenerate(bump=False)
        self.add_log("system", f"PXE Studio {__version__} запущен. Данные: {self.data_dir}", bump=False)
        if background:
            self.start_background()

    def start_background(self) -> None:
        """Start optional background services (TempOS, iSCSI, netconsole, RTOS)."""
        if self.tempos is not None:
            return
        self.tempos = tempos.TemposManager(self)
        iscsi_bind_port = int(self._iscsi_port if self._iscsi_port is not None else (self.config.get("iscsi_port") or 3260))
        self.iscsi = iscsi.IscsiTargetServer(
            self.tempos, host="0.0.0.0",
            port=iscsi_bind_port,
            advertise_ip=self.server_ip() or "192.168.100.1",
        )
        if self.tempos.setup_export():
            self.add_log("system", f"TempOS: NFS-экспорт готов ({self.tempos.dir})", bump=False)
        else:
            self.add_log("error", f"TempOS: NFS-экспорт не настроен: {self.tempos.export_error}", bump=False)
        if self.iscsi.start():
            self.add_log("system", f"TempOS SSD: iSCSI-цель запущена на порту {self.iscsi.port}", bump=False)
        else:
            self.add_log("error", f"TempOS SSD: iSCSI-цель не запущена: {self.iscsi.error}", bump=False)
        self._cloud_reaper_stop = threading.Event()
        self._cloud_reaper_thread = threading.Thread(
            target=self._cloud_reaper_loop, name="tempos-cloud-reaper", daemon=True)
        self._cloud_reaper_thread.start()
        self.netconsole = netconsole.NetconsoleServer(
            int(self.config.get("netconsole_port") or 6666),
            on_line=self._on_netconsole_line,
        )
        if self.netconsole.start():
            self.add_log("system", f"Netconsole-приёмник запущен на UDP-порту {self.netconsole.bound_port}", bump=False)
        else:
            self.add_log("error", f"Netconsole не запущен: {self.netconsole.error}", bump=False)
        self.sandbox = sandbox.SandboxManager(self)
        self.rtos = rtos.RtosManager(self)
        try:
            self.rtos.publish_boot_files()
        except Exception as e:  # noqa: BLE001
            self.add_log("error", f"RTOS: не удалось опубликовать демо-файлы в TFTP-корне: {e}", bump=False)

    # ------------------------------------------------------------------
    # config
    # ------------------------------------------------------------------

    def _load_config(self) -> dict:
        cfg = default_config()
        if self.config_path.is_file():
            try:
                loaded = json.loads(self.config_path.read_text(encoding="utf-8"))
                if isinstance(loaded, dict):
                    for k in ("firmware", "mode", "interface", "iface_ip", "menu_timeout", "default_entry", "tempos_entry_id", "tempos_ssd_entry_id", "tempos_cloud_entry_id", "tempos_cloud_boot_entry_id", "tempos_cloud_ttl", "iscsi_port", "platform", "netconsole_port", "iscsi_chap_user", "iscsi_chap_secret", "tempos_ssd_size"):
                        if k in loaded:
                            cfg[k] = loaded[k]
                    if isinstance(loaded.get("host_profiles"), dict):
                        cfg["host_profiles"] = dict(loaded["host_profiles"])
                    if isinstance(loaded.get("entries"), list):
                        cfg["entries"] = [e for e in loaded["entries"] if isinstance(e, dict) and e.get("id")]
                    if isinstance(loaded.get("pool"), dict):
                        for k in cfg["pool"]:
                            if k in loaded["pool"]:
                                cfg["pool"][k] = loaded["pool"][k]
            except Exception as e:  # noqa: BLE001
                print(f"[config] не удалось прочитать {self.config_path}: {e}; используются настройки по умолчанию")
        if cfg["firmware"] not in FIRMWARES:
            cfg["firmware"] = "ipxe"
        if cfg["mode"] not in MODES:
            cfg["mode"] = "proxy"
        ids = [e["id"] for e in cfg["entries"]]
        if cfg.get("default_entry") not in ids:
            cfg["default_entry"] = ids[0] if ids else ""
        return cfg

    def save_config(self) -> None:
        with self.lock:
            data = json.dumps(self.config, ensure_ascii=False, indent=2)
        _atomic_write_text(self.config_path, data + "\n")

    # ------------------------------------------------------------------
    # notification / logging
    # ------------------------------------------------------------------

    def bump(self) -> None:
        with self._event_cond:
            self.rev += 1
            self._event_cond.notify_all()

    def add_log(self, kind: str, text: str, *, bump: bool = True) -> dict:
        now = time.time()
        with self.lock:
            self._log_seq += 1
            entry = {"id": self._log_seq, "t": now, "kind": kind, "text": text}
            self.logs.append(entry)
        ts = time.strftime("%H:%M:%S", time.localtime(now))
        if not getattr(self, "_quiet_log", False):
            print(f"[{ts}] {kind.upper():<6} {text}", flush=True)
        if bump:
            self.bump()
        return entry

    def wait_for_change(self, last_rev: int, timeout: float = 15.0) -> int:
        with self._event_cond:
            if self.rev == last_rev:
                self._event_cond.wait(timeout)
            return self.rev

    # ------------------------------------------------------------------
    # network helpers
    # ------------------------------------------------------------------

    def chosen_interface(self) -> dict | None:
        return netutil.pick_interface(self.config.get("interface", ""))

    def _static_ip(self, cfg: dict | None = None, iface: dict | None = None) -> str:
        """Static IP configured for the selected interface (iface_ip, CIDR)."""
        cfg = cfg if cfg is not None else self.config
        if not cfg.get("interface") or not cfg.get("iface_ip"):
            return ""
        if iface is not None and iface.get("name") != cfg.get("interface"):
            return ""
        parsed = netutil.parse_cidr(cfg["iface_ip"])
        return str(parsed.ip) if parsed else ""

    def server_ip(self) -> str:
        iface = self.chosen_interface()
        if iface and iface.get("ip"):
            return iface["ip"]
        return self._static_ip(self.config, iface)

    def apply_interface_ip(self) -> bool:
        """Assign the configured static IPv4 address to the selected interface.

        Called on startup and after settings are saved (needs root when the
        address actually has to be changed).
        """
        with self.lock:
            cfg = copy.deepcopy(self.config)
        name = cfg.get("interface") or ""
        cidr = cfg.get("iface_ip") or ""
        self.iface_ip_error = None
        if not name or not cidr:
            return True
        ok, err = netutil.ensure_interface_ip(name, cidr)
        if not ok:
            self.iface_ip_error = err
            self.add_log("error", err)
            return False
        iface = netutil.pick_interface(name)
        if iface and iface.get("ip"):
            self.add_log("system", f"Интерфейс {name}: IPv4 {iface['ip']}/{iface.get('prefix', '')}")
        return True

    def apply_nat(self) -> None:
        """Set up IPv4 MASQUERADE from the selected LAN interface to the default-route WAN."""
        with self.lock:
            cfg = copy.deepcopy(self.config)
        if cfg.get("mode") != "full" or not cfg.get("interface"):
            self.nat_info = None
            return
        if os.geteuid() != 0:
            return
        iface = netutil.pick_interface(cfg["interface"])
        cidr = cfg.get("iface_ip") or ""
        if not cidr and iface and iface.get("ip"):
            cidr = f"{iface['ip']}/{iface.get('prefix', 24)}"
        if not cidr:
            self.nat_info = None
            return
        ok, wan, err = netutil.setup_nat(cfg["interface"], cidr, wan_iface=self.nat_wan)
        subnet = str(netutil.parse_cidr(cidr).network) if netutil.parse_cidr(cidr) else cidr
        self.nat_info = {"enabled": ok, "lan": cfg["interface"], "wan": wan, "subnet": subnet, "error": err}
        if ok:
            self.add_log("system", f"NAT включён: {subnet} ({cfg['interface']}) → {wan} (MASQUERADE)")
        elif err:
            self.add_log("error", f"NAT не настроен: {err}")

    def active_bootfile(self) -> str:
        return FIRMWARES[self.config["firmware"]]["bootfile"]

    def uefi_bootfile(self) -> str:
        meta = FIRMWARES[self.config["firmware"]]
        return meta.get("uefi_bootfile") or "ipxe.efi"

    def regenerate(self, bump: bool = True) -> None:
        with self.lock:
            cfg = copy.deepcopy(self.config)
        server_ip = self.server_ip() or "0.0.0.0"
        files = bootmenu.config_files(cfg, server_ip, self.http_port)
        # Per-host profiles: PXELINUX / GRUB configs for pinned MACs.
        entries = cfg.get("entries", [])
        by_id = {e.get("id"): e for e in entries if e.get("enabled", True)}
        for mac, eid in (cfg.get("host_profiles") or {}).items():
            if eid not in by_id:
                continue
            key = "01-" + mac.replace(":", "-")
            cfg2 = copy.deepcopy(cfg)
            cfg2["default_entry"] = eid
            cfg2["menu_timeout"] = 1
            files[f"pxelinux.cfg/{key}"] = bootmenu.generate_pxelinux(cfg2, server_ip, self.http_port)
            files[f"grub/grub.cfg-{key}"] = bootmenu.generate_grub2(cfg2, server_ip, self.http_port)
            files[f"grub/grub-uefi.cfg-{key}"] = bootmenu.generate_grub2(cfg2, server_ip, self.http_port, uefi=True)
        for rel, text in files.items():
            _atomic_write_text(self.tftp_root / rel, text)
        if bump:
            self.bump()

    # ------------------------------------------------------------------
    # services
    # ------------------------------------------------------------------

    def start_services(self) -> None:
        self.apply_interface_ip()
        self.regenerate(bump=False)
        self.apply_nat()
        self.start_tftp()
        self.restart_dhcp()

    def start_tftp(self) -> None:
        try:
            srv = TFTPServer(
                lambda: str(self.tftp_root), host="0.0.0.0", port=self.tftp_port,
                on_request=self.on_tftp_request, on_complete=self.on_tftp_complete,
            )
            srv.bind()
            srv.start()
            self.tftp_server = srv
            self.tftp_running = True
            self.tftp_error = None
        except OSError as e:
            if e.errno in (_errno.EACCES, _errno.EPERM):
                msg = f"Нет прав для UDP-порта {self.tftp_port}. Запустите через sudo (./run.sh)."
            elif e.errno == _errno.EADDRINUSE:
                msg = f"UDP-порт {self.tftp_port} уже занят другим TFTP-сервером."
            else:
                msg = f"TFTP не запущен: {e.strerror or e}"
            self.tftp_error = msg
            self.tftp_running = False
            self.add_log("error", msg)
        self.bump()

    def restart_dhcp(self) -> None:
        old = self.dhcp_service
        self.dhcp_service = None
        if old is not None:
            old.stop()
            try:
                old.join(timeout=1.5)
            except RuntimeError:
                pass
        self.dhcp_running = False
        self.dhcp_error = None
        self.dhcp_ports = []
        with self.lock:
            cfg = copy.deepcopy(self.config)
        iface = netutil.pick_interface(cfg.get("interface", ""))
        if not iface or not iface.get("ip"):
            self.dhcp_error = "Не найден сетевой интерфейс с IPv4-адресом. Выберите интерфейс в настройках."
            self.bump()
            return
        pool = cfg.get("pool", {})
        server_ip = iface["ip"]
        core = DHCPCore(
            cfg["mode"], server_ip,
            netmask=pool.get("netmask") or "255.255.255.0",
            gateway=pool.get("gateway") or "",
            dns=pool.get("dns") or "",
            pool_start=pool.get("start") or "",
            pool_end=pool.get("end") or "",
            lease_time=int(pool.get("lease_time") or 3600),
            http_base=f"http://{server_ip}:{self.http_port}",
            bootfile_provider=self.active_bootfile,
            uefi_bootfile_provider=self.uefi_bootfile,
            platform=cfg.get("platform", "both"),
            on_event=self._on_dhcp_event,
        )
        self.dhcp_core = core
        ports = [67, 4011] if cfg["mode"] == "proxy" else [67]
        svc = DHCPService(core, interface=iface["name"], ports=ports)
        try:
            svc.bind()
            svc.start()
            self.dhcp_service = svc
            self.dhcp_running = True
            self.dhcp_ports = list(svc.bound_ports)
            mode_names = {"proxy": "proxyDHCP", "full": "полный DHCP", "discovery": "только обнаружение"}
            self.add_log("system", f"DHCP-сервис запущен: {mode_names[cfg['mode']]}, интерфейс {iface['name']} ({server_ip})")
        except Exception as e:  # noqa: BLE001
            self.dhcp_error = str(e)
            self.add_log("error", f"DHCP-сервер не запущен: {e}")
        self.bump()

    def _on_netconsole_line(self, line: dict) -> None:
        self.bump()

    def stop(self) -> None:
        self._stopped = True
        if getattr(self, "rtos", None) is not None:
            try:
                self.rtos.stop()
            except Exception:
                pass
        if getattr(self, "sandbox", None) is not None:
            try:
                self.sandbox.stop()
            except Exception:
                pass
        if getattr(self, "netconsole", None) is not None:
            try:
                self.netconsole.stop()
            except Exception:
                pass
        if getattr(self, "_cloud_reaper_stop", None) is not None:
            self._cloud_reaper_stop.set()
        if getattr(self, "iscsi", None) is not None:
            try:
                self.iscsi.stop()
            except Exception:
                pass
        if self.dhcp_service is not None:
            self.dhcp_service.stop()
            try:
                self.dhcp_service.join(timeout=1.0)
            except RuntimeError:
                pass
            self.dhcp_service = None
        if self.tftp_server is not None:
            self.tftp_server.stop()
            try:
                self.tftp_server.join(timeout=1.0)
            except RuntimeError:
                pass
            self.tftp_server = None

    # ------------------------------------------------------------------
    # host tracking
    # ------------------------------------------------------------------

    def _new_host(self, key: str, mac: str = "", ip: str = "") -> dict:
        now = time.time()
        host = {
            "key": key, "mac": mac, "ip": ip,
            "hostname": "", "vendor": netutil.oui_vendor(mac) if mac else "",
            "arch": None, "arch_name": "", "user_class": "", "vendor_class": "",
            "source": "", "pxe": False, "first_seen": now, "last_seen": now,
            "stage": "Обнаружен", "last_file": "", "events": [],
        }
        self.hosts[key] = host
        # keep the table bounded
        if len(self.hosts) > 400:
            oldest = sorted(self.hosts.values(), key=lambda h: h["last_seen"])[: len(self.hosts) - 400]
            for h in oldest:
                self.hosts.pop(h["key"], None)
        return host

    def _host_event(self, host: dict, text: str, kind: str = "info") -> None:
        host["events"].append({"t": time.time(), "kind": kind, "text": text})
        if len(host["events"]) > 25:
            del host["events"][:-25]

    def _host_for_ip_locked(self, ip: str, *, create: bool = True) -> dict | None:
        for h in self.hosts.values():
            if h.get("ip") == ip and h.get("mac"):
                return h
        # Resolve via kernel ARP cache; it usually knows the client after DHCP.
        mac = netutil.get_arp_table().get(ip, "")
        if mac:
            key = netutil.mac_norm(mac)
            h = self.hosts.get(key)
            if h is None and create:
                h = self._new_host(key, mac=mac, ip=ip)
                h["source"] = "network"
            if h is not None:
                h["ip"] = ip
                h["last_seen"] = time.time()
            return h
        for h in self.hosts.values():
            if h.get("ip") == ip:
                return h
        if not create:
            return None
        h = self._new_host(f"ip:{ip}", ip=ip)
        h["source"] = "network"
        return h

    def _on_dhcp_event(self, text: str, pkt: dict, ip: str | None = None, stage: str | None = None) -> None:
        self.add_log("dhcp", text)
        now = time.time()
        with self.lock:
            mac = netutil.mac_norm(pkt.get("mac", ""))
            # Adopt a host that was first seen only by IP (TFTP/HTTP/ARP).
            if ip and mac and mac not in self.hosts:
                for key, h in list(self.hosts.items()):
                    if not h.get("mac") and h.get("ip") == ip:
                        self.hosts.pop(key, None)
                        h["key"] = mac
                        h["mac"] = mac
                        h["vendor"] = netutil.oui_vendor(mac)
                        self.hosts[mac] = h
                        break
            host = self.hosts.get(mac) if mac else None
            if host is None:
                if not mac:
                    return
                host = self._new_host(mac, mac=mac)
            host["source"] = "dhcp"
            # A machine that was seen booting via PXE stays a PXE host even
            # when the already booted OS later asks for an address without PXE.
            if pkt.get("pxe"):
                host["pxe"] = True
            host["last_seen"] = now
            if pkt.get("hostname"):
                host["hostname"] = pkt["hostname"][:64]
            if pkt.get("arch") is not None:
                host["arch"] = pkt["arch"]
                host["arch_name"] = "UEFI" if pkt.get("uefi") else "BIOS x86"
            if pkt.get("user_class"):
                host["user_class"] = pkt["user_class"][:64]
            if pkt.get("vendor_class"):
                host["vendor_class"] = pkt["vendor_class"][:80]
            if ip and ip != "0.0.0.0":
                host["ip"] = ip
            if stage:
                host["stage"] = stage
            self._host_event(host, text, "dhcp")
        self.bump()

    # -- TFTP callbacks ---------------------------------------------------

    def on_tftp_request(self, ip: str, name: str) -> None:
        self.add_log("tftp", f"TFTP-запрос от {ip}: {name}", bump=False)
        with self.lock:
            host = self._host_for_ip_locked(ip)
            if host:
                host["last_file"] = name
                host["stage"] = f"Загружает по TFTP: {name}"
                host["last_seen"] = time.time()
                self._host_event(host, f"TFTP-запрос: {name}", "tftp")
        self.bump()

    def on_tftp_complete(self, ip: str, name: str, sent: int, error: str | None, duration: float) -> None:
        with self.lock:
            host = self._host_for_ip_locked(ip, create=False)
            if error:
                text = f"TFTP: {name} → {ip}: ошибка «{error}»"
                kind = "error"
                if host:
                    host["stage"] = f"Ошибка TFTP: {name}"
                    self._host_event(host, text, "error")
            else:
                text = f"TFTP: {name} передан клиенту {ip} ({fmt_size(sent)}, {duration:.1f} с)"
                kind = "tftp"
                if host:
                    host["stage"] = f"Получен по TFTP: {name}"
                    host["last_file"] = name
                    host["last_seen"] = time.time()
                    self._host_event(host, text, "tftp")
        self.add_log(kind, text)

    # -- HTTP callbacks ---------------------------------------------------

    def http_event(self, kind: str, name: str, ip: str, mac: str = "", *, ok: bool = True,
                   error: str = "", size: int = 0, duration: float = 0.0) -> None:
        mac = netutil.mac_norm(mac) if mac else ""
        if kind == "script":
            text = (f"iPXE: {ip} получил сценарий меню" if ok else f"iPXE: ошибка выдачи сценария ({error})")
            stage = "iPXE загрузил меню" if ok else "Ошибка загрузки меню"
        else:
            if ok:
                text = f"HTTP: {name} → {ip} ({fmt_size(size)}, {duration:.1f} с)"
                stage = f"Получен по HTTP: {name}"
            else:
                text = f"HTTP: {name} → {ip}: ошибка {error}"
                stage = f"Ошибка HTTP: {name}"
        self.add_log("http" if ok else "error", text)
        with self.lock:
            host = None
            if mac:
                host = self.hosts.get(mac)
                if host is None:
                    host = self._new_host(mac, mac=mac, ip=ip)
                    host["source"] = "network"
                if ip and not host.get("ip"):
                    host["ip"] = ip
            else:
                host = self._host_for_ip_locked(ip)
            if host:
                host["stage"] = stage
                host["last_seen"] = time.time()
                if kind != "script":
                    host["last_file"] = name
                self._host_event(host, text, "http" if ok else "error")
        self.bump()

    # ------------------------------------------------------------------
    # ARP scan / WoL
    # ------------------------------------------------------------------

    def run_scan(self) -> dict:
        with self.lock:
            iface_name = self.config.get("interface", "")
        iface = netutil.pick_interface(iface_name)
        if not iface:
            raise RuntimeError("Не найден интерфейс с IPv4-адресом")
        result = netutil.arp_scan(iface["name"])
        now = time.time()
        with self.lock:
            for item in result["hosts"]:
                mac = netutil.mac_norm(item["mac"])
                ip = item["ip"]
                host = self.hosts.get(mac)
                if host is None:
                    # Maybe this machine was tracked by IP only.
                    for key, h in list(self.hosts.items()):
                        if not h.get("mac") and h.get("ip") == ip:
                            self.hosts.pop(key, None)
                            h["key"] = mac
                            h["mac"] = mac
                            h["vendor"] = netutil.oui_vendor(mac)
                            host = self.hosts[mac] = h
                            break
                if host is None:
                    host = self._new_host(mac, mac=mac, ip=ip)
                    host["source"] = "arp"
                    host["stage"] = "В сети (ARP)"
                host["last_seen"] = max(host["last_seen"], now)
                if not host.get("source"):
                    host["source"] = "arp"
                if not host.get("ip"):
                    host["ip"] = ip
                if host["source"] != "dhcp":
                    host["stage"] = "В сети (ARP)"
                self._host_event(host, f"Найден ARP-сканированием: {ip}", "scan")
        note = " (просканирована только подсеть /24)" if result["truncated"] else ""
        self.add_log("scan", f"ARP-сканирование {iface['name']}: найдено устройств — {len(result['hosts'])}{note}")
        return {"found": len(result["hosts"]), "hosts": result["hosts"], "interface": iface["name"],
                "scanned": result["scanned"], "truncated": result["truncated"]}

    def wake_host(self, mac: str) -> None:
        mac = netutil.mac_norm(mac)
        if len(mac) != 17:
            raise ValueError("Некорректный MAC-адрес")
        iface = netutil.pick_interface(self.config.get("interface", ""))
        with self.lock:
            host = self.hosts.get(mac) or next((h for h in self.hosts.values() if h.get("mac") == mac), None)
            ip = host.get("ip", "") if host else ""
        netutil.send_wol(mac, interface=iface["name"] if iface else "", ip=ip)
        self.add_log("system", f"Wake-on-LAN: magic packet отправлен на {mac}")

    # ------------------------------------------------------------------
    # files
    # ------------------------------------------------------------------

    def list_files(self) -> list[dict]:
        refs: dict[str, list[str]] = {}
        for e in self.config.get("entries", []):
            for field in ("kernel", "initrd", "iso"):
                if e.get(field):
                    refs.setdefault(e[field], []).append(e.get("title") or "Без названия")
        files = []
        try:
            entries = list(self.tftp_root.iterdir())
        except OSError:
            entries = []
        for p in entries:
            name = p.name
            if name.startswith(".") or name in GENERATED_TOP:
                continue
            try:
                if not p.is_file():
                    continue
                st = p.stat()
            except OSError:
                continue
            files.append({
                "name": name, "size": st.st_size, "mtime": int(st.st_mtime),
                "category": file_category(name), "used_by": refs.get(name, []),
                "size_text": fmt_size(st.st_size),
            })
        files.sort(key=lambda f: ({"iso": 0, "kernel": 1, "initrd": 2, "firmware": 3}.get(f["category"], 4), f["name"].lower()))
        return files

    def upload_stream(self, stream, length: int, filename: str, *, overwrite: bool = False) -> dict:
        original = filename or "file"
        clean = sanitize_filename(original)
        if clean in GENERATED_TOP or clean.startswith("."):
            raise ValueError("Это имя зарезервировано сервером")
        if clean.lower().startswith("pxelinux.cfg"):
            clean = "pxelinux.cfg-file"
        with self.lock:
            final = clean
            if not overwrite:
                stem, dot, ext = clean.rpartition(".")
                if not dot:
                    stem, ext = clean, ""
                n = 2
                while (self.tftp_root / final).exists():
                    final = f"{stem}-{n}.{ext}" if ext else f"{stem}-{n}"
                    n += 1
            fd, tmp = tempfile.mkstemp(prefix=".upload-", dir=str(self.tftp_root))
            total = 0
            try:
                with os.fdopen(fd, "wb") as f:
                    remaining = length
                    while remaining > 0:
                        chunk = stream.read(min(256 * 1024, remaining))
                        if not chunk:
                            break
                        f.write(chunk)
                        total += len(chunk)
                        remaining -= len(chunk)
                    f.flush()
                    os.fsync(f.fileno())
                if total != length:
                    raise ValueError("Загрузка прервана: получено меньше данных, чем ожидалось")
                os.replace(tmp, self.tftp_root / final)
            except Exception:
                try:
                    os.unlink(tmp)
                except OSError:
                    pass
                raise
        self.add_log("files", f"Файл загружен: {final} ({fmt_size(total)})" + (f" [был: {original}]" if original != final else ""))
        return {"name": final, "size": total, "original": original, "renamed": final != original}

    def delete_file(self, name: str) -> str:
        if not name or "/" in name or "\\" in name or name in (".", "..") or name in GENERATED_TOP or name.startswith("."):
            raise ValueError("Нельзя удалить этот файл")
        path = self.tftp_root / name
        if not path.is_file():
            raise FileNotFoundError("Файл не найден")
        path.unlink()
        self.add_log("files", f"Файл удалён: {name}")
        self.bump()
        return name

    def resolve_public_file(self, name: str) -> Path | None:
        """Resolve a top-level TFTP file for HTTP serving (/files/<name>)."""
        if not name or "/" in name or "\\" in name or "\x00" in name or name in (".", ".."):
            return None
        root = self.tftp_root.resolve()
        path = (root / name).resolve()
        try:
            if os.path.commonpath([str(root), str(path)]) != str(root):
                return None
        except ValueError:
            return None
        return path if path.is_file() else None

    # ------------------------------------------------------------------
    # boot entries
    # ------------------------------------------------------------------

    @staticmethod
    def _file_ref(value, field: str, required: bool) -> str:
        s = str(value or "").strip()
        if not s:
            if required:
                raise ValueError(f"Не указан файл ({field})")
            return ""
        if not SIMPLE_FILE_REF.match(s) or s in (".", ".."):
            raise ValueError(f"Недопустимое имя файла в поле «{field}»")
        return s

    def _clean_entry(self, data: dict, entry_id: str) -> dict:
        title = str(data.get("title") or "").strip()
        title = re.sub(r"\s+", " ", title)[:80] or "Без названия"
        etype = data.get("type")
        if etype not in ("linux", "iso", "local", "iscsi", "wimboot", "rtos"):
            raise ValueError("Неизвестный тип загрузочной записи")
        entry = {"id": entry_id, "title": title, "type": etype, "enabled": bool(data.get("enabled", True))}
        if etype == "linux":
            entry["kernel"] = self._file_ref(data.get("kernel"), "ядро", True)
            entry["initrd"] = self._file_ref(data.get("initrd"), "initrd", False)
            cmd = bootmenu.clean_cmdline(str(data.get("cmdline") or ""), strip_initrd=True)
            entry["cmdline"] = cmd[:1000]
        elif etype == "iso":
            entry["iso"] = self._file_ref(data.get("iso"), "ISO-образ", True)
        elif etype == "iscsi":
            entry["cloud"] = bool(data.get("cloud", False))
        elif etype == "wimboot":
            entry["wim"] = self._file_ref(data.get("wim"), "boot.wim", True)
            entry["bcd"] = self._file_ref(data.get("bcd"), "BCD", True)
            entry["sdi"] = self._file_ref(data.get("sdi"), "boot.sdi", True)
            entry["bootmgr"] = self._file_ref(data.get("bootmgr"), "bootmgr", False)
        return entry

    def _find_entry(self, entry_id: str) -> tuple[int, dict] | tuple[None, None]:
        for i, e in enumerate(self.config.get("entries", [])):
            if e.get("id") == entry_id:
                return i, e
        return None, None

    def create_entry(self, data: dict) -> dict:
        entry_id = "e" + uuid.uuid4().hex[:8]
        entry = self._clean_entry(data, entry_id)
        with self.lock:
            self.config["entries"].append(entry)
            if not self.config.get("default_entry"):
                self.config["default_entry"] = entry_id
            self.save_config()
        self.regenerate(bump=False)
        self.add_log("config", f"Добавлена загрузочная запись: «{entry['title']}»")
        return entry

    def update_entry(self, entry_id: str, data: dict) -> dict:
        with self.lock:
            idx, existing = self._find_entry(entry_id)
            if existing is None:
                raise KeyError("Запись не найдена")
            merged = dict(existing)
            merged.update(data)
            merged["id"] = entry_id
            entry = self._clean_entry(merged, entry_id)
            self.config["entries"][idx] = entry
            self.save_config()
        self.regenerate(bump=False)
        self.add_log("config", f"Запись изменена: «{entry['title']}»")
        return entry

    def delete_entry(self, entry_id: str) -> None:
        with self.lock:
            idx, existing = self._find_entry(entry_id)
            if existing is None:
                raise KeyError("Запись не найдена")
            self.config["entries"].pop(idx)
            if self.config.get("default_entry") == entry_id:
                self.config["default_entry"] = self.config["entries"][0]["id"] if self.config["entries"] else ""
            self.save_config()
        self.regenerate(bump=False)
        self.add_log("config", f"Запись удалена: «{existing.get('title', '')}»")

    def reorder_entries(self, ids: list[str]) -> None:
        with self.lock:
            current = self.config.get("entries", [])
            by_id = {e["id"]: e for e in current}
            if sorted(ids) != sorted(by_id.keys()):
                raise ValueError("Некорректный список записей")
            self.config["entries"] = [by_id[i] for i in ids]
            self.save_config()
        self.regenerate(bump=False)
        self.bump()

    def set_default_entry(self, entry_id: str) -> None:
        with self.lock:
            ids = [e["id"] for e in self.config.get("entries", [])]
            if entry_id and entry_id not in ids:
                raise ValueError("Запись не найдена")
            self.config["default_entry"] = entry_id
            self.save_config()
        self.regenerate(bump=False)
        self.add_log("config", "Запись по умолчанию изменена")
        self.bump()

    # ------------------------------------------------------------------
    # firmware / settings
    # ------------------------------------------------------------------

    def set_firmware(self, fw_id: str) -> None:
        if fw_id not in FIRMWARES:
            raise ValueError("Неизвестная прошивка")
        with self.lock:
            if self.config["firmware"] == fw_id:
                return
            self.config["firmware"] = fw_id
            self.save_config()
        self.regenerate(bump=False)
        self.add_log("config", f"Активная прошивка: {FIRMWARES[fw_id]['name']}")
        self.bump()

    def update_settings(self, data: dict, *, apply_ip: bool = True, restart: bool = True) -> dict:
        with self.lock:
            cfg = copy.deepcopy(self.config)
        if "mode" in data:
            if data["mode"] not in MODES:
                raise ValueError("Неизвестный режим работы DHCP")
            cfg["mode"] = data["mode"]
        assign_ip = False
        if "interface" in data:
            iface_name = str(data["interface"] or "")
            if "iface_ip" in data:
                new_ip = str(data["iface_ip"] or "").strip()
            else:
                # Interface changed without an explicit address: do not carry
                # the old interface's static address over to the new one.
                new_ip = ""
            if iface_name:
                iface = netutil.pick_interface(iface_name)
                if iface is None:
                    raise ValueError("Выбранный интерфейс не найден")
                if new_ip and netutil.parse_cidr(new_ip) is None:
                    raise ValueError("Некорректный IP-адрес интерфейса (ожидается вид 192.168.100.1/24)")
                if not iface.get("ip") and not new_ip:
                    raise ValueError("У выбранного интерфейса нет IPv4-адреса. Укажите IP-адрес сервера (CIDR), например 192.168.100.1/24")
                assign_ip = bool(new_ip)
            cfg["iface_ip"] = new_ip
            cfg["interface"] = iface_name
        elif "iface_ip" in data:
            new_ip = str(data["iface_ip"] or "").strip()
            if new_ip and netutil.parse_cidr(new_ip) is None:
                raise ValueError("Некорректный IP-адрес интерфейса (ожидается вид 192.168.100.1/24)")
            cfg["iface_ip"] = new_ip
            assign_ip = bool(new_ip and cfg.get("interface"))
        if "menu_timeout" in data:
            try:
                t = int(data["menu_timeout"])
            except (TypeError, ValueError):
                raise ValueError("Таймаут меню должен быть числом")
            if not 0 <= t <= 600:
                raise ValueError("Таймаут меню: допустимо 0…600 секунд")
            cfg["menu_timeout"] = t
        if "default_entry" in data:
            de = str(data["default_entry"] or "")
            if de and de not in [e["id"] for e in cfg.get("entries", [])]:
                raise ValueError("Запись по умолчанию не найдена")
            cfg["default_entry"] = de
        pool = dict(cfg.get("pool", {}))
        if isinstance(data.get("pool"), dict):
            for k in ("start", "end", "netmask", "gateway", "dns", "lease_time"):
                if k in data["pool"]:
                    pool[k] = data["pool"][k]
        for k in ("start", "end", "netmask", "gateway", "dns"):
            pool[k] = str(pool.get(k) or "").strip()
        try:
            pool["lease_time"] = int(pool.get("lease_time") or 3600)
        except (TypeError, ValueError):
            raise ValueError("Время аренды должно быть числом секунд")
        if not 60 <= pool["lease_time"] <= 604800:
            raise ValueError("Время аренды: допустимо 60…604800 секунд")
        if pool["netmask"]:
            try:
                ipaddress.IPv4Network(f"0.0.0.0/{pool['netmask']}", strict=False)
            except ValueError:
                raise ValueError("Некорректная маска подсети")
        else:
            pool["netmask"] = "255.255.255.0"
        for key, label in (("start", "начало пула"), ("end", "конец пула"), ("gateway", "шлюз"), ("dns", "DNS")):
            if pool[key]:
                try:
                    ipaddress.IPv4Address(pool[key])
                except ValueError:
                    raise ValueError(f"Некорректный IP-адрес: {label}")
        if pool["start"] and pool["end"]:
            net = ipaddress.IPv4Network(f"{pool['start']}/{pool['netmask']}", strict=False)
            a, b = ipaddress.IPv4Address(pool["start"]), ipaddress.IPv4Address(pool["end"])
            if a > b:
                raise ValueError("Начало пула больше конца пула")
            if b not in net or a not in net:
                raise ValueError("Пул должен находиться внутри подсети, заданной маской")
            if a == net.network_address or a == net.broadcast_address or b == net.network_address or b == net.broadcast_address:
                raise ValueError("Адрес сети и широковещательный адрес нельзя использовать в пуле")
            if pool["gateway"] and a <= ipaddress.IPv4Address(pool["gateway"]) <= b:
                raise ValueError("Шлюз не должен попадать в диапазон пула")
        if cfg["mode"] == "full" and not (pool["start"] and pool["end"]):
            raise ValueError("Для полного DHCP-сервера укажите начало и конец пула адресов")
        cfg["pool"] = pool
        if "platform" in data:
            pl = str(data.get("platform") or "both")
            if pl not in ("both", "bios", "uefi"):
                raise ValueError("Некорректная платформа загрузки")
            cfg["platform"] = pl
        if "tempos_ssd_size" in data:
            sz = str(data.get("tempos_ssd_size") or "16G").upper()
            if sz not in tempos.SSD_SIZES:
                raise ValueError("Некорректный размер сетевого SSD")
            cfg["tempos_ssd_size"] = sz
        if assign_ip and apply_ip:
            ok, err = netutil.ensure_interface_ip(cfg["interface"], cfg["iface_ip"])
            if not ok:
                raise ValueError(err)
            self.iface_ip_error = None
        with self.lock:
            self.config = cfg
            self.save_config()
        self.regenerate(bump=False)
        if not restart:
            mode_names = {"proxy": "proxyDHCP", "full": "полный DHCP", "discovery": "только обнаружение"}
            self.add_log("config", f"Настройки сохранены: режим {mode_names[cfg['mode']]}, интерфейс {cfg.get('interface') or 'авто'}")
            return cfg
        self.apply_nat()
        self.restart_dhcp()
        if self.tempos is not None:
            self.tempos.setup_export()
        if getattr(self, "iscsi", None) is not None:
            self.iscsi.advertise_ip = self.server_ip() or "192.168.100.1"
        mode_names = {"proxy": "proxyDHCP", "full": "полный DHCP", "discovery": "только обнаружение"}
        self.add_log("config", f"Настройки применены: режим {mode_names[cfg['mode']]}, интерфейс {cfg.get('interface') or 'авто'}")
        return cfg

    # ------------------------------------------------------------------
    # TempOS mode
    # ------------------------------------------------------------------

    def _tempos_entry(self) -> dict | None:
        eid = self.config.get("tempos_entry_id") or ""
        for e in self.config.get("entries", []):
            if e.get("id") == eid:
                return e
        for e in self.config.get("entries", []):
            if e.get("type") == "linux" and "tempos=1" in (e.get("cmdline") or ""):
                return e
        return None

    def _tempos_ssd_entry(self) -> dict | None:
        eid = self.config.get("tempos_ssd_entry_id") or ""
        for e in self.config.get("entries", []):
            if e.get("id") == eid and e.get("type") == "iscsi":
                return e
        for e in self.config.get("entries", []):
            if e.get("type") == "iscsi":
                return e
        return None

    def set_tempos_chap(self, enabled: bool, user: str = "", secret: str = "") -> dict:
        with self.lock:
            if user:
                self.config["iscsi_chap_user"] = re.sub(r"[^A-Za-z0-9._-]", "", user)[:32] or "tempos"
            if enabled:
                sec = str(secret or "").strip() or str(self.config.get("iscsi_chap_secret") or "")
                if not sec:
                    sec = secrets.token_urlsafe(12)
                self.config["iscsi_chap_secret"] = sec
                self.config["iscsi_chap_user"] = self.config.get("iscsi_chap_user") or "tempos"
                msg = "TempOS SSD: CHAP-аутентификация включена"
            else:
                self.config["iscsi_chap_secret"] = ""
                msg = "TempOS SSD: CHAP-аутентификация выключена"
            self.save_config()
        self.add_log("config", msg)
        return {"enabled": bool(self.config.get("iscsi_chap_secret")),
                "user": self.config.get("iscsi_chap_user") or "tempos",
                "secret": self.config.get("iscsi_chap_secret") or ""}

    def _tempos_snapshot(self) -> dict:
        entry = self._tempos_entry()
        ssd_entry = self._tempos_ssd_entry()
        cloud_live, cloud_boot = self._tempos_cloud_entries()
        info = self.tempos.snapshot()
        server_ip = self.server_ip() or "192.168.100.1"
        isc = getattr(self, "iscsi", None)
        port = isc.port if isc is not None else int(self.config.get("iscsi_port") or 3260)
        return {
            **info,
            "entry": copy.deepcopy(entry) if entry else None,
            "title": tempos.TITLE,
            "ssd_entry": copy.deepcopy(ssd_entry) if ssd_entry else None,
            "ssd_title": tempos.TITLE_SSD_BOOT,
            "cloud_entry": copy.deepcopy(cloud_live) if cloud_live else None,
            "cloud_boot_entry": copy.deepcopy(cloud_boot) if cloud_boot else None,
            "cloud_title": tempos.TITLE_CLOUD,
            "cloud_boot_title": tempos.TITLE_CLOUD_BOOT,
            "cloud_enabled": bool(cloud_live and cloud_live.get("enabled", True)),
            "cloud_iqn_prefix": "iqn.2026-12.pxe-studio:cloud:",
            "iscsi_ok": bool(isc.running) if isc is not None else False,
            "iscsi_error": (isc.error if isc is not None else "iSCSI-сервер не запущен"),
            "chap_enabled": bool(self.config.get("iscsi_chap_secret")),
            "chap_user": self.config.get("iscsi_chap_user") or "tempos",
            "chap_secret": self.config.get("iscsi_chap_secret") or "",
            "iscsi_port": port,
            "ssd_portal": f"{server_ip}:{port}",
        }

    def set_tempos_entry(self, enabled: bool) -> dict:
        with self.lock:
            entries = self.config.setdefault("entries", [])
            entry = None
            eid = self.config.get("tempos_entry_id") or ""
            for e in entries:
                if e.get("id") == eid:
                    entry = e
                    break
            if entry is None:
                for e in entries:
                    if e.get("type") == "linux" and "tempos=1" in (e.get("cmdline") or ""):
                        entry = e
                        break
            if enabled:
                if entry is None:
                    used = {e.get("id") for e in entries}
                    base = "tempos"
                    eid = base
                    n = 2
                    while eid in used:
                        eid = f"{base}{n}"
                        n += 1
                    entry = {
                        "id": eid,
                        "title": tempos.TITLE,
                        "type": "linux",
                        "enabled": True,
                        "kernel": "gentoo-kernel",
                        "initrd": "gentoo-pxe.igz",
                        "cmdline": tempos.CMDLINE,
                    }
                    entries.append(entry)
                else:
                    entry["enabled"] = True
                    if entry.get("type") == "linux" and "tempos=1" in (entry.get("cmdline") or ""):
                        entry["cmdline"] = tempos.CMDLINE
                if not self.config.get("default_entry"):
                    self.config["default_entry"] = entry["id"]
                self.config["tempos_entry_id"] = entry["id"]
                msg = f"TempOS: запись включена («{entry['title']}»)"
            else:
                if entry is not None:
                    entry["enabled"] = False
                msg = "TempOS: запись выключена"
            self.save_config()
        self.regenerate(bump=False)
        self.add_log("config", msg)
        return entry

    def set_tempos_ssd_entry(self, enabled: bool) -> dict | None:
        with self.lock:
            entries = self.config.setdefault("entries", [])
            entry = None
            eid = self.config.get("tempos_ssd_entry_id") or ""
            for e in entries:
                if e.get("id") == eid and e.get("type") == "iscsi":
                    entry = e
                    break
            if entry is None:
                for e in entries:
                    if e.get("type") == "iscsi":
                        entry = e
                        break
            if enabled:
                if entry is None:
                    used = {e.get("id") for e in entries}
                    eid = "temposssd"
                    n = 2
                    while eid in used:
                        eid = f"temposssd{n}"
                        n += 1
                    entry = {
                        "id": eid,
                        "title": tempos.TITLE_SSD_BOOT,
                        "type": "iscsi",
                        "enabled": True,
                    }
                    entries.append(entry)
                else:
                    entry["enabled"] = True
                self.config["tempos_ssd_entry_id"] = entry["id"]
                msg = f"TempOS SSD: запись включена («{entry['title']}»)"
            else:
                if entry is not None:
                    entry["enabled"] = False
                msg = "TempOS SSD: запись выключена"
            self.save_config()
        self.regenerate(bump=False)
        self.add_log("config", msg)
        return entry

    def add_tempos_profile(self, title: str, image: str) -> dict:
        """Create a TempOS Live entry for another Linux squashfs rootfs image."""
        image = self._file_ref(image, "rootfs", True)
        if not (self.tftp_root / image).is_file():
            raise ValueError("Файл rootfs не найден в TFTP-корне")
        if not (self.tftp_root / "gentoo-kernel").is_file() or not (self.tftp_root / "gentoo-pxe.igz").is_file():
            raise ValueError("Нужны файлы gentoo-kernel и gentoo-pxe.igz в TFTP-корне")
        name = re.sub(r"\s+", " ", str(title or "").strip())[:60] or Path(image).stem
        base = re.sub(r"[^a-z0-9_-]", "", Path(image).stem.lower())[:24] or "os"
        with self.lock:
            used = set()
            for e in self.config.get("entries", []):
                mm = re.search(r"(?:^|\s)tempos_profile=([a-z0-9_-]+)", e.get("cmdline") or "")
                if mm:
                    used.add(mm.group(1))
            slug = base
            n = 2
            while slug in used:
                slug = f"{base}{n}"
                n += 1
            cmdline = (
                f"root=live:{{http}}/files/{image} rd.live.dir=/ rd.live.squashimg=image.squashfs "
                "ip=dhcp rd.neednet=1 rd.live.overlay.nouserconfirmprompt cdroot vga=791 "
                f"tempos=1 tempos_profile={slug} tempos_ui=0 "
                "rd.overlay=/dev/loop0:/upper iomem=relaxed"
            )
            entry_id = "e" + uuid.uuid4().hex[:8]
            entry = {
                "id": entry_id,
                "title": f"TempOS Live — {name}"[:80],
                "type": "linux",
                "enabled": True,
                "kernel": "gentoo-kernel",
                "initrd": "gentoo-pxe.igz",
                "cmdline": cmdline,
            }
            self.config.setdefault("entries", []).append(entry)
            self.save_config()
        self.regenerate(bump=False)
        self.add_log("config", f"TempOS: добавлен профиль ОС «{name}» ({image})")
        return entry

    def _cloud_reaper_loop(self) -> None:
        stop = self._cloud_reaper_stop
        while not stop.wait(5.0):
            try:
                wiped = self.tempos.reap_cloud()
            except Exception:
                continue
            if wiped:
                isc = getattr(self, "iscsi", None)
                if isc is not None:
                    try:
                        isc.drop_connections_for(wiped)
                    except Exception:
                        pass
                try:
                    self.add_log("system", "TempOS Облако: истёк час, система на iSCSI стёрта: " + ", ".join(wiped))
                except Exception:
                    pass

    def _tempos_cloud_entries(self) -> tuple[dict | None, dict | None]:
        live = None
        boot = None
        eid = self.config.get("tempos_cloud_entry_id") or ""
        bid = self.config.get("tempos_cloud_boot_entry_id") or ""
        for e in self.config.get("entries", []):
            if e.get("id") == eid or (e.get("type") == "linux" and "tempos_cloud=1" in (e.get("cmdline") or "")):
                live = e
            if e.get("id") == bid or (e.get("type") == "iscsi" and e.get("cloud")):
                boot = e
        return live, boot

    def set_tempos_cloud(self, enabled: bool) -> dict:
        live_cmd = (
            "root=live:{http}/files/gentoo-image.squashfs rd.live.dir=/ rd.live.squashimg=image.squashfs "
            "ip=dhcp rd.neednet=1 rd.live.overlay.nouserconfirmprompt cdroot vga=791 "
            "tempos=1 tempos_cloud=1 tempos_profile=cloud "
            "rd.overlay=/dev/loop0:/upper iomem=relaxed"
        )
        with self.lock:
            entries = self.config.setdefault("entries", [])
            live, boot = self._tempos_cloud_entries()
            if enabled:
                used = {e.get("id") for e in entries}
                if live is None:
                    eid = "temposcloud"
                    n = 2
                    while eid in used:
                        eid = f"temposcloud{n}"
                        n += 1
                    live = {
                        "id": eid,
                        "title": tempos.TITLE_CLOUD,
                        "type": "linux",
                        "enabled": True,
                        "kernel": "gentoo-kernel",
                        "initrd": "gentoo-pxe.igz",
                        "cmdline": live_cmd,
                    }
                    entries.append(live)
                else:
                    live["enabled"] = True
                    live["cmdline"] = live_cmd
                used = {e.get("id") for e in entries}
                if boot is None:
                    bid = "temposcloudboot"
                    n = 2
                    while bid in used:
                        bid = f"temposcloudboot{n}"
                        n += 1
                    boot = {
                        "id": bid,
                        "title": tempos.TITLE_CLOUD_BOOT,
                        "type": "iscsi",
                        "enabled": True,
                        "cloud": True,
                    }
                    entries.append(boot)
                else:
                    boot["enabled"] = True
                    boot["cloud"] = True
                self.config["tempos_cloud_entry_id"] = live["id"]
                self.config["tempos_cloud_boot_entry_id"] = boot["id"]
                msg = f"TempOS Облако: включён режим сброса через {int(self.tempos._cloud_ttl() // 60)} мин."
            else:
                if live is not None:
                    live["enabled"] = False
                if boot is not None:
                    boot["enabled"] = False
                msg = "TempOS Облако: облачный режим выключен"
            self.save_config()
        self.regenerate(bump=False)
        self.add_log("config", msg)
        return {"live": live, "boot": boot}

    # ------------------------------------------------------------------
    # state snapshot for UI / SSE
    # ------------------------------------------------------------------

    def _warnings(self, cfg: dict, iface: dict | None, fw_items: list[dict]) -> list[dict]:
        warnings: list[dict] = []
        if os.geteuid() != 0:
            warnings.append({"level": "error", "text": "Программа запущена без прав root — порты DHCP (67/4011) и TFTP (69) недоступны. Запустите ./run.sh (он сам попросит sudo) или sudo python3 -m pxe_studio."})
        if self.dhcp_error:
            warnings.append({"level": "error", "text": self.dhcp_error})
        if self.tftp_error:
            warnings.append({"level": "error", "text": self.tftp_error})
        if self.iface_ip_error:
            warnings.append({"level": "error", "text": self.iface_ip_error})
        if cfg.get("mode") == "full" and self.nat_info and self.nat_info.get("error"):
            warnings.append({"level": "error", "text": "NAT: " + self.nat_info["error"]})
        if not iface:
            warnings.append({"level": "error", "text": "Не найден сетевой интерфейс с IPv4-адресом. Выберите интерфейс в настройках."})
        active = next((f for f in fw_items if f["id"] == cfg["firmware"]), None)
        if active and not active["installed"]:
            warnings.append({"level": "warn", "text": f"Активная прошивка {active['name']} не установлена — откройте раздел «Прошивка» и нажмите «Установить»."})
        if active and active["memdisk_missing"] and any(e.get("type") == "iso" and e.get("enabled", True) for e in cfg.get("entries", [])):
            warnings.append({"level": "warn", "text": f"Для ISO-записей в {active['name']} нужен memdisk — переустановите прошивку кнопкой «Установить»."})
        return warnings

    def snapshot(self) -> dict:
        with self.lock:
            cfg = copy.deepcopy(self.config)
            logs = list(self.logs)[-250:]
            hosts = []
            host_profiles = dict(cfg.get("host_profiles") or {})
            for h in self.hosts.values():
                hh = {k: v for k, v in h.items() if k not in ("events",)}
                hh["events"] = list(h.get("events", []))[-12:]
                hh["profile_entry"] = host_profiles.get(self.norm_mac(h.get("mac", "")), "") if h.get("mac") else ""
                hosts.append(hh)
            hosts.sort(key=lambda h: h["last_seen"], reverse=True)
            rev = self.rev
            entries = copy.deepcopy(cfg.get("entries", []))
        ifaces = netutil.list_interfaces()
        iface = netutil.pick_interface(cfg.get("interface", ""))
        fw_items = firmware.firmware_state(self)
        iface_name = iface["name"] if iface else ""
        server_ip = iface["ip"] if (iface and iface.get("ip")) else self._static_ip(cfg, iface)
        http_base = f"http://{server_ip}:{self.http_port}" if server_ip else ""
        status = {
            "version": __version__,
            "is_root": os.geteuid() == 0,
            "interface": iface,
            "interfaces": ifaces,
            "server_ip": server_ip,
            "http_port": self.http_port,
            "tftp_port": self.tftp_server.bound_port if (self.tftp_server and self.tftp_running) else self.tftp_port,
            "dhcp": {
                "running": self.dhcp_running,
                "error": self.dhcp_error or "",
                "mode": cfg["mode"],
                "ports": list(self.dhcp_ports),
                "leases": len(self.dhcp_core.leases) if self.dhcp_core else 0,
            },
            "tftp": {
                "running": self.tftp_running,
                "error": self.tftp_error or "",
                "port": self.tftp_server.bound_port if (self.tftp_server and self.tftp_running) else self.tftp_port,
                "root": str(self.tftp_root),
            },
            "http": {"running": True, "port": self.http_port, "base": http_base},
            "nat": self.nat_info or {"enabled": False, "lan": cfg.get("interface", ""), "wan": "", "subnet": "", "error": ""},
            "warnings": self._warnings(cfg, iface, fw_items),
        }
        return {
            "rev": rev,
            "now": time.time(),
            "config": cfg,
            "entries": entries,
            "firmware": {"active": cfg["firmware"], "order": FIRMWARE_ORDER, "items": fw_items},
            "hosts": hosts,
            "logs": logs,
            "files": self.list_files(),
            "status": status,
            "netconsole": {
                "running": bool(getattr(self, "netconsole", None) and self.netconsole.running),
                "port": int(getattr(self, "netconsole", None).bound_port if getattr(self, "netconsole", None) and self.netconsole.bound_port else (cfg.get("netconsole_port") or 6666)),
                "error": getattr(self, "netconsole", None).error if getattr(self, "netconsole", None) else "",
                "lines": self.netconsole.snapshot() if getattr(self, "netconsole", None) else [],
            },
            "tempos": self._tempos_snapshot(),
            "sandbox": self.sandbox.status() if getattr(self, "sandbox", None) is not None else {"running": False},
            "rtos": self.rtos.compact_status() if getattr(self, "rtos", None) is not None else {"server_running": False, "client_running": False},
            "limits": {"http_port": self.http_port},
        }

    def preview(self, fw: str, mac: str = "") -> str:
        if fw not in FIRMWARES:
            raise ValueError("Неизвестная прошивка")
        with self.lock:
            cfg = copy.deepcopy(self.config)
        return bootmenu.generate_for(fw, cfg, self.server_ip() or "0.0.0.0", self.http_port, host_mac=mac)

    # ------------------------------------------------------------------
    # per-host profiles & netconsole
    # ------------------------------------------------------------------

    def norm_mac(self, mac: str) -> str:
        h = re.sub(r"[^0-9a-f]", "", (mac or "").lower())
        if len(h) != 12:
            return ""
        return ":".join(h[i:i + 2] for i in range(0, 12, 2))

    def host_profile_entry(self, mac: str) -> str:
        key = self.norm_mac(mac)
        if not key:
            return ""
        with self.lock:
            eid = (self.config.get("host_profiles") or {}).get(key) or ""
            if eid and any(e.get("id") == eid and e.get("enabled", True) for e in self.config.get("entries", [])):
                return eid
        return ""

    def set_host_profile(self, mac: str, entry_id: str) -> dict:
        key = self.norm_mac(mac)
        if not key:
            raise ValueError("Некорректный MAC-адрес")
        with self.lock:
            profiles = self.config.setdefault("host_profiles", {})
            if entry_id:
                if not any(e.get("id") == entry_id for e in self.config.get("entries", [])):
                    raise ValueError("Запись меню не найдена")
                profiles[key] = entry_id
            else:
                profiles.pop(key, None)
            self.save_config()
        self.regenerate(bump=False)
        self.add_log("config", f"Профиль хоста {key}: " + (f"закреплён пункт {entry_id}" if entry_id else "сброшен"))
        return {"mac": key, "entry_id": entry_id}
