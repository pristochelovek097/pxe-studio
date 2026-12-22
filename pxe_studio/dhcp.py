"""DHCP / proxyDHCP / PXE boot server implementation.

The packet logic lives in :class:`DHCPCore` (pure, testable without sockets),
the UDP plumbing lives in :class:`DHCPService`.
"""

from __future__ import annotations

import ipaddress
import re
import selectors
import socket
import struct
import threading
import time
from collections import defaultdict

BOOTREQUEST = 1
BOOTREPLY = 2
MAGIC = b"\x63\x82\x53\x63"
BROADCAST = "255.255.255.255"

ARCH_NAMES = {
    0: "BIOS x86",
    1: "EFI x86 (старый)",
    2: "EFI Itanium",
    3: "EFI x86",
    4: "EFI x86 (старый)",
    5: "EFI ARM 32",
    6: "EFI BC",
    7: "EFI x64",
    8: "EFI x86",
    9: "EFI x64",
    10: "EFI ARM 32",
    11: "EFI ARM 64",
}


# ---------------------------------------------------------------------------
# Packet helpers
# ---------------------------------------------------------------------------

def ip_bytes(ip: str) -> bytes:
    return socket.inet_aton(ip)


def u8(n: int) -> bytes:
    return struct.pack("!B", n)


def u16(n: int) -> bytes:
    return struct.pack("!H", n)


def u32(n: int) -> bytes:
    return struct.pack("!I", n)


def _decode_user_class(raw: bytes) -> str:
    if not raw:
        return ""
    # RFC 3004: list of length-prefixed strings.
    parts = []
    i = 0
    ok = True
    while i < len(raw):
        ln = raw[i]
        if ln == 0 or i + 1 + ln > len(raw):
            ok = False
            break
        parts.append(raw[i + 1:i + 1 + ln])
        i += 1 + ln
    if ok and parts:
        return " ".join(p.decode("ascii", "replace") for p in parts)
    return raw.decode("ascii", "replace")


def parse_packet(data: bytes) -> dict | None:
    if len(data) < 240:
        return None
    try:
        (op, htype, hlen, hops, xid, secs, flags, ciaddr, yiaddr, siaddr, giaddr,
         chaddr, sname, bootfile) = struct.unpack("!BBBBIHH4s4s4s4s16s64s128s", data[:236])
    except struct.error:
        return None
    if data[236:240] != MAGIC:
        return None
    opts: dict[int, bytes] = {}
    i = 240
    n = len(data)
    while i < n:
        code = data[i]
        i += 1
        if code == 0:
            continue
        if code == 255:
            break
        if i >= n:
            break
        ln = data[i]
        i += 1
        if i + ln > n:
            break
        val = data[i:i + ln]
        i += ln
        if code in opts:
            opts[code] = opts[code] + val
        else:
            opts[code] = val

    def s(code: int, default: str = "") -> str:
        raw = opts.get(code)
        if raw is None:
            return default
        return raw.split(b"\x00", 1)[0].decode("utf-8", "replace")

    mac_raw = chaddr[:min(hlen, 16)] if 0 < hlen <= 16 else chaddr[:6]
    mac = ":".join(f"{b:02x}" for b in mac_raw)

    vendor_class = s(60)
    user_class = _decode_user_class(opts.get(77, b""))
    is_pxe = vendor_class.upper().startswith("PXECLIENT")
    is_ipxe = "ipxe" in user_class.lower()

    arch = None
    if 93 in opts and len(opts[93]) >= 2:
        arch = struct.unpack("!H", opts[93][:2])[0]
    else:
        m = re.search(r"Arch:(\d+)", vendor_class)
        if m:
            arch = int(m.group(1))
        elif is_pxe:
            arch = 0
    if is_ipxe and arch is None:
        arch = 0
    uefi = (not is_ipxe) and arch not in (None, 0)

    def opt_ip(code: int) -> str:
        raw = opts.get(code)
        if raw and len(raw) >= 4:
            return socket.inet_ntoa(raw[:4])
        return ""

    return {
        "op": op, "htype": htype, "hlen": hlen, "hops": hops,
        "xid": xid, "secs": secs, "flags": flags,
        "ciaddr": socket.inet_ntoa(ciaddr), "yiaddr": socket.inet_ntoa(yiaddr),
        "siaddr": socket.inet_ntoa(siaddr), "giaddr": socket.inet_ntoa(giaddr),
        "chaddr": chaddr, "mac": mac,
        "sname": sname.split(b"\x00", 1)[0].decode("ascii", "replace"),
        "bootfile": bootfile.split(b"\x00", 1)[0].decode("ascii", "replace"),
        "options": opts,
        "msg_type": opts.get(53, b"\x00")[0] if 53 in opts else 0,
        "hostname": s(12),
        "vendor_class": vendor_class,
        "user_class": user_class,
        "is_pxe": is_pxe,
        "is_ipxe": is_ipxe,
        "pxe": is_pxe or is_ipxe,
        "arch": arch,
        "uefi": uefi,
        "requested_ip": opt_ip(50),
        "server_id": opt_ip(54),
        "param_list": list(opts.get(55, b"")),
    }


def build_packet(
    msg_type: int,
    xid: int,
    chaddr: bytes,
    *,
    ciaddr: str = "0.0.0.0",
    yiaddr: str = "0.0.0.0",
    siaddr: str = "0.0.0.0",
    giaddr: str = "0.0.0.0",
    flags: int = 0,
    options: dict[int, bytes] | None = None,
    bootfile: str = "",
    sname: str = "",
    op: int = BOOTREPLY,
    secs: int = 0,
) -> bytes:
    # htype is Ethernet (1), so the hardware address length is always 6 even
    # when the caller passes the full 16-byte chaddr field from the request.
    hlen = 6 if len(chaddr) >= 6 else len(chaddr)
    chaddr16 = chaddr[:16].ljust(16, b"\x00")
    header = struct.pack(
        "!BBBBIHH4s4s4s4s16s64s128s",
        op, 1, hlen, 0, xid & 0xFFFFFFFF, secs, flags,
        ip_bytes(ciaddr), ip_bytes(yiaddr), ip_bytes(siaddr), ip_bytes(giaddr),
        chaddr16,
        sname.encode("ascii", "replace")[:63].ljust(64, b"\x00"),
        bootfile.encode("ascii", "replace")[:127].ljust(128, b"\x00"),
    )
    all_opts: dict[int, bytes] = {53: u8(msg_type)}
    if options:
        for k, v in options.items():
            all_opts[k] = v
    body = bytearray()
    for code, val in all_opts.items():
        if val is None or len(val) > 255:
            # Long options (like a URL > 255 bytes) cannot be encoded in a
            # single TLV; split across repeated TLVs per RFC 2131.
            raw = val or b""
            for j in range(0, len(raw), 255):
                chunk = raw[j:j + 255]
                body += bytes([code, len(chunk)]) + chunk
            continue
        body += bytes([code, len(val)]) + val
    return header + MAGIC + bytes(body) + b"\xff"


# ---------------------------------------------------------------------------
# Core protocol logic
# ---------------------------------------------------------------------------

class DHCPCore:
    """Stateless-socket DHCP logic: feed packets in, get replies out."""

    def __init__(
        self,
        mode: str,
        server_ip: str,
        *,
        netmask: str = "255.255.255.0",
        gateway: str = "",
        dns: str = "",
        pool_start: str = "",
        pool_end: str = "",
        lease_time: int = 3600,
        http_base: str = "",
        bootfile_provider=None,
        uefi_bootfile_provider=None,
        platform: str = "both",
        on_event=None,
        offer_ttl: float = 60.0,
        lease_ttl: float | None = None,
    ):
        if mode not in ("proxy", "full", "discovery"):
            raise ValueError(f"unknown DHCP mode: {mode}")
        self.mode = mode
        self.server_ip = server_ip
        self.netmask = netmask or "255.255.255.0"
        self.gateway = gateway or ""
        self.dns = dns or ""
        self.lease_time = int(lease_time)
        self.http_base = http_base.rstrip("/") if http_base else ""
        self.bootfile_provider = bootfile_provider or (lambda: None)
        self.uefi_bootfile_provider = uefi_bootfile_provider or (lambda: "ipxe.efi")
        self.platform = platform if platform in ("both", "bios", "uefi") else "both"
        self.on_event = on_event or (lambda *a, **kw: None)
        self.offer_ttl = offer_ttl
        self.lease_ttl_override = lease_ttl  # for tests
        self.leases: dict[str, dict] = {}
        self.offers: dict[str, dict] = {}
        self.declined: dict[str, float] = {}
        self._hint = 0

        self.pool: list[int] = []
        self.reserved: set[int] = set()
        self.pool_net: ipaddress.IPv4Network | None = None
        if pool_start and pool_end:
            net = ipaddress.IPv4Network(f"{pool_start}/{self.netmask}", strict=False)
            self.pool_net = net
            lo = int(ipaddress.IPv4Address(pool_start))
            hi = int(ipaddress.IPv4Address(pool_end))
            self.pool = list(range(lo, hi + 1))
            self.reserved = {
                int(net.network_address), int(net.broadcast_address),
                int(ipaddress.IPv4Address(self.server_ip)),
            }
            for extra in (self.gateway, self.dns):
                if extra:
                    try:
                        self.reserved.add(int(ipaddress.IPv4Address(extra)))
                    except ValueError:
                        pass
        self._pool_set: set[int] = set(self.pool) - self.reserved if self.pool else set()
        self._lease_by_ip: dict[str, str] = {}

    # -- events ------------------------------------------------------------

    def _emit(self, text: str, pkt: dict, *, ip: str = "", stage: str = ""):
        self.on_event(text, pkt, ip=ip or None, stage=stage or None)

    # -- leases ------------------------------------------------------------

    def _purge(self, now: float):
        for mac in [m for m, v in self.leases.items() if v["expires"] <= now]:
            del self.leases[mac]
        for mac in [m for m, v in self.offers.items() if v["expires"] <= now]:
            del self.offers[mac]
        for ip in [i for i, exp in self.declined.items() if exp <= now]:
            del self.declined[ip]
        # ensure lease/offer indexes are consistent
        self._lease_by_ip = {v["ip"]: m for m, v in self.leases.items()}

    def _in_pool(self, ip: str) -> bool:
        try:
            n = int(ipaddress.IPv4Address(ip))
        except ValueError:
            return False
        return n in self._pool_set

    def _prepare_pool(self):
        self._pool_set = set(self.pool) - self.reserved

    def _allocate(self, mac: str, now: float) -> str | None:
        if not self.pool:
            return None
        self._purge(now)
        lease = self.leases.get(mac)
        if lease and self._in_pool(lease["ip"]):
            return lease["ip"]
        offer = self.offers.get(mac)
        if offer and self._in_pool(offer["ip"]):
            used_by_other = self._lease_by_ip.get(offer["ip"])
            if used_by_other in (None, mac):
                return offer["ip"]
        leased_ips = {v["ip"] for v in self.leases.values()}
        offered_ips = {v["ip"] for m, v in self.offers.items() if m != mac}
        candidates = [n for n in self.pool if n in self._pool_set]
        if not candidates:
            return None
        start = self._hint % len(candidates)
        for k in range(len(candidates)):
            n = candidates[(start + k) % len(candidates)]
            ip = str(ipaddress.IPv4Address(n))
            if ip in leased_ips or ip in offered_ips or ip in self.declined:
                continue
            self._hint = start + k + 1
            return ip
        return None

    def _valid_request(self, mac: str, ip: str, now: float) -> bool:
        self._purge(now)
        if not self.pool or not self._in_pool(ip):
            return False
        if ip in self.declined:
            return False
        holder = self._lease_by_ip.get(ip)
        if holder is not None and holder != mac:
            return False
        return True

    def _commit(self, mac: str, ip: str, pkt: dict, now: float):
        ttl = self.lease_ttl_override if self.lease_ttl_override is not None else self.lease_time
        old = self.leases.get(mac)
        if old and old["ip"] != ip:
            del self.leases[mac]
        self.leases[mac] = {
            "ip": ip, "expires": now + ttl, "hostname": pkt.get("hostname", ""),
            "mac": mac, "xid": pkt["xid"],
        }
        self.offers.pop(mac, None)
        self._lease_by_ip = {v["ip"]: m for m, v in self.leases.items()}

    def leases_info(self) -> list[dict]:
        now = time.time()
        self._purge(now)
        return [dict(v, ttl_left=int(max(0, v["expires"] - now))) for v in self.leases.values()]

    # -- boot file ---------------------------------------------------------

    def _bootfile_for(self, pkt: dict) -> str | None:
        if pkt["is_ipxe"]:
            if not self.http_base:
                return None
            mac = pkt.get("mac", "")
            return self.http_base + "/boot.ipxe" + (f"?mac={mac}" if mac else "")
        if pkt["is_pxe"]:
            if pkt.get("uefi"):
                try:
                    return self.uefi_bootfile_provider()
                except Exception:
                    return "ipxe.efi"
            return self.bootfile_provider()
        return None

    def _pxe_options(self, bootfile: str, pkt: dict, *, proxy: bool) -> dict[int, bytes]:
        opts: dict[int, bytes] = {
            54: ip_bytes(self.server_ip),
            66: ip_bytes(self.server_ip),
            67: bootfile.encode("ascii", "replace"),
        }
        if proxy and pkt["is_pxe"]:
            opts[60] = b"PXEClient"
        return opts

    def _full_options(self, bootfile: str | None) -> dict[int, bytes]:
        opts: dict[int, bytes] = {
            54: ip_bytes(self.server_ip),
            1: ip_bytes(self.netmask),
            51: u32(self.lease_time),
            58: u32(max(self.lease_time // 2, 1)),
            59: u32(max(self.lease_time * 7 // 8, 1)),
        }
        if self.gateway:
            opts[3] = ip_bytes(self.gateway)
        if self.dns:
            opts[6] = ip_bytes(self.dns)
        if bootfile:
            opts[66] = ip_bytes(self.server_ip)
            opts[67] = bootfile.encode("ascii", "replace")
        return opts

    def _dest(self, pkt: dict, *, broadcast: bool = True) -> tuple[str, int]:
        if pkt["giaddr"] != "0.0.0.0":
            return pkt["giaddr"], 67
        if broadcast:
            return BROADCAST, 68
        if pkt["ciaddr"] != "0.0.0.0":
            return pkt["ciaddr"], 68
        return BROADCAST, 68

    # -- main entry point --------------------------------------------------

    def handle(self, data: bytes, src_addr: str = "", listen_port: int = 67) -> list[tuple[str, int, bytes]]:
        pkt = parse_packet(data)
        if pkt is None or pkt["op"] != BOOTREQUEST:
            return []
        if pkt["mac"] in ("00:00:00:00:00:00", ""):
            return []
        now = time.time()
        msg = pkt["msg_type"]
        # Platform filter: "both" serves Legacy BIOS and UEFI, while "bios" /
        # "uefi" is a hard switch for one platform only.
        if pkt["pxe"] and self.platform in ("bios", "uefi"):
            want_uefi = self.platform == "uefi"
            if pkt["uefi"] != want_uefi:
                if self.mode == "full":
                    # still give an IP in full DHCP mode, but no boot options
                    return self._handle_full(pkt, now, quiet=True)
                if msg == 1:
                    arch_name = ARCH_NAMES.get(pkt["arch"], f"arch {pkt['arch']}")
                    what = "UEFI" if pkt["uefi"] else "Legacy BIOS"
                    self._emit(
                        f"{what}-клиент {pkt['hostname'] or pkt['mac']} ({arch_name}) пропущен — "
                        f"выбран режим {'UEFI' if want_uefi else 'Legacy BIOS'}",
                        pkt, ip=pkt["ciaddr"] if pkt["ciaddr"] != "0.0.0.0" else "",
                        stage=f"{what} — отключён",
                    )
                return []
        if not pkt["pxe"]:
            # Completely ordinary DHCP client (phone, laptop, ...). Only the
            # full DHCP mode deals with those, and quietly so.
            if self.mode == "full":
                return self._handle_full(pkt, now, quiet=False)
            return []
        return self._handle_pxe(pkt, now, listen_port)

    def _handle_pxe(self, pkt: dict, now: float, listen_port: int) -> list[tuple[str, int, bytes]]:
        msg = pkt["msg_type"]
        mac = pkt["mac"]
        xid = pkt["xid"]
        chaddr = pkt["chaddr"]
        arch_name = ARCH_NAMES.get(pkt["arch"], f"arch {pkt['arch']}") if pkt["arch"] is not None else "BIOS x86"
        who = pkt["hostname"] or mac

        if self.mode == "discovery":
            if msg == 1:
                stage = "PXE-клиент обнаружен"
                self._emit(f"PXE-клиент {who} ({arch_name}, {mac}) обнаружен (режим наблюдения)", pkt,
                           ip=pkt["ciaddr"] if pkt["ciaddr"] != "0.0.0.0" else "", stage=stage)
            return []

        bootfile = self._bootfile_for(pkt)
        client_kind = "iPXE" if pkt["is_ipxe"] else "PXE ROM"

        # ---------------- proxyDHCP --------------------------------------
        if self.mode == "proxy":
            if listen_port == 4011:
                if msg != 3:
                    return []
                if not bootfile:
                    return []
                req_ip = pkt["requested_ip"] or pkt["ciaddr"]
                self._emit(f"{client_kind}: {who} запросил параметры загрузки (PXE boot server)",
                           pkt, ip=req_ip if req_ip != "0.0.0.0" else "",
                           stage="Получение параметров загрузки")
                opts = self._pxe_options(bootfile, pkt, proxy=True)
                ack = build_packet(
                    5, xid, chaddr,
                    ciaddr=pkt["ciaddr"], yiaddr=req_ip, siaddr=self.server_ip, giaddr=pkt["giaddr"],
                    flags=0x8000, options=opts, bootfile=bootfile,
                )
                self._emit(f"Отправлен DHCPACK: загрузка «{bootfile}»", pkt,
                           ip=req_ip if req_ip != "0.0.0.0" else "",
                           stage=f"Загрузчик: {bootfile}")
                return [(*self._dest(pkt, broadcast=True), ack)]

            if msg == 1:
                if not bootfile:
                    return []
                self._emit(f"{client_kind}: {who} — DHCPDISCOVER ({arch_name})", pkt, stage="PXE-запрос")
                opts = self._pxe_options(bootfile, pkt, proxy=True)
                offer = build_packet(
                    2, xid, chaddr,
                    ciaddr=pkt["ciaddr"], yiaddr="0.0.0.0", siaddr=self.server_ip, giaddr=pkt["giaddr"],
                    flags=0x8000, options=opts, bootfile=bootfile,
                )
                self._emit(f"Отправлен proxyDHCP OFFER: «{bootfile}»", pkt, stage=f"Предложен загрузчик: {bootfile}")
                return [(*self._dest(pkt, broadcast=True), offer)]

            if msg == 3:
                # Some PXE ROMs send the request straight to :67 with our
                # server-id; honour it the same way as a :4011 boot request.
                # Everything else is addressed to the real DHCP server.
                if pkt["server_id"] != self.server_ip:
                    return []
                if not bootfile:
                    return []
                req_ip = pkt["requested_ip"] or pkt["ciaddr"]
                opts = self._pxe_options(bootfile, pkt, proxy=True)
                ack = build_packet(
                    5, xid, chaddr,
                    ciaddr=pkt["ciaddr"], yiaddr=req_ip, siaddr=self.server_ip, giaddr=pkt["giaddr"],
                    flags=0x8000, options=opts, bootfile=bootfile,
                )
                self._emit(f"Отправлен DHCPACK: загрузка «{bootfile}»", pkt,
                           ip=req_ip if req_ip != "0.0.0.0" else "", stage=f"Загрузчик: {bootfile}")
                return [(*self._dest(pkt, broadcast=True), ack)]
            return []

        if self.mode == "full":
            return self._handle_full(pkt, now, quiet=False, listen_port=listen_port)
        return []

    def _handle_full(self, pkt: dict, now: float, *, quiet: bool = False,
                     listen_port: int = 67) -> list[tuple[str, int, bytes]]:
        msg = pkt["msg_type"]
        mac = pkt["mac"]
        xid = pkt["xid"]
        chaddr = pkt["chaddr"]
        who = pkt["hostname"] or mac
        bootfile = self._bootfile_for(pkt) if (pkt["pxe"] and not quiet) else None
        arch_name = ARCH_NAMES.get(pkt["arch"], "UEFI") if pkt["pxe"] else ""

        def emit(text, **kw):
            if not quiet:
                self._emit(text, pkt, **kw)

        if msg == 1:  # DISCOVER
            ip = self._allocate(mac, now)
            if not ip:
                if not quiet:
                    self._emit("Пул DHCP исчерпан — нет свободных адресов", pkt)
                return []
            self.offers[mac] = {"ip": ip, "expires": now + self.offer_ttl}
            opts = self._full_options(bootfile)
            offer = build_packet(
                2, xid, chaddr, yiaddr=ip, siaddr=self.server_ip if bootfile else "0.0.0.0",
                giaddr=pkt["giaddr"], flags=0x8000, options=opts, bootfile=bootfile or "",
            )
            # Temporarily expose yiaddr for logging/host tracking via closure.
            emit(f"{'iPXE' if pkt['is_ipxe'] else 'PXE'}: {who} — DHCPDISCOVER ({arch_name})" if pkt["pxe"]
                 else f"DHCPDISCOVER от {mac}", ip=ip, stage="PXE-запрос" if pkt["pxe"] else None)
            emit(f"Отправлен DHCPOFFER: {ip}" + (f" → {bootfile}" if bootfile else ""), ip=ip,
                 stage=(f"Предложен загрузчик: {bootfile}" if bootfile else None))
            return [(*self._dest(pkt, broadcast=True), offer)]

        if msg == 3:  # REQUEST
            sid = pkt["server_id"]
            if sid and sid != self.server_ip:
                return []
            req_ip = pkt["requested_ip"] or pkt["ciaddr"]
            if not req_ip or req_ip == "0.0.0.0":
                return []
            if not self._valid_request(mac, req_ip, now):
                if not quiet:
                    emit(f"DHCPREQUEST от {mac} на {req_ip} отклонён (DHCPNAK)", ip=req_ip)
                nak_opts = {54: ip_bytes(self.server_ip), 56: "address not available".encode()}
                nak = build_packet(6, xid, chaddr, giaddr=pkt["giaddr"], flags=0x8000, options=nak_opts)
                return [(*self._dest(pkt, broadcast=True), nak)]
            self._commit(mac, req_ip, pkt, now)
            opts = self._full_options(bootfile)
            ack = build_packet(
                5, xid, chaddr,
                ciaddr=pkt["ciaddr"], yiaddr=req_ip, siaddr=self.server_ip if bootfile else "0.0.0.0",
                giaddr=pkt["giaddr"], flags=0x8000, options=opts, bootfile=bootfile or "",
            )
            emit(f"{'iPXE' if pkt['is_ipxe'] else 'PXE'}: {who} — DHCPREQUEST {req_ip}" if pkt["pxe"]
                 else f"DHCPREQUEST от {mac}", ip=req_ip, stage="PXE-запрос" if pkt["pxe"] else None)
            emit(f"Отправлен DHCPACK: {req_ip}" + (f" → {bootfile}" if bootfile else ""), ip=req_ip,
                 stage=(f"Загрузчик: {bootfile}" if bootfile else None))
            renewing = pkt["ciaddr"] != "0.0.0.0" and pkt["giaddr"] == "0.0.0.0"
            return [(*self._dest(pkt, broadcast=not renewing), ack)]

        if msg == 7:  # RELEASE
            lease = self.leases.get(mac)
            if lease and (not pkt["ciaddr"] or lease["ip"] == pkt["ciaddr"]):
                del self.leases[mac]
                self._lease_by_ip = {v["ip"]: m for m, v in self.leases.items()}
            return []

        if msg == 4:  # DECLINE
            req_ip = pkt["requested_ip"]
            if req_ip:
                self.declined[req_ip] = now + 600
                old = self.leases.get(mac)
                if old and old["ip"] == req_ip:
                    del self.leases[mac]
            return []

        if msg == 8:  # INFORM
            opts = self._full_options(None)
            opts.pop(51, None)
            opts.pop(58, None)
            opts.pop(59, None)
            ack = build_packet(5, xid, chaddr, ciaddr=pkt["ciaddr"], yiaddr="0.0.0.0",
                               giaddr=pkt["giaddr"], options=opts)
            return [(*self._dest(pkt, broadcast=pkt["ciaddr"] == "0.0.0.0"), ack)]
        return []


# ---------------------------------------------------------------------------
# UDP service wrapper
# ---------------------------------------------------------------------------

def _bind_udp(port: int, interface: str) -> socket.socket:
    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
        if interface and hasattr(socket, "SO_BINDTODEVICE"):
            sock.setsockopt(socket.SOL_SOCKET, socket.SO_BINDTODEVICE, interface.encode() + b"\0")
        sock.bind(("0.0.0.0", port))
        return sock
    except Exception:
        sock.close()
        raise


def _friendly_bind_error(port: int, exc: OSError) -> str:
    if isinstance(exc, PermissionError) or getattr(exc, "errno", None) in (1, 13):
        return (f"Нет прав для открытия UDP-порта {port}. Запустите сервер через sudo "
                f"(./run.sh) или от root.")
    import errno as _errno
    if getattr(exc, "errno", None) == _errno.EADDRINUSE:
        return (f"UDP-порт {port} уже занят другим DHCP-сервером. Остановите его "
                f"(dnsmasq/dhcpd/systemd-networkd) или выберите режим «Только обнаружение».")
    if getattr(exc, "errno", None) == _errno.ENODEV:
        return f"Сетевой интерфейс не найден (порт {port})."
    return f"Не удалось занять UDP-порт {port}: {exc.strerror or exc}"


class DHCPService(threading.Thread):
    """Background UDP loop for DHCP / proxyDHCP."""

    def __init__(self, core: DHCPCore, interface: str = "", ports: list[int] | None = None):
        super().__init__(daemon=True, name="pxe-dhcp")
        self.core = core
        self.interface = interface or ""
        if ports is None:
            ports = [67, 4011] if core.mode == "proxy" else [67]
        self.ports = list(ports)
        self.sockets: dict[int, socket.SocketType] = {}
        self.bound_ports: list[int] = []
        self.error: str | None = None
        self._stop = threading.Event()

    def bind(self) -> None:
        """Bind all sockets; raises RuntimeError with a readable message."""
        self.close()
        try:
            for port in self.ports:
                self.sockets[port] = _bind_udp(port, self.interface)
                self.bound_ports.append(port)
        except OSError as e:
            self.close()
            self.bound_ports = []
            raise RuntimeError(_friendly_bind_error(port, e)) from e

    def run(self) -> None:
        sel = selectors.DefaultSelector()
        for port, sock in self.sockets.items():
            sock.setblocking(False)
            sel.register(sock, selectors.EVENT_READ, port)
        try:
            while not self._stop.is_set():
                try:
                    events = sel.select(0.4)
                except (OSError, ValueError):
                    break
                for key, _ in events:
                    port = key.data
                    sock = key.fileobj
                    try:
                        data, addr = sock.recvfrom(8192)
                    except (BlockingIOError, InterruptedError):
                        continue
                    except OSError:
                        if self._stop.is_set():
                            break
                        continue
                    try:
                        replies = self.core.handle(data, addr[0], port)
                    except Exception as e:  # never kill the listener because of one bad packet
                        print(f"[dhcp] ошибка обработки пакета: {e}", flush=True)
                        continue
                    tx = self.sockets.get(port) or self.sockets.get(67)
                    for dest_ip, dest_port, payload in replies:
                        try:
                            tx.sendto(payload, (dest_ip, dest_port))
                        except OSError as e:
                            print(f"[dhcp] не удалось отправить ответ {dest_ip}:{dest_port}: {e}", flush=True)
        finally:
            try:
                sel.close()
            except Exception:
                pass
            self.close()

    def close(self) -> None:
        for sock in list(getattr(self, "sockets", {}).values()):
            try:
                sock.close()
            except OSError:
                pass
        if hasattr(self, "sockets"):
            self.sockets = {}

    def stop(self) -> None:
        self._stop.set()
        # Closing the sockets wakes up select() immediately.
        self.close()
