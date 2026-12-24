"""Boot menu generators for iPXE, PXELINUX and GRUB 2 (all legacy BIOS)."""

from __future__ import annotations

import re
import unicodedata
from urllib.parse import quote

FIRMWARE_ORDER = ["ipxe", "pxelinux", "grub2"]

FIRMWARES = {
    "ipxe": {
        "name": "iPXE",
        "kind": "Legacy BIOS",
        "tagline": "Цепочка через UNDI · HTTP-меню и sanboot",
        "description": (
            "Лёгкий сетевой загрузчик со своим меню. PXE ROM загружает undionly.kpxe по TFTP, "
            "iPXE получает DHCP-адрес ещё раз и забирает меню и ядра по HTTP. ISO-образы "
            "загружаются через sanboot прямо по сети, без memdisk."
        ),
        "bootfile": "undionly.kpxe",
        "uefi_bootfile": "ipxe.efi",
        "required": ["undionly.kpxe"],
        "optional": [],
        "bundled": "vendor/ipxe/undionly.kpxe",
        "download": "https://boot.ipxe.org/undionly.kpxe",
        "manual_file": "undionly.kpxe",
        "manual_hint": "Перетащите сюда undionly.kpxe (или любой .kpxe/.pxe для Legacy BIOS)",
    },
    "pxelinux": {
        "name": "PXELINUX",
        "kind": "Legacy BIOS",
        "tagline": "SYSLINUX 6.03 · классическое меню",
        "description": (
            "Проверенный временем загрузчик из семейства SYSLINUX. Меню и файлы отдаются по TFTP. "
            "Linux-ядра грузятся напрямую, ISO-образы — через memdisk (образ целиком занимает RAM)."
        ),
        "bootfile": "pxelinux.0",
        "required": ["pxelinux.0", "ldlinux.c32", "menu.c32", "libutil.c32", "libcom32.c32"],
        "optional": ["memdisk"],
        "bundled": "vendor/syslinux",
        "download": "https://mirrors.edge.kernel.org/pub/linux/utils/boot/syslinux/syslinux-6.03.tar.gz",
        "manual_file": "pxelinux.0",
        "manual_hint": "Перетащите pxelinux.0 (остальные .c32-модули лучше взять кнопкой «Установить»)",
    },
    "grub2": {
        "name": "GRUB 2",
        "kind": "Legacy BIOS",
        "tagline": "BIOS PXE · модульное меню",
        "description": (
            "Современный GRUB в режиме PXE (i386-pc). Умеет Linux-ядра, цепочку с локального диска "
            "и ISO через memdisk; файлы читает по TFTP. Собирается из системных модулей GRUB "
            "или берётся из комплекта."
        ),
        "bootfile": "grub/i386-pc/core.0",
        "uefi_bootfile": "grubx64.efi",
        "required": ["grub/i386-pc/core.0", "grub/i386-pc/normal.mod"],
        "optional": ["memdisk"],
        "bundled": "vendor/grub2/grub",
        "download": "",
        "manual_file": "",
        "manual_hint": "Установка собирает PXE-образ через grub-mknetdir (или берёт готовый из комплекта)",
    },
}

# ---------------------------------------------------------------------------
# Text helpers
# ---------------------------------------------------------------------------

_TRANSLIT = {
    "а": "a", "б": "b", "в": "v", "г": "g", "д": "d", "е": "e", "ё": "e", "ж": "zh",
    "з": "z", "и": "i", "й": "y", "к": "k", "л": "l", "м": "m", "н": "n", "о": "o",
    "п": "p", "р": "r", "с": "s", "т": "t", "у": "u", "ф": "f", "х": "kh", "ц": "ts",
    "ч": "ch", "ш": "sh", "щ": "shch", "ъ": "", "ы": "y", "ь": "", "э": "e", "ю": "yu",
    "я": "ya",
    "А": "A", "Б": "B", "В": "V", "Г": "G", "Д": "D", "Е": "E", "Ё": "E", "Ж": "Zh",
    "З": "Z", "И": "I", "Й": "Y", "К": "K", "Л": "L", "М": "M", "Н": "N", "О": "O",
    "П": "P", "Р": "R", "С": "S", "Т": "T", "У": "U", "Ф": "F", "Х": "Kh", "Ц": "Ts",
    "Ч": "Ch", "Ш": "Sh", "Щ": "Shch", "Ъ": "", "Ы": "Y", "Ь": "", "Э": "E", "Ю": "Yu",
    "Я": "Ya",
    "—": "-", "–": "-", "«": '"', "»": '"', "“": '"', "”": '"', "„": '"', "‘": "'",
    "’": "'", "…": "...", "№": "No", "×": "x", "·": "-", "•": "-", "©": "(c)",
    "®": "(r)", "→": "->", "←": "<-",
}


def translit(text: str) -> str:
    out = []
    for ch in text:
        if ch in _TRANSLIT:
            out.append(_TRANSLIT[ch])
        else:
            out.append(ch)
    s = "".join(out)
    s = unicodedata.normalize("NFKD", s)
    return s.encode("ascii", "ignore").decode("ascii")


def menu_title(text: str) -> str:
    """Bootloader-safe ASCII title (VGA console has no Cyrillic font)."""
    s = translit(text or "")
    s = re.sub(r"[^A-Za-z0-9 ._+\-()\[\]/:!?&,@=\"']", " ", s)
    s = re.sub(r"\s+", " ", s).strip(" .-")
    return s or "Boot entry"


def render_cmdline(cmdline: str, server_ip: str, http_port: int) -> str:
    """Substitute server-dependent placeholders in a cmdline.

    {server} -> server IPv4, {port} -> HTTP port, {http} -> http://<server>:<port>
    """
    s = clean_cmdline(cmdline)
    if "{http}" in s or "{server}" in s or "{port}" in s:
        s = s.replace("{http}", f"http://{server_ip}:{http_port}")
        s = s.replace("{server}", str(server_ip))
        s = s.replace("{port}", str(http_port))
    return s


def clean_cmdline(cmdline: str, strip_initrd: bool = True) -> str:
    s = re.sub(r"[\r\n\t]+", " ", cmdline or "")
    s = "".join(ch for ch in s if ch >= " " or ch == "\t")
    if strip_initrd:
        s = re.sub(r"(?:^|\s)initrd=\S*", " ", s)
    s = re.sub(r"\s+", " ", s).strip()
    return s


# ---------------------------------------------------------------------------
# Entries
# ---------------------------------------------------------------------------

def effective_entries(cfg: dict) -> list[dict]:
    entries = []
    for e in cfg.get("entries", []):
        if not isinstance(e, dict) or not e.get("enabled", True):
            continue
        t = e.get("type")
        if t == "linux" and e.get("kernel"):
            entries.append(e)
        elif t == "iso" and e.get("iso"):
            entries.append(e)
        elif t == "local":
            entries.append(e)
        elif t == "iscsi":
            entries.append(e)
        elif t == "wimboot" and e.get("wim"):
            entries.append(e)
        elif t == "rtos":
            entries.append(e)
    if not any(e["type"] == "local" for e in entries):
        entries.append({
            "id": "_auto_local", "title": "Локальный диск", "type": "local",
            "enabled": True, "_virtual": True,
        })
    if not entries:
        entries.append({
            "id": "_auto_local", "title": "Локальный диск", "type": "local",
            "enabled": True, "_virtual": True,
        })
    return entries


def default_index(cfg: dict, entries: list[dict]) -> int:
    wanted = cfg.get("default_entry") or ""
    for i, e in enumerate(entries):
        if e.get("id") == wanted:
            return i
    return 0


def _timeout(cfg: dict) -> int:
    try:
        t = int(cfg.get("menu_timeout", 15))
    except (TypeError, ValueError):
        t = 15
    return max(0, min(t, 600))


# ---------------------------------------------------------------------------
# iPXE
# ---------------------------------------------------------------------------

def _norm_mac(mac: str) -> str:
    h = re.sub(r"[^0-9a-f]", "", (mac or "").lower())
    if len(h) != 12:
        return ""
    return ":".join(h[i:i + 2] for i in range(0, 12, 2))


def generate_ipxe(cfg: dict, server_ip: str, http_port: int, host_mac: str = "") -> str:
    entries = effective_entries(cfg)
    default_idx = default_index(cfg, entries)
    timeout = _timeout(cfg)
    base = f"http://{server_ip}:{http_port}"
    auto_idx = None
    hm = _norm_mac(host_mac)
    profiles = cfg.get("host_profiles") or {}
    if hm and hm in profiles:
        want = profiles.get(hm)
        for i, e in enumerate(entries):
            if e.get("id") == want:
                auto_idx = i
                break
    lines = [
        "#!ipxe",
        "# PXE Studio - generated automatically, do not edit",
        "",
        ":start",
    ]
    if auto_idx is not None:
        lines.append(f"# Host profile for {hm}: auto-boot without menu")
        lines.append(f"goto boot{auto_idx}")
        lines.append("")
    else:
        lines.append("menu PXE Studio")
        for i, e in enumerate(entries):
            lines.append(f"item boot{i} {menu_title(e.get('title', ''))}")
        choose = f"choose --default boot{default_idx}"
        if timeout > 0:
            choose += f" --timeout {timeout * 1000}"
        choose += " target || goto start"
        lines.append(choose)
        lines.append("goto ${target}")
        lines.append("")
    for i, e in enumerate(entries):
        lines.append(f":boot{i}")
        t = e["type"]
        if t == "linux":
            kernel = e["kernel"]
            initrd = (e.get("initrd") or "").strip()
            cmd = render_cmdline(e.get("cmdline", ""), server_ip, http_port)
            parts = [f"kernel {base}/files/{quote(kernel)}?mac=${{net0/mac}}"]
            if initrd:
                parts.append(f"initrd={initrd}")
            if cmd:
                parts.append(cmd)
            lines.append(" ".join(parts))
            if initrd:
                lines.append(f"initrd {base}/files/{quote(initrd)}?mac=${{net0/mac}}")
            lines.append("boot || goto start")
        elif t == "iso":
            iso = e["iso"]
            lines.append(f"echo Loading ISO {menu_title(e.get('title', ''))}")
            lines.append(f"sanboot {base}/files/{quote(iso)} || goto start")
        elif t == "wimboot":
            wim = e.get("wim") or "boot.wim"
            bcd = e.get("bcd") or "BCD"
            sdi = e.get("sdi") or "boot.sdi"
            bm = (e.get("bootmgr") or "").strip()
            target = "iqn.2026-12.pxe-studio:${net0/mac}"
            lines.append("echo Loading Windows PE/Setup via wimboot + TempOS network SSD")
            secret = str(cfg.get("iscsi_chap_secret") or "")
            if secret:
                user = str(cfg.get("iscsi_chap_user") or "tempos").replace(" ", "")
                lines.append(f"set username {user}")
                lines.append(f"set password {secret}")
            lines.append(f"sanhook --drive 0x80 iscsi:{server_ip}::::{target}")
            lines.append(f"kernel {base}/files/wimboot")
            lines.append(f"initrd --name boot.wim {base}/files/{quote(wim)}")
            lines.append(f"initrd --name BCD {base}/files/{quote(bcd)}")
            lines.append(f"initrd --name boot.sdi {base}/files/{quote(sdi)}")
            if bm:
                lines.append(f"initrd --name bootmgr {base}/files/{quote(bm)}")
            lines.append("boot || goto start")
        elif t == "rtos":
            lines.append("echo Loading PXE Studio RTOS demo (FreeRTOS)")
            # NOTE: iseq returns -ERANGE when the values differ; without an
            # explicit handler that error aborts the whole iPXE script.  The
            # "|| goto ..._bios" branch is what keeps BIOS clients booting.
            lines.append(f"iseq ${{platform}} efi || goto boot{i}_bios")
            lines.append(f"chain {base}/files/rtos-demo.efi || goto start")
            lines.append(f":boot{i}_bios")
            lines.append(f"kernel {base}/files/rtos-x86.elf")
            lines.append("boot || goto start")
        elif t == "iscsi":
            if e.get("cloud"):
                lines.append("echo Loading OS from TempOS CLOUD SSD (auto-wipe after 1 hour)")
                target = "iqn.2026-12.pxe-studio:cloud:${net0/mac}"
            else:
                lines.append("echo Loading OS from TempOS network SSD")
                target = "iqn.2026-12.pxe-studio:${net0/mac}"
            secret = str(cfg.get("iscsi_chap_secret") or "")
            if secret:
                user = str(cfg.get("iscsi_chap_user") or "tempos").replace(" ", "")
                lines.append(f"set username {user}")
                lines.append(f"set password {secret}")
            lines.append(
                f"sanboot --no-describe --drive 0x80 iscsi:{server_ip}::::{target} || goto start"
            )
        else:
            lines.append("sanboot --no-describe --drive 0x80 || exit")
        lines.append("")
    return "\n".join(lines).rstrip() + "\n"


# ---------------------------------------------------------------------------
# PXELINUX
# ---------------------------------------------------------------------------

def generate_pxelinux(cfg: dict, server_ip: str = "", http_port: int = 0) -> str:
    entries = [e for e in effective_entries(cfg) if e.get("type") not in ("iscsi", "wimboot", "rtos")]
    if not entries:
        entries = [{"id": "_auto_local", "title": "Локальный диск", "type": "local", "enabled": True}]
    default_idx = default_index(cfg, entries)
    timeout = _timeout(cfg)
    lines = [
        "DEFAULT menu.c32",
        "PROMPT 0",
        f"TIMEOUT {timeout * 10}",
        "MENU TITLE PXE Studio",
        "",
    ]
    for i, e in enumerate(entries):
        lines.append(f"LABEL boot{i}")
        lines.append(f"  MENU LABEL {menu_title(e.get('title', ''))}")
        if i == default_idx:
            lines.append("  MENU DEFAULT")
        t = e["type"]
        if t == "linux":
            lines.append(f"  KERNEL {e['kernel']}")
            initrd = (e.get("initrd") or "").strip()
            if initrd:
                lines.append(f"  INITRD {initrd}")
            cmd = render_cmdline(e.get("cmdline", ""), server_ip, http_port)
            if cmd:
                lines.append(f"  APPEND {cmd}")
        elif t == "iso":
            lines.append("  KERNEL memdisk")
            lines.append(f"  INITRD {e['iso']}")
            lines.append("  APPEND iso")
        else:
            lines.append("  LOCALBOOT 0")
        lines.append("")
    return "\n".join(lines).rstrip() + "\n"


# ---------------------------------------------------------------------------
# GRUB 2 (i386-pc PXE)
# ---------------------------------------------------------------------------

def generate_grub2(cfg: dict, server_ip: str = "", http_port: int = 0, uefi: bool = False) -> str:
    entries = [e for e in effective_entries(cfg) if e.get("type") not in ("iscsi", "wimboot")]
    if not entries:
        entries = [{"id": "_auto_local", "title": "Локальный диск", "type": "local", "enabled": True}]
    default_idx = default_index(cfg, entries)
    timeout = _timeout(cfg)
    kind = "GRUB 2 (UEFI x86_64)" if uefi else "GRUB 2 (BIOS PXE)"
    lines = [
        f"# PXE Studio - {kind}, generated automatically",
        f'set default="{default_idx}"',
        f"set timeout={timeout if timeout > 0 else -1}",
        "set timeout_style=menu",
        "",
        "insmod net",
        "insmod tftp",
    ]
    if uefi:
        lines += ["insmod efinet", "insmod http", "insmod efi_gop", "insmod efi_uga", "insmod all_video"]
    else:
        lines += ["insmod biosdisk", "insmod multiboot"]
    lines += [
        "insmod linux",
        "insmod chain",
        "insmod part_msdos",
        "insmod part_gpt",
        "insmod ext2",
        "insmod fat",
        "",
    ]
    dev = f"(http,{server_ip}:{http_port})/files" if uefi else "(pxe)"
    for e in entries:
        title = menu_title(e.get("title", "")).replace('"', "'")
        t = e["type"]
        lines.append(f'menuentry "{title}" {{')
        if t == "linux":
            kernel = e["kernel"]
            initrd = (e.get("initrd") or "").strip()
            cmd = render_cmdline(e.get("cmdline", ""), server_ip, http_port)
            # GRUB treats an unescaped semicolon as a command separator, while
            # iPXE/PXELINUX only treat a standalone ";" token as one.  Escape
            # semicolons here so values such as cloud-init's
            # "ds=nocloud-net;s=http://..." reach the kernel intact.
            cmd = cmd.replace(";", "\\;")
            parts = [f"linux {dev}/{kernel}"]
            if initrd:
                parts.append(f"initrd={initrd}")
            if cmd:
                parts.append(cmd)
            lines.append("    " + " ".join(parts))
            if initrd:
                lines.append(f"    initrd {dev}/{initrd}")
        elif t == "iso":
            if uefi:
                lines.append("    echo ISO memdisk is not supported in UEFI GRUB; use iPXE firmware")
                lines.append("    sleep 3")
            else:
                lines.append("    linux (pxe)/memdisk iso")
                lines.append(f"    initrd (pxe)/{e['iso']}")
        elif t == "rtos":
            if uefi:
                lines.append(f"    chainloader (http,{server_ip}:{http_port})/files/rtos-demo.efi")
            else:
                lines.append("    multiboot (pxe)/rtos-x86.elf")
                lines.append("    boot")
        else:
            if uefi:
                lines.append("    search --no-floppy --file --set=root /EFI/Microsoft/Boot/bootmgfw.efi")
                lines.append("    chainloader /EFI/Microsoft/Boot/bootmgfw.efi")
            else:
                lines.append("    set root=(hd0)")
                lines.append("    chainloader +1")
        lines.append("}")
        lines.append("")
    return "\n".join(lines).rstrip() + "\n"


def generate_for(fw: str, cfg: dict, server_ip: str, http_port: int, host_mac: str = "") -> str:
    if fw == "ipxe":
        return generate_ipxe(cfg, server_ip, http_port, host_mac=host_mac)
    if fw == "pxelinux":
        return generate_pxelinux(cfg, server_ip, http_port)
    if fw == "grub2":
        return generate_grub2(cfg, server_ip, http_port)
    raise ValueError(f"unknown firmware: {fw}")


def config_files(cfg: dict, server_ip: str, http_port: int) -> dict[str, str]:
    """All generated config files keyed by their TFTP-root-relative path."""
    return {
        "boot.ipxe": generate_ipxe(cfg, server_ip, http_port),
        "pxelinux.cfg/default": generate_pxelinux(cfg, server_ip, http_port),
        "grub/grub.cfg": generate_grub2(cfg, server_ip, http_port),
        "grub/grub-uefi.cfg": generate_grub2(cfg, server_ip, http_port, uefi=True),
    }
