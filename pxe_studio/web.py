"""HTTP server: web UI, REST API, SSE state stream and boot file serving."""

from __future__ import annotations

import json
import os
import time
import traceback
import urllib.parse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from . import firmware, rtos, sandbox, tempos
from .app import App, fmt_size
from .bootmenu import FIRMWARES

WEB_DIR = Path(__file__).resolve().parent / "web"
MIME = {
    ".html": "text/html; charset=utf-8",
    ".js": "application/javascript; charset=utf-8",
    ".css": "text/css; charset=utf-8",
    ".svg": "image/svg+xml",
    ".png": "image/png",
    ".ico": "image/x-icon",
    ".json": "application/json; charset=utf-8",
}
PREVIEW_NAMES = {
    "ipxe": "boot.ipxe",
    "pxelinux": "pxelinux.cfg/default",
    "grub2": "grub/grub.cfg",
}
MAX_JSON = 1024 * 1024


class ApiError(Exception):
    def __init__(self, status: int, message: str):
        super().__init__(message)
        self.status = status
        self.message = message


class PXEServer(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = True
    request_queue_size = 64


class Handler(BaseHTTPRequestHandler):
    app: App = None  # type: ignore[assignment]
    protocol_version = "HTTP/1.1"
    server_version = "PXEStudio/1.0"

    def log_message(self, fmt, *args):  # noqa: A003 - silence default access log
        pass

    # ------------------------------------------------------------------
    # plumbing
    # ------------------------------------------------------------------

    def do_GET(self):
        self._dispatch("GET")

    def do_HEAD(self):
        self._dispatch("HEAD")

    def do_POST(self):
        self._dispatch("POST")

    def do_PUT(self):
        self._dispatch("PUT")

    def do_DELETE(self):
        self._dispatch("DELETE")

    def _dispatch(self, method: str):
        self._body_read = 0
        self._body_done = False
        try:
            parsed = urllib.parse.urlsplit(self.path)
            path = parsed.path
            query = urllib.parse.parse_qs(parsed.query)
            self._route(method, path, query)
        except ApiError as e:
            self._json({"error": e.message}, e.status)
        except (BrokenPipeError, ConnectionResetError):
            self.close_connection = True
        except Exception as e:  # noqa: BLE001
            traceback.print_exc()
            try:
                self._json({"error": f"Внутренняя ошибка сервера: {e}"}, 500)
            except Exception:
                self.close_connection = True
        finally:
            self._drain_body()

    def _drain_body(self):
        """Consume an unread request body so HTTP keep-alive stays in sync.

        Handlers that do not care about the body (e.g. POST .../default) used
        to leave it in the socket; the leftover bytes then corrupted the next
        request line on the same keep-alive connection.
        """
        if self.close_connection or getattr(self, "_body_done", False):
            return
        raw = self.headers.get("Content-Length")
        if raw is None or self.headers.get("Transfer-Encoding"):
            return
        try:
            total = int(raw)
        except ValueError:
            self.close_connection = True
            return
        left = total - getattr(self, "_body_read", 0)
        if left <= 0:
            return
        if left > 1024 * 1024:
            self.close_connection = True
            return
        try:
            while left > 0:
                chunk = self.rfile.read(min(left, 65536))
                if not chunk:
                    break
                left -= len(chunk)
        except OSError:
            pass
        if left > 0:
            self.close_connection = True

    def _json(self, obj, status: int = 200, headers: dict | None = None):
        body = json.dumps(obj, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        for k, v in (headers or {}).items():
            self.send_header(k, v)
        self.end_headers()
        try:
            self.wfile.write(body)
        except (BrokenPipeError, ConnectionResetError):
            self.close_connection = True

    def _text(self, text: str, status: int = 200):
        body = text.encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "text/plain; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        try:
            self.wfile.write(body)
        except (BrokenPipeError, ConnectionResetError):
            self.close_connection = True

    def _content_length(self) -> int:
        raw = self.headers.get("Content-Length")
        if raw is None:
            raise ApiError(411, "Не указан Content-Length")
        try:
            n = int(raw)
        except ValueError:
            raise ApiError(400, "Некорректный Content-Length")
        if n < 0:
            raise ApiError(400, "Некорректный Content-Length")
        return n

    def _read_json(self) -> dict:
        n = self._content_length()
        if n > MAX_JSON:
            raise ApiError(413, "Слишком большой запрос")
        raw = self.rfile.read(n) if n else b"{}"
        self._body_read = getattr(self, "_body_read", 0) + len(raw)
        try:
            data = json.loads(raw.decode("utf-8") or "{}")
        except (UnicodeDecodeError, json.JSONDecodeError):
            raise ApiError(400, "Некорректный JSON")
        if not isinstance(data, dict):
            raise ApiError(400, "Ожидался JSON-объект")
        return data

    def _serve_static(self, rel: str, head: bool = False):
        rel = urllib.parse.unquote(rel)
        if "\x00" in rel:
            raise ApiError(404, "Не найдено")
        base = WEB_DIR.resolve()
        path = (base / rel).resolve()
        try:
            if os.path.commonpath([str(base), str(path)]) != str(base) or not path.is_file():
                raise ApiError(404, "Не найдено")
        except ValueError:
            raise ApiError(404, "Не найдено")
        data = path.read_bytes()
        ctype = MIME.get(path.suffix.lower(), "application/octet-stream")
        self.send_response(200)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-cache")
        self.end_headers()
        if not head:
            self.wfile.write(data)

    # ------------------------------------------------------------------
    # route table
    # ------------------------------------------------------------------

    def _route(self, method: str, path: str, query: dict):
        app = self.app

        # --- static UI ------------------------------------------------
        if method in ("GET", "HEAD") and path in ("/", "/index.html"):
            return self._serve_static("index.html", head=(method == "HEAD"))
        if method in ("GET", "HEAD") and path.startswith("/static/"):
            return self._serve_static(path[len("/static/"):], head=(method == "HEAD"))
        if method in ("GET", "HEAD") and path == "/favicon.ico":
            return self._serve_static("favicon.svg", head=(method == "HEAD"))

        # --- state / SSE ---------------------------------------------
        if method == "GET" and path == "/api/state":
            return self._json(app.snapshot())
        if method == "GET" and path == "/api/events":
            return self._sse()

        # --- boot files over HTTP ------------------------------------
        if method in ("GET", "HEAD") and path == "/boot.ipxe":
            return self._serve_tftp("boot.ipxe", head=(method == "HEAD"), script=True, query=query)
        if method in ("GET", "HEAD") and path.startswith("/files/"):
            name = urllib.parse.unquote(path[len("/files/"):])
            return self._serve_tftp(name, head=(method == "HEAD"), script=False, query=query)

        # --- TempOS overlay bootstrap (called from initrd) -----------
        if method in ("GET", "HEAD") and path == "/tempos/prepare":
            mac = (query.get("mac") or [""])[0]
            host = (self.headers.get("Host") or "").strip()
            if host.startswith("["):
                host_ip = host[1:].split("]", 1)[0]
            else:
                host_ip = host.split(":", 1)[0]
            profile = (query.get("profile") or [""])[0]
            try:
                body = app.tempos.prepare(mac, host_ip or None, profile)
            except Exception as e:  # noqa: BLE001
                app.add_log("error", f"TempOS: ошибка подготовки overlay: {e}")
                return self._text("TEMPOS_ERROR=1\n", status=500)
            if method == "HEAD":
                return self._text("", status=200)
            return self._text(body)

        # --- TempOS network SSD bootstrap (called from initrd) --------
        if method in ("GET", "HEAD") and path == "/tempos/ssd":
            mac = (query.get("mac") or [""])[0]
            host = (self.headers.get("Host") or "").strip()
            if host.startswith("["):
                host_ip = host[1:].split("]", 1)[0]
            else:
                host_ip = host.split(":", 1)[0]
            try:
                info = app.tempos.ssd_info(mac, host_ip or None,
                                           app.iscsi.port if getattr(app, "iscsi", None) else 3260)
            except Exception as e:  # noqa: BLE001
                app.add_log("error", f"TempOS SSD: ошибка подготовки диска: {e}")
                return self._text("TEMPOS_SSD_ERROR=1\n", status=500)
            if method == "HEAD":
                return self._text("", status=200)
            body = (
                f"TEMPOS_SSD_PORTAL={tempos.sh_quote(info['portal'])}\n"
                f"TEMPOS_SSD_IQN={tempos.sh_quote(info['iqn'])}\n"
                f"TEMPOS_SSD_LUN='0'\n"
                f"TEMPOS_SSD_SIZE={tempos.sh_quote(str(info['size']))}\n"
            )
            if app.config.get("iscsi_chap_secret"):
                body += (
                    f"TEMPOS_CHAP_USER={tempos.sh_quote(str(app.config.get('iscsi_chap_user') or 'tempos'))}\n"
                    f"TEMPOS_CHAP_SECRET={tempos.sh_quote(str(app.config.get('iscsi_chap_secret') or ''))}\n"
                )
            return self._text(body)

        # --- TempOS cloud SSD bootstrap (ephemeral, auto-wipe after 1h) --
        if method in ("GET", "HEAD") and path == "/tempos/cloud":
            mac = (query.get("mac") or [""])[0]
            host = (self.headers.get("Host") or "").strip()
            if host.startswith("["):
                host_ip = host[1:].split("]", 1)[0]
            else:
                host_ip = host.split(":", 1)[0]
            try:
                info = app.tempos.cloud_info(mac, host_ip or None,
                                             app.iscsi.port if getattr(app, "iscsi", None) else 3260)
            except Exception as e:  # noqa: BLE001
                app.add_log("error", f"TempOS Облако: ошибка подготовки диска: {e}")
                return self._text("TEMPOS_SSD_ERROR=1\n", status=500)
            if method == "HEAD":
                return self._text("", status=200)
            body = (
                f"TEMPOS_SSD_PORTAL={tempos.sh_quote(info['portal'])}\n"
                f"TEMPOS_SSD_IQN={tempos.sh_quote(info['iqn'])}\n"
                f"TEMPOS_SSD_LUN='0'\n"
                f"TEMPOS_SSD_SIZE={tempos.sh_quote(str(info['size']))}\n"
                f"TEMPOS_CLOUD_TTL={tempos.sh_quote(str(info['ttl']))}\n"
                f"TEMPOS_CLOUD_EXPIRES={tempos.sh_quote(str(info['expires']))}\n"
                f"TEMPOS_SSD_MODE='cloud'\n"
            )
            if app.config.get("iscsi_chap_secret"):
                body += (
                    f"TEMPOS_CHAP_USER={tempos.sh_quote(str(app.config.get('iscsi_chap_user') or 'tempos'))}\n"
                    f"TEMPOS_CHAP_SECRET={tempos.sh_quote(str(app.config.get('iscsi_chap_secret') or ''))}\n"
                )
            return self._text(body)

        # --- API ------------------------------------------------------
        if path == "/api/firmware/select" and method == "POST":
            data = self._read_json()
            try:
                app.set_firmware(str(data.get("id", "")))
            except ValueError as e:
                raise ApiError(400, str(e))
            return self._json({"ok": True, "state": app.snapshot()})

        if path == "/api/firmware/install" and method == "POST":
            data = self._read_json()
            fw_id = str(data.get("id", ""))
            if fw_id not in FIRMWARES:
                raise ApiError(400, "Неизвестная прошивка")
            try:
                message = firmware.install_firmware(app, fw_id)
            except Exception as e:  # noqa: BLE001
                raise ApiError(502, str(e))
            return self._json({"ok": True, "message": message, "state": app.snapshot()})

        if path == "/api/firmware/upload" and method == "PUT":
            fw_id = (query.get("id") or [""])[0]
            if fw_id not in ("ipxe", "pxelinux"):
                raise ApiError(400, "Для этой прошивки ручная загрузка недоступна")
            n = self._content_length()
            if n > 32 * 1024 * 1024:
                raise ApiError(413, "Файл слишком большой для загрузчика")
            self._body_done = True
            try:
                name, size = firmware.install_bootloader_file(app, fw_id, self.rfile, n)
            except ValueError as e:
                self.close_connection = True
                raise ApiError(400, str(e))
            return self._json({"ok": True, "name": name, "size": size, "state": app.snapshot()})

        if path == "/api/upload" and method == "PUT":
            name = (query.get("name") or [""])[0]
            overwrite = (query.get("overwrite") or ["0"])[0] in ("1", "true", "yes")
            n = self._content_length()
            self._body_done = True
            try:
                result = app.upload_stream(self.rfile, n, name, overwrite=overwrite)
            except ValueError as e:
                self.close_connection = True
                raise ApiError(400, str(e))
            return self._json({"ok": True, **result, "state": app.snapshot()})

        if path == "/api/files/delete" and method == "POST":
            data = self._read_json()
            try:
                app.delete_file(str(data.get("name", "")))
            except ValueError as e:
                raise ApiError(400, str(e))
            except FileNotFoundError as e:
                raise ApiError(404, str(e))
            return self._json({"ok": True, "state": app.snapshot()})

        if path == "/api/entries" and method == "POST":
            data = self._read_json()
            try:
                entry = app.create_entry(data)
            except ValueError as e:
                raise ApiError(400, str(e))
            return self._json({"ok": True, "entry": entry, "state": app.snapshot()})

        if path == "/api/entries/reorder" and method == "POST":
            data = self._read_json()
            ids = data.get("ids")
            if not isinstance(ids, list):
                raise ApiError(400, "Ожидался список ids")
            try:
                app.reorder_entries([str(i) for i in ids])
            except ValueError as e:
                raise ApiError(400, str(e))
            return self._json({"ok": True, "state": app.snapshot()})

        if path.startswith("/api/entries/"):
            rest = path[len("/api/entries/"):]
            parts = rest.split("/")
            entry_id = urllib.parse.unquote(parts[0])
            if len(parts) == 1 and method == "PUT":
                data = self._read_json()
                try:
                    entry = app.update_entry(entry_id, data)
                except KeyError as e:
                    raise ApiError(404, str(e).strip("'"))
                except ValueError as e:
                    raise ApiError(400, str(e))
                return self._json({"ok": True, "entry": entry, "state": app.snapshot()})
            if len(parts) == 1 and method == "DELETE":
                try:
                    app.delete_entry(entry_id)
                except KeyError as e:
                    raise ApiError(404, str(e).strip("'"))
                return self._json({"ok": True, "state": app.snapshot()})
            if len(parts) == 2 and parts[1] == "default" and method == "POST":
                try:
                    app.set_default_entry(entry_id)
                except ValueError as e:
                    raise ApiError(400, str(e))
                return self._json({"ok": True, "state": app.snapshot()})
            raise ApiError(404, "Не найдено")

        if path == "/api/settings" and method == "POST":
            data = self._read_json()
            try:
                app.update_settings(data)
            except ValueError as e:
                raise ApiError(400, str(e))
            return self._json({"ok": True, "state": app.snapshot()})

        if path == "/api/tempos/enable" and method == "POST":
            data = self._read_json()
            try:
                app.set_tempos_entry(bool(data.get("enabled")))
            except ValueError as e:
                raise ApiError(400, str(e))
            return self._json({"ok": True, "state": app.snapshot()})

        if path == "/api/tempos/profiles" and method == "POST":
            data = self._read_json()
            try:
                entry = app.add_tempos_profile(str(data.get("title") or ""), str(data.get("image") or ""))
            except ValueError as e:
                raise ApiError(400, str(e))
            return self._json({"ok": True, "entry": entry, "state": app.snapshot()})

        if path == "/api/tempos/chap" and method == "POST":
            data = self._read_json()
            try:
                res = app.set_tempos_chap(bool(data.get("enabled")), str(data.get("user") or ""), str(data.get("secret") or ""))
            except ValueError as e:
                raise ApiError(400, str(e))
            return self._json({"ok": True, **res, "state": app.snapshot()})

        if path == "/api/tempos/cloud/enable" and method == "POST":
            data = self._read_json()
            try:
                app.set_tempos_cloud(bool(data.get("enabled")))
            except ValueError as e:
                raise ApiError(400, str(e))
            return self._json({"ok": True, "state": app.snapshot()})

        if path == "/api/tempos/cloud/reset" and method == "POST":
            data = self._read_json()
            try:
                mac = app.tempos.wipe_cloud(str(data.get("mac", "")))
            except ValueError as e:
                raise ApiError(400, str(e))
            if getattr(app, "iscsi", None) is not None:
                app.iscsi.drop_connections_for([mac])
            return self._json({"ok": True, "mac": mac, "state": app.snapshot()})

        if path == "/api/tempos/ssd/enable" and method == "POST":
            data = self._read_json()
            try:
                app.set_tempos_ssd_entry(bool(data.get("enabled")))
            except ValueError as e:
                raise ApiError(400, str(e))
            return self._json({"ok": True, "state": app.snapshot()})

        if path == "/api/tempos/ssd/reset" and method == "POST":
            data = self._read_json()
            try:
                mac = app.tempos.norm_mac(str(data.get("mac", "")))
                if getattr(app, "iscsi", None) is not None:
                    app.iscsi.drop_connections_for([mac])
                mac = app.tempos.reset_ssd(mac)
            except ValueError as e:
                raise ApiError(400, str(e))
            return self._json({"ok": True, "mac": mac, "state": app.snapshot()})

        if path == "/api/tempos/ssd/create" and method == "POST":
            data = self._read_json()
            try:
                mac = app.tempos.norm_mac(str(data.get("mac", "")))
                if getattr(app, "iscsi", None) is not None:
                    app.iscsi.drop_connections_for([mac])
                res = app.tempos.create_ssd(mac, str(data.get("size", "16G")))
            except ValueError as e:
                raise ApiError(400, str(e))
            return self._json({"ok": True, **res, "state": app.snapshot()})

        if path == "/api/tempos/ssd/snapshot" and method == "POST":
            data = self._read_json()
            try:
                mac = app.tempos.norm_mac(str(data.get("mac", "")))
                if getattr(app, "iscsi", None) is not None:
                    app.iscsi.drop_connections_for([mac])
                res = app.tempos.snapshot_ssd(mac, str(data.get("name", "")))
            except ValueError as e:
                raise ApiError(400, str(e))
            return self._json({"ok": True, "base": res, "state": app.snapshot()})

        if path == "/api/tempos/ssd/attach" and method == "POST":
            data = self._read_json()
            try:
                mac = app.tempos.norm_mac(str(data.get("mac", "")))
                if getattr(app, "iscsi", None) is not None:
                    app.iscsi.drop_connections_for([mac])
                res = app.tempos.attach_base(mac, str(data.get("base", "")))
            except ValueError as e:
                raise ApiError(400, str(e))
            return self._json({"ok": True, **res, "state": app.snapshot()})

        if path == "/api/tempos/ssd/cdrom" and method == "POST":
            data = self._read_json()
            try:
                mac = app.tempos.norm_mac(str(data.get("mac", "")))
                if getattr(app, "iscsi", None) is not None:
                    app.iscsi.drop_connections_for([mac])
                res = app.tempos.set_ssd_cdrom(mac, str(data.get("iso", "")))
            except ValueError as e:
                raise ApiError(400, str(e))
            return self._json({"ok": True, **res, "state": app.snapshot()})

        if path == "/api/tempos/bases/delete" and method == "POST":
            data = self._read_json()
            try:
                slug = app.tempos.delete_base(str(data.get("slug", "")))
            except ValueError as e:
                raise ApiError(400, str(e))
            return self._json({"ok": True, "slug": slug, "state": app.snapshot()})

        if path == "/api/tempos/reset" and method == "POST":
            data = self._read_json()
            try:
                mac = app.tempos.reset(str(data.get("mac", "")))
            except ValueError as e:
                raise ApiError(400, str(e))
            return self._json({"ok": True, "mac": mac, "state": app.snapshot()})

        if path == "/api/hosts/profile" and method == "POST":
            data = self._read_json()
            try:
                res = app.set_host_profile(str(data.get("mac") or ""), str(data.get("entry_id") or ""))
            except ValueError as e:
                raise ApiError(400, str(e))
            return self._json({"ok": True, **res, "state": app.snapshot()})

        if path == "/api/netconsole/clear" and method == "POST":
            if getattr(app, "netconsole", None) is not None:
                app.netconsole.clear()
            app.bump()
            return self._json({"ok": True, "state": app.snapshot()})

        # --- browser VM sandbox --------------------------------------
        if path == "/api/sandbox/start" and method == "POST":
            data = self._read_json()
            try:
                app.sandbox.start(str(data.get("entry_id") or ""), int(data.get("mem_mb") or 0))
            except (sandbox.SandboxError, ValueError) as e:
                raise ApiError(400, str(e))
            return self._json({"ok": True, "state": app.snapshot()})

        if path == "/api/sandbox/stop" and method == "POST":
            self._read_json()
            app.sandbox.stop()
            return self._json({"ok": True, "state": app.snapshot()})

        if path == "/api/sandbox/reset" and method == "POST":
            self._read_json()
            try:
                app.sandbox.reset()
            except (sandbox.SandboxError, ValueError) as e:
                raise ApiError(400, str(e))
            return self._json({"ok": True, "state": app.snapshot()})

        if path == "/api/sandbox/key" and method == "POST":
            data = self._read_json()
            try:
                app.sandbox.send_key(str(data.get("code") or ""), str(data.get("key") or ""), data.get("mods") or [])
            except (sandbox.SandboxError, ValueError) as e:
                raise ApiError(400, str(e))
            return self._json({"ok": True})

        if path == "/api/sandbox/mouse" and method == "POST":
            data = self._read_json()
            try:
                app.sandbox.mouse(str(data.get("action") or "click"), data.get("x", 0.5), data.get("y", 0.5),
                                  str(data.get("button") or "left"))
            except (sandbox.SandboxError, ValueError) as e:
                raise ApiError(400, str(e))
            return self._json({"ok": True})

        if method in ("GET", "HEAD") and path == "/api/sandbox/screen":
            try:
                png, w, h = app.sandbox.screen_png()
            except (sandbox.SandboxError, ValueError) as e:
                raise ApiError(400, str(e))
            self.send_response(200)
            self.send_header("Content-Type", "image/png")
            self.send_header("Content-Length", str(len(png)))
            self.send_header("Cache-Control", "no-store, max-age=0")
            self.send_header("X-Sandbox-Width", str(w))
            self.send_header("X-Sandbox-Height", str(h))
            self.end_headers()
            if method != "HEAD":
                try:
                    self.wfile.write(png)
                except (BrokenPipeError, ConnectionResetError):
                    self.close_connection = True
            return

        # --- FreeRTOS PXE server + QEMU PXE demo client ----------------
        if method in ("GET", "HEAD") and path == "/api/rtos":
            return self._json({"ok": True, **app.rtos.status()})

        if path == "/api/rtos/start" and method == "POST":
            self._read_json()
            try:
                app.rtos.start_server()
            except rtos.RtosError as e:
                raise ApiError(400, str(e))
            return self._json({"ok": True, "rtos": app.rtos.status(), "state": app.snapshot()})

        if path == "/api/rtos/stop" and method == "POST":
            self._read_json()
            app.rtos.stop_server()
            return self._json({"ok": True, "rtos": app.rtos.status(), "state": app.snapshot()})

        if path == "/api/rtos/build" and method == "POST":
            self._read_json()
            try:
                app.rtos.build_start()
            except rtos.RtosError as e:
                raise ApiError(400, str(e))
            return self._json({"ok": True, **app.rtos.build_status(), "state": app.snapshot()})

        if method in ("GET", "HEAD") and path == "/api/rtos/build":
            return self._json({"ok": True, **app.rtos.build_status(), "rtos": app.rtos.status()})

        if path == "/api/rtos/client/start" and method == "POST":
            data = self._read_json()
            try:
                app.rtos.start_client(str(data.get("platform") or "bios"))
            except rtos.RtosError as e:
                raise ApiError(400, str(e))
            return self._json({"ok": True, "rtos": app.rtos.status(), "state": app.snapshot()})

        if path == "/api/rtos/client/stop" and method == "POST":
            self._read_json()
            app.rtos.stop_client()
            return self._json({"ok": True, "rtos": app.rtos.status(), "state": app.snapshot()})

        if path == "/api/rtos/client/reset" and method == "POST":
            self._read_json()
            try:
                app.rtos.reset_client()
            except rtos.RtosError as e:
                raise ApiError(400, str(e))
            return self._json({"ok": True, "rtos": app.rtos.status(), "state": app.snapshot()})

        if method in ("GET", "HEAD") and path == "/api/rtos/screen":
            try:
                png, w, h = app.rtos.screen_png()
            except (rtos.RtosError, ValueError) as e:
                raise ApiError(400, str(e))
            self.send_response(200)
            self.send_header("Content-Type", "image/png")
            self.send_header("Content-Length", str(len(png)))
            self.send_header("Cache-Control", "no-store, max-age=0")
            self.send_header("X-Rtos-Width", str(w))
            self.send_header("X-Rtos-Height", str(h))
            self.end_headers()
            if method != "HEAD":
                try:
                    self.wfile.write(png)
                except (BrokenPipeError, ConnectionResetError):
                    self.close_connection = True
            return

        if path == "/api/scan" and method == "POST":
            self._read_json()
            try:
                result = app.run_scan()
            except RuntimeError as e:
                raise ApiError(400, str(e))
            return self._json({"ok": True, **result, "state": app.snapshot()})

        if path == "/api/wol" and method == "POST":
            data = self._read_json()
            try:
                app.wake_host(str(data.get("mac", "")))
            except (ValueError, OSError) as e:
                raise ApiError(400, str(e))
            return self._json({"ok": True, "state": app.snapshot()})

        if path == "/api/logs/clear" and method == "POST":
            self._read_json()
            with app.lock:
                app.logs.clear()
            app.bump()
            return self._json({"ok": True, "state": app.snapshot()})

        if path == "/api/preview" and method == "GET":
            fw = (query.get("fw") or ["ipxe"])[0]
            if fw not in FIRMWARES:
                raise ApiError(400, "Неизвестная прошивка")
            text = app.preview(fw)
            return self._json({"fw": fw, "filename": PREVIEW_NAMES[fw], "text": text})

        raise ApiError(404, "Не найдено")

    # ------------------------------------------------------------------
    # SSE
    # ------------------------------------------------------------------

    def _sse(self):
        app = self.app
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream; charset=utf-8")
        self.send_header("Cache-Control", "no-cache")
        self.send_header("Connection", "keep-alive")
        self.send_header("X-Accel-Buffering", "no")
        self.end_headers()
        self.close_connection = True
        last_rev = -1
        try:
            while not app._stopped:
                snap = app.snapshot()
                if snap["rev"] != last_rev:
                    payload = json.dumps(snap, ensure_ascii=False, separators=(",", ":"))
                    self.wfile.write(b"event: state\ndata: " + payload.encode("utf-8") + b"\n\n")
                    self.wfile.flush()
                    last_rev = snap["rev"]
                new_rev = app.wait_for_change(last_rev, timeout=12.0)
                if new_rev == last_rev:
                    self.wfile.write(b": ping\n\n")
                    self.wfile.flush()
        except (BrokenPipeError, ConnectionResetError, OSError, ValueError):
            pass

    # ------------------------------------------------------------------
    # TFTP files over HTTP (used by iPXE)
    # ------------------------------------------------------------------

    def _serve_tftp(self, name: str, *, head: bool, script: bool, query: dict):
        app = self.app
        if script:
            path = app.tftp_root / "boot.ipxe"
            display = "boot.ipxe"
        else:
            path = app.resolve_public_file(name)
            display = name
        client_ip = self.client_address[0]
        mac = (query.get("mac") or [""])[0]
        if script and mac and app.host_profile_entry(mac):
            body = app.preview("ipxe", mac).encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "text/plain; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            if not head:
                try:
                    self.wfile.write(body)
                except (BrokenPipeError, ConnectionResetError):
                    pass
                app.http_event("script", "boot.ipxe", client_ip, mac, ok=True, size=len(body))
            return
        if path is None or not path.is_file():
            if not head:
                app.http_event("script" if script else "file", display, client_ip, mac,
                               ok=False, error="404")
            body = b"Not Found\n"
            self.send_response(404)
            self.send_header("Content-Type", "text/plain; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            if not head:
                self.wfile.write(body)
            return
        try:
            size = path.stat().st_size
        except OSError:
            raise ApiError(404, "Не найдено")
        start, end = 0, size - 1
        partial = False
        rng = self.headers.get("Range")
        if rng and size > 0:
            if not rng.startswith("bytes=") or "," in rng:
                return self._range_not_satisfiable(size)
            spec = rng[len("bytes="):].strip()
            try:
                if spec.startswith("-"):
                    n = int(spec[1:])
                    if n <= 0:
                        raise ValueError
                    start = max(0, size - n)
                    end = size - 1
                else:
                    a, _, b = spec.partition("-")
                    start = int(a)
                    end = int(b) if b else size - 1
                    if start > end or start >= size or end < 0:
                        raise ValueError
                    end = min(end, size - 1)
                partial = True
            except ValueError:
                return self._range_not_satisfiable(size)
        elif rng and size == 0:
            return self._range_not_satisfiable(size)
        length = (end - start + 1) if size > 0 else 0
        self.send_response(206 if partial else 200)
        self.send_header("Content-Type", "text/plain; charset=utf-8" if script else "application/octet-stream")
        self.send_header("Content-Length", str(length))
        self.send_header("Accept-Ranges", "bytes")
        self.send_header("Cache-Control", "no-store")
        if partial:
            self.send_header("Content-Range", f"bytes {start}-{end}/{size}")
        self.end_headers()
        if head:
            return
        started = time.monotonic()
        sent = 0
        ok = True
        error = ""
        try:
            with open(path, "rb") as f:
                if size > 0:
                    f.seek(start)
                remaining = length
                while remaining > 0:
                    chunk = f.read(min(256 * 1024, remaining))
                    if not chunk:
                        break
                    self.wfile.write(chunk)
                    sent += len(chunk)
                    remaining -= len(chunk)
                self.wfile.flush()
        except (BrokenPipeError, ConnectionResetError, OSError):
            ok = False
            error = "обрыв соединения"
            self.close_connection = True
        if not partial:
            app.http_event("script" if script else "file", display, client_ip, mac,
                           ok=ok, error=error, size=sent, duration=time.monotonic() - started)

    def _range_not_satisfiable(self, size: int):
        self.send_response(416)
        self.send_header("Content-Range", f"bytes */{size}")
        self.send_header("Content-Length", "0")
        self.end_headers()


def make_server(app: App, host: str = "0.0.0.0", port: int = 8081) -> PXEServer:
    handler_cls = type("BoundHandler", (Handler,), {"app": app})
    return PXEServer((host, port), handler_cls)
