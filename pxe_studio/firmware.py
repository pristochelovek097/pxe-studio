"""Installation of bootloader firmware (iPXE, PXELINUX, GRUB 2).

Each installer tries the official download first and falls back to the
bundled copy in ./vendor so that everything also works offline.
"""

from __future__ import annotations

import io
import os
import shutil
import subprocess
import tarfile
import tempfile
import threading
import urllib.request
from pathlib import Path

from .bootmenu import FIRMWARES, FIRMWARE_ORDER

BUNDLED_DIR = Path(__file__).resolve().parent.parent / "vendor"
UA = "PXE-Studio/1.0"
_install_lock = threading.Lock()

SYSLINUX_URL = "https://mirrors.edge.kernel.org/pub/linux/utils/boot/syslinux/syslinux-6.03.tar.gz"
SYSLINUX_MEMBERS = {
    "pxelinux.0": "bios/core/pxelinux.0",
    "ldlinux.c32": "bios/com32/elflink/ldlinux/ldlinux.c32",
    "menu.c32": "bios/com32/menu/menu.c32",
    "libutil.c32": "bios/com32/libutil/libutil.c32",
    "libcom32.c32": "bios/com32/lib/libcom32.c32",
    "memdisk": "bios/memdisk/memdisk",
}


def _fetch(url: str, timeout: float = 20.0, max_bytes: int = 64 * 1024 * 1024) -> bytes:
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        data = resp.read(max_bytes + 1)
    if len(data) > max_bytes:
        raise ValueError("download too large")
    return data


def firmware_state(app) -> list[dict]:
    root = Path(app.tftp_root)
    items = []
    for fw_id in FIRMWARE_ORDER:
        meta = FIRMWARES[fw_id]
        missing = [f for f in meta["required"] if not (root / f).is_file()]
        installed = not missing
        memdisk_missing = "memdisk" in meta["optional"] and not (root / "memdisk").is_file()
        files = []
        listed = list(meta["required"] + meta["optional"])
        if meta.get("uefi_bootfile") and meta["uefi_bootfile"] not in listed:
            listed.append(meta["uefi_bootfile"])
        for f in listed:
            p = root / f
            files.append({
                "name": f,
                "required": f in meta["required"],
                "present": p.is_file(),
                "size": p.stat().st_size if p.is_file() else 0,
            })
        bundled_path = BUNDLED_DIR / Path(meta["bundled"]).relative_to("vendor") if meta["bundled"] else None
        uefi_file = meta.get("uefi_bootfile") or ""
        items.append({
            "id": fw_id,
            "name": meta["name"],
            "kind": meta["kind"],
            "tagline": meta["tagline"],
            "description": meta["description"],
            "bootfile": meta["bootfile"],
            "uefi_bootfile": uefi_file,
            "uefi_installed": bool(uefi_file and (root / uefi_file).is_file()),
            "manual_file": meta["manual_file"],
            "manual_hint": meta["manual_hint"],
            "installed": installed,
            "missing": missing,
            "memdisk_missing": memdisk_missing,
            "files": files,
            "has_download": bool(meta.get("download")) or fw_id == "grub2",
            "has_bundle": bool(bundled_path and bundled_path.exists()),
            "active": app.config["firmware"] == fw_id,
        })
    return items


def _atomic_write(path: Path, data: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix=".tmp-", dir=str(path.parent))
    try:
        with os.fdopen(fd, "wb") as f:
            f.write(data)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, path)
    except Exception:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise


def _install_ipxe(app, meta) -> str:
    root = Path(app.tftp_root)
    data = None
    source = ""
    # Prefer the bundled copy: installation is instant and works offline.
    bundle = BUNDLED_DIR / "ipxe" / "undionly.kpxe"
    if bundle.is_file():
        data = bundle.read_bytes()
        source = "взято из комплекта"
    else:
        try:
            data = _fetch(meta["download"], timeout=20)
            if len(data) < 20_000:
                raise ValueError("suspiciously small iPXE image")
            source = "загружено с boot.ipxe.org"
        except Exception:
            raise RuntimeError("Не удалось скачать iPXE и нет комплектного файла")
    _atomic_write(root / "undionly.kpxe", data)
    uefi_note = ""
    uefi_bundle = BUNDLED_DIR / "uefi" / "ipxe.efi"
    if uefi_bundle.is_file():
        udata = uefi_bundle.read_bytes()
        _atomic_write(root / "ipxe.efi", udata)
        uefi_note = f", ipxe.efi ({len(udata) // 1024} КБ)"
    wimboot_bundle = BUNDLED_DIR / "wimboot" / "wimboot"
    if wimboot_bundle.is_file():
        _atomic_write(root / "wimboot", wimboot_bundle.read_bytes())
        uefi_note += ", wimboot"
    return f"iPXE установлен: undionly.kpxe ({len(data) // 1024} КБ){uefi_note}, {source}"


def _install_pxelinux(app, meta) -> str:
    root = Path(app.tftp_root)
    files: dict[str, bytes] = {}
    source = ""
    vendor = BUNDLED_DIR / "syslinux"
    if (vendor / "pxelinux.0").is_file():
        # Prefer the bundled SYSLINUX: instant and offline.
        files = {name: (vendor / name).read_bytes() for name in SYSLINUX_MEMBERS if (vendor / name).is_file()}
        source = "из комплекта"
    else:
        try:
            tar_data = _fetch(SYSLINUX_URL, timeout=45)
            wanted = {v: k for k, v in SYSLINUX_MEMBERS.items()}
            with tarfile.open(fileobj=io.BytesIO(tar_data), mode="r:gz") as tar:
                for member in tar.getmembers():
                    suffix = member.name.split("syslinux-6.03/", 1)[-1]
                    if suffix in wanted and member.isfile():
                        f = tar.extractfile(member)
                        if f:
                            files[wanted[suffix]] = f.read()
            if not all(k in files for k in ("pxelinux.0", "ldlinux.c32", "menu.c32")):
                raise ValueError("unexpected syslinux archive layout")
            source = "SYSLINUX 6.03 с kernel.org"
        except Exception:
            raise RuntimeError("Не удалось скачать SYSLINUX и нет комплектных файлов")
    for name, data in files.items():
        _atomic_write(root / name, data)
    return f"PXELINUX установлен: pxelinux.0 + {len(files) - 1} модулей ({source})"


def _install_grub2(app, meta) -> str:
    root = Path(app.tftp_root)
    source = ""
    with tempfile.TemporaryDirectory(prefix="pxe-grub-") as tmp:
        tmp_path = Path(tmp)
        exe = shutil.which("grub-mknetdir")
        ok = False
        if exe:
            try:
                proc = subprocess.run(
                    [exe, "--net-directory", str(tmp_path), "--subdir", "/grub"],
                    stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=90,
                )
                if proc.returncode == 0 and (tmp_path / "grub" / "i386-pc" / "core.0").is_file():
                    ok = True
                    source = "собран через grub-mknetdir"
            except Exception:
                ok = False
        if ok:
            src = tmp_path / "grub" / "i386-pc"
        else:
            src = BUNDLED_DIR / "grub2" / "grub" / "i386-pc"
            if not (src / "core.0").is_file():
                raise RuntimeError("Не удалось собрать GRUB 2 (нет grub-mknetdir) и нет комплектной сборки")
            source = "из комплекта"
        target = root / "grub" / "i386-pc"
        staging = root / f".grub-i386-pc-{os.getpid()}"
        if staging.exists():
            shutil.rmtree(staging, ignore_errors=True)
        shutil.copytree(src, staging)
        if target.exists():
            shutil.rmtree(target, ignore_errors=True)
        staging.rename(target)
        # The bootstrap grub.cfg inside i386-pc sources /grub/grub.cfg, which
        # is generated by the app on every config change.
    # UEFI x86_64 GRUB image: rebuild with the current server IP if tools are
    # available, otherwise copy the bundled one.
    grub_uefi_note = ""
    try:
        _install_grub_uefi(app, root)
        grub_uefi_note = ", grubx64.efi"
    except Exception as e:  # noqa: BLE001
        app.add_log("error", f"GRUB UEFI: {e}")
    # memdisk is used for ISO entries with GRUB 2 as well.
    if not (root / "memdisk").is_file():
        memdisk = BUNDLED_DIR / "syslinux" / "memdisk"
        if memdisk.is_file():
            shutil.copyfile(memdisk, root / "memdisk")
    return f"GRUB 2 установлен: grub/i386-pc/core.0{grub_uefi_note} ({source})"


def _install_grub_uefi(app, root: Path) -> None:
    server_ip = app.server_ip() or "192.168.100.1"
    port = int(getattr(app, "http_port", 8081))
    exe = shutil.which("grub-mkstandalone")
    bundle = BUNDLED_DIR / "uefi" / "grubx64.efi"
    if exe:
        cfg = (
            "insmod efinet\ninsmod net\ninsmod tftp\ninsmod http\ninsmod normal\n"
            "if [ -f (tftp)/grub/grub-uefi.cfg ]; then\n"
            "  configfile (tftp)/grub/grub-uefi.cfg\n"
            "fi\n"
            f"if [ -f (http,{server_ip}:{port})/files/grub/grub-uefi.cfg ]; then\n"
            f"  configfile (http,{server_ip}:{port})/files/grub/grub-uefi.cfg\n"
            "fi\n"
        )
        mods = ("part_gpt part_msdos fat ext2 normal configfile linux chain efi_gop efi_uga "
                "all_video gfxterm font echo test search search_fs_file net tftp http efinet ls cat sleep reboot halt")
        with tempfile.TemporaryDirectory(prefix="pxe-grub-uefi-") as tmp:
            cfg_path = Path(tmp) / "grub.cfg"
            cfg_path.write_text(cfg, encoding="utf-8")
            out_path = Path(tmp) / "grubx64.efi"
            proc = subprocess.run(
                [exe, "-O", "x86_64-efi", "--modules=" + mods, "--locales=", "--themes=", "--fonts=",
                 "-o", str(out_path), f"boot/grub/grub.cfg={cfg_path}"],
                stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=90,
            )
            if proc.returncode == 0 and out_path.is_file() and out_path.stat().st_size > 200_000:
                _atomic_write(root / "grubx64.efi", out_path.read_bytes())
                return
        # fall through to bundled
    if bundle.is_file():
        _atomic_write(root / "grubx64.efi", bundle.read_bytes())
        return
    raise RuntimeError("нет grub-mkstandalone и нет комплектного grubx64.efi")


def install_firmware(app, fw_id: str) -> str:
    if fw_id not in FIRMWARES:
        raise ValueError("Неизвестная прошивка")
    meta = FIRMWARES[fw_id]
    with _install_lock:
        app.add_log("system", f"Установка прошивки {meta['name']}…")
        try:
            if fw_id == "ipxe":
                message = _install_ipxe(app, meta)
            elif fw_id == "pxelinux":
                message = _install_pxelinux(app, meta)
            else:
                message = _install_grub2(app, meta)
        except Exception as e:
            app.add_log("error", f"Не удалось установить {meta['name']}: {e}")
            raise
        app.regenerate()
        app.add_log("system", message)
        return message


def install_bootloader_file(app, fw_id: str, stream, length: int) -> tuple[str, int]:
    """Manual drag&drop install of the primary bootloader file."""
    root = Path(app.tftp_root)
    if fw_id == "ipxe":
        target = root / "undionly.kpxe"
    elif fw_id == "pxelinux":
        target = root / "pxelinux.0"
    else:
        raise ValueError("Для GRUB 2 ручная загрузка не поддерживается — используйте кнопку «Установить»")
    fd, tmp = tempfile.mkstemp(prefix=".upload-", dir=str(root))
    total = 0
    try:
        with os.fdopen(fd, "wb") as f:
            remaining = int(length)
            while remaining > 0:
                chunk = stream.read(min(256 * 1024, remaining))
                if not chunk:
                    break
                f.write(chunk)
                total += len(chunk)
                remaining -= len(chunk)
            f.flush()
            os.fsync(f.fileno())
        if total == 0 or total != int(length):
            raise ValueError("Загрузка прервана: получено меньше данных, чем ожидалось")
        os.replace(tmp, target)
    except Exception:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise
    app.regenerate()
    app.add_log("system", f"{FIRMWARES[fw_id]['name']}: загрузчик установлен вручную ({target.name}, {total} байт)")
    return target.name, total
