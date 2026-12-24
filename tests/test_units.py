#!/usr/bin/env python3
"""Unit tests for PXE Studio (stdlib unittest, no external deps).

Run:  python3 -m unittest discover -s tests -v
"""

from __future__ import annotations

import os
import socket
import struct
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from pxe_studio import bootmenu  # noqa: E402
from pxe_studio.dhcp import (  # noqa: E402
    BOOTREQUEST, DHCPCore, build_packet, parse_packet,
)
from pxe_studio.tftp import TFTPServer  # noqa: E402

SERVER_IP = "10.77.0.1"
SERVER_MAC = bytes.fromhex("525400123456")


def server_client_mac():
    return bytes.fromhex("525400aabb01")


def client_packet(msg_type, mac="52:54:00:aa:bb:01", xid=0x11223344, *,
                  arch=0, vendor_class="PXEClient:Arch:00000:UNDI:002001",
                  user_class=None, hostname="", requested_ip="", server_id="",
                  ciaddr="", giaddr="", with_pxe=True):
    opts: dict[int, bytes] = {}
    if vendor_class is not None:
        opts[60] = vendor_class.encode()
    if with_pxe and arch is not None:
        opts[93] = struct.pack("!H", arch)
    if user_class:
        raw = b""
        for part in user_class.split(","):
            b = part.encode()
            raw += bytes([len(b)]) + b
        opts[77] = raw
    if hostname:
        opts[12] = hostname.encode()
    if requested_ip:
        opts[50] = socket.inet_aton(requested_ip)
    if server_id:
        opts[54] = socket.inet_aton(server_id)
    opts[55] = bytes([1, 3, 6, 15, 51, 54, 60, 66, 67])
    return build_packet(
        msg_type, xid, bytes.fromhex(mac.replace(":", "")),
        ciaddr=ciaddr or "0.0.0.0", giaddr=giaddr or "0.0.0.0",
        flags=0x8000, options=opts, op=BOOTREQUEST,
    )


def reply_info(raw: bytes) -> dict:
    pkt = parse_packet(raw)
    assert pkt is not None
    bf = pkt["bootfile"]
    opt67 = pkt["options"].get(67, b"").split(b"\x00", 1)[0].decode("ascii", "replace")
    return {
        "type": pkt["msg_type"],
        "yiaddr": pkt["yiaddr"],
        "siaddr": pkt["siaddr"],
        "siaddr_raw": socket.inet_ntoa(raw[20:24]),
        "bootfile": bf,
        "opt67": opt67,
        "opt54": pkt["server_id"],
        "opt1": socket.inet_ntoa(pkt["options"][1]) if 1 in pkt["options"] else "",
        "opt3": socket.inet_ntoa(pkt["options"][3]) if 3 in pkt["options"] else "",
        "opt6": [socket.inet_ntoa(pkt["options"][6][i:i + 4]) for i in range(0, len(pkt["options"].get(6, b"")), 4)],
        "opt51": struct.unpack("!I", pkt["options"][51])[0] if 51 in pkt["options"] else None,
        "opt60": pkt["options"].get(60, b""),
        "xid": pkt["xid"],
        "pkt": pkt,
    }


class TestBootmenu(unittest.TestCase):
    def cfg(self, **over):
        cfg = {
            "firmware": "ipxe", "mode": "proxy", "menu_timeout": 10, "default_entry": "local",
            "entries": [
                {"id": "local", "title": "Локальный диск", "type": "local", "enabled": True},
                {"id": "a", "title": "Alpine Linux — Live", "type": "linux", "kernel": "vmlinuz-lts",
                 "initrd": "initramfs-lts", "cmdline": "console=ttyS0 initrd=evil quiet", "enabled": True},
                {"id": "b", "title": "ISO образ", "type": "iso", "iso": "systemrescue.iso", "enabled": True},
                {"id": "c", "title": "Выключенная", "type": "linux", "kernel": "k", "enabled": False},
                {"id": "d", "title": "Windows setup", "type": "linux", "kernel": "wimboot", "initrd": "boot.wim",
                 "cmdline": "boot.wim", "enabled": True},
            ],
        }
        cfg.update(over)
        return cfg

    def test_translit_and_menu_title(self):
        self.assertEqual(bootmenu.menu_title("Локальный диск"), "Lokalnyy disk")
        self.assertEqual(bootmenu.menu_title("Установка Windows «Pro»"), 'Ustanovka Windows "Pro"')
        self.assertNotIn("Щ", bootmenu.menu_title("Щука"))
        for bad in ("", "   ", "—", "\n\t"):
            self.assertTrue(bootmenu.menu_title(bad))
        self.assertTrue(all(ord(c) < 128 for c in bootmenu.menu_title("Привет, мир! №1 — тест")))
        self.assertEqual(bootmenu.menu_title("Alpine Linux 3.20 (x86_64)"), "Alpine Linux 3.20 (x86_64)")

    def test_clean_cmdline_strips_initrd(self):
        self.assertEqual(bootmenu.clean_cmdline("console=ttyS0 initrd=evil quiet"), "console=ttyS0 quiet")
        self.assertEqual(bootmenu.clean_cmdline("initrd=abc"), "")
        self.assertEqual(bootmenu.clean_cmdline("a\nb\tc"), "a b c")

    def test_effective_entries(self):
        cfg = self.cfg()
        eff = bootmenu.effective_entries(cfg)
        ids = [e["id"] for e in eff]
        self.assertEqual(ids, ["local", "a", "b", "d"])
        # virtual local appended when no local entry exists
        cfg2 = self.cfg(entries=[e for e in cfg["entries"] if e["type"] != "local"])
        eff2 = bootmenu.effective_entries(cfg2)
        self.assertEqual(eff2[-1]["type"], "local")
        self.assertTrue(eff2[-1].get("_virtual"))
        # no duplicate local
        self.assertEqual(sum(1 for e in eff if e["type"] == "local"), 1)

    def test_ipxe(self):
        text = bootmenu.generate_ipxe(self.cfg(), "192.168.1.5", 8080)
        self.assertTrue(text.startswith("#!ipxe\n"))
        self.assertIn("item boot0 Lokalnyy disk", text)
        self.assertIn("item boot1 Alpine Linux - Live", text)
        self.assertIn("item boot2 ISO obraz", text)
        self.assertNotIn("Выключенная", text)
        self.assertIn("choose --default boot0 --timeout 10000 target || goto start", text)
        self.assertIn(":boot1\nkernel http://192.168.1.5:8080/files/vmlinuz-lts?mac=${net0/mac} initrd=initramfs-lts console=ttyS0 quiet\n", text)
        self.assertIn("initrd http://192.168.1.5:8080/files/initramfs-lts?mac=${net0/mac}", text)
        self.assertNotIn("initrd=evil", text)
        self.assertIn("sanboot http://192.168.1.5:8080/files/systemrescue.iso || goto start", text)
        self.assertIn("sanboot --no-describe --drive 0x80 || exit", text)
        # timeout 0 -> no --timeout
        t0 = bootmenu.generate_ipxe(self.cfg(menu_timeout=0), "1.2.3.4", 8080)
        self.assertIn("choose --default boot0 target || goto start", t0)
        # default entry honoured
        t2 = bootmenu.generate_ipxe(self.cfg(default_entry="b"), "1.2.3.4", 8080)
        self.assertIn("choose --default boot2", t2)
        # non-ASCII only everywhere
        self.assertTrue(all(ord(c) < 128 for c in text), "iPXE script must stay ASCII for VGA menu")

    def test_pxelinux(self):
        text = bootmenu.generate_pxelinux(self.cfg(default_entry="a"))
        self.assertIn("DEFAULT menu.c32", text)
        self.assertIn("PROMPT 0", text)
        self.assertIn("TIMEOUT 100", text)
        self.assertIn("LABEL boot1\n  MENU LABEL Alpine Linux - Live\n  MENU DEFAULT\n  KERNEL vmlinuz-lts\n  INITRD initramfs-lts\n  APPEND console=ttyS0 quiet\n", text)
        self.assertIn("LABEL boot2\n  MENU LABEL ISO obraz\n  KERNEL memdisk\n  INITRD systemrescue.iso\n  APPEND iso\n", text)
        self.assertIn("LABEL boot0\n  MENU LABEL Lokalnyy disk\n  LOCALBOOT 0\n", text)
        self.assertNotIn("MENU DEFAULT\n  LOCALBOOT", text)
        self.assertTrue(all(ord(c) < 128 for c in text))

    def test_grub2(self):
        text = bootmenu.generate_grub2(self.cfg(default_entry="b"))
        self.assertIn('set default="2"', text)
        self.assertIn("set timeout=10", text)
        self.assertIn('menuentry "Lokalnyy disk" {\n    set root=(hd0)\n    chainloader +1\n}', text)
        self.assertIn('menuentry "Alpine Linux - Live" {\n    linux (pxe)/vmlinuz-lts initrd=initramfs-lts console=ttyS0 quiet\n    initrd (pxe)/initramfs-lts\n}', text)
        self.assertIn('menuentry "ISO obraz" {\n    linux (pxe)/memdisk iso\n    initrd (pxe)/systemrescue.iso\n}', text)
        self.assertTrue(all(ord(c) < 128 for c in text))

    def test_cmdline_semicolon_escaping(self):
        cfg = self.cfg(entries=[
            {"id": "local", "title": "Локальный диск", "type": "local", "enabled": True},
            {"id": "u", "title": "Ubuntu autoinstall", "type": "linux", "kernel": "vmlinuz",
             "initrd": "initrd", "enabled": True,
             "cmdline": "autoinstall ds=nocloud-net;s=http://10.0.0.5:8081/files/ ip=dhcp ---"},
        ])
        ipxe = bootmenu.generate_ipxe(cfg, "10.0.0.5", 8081)
        px = bootmenu.generate_pxelinux(cfg)
        grub = bootmenu.generate_grub2(cfg)
        raw = "ds=nocloud-net;s=http://10.0.0.5:8081/files/"
        escaped = "ds=nocloud-net\\;s=http://10.0.0.5:8081/files/"
        # iPXE splits only on whitespace (a bare ";" token terminates);
        # PXELINUX passes APPEND verbatim.  GRUB would split at ";".
        self.assertIn(raw, ipxe)
        self.assertNotIn(escaped, ipxe)
        self.assertIn(raw, px)
        self.assertNotIn(escaped, px)
        self.assertIn(escaped, grub)
        self.assertNotIn(" " + raw + " ", grub)

    def test_config_files(self):
        files = bootmenu.config_files(self.cfg(), "10.0.0.1", 8080)
        self.assertEqual(set(files), {"boot.ipxe", "pxelinux.cfg/default", "grub/grub.cfg", "grub/grub-uefi.cfg"})
        self.assertIn("http://10.0.0.1:8080/boot.ipxe", "http://10.0.0.1:8080/boot.ipxe")  # sanity
        self.assertIn("http://10.0.0.1:8080/files/", files["boot.ipxe"])

    def test_rtos_entry(self):
        cfg = self.cfg(entries=[
            {"id": "local", "title": "Локальный диск", "type": "local", "enabled": True},
            {"id": "r", "title": "FreeRTOS — демо", "type": "rtos", "enabled": True},
        ])
        eff = bootmenu.effective_entries(cfg)
        self.assertEqual([e["id"] for e in eff], ["local", "r"])
        ipxe = bootmenu.generate_ipxe(cfg, "192.168.100.1", 8081)
        self.assertIn("item boot1 FreeRTOS - demo", ipxe)
        self.assertIn("iseq ${platform} efi || goto boot1_bios", ipxe)
        # bare "iseq ... &&" would abort the script on BIOS with -ERANGE
        self.assertNotIn("iseq ${platform} efi &&", ipxe)
        self.assertIn("chain http://192.168.100.1:8081/files/rtos-demo.efi || goto start", ipxe)
        self.assertIn(":boot1_bios\nkernel http://192.168.100.1:8081/files/rtos-x86.elf\nboot || goto start", ipxe)
        self.assertTrue(all(ord(c) < 128 for c in ipxe))
        # PXELINUX cannot boot the multiboot/EFI payload: entry is skipped
        px = bootmenu.generate_pxelinux(cfg)
        self.assertNotIn("FreeRTOS", px)
        self.assertIn("LABEL boot0", px)
        # GRUB 2: multiboot for BIOS, chainloader for UEFI
        g = bootmenu.generate_grub2(cfg)
        self.assertIn("multiboot (pxe)/rtos-x86.elf", g)
        gu = bootmenu.generate_grub2(cfg, "192.168.100.1", 8081, uefi=True)
        self.assertIn("chainloader (http,192.168.100.1:8081)/files/rtos-demo.efi", gu)

    def test_unknown_fw(self):
        with self.assertRaises(ValueError):
            bootmenu.generate_for("nope", self.cfg(), "1.1.1.1", 80)


class TestDHCPProxy(unittest.TestCase):
    def make_core(self, mode="proxy", **kw):
        events = []
        core = DHCPCore(
            mode, SERVER_IP, netmask="255.255.255.0", http_base="http://10.77.0.1:8080",
            bootfile_provider=lambda: "undionly.kpxe",
            on_event=lambda text, pkt, ip=None, stage=None: events.append((text, ip, stage)),
            **kw,
        )
        return core, events

    def test_parse_roundtrip(self):
        raw = client_packet(1, hostname="pc-1")
        pkt = parse_packet(raw)
        self.assertEqual(pkt["msg_type"], 1)
        self.assertEqual(pkt["mac"], "52:54:00:aa:bb:01")
        self.assertEqual(pkt["hostname"], "pc-1")
        self.assertTrue(pkt["is_pxe"])
        self.assertFalse(pkt["is_ipxe"])
        self.assertEqual(pkt["arch"], 0)
        self.assertFalse(pkt["uefi"])
        self.assertIsNone(parse_packet(b"short"))
        self.assertIsNone(parse_packet(b"\x00" * 300))

    def test_proxy_discover_offer(self):
        core, events = self.make_core()
        out = core.handle(client_packet(1), "0.0.0.0", 67)
        self.assertEqual(len(out), 1)
        dest, port, raw = out[0]
        self.assertEqual((dest, port), ("255.255.255.255", 68))
        r = reply_info(raw)
        self.assertEqual(r["type"], 2)
        self.assertEqual(r["yiaddr"], "0.0.0.0")
        self.assertEqual(r["opt67"], "undionly.kpxe")
        self.assertEqual(r["bootfile"], "undionly.kpxe")
        self.assertEqual(r["siaddr"], SERVER_IP)
        self.assertEqual(r["siaddr_raw"], SERVER_IP)
        self.assertEqual(r["opt54"], SERVER_IP)
        self.assertEqual(r["opt60"], b"PXEClient")
        self.assertEqual(r["xid"], 0x11223344)
        self.assertEqual(r["pkt"]["hlen"], 6)
        self.assertEqual(r["pkt"]["htype"], 1)
        self.assertEqual(r["pkt"]["chaddr"][:6], server_client_mac())
        self.assertTrue(any("proxyDHCP OFFER" in e[0] for e in events))

    def test_proxy_boot_server_ack(self):
        core, events = self.make_core()
        # request directly at port 4011
        req = client_packet(3, requested_ip="192.168.50.23")
        out = core.handle(req, "192.168.50.23", 4011)
        self.assertEqual(len(out), 1)
        dest, port, raw = out[0]
        self.assertEqual(port, 68)
        r = reply_info(raw)
        self.assertEqual(r["type"], 5)
        self.assertEqual(r["opt67"], "undionly.kpxe")
        self.assertEqual(r["yiaddr"], "192.168.50.23")
        self.assertEqual(r["opt54"], SERVER_IP)
        self.assertEqual(r["opt60"], b"PXEClient")
        # DISCOVER on 4011 is ignored
        self.assertEqual(core.handle(client_packet(1), "192.168.50.23", 4011), [])

    def test_proxy_request_on_67_only_for_us(self):
        core, _ = self.make_core()
        # REQUEST addressed to the real DHCP server -> ignored
        self.assertEqual(core.handle(client_packet(3, requested_ip="192.168.50.23", server_id="192.168.50.1"), "0.0.0.0", 67), [])
        # REQUEST without server id -> ignored
        self.assertEqual(core.handle(client_packet(3, requested_ip="192.168.50.23"), "0.0.0.0", 67), [])
        # REQUEST addressed to us -> ACK with bootfile
        out = core.handle(client_packet(3, requested_ip="192.168.50.23", server_id=SERVER_IP), "0.0.0.0", 67)
        self.assertEqual(len(out), 1)
        r = reply_info(out[0][2])
        self.assertEqual(r["type"], 5)
        self.assertEqual(r["opt67"], "undionly.kpxe")

    def test_ipxe_second_stage(self):
        core, events = self.make_core()
        pkt = client_packet(1, user_class="iPXE", vendor_class="PXEClient:Arch:00000:UNDI:002001")
        parsed = parse_packet(pkt)
        self.assertTrue(parsed["is_ipxe"])
        out = core.handle(pkt, "192.168.50.23", 67)
        self.assertEqual(len(out), 1)
        r = reply_info(out[0][2])
        self.assertEqual(r["type"], 2)
        self.assertEqual(r["opt67"], "http://10.77.0.1:8080/boot.ipxe?mac=52:54:00:aa:bb:01")
        self.assertEqual(r["bootfile"], "http://10.77.0.1:8080/boot.ipxe?mac=52:54:00:aa:bb:01")
        self.assertTrue(any("iPXE" in e[0] for e in events))

        ipxe_req = client_packet(3, user_class="iPXE", requested_ip="192.168.50.23", server_id=SERVER_IP)
        out = core.handle(ipxe_req, "192.168.50.23", 67)
        self.assertEqual(len(out), 1)
        self.assertEqual(reply_info(out[0][2])["opt67"], "http://10.77.0.1:8080/boot.ipxe?mac=52:54:00:aa:bb:01")

    def test_uefi_supported_in_proxy(self):
        core, events = self.make_core()
        # arch 7 = EFI x64 -> now served with ipxe.efi (platform "both")
        pkt = client_packet(1, arch=7, vendor_class="PXEClient:Arch:00007:UNDI:003016", hostname="uefi-pc")
        self.assertTrue(parse_packet(pkt)["uefi"])
        out = core.handle(pkt, "0.0.0.0", 67)
        self.assertEqual(len(out), 1)
        r = reply_info(out[0][2])
        self.assertEqual(r["type"], 2)
        self.assertEqual(r["opt67"], "ipxe.efi")
        self.assertEqual(r["bootfile"], "ipxe.efi")
        # UEFI boot server request on 4011 also answered
        out = core.handle(client_packet(3, arch=7, requested_ip="192.168.50.30"), "192.168.50.30", 4011)
        self.assertEqual(len(out), 1)
        self.assertEqual(reply_info(out[0][2])["opt67"], "ipxe.efi")

    def test_platform_switch_bios_uefi(self):
        core, events = self.make_core()
        core.platform = "uefi"
        # Legacy BIOS PXE skipped in UEFI-only mode
        bios = client_packet(1, arch=0, vendor_class="PXEClient:Arch:00000:UNDI:002001", hostname="bios-pc")
        self.assertEqual(core.handle(bios, "0.0.0.0", 67), [])
        self.assertTrue(any("Legacy BIOS" in e[0] and "пропущен" in e[0] for e in events))
        self.assertTrue(any("отключён" in e[2] for e in events))
        # UEFI works
        ue = client_packet(1, mac="52:54:00:00:00:31", arch=7, vendor_class="PXEClient:Arch:00007:UNDI:003016")
        self.assertEqual(len(core.handle(ue, "0.0.0.0", 67)), 1)
        core.platform = "bios"
        events.clear()
        self.assertEqual(core.handle(ue, "0.0.0.0", 67), [])
        self.assertTrue(any("UEFI" in e[0] and "пропущен" in e[0] for e in events))

    def test_ordinary_client_ignored_in_proxy(self):
        core, events = self.make_core()
        pkt = client_packet(1, vendor_class="udhcp 1.36.1", with_pxe=False, arch=None)
        parsed = parse_packet(pkt)
        self.assertFalse(parsed["pxe"])
        self.assertEqual(core.handle(pkt, "0.0.0.0", 67), [])
        self.assertEqual(events, [])

    def test_vendor_class_without_arch_option(self):
        # Some old PXE ROMs put Arch:00000 only in option 60.
        core, _ = self.make_core()
        pkt = client_packet(1, vendor_class="PXEClient:Arch:00000:UNDI:002001", arch=0)
        raw = bytearray(pkt)
        # strip option 93 by rebuilding without it
        pkt2 = client_packet(1, with_pxe=True, arch=None, vendor_class="PXEClient:Arch:00000:UNDI:002001")
        parsed = parse_packet(pkt2)
        self.assertEqual(parsed["arch"], 0)
        self.assertFalse(parsed["uefi"])
        out = core.handle(pkt2, "0.0.0.0", 67)
        self.assertEqual(len(out), 1)

    def test_discovery_mode(self):
        core, events = self.make_core(mode="discovery")
        self.assertEqual(core.handle(client_packet(1), "0.0.0.0", 67), [])
        self.assertTrue(any("обнаружен" in e[0] for e in events))
        self.assertEqual(core.handle(client_packet(1, arch=7), "0.0.0.0", 67), [])
        # ordinary clients are not logged in discovery mode
        n = len(events)
        self.assertEqual(core.handle(client_packet(1, vendor_class="dhcpcd", with_pxe=False, arch=None), "0.0.0.0", 67), [])
        self.assertEqual(len(events), n)


class TestDHCPFull(unittest.TestCase):
    def make_core(self, **kw):
        events = []
        core = DHCPCore(
            "full", SERVER_IP, netmask="255.255.255.0", gateway="10.77.0.2", dns="10.77.0.2",
            pool_start="10.77.0.100", pool_end="10.77.0.102", lease_time=3600,
            http_base="http://10.77.0.1:8080", bootfile_provider=lambda: "pxelinux.0",
            on_event=lambda text, pkt, ip=None, stage=None: events.append((text, ip, stage)),
            **kw,
        )
        return core, events

    def test_full_pxe_handshake(self):
        core, events = self.make_core()
        mac = "52:54:00:00:00:10"
        out = core.handle(client_packet(1, mac=mac, hostname="pxe-pc"), "0.0.0.0", 67)
        self.assertEqual(len(out), 1)
        r = reply_info(out[0][2])
        self.assertEqual(r["type"], 2)
        self.assertEqual(r["yiaddr"], "10.77.0.100")
        self.assertEqual(r["bootfile"], "pxelinux.0")
        self.assertEqual(r["opt67"], "pxelinux.0")
        self.assertEqual(r["siaddr"], SERVER_IP)
        self.assertEqual(r["opt54"], SERVER_IP)
        self.assertEqual(r["opt1"], "255.255.255.0")
        self.assertEqual(r["opt3"], "10.77.0.2")
        self.assertEqual(r["opt6"], ["10.77.0.2"])
        self.assertEqual(r["opt51"], 3600)
        self.assertEqual(core.leases, {})

        # REQUEST the offered address
        out = core.handle(client_packet(3, mac=mac, requested_ip="10.77.0.100", server_id=SERVER_IP), "0.0.0.0", 67)
        self.assertEqual(len(out), 1)
        r = reply_info(out[0][2])
        self.assertEqual(r["type"], 5)
        self.assertEqual(r["yiaddr"], "10.77.0.100")
        self.assertEqual(r["opt67"], "pxelinux.0")
        self.assertEqual(r["opt51"], 3600)
        self.assertIn(mac, core.leases)
        self.assertEqual(core.leases[mac]["ip"], "10.77.0.100")

        # The same client asks again -> gets the same address
        out = core.handle(client_packet(1, mac=mac), "0.0.0.0", 67)
        self.assertEqual(reply_info(out[0][2])["yiaddr"], "10.77.0.100")

        # RELEASE frees the lease
        core.handle(client_packet(7, mac=mac, ciaddr="10.77.0.100"), "10.77.0.100", 67)
        self.assertNotIn(mac, core.leases)

    def test_full_ordinary_and_uefi_clients(self):
        core, events = self.make_core()
        # ordinary client gets IP, no boot file
        out = core.handle(client_packet(1, mac="52:54:00:00:00:20", vendor_class="udhcp 1.36", with_pxe=False, arch=None), "0.0.0.0", 67)
        r = reply_info(out[0][2])
        self.assertEqual(r["type"], 2)
        self.assertEqual(r["yiaddr"], "10.77.0.100")
        self.assertEqual(r["bootfile"], "")
        self.assertNotIn(67, r["pkt"]["options"])
        self.assertNotIn(66, r["pkt"]["options"])
        req = core.handle(client_packet(3, mac="52:54:00:00:00:20", requested_ip="10.77.0.100", server_id=SERVER_IP,
                                       vendor_class="udhcp 1.36", with_pxe=False, arch=None), "0.0.0.0", 67)
        r = reply_info(req[0][2])
        self.assertEqual(r["type"], 5)
        self.assertEqual(r["yiaddr"], "10.77.0.100")
        self.assertEqual(r["bootfile"], "")

        # UEFI PXE client now gets an IP and the UEFI bootloader
        n = len(events)
        ue = client_packet(1, mac="52:54:00:00:00:21", arch=7, vendor_class="PXEClient:Arch:00007:UNDI:003016")
        out = core.handle(ue, "0.0.0.0", 67)
        self.assertEqual(len(out), 1)
        r = reply_info(out[0][2])
        self.assertEqual(r["yiaddr"], "10.77.0.101")
        self.assertEqual(r["bootfile"], "ipxe.efi")
        self.assertEqual(r["opt67"], "ipxe.efi")
        req = core.handle(client_packet(3, mac="52:54:00:00:00:21", requested_ip="10.77.0.101", server_id=SERVER_IP,
                                       arch=7, vendor_class="PXEClient:Arch:00007:UNDI:003016"), "0.0.0.0", 67)
        r = reply_info(req[0][2])
        self.assertEqual(r["type"], 5)
        self.assertEqual(r["bootfile"], "ipxe.efi")

        # iPXE second stage gets the HTTP script
        out = core.handle(client_packet(1, mac="52:54:00:00:00:22", user_class="iPXE"), "0.0.0.0", 67)
        r = reply_info(out[0][2])
        self.assertEqual(r["yiaddr"], "10.77.0.102")
        self.assertTrue(r["opt67"].startswith("http://10.77.0.1:8080/boot.ipxe?mac="))

        # pool exhausted now
        out = core.handle(client_packet(1, mac="52:54:00:00:00:23"), "0.0.0.0", 67)
        self.assertEqual(out, [])
        self.assertTrue(any("Пул DHCP исчерпан" in e[0] for e in events))

    def test_full_nak_and_server_id(self):
        core, _ = self.make_core()
        # REQUEST for address held by another server -> we have no lease -> NAK only if not in pool
        out = core.handle(client_packet(3, mac="52:54:00:00:00:30", requested_ip="10.77.0.250", server_id=SERVER_IP), "0.0.0.0", 67)
        self.assertEqual(len(out), 1)
        self.assertEqual(reply_info(out[0][2])["type"], 6)
        # REQUEST addressed to another server -> ignored
        self.assertEqual(core.handle(client_packet(3, mac="52:54:00:00:00:30", requested_ip="10.77.0.100", server_id="10.77.0.2"), "0.0.0.0", 67), [])

    def test_full_lease_expiry(self):
        core, _ = self.make_core(lease_ttl=0.15)
        out = core.handle(client_packet(1, mac="52:54:00:00:00:40"), "0.0.0.0", 67)
        ip1 = reply_info(out[0][2])["yiaddr"]
        core.handle(client_packet(3, mac="52:54:00:00:00:40", requested_ip=ip1, server_id=SERVER_IP), "0.0.0.0", 67)
        self.assertIn("52:54:00:00:00:40", core.leases)
        time.sleep(0.25)
        core._purge(time.time())
        self.assertNotIn("52:54:00:00:00:40", core.leases)

    def test_full_decline(self):
        core, _ = self.make_core()
        out = core.handle(client_packet(1, mac="52:54:00:00:00:50"), "0.0.0.0", 67)
        ip1 = reply_info(out[0][2])["yiaddr"]
        core.handle(client_packet(4, mac="52:54:00:00:00:50", requested_ip=ip1, server_id=SERVER_IP), "0.0.0.0", 67)
        self.assertIn(ip1, core.declined)
        out = core.handle(client_packet(1, mac="52:54:00:00:00:51"), "0.0.0.0", 67)
        self.assertNotEqual(reply_info(out[0][2])["yiaddr"], ip1)

    def test_full_inform(self):
        core, _ = self.make_core()
        out = core.handle(client_packet(8, mac="52:54:00:00:00:60", ciaddr="10.77.0.55", with_pxe=False, arch=None), "10.77.0.55", 67)
        self.assertEqual(len(out), 1)
        dest, port, raw = out[0]
        self.assertEqual((dest, port), ("10.77.0.55", 68))
        r = reply_info(raw)
        self.assertEqual(r["type"], 5)
        self.assertEqual(r["opt1"], "255.255.255.0")

    def test_relay_giaddr(self):
        core, _ = self.make_core()
        out = core.handle(client_packet(1, giaddr="10.77.0.254"), "10.77.0.254", 67)
        dest, port, raw = out[0]
        self.assertEqual((dest, port), ("10.77.0.254", 67))
        self.assertEqual(reply_info(raw)["pkt"]["giaddr"], "10.77.0.254")


class TestTFTP(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix="pxe-tftp-test-")
        self.root = Path(self.tmp.name)
        (self.root / "hello.txt").write_bytes(b"Hello PXE Studio!\n" * 500)  # 9000 bytes
        (self.root / "empty.bin").write_bytes(b"")
        (self.root / "exact.bin").write_bytes(b"X" * 512)
        (self.root / "pxelinux.cfg").mkdir()
        (self.root / "pxelinux.cfg" / "default").write_text("DEFAULT menu.c32\n")
        (self.root / "sub").mkdir()
        (self.root / "sub" / "inner.txt").write_text("secret")
        os.symlink("/etc/hostname", self.root / "evil-link")
        self.requests = []
        self.completions = []
        self.srv = TFTPServer(
            lambda: str(self.root), host="127.0.0.1", port=0,
            on_request=lambda ip, name: self.requests.append((ip, name)),
            on_complete=lambda ip, name, sent, err, dur: self.completions.append((ip, name, sent, err)),
        )
        self.srv.bind()
        self.srv.start()
        self.port = self.srv.bound_port

    def tearDown(self):
        self.srv.stop()
        self.srv.join(timeout=2)
        self.tmp.cleanup()

    def rrq(self, filename, options=None, mode="octet"):
        payload = struct.pack("!H", 1) + filename.encode() + b"\x00" + mode.encode() + b"\x00"
        for k, v in (options or {}).items():
            payload += k.encode() + b"\x00" + str(v).encode() + b"\x00"
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.settimeout(3)
        s.sendto(payload, ("127.0.0.1", self.port))
        return s

    def download(self, filename, options=None):
        s = self.rrq(filename, options)
        data = b""
        blksize = (options or {}).get("blksize", 512)
        oack = None
        try:
            while True:
                pkt, addr = s.recvfrom(70000)
                op = struct.unpack("!H", pkt[:2])[0]
                if op == 6:  # OACK
                    oack = pkt
                    parts = pkt[2:].split(b"\x00")
                    kv = dict(zip(parts[0::2], parts[1::2]))
                    if b"blksize" in kv:
                        blksize = int(kv[b"blksize"])
                    s.sendto(struct.pack("!HH", 4, 0), addr)
                elif op == 3:  # DATA
                    block = struct.unpack("!H", pkt[2:4])[0]
                    data += pkt[4:]
                    s.sendto(struct.pack("!HH", 4, block), addr)
                    if len(pkt) - 4 < blksize:
                        break
                elif op == 5:  # ERROR
                    return "error", pkt
                else:
                    return "unexpected", pkt
        finally:
            s.close()
        return "ok", data, oack

    def test_download_small_and_large(self):
        res = self.download("hello.txt")
        self.assertEqual(res[0], "ok")
        self.assertEqual(res[1], (self.root / "hello.txt").read_bytes())
        self.assertEqual(res[2], None)
        time.sleep(0.1)
        self.assertTrue(any(c[1] == "hello.txt" and c[2] == 9000 and c[3] is None for c in self.completions))
        self.assertTrue(any(r[1] == "hello.txt" for r in self.requests))

    def test_exact_block_multiple_and_empty(self):
        res = self.download("exact.bin")
        self.assertEqual(res[0], "ok")
        self.assertEqual(res[1], b"X" * 512)
        res = self.download("empty.bin")
        self.assertEqual(res[0], "ok")
        self.assertEqual(res[1], b"")

    def test_blksize_negotiation(self):
        res = self.download("hello.txt", {"blksize": 1400, "tsize": 0})
        self.assertEqual(res[0], "ok")
        self.assertEqual(res[1], (self.root / "hello.txt").read_bytes())
        oack = res[2]
        self.assertIn(b"blksize\x001400\x00", oack)
        self.assertIn(b"tsize\x009000\x00", oack)
        # too big blksize is capped at 1468
        res = self.download("hello.txt", {"blksize": 60000})
        self.assertEqual(res[0], "ok")
        self.assertEqual(res[1], (self.root / "hello.txt").read_bytes())
        self.assertIn(b"blksize\x001468\x00", res[2])

    def test_pxelinux_cfg_fallback(self):
        res = self.download("pxelinux.cfg/01-52-54-00-aa-bb-cc")
        self.assertEqual(res[0], "ok")
        self.assertEqual(res[1], b"DEFAULT menu.c32\n")
        res = self.download("pxelinux.cfg/default")
        self.assertEqual(res[1], b"DEFAULT menu.c32\n")

    def test_not_found_and_traversal(self):
        for name in ("nope.bin", "evil-link", "pxelinux.cfg/zzz"):
            if name == "pxelinux.cfg/zzz":
                continue  # falls back to pxelinux.cfg/default by design
            res = self.download(name)
            self.assertEqual(res[0], "error", f"{name} -> {res}")
            self.assertEqual(struct.unpack("!H", res[1][2:4])[0], 1, f"{name} must be 'file not found'")
        for name in ("../etc/passwd", "sub/../../etc/passwd", "..", "a/../../b"):
            res = self.download(name)
            self.assertEqual(res[0], "error", f"{name} -> {res}")
            self.assertEqual(struct.unpack("!H", res[1][2:4])[0], 2, f"{name} must be 'access violation'")
        # requests callback should not have been invoked for rejected lookups
        self.assertFalse(any("passwd" in r[1] or "evil" in r[1] for r in self.requests))
        # files in subdirectories ARE served (grub/i386-pc/core.0 etc.)
        res = self.download("sub/inner.txt")
        self.assertEqual(res[0], "ok")
        self.assertEqual(res[1], b"secret")

    def test_wrq_rejected(self):
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.settimeout(3)
        s.sendto(struct.pack("!H", 2) + b"new.txt\x00octet\x00", ("127.0.0.1", self.port))
        pkt, _ = s.recvfrom(2048)
        s.close()
        self.assertEqual(struct.unpack("!H", pkt[:2])[0], 5)
        self.assertEqual(struct.unpack("!H", pkt[2:4])[0], 2)  # access violation
        self.assertFalse((self.root / "new.txt").exists())

    def test_oack_then_full_download_with_timeout_option(self):
        res = self.download("hello.txt", {"blksize": 1024, "timeout": 2})
        self.assertEqual(res[0], "ok")
        self.assertEqual(res[1], (self.root / "hello.txt").read_bytes())
        self.assertIn(b"timeout\x002\x00", res[2])



class TestSandboxHelpers(unittest.TestCase):
    def test_ppm_to_png(self):
        from pxe_studio import sandbox
        pix = bytes([255, 0, 0, 0, 255, 0, 0, 0, 255, 10, 20, 30])
        ppm = b"P6\n# QEMU screendump\n2 2\n255\n" + pix
        w, h, got = sandbox.parse_ppm(ppm)
        self.assertEqual((w, h), (2, 2))
        self.assertEqual(got, pix)
        png = sandbox.ppm_to_png(ppm)
        self.assertTrue(png.startswith(b"\x89PNG\r\n\x1a\n"))
        self.assertEqual(png[12:16], b"IHDR")
        self.assertEqual(struct.unpack(">II", png[16:24]), (2, 2))
        self.assertIn(b"IDAT", png)
        self.assertTrue(png.endswith(b"IEND\xaeB`\x82"))

    def test_bad_ppm(self):
        from pxe_studio import sandbox
        for raw in (b"P3\n1 1\n255\n", b"P6\n0 0\n255\n", b"P6\n2 2\n255\nshort"):
            with self.assertRaises(ValueError):
                sandbox.parse_ppm(raw)

    def test_resolve_keys(self):
        from pxe_studio import sandbox
        self.assertEqual(sandbox.resolve_key("KeyA", "a", []), ([], "a"))
        self.assertEqual(sandbox.resolve_key("KeyA", "A", ["shift"]), (["shift"], "a"))
        self.assertEqual(sandbox.resolve_key("Digit1", "!", ["shift"]), (["shift"], "1"))
        self.assertEqual(sandbox.resolve_key("Enter", "Enter", []), ([], "ret"))
        self.assertEqual(sandbox.resolve_key("Numpad5", "5", []), ([], "kp_5"))
        self.assertEqual(sandbox.resolve_key("ArrowLeft", "ArrowLeft", []), ([], "left"))
        self.assertEqual(sandbox.resolve_key("", "?", []), (["shift"], "slash"))
        self.assertEqual(sandbox.resolve_key("KeyC", "c", ["ctrl"]), (["ctrl"], "c"))
        self.assertEqual(sandbox.resolve_key("ShiftLeft", "Shift", ["shift"]), ([], ""))
        with self.assertRaises(sandbox.SandboxError):
            sandbox.resolve_key("", "я", [])


class TestRtosHelpers(unittest.TestCase):
    def test_read_tail(self):
        from pxe_studio import rtos
        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / "log.txt"
            p.write_text("one\r\ntwo\n\n" + "x" * 50 + "\nlast\n", encoding="utf-8")
            self.assertEqual(rtos.read_tail(p, limit=2, max_line=10), ["x" * 10, "last"])
            self.assertEqual(rtos.read_tail(p, limit=10, max_bytes=100), ["one", "two", "x" * 50, "last"])
            self.assertEqual(rtos.read_tail(Path(td) / "missing.txt"), [])

    def test_parse_services(self):
        from pxe_studio import rtos
        boot = ["[rtos] FreeRTOS_IPInit ...", "[net] link up: 192.168.50.1/24"]
        self.assertFalse(rtos.parse_services(boot)["ready"])
        self.assertFalse(rtos.parse_services(boot)["dhcp"])
        up = boot + [
            "[dhcp] listening on UDP/67 (pool 192.168.50.100-131)",
            "[tftp] listening on UDP/69",
            "[http] listening on TCP/80",
        ]
        svc = rtos.parse_services(up)
        self.assertTrue(svc["dhcp"] and svc["tftp"] and svc["http"])
        self.assertFalse(svc["ready"])
        ready = rtos.parse_services(up + ["[rtos] READY: DHCP/67, TFTP/69, HTTP/80 online"])
        self.assertTrue(ready["ready"])
        self.assertFalse(ready["error"])
        self.assertTrue(rtos.parse_services(up + ["[rtos] ASSERT FAILED at port.c:438"])["error"])

    def test_compact_status_drops_console(self):
        from pxe_studio import rtos
        st = {
            "server_running": True, "client_running": False, "port": 45000,
            "serial": ["a" * 100], "build_log": ["b"], "client_console": ["c"],
            "error": "", "services": {"dhcp": True},
            "available": {"arm_qemu": True}, "serial_extra": 1,
        }
        c = rtos._compact_status(st)
        for key in ("serial", "build_log", "client_console", "serial_extra"):
            self.assertNotIn(key, c)
        self.assertTrue(c["server_running"])
        self.assertEqual(c["port"], 45000)

    def test_compact_status_roundtrip_json(self):
        import json
        from pxe_studio import rtos
        c = rtos._compact_status({"server_running": False, "client_running": False,
                                  "error": "", "serial": ["x"]})
        self.assertEqual(json.loads(json.dumps(c))["server_running"], False)

    def test_uefi_firmware(self):
        from pxe_studio import rtos
        code, vars_path = rtos.uefi_firmware()
        self.assertIsInstance(code, str)
        self.assertIsInstance(vars_path, str)
        if code:
            self.assertTrue(Path(code).is_file())
        if vars_path:
            self.assertTrue(Path(vars_path).is_file())

    def test_normalize_platform(self):
        from pxe_studio import rtos
        self.assertEqual(rtos.RtosManager._normalize_platform(""), "bios")
        self.assertEqual(rtos.RtosManager._normalize_platform("UEFI"), "uefi")
        self.assertEqual(rtos.RtosManager._normalize_platform("bios"), "bios")
        with self.assertRaises(rtos.RtosError):
            rtos.RtosManager._normalize_platform("arm64")

    def test_manager_idle_status(self):
        from pxe_studio import rtos

        class FakeApp:
            pass

        with tempfile.TemporaryDirectory() as td:
            app = FakeApp()
            app.data_dir = Path(td)
            mgr = rtos.RtosManager(app)
            st = mgr.status(full=True)
            self.assertFalse(st["server_running"])
            self.assertFalse(st["client_running"])
            self.assertFalse(st["elf_exists"])
            self.assertEqual(st["ip"], "192.168.50.1")
            self.assertEqual(st["mac"], "02:50:58:45:52:54")
            self.assertEqual(st["serial"], [])
            self.assertFalse(st["services"]["dhcp"])
            c = mgr.compact_status()
            self.assertNotIn("serial", c)
            self.assertEqual(mgr.build_status()["build_running"], False)
            with self.assertRaises(rtos.RtosError):
                mgr.start_server()  # ELF not built in the empty data dir
            with self.assertRaises(rtos.RtosError):
                mgr.start_client("bios")  # server not started
            with self.assertRaises(rtos.RtosError):
                mgr.reset_client()
            with self.assertRaises(rtos.RtosError):
                mgr.screen_png()
            mgr.stop()
            self.assertFalse((Path(td) / "rtos" / "pxe-rtos.elf").exists())

    def test_x86_console_commands(self):
        src = (Path(__file__).resolve().parents[1] / "rtos" / "x86" / "main.c").read_text(encoding="utf-8")
        for needle in ("task_console", "freertos> ", '"tasks"', '"mem"', '"heap"', '"bench"', '"load"', "uxTaskGetSystemState", "pvPortMalloc"):
            self.assertIn(needle, src)

    def test_publish_boot_files(self):
        from pxe_studio import rtos

        class FakeApp:
            pass

        with tempfile.TemporaryDirectory() as td:
            app = FakeApp()
            app.data_dir = Path(td) / "data"
            app.tftp_root = app.data_dir / "tftp"
            rd = app.data_dir / "rtos"
            rd.mkdir(parents=True)
            (rd / "rtos-x86.elf").write_bytes(b"ELF-x86")
            (rd / "rtos-demo.elf").write_bytes(b"ELF-demo")
            (rd / "rtos-demo.efi").write_bytes(b"EFI-demo")
            mgr = rtos.RtosManager(app)
            self.assertEqual(sorted(mgr.publish_boot_files()), ["rtos-demo.efi", "rtos-demo.elf", "rtos-x86.elf"])
            self.assertEqual((app.tftp_root / "rtos-x86.elf").read_bytes(), b"ELF-x86")
            self.assertEqual((app.tftp_root / "rtos-demo.efi").read_bytes(), b"EFI-demo")
            # second call is idempotent
            self.assertEqual(sorted(mgr.publish_boot_files()), ["rtos-demo.efi", "rtos-demo.elf", "rtos-x86.elf"])

    def test_manager_reads_build_meta(self):
        import json
        from pxe_studio import rtos

        class FakeApp:
            pass

        with tempfile.TemporaryDirectory() as td:
            app = FakeApp()
            app.data_dir = Path(td)
            d = Path(td) / "rtos"
            d.mkdir(parents=True)
            (d / "pxe-rtos.elf").write_bytes(b"\x7fELF" + b"\0" * 60)
            (d / "build.json").write_text(json.dumps({
                "built_at": "2026-12-23T12:00:00+00:00",
                "sha256": "a" * 64,
                "kernel_commit": "c47de1b5fa83",
                "tcp_commit": "4310dc20eb8b",
            }), encoding="utf-8")
            mgr = rtos.RtosManager(app)
            st = mgr.status()
            self.assertTrue(st["elf_exists"])
            self.assertEqual(st["elf_bytes"], 64)
            self.assertEqual(st["sha256"], "a" * 16)
            self.assertEqual(st["built_at"], "2026-12-23T12:00:00+00:00")
            st["serial"].append("mutated")
            st2 = mgr.status()
            self.assertEqual(st2["serial"], [])

class CliTests(unittest.TestCase):
    """Portable CLI: init, files, entries, firmware and menu generation."""

    def run_cli(self, *args):
        import contextlib
        import io
        from pxe_studio import cli

        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            rc = cli.main(list(args))
        return rc, out.getvalue(), err.getvalue()

    def test_parse_pool_shorthand(self):
        from pxe_studio.cli import _parse_pool

        self.assertEqual(_parse_pool("192.168.10.100-200"), ("192.168.10.100", "192.168.10.200"))
        self.assertEqual(_parse_pool("10.0.0.50 - 10.0.0.60"), ("10.0.0.50", "10.0.0.60"))
        with self.assertRaises(ValueError):
            _parse_pool("not-a-pool")
        with self.assertRaises(ValueError):
            _parse_pool("10.0.0.60-50")

    def test_init_entries_files_and_menu(self):
        import json

        with tempfile.TemporaryDirectory() as td:
            data = str(Path(td) / "data")

            rc, out, err = self.run_cli("--data-dir", data, "init", "--mode", "proxy")
            self.assertEqual(rc, 0, err)
            self.assertTrue((Path(data) / "config.json").is_file())
            # Bundled bootloader firmware is installed offline during init.
            self.assertTrue((Path(data) / "tftp" / "undionly.kpxe").is_file())
            self.assertTrue((Path(data) / "tftp" / "ipxe.efi").is_file())

            src = Path(td) / "vmlinuz"
            src.write_bytes(b"KERNEL")
            rc, out, err = self.run_cli("--data-dir", data, "files", "add", str(src), "--name", "vmlinuz")
            self.assertEqual(rc, 0, err)
            self.assertIn("vmlinuz", out)

            rc, out, err = self.run_cli("--data-dir", data, "files", "list")
            self.assertEqual(rc, 0, err)
            self.assertIn("vmlinuz", out)

            rc, out, err = self.run_cli(
                "--data-dir", data, "entries", "add", "linux",
                "--title", "Debian Live", "--kernel", "vmlinuz", "--cmdline", "ip=dhcp console=ttyS0",
            )
            self.assertEqual(rc, 0, err)
            self.assertIn("Debian Live", out)
            rc, out, err = self.run_cli("--data-dir", data, "entries", "add", "local", "--title", "Disk")
            self.assertEqual(rc, 0, err)
            cfg = json.loads((Path(data) / "config.json").read_text(encoding="utf-8"))
            linux = next(e for e in cfg["entries"] if e["title"] == "Debian Live")
            local = next(e for e in cfg["entries"] if e["title"] == "Disk")
            self.assertEqual(linux["type"], "linux")
            self.assertEqual(linux["cmdline"], "ip=dhcp console=ttyS0")

            # Unique id prefix works for default/remove.
            rc, out, err = self.run_cli("--data-dir", data, "entries", "default", linux["id"][:5])
            self.assertEqual(rc, 0, err)
            rc, out, err = self.run_cli("--data-dir", data, "entries", "disable", local["id"])
            self.assertEqual(rc, 0, err)
            rc, out, err = self.run_cli("--data-dir", data, "entries", "disable", "local")
            self.assertEqual(rc, 0, err)

            rc, out, err = self.run_cli("--data-dir", data, "menu", "--firmware", "ipxe")
            self.assertEqual(rc, 0, err)
            self.assertIn("menu PXE Studio", out)
            self.assertIn("item boot0 Debian Live", out)
            self.assertIn("kernel http://", out)

            rc, out, err = self.run_cli("--data-dir", data, "firmware", "install", "pxelinux")
            self.assertEqual(rc, 0, err)
            self.assertTrue((Path(data) / "tftp" / "pxelinux.0").is_file())
            rc, out, err = self.run_cli("--data-dir", data, "menu", "--firmware", "pxelinux")
            self.assertEqual(rc, 0, err)
            self.assertIn("DEFAULT", out.upper())

            rc, out, err = self.run_cli("--data-dir", data, "status", "--json")
            self.assertEqual(rc, 0, err)
            info = json.loads(out)
            self.assertEqual(info["version"], __import__("pxe_studio").__version__)
            self.assertEqual(len(info["entries"]), 3)
            self.assertIn("vmlinuz", [f["name"] for f in info["files"]])

            rc, out, err = self.run_cli("--data-dir", data, "entries", "remove", linux["id"][:5])
            self.assertEqual(rc, 0, err)
            self.assertNotIn("Debian Live", (Path(data) / "tftp" / "boot.ipxe").read_text(encoding="utf-8"))
            rc, out, err = self.run_cli("--data-dir", data, "files", "remove", "vmlinuz")
            self.assertEqual(rc, 0, err)
            self.assertFalse((Path(data) / "tftp" / "vmlinuz").exists())

    def test_full_mode_requires_pool(self):
        with tempfile.TemporaryDirectory() as td:
            data = str(Path(td) / "data")
            rc, out, err = self.run_cli("--data-dir", data, "init", "--mode", "full")
            self.assertEqual(rc, 1)
            self.assertIn("полного DHCP", err)

    def test_interactive_init_with_fake_interface(self):
        import json
        from unittest import mock

        iface = {
            "name": "fake0", "ip": "", "prefix": 0, "mac": "02:00:00:00:00:01",
            "is_up": True, "is_wireless": False, "is_default": False,
            "pool_start": "192.168.100.100", "pool_end": "192.168.100.200",
        }
        from pxe_studio import cli

        with tempfile.TemporaryDirectory() as td:
            data = Path(td) / "data"
            # interface choice, accept static CIDR, mode 2 (full DHCP), default pool
            with mock.patch.object(cli.netutil, "list_interfaces", return_value=[iface]), \
                    mock.patch.object(cli.netutil, "pick_interface", return_value=iface), \
                    mock.patch("sys.stdin", __import__("io").StringIO("1\n\n2\n\n")):
                rc, out, err = self.run_cli("--data-dir", str(data), "init", "--interactive")
            self.assertEqual(rc, 0, err)
            cfg = json.loads((data / "config.json").read_text(encoding="utf-8"))
            self.assertEqual(cfg["interface"], "fake0")
            self.assertEqual(cfg["iface_ip"], "192.168.100.1/24")
            self.assertEqual(cfg["mode"], "full")
            self.assertEqual(cfg["pool"]["start"], "192.168.100.100")
            self.assertEqual(cfg["pool"]["end"], "192.168.100.200")
            self.assertIn("полный DHCP", out)


if __name__ == "__main__":
    unittest.main(verbosity=2)
