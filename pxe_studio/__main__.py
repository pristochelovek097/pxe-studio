"""Entry point: python3 -m pxe_studio."""

from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path

from . import __version__
from .app import App, MODES
from .bootmenu import FIRMWARES
from .web import make_server

ROOT = Path(__file__).resolve().parent.parent


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="pxe-studio",
        description="PXE Studio — PXE-сервер для Legacy BIOS с веб-интерфейсом (iPXE / PXELINUX / GRUB 2)",
    )
    parser.add_argument("--data-dir", default=str(ROOT / "data"), help="каталог данных (по умолчанию ./data)")
    parser.add_argument("--host", default="0.0.0.0", help="адрес веб-сервера (по умолчанию 0.0.0.0)")
    parser.add_argument("--http-port", type=int, default=8081, help="порт веб-интерфейса и HTTP-раздачи файлов (8081)")
    parser.add_argument("--tftp-port", type=int, default=69, help="UDP-порт TFTP (69)")
    parser.add_argument("--interface", default="", help="сетевой интерфейс (переопределяет настройку из UI)")
    parser.add_argument("--mode", choices=MODES, default="", help="режим DHCP (переопределяет настройку из UI)")
    parser.add_argument("--version", action="version", version=f"PXE Studio {__version__}")
    args = parser.parse_args(argv)

    data_dir = Path(args.data_dir).expanduser().resolve()
    data_dir.mkdir(parents=True, exist_ok=True)

    # Pre-load config so CLI overrides are applied before services start.
    app = App(data_dir, http_port=args.http_port, tftp_port=args.tftp_port)
    changed = False
    if args.interface and app.config.get("interface") != args.interface:
        app.config["interface"] = args.interface
        changed = True
    if args.mode and app.config.get("mode") != args.mode:
        app.config["mode"] = args.mode
        changed = True
    if changed:
        app.save_config()
        app.regenerate(bump=False)

    try:
        server = make_server(app, args.host, args.http_port)
    except OSError as e:
        print(f"Не удалось занять HTTP-порт {args.http_port}: {e}", file=sys.stderr)
        print("Возможно, программа уже запущена или порт занят. Укажите другой: --http-port 8081", file=sys.stderr)
        return 1

    app.start_services()
    snap = app.snapshot()
    status = snap["status"]
    ui_host = "127.0.0.1" if args.host in ("0.0.0.0", "::") else args.host
    print("")
    print(f"  PXE Studio {__version__} — Legacy BIOS PXE-сервер")
    print(f"  Веб-интерфейс:  http://{ui_host}:{args.http_port}/")
    if status["server_ip"]:
        iface = status["interface"]
        print(f"  Интерфейс:      {iface['name']} ({status['server_ip']})")
        print(f"  HTTP для iPXE:  http://{status['server_ip']}:{args.http_port}/files/")
        print(f"  Активная прошивка: {FIRMWARES[snap['config']['firmware']]['name']}")
        fw_ok = next(f["installed"] for f in snap["firmware"]["items"] if f["id"] == snap["config"]["firmware"])
        if not fw_ok:
            print("  ! Прошивка ещё не установлена — откройте раздел «Прошивка» в веб-интерфейсе.")
    else:
        print("  ! Сетевой интерфейс с IPv4 не найден — выберите интерфейс в настройках.")
    for w in status["warnings"]:
        print(f"  ! {w['text']}")
    print("  Ctrl+C — остановить сервер")
    print("")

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


if __name__ == "__main__":
    raise SystemExit(main())
