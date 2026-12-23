"""Linux network helpers: interface info, ARP scan, Wake-on-LAN, OUI lookup."""

from __future__ import annotations

import fcntl
import ipaddress
import os
import select
import socket
import struct
import subprocess
import time

# ---------------------------------------------------------------------------
# Interfaces
# ---------------------------------------------------------------------------

SIOCGIFFLAGS = 0x8913
SIOCGIFADDR = 0x8915
SIOCGIFNETMASK = 0x891B
SIOCGIFHWADDR = 0x8927
IFF_UP = 0x1


def _ifreq(name: str, request: int) -> bytes:
    ifr = struct.pack("256s", name.encode()[:15])
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        return fcntl.ioctl(s.fileno(), request, ifr)
    finally:
        s.close()


def _default_route_iface() -> str | None:
    try:
        with open("/proc/net/route", "r", encoding="ascii", errors="replace") as f:
            next(f)
            best = None
            for line in f:
                parts = line.split()
                if len(parts) < 8:
                    continue
                iface, dest, mask = parts[0], parts[1], parts[7]
                if dest == "00000000" and mask == "00000000":
                    metric = int(parts[6]) if parts[6].isdigit() else 0
                    if best is None or metric < best[0]:
                        best = (metric, iface)
            return best[1] if best else None
    except OSError:
        return None


def _is_wireless(name: str) -> bool:
    return os.path.isdir(f"/sys/class/net/{name}/wireless") or os.path.exists(
        f"/sys/class/net/{name}/phy80211"
    )


def list_interfaces() -> list[dict]:
    """Return IPv4-capable network interfaces, most useful first."""
    result = []
    default_iface = _default_route_iface()
    try:
        names = [name for _, name in socket.if_nameindex()]
    except OSError:
        names = []
    for name in names:
        if name == "lo":
            continue
        info = {"name": name, "ip": "", "netmask": "", "prefix": 0, "mac": "", "is_up": False,
                "is_wireless": _is_wireless(name), "is_default": name == default_iface}
        try:
            flags = struct.unpack("H", _ifreq(name, SIOCGIFFLAGS)[16:18])[0]
            info["is_up"] = bool(flags & IFF_UP)
        except OSError:
            pass
        try:
            raw = _ifreq(name, SIOCGIFHWADDR)[18:24]
            info["mac"] = ":".join(f"{b:02x}" for b in raw)
        except OSError:
            pass
        try:
            ip = socket.inet_ntoa(_ifreq(name, SIOCGIFADDR)[20:24])
            mask = socket.inet_ntoa(_ifreq(name, SIOCGIFNETMASK)[20:24])
            info["ip"] = ip
            info["netmask"] = mask
            net = ipaddress.IPv4Network(f"{ip}/{mask}", strict=False)
            info["prefix"] = net.prefixlen
            info["network"] = str(net.network_address)
            info["broadcast"] = str(net.broadcast_address)
            info["pool_start"], info["pool_end"] = _suggest_pool(net)
        except OSError:
            pass
        result.append(info)

    def sort_key(i):
        return (
            0 if i["is_default"] and not i["is_wireless"] else 1,
            0 if i["is_default"] else 1,
            0 if i["ip"] and not i["is_wireless"] else 1,
            0 if i["ip"] else 1,
            1 if i["is_wireless"] else 0,
            i["name"],
        )

    result.sort(key=sort_key)
    return result


def _suggest_pool(net: ipaddress.IPv4Network) -> tuple[str, str]:
    hosts = list(net.hosts()) if net.num_addresses <= 4096 else []
    if not hosts:
        first = int(net.network_address) + 100
        last = int(net.network_address) + 200
    else:
        first = int(net.network_address) + 100
        last = int(net.network_address) + 200
    lo = int(net.network_address) + 1
    hi = int(net.broadcast_address) - 1
    first = min(max(first, lo), hi)
    last = min(max(last, first), hi)
    return str(ipaddress.IPv4Address(first)), str(ipaddress.IPv4Address(last))


def parse_cidr(text: str) -> ipaddress.IPv4Interface | None:
    """Parse "192.168.100.1/24" (prefix is optional, defaults to /24)."""
    raw = str(text or "").strip()
    if not raw:
        return None
    if "/" not in raw:
        raw += "/24"
    try:
        return ipaddress.IPv4Interface(raw)
    except ValueError:
        return None


def _unmanage_from_networkmanager(name: str) -> None:
    """Detach *name* from NetworkManager so it keeps our static PXE address.

    NetworkManager's default DHCP profile on a dedicated PXE NIC periodically
    clears manually assigned IPv4 addresses and the connected route.  Without
    the subnet route the host (and iPXE clients via HTTP) cannot reach
    ``http://<server>:8081/boot.ipxe`` — the connection hangs forever.
    ``managed no`` is runtime-only and idempotent; the server startup hook
    re-applies it whenever the address has to be ensured.
    """
    if not os.path.exists("/run/NetworkManager/NetworkManager.pid"):
        return
    try:
        r = subprocess.run(["nmcli", "-t", "-f", "DEVICE,STATE", "device", "status"],
                           capture_output=True, text=True, timeout=5)
    except Exception:  # noqa: BLE001
        return
    managed = False
    for line in r.stdout.splitlines():
        dev, _, state = line.partition(":")
        if dev == name and state != "unmanaged":
            managed = True
            break
    if not managed:
        return
    try:
        subprocess.run(["nmcli", "device", "set", name, "managed", "no"],
                       capture_output=True, text=True, timeout=10)
    except Exception:  # noqa: BLE001
        pass


def ensure_interface_ip(name: str, cidr: str) -> tuple[bool, str]:
    """Make sure `name` has the IPv4 address `cidr` (assign it when missing/different).

    Returns (ok, error_message). Requires root only when the address actually
    has to be changed; if the interface already has this address it is a no-op
    apart from re-asserting the connected subnet route and NetworkManager
    unmanagement (root only).
    """
    iface = parse_cidr(cidr)
    if iface is None:
        return False, "Некорректный IP-адрес интерфейса (ожидается вид 192.168.100.1/24)"
    if not name:
        return False, "Сетевой интерфейс не выбран"
    want_ip = str(iface.ip)
    want_prefix = iface.network.prefixlen

    if os.geteuid() != 0:
        cur = pick_interface(name)
        if cur is None:
            return False, f"Сетевой интерфейс {name} не найден"
        if cur.get("ip") == want_ip and cur.get("prefix") == want_prefix:
            return True, ""
        return False, (f"Чтобы назначить адрес {iface} на {name}, нужны права root. "
                       f"Запустите сервер через ./run.sh (sudo).")

    # Release the NIC from NetworkManager first: otherwise it can flush our
    # address and route a few seconds later and PXE/iPXE boot hangs.
    _unmanage_from_networkmanager(name)
    cur = pick_interface(name)
    if cur is None:
        return False, f"Сетевой интерфейс {name} не найден"

    def ensure_route() -> tuple[bool, str]:
        try:
            subprocess.run(
                ["ip", "route", "replace", str(iface.network), "dev", name,
                 "proto", "kernel", "scope", "link", "src", want_ip],
                check=True, capture_output=True, text=True, timeout=10)
            return True, ""
        except FileNotFoundError:
            return False, "Утилита ip (iproute2) не найдена — назначьте маршрут вручную"
        except subprocess.CalledProcessError as e:
            detail = (e.stderr or e.stdout or str(e)).strip()
            return False, f"Не удалось добавить маршрут {iface.network} на {name}: {detail}"
        except Exception as e:  # noqa: BLE001
            return False, f"Не удалось добавить маршрут {iface.network} на {name}: {e}"

    if cur.get("ip") == want_ip and cur.get("prefix") == want_prefix:
        return ensure_route()

    try:
        subprocess.run(["ip", "link", "set", "dev", name, "up"],
                       check=True, capture_output=True, text=True, timeout=10)
        subprocess.run(["ip", "addr", "replace", str(iface), "dev", name],
                       check=True, capture_output=True, text=True, timeout=10)
        # `ip addr replace` only replaces an address with the same prefix; remove
        # the old address so the interface ends up with exactly the chosen IP.
        old_ip, old_prefix = cur.get("ip") or "", cur.get("prefix") or 0
        if old_ip and (old_ip != want_ip or old_prefix != want_prefix):
            subprocess.run(["ip", "addr", "del", f"{old_ip}/{old_prefix}", "dev", name],
                           capture_output=True, text=True, timeout=10)
    except FileNotFoundError:
        return False, "Утилита ip (iproute2) не найдена — назначьте адрес вручную"
    except subprocess.CalledProcessError as e:
        detail = (e.stderr or e.stdout or str(e)).strip()
        return False, f"Не удалось назначить {iface} на {name}: {detail}"
    except Exception as e:  # noqa: BLE001
        return False, f"Не удалось назначить {iface} на {name}: {e}"
    return ensure_route()

def setup_nat(lan_iface: str, lan_cidr: str, wan_iface: str | None = None) -> tuple[bool, str, str]:
    """Enable IPv4 forwarding + MASQUERADE for the LAN subnet via the WAN iface.

    Idempotent: each iptables rule is checked with -C before being appended.
    Returns (ok, wan_iface, error_message).
    """
    iface = parse_cidr(lan_cidr)
    if iface is None:
        return False, "", "Некорректный IP-адрес интерфейса (CIDR)"
    if not lan_iface:
        return False, "", "Сетевой интерфейс не выбран"
    wan = wan_iface or _default_route_iface()
    if not wan:
        return False, "", "Не найден интерфейс с маршрутом по умолчанию (нет интернета?)"
    if wan == lan_iface:
        return False, wan, f"Интерфейс {wan} одновременно LAN и WAN — NAT невозможен"
    try:
        with open("/proc/sys/net/ipv4/ip_forward", "w", encoding="ascii") as f:
            f.write("1")
    except OSError as e:
        return False, wan, f"Не удалось включить ip_forward: {e}"
    subnet = str(iface.network)
    # Insert rules at the TOP of the chains: other software (Docker, zapret,
    # firewall scripts) often appends ACCEPT/DROP rules of its own, and a
    # rule placed after a catch-all DROP never matches.
    rules = [
        ["-t", "nat", "-I", "POSTROUTING", "1", "-s", subnet, "-o", wan, "-j", "MASQUERADE"],
        ["-I", "FORWARD", "1", "-i", lan_iface, "-o", wan, "-s", subnet, "-j", "ACCEPT"],
        ["-I", "FORWARD", "1", "-i", wan, "-o", lan_iface, "-d", subnet,
         "-m", "conntrack", "--ctstate", "RELATED,ESTABLISHED", "-j", "ACCEPT"],
    ]
    for rule in rules:
        delete = list(rule)
        idx = delete.index("-I")
        chain = delete[idx + 1]
        delete[idx:idx + 3] = ["-D", chain]
        try:
            # Drop any old copy (possibly shadowed deeper in the chain), then
            # re-insert it at position 1 so it is always evaluated first.
            for _ in range(20):
                res = subprocess.run(["iptables", "-w", "5", *delete],
                                     capture_output=True, text=True, timeout=10)
                if res.returncode != 0:
                    break
            res = subprocess.run(["iptables", "-w", "5", *rule],
                                 capture_output=True, text=True, timeout=10)
        except FileNotFoundError:
            return False, wan, "Утилита iptables не найдена — настройте NAT вручную"
        except Exception as e:  # noqa: BLE001
            return False, wan, f"Ошибка iptables: {e}"
        if res.returncode != 0:
            detail = (res.stderr or res.stdout or "").strip()
            return False, wan, f"Не удалось добавить правило NAT: {detail}"
    return True, wan, ""


def pick_interface(name: str = "") -> dict | None:
    """Pick the configured interface or a sensible automatic one."""
    ifaces = list_interfaces()
    if name:
        for i in ifaces:
            if i["name"] == name:
                return i
        return None
    with_ip = [i for i in ifaces if i["ip"] and i["is_up"]]
    if not with_ip:
        return None
    return with_ip[0]


def get_arp_table() -> dict[str, str]:
    """Parse /proc/net/arp -> {ip: mac}."""
    table: dict[str, str] = {}
    try:
        with open("/proc/net/arp", "r", encoding="ascii", errors="replace") as f:
            next(f, None)
            for line in f:
                parts = line.split()
                if len(parts) >= 4 and parts[3] != "00:00:00:00:00:00":
                    table[parts[0]] = parts[3].lower()
    except OSError:
        pass
    return table


# ---------------------------------------------------------------------------
# MAC / OUI
# ---------------------------------------------------------------------------

def mac_norm(mac: str) -> str:
    hexs = "".join(c for c in mac.lower() if c in "0123456789abcdef")
    if len(hexs) != 12:
        return mac.lower()
    return ":".join(hexs[i:i + 2] for i in range(0, 12, 2))


def mac_bytes(mac: str) -> bytes:
    return bytes(int(x, 16) for x in mac_norm(mac).split(":"))


_OUI = {
    "52:54:00": "QEMU / KVM",
    "08:00:27": "VirtualBox",
    "00:0c:29": "VMware",
    "00:50:56": "VMware",
    "00:05:69": "VMware",
    "00:1c:14": "VMware",
    "00:15:5d": "Microsoft Hyper-V",
    "00:16:3e": "Xen",
    "00:1c:42": "Parallels",
    "00:03:ff": "Microsoft Virtual PC",
    "00:1c:42": "Parallels",
    "00:e0:4c": "Realtek",
    "00:1b:21": "Intel",
    "3c:97:0e": "Wistron / Acer",
    "00:1e:67": "Intel",
    "00:25:90": "Super Micro",
    "b8:27:eb": "Raspberry Pi Foundation",
    "dc:a6:32": "Raspberry Pi Trading",
    "e4:5f:01": "Raspberry Pi Trading",
    "00:1a:2b": "Asus",
    "00:26:18": "Asus",
    "f4:6d:04": "Asus",
    "00:24:e8": "Dell",
    "b8:2a:72": "Dell",
    "18:03:73": "Dell",
    "00:21:70": "Dell",
    "3c:d9:2b": "HP",
    "00:25:b3": "HP",
    "a0:48:1c": "HP",
    "00:1f:29": "HP",
    "00:e0:4c:68": "Realtek",
    "e0:d5:5e": "Giga-Byte",
    "1c:1b:0d": "Giga-Byte",
    "00:e0:66": "ASIX Electronics",
    "00:13:3b": "Unicorn",
}
_oui_file_loaded = False
_oui_file: dict[str, str] = {}


def _load_oui_file() -> None:
    global _oui_file_loaded
    if _oui_file_loaded:
        return
    _oui_file_loaded = True
    for path in ("/usr/share/hwdata/oui.txt", "/usr/share/misc/oui.txt", "/usr/share/nmap/nmap-mac-prefixes"):
        try:
            with open(path, "r", encoding="utf-8", errors="replace") as f:
                for line in f:
                    if "nmap-mac" in path:
                        parts = line.split(None, 1)
                        if len(parts) == 2 and len(parts[0]) == 6:
                            h = parts[0].lower()
                            _oui_file[f"{h[0:2]}:{h[2:4]}:{h[4:6]}"] = parts[1].strip()
                    elif "(base)" in line:
                        left, right = line.split("(base)", 1)
                        h = left.strip().lower().replace("-", ":")
                        if len(h) == 8:
                            _oui_file[h] = right.strip()
            if _oui_file:
                break
        except OSError:
            continue


def oui_vendor(mac: str) -> str:
    m = mac_norm(mac)
    prefix = m[:8]
    if prefix in _OUI:
        return _OUI[prefix]
    _load_oui_file()
    return _oui_file.get(prefix, "")


# ---------------------------------------------------------------------------
# ARP scan
# ---------------------------------------------------------------------------

def arp_scan(interface: str, timeout: float = 2.5, max_hosts: int = 1022) -> dict:
    """Active ARP sweep of the interface's IPv4 subnet.

    Returns {"hosts": [{"ip", "mac"}], "scanned": n, "truncated": bool}.
    Needs root (CAP_NET_RAW).
    """
    info = pick_interface(interface) if interface else None
    if not info or not info.get("ip"):
        raise RuntimeError("Интерфейс не найден или у него нет IPv4-адреса")
    net = ipaddress.IPv4Network(f"{info['ip']}/{info['netmask']}", strict=False)
    local_ip = ipaddress.IPv4Address(info["ip"])
    local_mac = mac_bytes(info["mac"])

    total = max(net.num_addresses - 2, 0)
    truncated = False
    if total > max_hosts:
        # Scan only the /24 around our address.
        sub = ipaddress.IPv4Network(f"{local_ip}/24", strict=False)
        targets = [str(ip) for ip in sub.hosts() if ip != local_ip]
        truncated = True
    else:
        targets = [str(ip) for ip in net.hosts() if ip != local_ip]

    try:
        sock = socket.socket(socket.AF_PACKET, socket.SOCK_RAW, socket.htons(0x0806))
    except PermissionError as e:
        raise RuntimeError("Для ARP-сканирования нужны права root (CAP_NET_RAW)") from e
    except OSError as e:
        raise RuntimeError(f"Не удалось открыть raw-сокет: {e}") from e

    try:
        sock.bind((info["name"], 0))
        sock.setblocking(False)
        src_ip = local_ip.packed
        for t in targets:
            arp = struct.pack(
                "!HHBBH6s4s6s4s",
                1, 0x0800, 6, 4, 1,
                local_mac, src_ip, b"\x00" * 6, socket.inet_aton(t),
            )
            frame = b"\xff" * 6 + local_mac + struct.pack("!H", 0x0806) + arp
            try:
                sock.send(frame)
            except OSError:
                pass
            time.sleep(0.0007)

        found: dict[str, dict] = {}
        deadline = time.monotonic() + timeout
        while True:
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                break
            r, _, _ = select.select([sock], [], [], min(remaining, 0.25))
            if not r:
                continue
            try:
                data = sock.recv(2048)
            except BlockingIOError:
                continue
            if len(data) < 42 or data[12:14] != b"\x08\x06":
                continue
            htype, ptype, hlen, plen, oper = struct.unpack("!HHBBH", data[14:22])
            if htype != 1 or ptype != 0x0800 or oper != 2:
                continue
            sha = data[22:28]
            spa = socket.inet_ntoa(data[28:32])
            mac = ":".join(f"{b:02x}" for b in sha)
            if mac == info["mac"].lower() or spa == info["ip"]:
                continue
            try:
                if ipaddress.IPv4Address(spa) not in net:
                    continue
            except ValueError:
                continue
            found[mac] = {"ip": spa, "mac": mac}
        return {"hosts": sorted(found.values(), key=lambda h: ipaddress.IPv4Address(h["ip"])),
                "scanned": len(targets), "truncated": truncated}
    finally:
        sock.close()


# ---------------------------------------------------------------------------
# Wake-on-LAN
# ---------------------------------------------------------------------------

def send_wol(mac: str, interface: str = "", ip: str = "") -> None:
    mac_b = mac_bytes(mac)
    packet = b"\xff" * 6 + mac_b * 16
    targets = {"255.255.255.255"}
    dev = None
    if interface:
        info = pick_interface(interface)
        if info:
            dev = info["name"]
            if info.get("broadcast"):
                targets.add(info["broadcast"])
    if ip:
        targets.add(ip)
    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
        if dev and hasattr(socket, "SO_BINDTODEVICE"):
            try:
                sock.setsockopt(socket.SOL_SOCKET, socket.SO_BINDTODEVICE, dev.encode() + b"\0")
            except OSError:
                pass
        for t in targets:
            for port in (9, 7):
                try:
                    sock.sendto(packet, (t, port))
                except OSError:
                    pass
    finally:
        sock.close()
