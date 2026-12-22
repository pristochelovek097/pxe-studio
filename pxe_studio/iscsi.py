"""Minimal iSCSI target exporting one virtual "network SSD" per client MAC.

Pure Python 3 (stdlib only).  Exports raw disk images from
``<data>/tempos/<mac>/ssd.img`` as iSCSI targets named
``iqn.2026-12.pxe-studio:<mac>`` on TCP port 3260.  The initiator (iPXE, Linux
open-iscsi, Windows iSCSI initiator, ...) sees an ordinary SCSI disk; all reads
and writes go to the image stored on the PXE Studio server.

Implemented SCSI commands: TEST UNIT READY, INQUIRY (+VPD), REPORT LUNS,
READ CAPACITY(10/16), MODE SENSE(6/10), REQUEST SENSE, READ(6/10/16),
WRITE(6/10/16), SYNCHRONIZE CACHE(10/16), UNMAP/WRITE SAME (accepted),
PREVENT ALLOW MEDIUM REMOVAL, START STOP UNIT, VERIFY.
"""

from __future__ import annotations

import hashlib
import hmac
import os
import re
import socket
import struct
import threading
import time
from pathlib import Path

# iSCSI opcodes (low 6 bits)
OP_NOP_OUT = 0x00
OP_SCSI_CMD = 0x01
OP_TMFUNC = 0x02
OP_LOGIN = 0x03
OP_TEXT = 0x04
OP_SCSI_DATA_OUT = 0x05
OP_LOGOUT = 0x06

OP_NOP_IN = 0x20
OP_SCSI_RSP = 0x21
OP_TMFUNC_RSP = 0x22
OP_LOGIN_RSP = 0x23
OP_TEXT_RSP = 0x24
OP_SCSI_DATA_IN = 0x25
OP_LOGOUT_RSP = 0x26
OP_R2T = 0x31
OP_REJECT = 0x3f

RESERVED_TAG = 0xFFFFFFFF
SECTOR = 512

# SCSI status codes
SAM_GOOD = 0x00
SAM_CHECK_CONDITION = 0x02


def _bhs() -> bytearray:
    return bytearray(48)


def _set_dlen(b: bytearray, n: int) -> None:
    b[5] = (n >> 16) & 0xFF
    b[6] = (n >> 8) & 0xFF
    b[7] = n & 0xFF


def _put32(b: bytearray, off: int, v: int) -> None:
    struct.pack_into(">I", b, off, v & 0xFFFFFFFF)


def _put64(b: bytearray, off: int, v: int) -> None:
    struct.pack_into(">Q", b, off, v & 0xFFFFFFFFFFFFFFFF)


def _norm_hex(s: str) -> str:
    return re.sub(r"[^0-9a-f]", "", s.lower())


def parse_login_text(data: bytes) -> dict[str, str]:
    out: dict[str, str] = {}
    for part in data.split(b"\x00"):
        if not part or b"=" not in part:
            continue
        k, v = part.split(b"=", 1)
        try:
            out[k.decode("utf-8", "replace").strip()] = v.decode("utf-8", "replace").strip()
        except Exception:
            pass
    return out


# ---------------------------------------------------------------------------
# Disk backends (raw / read-only CD / copy-on-write over a golden base)
# ---------------------------------------------------------------------------

class RawDisk:
    def __init__(self, path: str, size: int | None = None, readonly: bool = False):
        self.path = path
        self.readonly = readonly
        self.fd = os.open(path, os.O_RDONLY if readonly else os.O_RDWR)
        self.size = int(size) if size is not None else os.fstat(self.fd).st_size
        self.kind = "cdrom" if readonly else "raw"

    def read(self, offset: int, length: int) -> bytes:
        if offset >= self.size or length <= 0:
            return b"\x00" * max(0, length)
        length = min(length, self.size - offset)
        data = os.pread(self.fd, length, offset)
        if len(data) < length:
            data += b"\x00" * (length - len(data))
        return data

    def write(self, offset: int, data: bytes) -> bool:
        if self.readonly:
            return False
        if offset >= self.size:
            return False
        data = data[:max(0, self.size - offset)]
        try:
            written = 0
            while written < len(data):
                n = os.pwrite(self.fd, data[written:written + 1024 * 1024], offset + written)
                if n <= 0:
                    return False
                written += n
            return True
        except OSError:
            return False

    def fsync(self) -> None:
        if not self.readonly:
            try:
                os.fsync(self.fd)
            except OSError:
                pass

    def close(self) -> None:
        try:
            os.close(self.fd)
        except OSError:
            pass


class ReadOnlyDisk(RawDisk):
    def __init__(self, path: str, size: int | None = None):
        super().__init__(path, size=size, readonly=True)


class CowDisk:
    """Copy-on-write sparse delta over a read-only golden base image.

    Blocks are 64 KiB.  ``bitmap`` stores one bit per block (1 = block lives
    in the delta file), ``delta`` is a sparse file with the same logical size
    as the base image.  Unmodified blocks are read directly from the base.
    """

    BLOCK = 65536

    def __init__(self, base_path: str, delta_path: str, bitmap_path: str, size: int):
        self.base_path = base_path
        self.delta_path = delta_path
        self.bitmap_path = bitmap_path
        self.kind = "cow"
        self.base_fd = os.open(base_path, os.O_RDONLY)
        self.delta_fd = os.open(delta_path, os.O_RDWR | os.O_CREAT, 0o644)
        self.size = int(size) if size else os.fstat(self.base_fd).st_size
        try:
            if os.fstat(self.delta_fd).st_size < self.size:
                os.ftruncate(self.delta_fd, self.size)
        except OSError:
            pass
        self.blocks = (self.size + self.BLOCK - 1) // self.BLOCK
        self.map_len = (self.blocks + 7) // 8
        self.map_fd = os.open(bitmap_path, os.O_RDWR | os.O_CREAT, 0o644)
        raw = b""
        try:
            raw = os.pread(self.map_fd, self.map_len, 0)
        except OSError:
            raw = b""
        if len(raw) < self.map_len:
            raw = raw + b"\x00" * (self.map_len - len(raw))
        self.bitmap = bytearray(raw[:self.map_len])
        self._lock = threading.Lock()

    def _test(self, block: int) -> bool:
        return bool(self.bitmap[block >> 3] & (1 << (block & 7)))

    def _set(self, block: int) -> None:
        self.bitmap[block >> 3] |= (1 << (block & 7))

    def _save_bitmap(self) -> None:
        try:
            os.pwrite(self.map_fd, bytes(self.bitmap), 0)
        except OSError:
            pass

    def read(self, offset: int, length: int) -> bytes:
        if offset >= self.size or length <= 0:
            return b"\x00" * max(0, length)
        length = min(length, self.size - offset)
        out = bytearray()
        pos = offset
        end = offset + length
        with self._lock:
            while pos < end:
                blk = pos // self.BLOCK
                boff = pos % self.BLOCK
                chunk = min(self.BLOCK - boff, end - pos)
                if self._test(blk):
                    data = os.pread(self.delta_fd, chunk, pos)
                else:
                    data = os.pread(self.base_fd, chunk, pos)
                if len(data) < chunk:
                    data += b"\x00" * (chunk - len(data))
                out += data
                pos += chunk
        return bytes(out)

    def write(self, offset: int, data: bytes) -> bool:
        if offset >= self.size:
            return False
        data = data[:max(0, self.size - offset)]
        if not data:
            return True
        try:
            with self._lock:
                pos = offset
                idx = 0
                end = offset + len(data)
                while pos < end:
                    blk = pos // self.BLOCK
                    boff = pos % self.BLOCK
                    chunk = min(self.BLOCK - boff, end - pos)
                    if not self._test(blk):
                        # copy whole base block to delta before modifying it
                        block_off = blk * self.BLOCK
                        blen = min(self.BLOCK, self.size - block_off)
                        base_data = os.pread(self.base_fd, blen, block_off)
                        if len(base_data) < blen:
                            base_data += b"\x00" * (blen - len(base_data))
                        os.pwrite(self.delta_fd, base_data, block_off)
                        self._set(blk)
                    os.pwrite(self.delta_fd, data[idx:idx + chunk], pos)
                    pos += chunk
                    idx += chunk
                self._save_bitmap()
            return True
        except OSError:
            return False

    def fsync(self) -> None:
        try:
            os.fsync(self.delta_fd)
            self._save_bitmap()
            os.fsync(self.map_fd)
        except OSError:
            pass

    def close(self) -> None:
        for fd in (getattr(self, "base_fd", None), getattr(self, "delta_fd", None), getattr(self, "map_fd", None)):
            if fd is not None:
                try:
                    os.close(fd)
                except OSError:
                    pass
        self.base_fd = self.delta_fd = self.map_fd = None


class IscsiConnection:
    def __init__(self, sock: socket.socket, server: "IscsiTargetServer", addr):
        self.sock = sock
        self.server = server
        self.addr = addr
        self.mac = ""
        self.iqn = ""
        self.disk_path: str | None = None
        self.disk_size = 0
        self.disk_fd: int | None = None
        self.disks: dict[int, object] = {}
        self.disk = None
        self.active_disk = None
        self.active_lun = 0
        self.chap_challenge: bytes | None = None
        self.chap_id = 0
        self.chap_done = False
        self.chap_pending = False
        self.login_target = ""
        self.login_initiator = ""
        self.statsn = 1
        self.exp_cmdsn = 0
        self.max_cmdsn = 16
        self.max_xmit = 262144
        self.max_recv = 262144
        self.first_burst = 262144
        self.max_burst = 262144
        self.immediate_data = True
        self.initial_r2t = False
        self.pending_write = None
        self.r2t_ttt = 1
        self.closed = False
        self.cloud = False
        self.last_error = ""
        self.debug = bool(getattr(server, 'debug', False))

    # -- low level ------------------------------------------------------
    def _recv_exact(self, n: int) -> bytes:
        buf = b""
        while len(buf) < n:
            chunk = self.sock.recv(n - len(buf))
            if not chunk:
                raise EOFError("connection closed")
            buf += chunk
        return buf

    def _read_pdu(self):
        hdr = self._recv_exact(48)
        ahs_len = hdr[4] * 4
        dlen = (hdr[5] << 16) | (hdr[6] << 8) | hdr[7]
        ahs = self._recv_exact(ahs_len) if ahs_len else b""
        pad = (-dlen) & 3
        data = self._recv_exact(dlen) if dlen else b""
        if pad:
            self._recv_exact(pad)
        return bytes(hdr), ahs, data

    def _send(self, hdr: bytearray, data: bytes = b"") -> None:
        if data:
            _set_dlen(hdr, len(data))
        pad = (-len(data)) & 3
        self.sock.sendall(bytes(hdr) + data + b"\x00" * pad)

    # -- login ----------------------------------------------------------
    def _negotiate(self, offered: dict[str, str]) -> list[str]:
        """Return key=value strings (without trailing NUL) for login response."""
        keys: list[str] = []

        def choose_from(key: str, mode: str, default: str, limit: int | None = None) -> str:
            raw = offered.get(key)
            if raw is None:
                return default
            vals = [v.strip() for v in raw.split(",") if v.strip()]
            if mode == "none":
                sel = "None" if "None" in vals else vals[0]
            elif mode == "yes":
                sel = "Yes" if "Yes" in vals else vals[0]
            elif mode == "no":
                sel = "No" if "No" in vals else vals[0]
            else:
                ints = []
                for v in vals:
                    try:
                        ints.append(int(v))
                    except ValueError:
                        pass
                if not ints:
                    sel = default
                else:
                    sel = str(min(ints))
                    if limit is not None:
                        sel = str(min(int(sel), limit))
            return sel

        for key in offered:
            if key in ("HeaderDigest",):
                keys.append(f"HeaderDigest={choose_from(key, 'none', 'None')}")
            elif key in ("DataDigest",):
                keys.append(f"DataDigest={choose_from(key, 'none', 'None')}")
            elif key == "InitialR2T":
                v = choose_from(key, "no", "No")
                self.initial_r2t = (v == "Yes")
                keys.append(f"InitialR2T={v}")
            elif key == "ImmediateData":
                v = choose_from(key, "yes", "Yes")
                self.immediate_data = (v == "Yes")
                keys.append(f"ImmediateData={v}")
            elif key == "MaxBurstLength":
                v = choose_from(key, "int", "262144", 262144)
                self.max_burst = int(v)
                keys.append(f"MaxBurstLength={v}")
            elif key == "FirstBurstLength":
                v = choose_from(key, "int", "262144", 262144)
                self.first_burst = int(v)
                keys.append(f"FirstBurstLength={v}")
            elif key == "DefaultTime2Wait":
                keys.append("DefaultTime2Wait=2")
            elif key == "DefaultTime2Retain":
                keys.append("DefaultTime2Retain=0")
            elif key == "MaxOutstandingR2T":
                keys.append("MaxOutstandingR2T=1")
            elif key == "ErrorRecoveryLevel":
                keys.append("ErrorRecoveryLevel=0")
            elif key == "MaxConnections":
                keys.append("MaxConnections=1")
            elif key == "MaxRecvDataSegmentLength":
                try:
                    self.max_xmit = max(8192, min(262144, int(offered[key])))
                except ValueError:
                    self.max_xmit = 262144
                keys.append("MaxRecvDataSegmentLength=262144")
            elif key == "DataPDUInOrder":
                keys.append("DataPDUInOrder=Yes")
            elif key == "DataSequenceInOrder":
                keys.append("DataSequenceInOrder=Yes")
            elif key in ("IFMarker", "OFMarker"):
                keys.append(f"{key}=No")
            elif key == "RDMAExtensions":
                keys.append("RDMAExtensions=No")
        if "MaxRecvDataSegmentLength" not in offered:
            keys.append("MaxRecvDataSegmentLength=262144")
        keys.append("TargetPortalGroupTag=1")
        return keys

    def _login_rsp(self, req: bytes, data_keys: list[str], *, tsih: int = 1,
                   success: bool = True, status: tuple[int, int] = (0, 0),
                   flags: int | None = None) -> None:
        b = _bhs()
        b[0] = OP_LOGIN_RSP
        csg = (req[1] & 0x0C)
        nsg = (req[1] & 0x03) or 0x01
        if flags is not None:
            b[1] = flags
        elif success:
            b[1] = csg | nsg | 0x80
        else:
            b[1] = csg
        b[2] = 0
        b[3] = 0
        b[8:14] = req[8:14]
        struct.pack_into(">H", b, 14, tsih)
        b[16:20] = req[16:20]
        _put32(b, 24, self.statsn)
        self.statsn += 1
        cmdsn = struct.unpack_from(">I", req, 24)[0]
        self.exp_cmdsn = cmdsn
        self.max_cmdsn = cmdsn + 16
        _put32(b, 28, self.exp_cmdsn)
        _put32(b, 32, self.max_cmdsn)
        b[36], b[37] = status if not success else (0, 0)
        data = b""
        for kv in data_keys:
            data += kv.encode("utf-8") + b"\x00"
        self._send(b, data)

    def _finish_login(self) -> None:
        self.exp_cmdsn = (self.exp_cmdsn + 1) & 0xFFFFFFFF
        self.max_cmdsn = (self.exp_cmdsn + 16) & 0xFFFFFFFF

    def _handle_login(self, req: bytes, data: bytes) -> bool:
        text = parse_login_text(data)
        session_type = text.get("SessionType", "Normal")
        target = text.get("TargetName", "") or self.login_target
        if target:
            self.login_target = target
        if text.get("InitiatorName"):
            self.login_initiator = text["InitiatorName"]
        if session_type == "Discovery":
            self.iqn = ""
            self._login_rsp(req, ["TargetPortalGroupTag=1"], tsih=0)
            return True
        # Optional CHAP authentication (one-way: initiator proves knowledge of
        # the shared secret before the operational stage).
        cfg = {}
        try:
            cfg = self.server.manager.app.config or {}
        except Exception:
            cfg = {}
        secret = str(cfg.get("iscsi_chap_secret") or "")
        chap_user = str(cfg.get("iscsi_chap_user") or "tempos")
        csg = (req[1] & 0x0C) >> 2
        if secret:
            if csg == 0:
                if "CHAP_N" in text and "CHAP_R" in text:
                    user = text.get("CHAP_N", "")
                    resp = text.get("CHAP_R", "").strip().lower()
                    if resp.startswith("0x"):
                        resp = resp[2:]
                    if self.chap_challenge is not None:
                        expected = hashlib.md5(
                            bytes([self.chap_id & 0xFF]) + secret.encode("utf-8") + self.chap_challenge
                        ).hexdigest()
                    else:
                        expected = ""
                    if user == chap_user and expected and hmac.compare_digest(resp, expected):
                        self.chap_done = True
                        nsg = (req[1] & 0x03) or 0x01
                        self._login_rsp(req, ["TargetPortalGroupTag=1"],
                                        flags=(req[1] & 0x0C) | nsg | 0x80)
                        if nsg == 3:
                            self._finish_login()
                        return True
                    self.last_error = f"CHAP auth failed for user {user!r}"
                    self._login_rsp(req, [], success=False, status=(2, 1))
                    return False
                # First security-stage request: send CHAP challenge
                self.chap_id = int.from_bytes(os.urandom(1), "big") or 1
                self.chap_challenge = os.urandom(16)
                keys = [
                    "AuthMethod=CHAP",
                    "CHAP_A=5",
                    f"CHAP_I={self.chap_id}",
                    f"CHAP_C=0x{self.chap_challenge.hex()}",
                    "TargetPortalGroupTag=1",
                ]
                self._login_rsp(req, keys, flags=(0x00 << 2))
                return True
            if not self.chap_done:
                self.last_error = "CHAP required"
                self._login_rsp(req, [], success=False, status=(2, 1))
                return False
        parsed = self.server.manager.parse_target_name(target)
        if not parsed:
            self.last_error = f"unknown target {target!r}"
            self._login_rsp(req, [], success=False, status=(2, 3))
            return False
        mac, cloud = parsed
        if cloud:
            path, size, _meta = self.server.manager.ensure_cloud_ssd(mac)
            iqn = self.server.manager.cloud_iqn(mac)
            self.cloud = True
        else:
            path, size = self.server.manager.ensure_ssd(mac)
            iqn = self.server.manager.ssd_iqn(mac)
        self.mac = mac
        self.iqn = iqn
        self.disk_path = str(path)
        self.disk_size = size
        self.disks = {}
        try:
            md = self.server.manager
            meta = md.ssd_meta(mac) if not cloud else {}
            base_slug = (meta or {}).get("base") or ""
            cdir = os.path.dirname(str(path))
            cow = None
            if base_slug:
                bp, bsize = md.base_path(base_slug)
                if bp is not None:
                    cow = CowDisk(str(bp), os.path.join(cdir, "ssd.delta"),
                                  os.path.join(cdir, "ssd.delta.map"), bsize)
                    self.disk_size = bsize
            if cow is not None:
                self.disks[0] = cow
            else:
                self.disks[0] = RawDisk(str(path), self.disk_size)
            # LUN 1: optional read-only virtual CD-ROM with an ISO image
            cd_name = (meta or {}).get("cdrom") or ""
            if cd_name and not cloud:
                iso = md.iso_path(cd_name)
                if iso is not None:
                    isize = os.path.getsize(str(iso))
                    isize = ((isize + 511) // 512) * 512
                    self.disks[1] = ReadOnlyDisk(str(iso), isize)
        except Exception as e:  # noqa: BLE001
            self.last_error = f"disk open failed: {e}"
            self._login_rsp(req, [], success=False, status=(3, 0))
            return False
        self.disk = self.disks.get(0)
        keys = self._negotiate(text)
        if self.debug:
            print('[iscsi] login target', target, 'keys', keys, flush=True)
        self._login_rsp(req, keys, tsih=1)
        try:
            kind = "TempOS Облако SSD" if cloud else "TempOS SSD"
            self.server.manager.app.add_log("system", f"{kind}: iSCSI-сессия {target} от {self.addr[0]}")
        except Exception:
            pass
        return True

    # -- helpers --------------------------------------------------------
    def _exp_upd(self, cmdsn: int | None = None) -> None:
        if cmdsn is not None:
            self.exp_cmdsn = (cmdsn + 1) & 0xFFFFFFFF
        self.max_cmdsn = (self.exp_cmdsn + 16) & 0xFFFFFFFF

    def _scsi_response(self, req: bytes, itt: bytes, lun: bytes, status: int = SAM_GOOD,
                       sense: bytes | None = None) -> None:
        b = _bhs()
        b[0] = OP_SCSI_RSP
        b[1] = 0x80  # final
        b[2] = 0  # command completed at target
        b[3] = status
        b[8:16] = lun
        b[16:20] = itt
        _put32(b, 24, self.statsn)
        self.statsn += 1
        _put32(b, 28, self.exp_cmdsn)
        _put32(b, 32, self.max_cmdsn)
        data = b""
        if sense:
            data = struct.pack(">H", len(sense)) + sense
        self._send(b, data)

    def _check_condition(self, req: bytes, itt: bytes, lun: bytes, key: int = 0x05,
                         asc: int = 0x24, ascq: int = 0x00) -> None:
        sense = bytearray(18)
        sense[0] = 0x70
        sense[2] = key & 0x0F
        sense[7] = 10
        sense[12] = asc
        sense[13] = ascq
        self._scsi_response(req, itt, lun, SAM_CHECK_CONDITION, bytes(sense))

    def _data_in(self, req: bytes, itt: bytes, lun: bytes, data: bytes,
                 status: int | None = None) -> None:
        total = len(data)
        if total == 0:
            self._scsi_response(req, itt, lun, status or SAM_GOOD)
            return
        chunk_max = max(512, min(self.max_xmit, 262144))
        datasn = 0
        off = 0
        while off < total:
            chunk = data[off:off + chunk_max]
            final = (off + len(chunk) >= total)
            b = _bhs()
            b[0] = OP_SCSI_DATA_IN
            flags = 0
            if final:
                flags |= 0x80  # F
                if status is None or status == SAM_GOOD:
                    flags |= 0x01  # S (status valid)
                    b[3] = SAM_GOOD
                    _put32(b, 24, self.statsn)
                    self.statsn += 1
                else:
                    flags |= 0x01
                    b[3] = status
                    _put32(b, 24, self.statsn)
                    self.statsn += 1
            b[1] = flags
            b[8:16] = lun
            b[16:20] = itt
            _put32(b, 20, RESERVED_TAG)  # TTT
            _put32(b, 28, self.exp_cmdsn)
            _put32(b, 32, self.max_cmdsn)
            _put32(b, 36, datasn)
            _put32(b, 40, off)
            _put32(b, 44, 0)
            self._send(b, chunk)
            datasn += 1
            off += len(chunk)

    def _r2t(self, req: bytes, itt: bytes, lun: bytes, offset: int, length: int) -> None:
        b = _bhs()
        b[0] = OP_R2T
        b[1] = 0x80
        b[8:16] = lun
        b[16:20] = itt
        self.r2t_ttt = (self.r2t_ttt % 0xFFFFFFFE) + 1
        _put32(b, 20, self.r2t_ttt)
        _put32(b, 24, self.statsn)
        _put32(b, 28, self.exp_cmdsn)
        _put32(b, 32, self.max_cmdsn)
        _put32(b, 36, 0)
        _put32(b, 40, offset)
        _put32(b, 44, length)
        self._send(b)

    # -- SCSI -----------------------------------------------------------
    def _inquiry(self, cdb: bytes, alloc: int) -> bytes | None:
        evpd = bool(cdb[1] & 0x01)
        page = cdb[2]
        is_cd = getattr(self, "active_lun", 0) == 1
        serial = (f"PXESTUD-CD-{self.mac.upper()}" if is_cd else f"PXESTUD-{self.mac.upper()}").encode("ascii")
        if not evpd:
            data = bytearray(36)
            data[0] = 0x05 if is_cd else 0x00  # CD-ROM / direct access block device
            data[1] = 0x80 if is_cd else 0x00  # removable for CD
            data[2] = 0x05
            data[3] = 0x02
            data[4] = 31
            data[7] = 0x02
            data[8:16] = b"PXESTUD "
            data[16:32] = (b"TempOS NetISO   " if is_cd else b"TempOS NetSSD   ")[:16]
            data[32:36] = b"1.0 "
            return bytes(data[:alloc])
        if page == 0x00:
            pages = bytes([0x00, 0x80, 0x83, 0xB0, 0xB1])
            data = bytes([0x00, 0x00, 0x00, len(pages)]) + pages
            return data[:alloc]
        if page == 0x80:
            payload = serial[:20]
            data = bytes([0x00, 0x80, 0x00, len(payload)]) + payload
            return data[:alloc]
        if page == 0x83:
            # T10 vendor identification descriptor
            ident = (b"PXESTUD " + serial)[:20]
            desc = bytes([0x01, 0x03, 0x00, len(ident)]) + ident
            data = bytes([0x00, 0x83, 0x00, len(desc)]) + desc
            return data[:alloc]
        if page == 0xB0:
            payload = bytearray(60)
            struct.pack_into(">I", payload, 4, 0xFFFFFFFF)  # max compare/read/write length? keep sane
            struct.pack_into(">I", payload, 8, 0xFFFFFFFF)
            struct.pack_into(">I", payload, 12, 0xFFFFFFFF)
            struct.pack_into(">I", payload, 16, 0xFFFFFFFF)
            struct.pack_into(">I", payload, 20, 0xFFFFFFFF)
            data = bytes([0x00, 0xB0, 0x00, len(payload)]) + bytes(payload)
            return data[:alloc]
        if page == 0xB1:
            payload = bytearray(60)
            data = bytes([0x00, 0xB1, 0x00, len(payload)]) + bytes(payload)
            return data[:alloc]
        return None
    def _mode_sense(self, cdb: bytes, alloc: int, ten: bool) -> bytes:
        page_code = cdb[2] & 0x3F
        if ten:
            header = bytearray(8)
            header[1] = 0x00
            header[3] = 0  # longlba
            body = bytearray()
        else:
            header = bytearray(4)
            body = bytearray()
        # block descriptor (8 bytes for 6-byte, 8 for 10-byte short lba)
        bd = bytearray(8)
        nblocks = min(((self.active_disk.size if self.active_disk else 0) // SECTOR), 0xFFFFFF)
        bd[1:4] = nblocks.to_bytes(3, "big")
        bd[5:8] = SECTOR.to_bytes(3, "big")
        incl_bd = page_code not in (0x08, 0x0A, 0x2A, 0x3F) or True
        if ten:
            header[6] = len(bd) if incl_bd else 0
        else:
            header[3] = len(bd) if incl_bd else 0
        if incl_bd:
            body += bd
        pages = []
        if page_code in (0x08, 0x3F, 0x00, 0x2A):
            # caching page (0x08)
            cache = bytearray(20)
            cache[0] = 0x08
            cache[1] = 0x12
            pages.append(bytes(cache))
        if page_code in (0x3F, 0x2A):
            # control page (0x0A)
            ctrl = bytearray(12)
            ctrl[0] = 0x0A
            ctrl[1] = 0x0A
            pages.append(bytes(ctrl))
        body += b"".join(pages)
        if ten:
            total = len(header) + len(body)
            header[0:2] = struct.pack(">H", (total - 2) & 0xFFFF)
        else:
            total = len(header) + len(body)
            header[0] = (total - 1) & 0xFF
        data = bytes(header) + bytes(body)
        return data[:alloc]

    def _scsi_dispatch(self, cdb: bytes, alloc: int, write_data: bytes | None,
                       itt: bytes, lun: bytes) -> tuple[bytes | None, int, bytes | None]:
        """Return (data_in, status, sense). None data_in means no data stage."""
        op = cdb[0]
        disk_size = self.active_disk.size if self.active_disk is not None else 0
        max_lba = disk_size // SECTOR
        if op == 0x00:  # TEST UNIT READY
            return None, SAM_GOOD, None
        if op == 0x03:  # REQUEST SENSE
            sense = bytearray(18)
            sense[0] = 0x70
            sense[7] = 10
            return bytes(sense)[:alloc or 18], SAM_GOOD, None
        if op == 0x12:  # INQUIRY
            data = self._inquiry(cdb, alloc or 36)
            if data is None:
                return None, SAM_CHECK_CONDITION, b""
            return data, SAM_GOOD, None
        if op == 0xA0:  # REPORT LUNS
            data = bytearray(16)
            struct.pack_into(">I", data, 0, 8)
            struct.pack_into(">Q", data, 8, 0)
            return bytes(data)[:alloc or 16], SAM_GOOD, None
        if op == 0x25:  # READ CAPACITY(10)
            last = min(max_lba - 1, 0xFFFFFFFF) if max_lba else 0
            return struct.pack(">II", last, SECTOR), SAM_GOOD, None
        if op == 0x9E and ((cdb[1] & 0x1F) == 0x10):  # SERVICE ACTION IN(16) READ CAPACITY(16)
            last = max_lba - 1 if max_lba else 0
            data = bytearray(32)
            struct.pack_into(">Q", data, 0, last)
            struct.pack_into(">I", data, 8, SECTOR)
            return bytes(data), SAM_GOOD, None
        if op == 0x1A:
            return self._mode_sense(cdb, alloc or 192, False), SAM_GOOD, None
        if op == 0x5A:
            return self._mode_sense(cdb, alloc or 192, True), SAM_GOOD, None
        if op in (0x08, 0x28, 0x88):  # READ(6/10/16)
            if op == 0x08:
                lba = ((cdb[1] & 0x1F) << 16) | (cdb[2] << 8) | cdb[3]
                blocks = cdb[4] or 256
            elif op == 0x28:
                lba = struct.unpack_from(">I", cdb, 2)[0]
                blocks = struct.unpack_from(">H", cdb, 7)[0]
            else:
                lba = struct.unpack_from(">Q", cdb, 2)[0]
                blocks = struct.unpack_from(">I", cdb, 10)[0]
            length = blocks * SECTOR
            if lba > max_lba or lba + blocks > max_lba:
                return None, SAM_CHECK_CONDITION, b""
            if length == 0:
                return None, SAM_GOOD, None
            data = self.active_disk.read(lba * SECTOR, length)
            if len(data) < length:
                data += b"\x00" * (length - len(data))
            return data, SAM_GOOD, None
        if op in (0x0A, 0x2A, 0x8A):  # WRITE(6/10/16)
            if op == 0x0A:
                lba = ((cdb[1] & 0x1F) << 16) | (cdb[2] << 8) | cdb[3]
                blocks = cdb[4] or 256
            elif op == 0x2A:
                lba = struct.unpack_from(">I", cdb, 2)[0]
                blocks = struct.unpack_from(">H", cdb, 7)[0]
            else:
                lba = struct.unpack_from(">Q", cdb, 2)[0]
                blocks = struct.unpack_from(">I", cdb, 10)[0]
            length = blocks * SECTOR
            if lba > max_lba or lba + blocks > max_lba:
                return None, SAM_CHECK_CONDITION, b""
            data = write_data or b""
            if len(data) < length:
                data = data + b"\x00" * (length - len(data))
            written = 0
            while written < length:
                n = 0
                if self.active_disk.write(lba * SECTOR + written, data[written:min(written + 1024 * 1024, length)]):
                    n = min(1024 * 1024, length - written)
                if n <= 0:
                    return None, SAM_CHECK_CONDITION, b""
                written += n
            return None, SAM_GOOD, None
        if op in (0x35, 0x91):  # SYNCHRONIZE CACHE(10/16)
            try:
                if self.active_disk is not None:
                    self.active_disk.fsync()
            except Exception:
                pass
            return None, SAM_GOOD, None
        if op in (0x1E, 0x1B, 0x2F, 0x41, 0x93, 0x42, 0x89, 0x8E):
            # PREVENT ALLOW, START STOP, VERIFY, WRITE SAME, UNMAP, COMPARE...
            return None, SAM_GOOD, None
        return None, SAM_CHECK_CONDITION, b""

    def _cmd_lba_blocks(self, cdb: bytes):
        op = cdb[0]
        if op == 0x0A:
            lba = ((cdb[1] & 0x1F) << 16) | (cdb[2] << 8) | cdb[3]
            blocks = cdb[4] or 256
            return lba, blocks
        if op == 0x2A:
            return struct.unpack_from(">I", cdb, 2)[0], struct.unpack_from(">H", cdb, 7)[0]
        if op == 0x8A:
            return struct.unpack_from(">Q", cdb, 2)[0], struct.unpack_from(">I", cdb, 10)[0]
        if op == 0x41:
            return struct.unpack_from(">I", cdb, 2)[0], struct.unpack_from(">H", cdb, 7)[0]
        if op == 0x93:
            return struct.unpack_from(">Q", cdb, 2)[0], struct.unpack_from(">I", cdb, 10)[0]
        return 0, 0

    def _is_write_cmd(self, cdb: bytes) -> bool:
        return cdb[0] in (0x0A, 0x2A, 0x8A, 0x41, 0x93, 0x42, 0x89)

    def _finish_scsi(self, cdb: bytes, data_out: bytes | None, itt: bytes, lun: bytes,
                     alloc: int) -> None:
        op = cdb[0]
        data_in = None
        status = SAM_GOOD
        sense = None
        if op in (0x0A, 0x2A, 0x8A, 0x41, 0x93):
            lba, blocks = self._cmd_lba_blocks(cdb)
            length = blocks * SECTOR
            max_lba = self.active_disk.size // SECTOR
            if op in (0x41, 0x93):
                # WRITE SAME: zero/вayload replicate ignored -> zero one block region
                if lba > max_lba or lba + blocks > max_lba:
                    self._check_condition(cdb_bytes(cdb), itt, lun, 0x05, 0x21)
                    return
                self._scsi_response(cdb_bytes(cdb), itt, lun, SAM_GOOD)
                return
            if lba > max_lba or lba + blocks > max_lba:
                self._check_condition(cdb_bytes(cdb), itt, lun, 0x05, 0x21)
                return
            data = data_out or b""
            if len(data) < length:
                data += b"\x00" * (length - len(data))
            try:
                off = lba * SECTOR
                if not self.active_disk.write(off, data[:length]):
                    if getattr(self.active_disk, "readonly", False):
                        self._check_condition(cdb_bytes(cdb), itt, lun, 0x07, 0x27)
                    else:
                        self._check_condition(cdb_bytes(cdb), itt, lun, 0x03, 0x0C)
                    return
            except OSError:
                self._check_condition(cdb_bytes(cdb), itt, lun, 0x03, 0x0C)
                return
            self._scsi_response(cdb_bytes(cdb), itt, lun, SAM_GOOD)
            return
        if op in (0x08, 0x28, 0x88):
            if op == 0x08:
                lba = ((cdb[1] & 0x1F) << 16) | (cdb[2] << 8) | cdb[3]
                blocks = cdb[4] or 256
            elif op == 0x28:
                lba = struct.unpack_from(">I", cdb, 2)[0]
                blocks = struct.unpack_from(">H", cdb, 7)[0]
            else:
                lba = struct.unpack_from(">Q", cdb, 2)[0]
                blocks = struct.unpack_from(">I", cdb, 10)[0]
            length = blocks * SECTOR
            max_lba = self.active_disk.size // SECTOR
            if lba > max_lba or lba + blocks > max_lba:
                self._check_condition(cdb_bytes(cdb), itt, lun, 0x05, 0x21)
                return
            try:
                data = self.active_disk.read(lba * SECTOR, length)
            except OSError:
                self._check_condition(cdb_bytes(cdb), itt, lun, 0x03, 0x0C)
                return
            if len(data) < length:
                data += b"\x00" * (length - len(data))
            if alloc and len(data) > alloc:
                data = data[:alloc]
            self._data_in(cdb_bytes(cdb), itt, lun, data, SAM_GOOD)
            return
        # generic dispatch for non-RW commands
        if op in (0x00, 0x03, 0x12, 0xA0, 0x25, 0x9E, 0x1A, 0x5A, 0x35, 0x91, 0x1E, 0x1B, 0x2F):
            if op == 0x9E and (cdb[1] & 0x1F) != 0x10:
                self._check_condition(cdb_bytes(cdb), itt, lun)
                return
            data, status, _s = self._scsi_dispatch(cdb, alloc, None, itt, lun)
            if status == SAM_CHECK_CONDITION:
                if op == 0x12:
                    self._check_condition(cdb_bytes(cdb), itt, lun, 0x05, 0x24)
                else:
                    self._check_condition(cdb_bytes(cdb), itt, lun)
                return
            if data is not None:
                if alloc and len(data) > alloc:
                    data = data[:alloc]
                self._data_in(cdb_bytes(cdb), itt, lun, data, status)
            else:
                self._scsi_response(cdb_bytes(cdb), itt, lun, status)
            return
        self._check_condition(cdb_bytes(cdb), itt, lun)

    # -- PDU handlers ---------------------------------------------------
    @staticmethod
    def _lun_id(lun: bytes) -> int:
        if len(lun) == 8 and lun[0] == 0 and lun[2:8] == b"\x00" * 6:
            return lun[1]
        return 0

    def _handle_scsi_cmd(self, req: bytes, data: bytes) -> None:
        flags = req[1]
        is_write = bool(flags & 0x20)
        lun = req[8:16]
        lun_id = self._lun_id(lun)
        disk = self.disks.get(lun_id)
        if disk is None:
            self._exp_upd(struct.unpack_from(">I", req, 24)[0])
            self._check_condition(req, req[16:20], lun, 0x05, 0x25)
            return
        self.active_disk = disk
        self.active_lun = lun_id
        itt = req[16:20]
        edtl = struct.unpack_from(">I", req, 20)[0]
        cmdsn = struct.unpack_from(">I", req, 24)[0]
        self._exp_upd(cmdsn)
        cdb = req[32:48]
        alloc = 0
        op = cdb[0]
        if op == 0x12:
            alloc = cdb[4]
        elif op == 0x03:
            alloc = cdb[4]
        elif op in (0x1A, 0x5A):
            alloc = cdb[4] if op == 0x1A else ((cdb[7] << 8) | cdb[8])
        elif op == 0xA0:
            alloc = struct.unpack_from(">I", cdb, 6)[0]
        if self._is_write_cmd(cdb):
            need = edtl
            if op in (0x41, 0x93):
                need = 0
            if op == 0x42:
                need = edtl
            buf = bytearray()
            if is_write and data and need:
                buf += data[:min(len(data), need)]
            if len(buf) >= need:
                self._finish_scsi(cdb, bytes(buf[:need]), itt, lun, alloc)
                return
            # Need more data via R2T
            self.pending_write = {
                "cdb": cdb, "itt": itt, "lun": lun, "need": need,
                "buf": buf, "alloc": alloc, "disk": self.active_disk,
            }
            self._r2t(req, itt, lun, len(buf), need - len(buf))
        else:
            self._finish_scsi(cdb, None, itt, lun, alloc)

    def _handle_data_out(self, req: bytes, data: bytes) -> None:
        pw = self.pending_write
        if pw is None:
            return
        offset = struct.unpack_from(">I", req, 40)[0]
        buf = pw["buf"]
        need = pw["need"]
        if offset != len(buf):
            # fill/trim
            if offset > len(buf):
                buf.extend(b"\x00" * (offset - len(buf)))
        end = offset + len(data)
        if end > need:
            data = data[:need - offset]
            end = need
        if offset < len(buf):
            buf[offset:end] = data
        else:
            buf.extend(data)
        if len(buf) >= need:
            self.active_disk = pw.get("disk") or self.disks.get(0)
            self.pending_write = None
            self._finish_scsi(pw["cdb"], bytes(buf[:need]), pw["itt"], pw["lun"], pw["alloc"])

    def _handle_nop_out(self, req: bytes, data: bytes) -> None:
        b = _bhs()
        b[0] = OP_NOP_IN
        b[1] = 0x80
        b[16:20] = req[16:20]
        b[20:24] = req[20:24]
        _put32(b, 24, self.statsn)
        self.statsn += 1
        _put32(b, 28, self.exp_cmdsn)
        _put32(b, 32, self.max_cmdsn)
        self._send(b, data if req[20:24] != b"\xff\xff\xff\xff" else b"")

    def _handle_text(self, req: bytes, data: bytes) -> None:
        text = parse_login_text(data)
        keys: list[str] = []
        if "SendTargets" in text:
            for mac in self.server.manager.ssd_clients():
                keys.append(f"TargetName={self.server.manager.ssd_iqn(mac['mac'])}")
                keys.append(f"TargetAddress={self.server.advertise_ip}:{self.server.port},1")
            for mac in self.server.manager.cloud_clients():
                keys.append(f"TargetName={mac['iqn']}")
                keys.append(f"TargetAddress={self.server.advertise_ip}:{self.server.port},1")
        payload = b"".join(k.encode("utf-8") + b"\x00" for k in keys)
        b = _bhs()
        b[0] = OP_TEXT_RSP
        b[1] = 0x80
        b[16:20] = req[16:20]
        _put32(b, 24, self.statsn)
        self.statsn += 1
        _put32(b, 28, self.exp_cmdsn)
        _put32(b, 32, self.max_cmdsn)
        self._send(b, payload)

    def _handle_logout(self, req: bytes) -> None:
        b = _bhs()
        b[0] = OP_LOGOUT_RSP
        b[1] = 0x80
        b[2] = 0
        b[16:20] = req[16:20]
        _put32(b, 24, self.statsn)
        self.statsn += 1
        _put32(b, 28, self.exp_cmdsn)
        _put32(b, 32, self.max_cmdsn)
        self._send(b)
        self.closed = True

    def _handle_tmfunc(self, req: bytes) -> None:
        b = _bhs()
        b[0] = OP_TMFUNC_RSP
        b[1] = 0x80
        b[2] = 0  # complete
        b[16:20] = req[16:20]
        _put32(b, 24, self.statsn)
        self.statsn += 1
        _put32(b, 28, self.exp_cmdsn)
        _put32(b, 32, self.max_cmdsn)
        self._send(b)

    def run(self) -> None:
        self.sock.settimeout(60)
        logged_in = False
        try:
            while not self.closed:
                try:
                    hdr, ahs, data = self._read_pdu()
                except socket.timeout:
                    continue
                except EOFError:
                    break
                op = hdr[0] & 0x3F
                if self.debug:
                    print(f"[iscsi {self.mac or '?'}] op={op:#x} flags={hdr[1]:#x} dlen={len(data)} lun={hdr[8:16].hex()} cdb={hdr[32:48].hex() if op==OP_SCSI_CMD else ''}", flush=True)
                if op == OP_LOGIN:
                    if not self._handle_login(hdr, data):
                        break
                    logged_in = True
                    continue
                if not logged_in:
                    break
                if self.cloud and self.server.manager.cloud_expired(self.mac):
                    self.last_error = "cloud disk expired"
                    break
                if op == OP_SCSI_CMD:
                    self._handle_scsi_cmd(hdr, data)
                elif op == OP_SCSI_DATA_OUT:
                    self._handle_data_out(hdr, data)
                elif op == OP_NOP_OUT:
                    self._handle_nop_out(hdr, data)
                elif op == OP_TEXT:
                    self._handle_text(hdr, data)
                elif op == OP_TMFUNC:
                    self._handle_tmfunc(hdr)
                elif op == OP_LOGOUT:
                    self._handle_logout(hdr)
                else:
                    b = _bhs()
                    b[0] = OP_REJECT
                    b[1] = 0x80
                    b[16:20] = hdr[16:20]
                    _put32(b, 24, self.statsn)
                    self.statsn += 1
                    b[40:48] = hdr[0:8]
                    self._send(b)
        except Exception as e:  # noqa: BLE001
            self.last_error = str(e)
            if self.debug:
                import traceback
                traceback.print_exc()
        finally:
            for d in list(getattr(self, "disks", {}).values()):
                try:
                    d.close()
                except Exception:
                    pass
            try:
                self.sock.close()
            except Exception:
                pass


# helper alias used above to avoid shadowing the `cdb` bytes in _finish_scsi
def cdb_bytes(cdb: bytes) -> bytes:
    return cdb


class IscsiTargetServer:
    def __init__(self, manager, host: str = "0.0.0.0", port: int = 3260,
                 advertise_ip: str = ""):
        self.manager = manager
        self.host = host
        self.port = port
        self.advertise_ip = advertise_ip
        self._sock: socket.socket | None = None
        self._thread: threading.Thread | None = None
        self._stop = threading.Event()
        self.error = ""
        self.running = False
        self.debug = False
        self._conns: set[IscsiConnection] = set()
        self._conn_lock = threading.Lock()

    def resolve_target(self, target_name: str) -> str:
        return self.manager.mac_from_iqn(target_name)

    def start(self) -> bool:
        if self.running:
            return True
        self.error = ""
        try:
            s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
            s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            s.bind((self.host, self.port))
            s.listen(32)
            self.port = s.getsockname()[1]
            self._sock = s
        except Exception as e:  # noqa: BLE001
            self.error = str(e)
            try:
                s.close()
            except Exception:
                pass
            return False
        self.running = True
        self._stop.clear()
        self._thread = threading.Thread(target=self._accept_loop, name="tempos-iscsi", daemon=True)
        self._thread.start()
        return True

    def _accept_loop(self) -> None:
        while not self._stop.is_set():
            try:
                conn, addr = self._sock.accept()
            except OSError:
                break
            conn.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
            t = threading.Thread(target=self._handle_conn, args=(conn, addr), daemon=True)
            t.start()

    def _handle_conn(self, conn: socket.socket, addr) -> None:
        ic = IscsiConnection(conn, self, addr)
        with self._conn_lock:
            self._conns.add(ic)
        try:
            ic.run()
        finally:
            with self._conn_lock:
                self._conns.discard(ic)

    def drop_connections_for(self, macs: list[str]) -> None:
        """Close active cloud iSCSI sessions for wiped MACs."""
        wanted = set(macs)
        with self._conn_lock:
            conns = list(self._conns)
        for ic in conns:
            if ic.mac in wanted:
                try:
                    ic.sock.shutdown(socket.SHUT_RDWR)
                except Exception:
                    pass
                try:
                    ic.sock.close()
                except Exception:
                    pass
                ic.closed = True

    def stop(self) -> None:
        self._stop.set()
        if self._sock is not None:
            try:
                self._sock.close()
            except Exception:
                pass
            self._sock = None
        self.running = False
