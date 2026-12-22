"""TempOS mode: diskless Gentoo live with persistent overlays stored on the PXE server.

Layout: <data>/tempos/<mac>/overlay.img (ext4 image, used by dracut dmsquash
overlayfs as upperdir/workdir). Exported read-write over NFS (vers=3) to the
PXE LAN. The client mounts it at boot, attaches it to /dev/loop0 and passes
rd.overlay=/dev/loop0:/upper, so the client's own disk is never touched.
"""

from __future__ import annotations

import ipaddress
import json
import os
import re
import shutil
import subprocess
import tempfile
import threading
import time
import uuid
from pathlib import Path

OVERLAY_IMAGE = "overlay.img"
OVERLAY_SIZE = "8G"
SSD_IMAGE = "ssd.img"
SSD_SIZE = "16G"
SSD_META = "ssd.json"
SSD_DELTA = "ssd.delta"
SSD_BITMAP = "ssd.delta.map"
SSD_SIZES = ("8G", "16G", "32G", "64G", "128G")
SSD_BLOCK = 65536
SSD_LABEL = "TEMPOSSSD"
CLOUD_IMAGE = "cloud.img"
CLOUD_META = "cloud.json"
CLOUD_OVERLAY_IMAGE = "overlay-cloud.img"
CLOUD_TTL = 3600
IQN_PREFIX = "iqn.2026-12.pxe-studio:"
TITLE = "TempOS — попробовать систему (данные на сервере)"
TITLE_SSD_BOOT = "TempOS — загрузить ОС с сетевого SSD (iSCSI)"
TITLE_CLOUD = "TempOS Облако — установка ОС на iSCSI (сброс через 1 час)"
TITLE_CLOUD_BOOT = "TempOS Облако — загрузить ОС с iSCSI (сброс через 1 час)"
TITLE_LIVE = "TempOS Live — "
CMDLINE = (
    "root=live:{http}/files/gentoo-image.squashfs rd.live.dir=/ "
    "rd.live.squashimg=image.squashfs ip=dhcp rd.neednet=1 "
    "rd.live.overlay.nouserconfirmprompt cdroot vga=791 tempos=1 "
    "rd.overlay=/dev/loop0:/upper iomem=relaxed"
)
MARK_BEGIN = "# BEGIN PXE Studio TempOS"
MARK_END = "# END PXE Studio TempOS"
MAC_RE = re.compile(r"^[0-9a-f]{12}$")


def norm_mac(value: str) -> str:
    s = re.sub(r"[^0-9a-fA-F]", "", str(value or "")).lower()
    if not MAC_RE.match(s):
        raise ValueError("Некорректный MAC-адрес")
    return s


def sh_quote(value: str) -> str:
    return "'" + str(value).replace("'", "'\\''") + "'"


class TemposManager:
    def __init__(self, app):
        self.app = app
        self.dir = Path(app.data_dir) / "tempos"
        self._lock = threading.Lock()
        self.export_ok = False
        self.export_error = ""

    # ------------------------------------------------------------------
    # NFS export
    # ------------------------------------------------------------------
    def _subnets(self) -> list[str]:
        nets: list[str] = []
        cfg = self.app.config or {}
        cidr = cfg.get("iface_ip") or ""
        try:
            parsed = ipaddress.ip_interface(cidr)
            nets.append(str(parsed.network))
        except Exception:
            pass
        # common test/emulated networks (QEMU user net / integration tests)
        for extra in ("192.168.100.0/24", "10.0.2.0/24", "127.0.0.0/8"):
            if extra not in nets:
                nets.append(extra)
        return nets

    def _exports_block(self) -> str:
        path = str(self.dir)
        opts = "rw,sync,no_subtree_check,no_root_squash,insecure"
        lines = [MARK_BEGIN]
        for net in self._subnets():
            lines.append(f"{path} {net}({opts})")
        lines.append(MARK_END)
        return "\n".join(lines) + "\n"

    def setup_export(self) -> bool:
        """Create the export dir and (re)write the managed /etc/exports block."""
        self.export_error = ""
        try:
            self.dir.mkdir(parents=True, exist_ok=True)
            os.chmod(self.dir, 0o755)
        except Exception as e:  # noqa: BLE001
            self.export_error = f"не удалось создать {self.dir}: {e}"
            self.export_ok = False
            return False
        if os.geteuid() != 0:
            self.export_error = "нужны права root для настройки NFS-экспорта"
            self.export_ok = False
            return False
        exports = Path("/etc/exports")
        try:
            old = exports.read_text(encoding="utf-8") if exports.is_file() else ""
            new = old
            pattern = re.compile(
                r"\n?" + re.escape(MARK_BEGIN) + r".*?" + re.escape(MARK_END) + r"\n?",
                re.S,
            )
            base = pattern.sub("", old).rstrip("\n")
            new = (base + "\n\n" if base else "") + self._exports_block()
            if new != old:
                tmp = exports.with_name(".exports.pxe-tmp")
                tmp.write_text(new, encoding="utf-8")
                os.replace(tmp, exports)
            exportfs = shutil.which("exportfs") or "/usr/sbin/exportfs"
            r = subprocess.run([exportfs, "-ra"], stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                               text=True, timeout=15)
            if r.returncode != 0:
                self.export_error = (r.stderr or r.stdout or "exportfs завершился с ошибкой").strip()
                self.export_ok = False
                return False
            self.export_ok = True
            return True
        except Exception as e:  # noqa: BLE001
            self.export_error = str(e)
            self.export_ok = False
            return False

    # ------------------------------------------------------------------
    # per-client overlay images
    # ------------------------------------------------------------------
    @staticmethod
    def _overlay_name(profile: str = "") -> str:
        slug = re.sub(r"[^a-z0-9_-]", "", (profile or "").lower())[:32]
        return OVERLAY_IMAGE if not slug else f"overlay-{slug}.img"

    def _prepare_locked(self, mac: str, profile: str = "") -> bool:
        cdir = self.dir / mac
        cdir.mkdir(parents=True, exist_ok=True)
        os.chmod(cdir, 0o755)
        name = self._overlay_name(profile)
        img = cdir / name
        if img.is_file() and img.stat().st_size > 1024 * 1024:
            return False
        tmp = cdir / (name + ".tmp")
        seed = Path(tempfile.mkdtemp(prefix=".seed-", dir=str(self.dir)))
        try:
            for sub in ("upper", "ovlwork"):
                d = seed / sub
                d.mkdir()
                os.chmod(d, 0o777)
            mke2fs = shutil.which("mke2fs") or "/usr/sbin/mke2fs"
            if not os.path.exists(mke2fs):
                mke2fs = shutil.which("mkfs.ext4") or "/usr/sbin/mkfs.ext4"
            r = subprocess.run(
                [
                    mke2fs, "-q", "-t", "ext4", "-F",
                    "-E", "lazy_itable_init=1,lazy_journal_init=1",
                    "-d", str(seed), str(tmp), OVERLAY_SIZE,
                ],
                stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, timeout=120,
            )
            if r.returncode != 0:
                raise RuntimeError((r.stderr or r.stdout or "mke2fs failed").strip())
            os.chmod(tmp, 0o644)
            os.replace(tmp, img)
            return True
        finally:
            shutil.rmtree(seed, ignore_errors=True)
            try:
                if tmp.exists():
                    tmp.unlink()
            except OSError:
                pass

    def prepare(self, mac_raw: str, server_ip: str | None = None, profile: str = "") -> str:
        mac = norm_mac(mac_raw)
        pslug = re.sub(r"[^a-z0-9_-]", "", (profile or "").lower())[:32]
        name = self._overlay_name(pslug)
        created = False
        with self._lock:
            if pslug == "cloud":
                meta = self.cloud_meta(mac)
                if meta and time.time() >= meta["expires"]:
                    self._wipe_cloud_locked(mac, include_overlay=True)
                elif not meta:
                    # no active cloud session: start with a clean overlay
                    try:
                        f = self.dir / mac / CLOUD_OVERLAY_IMAGE
                        if f.exists():
                            f.unlink()
                    except OSError:
                        pass
            created = self._prepare_locked(mac, pslug)
        if not self.export_ok:
            self.setup_export()
        if created:
            try:
                self.app.add_log("system", f"TempOS: создан образ overlay для {mac}{(' (' + pslug + ')') if pslug else ''} ({OVERLAY_SIZE})")
            except Exception:
                pass
        ip = ""
        if server_ip:
            try:
                ip = str(ipaddress.ip_address(str(server_ip).strip()))
            except ValueError:
                ip = ""
        if not ip:
            ip = self.app.server_ip() or "192.168.100.1"
        return (
            f"TEMPOS_NFS={sh_quote(f'{ip}:{self.dir}')}\n"
            f"TEMPOS_DIR={sh_quote(mac)}\n"
            f"TEMPOS_IMAGE={sh_quote(name)}\n"
        )

    # ------------------------------------------------------------------
    # network SSD (iSCSI block disk per MAC)
    # ------------------------------------------------------------------
    def ssd_iqn(self, mac_raw: str) -> str:
        return IQN_PREFIX + norm_mac(mac_raw)

    def parse_target_name(self, target_name: str) -> tuple[str, bool] | None:
        """Return (mac, is_cloud) for an iSCSI target name, or None."""
        t = (target_name or "").strip().lower()
        if "pxe-studio:" in t:
            suffix = t.split("pxe-studio:", 1)[1]
        elif ":" in t:
            suffix = t.rsplit(":", 1)[1]
        else:
            suffix = t
        cloud = False
        if suffix.startswith("cloud:"):
            cloud = True
            suffix = suffix[len("cloud:"):]
        elif suffix.endswith(":cloud"):
            cloud = True
            suffix = suffix[:-len(":cloud")]
        h = re.sub(r"[^0-9a-f]", "", suffix)
        if len(h) == 12:
            return h, cloud
        return None

    def mac_from_iqn(self, target_name: str) -> str:
        parsed = self.parse_target_name(target_name)
        return parsed[0] if parsed else ""

    def cloud_iqn(self, mac_raw: str) -> str:
        return IQN_PREFIX + "cloud:" + norm_mac(mac_raw)

    def _cloud_ttl(self) -> int:
        try:
            t = int(self.app.config.get("tempos_cloud_ttl", CLOUD_TTL))
            return max(10, min(t, 24 * 3600))
        except Exception:
            return CLOUD_TTL

    def _mke2fs_bin(self) -> str:
        for cand in (shutil.which("mke2fs"), "/usr/sbin/mke2fs", "/sbin/mke2fs",
                     shutil.which("mkfs.ext4"), "/usr/sbin/mkfs.ext4", "/sbin/mkfs.ext4"):
            if cand and os.path.exists(cand):
                return cand
        return "mke2fs"

    @staticmethod
    def parse_size(value: str) -> int:
        m = re.match(r"^\s*(\d+)\s*([GMT]?)\s*$", str(value or "").upper())
        if not m:
            raise ValueError("Некорректный размер диска")
        n = int(m.group(1))
        unit = m.group(2) or "G"
        mult = {"M": 1024 ** 2, "G": 1024 ** 3, "T": 1024 ** 4}[unit]
        return n * mult

    def _ssd_default_size(self) -> str:
        try:
            val = str(self.app.config.get("tempos_ssd_size") or SSD_SIZE)
            if val.upper() in SSD_SIZES:
                return val.upper()
        except Exception:
            pass
        return SSD_SIZE

    def _ssd_meta_path(self, mac: str) -> Path:
        return self.dir / mac / SSD_META

    def _read_ssd_meta_locked(self, mac: str) -> dict | None:
        mp = self._ssd_meta_path(mac)
        try:
            if not mp.is_file():
                return None
            d = json.loads(mp.read_text(encoding="utf-8"))
            if isinstance(d, dict):
                return d
        except Exception:
            pass
        return None

    def ssd_meta(self, mac_raw: str) -> dict | None:
        try:
            mac = norm_mac(mac_raw)
        except ValueError:
            return None
        with self._lock:
            return self._read_ssd_meta_locked(mac)

    def _write_ssd_meta_locked(self, mac: str, meta: dict) -> None:
        cdir = self.dir / mac
        cdir.mkdir(parents=True, exist_ok=True)
        tmp = cdir / (SSD_META + ".tmp")
        tmp.write_text(json.dumps(meta, ensure_ascii=False), encoding="utf-8")
        try:
            os.chmod(tmp, 0o644)
        except OSError:
            pass
        os.replace(tmp, self._ssd_meta_path(mac))

    # -- golden base images --------------------------------------------
    def _base_dir(self) -> Path:
        return self.dir / "bases"

    def base_path(self, slug: str) -> tuple[Path | None, int]:
        slug = re.sub(r"[^a-z0-9_-]", "", (slug or "").lower())
        if not slug:
            return None, 0
        img = self._base_dir() / f"{slug}.img"
        if not img.is_file():
            return None, 0
        return img, img.stat().st_size

    def _base_meta(self, slug: str) -> dict:
        try:
            d = json.loads((self._base_dir() / f"{slug}.json").read_text(encoding="utf-8"))
            if isinstance(d, dict):
                return d
        except Exception:
            pass
        return {"slug": slug, "name": slug, "size": 0, "created": 0}

    def bases(self) -> list[dict]:
        bdir = self._base_dir()
        if not bdir.is_dir():
            return []
        counts: dict[str, int] = {}
        if self.dir.is_dir():
            for child in self.dir.iterdir():
                if not child.is_dir() or not MAC_RE.match(child.name):
                    continue
                try:
                    md = json.loads((child / SSD_META).read_text(encoding="utf-8"))
                except Exception:
                    continue
                b = md.get("base") or ""
                if b:
                    counts[b] = counts.get(b, 0) + 1
        out = []
        for img in sorted(bdir.glob("*.img")):
            slug = img.stem
            if img.name.endswith(".tmp.img") or slug.startswith("."):
                continue
            meta = self._base_meta(slug)
            try:
                st = img.stat()
            except OSError:
                continue
            out.append({
                "slug": slug,
                "name": meta.get("name") or slug,
                "size": st.st_size,
                "used": st.st_blocks * 512,
                "mtime": st.st_mtime,
                "created": meta.get("created") or st.st_mtime,
                "attached": counts.get(slug, 0),
            })
        return out

    def _sparse_copy(self, src: Path, dst: Path) -> None:
        size = os.path.getsize(src)
        SEEK_DATA, SEEK_HOLE = 3, 4
        with open(src, "rb") as fi, open(dst, "wb") as fo:
            fo.truncate(size)
            fi_fd = fi.fileno()
            fo_fd = fo.fileno()
            try:
                pos = 0
                while pos < size:
                    try:
                        data = os.lseek(fi_fd, pos, SEEK_DATA)
                    except OSError:
                        break
                    if data >= size:
                        break
                    try:
                        hole = os.lseek(fi_fd, data, SEEK_HOLE)
                    except OSError:
                        hole = size
                    if hole > size:
                        hole = size
                    cur = data
                    while cur < hole:
                        chunk = os.pread(fi_fd, min(1024 * 1024, hole - cur), cur)
                        if not chunk:
                            break
                        os.pwrite(fo_fd, chunk, cur)
                        cur += len(chunk)
                    pos = hole
                return
            except Exception:
                pass
            fi.seek(0)
            fo.seek(0)
            off = 0
            while True:
                chunk = fi.read(1024 * 1024)
                if not chunk:
                    break
                if any(chunk):
                    fo.seek(off)
                    fo.write(chunk)
                off += len(chunk)

    def _ensure_cow_files_locked(self, mac: str, base_slug: str, size: int, cdrom: str = "") -> None:
        cdir = self.dir / mac
        cdir.mkdir(parents=True, exist_ok=True)
        try:
            os.chmod(cdir, 0o755)
        except OSError:
            pass
        delta = cdir / SSD_DELTA
        bmap = cdir / SSD_BITMAP
        if not delta.is_file() or delta.stat().st_size != size:
            with open(delta, "wb") as f:
                f.truncate(size)
            try:
                os.chmod(delta, 0o644)
            except OSError:
                pass
        map_len = ((size + SSD_BLOCK - 1) // SSD_BLOCK + 7) // 8
        with open(bmap, "wb") as f:
            f.truncate(map_len)
        try:
            os.chmod(bmap, 0o644)
        except OSError:
            pass
        # remove a stale raw image if switching to CoW
        raw = cdir / SSD_IMAGE
        if raw.exists():
            try:
                raw.unlink()
            except OSError:
                pass
        self._write_ssd_meta_locked(mac, {"size": int(size), "base": base_slug, "cdrom": cdrom})

    def _create_raw_ssd_locked(self, mac: str, size_str: str | None = None, cdrom: str = "") -> tuple[Path, int]:
        cdir = self.dir / mac
        cdir.mkdir(parents=True, exist_ok=True)
        try:
            os.chmod(cdir, 0o755)
        except OSError:
            pass
        size_s = (size_str or self._ssd_default_size()).upper()
        if size_s not in SSD_SIZES:
            raise ValueError("Размер SSD должен быть одним из: " + ", ".join(SSD_SIZES))
        size_bytes = self.parse_size(size_s)
        img = cdir / SSD_IMAGE
        tmp = cdir / (SSD_IMAGE + ".tmp")
        for extra in (SSD_DELTA, SSD_BITMAP, SSD_DELTA + ".tmp", SSD_BITMAP + ".tmp"):
            try:
                (cdir / extra).unlink()
            except OSError:
                pass
        try:
            if tmp.exists():
                tmp.unlink()
            r = subprocess.run(
                [self._mke2fs_bin(), "-q", "-t", "ext4", "-F",
                 "-L", SSD_LABEL,
                 "-E", "lazy_itable_init=1,lazy_journal_init=1",
                 str(tmp), size_s],
                stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, timeout=120,
            )
            if r.returncode != 0:
                raise RuntimeError((r.stderr or r.stdout or "mke2fs failed").strip())
            if tmp.stat().st_size < 1024 * 1024:
                with open(tmp, "wb") as f:
                    f.truncate(size_bytes)
            os.chmod(tmp, 0o644)
            os.replace(tmp, img)
        finally:
            try:
                if tmp.exists():
                    tmp.unlink()
            except OSError:
                pass
        self._write_ssd_meta_locked(mac, {"size": size_bytes, "base": "", "cdrom": cdrom})
        return img, img.stat().st_size

    def ensure_ssd_locked(self, mac: str, size: str | None = None, cdrom: str = "") -> tuple[Path, int]:
        cdir = self.dir / mac
        meta = self._read_ssd_meta_locked(mac)
        if meta is not None:
            old_cd = meta.get("cdrom") or cdrom
            base = meta.get("base") or ""
            if base:
                bp, bsize = self.base_path(base)
                if bp is not None:
                    delta = cdir / SSD_DELTA
                    bmap = cdir / SSD_BITMAP
                    if not delta.is_file() or delta.stat().st_size != bsize or not bmap.is_file():
                        self._ensure_cow_files_locked(mac, base, bsize, old_cd)
                    if meta.get("size") != bsize and not meta.get("cdrom") == old_cd:
                        meta["size"] = bsize
                        self._write_ssd_meta_locked(mac, meta)
                    return cdir / SSD_IMAGE, bsize
                # base disappeared: fall back to raw if present, else create fresh
                if not (cdir / SSD_IMAGE).is_file():
                    return self._create_raw_ssd_locked(mac, size, old_cd)
            else:
                img = cdir / SSD_IMAGE
                if img.is_file() and img.stat().st_size > 1024 * 1024:
                    sz = meta.get("size") or img.stat().st_size
                    if size and not meta.get("size"):
                        pass
                    return img, int(sz)
                return self._create_raw_ssd_locked(mac, size, old_cd)
        else:
            img = cdir / SSD_IMAGE
            if img.is_file() and img.stat().st_size > 1024 * 1024:
                sz = img.stat().st_size
                self._write_ssd_meta_locked(mac, {"size": sz, "base": "", "cdrom": cdrom})
                return img, sz
        return self._create_raw_ssd_locked(mac, size, cdrom)

    def ensure_ssd(self, mac_raw: str) -> tuple[Path, int]:
        mac = norm_mac(mac_raw)
        with self._lock:
            return self.ensure_ssd_locked(mac)

    def create_ssd(self, mac_raw: str, size: str) -> dict:
        mac = norm_mac(mac_raw)
        size_s = str(size or "").upper()
        if size_s not in SSD_SIZES:
            raise ValueError("Размер SSD должен быть одним из: " + ", ".join(SSD_SIZES))
        with self._lock:
            old = self._read_ssd_meta_locked(mac) or {}
            cdrom = old.get("cdrom") or ""
            img, sz = self._create_raw_ssd_locked(mac, size_s, cdrom)
        self.app.add_log("system", f"TempOS SSD: диск {mac} пересоздан ({size_s}, пустой ext4)")
        return {"mac": mac, "size": sz, "size_label": size_s}

    def snapshot_ssd(self, mac_raw: str, name: str) -> dict:
        mac = norm_mac(mac_raw)
        display = re.sub(r"\s+", " ", str(name or "").strip())[:60] or f"base-{mac[-6:]}"
        with self._lock:
            cdir = self.dir / mac
            meta = self._read_ssd_meta_locked(mac)
            if meta is None:
                raise ValueError("У этого MAC ещё нет сетевого SSD")
            bdir = self._base_dir()
            bdir.mkdir(parents=True, exist_ok=True)
            base_slug = re.sub(r"[^a-z0-9_-]", "", display.lower())[:24] or "base"
            slug = base_slug
            n = 2
            while (bdir / f"{slug}.img").exists():
                slug = f"{base_slug}-{n}"
                n += 1
            base_img = bdir / f"{slug}.img"
            old_base = meta.get("base") or ""
            cdrom = meta.get("cdrom") or ""
            if old_base:
                ob, osize = self.base_path(old_base)
                if ob is None:
                    raise ValueError("Базовый образ не найден")
                tmp = bdir / f".{slug}.img.tmp"
                try:
                    self._sparse_copy(ob, tmp)
                    delta = cdir / SSD_DELTA
                    bmap = cdir / SSD_BITMAP
                    if delta.is_file() and bmap.is_file():
                        bits = bmap.read_bytes()
                        with open(delta, "rb") as df, open(tmp, "r+b") as tf:
                            dfd = df.fileno()
                            tfd = tf.fileno()
                            for bi, byte in enumerate(bits):
                                if not byte:
                                    continue
                                for bit in range(8):
                                    if byte & (1 << bit):
                                        blk = bi * 8 + bit
                                        off = blk * SSD_BLOCK
                                        if off >= osize:
                                            break
                                        blen = min(SSD_BLOCK, osize - off)
                                        chunk = os.pread(dfd, blen, off)
                                        if chunk:
                                            os.pwrite(tfd, chunk, off)
                    os.replace(tmp, base_img)
                finally:
                    try:
                        if tmp.exists():
                            tmp.unlink()
                    except OSError:
                        pass
                size = osize
                self._ensure_cow_files_locked(mac, slug, size, cdrom)
            else:
                raw = cdir / SSD_IMAGE
                if not raw.is_file():
                    raise ValueError("Файл SSD не найден")
                size = meta.get("size") or raw.stat().st_size
                os.replace(raw, base_img)
                self._ensure_cow_files_locked(mac, slug, int(size), cdrom)
            bmeta = {"slug": slug, "name": display, "size": int(size), "created": time.time()}
            (bdir / f"{slug}.json").write_text(json.dumps(bmeta, ensure_ascii=False), encoding="utf-8")
        self.app.add_log("system", f"TempOS SSD: создан золотой образ «{display}» ({slug}) из {mac}")
        return {"slug": slug, "name": display, "size": int(size), "attached": 1}

    def attach_base(self, mac_raw: str, slug: str) -> dict:
        mac = norm_mac(mac_raw)
        slug = re.sub(r"[^a-z0-9_-]", "", (slug or "").lower())
        if not slug:
            raise ValueError("Не указан эталонный образ")
        bp, size = self.base_path(slug)
        if bp is None:
            raise ValueError("Эталонный образ не найден")
        with self._lock:
            old = self._read_ssd_meta_locked(mac) or {}
            cdrom = old.get("cdrom") or ""
            self._ensure_cow_files_locked(mac, slug, size, cdrom)
        self.app.add_log("system", f"TempOS SSD: {mac} сброшен к эталону «{slug}»")
        return {"mac": mac, "base": slug, "size": size}

    def delete_base(self, slug: str) -> str:
        slug = re.sub(r"[^a-z0-9_-]", "", (slug or "").lower())
        bp, _ = self.base_path(slug)
        if bp is None:
            raise ValueError("Эталонный образ не найден")
        with self._lock:
            if self.dir.is_dir():
                for child in self.dir.iterdir():
                    if not child.is_dir() or not MAC_RE.match(child.name):
                        continue
                    try:
                        md = json.loads((child / SSD_META).read_text(encoding="utf-8"))
                    except Exception:
                        continue
                    if md.get("base") == slug:
                        raise ValueError("Эталон используется компьютером " + child.name + " — сначала переведите его на другой образ")
            try:
                bp.unlink()
            except OSError:
                pass
            try:
                (self._base_dir() / f"{slug}.json").unlink()
            except OSError:
                pass
        self.app.add_log("system", f"TempOS SSD: золотой образ {slug} удалён")
        return slug

    def iso_path(self, name: str) -> Path | None:
        name = str(name or "").strip()
        if not name or "/" in name or "\\" in name or name in (".", ".."):
            return None
        try:
            p = (Path(self.app.tftp_root) / name)
            return p if p.is_file() else None
        except Exception:
            return None

    def set_ssd_cdrom(self, mac_raw: str, iso: str) -> dict:
        mac = norm_mac(mac_raw)
        iso = str(iso or "").strip()
        if iso and self.iso_path(iso) is None:
            raise ValueError("ISO-файл не найден в TFTP-корне")
        with self._lock:
            meta = self._read_ssd_meta_locked(mac)
            if meta is None:
                self.ensure_ssd_locked(mac)
                meta = self._read_ssd_meta_locked(mac) or {"size": self.parse_size(self._ssd_default_size()), "base": "", "cdrom": ""}
            meta["cdrom"] = iso
            self._write_ssd_meta_locked(mac, meta)
        self.app.add_log("system", f"TempOS SSD: для {mac} виртуальный CD-ROM = {iso or 'выключен'}")
        return {"mac": mac, "cdrom": iso}

    def ssd_clients(self) -> list[dict]:
        out = []
        if not self.dir.is_dir():
            return out
        try:
            children = sorted(self.dir.iterdir(), key=lambda p: p.stat().st_mtime if p.exists() else 0, reverse=True)
        except OSError:
            return out
        for child in children:
            if not child.is_dir() or not MAC_RE.match(child.name):
                continue
            meta = self._read_ssd_meta_locked(child.name) or {}
            base = meta.get("base") or ""
            raw = child / SSD_IMAGE
            delta = child / SSD_DELTA
            if base and self.base_path(base)[0] is not None:
                kind = "cow"
                logical = int(meta.get("size") or self.base_path(base)[1])
                used = delta.stat().st_blocks * 512 if delta.is_file() else 0
                mtime = delta.stat().st_mtime if delta.is_file() else (raw.stat().st_mtime if raw.is_file() else 0)
            elif raw.is_file():
                kind = "raw"
                logical = int(meta.get("size") or raw.stat().st_size)
                used = raw.stat().st_blocks * 512
                mtime = raw.stat().st_mtime
            else:
                continue
            size_label = next((x for x in SSD_SIZES if self.parse_size(x) == logical), f"{logical // (1024 ** 3)}G")
            out.append({
                "mac": child.name,
                "iqn": self.ssd_iqn(child.name),
                "size": logical,
                "size_label": size_label,
                "used": used,
                "mtime": mtime,
                "kind": kind,
                "base": base,
                "cdrom": meta.get("cdrom") or "",
                "sizes": list(SSD_SIZES),
            })
        return out

    def reset_ssd(self, mac_raw: str) -> str:
        mac = norm_mac(mac_raw)
        with self._lock:
            cdir = self.dir / mac
            for name in (SSD_IMAGE, SSD_IMAGE + ".tmp", SSD_DELTA, SSD_BITMAP, SSD_META, SSD_META + ".tmp"):
                f = cdir / name
                try:
                    if f.is_file():
                        f.unlink()
                except OSError:
                    pass
        try:
            self.app.add_log("system", f"TempOS SSD: сетевой SSD для {mac} удалён")
        except Exception:
            pass
        return mac

    def ssd_info(self, mac_raw: str, portal_host: str | None = None, port: int = 3260) -> dict:
        mac = norm_mac(mac_raw)
        path, size = self.ensure_ssd(mac)
        ip = ""
        if portal_host:
            try:
                ip = str(ipaddress.ip_address(str(portal_host).strip()))
            except ValueError:
                ip = ""
        if not ip:
            ip = self.app.server_ip() or "192.168.100.1"
        return {
            "mac": mac,
            "iqn": self.ssd_iqn(mac),
            "portal": f"{ip}:{int(port)}",
            "lun": 0,
            "size": size,
            "path": str(path),
        }

    # ------------------------------------------------------------------
    # ephemeral cloud SSD (auto-wiped after TTL, default 1 hour)
    # ------------------------------------------------------------------
    def _cloud_meta_path(self, mac: str) -> Path:
        return self.dir / mac / CLOUD_META

    def cloud_meta(self, mac_raw: str) -> dict | None:
        try:
            mac = norm_mac(mac_raw)
        except ValueError:
            return None
        mp = self._cloud_meta_path(mac)
        try:
            if not mp.is_file():
                return None
            data = json.loads(mp.read_text(encoding="utf-8"))
            if not isinstance(data, dict):
                return None
            created = float(data.get("created", 0))
            expires = float(data.get("expires", 0))
            if created <= 0 or expires <= 0:
                return None
            data["mac"] = mac
            data["created"] = created
            data["expires"] = expires
            return data
        except Exception:
            return None

    def cloud_wiped_files(self, mac: str, include_overlay: bool = True) -> list[Path]:
        cdir = self.dir / mac
        names = [CLOUD_IMAGE, CLOUD_META, CLOUD_IMAGE + ".tmp"]
        if include_overlay:
            names += [CLOUD_OVERLAY_IMAGE, CLOUD_OVERLAY_IMAGE + ".tmp"]
        out = []
        for n in names:
            f = cdir / n
            if f.exists() or f.is_symlink():
                out.append(f)
        return out

    def _wipe_cloud_locked(self, mac: str, include_overlay: bool = True) -> None:
        for f in self.cloud_wiped_files(mac, include_overlay):
            try:
                if f.is_dir() and not f.is_symlink():
                    shutil.rmtree(f, ignore_errors=True)
                else:
                    f.unlink()
            except OSError:
                pass

    def wipe_cloud(self, mac_raw: str) -> str:
        mac = norm_mac(mac_raw)
        with self._lock:
            self._wipe_cloud_locked(mac)
        try:
            self.app.add_log("system", f"TempOS Облако: данные для {mac} стёрты")
        except Exception:
            pass
        return mac

    def cloud_expired(self, mac_raw: str) -> bool:
        mac = norm_mac(mac_raw)
        meta = self.cloud_meta(mac)
        if not meta:
            return True
        return time.time() >= meta["expires"]

    def _create_cloud_image_locked(self, mac: str, ttl: int | None = None) -> tuple[Path, int, dict]:
        if ttl is None:
            ttl = self._cloud_ttl()
        ttl = max(10, min(int(ttl), 24 * 3600))
        cdir = self.dir / mac
        cdir.mkdir(parents=True, exist_ok=True)
        try:
            os.chmod(cdir, 0o755)
        except OSError:
            pass
        # Wipe leftovers of an old cloud image, but keep the just-created
        # overlay-cloud.img (prepare runs before /tempos/cloud during boot).
        self._wipe_cloud_locked(mac, include_overlay=False)
        img = cdir / CLOUD_IMAGE
        tmp = cdir / (CLOUD_IMAGE + ".tmp")
        try:
            r = subprocess.run(
                [self._mke2fs_bin(), "-q", "-t", "ext4", "-F",
                 "-L", SSD_LABEL,
                 "-E", "lazy_itable_init=1,lazy_journal_init=1",
                 str(tmp), SSD_SIZE],
                stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, timeout=120,
            )
            if r.returncode != 0:
                raise RuntimeError((r.stderr or r.stdout or "mke2fs failed").strip())
            os.chmod(tmp, 0o644)
            os.replace(tmp, img)
        finally:
            try:
                if tmp.exists():
                    tmp.unlink()
            except OSError:
                pass
        now = time.time()
        meta = {"mac": mac, "created": now, "expires": now + ttl, "ttl": ttl}
        mp = cdir / CLOUD_META
        tmpm = cdir / (CLOUD_META + ".tmp")
        tmpm.write_text(json.dumps(meta), encoding="utf-8")
        os.chmod(tmpm, 0o644)
        os.replace(tmpm, mp)
        try:
            self.app.add_log("system", f"TempOS Облако: создан временный SSD для {mac} — вся система будет стёрта через {ttl // 60} мин.")
        except Exception:
            pass
        return img, img.stat().st_size, meta

    def ensure_cloud_ssd_locked(self, mac: str, ttl: int | None = None) -> tuple[Path, int, dict]:
        img = self.dir / mac / CLOUD_IMAGE
        meta = self.cloud_meta(mac)
        if img.is_file() and meta and time.time() < meta["expires"]:
            return img, img.stat().st_size, meta
        return self._create_cloud_image_locked(mac, ttl)

    def ensure_cloud_ssd(self, mac_raw: str, ttl: int | None = None) -> tuple[Path, int, dict]:
        mac = norm_mac(mac_raw)
        with self._lock:
            return self.ensure_cloud_ssd_locked(mac, ttl)

    def cloud_info(self, mac_raw: str, portal_host: str | None = None, port: int = 3260) -> dict:
        mac = norm_mac(mac_raw)
        path, size, meta = self.ensure_cloud_ssd(mac)
        ip = ""
        if portal_host:
            try:
                ip = str(ipaddress.ip_address(str(portal_host).strip()))
            except ValueError:
                ip = ""
        if not ip:
            ip = self.app.server_ip() or "192.168.100.1"
        return {
            "mac": mac,
            "iqn": self.cloud_iqn(mac),
            "portal": f"{ip}:{int(port)}",
            "lun": 0,
            "size": size,
            "path": str(path),
            "created": meta["created"],
            "expires": meta["expires"],
            "ttl": meta.get("ttl", self._cloud_ttl()),
        }

    def cloud_clients(self) -> list[dict]:
        out = []
        if not self.dir.is_dir():
            return out
        now = time.time()
        for child in sorted(self.dir.iterdir(), key=lambda p: p.stat().st_mtime if p.exists() else 0, reverse=True):
            if not child.is_dir() or not MAC_RE.match(child.name):
                continue
            meta = self.cloud_meta(child.name)
            img = child / CLOUD_IMAGE
            if not meta or not img.is_file():
                continue
            try:
                st = img.stat()
            except OSError:
                continue
            out.append({
                "mac": child.name,
                "iqn": self.cloud_iqn(child.name),
                "size": st.st_size,
                "used": st.st_blocks * 512,
                "mtime": st.st_mtime,
                "created": meta["created"],
                "expires": meta["expires"],
                "ttl": meta.get("ttl", self._cloud_ttl()),
                "remaining": max(0, int(meta["expires"] - now)),
                "expired": now >= meta["expires"],
            })
        return out

    def reap_cloud(self) -> list[str]:
        """Wipe expired cloud disks (called periodically by the app)."""
        wiped: list[str] = []
        if not self.dir.is_dir():
            return wiped
        now = time.time()
        with self._lock:
            try:
                children = list(self.dir.iterdir())
            except OSError:
                return wiped
            for child in children:
                if not child.is_dir() or not MAC_RE.match(child.name):
                    continue
                mp = child / CLOUD_META
                if not mp.is_file():
                    continue
                try:
                    data = json.loads(mp.read_text(encoding="utf-8"))
                    exp = float(data.get("expires", 0))
                except Exception:
                    exp = 0
                if exp <= now:
                    self._wipe_cloud_locked(child.name)
                    wiped.append(child.name)
        return wiped

    def clients(self) -> list[dict]:
        out = []
        if not self.dir.is_dir():
            return out
        for child in sorted(self.dir.iterdir(), key=lambda p: p.stat().st_mtime if p.exists() else 0, reverse=True):
            if not child.is_dir() or not MAC_RE.match(child.name):
                continue
            try:
                images = sorted(child.iterdir())
            except OSError:
                continue
            for img in images:
                if not img.is_file():
                    continue
                if img.name == OVERLAY_IMAGE:
                    profile = ""
                elif img.name.startswith("overlay-") and img.name.endswith(".img"):
                    profile = img.name[len("overlay-"):-4]
                else:
                    continue
                try:
                    st = img.stat()
                except OSError:
                    continue
                out.append({
                    "mac": child.name,
                    "profile": profile,
                    "image": img.name,
                    "size": st.st_size,
                    "used": st.st_blocks * 512,
                    "mtime": st.st_mtime,
                })
        return out

    def reset(self, mac_raw: str) -> str:
        mac = norm_mac(mac_raw)
        with self._lock:
            cdir = self.dir / mac
            if cdir.is_dir():
                for f in list(cdir.iterdir()):
                    if f.is_file() and (f.name == OVERLAY_IMAGE or (f.name.startswith("overlay-") and f.name.endswith(".img")) or f.name.endswith(".tmp")):
                        try:
                            f.unlink()
                        except OSError:
                            pass
        try:
            self.app.add_log("system", f"TempOS: образы overlay для {mac} удалены")
        except Exception:
            pass
        return mac

    def snapshot(self) -> dict:
        return {
            "export_dir": str(self.dir),
            "export_ok": self.export_ok,
            "export_error": self.export_error,
            "subnets": self._subnets(),
            "overlay_size": OVERLAY_SIZE,
            "clients": self.clients(),
            "ssd_size": SSD_SIZE,
            "ssd_default_size": self._ssd_default_size(),
            "ssd_sizes": list(SSD_SIZES),
            "bases": self.bases(),
            "ssds": self.ssd_clients(),
            "cloud_ttl": self._cloud_ttl(),
            "clouds": self.cloud_clients(),
        }
