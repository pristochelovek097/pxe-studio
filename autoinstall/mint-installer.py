#!/usr/bin/python3
"""Headless drivers for the Linux Mint live-installer engine.

Runs on a booted Linux Mint live system (casper). The real
``/usr/lib/live-installer/installer.py`` InstallerEngine is used for the
installation; only the GTK-oriented ``partitioning`` module is replaced with a
headless implementation of the few functions the engine needs.

Kernel cmdline parameters (all optional):
  mintdisk=/dev/sda     target disk (default: largest non-removable disk)
  mintuser=pxe          username (default pxe)
  mintpass=pxe          password for user and root (default pxe)
  minthost=linuxmint    hostname (default linuxmint)
  mintlang=en_US        locale (default en_US)
  minttz=Etc/UTC        timezone (default Etc/UTC)
  mintswap=0            disable swapfile creation
  mintpower=reboot      reboot (default) or poweroff after installation

WARNING: the target disk is completely erased.
"""

from __future__ import annotations

import glob
import json
import math
import os
import re
import subprocess
import sys
import time
import types
from glob import glob as _glob

LOG_PATH = "/var/log/pxe-mint-autoinstall.log"


class _Tee:
    def __init__(self, primary, log_fh):
        self.primary = primary
        self.log_fh = log_fh

    def write(self, text):
        try:
            self.primary.write(text)
        except Exception:
            pass
        try:
            self.log_fh.write(text)
        except Exception:
            pass
        return len(text)

    def flush(self):
        for target in (self.primary, self.log_fh):
            try:
                target.flush()
            except Exception:
                pass

    def isatty(self):
        return False


def log(msg: str) -> None:
    print(f"[mint-auto] {msg}", flush=True)


def cmdline() -> dict[str, str]:
    result: dict[str, str] = {}
    try:
        raw = open("/proc/cmdline", encoding="utf-8", errors="replace").read()
    except OSError:
        return result
    for token in raw.split():
        if "=" in token:
            key, value = token.split("=", 1)
            result[key] = value
        else:
            result[token] = "1"
    return result


def find_target_disk(params: dict[str, str]) -> str:
    explicit = params.get("mintdisk", "").strip()
    if explicit:
        if not os.path.exists(explicit):
            raise RuntimeError(f"указанный диск не найден: {explicit}")
        return explicit

    output = subprocess.check_output(
        ["lsblk", "-bndpo", "NAME,TYPE,RM,SIZE"],
        text=True, errors="replace",
    )
    fixed: list[tuple[int, str]] = []
    removable: list[tuple[int, str]] = []
    for line in output.splitlines():
        fields = line.split()
        if len(fields) < 4 or fields[1] != "disk":
            continue
        name, size, rm = fields[0], fields[3], fields[2]
        try:
            size_b = int(size)
        except ValueError:
            continue
        if size_b <= 0 or not os.path.exists(name):
            continue
        # Never target the medium holding the live filesystem.
        if "/cdrom" in name or name.startswith("/dev/sr"):
            continue
        (removable if rm == "1" else fixed).append((size_b, name))
    candidates = fixed or removable
    if not candidates:
        raise RuntimeError("не найден подходящий диск для установки (укажите mintdisk=/dev/sdX)")
    candidates.sort(reverse=True)
    return candidates[0][1]


def make_partitioning_stub() -> types.ModuleType:
    """Headless replacement for /usr/lib/live-installer/partitioning.py."""
    mod = types.ModuleType("partitioning")

    mod.TMP_MOUNTPOINT = "/tmp/live-installer/tmpmount"
    mod.EFI_MOUNT_POINT = "/boot/efi"
    mod.SWAP_MOUNT_POINT = "swap"
    SWAPFILE_MAX_SHARE = 0.10

    def get_device_naming_scheme_prefix(device_name: str) -> str:
        return "p" if device_name and device_name[-1].isdigit() else ""

    def get_ram_mb() -> float:
        try:
            with open("/proc/meminfo", encoding="utf-8") as fh:
                for line in fh:
                    if line.startswith("MemTotal:"):
                        return int(line.split()[1]) / 1024.0
        except OSError:
            pass
        return 1024.0

    def is_laptop() -> bool:
        for battery_type in _glob("/sys/class/power_supply/*/type"):
            try:
                if open(battery_type, encoding="utf-8").read().strip() != "Battery":
                    continue
            except OSError:
                continue
            scope = os.path.join(os.path.dirname(battery_type), "scope")
            if os.path.exists(scope):
                try:
                    if open(scope, encoding="utf-8").read().strip() != "Device":
                        continue
                except OSError:
                    continue
            return True
        return False

    def get_swapfile_recommended_mb(ram_mb: float, total_mb: float, laptop: bool) -> int:
        max_mb = SWAPFILE_MAX_SHARE * total_mb
        if laptop and ram_mb * 1.1 <= max_mb:
            size_mb = ram_mb * 1.1
        else:
            size_mb = min(math.sqrt(ram_mb / 1024.0) * 1024.0, max_mb)
        return max(256, int(size_mb // 100 * 100))

    def get_swapfile_size_mb(path: str = "/target") -> int:
        st = os.statvfs(path)
        return get_swapfile_recommended_mb(
            get_ram_mb(), st.f_blocks * st.f_frsize / (1024 * 1024), is_laptop()
        )

    def full_disk_format(device, create_boot: bool = False):
        # Remove any LVM volumes using the target disk (best effort).
        try:
            output = subprocess.getoutput("pvs --reportformat json")
            data = json.loads(output)
            for volume in data.get("report", []):
                for pv in volume.get("pv", []):
                    pv_name = pv.get("pv_name", "")
                    vg_name = pv.get("vg_name", "")
                    if pv_name.startswith(device.path) and vg_name:
                        log(f"Удаление LVM-тома {vg_name} с {pv_name}")
                        os.system(f"vgremove -y {vg_name}")
        except Exception as exc:  # noqa: BLE001 - mirrors upstream behaviour
            print(f"Failed to detect LVM volumes: {exc}")

        os.system("swapoff -a 2>/dev/null || true")
        os.system("umount -R /target 2>/dev/null || true")

        rc = os.system(f"parted -s {device.path} mklabel gpt")
        if rc != 0:
            raise RuntimeError(f"не удалось создать таблицу разделов GPT на {device.path}")

        gptonefi = os.path.exists("/sys/firmware/efi")
        mkpart = (
            # (condition, mount_as, format_as, mkfs command, size_mib)
            (not gptonefi, None, None, None, 1),
            (True, "/boot/efi", "vfat", "mkfs.vfat {} -F 32", 513),
            (create_boot, "/boot", "ext4", "mkfs.ext4 -F {}", 2048),
            (True, "/", "ext4", "mkfs.ext4 -F {}", 0),
        )

        def run_parted(cmd: str) -> int:
            return os.system("parted --script --align optimal {} {} ; sync".format(device.path, cmd))

        start_mib = 1
        partition_number = 0
        esp_number = 0
        prefix = get_device_naming_scheme_prefix(device.path)
        for condition, mount_as, format_as, mkfs, size_mib in mkpart:
            if not condition:
                continue
            partition_number += 1
            if mount_as == "/boot/efi":
                esp_number = partition_number
            end = "{}MiB".format(start_mib + size_mib) if size_mib else "100%"
            part_name = "EFI System Partition" if mount_as == "/boot/efi" else ""
            mkpart_cmd = f"mkpart \"'{part_name}'\" {start_mib}MiB {end}"
            log(f"parted: {mkpart_cmd}")
            run_parted(mkpart_cmd)
            partition_path = "{}{}{}".format(device.path, prefix, partition_number)
            tries = 0
            while not os.path.exists(partition_path):
                if tries >= 5:
                    raise RuntimeError(f"раздел {partition_path} не появился")
                tries += 1
                os.system("udevadm settle 2>/dev/null || true")
                os.sync()
                time.sleep(1)
            if mkfs is None:
                run_parted(f"set {partition_number} bios_grub on")
                start_mib += size_mib
                continue
            command = mkfs.format(partition_path)
            log(f"mkfs: {command}")
            if os.system(command) != 0:
                raise RuntimeError(f"не удалось отформатировать {partition_path}")
            start_mib += size_mib
        if esp_number:
            run_parted(f"set {esp_number} boot on")
        return ((i[1], i[2]) for i in mkpart if i[0] and i[3])

    mod.get_device_naming_scheme_prefix = get_device_naming_scheme_prefix
    mod.get_ram_mb = get_ram_mb
    mod.is_laptop = is_laptop
    mod.get_swapfile_recommended_mb = get_swapfile_recommended_mb
    mod.get_swapfile_size_mb = get_swapfile_size_mb
    mod.full_disk_format = full_disk_format
    return mod


def main() -> int:
    os.makedirs("/var/log", exist_ok=True)
    try:
        log_fh = open(LOG_PATH, "a", buffering=1, encoding="utf-8", errors="replace")
        sys.stdout = _Tee(sys.__stdout__, log_fh)
        sys.stderr = _Tee(sys.__stderr__, log_fh)
    except OSError:
        pass

    params = cmdline()
    if not params.get("mint-autoinstall"):
        log("mint-autoinstall не указан в /proc/cmdline, выход")
        return 0

    log("=== Автоустановка Linux Mint (PXE Studio) ===")
    try:
        disk = find_target_disk(params)
        username = params.get("mintuser", "pxe") or "pxe"
        password = params.get("mintpass", "pxe") or "pxe"
        hostname = params.get("minthost", "linuxmint-auto") or "linuxmint-auto"
        language = params.get("mintlang", "en_US") or "en_US"
        timezone = params.get("minttz", "Etc/UTC") or "Etc/UTC"
        power = (params.get("mintpower", "reboot") or "reboot").lower()
        use_swap = params.get("mintswap", "1") not in ("0", "no", "false")

        log(f"Целевой диск: {disk} (ВСЕ ДАННЫЕ БУДУТ СТЁРТЫ)")
        if not os.path.isdir("/cdrom/casper") and not os.path.isdir("/root/cdrom/casper"):
            raise RuntimeError("не найден live-носитель /cdrom/casper")

        sys.modules["partitioning"] = make_partitioning_stub()
        sys.path.insert(0, "/usr/lib/live-installer")
        import installer  # type: ignore  # noqa: E402

        setup = installer.Setup()
        setup.is_mint = True
        setup.oem_mode = False
        setup.oem_config = False
        setup.language = language
        setup.timezone = timezone
        setup.keyboard_model = "pc105"
        setup.keyboard_model_description = "Generic 105-key PC"
        setup.keyboard_layout = "us"
        setup.keyboard_layout_description = "English (US)"
        setup.keyboard_variant = ""
        setup.keyboard_variant_description = ""
        setup.username = username
        setup.real_name = "PXE User"
        setup.password1 = password
        setup.password2 = password
        setup.hostname = hostname
        setup.autologin = True
        setup.ecryptfs = False
        setup.automated = True
        setup.luks = False
        setup.disk = disk
        setup.diskname = f"{disk} (auto)"
        setup.grub_device = disk
        setup.gptonefi = os.path.exists("/sys/firmware/efi")
        setup.partitions = []
        setup.skip_mount = False
        setup.swapfile = use_swap
        setup.swapfile_size = 0
        setup.passphrase1 = None
        setup.passphrase2 = None

        log(f"Режим прошивки: {'UEFI' if setup.gptonefi else 'Legacy BIOS'}; swapfile: {use_swap}")
        engine = installer.InstallerEngine(setup)
        state = {"error": None}

        def on_progress(percentage, pulse, done, message):
            log(f"{percentage}% {message}")

        def on_error(message="", **kwargs):
            text = message or kwargs.get("message") or "неизвестная ошибка установщика"
            state["error"] = text
            log(f"ОШИБКА установщика: {text}")

        engine.set_progress_hook(on_progress)
        engine.set_error_hook(on_error)

        try:
            engine.start_installation()
        except Exception as exc:  # noqa: BLE001
            state["error"] = str(exc)
            log(f"Исключение на этапе start_installation: {exc}")

        if state["error"] and not os.path.exists("/target/etc/fstab"):
            raise RuntimeError(state["error"])

        if not state["error"]:
            try:
                engine.finish_installation()
            except Exception as exc:  # noqa: BLE001
                state["error"] = str(exc)
                log(f"Исключение на этапе finish_installation: {exc}")

        if state["error"]:
            # finish_installation may record a non-fatal GRUB warning; the
            # system is still installed.  Keep the warning in the log.
            if not os.path.exists("/target/boot"):
                raise RuntimeError(state["error"])
            log(f"Установка завершена с предупреждением: {state['error']}")
        else:
            log("Установка Linux Mint успешно завершена")

        log(f"Учётные записи: root/{password}, {username}/{password}; hostname {hostname}")
        os.sync()
        time.sleep(2)
        if power == "poweroff":
            os.system("systemctl poweroff -f || poweroff -f")
        else:
            os.system("systemctl reboot -f || reboot -f")
        return 0
    except Exception as exc:  # noqa: BLE001
        log(f"КРИТИЧЕСКАЯ ОШИБКА: {exc}")
        time.sleep(5)
        return 1


if __name__ == "__main__":
    sys.exit(main())
