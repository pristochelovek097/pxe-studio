#!/usr/bin/env python3
"""End-to-end PXE boot test with QEMU (Legacy BIOS) inside an isolated netns.

MUST be started as root inside a fresh user+network namespace, for example:

    unshare -Urn python3 tests/qemu_integration.py \
        --mode full --firmware ipxe --force-pxe \
        --kernel /path/vmlinuz-lts --initrd /path/initramfs-lts --out /tmp/pxe-it/full-ipxe

The script builds a bridge br0 (10.77.0.1/24) with a tap device for QEMU,
starts PXE Studio in-process (HTTP + TFTP + DHCP), boots QEMU with `-boot n`
and waits until the Linux kernel in the VM reaches userspace (Alpine's
initramfs prints "Obtaining IP via DHCP (eth0): ok").  In proxyDHCP mode it
also starts dnsmasq in a separate network namespace as the "real" DHCP server.

`--force-pxe` makes the DHCP core ignore the iPXE user-class so that QEMU's
iPXE-based PXE ROM behaves like a classic PXE ROM and loads PXELINUX/GRUB 2
through TFTP. Without it the ROM chainloads the iPXE script over HTTP.
"""

from __future__ import annotations

import argparse
import json
import os
import shutil
import signal
import subprocess
import sys
import threading
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

SERVER_IP = "10.77.0.1"
ROUTER_IP = "10.77.0.2"
QEMU_MAC = "52:54:00:12:34:56"
BRIDGE = "br0"
TAP = "tap0"
HTTP_PORT = 8080
TFTP_PORT = 69


def sh(cmd, *, check=False, timeout=20):
    return subprocess.run(cmd, shell=True, check=check, capture_output=True, text=True, timeout=timeout)


def step(msg: str) -> None:
    print(f"[{time.strftime('%H:%M:%S')}] {msg}", flush=True)


class RouterNS:
    """A second network namespace running dnsmasq as the real DHCP server."""

    def __init__(self, out: Path):
        self.out = out
        self.pid = None
        self.proc = None
        self.dnsmasq = None

    def start(self) -> None:
        self.proc = subprocess.Popen(["unshare", "-n", "sleep", "3600"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        self.pid = self.proc.pid
        time.sleep(0.3)
        if self.proc.poll() is not None:
            raise RuntimeError("failed to start helper network namespace")
        r = sh(f"ip link add veth-r type veth peer name veth-b && ip link set veth-b master {BRIDGE} up && ip link set veth-r netns {self.pid}")
        if r.returncode != 0:
            raise RuntimeError(f"veth setup failed: {r.stderr}")
        setup = (
            "ip link set lo up; "
            "ip link set veth-r name eth0; "
            f"ip addr add {ROUTER_IP}/24 dev eth0; "
            "ip link set eth0 up"
        )
        r = sh(f"nsenter -t {self.pid} -n sh -c \"{setup}\"")
        if r.returncode != 0:
            raise RuntimeError(f"router ns setup failed: {r.stderr}")
        leases = self.out / "dnsmasq.leases"
        log = self.out / "dnsmasq.log"
        self.log_path = log
        cmd = (
            f"nsenter -t {self.pid} -n dnsmasq --no-daemon --keep-in-foreground "
            "--interface=eth0 --bind-interfaces "
            "--dhcp-range=10.77.0.50,10.77.0.150,255.255.255.0,1h "
            f"--dhcp-option=option:router,{ROUTER_IP} --dhcp-option=option:dns-server,{ROUTER_IP} "
            "--dhcp-authoritative --dhcp-leasefile=" + str(leases) + " "
            "--log-dhcp --log-facility=" + str(log)
        )
        self.dnsmasq = subprocess.Popen(cmd, shell=True, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, text=True)
        time.sleep(0.8)
        if self.dnsmasq.poll() is not None:
            raise RuntimeError(f"dnsmasq failed to start: {self.dnsmasq.stderr.read()}")
        step("dnsmasq (DHCP 'router') started in a separate netns")

    def stop(self) -> None:
        if self.dnsmasq is not None:
            try:
                self.dnsmasq.terminate()
                self.dnsmasq.wait(timeout=3)
            except Exception:
                self.dnsmasq.kill()
            self.dnsmasq = None
        if self.proc is not None:
            try:
                self.proc.kill()
                self.proc.wait(timeout=2)
            except Exception:
                pass
            self.proc = None
            self.pid = None


def setup_netns(proxy: bool, out: Path) -> RouterNS | None:
    r = sh("ip link set lo up", check=True)
    sh(f"ip link add {BRIDGE} type bridge", check=True)
    sh(f"ip addr add {SERVER_IP}/24 dev {BRIDGE}", check=True)
    sh(f"ip link set {BRIDGE} up", check=True)
    sh("ip route add 255.255.255.255/32 dev br0", check=True)
    sh(f"ip tuntap add dev {TAP} mode tap", check=True)
    sh(f"ip link set {TAP} up", check=True)
    sh(f"ip link set {TAP} master {BRIDGE}", check=True)
    # Without this, locally generated UDP replies keep a partial checksum on
    # the tap device and guests with strict checksum validation (udhcpc) drop
    # them. Real NICs compute the checksum in hardware.
    sh(f"ethtool -K {TAP} tx off rx off")
    router = None
    if proxy:
        router = RouterNS(out)
        router.start()
    return router


def make_config(mode: str, firmware: str) -> dict:
    return {
        "firmware": firmware,
        "mode": mode,
        "interface": BRIDGE,
        "menu_timeout": 2,
        "default_entry": "alpine",
        "entries": [
            {"id": "alpine", "title": "Alpine Linux Live", "type": "linux", "enabled": True,
             "kernel": "vmlinuz-lts", "initrd": "initramfs-lts",
             "cmdline": "console=ttyS0,115200 ip=dhcp"},
            {"id": "local", "title": "Локальный диск", "type": "local", "enabled": True},
        ],
        "pool": {"start": "10.77.0.100", "end": "10.77.0.150", "netmask": "255.255.255.0",
                 "gateway": SERVER_IP, "dns": SERVER_IP, "lease_time": 3600},
    }


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--mode", choices=["full", "proxy", "discovery"], default="full")
    ap.add_argument("--firmware", choices=["ipxe", "pxelinux", "grub2"], default="ipxe")
    ap.add_argument("--kernel", required=True)
    ap.add_argument("--initrd", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--force-pxe", action="store_true")
    ap.add_argument("--timeout", type=float, default=200.0)
    ap.add_argument("--marker", default="Obtaining IP via DHCP (eth0): ok")
    ap.add_argument("--skip-netns", action="store_true", help="network namespace is already prepared")
    args = ap.parse_args()

    out = Path(args.out).resolve()
    if out.exists():
        shutil.rmtree(out)
    out.mkdir(parents=True)
    data_dir = out / "data"
    tftp_root = data_dir / "tftp"
    tftp_root.mkdir(parents=True)
    for src, name in ((args.kernel, "vmlinuz-lts"), (args.initrd, "initramfs-lts")):
        dst = tftp_root / name
        try:
            os.link(src, dst)
        except OSError:
            shutil.copyfile(src, dst)
    (data_dir / "config.json").write_text(json.dumps(make_config(args.mode, args.firmware), ensure_ascii=False, indent=2), encoding="utf-8")

    serial_log = out / "serial.log"
    serial_log.write_bytes(b"")
    result: dict = {"mode": args.mode, "firmware": args.firmware, "force_pxe": args.force_pxe, "checks": {}, "ok": False}
    router = None
    qemu = None
    app = None
    httpd = None
    started = time.time()
    try:
        if not args.skip_netns:
            router = setup_netns(args.mode == "proxy", out)

        from pxe_studio import dhcp
        if args.force_pxe:
            orig_bootfile_for = dhcp.DHCPCore._bootfile_for

            def bootfile_for_no_ipxe(self, pkt):
                if pkt.get("is_ipxe"):
                    pkt = dict(pkt)
                    pkt["is_ipxe"] = False
                return orig_bootfile_for(self, pkt)

            dhcp.DHCPCore._bootfile_for = bootfile_for_no_ipxe

        from pxe_studio import firmware as fwmod
        from pxe_studio.app import App
        from pxe_studio.web import make_server

        app = App(data_dir, http_port=HTTP_PORT, tftp_port=TFTP_PORT)
        httpd = make_server(app, "0.0.0.0", HTTP_PORT)
        threading.Thread(target=httpd.serve_forever, kwargs={"poll_interval": 0.2}, daemon=True, name="pxe-http").start()
        app.start_services()
        time.sleep(0.4)
        snap = app.snapshot()
        st = snap["status"]
        result["initial_status"] = {"dhcp": st["dhcp"], "tftp": st["tftp"]["running"], "warnings": [w["text"] for w in st["warnings"]]}
        if not st["dhcp"]["running"]:
            raise RuntimeError(f"DHCP did not start: {st['dhcp']['error']}")
        if not st["tftp"]["running"]:
            raise RuntimeError(f"TFTP did not start: {st['tftp']['error']}")
        if args.force_pxe and args.mode != "discovery" and args.firmware in ("pxelinux", "grub2"):
            pass  # firmware already chosen via config

        # Install the selected firmware (bundled fallback / grub-mknetdir).
        msg = fwmod.install_firmware(app, args.firmware)
        result["install_message"] = msg
        step(f"firmware installed: {msg}")

        if args.mode == "discovery":
            # No DHCP answers in discovery mode: only verify the QEMU ROM's
            # DISCOVER gets logged, then stop.
            cmd = [
                "qemu-system-x86_64", "-accel", "tcg", "-m", "1024", "-smp", "2", "-nographic", "-no-reboot",
                "-netdev", f"tap,id=n1,ifname={TAP},script=no,downscript=no", "-device", "e1000,netdev=n1",
                "-boot", "n", "-serial", f"file:{serial_log}", "-monitor", "none", "-display", "none",
            ]
            qemu = subprocess.Popen(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            deadline = time.time() + 40
            found = False
            while time.time() < deadline:
                time.sleep(0.5)
                snap = app.snapshot()
                if any(h.get("mac") == QEMU_MAC and h.get("pxe") for h in snap["hosts"]):
                    found = True
                    break
            result["checks"]["host_discovered_without_dhcp_reply"] = found
            result["ok"] = bool(found)
            return finish(out, result, serial_log, app, started)

        step("starting QEMU (Legacy BIOS PXE, TCG)…")
        qcmd = [
            "qemu-system-x86_64", "-accel", "tcg", "-m", "1024", "-smp", "2", "-nographic", "-no-reboot",
            "-netdev", f"tap,id=n1,ifname={TAP},script=no,downscript=no", "-device", "e1000,netdev=n1",
            "-boot", "n", "-serial", f"file:{serial_log}", "-monitor", "none", "-display", "none",
        ]
        qemu = subprocess.Popen(qcmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        deadline = time.time() + args.timeout
        marker = args.marker.encode()
        booted = False
        while time.time() < deadline:
            if qemu.poll() is not None:
                break
            try:
                data = serial_log.read_bytes()
            except OSError:
                data = b""
            if marker in data:
                booted = True
                break
            time.sleep(0.5)
        result["boot_time"] = round(time.time() - started, 1)
        serial_data = serial_log.read_bytes()
        result["checks"]["kernel_banner"] = b"Linux version" in serial_data
        result["checks"]["marker"] = marker.decode() in serial_data.decode("utf-8", "replace")
        result["checks"]["booted"] = booted
        # Let the guest settle a little so DHCP/HTTP/TFTP logs are complete.
        time.sleep(2.0)
        snap = app.snapshot()
        logs = [l["text"] for l in snap["logs"]]
        result["log_tail"] = logs[-40:]
        result["hosts"] = [{k: h[k] for k in ("mac", "ip", "hostname", "arch_name", "pxe", "user_class", "stage", "source")} for h in snap["hosts"]]
        host = next((h for h in snap["hosts"] if h.get("mac") == QEMU_MAC), None)
        result["checks"]["host_discovered"] = host is not None
        result["checks"]["host_pxe"] = bool(host and host.get("pxe"))
        result["checks"]["host_has_ip"] = bool(host and host.get("ip"))
        if args.firmware == "ipxe" and not args.force_pxe:
            result["checks"]["ipxe_http_script"] = any("получил сценарий меню" in l for l in logs)
            result["checks"]["http_kernel"] = any("HTTP: vmlinuz-lts" in l for l in logs)
            result["checks"]["http_initrd"] = any("HTTP: initramfs-lts" in l for l in logs)
        elif args.firmware == "pxelinux":
            result["checks"]["tftp_pxelinux"] = any("TFTP: pxelinux.0" in l for l in logs)
            result["checks"]["tftp_kernel"] = any("TFTP: vmlinuz-lts" in l for l in logs)
            result["checks"]["tftp_initrd"] = any("TFTP: initramfs-lts" in l for l in logs)
        elif args.firmware == "grub2":
            result["checks"]["tftp_core"] = any("TFTP: grub/i386-pc/core.0" in l for l in logs)
            result["checks"]["tftp_grub_cfg"] = any("TFTP: grub/grub.cfg" in l for l in logs)
            result["checks"]["tftp_kernel"] = any("TFTP: vmlinuz-lts" in l for l in logs)
            result["checks"]["tftp_initrd"] = any("TFTP: initramfs-lts" in l for l in logs)
        if args.mode == "proxy":
            dlog = router.log_path.read_text(errors="replace") if router and router.log_path.exists() else ""
            result["checks"]["dnsmasq_lease"] = "DHCPACK" in dlog
            result["checks"]["proxy_offer"] = any("proxyDHCP OFFER" in l or "Отправлен DHCPACK" in l for l in logs)
            (out / "dnsmasq_tail.log").write_text("\n".join(dlog.splitlines()[-30:]) + "\n")
        if args.mode == "full":
            result["checks"]["dhcp_ack"] = any("Отправлен DHCPACK" in l for l in logs)
        result["ok"] = all(bool(v) for v in result["checks"].values())
        return finish(out, result, serial_log, app, started)
    except Exception as e:  # noqa: BLE001
        import traceback
        result["error"] = f"{type(e).__name__}: {e}"
        result["traceback"] = traceback.format_exc()
        return finish(out, result, serial_log, app, started, error=True)
    finally:
        if qemu is not None and qemu.poll() is None:
            qemu.terminate()
            try:
                qemu.wait(timeout=4)
            except Exception:
                qemu.kill()
        if httpd is not None:
            try:
                httpd.shutdown()
                httpd.server_close()
            except Exception:
                pass
        if app is not None:
            try:
                app.stop()
            except Exception:
                pass
        if router is not None:
            router.stop()


def finish(out: Path, result: dict, serial_log: Path, app, started: float, error: bool = False) -> int:
    result["duration"] = round(time.time() - started, 1)
    (out / "result.json").write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    try:
        tail = serial_log.read_bytes().decode("utf-8", "replace").splitlines()[-25:]
        (out / "serial_tail.txt").write_text("\n".join(tail) + "\n", encoding="utf-8")
    except OSError:
        pass
    if app is not None:
        try:
            (out / "app_logs.txt").write_text("\n".join(l["text"] for l in app.snapshot()["logs"]), encoding="utf-8")
        except Exception:
            pass
    name = f"{result['mode']}/{result['firmware']}" + ("/force-pxe" if result["force_pxe"] else "")
    if result.get("ok"):
        print(f"PASS {name} ({result.get('boot_time', result.get('duration'))}s) checks={result['checks']}", flush=True)
        return 0
    if error:
        print(f"ERROR {name}: {result.get('error')}", flush=True)
        print(result.get("traceback", ""), flush=True)
    else:
        failed = [k for k, v in result.get("checks", {}).items() if not v]
        print(f"FAIL {name}: failed checks {failed}", flush=True)
    for line in result.get("log_tail", [])[-15:]:
        print("   log:", line, flush=True)
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
