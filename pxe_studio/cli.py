"""Terminal interface for PXE Studio (usable without the web UI).

Designed for the portable ``pxe-studio-cli`` build: a single static binary
that embeds Python, the web assets and bootloader vendor files.  Every
command works against a plain data directory, so the same data can later be
opened in the web UI or moved to another machine.

Run as ``python3 -m pxe_studio.cli --help`` from a source checkout.
"""

from __future__ import annotations

import argparse
import contextlib
import io
import json
import os
import re
import shutil
import signal
import sys
from pathlib import Path

from . import __version__, firmware, netutil
from .app import App, MODES, fmt_size, sanitize_filename
from .bootmenu import FIRMWARES, FIRMWARE_ORDER
from .web import make_server

DEFAULT_HTTP_PORT = 8081
DEFAULT_TFTP_PORT = 69
ENTRY_TYPES = ("linux", "iso", "local", "iscsi", "wimboot", "rtos")
TYPE_LABELS = {
    "linux": "Linux-ядро",
    "iso": "ISO-образ",
    "local": "Локальный диск",
    "iscsi": "TempOS SSD",
    "wimboot": "Windows wimboot",
    "rtos": "FreeRTOS",
}
MODE_LABELS = {"proxy": "proxyDHCP", "full": "полный DHCP", "discovery": "только обнаружение"}


# ---------------------------------------------------------------------------
# helpers
# ---------------------------------------------------------------------------

def default_data_dir() -> Path:
    env = os.environ.get("PXE_STUDIO_DATA", "").strip()
    if env:
        return Path(env).expanduser().resolve()
    return (Path.home() / ".local" / "share" / "pxe-studio").resolve()


def _data_dir(args) -> Path:
    raw = getattr(args, "data_dir", None)
    return Path(raw).expanduser().resolve() if raw else default_data_dir()


def _quiet_app(data_dir: Path, *, http_port: int = DEFAULT_HTTP_PORT,
               tftp_port: int = DEFAULT_TFTP_PORT, background: bool = False) -> App:
    """Create App without flooding the terminal with startup log lines."""
    with contextlib.redirect_stdout(io.StringIO()):
        app = App(data_dir, http_port=http_port, tftp_port=tftp_port, background=background)
    app._quiet_log = True  # type: ignore[attr-defined]
    return app


def _fail(message: str) -> int:
    print(f"Ошибка: {message}", file=sys.stderr)
    return 1


def _parse_pool(text: str) -> tuple[str, str]:
    raw = (text or "").strip()
    m = re.match(r"^([0-9.]+)\s*[-–]\s*([0-9.]+)$", raw)
    if not m:
        raise ValueError("Пул задаётся как НАЧАЛО-КОНЕЦ, например 192.168.100.100-192.168.100.200")
    start, end = m.group(1), m.group(2)
    if "." not in end and "." in start:
        end = start.rsplit(".", 1)[0] + "." + end
    import ipaddress
    a, b = ipaddress.IPv4Address(start), ipaddress.IPv4Address(end)
    if a > b:
        raise ValueError("Начало пула больше конца пула")
    return str(a), str(b)


def _resolve_entry(app: App, ref: str) -> dict:
    entries = app.config.get("entries", [])
    for e in entries:
        if e.get("id") == ref:
            return e
    matches = [e for e in entries if str(e.get("id", "")).startswith(ref)]
    if len(matches) == 1:
        return matches[0]
    if not matches:
        raise ValueError(f"Запись не найдена: {ref}")
    raise ValueError(f"Неоднозначный id «{ref}»: подходят {', '.join(e['id'] for e in matches)}")


def _entry_detail(e: dict) -> str:
    t = e.get("type")
    if t == "linux":
        s = e.get("kernel", "")
        if e.get("initrd"):
            s += " + " + e["initrd"]
        if e.get("cmdline"):
            s += f"  [{e['cmdline'][:60]}]"
        return s
    if t == "iso":
        return e.get("iso", "")
    if t == "iscsi":
        return "облачный (сброс по TTL)" if e.get("cloud") else "обычный"
    if t == "wimboot":
        return f"{e.get('wim', '')} + {e.get('bcd', '')} + {e.get('sdi', '')}"
    return ""


def _install_firmware_if_needed(app: App, fw_id: str | None = None) -> str:
    fw_id = fw_id or app.config["firmware"]
    state = {f["id"]: f for f in firmware.firmware_state(app)}
    info = state.get(fw_id)
    if info is None:
        raise ValueError(f"Неизвестная прошивка: {fw_id}")
    if info["installed"] and not info["memdisk_missing"]:
        return f"{info['name']} уже установлена"
    return firmware.install_firmware(app, fw_id)


def _sudo_reexec_if_needed(argv: list[str], data_dir: Path) -> None:
    if os.name != "posix" or os.geteuid() == 0 or os.environ.get("PXE_STUDIO_NO_SUDO") == "1":
        return
    tool = shutil.which("sudo") or shutil.which("doas")
    if not tool:
        print("Нужны права root для DHCP (67/4011) и TFTP (69). Запустите serve через sudo.", file=sys.stderr)
        raise SystemExit(1)
    pkg_parent = str(Path(__file__).resolve().parent.parent)
    bootstrap = (
        "import sys; sys.path.insert(0, sys.argv.pop(1)); "
        "from pxe_studio.cli import main; raise SystemExit(main(sys.argv[1:]))"
    )
    env_args = [f"PXE_STUDIO_DATA={data_dir}", f"PXE_STUDIO_SUDO=1"]
    cmd = [tool, "--", "env", *env_args, sys.executable, "-c", bootstrap, pkg_parent, *argv]
    print("Для DHCP/TFTP нужны права root — перезапуск через sudo…", flush=True)
    os.execvp(tool, cmd)


def _pool_overrides(args) -> dict:
    pool: dict = {}
    if getattr(args, "pool", None):
        pool["start"], pool["end"] = _parse_pool(args.pool)
    if getattr(args, "pool_start", None):
        pool["start"] = args.pool_start
    if getattr(args, "pool_end", None):
        pool["end"] = args.pool_end
    for key in ("netmask", "gateway", "dns"):
        val = getattr(args, key, None)
        if val:
            pool[key] = val
    if getattr(args, "lease", None):
        pool["lease_time"] = args.lease
    return pool


def _settings_from_args(args) -> dict:
    data: dict = {}
    if getattr(args, "interface", None):
        data["interface"] = args.interface
    if getattr(args, "ip", None):
        data["iface_ip"] = args.ip
    if getattr(args, "mode", None):
        data["mode"] = args.mode
    if getattr(args, "timeout", None) is not None:
        data["menu_timeout"] = args.timeout
    if getattr(args, "platform", None):
        data["platform"] = args.platform
    pool = _pool_overrides(args)
    if pool:
        data["pool"] = pool
    return data


def _print_iface(iface: dict) -> str:
    if not iface:
        return "не найден"
    addr = f"{iface['ip']}/{iface['prefix']}" if iface.get("ip") else "без IPv4"
    return f"{iface['name']} ({addr})"


# ---------------------------------------------------------------------------
# commands: interfaces / init / status
# ---------------------------------------------------------------------------

def cmd_interfaces(args) -> int:
    ifaces = netutil.list_interfaces()
    if not ifaces:
        print("Сетевые интерфейсы не найдены.")
        return 1
    print(f"{'№':<3} {'Интерфейс':<16} {'IPv4':<20} {'MAC':<18} Состояние")
    for i, it in enumerate(ifaces, 1):
        ip = f"{it['ip']}/{it['prefix']}" if it.get("ip") else "—"
        flags = []
        if it.get("is_up"):
            flags.append("up")
        else:
            flags.append("down")
        if it.get("is_default"):
            flags.append("шлюз в интернет")
        if it.get("is_wireless"):
            flags.append("Wi-Fi")
        print(f"{i:<3} {it['name']:<16} {ip:<20} {it.get('mac') or '—':<18} {', '.join(flags)}")
    return 0


def _interactive_init(app: App) -> dict:
    ifaces = netutil.list_interfaces()
    if not ifaces:
        raise ValueError("Сетевые интерфейсы не найдены")
    print("Доступные интерфейсы:")
    for i, it in enumerate(ifaces, 1):
        print(f"  {i}) {it['name']:<14} {it['ip'] + '/' + str(it['prefix']) if it.get('ip') else 'без IPv4':<18} "
              f"{it.get('mac', '')}{'  [Wi-Fi]' if it.get('is_wireless') else ''}"
              f"{'  [интернет]' if it.get('is_default') else ''}")
    raw = input("Выберите интерфейс для PXE [1]: ").strip() or "1"
    try:
        idx = int(raw)
    except ValueError:
        idx = next((i for i, it in enumerate(ifaces, 1) if it["name"] == raw), 0)
    if not 1 <= idx <= len(ifaces):
        raise ValueError("Некорректный выбор интерфейса")
    iface = ifaces[idx - 1]
    data: dict = {"interface": iface["name"]}

    has_ip = bool(iface.get("ip"))
    if not has_ip:
        cidr = input("У интерфейса нет IPv4. Назначить статический адрес [192.168.100.1/24]: ").strip() or "192.168.100.1/24"
        data["iface_ip"] = cidr

    print("Режим DHCP:")
    print("  1) proxyDHCP — рядом есть роутер со своим DHCP (рекомендуется)")
    print("  2) полный DHCP — сервер сам раздаёт адреса в изолированной сети")
    print("  3) только обнаружение — без выдачи адресов")
    mode_raw = input("Выберите режим [1]: ").strip() or "1"
    mode = {"1": "proxy", "2": "full", "3": "discovery"}.get(mode_raw, mode_raw)
    if mode not in MODES:
        raise ValueError("Некорректный режим DHCP")
    data["mode"] = mode

    if mode == "full":
        if has_ip:
            start, end = iface.get("pool_start"), iface.get("pool_end")
        else:
            import ipaddress
            net = ipaddress.IPv4Interface(data.get("iface_ip") or "192.168.100.1/24").network
            start, end = str(net.network_address + 100), str(net.network_address + 200)
        pool = input(f"Пул адресов [{start}-{end}]: ").strip()
        if pool:
            data["pool"] = dict(zip(("start", "end"), _parse_pool(pool)))
        else:
            data["pool"] = {"start": start, "end": end, "netmask": "255.255.255.0"}
    return data


def cmd_init(args) -> int:
    data_dir = _data_dir(args)
    data_dir.mkdir(parents=True, exist_ok=True)
    interactive = args.interactive or (
        not any([args.interface, args.mode, args.ip, args.pool, args.pool_start,
                 args.pool_end, args.firmware, args.timeout, args.platform])
        and sys.stdin.isatty()
    )
    try:
        app = _quiet_app(data_dir)
    except Exception as e:  # noqa: BLE001
        return _fail(str(e))
    try:
        settings = _settings_from_args(args)
        if interactive:
            settings.update(_interactive_init(app))
        # An interface switch without --ip must not reuse the previous address.
        if "interface" in settings and "iface_ip" not in settings and not interactive:
            iface = netutil.pick_interface(settings["interface"])
            if iface is None:
                raise ValueError(f"Интерфейс не найден: {settings['interface']}")
            if not iface.get("ip"):
                raise ValueError(
                    f"У интерфейса {iface['name']} нет IPv4-адреса — укажите --ip 192.168.100.1/24"
                )
        if settings:
            app.update_settings(settings, apply_ip=False, restart=False)
        if args.firmware:
            app.set_firmware(args.firmware)
        msg = _install_firmware_if_needed(app)
    except (ValueError, KeyError, OSError) as e:
        return _fail(str(e))
    cfg = app.config
    iface = netutil.pick_interface(cfg.get("interface", ""))
    planned = netutil.parse_cidr(cfg.get("iface_ip") or "")
    ip = str(planned.ip) if planned else (iface["ip"] if iface and iface.get("ip") else "")
    print(f"Данные:      {data_dir}")
    print(f"Интерфейс:   {_print_iface(iface)}")
    if cfg.get("iface_ip") and iface and not iface.get("ip"):
        print(f"Статический IP {cfg['iface_ip']} будет назначен при запуске serve (нужен root).")
    print(f"Режим DHCP:  {MODE_LABELS[cfg['mode']]}")
    if cfg["mode"] == "full":
        p = cfg["pool"]
        print(f"Пул:         {p.get('start')} – {p.get('end')}, маска {p.get('netmask')}, шлюз {p.get('gateway') or '—'}, DNS {p.get('dns') or '—'}")
    print(f"Прошивка:    {msg}")
    print(f"Сервер:      http://{ip or '0.0.0.0'}:{app.http_port}/ (веб-интерфейс после serve)")
    print("\nДальше: pxe-studio-cli serve   (или serve --interface … для разовой смены настроек)")
    return 0


def cmd_status(args) -> int:
    data_dir = _data_dir(args)
    if not data_dir.is_dir():
        return _fail(f"Каталог данных не найден: {data_dir}. Сначала выполните init.")
    app = _quiet_app(data_dir)
    cfg = app.config
    iface = netutil.pick_interface(cfg.get("interface", ""))
    server_ip = iface["ip"] if iface and iface.get("ip") else app._static_ip(cfg, iface)
    fw_items = firmware.firmware_state(app)
    entries = cfg.get("entries", [])
    info = {
        "version": __version__,
        "data_dir": str(data_dir),
        "interface": iface,
        "server_ip": server_ip,
        "mode": cfg["mode"],
        "pool": cfg.get("pool", {}),
        "firmware": cfg["firmware"],
        "firmware_installed": next((f["installed"] for f in fw_items if f["id"] == cfg["firmware"]), False),
        "menu_timeout": cfg.get("menu_timeout"),
        "default_entry": cfg.get("default_entry"),
        "platform": cfg.get("platform", "both"),
        "http_url": f"http://{server_ip}:{app.http_port}/" if server_ip else "",
        "entries": [dict(e, detail=_entry_detail(e)) for e in entries],
        "files": app.list_files(),
    }
    if args.json:
        print(json.dumps(info, ensure_ascii=False, indent=2))
        return 0
    print(f"PXE Studio {info['version']} — CLI")
    print(f"Данные:      {data_dir}")
    print(f"Интерфейс:   {_print_iface(iface)}")
    print(f"Сервер:      {server_ip or '—'}  (HTTP {app.http_port}, TFTP {app.tftp_port})")
    print(f"Режим DHCP:  {MODE_LABELS[cfg['mode']]}")
    if cfg["mode"] == "full":
        p = cfg.get("pool", {})
        print(f"Пул:         {p.get('start') or '?'} – {p.get('end') or '?'}, маска {p.get('netmask')}, шлюз {p.get('gateway') or '—'}")
    print(f"Прошивка:    {FIRMWARES[cfg['firmware']]['name']}"
          f" ({'установлена' if info['firmware_installed'] else 'не установлена — выполните firmware install'})")
    print(f"Платформа:   {cfg.get('platform', 'both')}, таймаут меню {cfg.get('menu_timeout')} с")
    print(f"Файлов:      {len(info['files'])}")
    print("Записи:")
    for e in entries:
        mark = "*" if e.get("id") == cfg.get("default_entry") else " "
        off = " (выкл.)" if e.get("enabled") is False else ""
        detail = _entry_detail(e)
        print(f" {mark} {e.get('id'):<10} {e.get('type', ''):<8} {e.get('title', '')}{off}"
              + (f" — {detail}" if detail else ""))
    return 0


# ---------------------------------------------------------------------------
# commands: entries / files / firmware / menu
# ---------------------------------------------------------------------------

def cmd_entries(args) -> int:
    data_dir = _data_dir(args)
    data_dir.mkdir(parents=True, exist_ok=True)
    app = _quiet_app(data_dir)
    try:
        if args.entries_cmd == "list":
            entries = app.config.get("entries", [])
            if not entries:
                print("Записей нет.")
                return 0
            print(f"{'*':<2} {'ID':<10} {'Тип':<8} {'Вкл':<4} Название / параметры")
            for e in entries:
                mark = "*" if e.get("id") == app.config.get("default_entry") else " "
                on = "да" if e.get("enabled", True) else "нет"
                detail = _entry_detail(e)
                print(f"{mark:<2} {e.get('id', ''):<10} {e.get('type', ''):<8} {on:<4} {e.get('title', '')}"
                      + (f" — {detail}" if detail else ""))
            return 0

        if args.entries_cmd == "add":
            etype = args.type or args.kind
            if not etype:
                if args.kernel:
                    etype = "linux"
                elif args.iso:
                    etype = "iso"
                elif args.wim:
                    etype = "wimboot"
                else:
                    return _fail("Укажите --type (linux, iso, local, iscsi, wimboot, rtos)")
            if etype not in ENTRY_TYPES:
                return _fail(f"Неизвестный тип записи: {etype}")
            payload: dict = {"type": etype, "title": args.title or ""}
            if etype == "linux":
                if not args.kernel:
                    return _fail("Для linux нужен --kernel ИМЯ_ФАЙЛА (файл должен быть в TFTP-корне, см. files add)")
                payload.update(kernel=args.kernel, initrd=args.initrd or "", cmdline=args.cmdline or "")
            elif etype == "iso":
                if not args.iso:
                    return _fail("Для iso нужен --iso ИМЯ_ФАЙЛА")
                payload["iso"] = args.iso
            elif etype == "wimboot":
                if not (args.wim and args.bcd and args.sdi):
                    return _fail("Для wimboot нужны --wim, --bcd и --sdi")
                payload.update(wim=args.wim, bcd=args.bcd, sdi=args.sdi, bootmgr=args.bootmgr or "")
            elif etype == "iscsi":
                payload["cloud"] = bool(args.cloud)
            if not payload["title"]:
                payload["title"] = (args.kernel or args.iso or args.wim or TYPE_LABELS[etype])
            existing = {f["name"] for f in app.list_files()}
            for field in ("kernel", "initrd", "iso", "wim", "bcd", "sdi", "bootmgr"):
                name = payload.get(field)
                if name and name not in existing:
                    print(f"Предупреждение: файла «{name}» пока нет в TFTP-корне — добавьте его: files add {name}", file=sys.stderr)
            entry = app.create_entry(payload)
            print(f"Добавлена запись {entry['id']}: «{entry['title']}» ({entry['type']})")
            return 0

        if args.entries_cmd in ("remove", "rm", "delete"):
            entry = _resolve_entry(app, args.id)
            app.delete_entry(entry["id"])
            print(f"Удалена запись {entry['id']}: «{entry.get('title', '')}»")
            return 0

        if args.entries_cmd == "default":
            entry = _resolve_entry(app, args.id)
            app.set_default_entry(entry["id"])
            print(f"Запись по умолчанию: {entry['id']} — «{entry.get('title', '')}»")
            return 0

        if args.entries_cmd in ("enable", "disable"):
            entry = _resolve_entry(app, args.id)
            app.update_entry(entry["id"], {"enabled": args.entries_cmd == "enable"})
            print(f"Запись {entry['id']} {'включена' if args.entries_cmd == 'enable' else 'выключена'}")
            return 0

        if args.entries_cmd == "rename":
            entry = _resolve_entry(app, args.id)
            app.update_entry(entry["id"], {"title": args.title})
            print(f"Запись {entry['id']} переименована: «{args.title}»")
            return 0
    except (ValueError, KeyError, OSError) as e:
        return _fail(str(e))
    return 1


def cmd_files(args) -> int:
    data_dir = _data_dir(args)
    data_dir.mkdir(parents=True, exist_ok=True)
    app = _quiet_app(data_dir)
    try:
        if args.files_cmd == "list":
            files = app.list_files()
            if not files:
                print("Файлов нет.")
                return 0
            print(f"{'Имя':<36} {'Размер':>10}  {'Категория':<9} Используется в")
            for f in files:
                used = ", ".join(f.get("used_by") or []) or "—"
                print(f"{f['name']:<36} {f['size_text']:>10}  {f['category']:<9} {used}")
            return 0

        if args.files_cmd == "add":
            if args.name and len(args.paths) != 1:
                return _fail("--name можно использовать только для одного файла")
            for raw_path in args.paths:
                path = Path(raw_path).expanduser()
                if not path.is_file():
                    print(f"Пропущен (не файл): {raw_path}", file=sys.stderr)
                    continue
                name = args.name or sanitize_filename(path.name)
                if args.name and sanitize_filename(args.name) != args.name:
                    name = sanitize_filename(args.name)
                size = path.stat().st_size
                with open(path, "rb") as fh:
                    res = app.upload_stream(fh, size, name, overwrite=args.overwrite)
                print(f"Загружен: {res['name']} ({fmt_size(res['size'])})"
                      + (f"  [исходное имя: {res['original']}]" if res["renamed"] else ""))
            return 0

        if args.files_cmd in ("remove", "rm", "delete"):
            for name in args.names:
                app.delete_file(name)
                print(f"Удалён: {name}")
            return 0
    except (ValueError, FileNotFoundError, OSError) as e:
        return _fail(str(e))
    return 1


def cmd_firmware(args) -> int:
    data_dir = _data_dir(args)
    data_dir.mkdir(parents=True, exist_ok=True)
    app = _quiet_app(data_dir)
    try:
        if args.fw_cmd == "list":
            for item in firmware.firmware_state(app):
                state = "установлена" if item["installed"] else "не установлена"
                active = " * активная" if item["active"] else ""
                bundle = " + комплект" if item["has_bundle"] else ""
                print(f"{item['id']:<9} {item['name']:<9} {state:<14}{active}{bundle}")
                if not item["installed"] and item["missing"]:
                    print(f"          не хватает: {', '.join(item['missing'])}")
            return 0

        if args.fw_cmd == "install":
            targets = args.ids or [app.config["firmware"]]
            if "all" in targets:
                targets = list(FIRMWARE_ORDER)
            for fw_id in targets:
                if fw_id not in FIRMWARES:
                    return _fail(f"Неизвестная прошивка: {fw_id} (доступны: {', '.join(FIRMWARE_ORDER)}, all)")
                msg = _install_firmware_if_needed(app, fw_id)
                print(f"{FIRMWARES[fw_id]['name']}: {msg}")
            return 0

        if args.fw_cmd == "select":
            if args.id not in FIRMWARES:
                return _fail(f"Неизвестная прошивка: {args.id} (доступны: {', '.join(FIRMWARE_ORDER)})")
            app.set_firmware(args.id)
            print(f"Активная прошивка: {FIRMWARES[args.id]['name']}")
            return 0
    except (ValueError, OSError, RuntimeError) as e:
        return _fail(str(e))
    return 1


def cmd_menu(args) -> int:
    data_dir = _data_dir(args)
    app = _quiet_app(data_dir)
    try:
        fw_id = args.firmware or app.config["firmware"]
        print(app.preview(fw_id, args.mac or ""), end="" if args.firmware else "\n")
    except (ValueError, KeyError) as e:
        return _fail(str(e))
    return 0


# ---------------------------------------------------------------------------
# command: serve
# ---------------------------------------------------------------------------

def cmd_serve(args, argv: list[str]) -> int:
    data_dir = _data_dir(args)
    _sudo_reexec_if_needed(argv, data_dir)
    data_dir.mkdir(parents=True, exist_ok=True)
    try:
        app = _quiet_app(data_dir, http_port=args.http_port, tftp_port=args.tftp_port)
        settings = _settings_from_args(args)
        if args.firmware:
            if args.firmware not in FIRMWARES:
                raise ValueError(f"Неизвестная прошивка: {args.firmware}")
            app.set_firmware(args.firmware)
        if settings:
            app.update_settings(settings, apply_ip=True, restart=False)
        install_msg = _install_firmware_if_needed(app)
    except (ValueError, KeyError, OSError, RuntimeError) as e:
        return _fail(str(e))

    try:
        server = make_server(app, args.host, args.http_port)
    except OSError as e:
        return _fail(f"Не удалось занять HTTP-порт {args.http_port}: {e}. Укажите другой: --http-port 8081")

    app._quiet_log = False  # type: ignore[attr-defined]
    app.start_background()
    app.start_services()
    cfg = app.config
    iface = netutil.pick_interface(cfg.get("interface", ""))
    server_ip = app.server_ip()
    ui_host = "127.0.0.1" if args.host in ("0.0.0.0", "::") else args.host
    print("")
    print(f"  PXE Studio {__version__} (CLI) — PXE-сервер")
    print(f"  Данные:           {data_dir}")
    print(f"  Прошивка:         {install_msg}")
    print(f"  Веб-интерфейс:    http://{ui_host}:{args.http_port}/")
    if server_ip:
        print(f"  Интерфейс:        {_print_iface(iface)}")
        print(f"  HTTP для iPXE:    http://{server_ip}:{args.http_port}/files/")
        print(f"  Режим DHCP:       {MODE_LABELS[cfg['mode']]}")
        print(f"  TFTP:             UDP {args.tftp_port}, DHCP: UDP {', '.join(map(str, app.dhcp_ports)) or '—'}")
        print(f"  Записей в меню:   {len([e for e in cfg.get('entries', []) if e.get('enabled', True)])}")
    else:
        print("  ! Сетевой интерфейс с IPv4 не найден — укажите --interface и при необходимости --ip")
    for msg in (app.iface_ip_error, app.tftp_error, app.dhcp_error):
        if msg:
            print(f"  ! {msg}")
    print("  Ctrl+C — остановить сервер")
    print("")

    def _on_term(signum, frame):  # graceful stop for systemd / kill
        raise KeyboardInterrupt

    try:
        signal.signal(signal.SIGTERM, _on_term)
    except (ValueError, OSError):
        pass
    try:
        server.serve_forever(poll_interval=0.4)
    except KeyboardInterrupt:
        print("\nОстановка…")
    finally:
        try:
            server.shutdown()  # type: ignore[no-untyped-call]
        except Exception:
            pass
        server.server_close()
        app.stop()
        print("Готово.")
    return 0


# ---------------------------------------------------------------------------
# argument parser
# ---------------------------------------------------------------------------

def _add_data_arg(p: argparse.ArgumentParser) -> None:
    p.add_argument("--data-dir", default=argparse.SUPPRESS,
                   help="каталог данных (по умолчанию ~/.local/share/pxe-studio или $PXE_STUDIO_DATA)")


def _add_settings_args(p: argparse.ArgumentParser, *, include_timeout: bool = True) -> None:
    p.add_argument("--interface", "-i", metavar="IFACE", help="сетевой интерфейс (eth0, enp1s0, …)")
    p.add_argument("--mode", choices=MODES, help="режим DHCP: proxy, full или discovery")
    p.add_argument("--ip", metavar="CIDR", help="статический IPv4 сервера через /маску, например 192.168.100.1/24")
    p.add_argument("--pool", metavar="НАЧАЛО-КОНЕЦ", help="пул адресов, например 192.168.100.100-200")
    p.add_argument("--pool-start", metavar="IP", help="начало пула (альтернатива --pool)")
    p.add_argument("--pool-end", metavar="IP", help="конец пула (альтернатива --pool)")
    p.add_argument("--netmask", metavar="MASK", help="маска подсети (255.255.255.0)")
    p.add_argument("--gateway", metavar="IP", help="шлюз для клиентов")
    p.add_argument("--dns", metavar="IP", help="DNS для клиентов")
    p.add_argument("--lease", type=int, metavar="SEC", help="время аренды DHCP в секундах")
    if include_timeout:
        p.add_argument("--timeout", type=int, metavar="SEC", help="таймаут меню загрузки (0…600)")
    p.add_argument("--platform", choices=("both", "bios", "uefi"), help="платформа загрузки клиентов")
    p.add_argument("--firmware", choices=FIRMWARE_ORDER, help="активная прошивка (iPXE/PXELINUX/GRUB 2)")


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="pxe-studio-cli",
        description="PXE Studio CLI — PXE-сервер (DHCP/TFTP/HTTP + iPXE/PXELINUX/GRUB 2) без веб-интерфейса",
    )
    parser.add_argument("--data-dir", default=None,
                        help="каталог данных (по умолчанию ~/.local/share/pxe-studio или $PXE_STUDIO_DATA)")
    parser.add_argument("--version", action="version", version=f"PXE Studio CLI {__version__}")
    sub = parser.add_subparsers(dest="cmd", metavar="КОМАНДА")

    p = sub.add_parser("init", help="настроить интерфейс, режим DHCP, пул и прошивку")
    _add_data_arg(p)
    _add_settings_args(p)
    p.add_argument("--interactive", "-I", action="store_true", help="задать параметры в диалоге")
    p.set_defaults(func=cmd_init)

    p = sub.add_parser("serve", help="запустить PXE-сервер (нужен root; сам запросит sudo)")
    _add_data_arg(p)
    _add_settings_args(p)
    p.add_argument("--host", default="0.0.0.0", help="адрес привязки HTTP-сервера (0.0.0.0)")
    p.add_argument("--http-port", type=int, default=DEFAULT_HTTP_PORT, help="порт HTTP/TFTP-раздачи (8081)")
    p.add_argument("--tftp-port", type=int, default=DEFAULT_TFTP_PORT, help="UDP-порт TFTP (69)")
    p.set_defaults(func=cmd_serve, needs_argv=True)

    p = sub.add_parser("status", help="показать конфигурацию и записи меню")
    _add_data_arg(p)
    p.add_argument("--json", action="store_true", help="вывести в JSON")
    p.set_defaults(func=cmd_status)

    p = sub.add_parser("interfaces", help="список сетевых интерфейсов")
    _add_data_arg(p)
    p.set_defaults(func=cmd_interfaces)

    p = sub.add_parser("entries", help="загрузочные записи меню")
    _add_data_arg(p)
    es = p.add_subparsers(dest="entries_cmd", metavar="ДЕЙСТВИЕ")
    es.required = True
    e = es.add_parser("list", help="список записей")
    _add_data_arg(e)
    e = es.add_parser("add", help="добавить запись")
    _add_data_arg(e)
    e.add_argument("kind", nargs="?", choices=ENTRY_TYPES, help="тип записи (linux, iso, local, iscsi, wimboot, rtos)")
    e.add_argument("--type", "-t", choices=ENTRY_TYPES, help="тип записи (альтернатива позиционному)")
    e.add_argument("--title", help="название в меню")
    e.add_argument("--kernel", help="имя файла ядра в TFTP-корне (linux)")
    e.add_argument("--initrd", help="имя файла initrd (linux)")
    e.add_argument("--cmdline", help="параметры ядра (можно {http}, {server}, {port})")
    e.add_argument("--iso", help="имя ISO-образа (iso)")
    e.add_argument("--wim", help="boot.wim (wimboot)")
    e.add_argument("--bcd", help="BCD (wimboot)")
    e.add_argument("--sdi", help="boot.sdi (wimboot)")
    e.add_argument("--bootmgr", help="bootmgr (wimboot, необязательно)")
    e.add_argument("--cloud", action="store_true", help="облачный режим для iscsi")
    e = es.add_parser("remove", aliases=["rm", "delete"], help="удалить запись")
    _add_data_arg(e)
    e.add_argument("id", help="id записи (или уникальное начало id)")
    e = es.add_parser("default", help="сделать запись записью по умолчанию")
    _add_data_arg(e)
    e.add_argument("id")
    for action in ("enable", "disable"):
        e = es.add_parser(action, help=f"{action} запись")
        _add_data_arg(e)
        e.add_argument("id")
    e = es.add_parser("rename", help="переименовать запись")
    _add_data_arg(e)
    e.add_argument("id")
    e.add_argument("title")
    p.set_defaults(func=cmd_entries)

    p = sub.add_parser("files", help="файлы в TFTP-корне (ядра, initrd, ISO)")
    _add_data_arg(p)
    fs = p.add_subparsers(dest="files_cmd", metavar="ДЕЙСТВИЕ")
    fs.required = True
    f = fs.add_parser("list", help="список файлов")
    _add_data_arg(f)
    f = fs.add_parser("add", help="скопировать файл(ы) в TFTP-корень")
    _add_data_arg(f)
    f.add_argument("paths", nargs="+", metavar="ФАЙЛ", help="локальный файл для копирования")
    f.add_argument("--name", help="имя в TFTP-корне (для одного файла)")
    f.add_argument("--overwrite", action="store_true", help="перезаписать существующий файл")
    f = fs.add_parser("remove", aliases=["rm", "delete"], help="удалить файл из TFTP-корня")
    _add_data_arg(f)
    f.add_argument("names", nargs="+", metavar="ИМЯ")
    p.set_defaults(func=cmd_files)

    p = sub.add_parser("firmware", help="загрузчики: iPXE, PXELINUX, GRUB 2")
    _add_data_arg(p)
    ws = p.add_subparsers(dest="fw_cmd", metavar="ДЕЙСТВИЕ")
    ws.required = True
    w = ws.add_parser("list", help="список прошивок и их состояние")
    _add_data_arg(w)
    w = ws.add_parser("install", help="установить прошивку (по умолчанию активную, all — все)")
    _add_data_arg(w)
    w.add_argument("ids", nargs="*", metavar="ПРОШИВКА", help="ipxe, pxelinux, grub2 или all")
    w = ws.add_parser("select", help="выбрать активную прошивку")
    _add_data_arg(w)
    w.add_argument("id", choices=FIRMWARE_ORDER)
    p.set_defaults(func=cmd_firmware)

    p = sub.add_parser("menu", help="показать сгенерированное меню загрузки")
    _add_data_arg(p)
    p.add_argument("--firmware", choices=FIRMWARE_ORDER, help="прошивка (по умолчанию активная)")
    p.add_argument("--mac", help="MAC клиента для проверки профиля хоста")
    p.set_defaults(func=cmd_menu)

    return parser


def main(argv: list[str] | None = None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    parser = build_parser()
    args = parser.parse_args(argv)
    if not getattr(args, "cmd", None):
        parser.print_help()
        return 0
    func = args.func
    try:
        if getattr(args, "needs_argv", False):
            return func(args, argv)
        return func(args)
    except KeyboardInterrupt:
        print("\nПрервано.")
        return 130


if __name__ == "__main__":
    raise SystemExit(main())
