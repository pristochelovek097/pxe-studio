#!/usr/bin/env python3
# TempOS desktop - a tiny Win95-style windowed UI on the Linux framebuffer.
# Runs inside the Gentoo live root started by PXE Studio (TempOS mode).
# Standard library only; no X11/Wayland needed (vesafb 1024x768x16 via vga=791).
import base64
import gzip
import mmap
import os
import re
import select
import signal
import struct
import subprocess
import sys
import termios
import time
import tty

FONT_B64 = "H4sIAAAAAAACA41Xa3AbVxXeOrAUEK7KUxATF1rCG0QLzlKEXaAUWt6Q8jAvYUAE2BZTwBWwqIqSuHZq2jwsN07SxEmTpnFDa0JLIBTQyDM7+eGqd/tDkxkbTWZ/mD+Z4JnOuJ5Bsx9nd++9u3ftMD27R9K595x7Hvecc6/ueuq2YY3gGsIrtPAjrYV4pRZAKpPNZzMpzQpJzSdoSNCd69dn1oDz5wc5v5bJaCX/I4SlfN4cKhAspvy5tFcYyAewFM5btp03Urpt8/VzYsVcSG9I+TA3N1fk/KZp3nkHQSOkaWbOe4agIdTlrUKgL7AlvVgwzWLRNENa02wBXjptaB26l88r9hAMLfgvB6tydvro0emzldC+wfPZ/LkVLQKrcnp6mt6KsL+Qb9OTL3D78zIAqTA6ac0bGFD0WX4EhP8UOCPuv65rnXoABbFkV86PwCUpH0agIdVxfWI70ot+AIT/MgTkf0B1dHgJ/xXI5HL+logNpXWvUxlM0zMDDK237HrN0vVh2xIpULf9/LGHQ8owTWNogUweCshsllIrDsQbQCYMl0Y/AshkJUshh1whbmKmJNMtGosJaN4afkmJDt23r1aW+dhoLtoyHzNGMczHkpgP2W1P0nqOdkfwp2h35jwyeANXXavV2rF5I0+0Ha3vkXzos9RvW7F5/3eJ5FNFxfKYw5wW7uq8gHXJUApeLVbPAY9cPxXb32Cg1Wot1Lj+tGFSrvgGhXSbMiAosLbI9zp5WKuL5Fwxg+ormLxIqN63FLfkBwqeQst8C+Rbtl24MUrOQJ394vrBIqny01vk91JYzVKffcnzmrH17MVlr9WIaEv0Ayvmn9qffGi2rFSnnDcLUl+yf5VK/Yq9dmJ9TplGOqKbzaZ3yRS0aRmGZQr7/FjmYut59rC/eXWRf7ksBz6vlWsXBo2uTr2Dz6c45MRuapcDhOW2aryYsmS9ahfy+WKwxVasf1ECCP+6SJM5F/EH815svuf6bNG3txj1W599zkoFW3pBnhcvrh8SfyHe34xEvhBc9CjAzcjvhTBDY/bF9kfOWzIFhH2ipBeGCpfv3+lstu2719MV789KPHgCxGg/AcyINg0jvk9hxpT0lCipOb+f8v3vJFcHfX87ZePjENL+nM+TGRRnWxKCChfLaRt6Ckq9ewP8QG2vXf/J85zkQ8Ds1rXqf36+v59qZH5+fu3+SYobreVFrt80VNqvd/U87xb6nr1MvSf6SbLePVmgkX9BA4jqP+hvgh/zk6vruxTZX5oPoBTNq/Us1WHduri8zvt1U4CXoDn/ytJMtvcGAt7SZwme9zU+r6kXoLaM78bejZF9DWL9r8/P7099xNrbSx//XrPeO3RLPa/CEFly/SBF1PtMmAKYnY3qy6vF5JvNzdbmZjNWP5QBsXl+Aov7haHSlAKJ+0yoL3a/8VOgqdSPZ8fkk/XuRft/9c3qc/u0+vzrbvXJrA0rCUrSPSEs8+8eYYFCJ/mXdcmfhFA6Mb+sy/sOH/Fi16LAnkQLWEnY363wZzJInhRJfrXnaEjKJ7i7E/HYpNi/KdunaOvLqvMvaEicWy8k5Dcp8UHEz+UlP/cOiXgl10fSv8Q29Cn+dkfxC1vUqvj0JeSh2pNJxje5X3I9JEDYJ2ApAVclQBW7zPmnnO9+i+tXz1e1BeYyJd4BZQtc8zzj/YzTJV2P9YdY/4toyb8yM9Mr+18ov9xqLUt6KeiA7Xh/6Y33l0bQARuSvofU94T9z1x1XtEQ9Yt2LbqP186tnFPiQUMrnC6suq+SfOz+EpxnynmRGPL/Hv2/Pyuclr86w8vdRTPH7xvPPvOfi1jw/2CJ6PB2J+NfCiG6u5j+bYRfYNzRY7jCHT2ODndsCuvcsSN4yewZvJRVoLNteBnbgSvZMF7ORvAKNopXsp1IsfvwKjaGTvYArnpuF9Lu6Aiurp/Eq+un8Zr643itWzmF1zl78HpnL97gVJFxJvBGZx/e5ExivbMfXc4BvNk5iA3OYXQ/txvX1Kfcctktb3XLFbe8zS1vd8s73PKwW77XLY+45VG3vNMtP4G34K24FtfhbdiIt+MdeCfehXfjPXgv3of3I4sP4HrcgA/iQ+jBJhj4MG7ER5DDR9GLPtyEj+Hj+ARuxidxCz6FT+NW3IbP4LP4HD6PL+CL+BK+jK9gM27HV/E1fB3fQD++iW/h2/gOvos8vocBfB8/wA9RwI+wBT/GT/BTmLgDd+JnGMTPcRd+gV/iVxjC3Sji1/gNfgsLv0MJ97hjFbBdYLvB9oDtBRsHq4JNgD0Itg9sEmw/2AGwg2APgR0COww2BXYE7CjYw2DHwI6DPQJ2AuxRsJNg02CPgZ0C+wPY42BPgM2A/RHsNNifwJ4Eewrsz2BnwP4C9lews2B/A3sa7O9g/wD7J9yJ3YR7CPfCHa8QHoNbPUJ4lHCCsEr4MCHxVR8kfIjwIOEB4t1FOE74JOEpQhofLxM+TfOHCA8T7icknupJwkcIpwhJrkr81ROEjxL6Oo8TThLuIyR7qmRP9THCaVqPxsbHyMYRwu2E/m9aY6IMh96tcCpwtsHZDmcHnGE498IZgTMKZyec++CMwfk9nPvhPABGzBR/4qTgExtFnsYPoT4Dd2QS9TP0RRZvn0CdjJqYQv0E/geAsfPzQxMAAA=="
FONT_GZ = base64.b64decode(FONT_B64)


# ---------------------------------------------------------------------------
# colors (RGB)
BLACK = (0, 0, 0)
WHITE = (255, 255, 255)
GRAY = (192, 192, 192)
DGRAY = (128, 128, 128)
DDARK = (64, 64, 64)
LIGHT = (223, 223, 223)
NAVY = (0, 0, 128)
TEAL = (0, 128, 128)
CREAM = (255, 255, 255)
TITLE_INACTIVE = (128, 128, 128)
GREEN = (0, 160, 0)
RED = (200, 0, 0)
BLUE = (0, 0, 200)
YELLOW = (255, 255, 0)
CYAN = (0, 255, 255)
LOCK = (128, 128, 0)
BTN_HI = (223, 223, 223)
CIN = (0, 0, 0)


class Font:
    """PSF2 console font with Unicode table (UniCyr 8x16)."""

    def __init__(self):
        b = gzip.decompress(FONT_GZ)
        if b[:4] != b"\x72\xb5\x4a\x86":
            raise RuntimeError("bad PSF2 font")
        ver, hsize, flags, length, charsize, height, width = struct.unpack("<7I", b[4:32])
        self.height = height
        self.width = width
        self.glyphs = []
        for i in range(length):
            off = hsize + i * charsize
            self.glyphs.append(b[off:off + charsize])
        self.map = {}
        if flags & 1:
            pos = hsize + length * charsize
            for gi in range(length):
                cur = bytearray()
                while pos < len(b):
                    byte = b[pos]
                    pos += 1
                    if byte == 0xFF:
                        if cur:
                            try:
                                for ch in cur.decode("utf-8"):
                                    self.map[ch] = gi
                            except Exception:
                                pass
                        break
                    cur.append(byte)
        self.fallback = self.map.get("?")
        if self.fallback is None:
            self.fallback = self.map.get(" ", 0)

    def glyph_index(self, ch):
        gi = self.map.get(ch)
        if gi is None:
            gi = self.map.get("?")
        if gi is None:
            gi = self.map.get(" ", 0)
        return gi


FONT = None


class Canvas:
    def __init__(self, w, h, bpp=2, stride=None):
        self.w = w
        self.h = h
        self.bpp = bpp
        self.stride = stride or (w * bpp)
        self.buf = bytearray(self.stride * h)
        self._pcache = {}
        self._gcache = {}

    def px(self, color):
        p = self._pcache.get(color)
        if p is None:
            r, g, b = color
            if self.bpp == 2:
                v = ((r >> 3) << 11) | ((g >> 2) << 5) | (b >> 3)
                p = struct.pack("<H", v)
            else:
                p = bytes((b, g, r, 0))
            self._pcache[color] = p
        return p

    def fill(self, x, y, w, h, color):
        if w <= 0 or h <= 0:
            return
        if x < 0:
            w += x
            x = 0
        if y < 0:
            h += y
            y = 0
        if x + w > self.w:
            w = self.w - x
        if y + h > self.h:
            h = self.h - y
        if w <= 0 or h <= 0:
            return
        p = self.px(color)
        row = p * w
        rl = len(row)
        bpp = self.bpp
        stride = self.stride
        buf = self.buf
        off = y * stride + x * bpp
        for _ in range(h):
            buf[off:off + rl] = row
            off += stride

    def _glyph(self, ch, fg, bg):
        key = (ch, fg, bg)
        rows = self._gcache.get(key)
        if rows is not None:
            return rows
        gi = FONT.glyph_index(ch)
        raw = FONT.glyphs[gi]
        fgp = self.px(fg)
        bgp = self.px(bg)
        bpp = self.bpp
        out = []
        for r in range(FONT.height):
            bits = raw[r]
            row = bytearray()
            for bit in range(7, -1, -1):
                row += fgp if (bits & (1 << bit)) else bgp
            out.append(bytes(row))
        self._gcache[key] = out
        return out

    def text(self, x, y, s, fg, bg, maxw=None):
        if not s:
            return
        cw = FONT.width * self.bpp
        max_chars = None if maxw is None else max(0, maxw // FONT.width)
        i = 0
        bpp = self.bpp
        stride = self.stride
        buf = self.buf
        for ch in s:
            if max_chars is not None and i >= max_chars:
                break
            if y + FONT.height > self.h:
                break
            cx = x + i * FONT.width
            if 0 <= cx and cx + FONT.width <= self.w and y >= 0:
                rows = self._glyph(ch, fg, bg)
                off = y * stride + cx * bpp
                for r in range(FONT.height):
                    buf[off:off + cw] = rows[r]
                    off += stride
            i += 1

    def bevel(self, x, y, w, h, raised=True, width=2):
        if w <= 2 or h <= 2:
            return
        if raised:
            tl, br, itl, ibr = WHITE, DDARK, LIGHT, DGRAY
        else:
            tl, br, itl, ibr = DDARK, WHITE, DGRAY, LIGHT
        self.fill(x, y, w, 1, tl)
        self.fill(x, y, 1, h, tl)
        self.fill(x, y + h - 1, w, 1, br)
        self.fill(x + w - 1, y, 1, h, br)
        if width >= 2 and w > 4 and h > 4:
            self.fill(x + 1, y + 1, w - 2, 1, itl)
            self.fill(x + 1, y + 1, 1, h - 2, itl)
            self.fill(x + 1, y + h - 2, w - 2, 1, ibr)
            self.fill(x + w - 2, y + 1, 1, h - 2, ibr)


def rgb565_to_rgb(v):
    r = (v >> 11) & 31
    g = (v >> 5) & 63
    b = v & 31
    return (r * 255 // 31, g * 255 // 63, b * 255 // 31)


def wrap(text, cols):
    out = []
    for raw in str(text).split("\n"):
        if raw == "":
            out.append("")
            continue
        line = ""
        for word in raw.split(" "):
            while len(word) > cols:
                if line:
                    out.append(line)
                    line = ""
                out.append(word[:cols])
                word = word[cols:]
            if not line:
                line = word
            elif len(line) + 1 + len(word) <= cols:
                line += " " + word
            else:
                out.append(line)
                line = word
        out.append(line)
    return out


CURSOR_BMP = [
    "X...........",
    "XX..........",
    "XoX.........",
    "XooX........",
    "XoooX.......",
    "XooooX......",
    "XoooooX.....",
    "XooooooX....",
    "XoooooooX...",
    "XooooooooX..",
    "XoooooXXXXX.",
    "XooXooX.....",
    "XoX.XooX....",
    "XX..XooX....",
    "X....XooX...",
    ".....XooX...",
    "......XoX...",
    "......XoX...",
    ".......X....",
]

ICON_COMPUTER = [
    "................................",
    "..##############################",
    "..#............................#",
    "..#............................#",
    "..#....####################....#",
    "..#....#..................#....#",
    "..#....#....OOO...........#....#",
    "..#....#...OOOOO..........#....#",
    "..#....#....OOO...........#....#",
    "..#....#..................#....#",
    "..#....#..............###.#....#",
    "..#....#..................#....#",
    "..#....####################....#",
    "..#............................#",
    "..#............................#",
    "..##############################",
    "................................",
    "....########################....",
    "....#......................#....",
    "....########################....",
    "................................",
    "..........##########............",
    "........##############..........",
    ".......################.........",
    "................................",
]

ICON_TERMINAL = [
    "................................",
    "..##############################",
    "..#............................#",
    "..#............................#",
    "..#..######################....#",
    "..#..#....................#....#",
    "..#..#....................#....#",
    "..#..#..##................#....#",
    "..#..#...##...............#....#",
    "..#..#....##..............#....#",
    "..#..#...##...............#....#",
    "..#..#..##.........###....#....#",
    "..#..#............######...#....#",
    "..#..#....................#....#",
    "..#..#....................#....#",
    "..#..######################....#",
    "..#............................#",
    "..#............................#",
    "..##############################",
    "................................",
]

ICON_INFO = [
    "................................",
    "...........############.........",
    ".........################.......",
    ".......####################.....",
    "......#####..........#####......",
    ".....####..............####.....",
    "....####................####....",
    "....###..................###....",
    "...####..................####...",
    "...###........####........###...",
    "...###........####........###...",
    "...###........####........###...",
    "...###........####........###...",
    "....###......######.......###...",
    "....####.....######......####...",
    ".....####..............####.....",
    "......#####..........#####......",
    ".......####################.....",
    ".........################.......",
    "...........############.........",
    "................................",
]

ICON_COLORS = {
    "C": CYAN, "Y": YELLOW, "R": RED, "B": BLUE, "N": NAVY, "W": WHITE,
    "G": GREEN, "#": BLACK, ".": None, "O": CYAN,
}


def draw_icon(c, x, y, rows, palette):
    for j, row in enumerate(rows):
        for i, ch in enumerate(row):
            col = palette.get(ch)
            if col is not None:
                c.fill(x + i, y + j, 1, 1, col)


class Win:
    def __init__(self, app, title, x, y, w, h):
        self.app = app
        self.title = title
        self.x = x
        self.y = y
        self.w = w
        self.h = h
        self.minimized = False
        self.state = {}

    def contains(self, px, py):
        return self.x <= px < self.x + self.w and self.y <= py < self.y + self.h


class TempOS:
    TASKBAR_H = 28
    TITLE_H = 20

    def __init__(self, demo=False, mouse=True):
        self.demo = demo
        self.W, self.H = 1024, 768
        self.bpp = 2
        self.stride = None
        self.fb = None
        self.mem = None
        self.mem_phys = None
        self.mem_len = None
        if not demo:
            self._detect_fb()
        if self.stride is None:
            self.stride = self.W * self.bpp
        self.c = Canvas(self.W, self.H, self.bpp, self.stride)
        self.windows = []
        self.active = None
        self.start_open = False
        self.menu_items = []
        self.taskbar_rects = []
        self.welcome_buttons = []
        self.about_buttons = []
        self.mx = self.W // 2
        self.my = self.H // 2
        self.mouse_left = False
        self.drag = None
        self.running = True
        self.term = None
        self.old_termios = None
        self.mouse_fd = None
        self.need_full = True
        self.cursor_saved = None
        self.cursor_pos = None
        self.loaded_at = time.time()
        self.desktop_bg = self._make_desktop_bg()
        self.icons = [
            ("welcome", "TempOS", 40, 24),
            ("terminal", "Терминал", 40, 108),
            ("about", "О системе", 40, 192),
        ]

    # -- framebuffer detection ------------------------------------------------
    def _detect_fb(self):
        base = "/sys/class/graphics/fb0"
        try:
            vs = open(base + "/virtual_size").read().strip()
            w, h = vs.split(",")
            self.W, self.H = int(w), int(h)
        except Exception:
            pass
        try:
            self.bpp = int(open(base + "/bits_per_pixel").read().strip()) // 8
        except Exception:
            self.bpp = 2
        try:
            self.stride = int(open(base + "/stride").read().strip())
        except Exception:
            self.stride = self.W * self.bpp
        # CONFIG_FB_DEVICE may be off in the kernel: vesafb then registers fb0
        # without /dev/fb0. In that case draw through /dev/mem (iomem=relaxed),
        # taking geometry from the vesafb kernel messages.
        if not os.path.exists("/dev/fb0"):
            try:
                out = subprocess.run(["dmesg"], stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True, timeout=3).stdout
            except Exception:
                out = ""
            # vesafb (Legacy BIOS/VESA) or efifb (UEFI GOP)
            m = re.search(r"(?:efifb|vesafb): mode is (\d+)x(\d+)x(\d+), linelength=(\d+)", out)
            if not m:
                m2 = re.search(r"(?:efifb|vesafb): (\d+)x(\d+)x(\d+), linelength=(\d+)", out)
                if m2:
                    self.W, self.H = int(m2.group(1)), int(m2.group(2))
                    self.bpp = max(1, int(m2.group(3)) // 8)
                    self.stride = int(m2.group(4))
            if m:
                self.W, self.H, bits, self.stride = int(m.group(1)), int(m.group(2)), int(m.group(3)), int(m.group(4))
                self.bpp = max(1, bits // 8)
            m = re.search(r"(?:efifb|vesafb): framebuffer at 0x([0-9a-fA-F]+)", out)
            if m:
                self.mem_phys = int(m.group(1), 16)
            # /sys/class/graphics/fb0/... may exist even without /dev/fb0
            if not self.mem_phys:
                try:
                    smem = open("/sys/class/graphics/fb0/smem_start").read().strip()
                    self.mem_phys = int(smem, 16)
                except Exception:
                    pass

    def _make_desktop_bg(self):
        c = Canvas(self.W, self.H, self.bpp, self.stride)
        c.fill(0, 0, self.W, self.H, TEAL)
        return bytes(c.buf)

    # -- window management ----------------------------------------------------
    def _raise(self, win):
        if win in self.windows:
            self.windows.remove(win)
            self.windows.append(win)
        self.active = win

    def _visible_windows(self):
        return [w for w in self.windows if not w.minimized]

    def _top_active(self):
        vis = self._visible_windows()
        if not vis:
            self.active = None
            return
        if self.active not in vis or self.active is None:
            self.active = vis[-1]

    def _new_window(self, app):
        w = self.W
        h = self.H
        if app == "welcome":
            win = Win(app, "Добро пожаловать в TempOS", max(20, (w - 680) // 2), 96, 680, 380)
        elif app == "terminal":
            win = Win(app, "Терминал - root@tempos", 150, 92, 720, 440)
        elif app == "about":
            win = Win(app, "О системе", max(20, (w - 640) // 2), 120, 640, 400)
        else:
            win = Win(app, app, 100, 100, 520, 320)
        self.windows.append(win)
        self._raise(win)
        return win

    def open_app(self, app):
        if app == "start":
            self.start_open = not self.start_open
            self.need_full = True
            return
        if app == "quit":
            self.quit_ui()
            return
        if app == "reboot":
            self.run_power("reboot")
            return
        if app == "poweroff":
            self.run_power("poweroff")
            return
        for win in self.windows:
            if win.app == app:
                win.minimized = False
                self._raise(win)
                self.need_full = True
                return win
        win = self._new_window(app)
        if app == "welcome":
            self.about_prefetch(win)
        elif app == "about":
            self.about_refresh(win)
        elif app == "terminal":
            win.state["lines"] = [
                "TempOS terminal (Gentoo Linux live, overlay stored on PXE Studio server).",
                "The local disk is NOT touched. Try: ls /, df -h, ip a, emerge --info",
                "Type a command and press Enter.",
            ]
            win.state["input"] = ""
            win.state["history"] = []
            win.state["hist_idx"] = -1
            win.state["proc"] = None
            win.state["outfd"] = None
            win.state["pending"] = ""
            self.term = win
        self.need_full = True
        return win

    def about_prefetch(self, win):
        pass

    def about_refresh(self, win):
        lines = []
        def sh(cmd, timeout=2.0):
            try:
                p = subprocess.run(cmd, shell=True, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, timeout=timeout)
                return p.stdout.strip()
            except Exception as e:
                return "error: %s" % e
        lines.append("TempOS (PXE Studio) - live Gentoo with persistent overlay")
        lines.append("")
        lines.append("Hostname: " + sh("hostname"))
        lines.append("Kernel:   " + sh("uname -sr"))
        up = 0.0
        try:
            up = float(open("/proc/uptime").read().split()[0])
        except Exception:
            pass
        lines.append("Uptime:   %d min %02d sec" % (up // 60, up % 60))
        lines.append("Date:     " + time.strftime("%d.%m.%Y %H:%M:%S"))
        lines.append("")
        lines.append("Network:")
        ip = sh("ip -4 -br addr show scope global 2>/dev/null")
        if not ip:
            ip = "(ip command not available)"
        for ln in ip.splitlines():
            lines.append("  " + ln.strip())
        lines.append("")
        lines.append("Root filesystem (lower=squashfs, upper=overlay.img on server):")
        try:
            for ln in open("/proc/mounts"):
                parts = ln.split()
                if len(parts) >= 3 and parts[1] == "/":
                    lines.append("  fs=" + parts[2] + " opts=" + parts[3][:110])
                    break
        except Exception:
            pass
        nfs = []
        try:
            for ln in open("/proc/mounts"):
                if "nfs" in ln and "tempos" in ln:
                    parts = ln.split()
                    nfs.append(parts[0] + " -> " + parts[1])
        except Exception:
            pass
        if nfs:
            lines.append("Server overlay storage:")
            for n in nfs:
                lines.append("  " + n)
        else:
            lines.append("Server overlay storage: RAM fallback (persistent NFS overlay not mounted)")
        lines.append("")
        try:
            envtxt = open("/root/tempos-ssd.env").read()
            if "TEMPOS_SSD_MODE='cloud'" in envtxt:
                mm = re.search(r"TEMPOS_CLOUD_EXPIRES='([0-9.]+)'", envtxt)
                if mm:
                    rem = int(float(mm.group(1)) - time.time())
                    if rem < 0:
                        rem = 0
                    lines.append("")
                    lines.append("Облачный TempOS: стирание через %d мин %02d с." % (rem // 60, rem % 60))
        except Exception:
            pass
        lines.append("")
        lines.append("Disk usage of /:")
        lines.append("  " + sh("df -h / | tail -1"))
        lines.append("")
        lines.append("Local disk (read-only info):")
        lsblk = sh("lsblk -dn -o NAME,SIZE,TYPE 2>/dev/null | head -6")
        if lsblk:
            for ln in lsblk.splitlines():
                lines.append("  " + ln.strip())
        else:
            lines.append("  (lsblk not available - disk is not mounted by TempOS)")
        win.state["lines"] = lines

    def close_window(self, win):
        if win.app == "terminal":
            self._kill_term_proc(win)
        if win in self.windows:
            self.windows.remove(win)
        if self.active is win:
            self.active = None
        self._top_active()
        self.need_full = True

    def quit_ui(self):
        self.running = False

    def run_power(self, how):
        self._shutdown_ui()
        cmd = "/usr/bin/shutdown -r now" if how == "reboot" else "/usr/bin/shutdown -h now"
        try:
            subprocess.Popen(["/bin/sh", "-c", "sync; " + cmd])
        except Exception:
            pass
        self.running = False

    # -- terminal -------------------------------------------------------------
    def _kill_term_proc(self, win):
        proc = win.state.get("proc")
        if proc is not None:
            try:
                os.killpg(proc.pid, signal.SIGKILL)
            except Exception:
                try:
                    proc.kill()
                except Exception:
                    pass
        win.state["proc"] = None
        win.state["outfd"] = None

    def _term_add_line(self, win, line):
        w = win
        lines = w.state.setdefault("lines", [])
        for ln in str(line).split("\n"):
            lines.append(ln)
        if len(lines) > 500:
            del lines[:len(lines) - 500]

    def term_run(self, win, cmd):
        self._kill_term_proc(win)
        try:
            proc = subprocess.Popen(
                ["/bin/sh", "-c", cmd], cwd="/root", stdin=subprocess.DEVNULL,
                stdout=subprocess.PIPE, stderr=subprocess.STDOUT, start_new_session=True,
                close_fds=True,
            )
            fd = proc.stdout.fileno()
            os.set_blocking(fd, False)
            win.state["proc"] = proc
            win.state["outfd"] = fd
            win.state["pending"] = ""
        except Exception as e:
            self._term_add_line(win, "error: %s" % e)

    def term_pump(self):
        for win in self.windows:
            if win.app != "terminal":
                continue
            proc = win.state.get("proc")
            fd = win.state.get("outfd")
            if proc is None or fd is None:
                continue
            got = False
            for _ in range(20):
                try:
                    chunk = os.read(fd, 4096)
                except BlockingIOError:
                    break
                except OSError:
                    chunk = b""
                if not chunk:
                    break
                got = True
                txt = win.state.get("pending", "") + chunk.decode("utf-8", "replace")
                txt = txt.replace("\r\n", "\n").replace("\r", "\n")
                parts = txt.split("\n")
                for ln in parts[:-1]:
                    self._term_add_line(win, ln)
                win.state["pending"] = parts[-1]
                if len(win.state["pending"]) > 400:
                    self._term_add_line(win, win.state["pending"][:400])
                    win.state["pending"] = win.state["pending"][400:]
            rc = proc.poll()
            if rc is not None:
                if win.state.get("pending"):
                    self._term_add_line(win, win.state["pending"])
                    win.state["pending"] = ""
                if got:
                    self._term_add_line(win, "[exit %s]" % rc)
                elif True:
                    self._term_add_line(win, "[exit %s]" % rc)
                win.state["proc"] = None
                win.state["outfd"] = None
                try:
                    proc.stdout.close()
                except Exception:
                    pass
                self.need_full = True
            elif got:
                self.need_full = True

    # -- drawing --------------------------------------------------------------
    def draw_text_wrapped(self, x, y, text, fg, bg, maxw, line_h=16):
        cols = max(1, maxw // 8)
        for ln in wrap(text, cols):
            self.c.text(x, y, ln, fg, bg, maxw)
            y += line_h
        return y

    def draw_desktop_icons(self):
        c = self.c
        for app, label, x, y in self.icons:
            if app == "welcome":
                draw_icon(c, x + 1, y + 2, ICON_COMPUTER, {"#": BLACK, "O": CYAN})
            elif app == "terminal":
                draw_icon(c, x + 1, y + 2, ICON_TERMINAL, {"#": BLACK, "O": GREEN})
            else:
                draw_icon(c, x + 2, y + 2, ICON_INFO, {"#": BLUE, "O": WHITE})
            lw = len(label) * 8
            lx = x + 17 - lw // 2
            c.fill(lx - 2, y + 38, lw + 4, 18, TEAL)
            c.text(lx, y + 39, label, WHITE, TEAL)

    def draw_welcome(self, win, cx, cy, cw, ch):
        c = self.c
        y = cy + 6
        c.fill(cx, cy, cw, ch, CREAM)
        y = self.draw_text_wrapped(cx + 10, y + 4, "TempOS - попробовать Gentoo, не трогая диск компьютера", NAVY, CREAM, cw - 20)
        y += 6
        text = (
            "Это обычная Gentoo Linux, запущенная по сети. Локальный диск компьютера не изменяется: "
            "все ваши изменения (файлы, установленные пакеты, настройки) сохраняются на сервере PXE Studio "
            "в образе data/tempos/<MAC>/overlay.img на сервере.\n\n"
            "Что можно делать:\n"
            "  - открыть Терминал и выполнить emerge, ls, df -h, ip a ...;\n"
            "  - перезагрузиться и увидеть, что всё осталось на месте;\n"
            "  - сетевой SSD подключён как /mnt/ssd (или /dev/tempos-ssd), данные пишутся на сервер;\n"
            "  - выйти в обычную консоль через Пуск -> Выйти в консоль.\n\n"
            "Окна перетаскиваются мышью за заголовок; крестик закрывает окно.\n"
            "Клавиши: F1 - эта справка, F2 - терминал, F3 - о системе, Ctrl+Q - выйти в консоль."
        )
        y = self.draw_text_wrapped(cx + 10, y, text, BLACK, CREAM, cw - 20)
        # buttons at bottom
        self.welcome_buttons = []
        by = cy + ch - 34
        bx = cx + 10
        for label, app in (("Открыть терминал", "terminal"), ("О системе", "about"), ("Выйти в консоль", "quit")):
            bw = len(label) * 8 + 20
            c.fill(bx, by, bw, 24, GRAY)
            c.bevel(bx, by, bw, 24, True)
            c.text(bx + 10, by + 4, label, BLACK, GRAY)
            self.welcome_buttons.append((bx, by, bw, 24, app))
            bx += bw + 8

    def draw_terminal(self, win, cx, cy, cw, ch):
        c = self.c
        st = win.state
        bg = (16, 16, 16)
        fg = (220, 220, 220)
        c.fill(cx, cy, cw, ch, bg)
        cols = max(20, (cw - 12) // 8)
        rows = max(4, (ch - 20) // 16)
        # wrap all lines; keep last rows-1 lines, last line reserved for prompt/input when idle
        all_lines = []
        for raw in st.get("lines", []):
            for ln in wrap(raw, cols):
                all_lines.append(ln)
        proc = st.get("proc")
        show_rows = rows - 1
        start = max(0, len(all_lines) - show_rows)
        y = cy + 4
        for ln in all_lines[start:]:
            c.text(cx + 6, y, ln[:cols], fg, bg)
            y += 16
        prompt = "root@tempos:~# "
        inp = st.get("input", "")
        line = prompt + inp + ("_" if (time.time() * 2) % 2 < 1 and self.active is win else " ")
        if proc is not None:
            line = "[выполняется] " + prompt + inp
        if len(line) > cols:
            line = line[-cols:]
        c.text(cx + 6, cy + ch - 18, line, (160, 255, 160), bg, cw - 12)

    def draw_about(self, win, cx, cy, cw, ch):
        c = self.c
        c.fill(cx, cy, cw, ch, CREAM)
        y = cy + 6
        for ln in win.state.get("lines", []):
            if y + 16 > cy + ch - 30:
                break
            color = NAVY if ln.startswith("TempOS") else BLACK
            c.text(cx + 8, y, ln[: (cw - 16) // 8], color, CREAM)
            y += 16
        self.about_buttons = []
        bw = 110
        bx = cx + 8
        by = cy + ch - 28
        c.fill(bx, by, bw, 22, GRAY)
        c.bevel(bx, by, bw, 22, True)
        c.text(bx + 12, by + 3, "Обновить", BLACK, GRAY)
        self._about_rect = (bx, by, bw, 22)

    def draw_window(self, win):
        c = self.c
        x, y, w, h = win.x, win.y, win.w, win.h
        c.fill(x, y, w, h, GRAY)
        c.bevel(x, y, w, h, True)
        active = win is self.active
        tb = NAVY if active else TITLE_INACTIVE
        c.fill(x + 3, y + 3, w - 6, self.TITLE_H, tb)
        c.text(x + 7, y + 5, win.title, WHITE, tb, w - 54)
        # close button
        btw, bth = 16, 14
        bx = x + w - 3 - btw - 2
        by = y + 3 + (self.TITLE_H - bth) // 2
        c.fill(bx, by, btw, bth, GRAY)
        c.bevel(bx, by, btw, bth, True)
        c.text(bx + 4, by - 1, "x", BLACK, GRAY)
        win.state["_close_rect"] = (bx, by, btw, bth)
        win.state["_title_rect"] = (x + 3, y + 3, w - 6 - btw - 8, self.TITLE_H)
        # client area
        ix, iy, iw, ih = x + 4, y + 26, w - 8, h - 30
        c.fill(ix, iy, iw, ih, CREAM)
        c.bevel(ix, iy, iw, ih, False)
        cx, cy, cw, ch = ix + 1, iy + 1, iw - 2, ih - 2
        self.welcome_buttons = []
        self.about_buttons = []
        if win.app == "welcome":
            self.draw_welcome(win, cx, cy, cw, ch)
        elif win.app == "terminal":
            self.draw_terminal(win, cx, cy, cw, ch)
        elif win.app == "about":
            self.draw_about(win, cx, cy, cw, ch)

    def draw_taskbar(self):
        c = self.c
        x0 = 0
        y0 = self.H - self.TASKBAR_H
        c.fill(0, y0, self.W, self.TASKBAR_H, GRAY)
        c.fill(0, y0, self.W, 1, WHITE)
        c.fill(0, y0 + 1, self.W, 1, LIGHT)
        # start button
        sb = (2, y0 + 3, 74, 22)
        c.fill(*sb, GRAY)
        pressed = self.start_open
        c.bevel(*sb, raised=not pressed)
        if pressed:
            c.fill(sb[0] + 2, sb[1] + 2, sb[2] - 4, sb[3] - 4, GRAY)
        # win95-like four-color squares
        lx, ly = sb[0] + 7, sb[1] + 6
        for i, (dx, dy, col) in enumerate(((0, 0, RED), (6, 0, GREEN), (0, 6, BLUE), (6, 6, YELLOW))):
            c.fill(lx + dx, ly + dy, 5, 5, col)
        c.text(sb[0] + 26, sb[1] + 3, "Пуск", BLACK, GRAY)
        self.start_rect = sb
        # window buttons
        self.taskbar_rects = []
        bx = sb[0] + sb[2] + 6
        max_x = self.W - 78
        for win in self.windows:
            bw = 150
            if bx + bw > max_x:
                bw = max(40, max_x - bx)
            if bw < 40:
                break
            r = (bx, y0 + 3, bw, 22)
            c.fill(*r, GRAY)
            act = (win is self.active) and not win.minimized
            c.bevel(*r, raised=not act)
            if act:
                c.fill(bx + 2, y0 + 5, bw - 4, 18, LIGHT)
            c.text(bx + 7, y0 + 7, win.title, BLACK, LIGHT if act else GRAY, bw - 14)
            self.taskbar_rects.append((r[0], r[1], r[2], r[3], win))
            bx += bw + 4
        # clock
        clk = time.strftime("%H:%M")
        cw = 58
        cr = (self.W - cw - 4, y0 + 3, cw, 22)
        c.fill(*cr, GRAY)
        c.bevel(*cr, raised=False)
        c.text(cr[0] + 6, cr[1] + 3, clk, BLACK, GRAY)

    def draw_start_menu(self):
        c = self.c
        items = [
            ("О TempOS", "welcome"),
            ("Терминал", "terminal"),
            ("О системе", "about"),
            None,
            ("Выйти в консоль", "quit"),
            ("Перезагрузить", "reboot"),
            ("Выключить", "poweroff"),
        ]
        mw = 220
        ih = 24
        mh = len(items) * ih + 8
        mx = 2
        my = self.H - self.TASKBAR_H - mh
        c.fill(mx, my, mw, mh, GRAY)
        c.bevel(mx, my, mw, mh, True)
        # left branding strip
        c.fill(mx + 3, my + 3, 22, mh - 6, NAVY)
        for i, col in enumerate((RED, GREEN, BLUE, YELLOW)):
            c.fill(mx + 8 + (i % 2) * 6, my + mh - 36 + (i // 2) * 6, 5, 5, col)
        self.menu_items = []
        y = my + 4
        for it in items:
            if it is None:
                c.fill(mx + 28, y + ih // 2 - 1, mw - 34, 1, DGRAY)
                c.fill(mx + 28, y + ih // 2, mw - 34, 1, WHITE)
                y += 8
                continue
            label, app = it
            r = (mx + 27, y, mw - 31, ih)
            c.text(r[0] + 8, r[1] + 4, label, BLACK, GRAY)
            self.menu_items.append((r[0], r[1], r[2], r[3], app))
            y += ih

    def render_scene(self):
        c = self.c
        c.buf[:] = self.desktop_bg
        self.draw_desktop_icons()
        for win in self._visible_windows():
            self.draw_window(win)
        self.draw_taskbar()
        if self.start_open:
            self.draw_start_menu()
        else:
            self.menu_items = []
        self.need_full = False
        self._cursor_placed = False
        self.place_cursor()

    # -- cursor ---------------------------------------------------------------
    def _cursor_clamped(self, x, y):
        return (max(0, min(self.W - 12, int(x))),
                max(0, min(self.H - len(CURSOR_BMP), int(y))))

    def _cursor_rect(self, x=None, y=None):
        if x is None:
            x, y = self.mx, self.my
        cx, cy = self._cursor_clamped(x, y)
        return cx, cy, 12, len(CURSOR_BMP)

    def place_cursor(self):
        """Draw cursor into canvas buffer, saving the covered pixels."""
        c = self.c
        x, y = self._cursor_clamped(self.mx, self.my)
        w = 12
        h = len(CURSOR_BMP)
        bpp = self.bpp
        stride = self.stride
        saved = []
        for r in range(h):
            off = (y + r) * stride + x * bpp
            saved.append(bytes(c.buf[off:off + w * bpp]))
        for r, row in enumerate(CURSOR_BMP):
            yy = y + r
            for i, ch in enumerate(row):
                if ch == ".":
                    continue
                xx = x + i
                col = BLACK if ch == "X" else WHITE
                c.buf[yy * stride + xx * bpp: yy * stride + xx * bpp + bpp] = c.px(col)
        self.cursor_saved = saved
        self.cursor_pos = (x, y)

    def unplace_cursor(self):
        if not self.cursor_saved or not self.cursor_pos:
            return
        c = self.c
        x, y = self.cursor_pos
        bpp = self.bpp
        stride = self.stride
        w = 12
        for r, row in enumerate(self.cursor_saved):
            if row is None or len(row) != w * bpp:
                continue
            yy = y + r
            if not (0 <= yy < self.H):
                continue
            off = yy * stride + x * bpp
            c.buf[off:off + w * bpp] = row
        self.cursor_saved = None
        self.cursor_pos = None

    def _flush_rect(self, x, y, w, h):
        if self.fb is None and self.mem is None:
            return
        x = max(0, x)
        y = max(0, y)
        w = min(w, self.W - x)
        h = min(h, self.H - y)
        if w <= 0 or h <= 0:
            return
        bpp = self.bpp
        stride = self.stride
        buf = self.c.buf
        if self.mem is not None:
            mem = self.mem
            n = w * bpp
            for r in range(h):
                off = (y + r) * stride + x * bpp
                try:
                    mem[off:off + n] = buf[off:off + n]
                except Exception:
                    pass
            return
        for r in range(h):
            off = (y + r) * stride + x * bpp
            try:
                self.fb.seek(off)
                self.fb.write(buf[off:off + w * bpp])
            except Exception:
                pass

    def flush_all(self):
        self._flush_rect(0, 0, self.W, self.H)

    def refresh_cursor(self, oldx, oldy):
        ox, oy, w, h = self._cursor_rect(oldx, oldy)
        self._flush_rect(ox, oy, w, h)
        nx, ny, w, h = self._cursor_rect(self.mx, self.my)
        self._flush_rect(nx, ny, w, h)

    # -- hit testing / events -------------------------------------------------
    def _hit(self, r, x, y):
        return r[0] <= x < r[0] + r[2] and r[1] <= y < r[1] + r[3]

    def mouse_press(self, x, y):
        if self.start_open:
            for r in self.menu_items:
                if self._hit(r[:4], x, y):
                    app = r[4]
                    self.start_open = False
                    self.open_app(app)
                    return
            self.start_open = False
            self.need_full = True
            return
        if self._hit(self.start_rect, x, y):
            self.start_open = True
            self.need_full = True
            return
        for r in self.taskbar_rects:
            if self._hit(r[:4], x, y):
                win = r[4]
                if win.minimized:
                    win.minimized = False
                    self._raise(win)
                elif win is self.active:
                    win.minimized = True
                    self._top_active()
                else:
                    self._raise(win)
                self.need_full = True
                return
        # windows topmost first
        for win in reversed(self.windows):
            if win.minimized or not win.contains(x, y):
                continue
            self._raise(win)
            close_r = win.state.get("_close_rect")
            if close_r and self._hit(close_r, x, y):
                self.close_window(win)
                self.need_full = True
                return
            title_r = win.state.get("_title_rect")
            if title_r and self._hit(title_r, x, y):
                self.drag = (win, x - win.x, y - win.y)
                self.need_full = True
                return
            # client buttons
            if win.app == "welcome":
                for r in self.welcome_buttons:
                    if self._hit(r[:4], x, y):
                        self.open_app(r[4])
                        return
            if win.app == "about":
                ar = getattr(self, "_about_rect", None)
                if ar and self._hit(ar, x, y):
                    self.about_refresh(win)
                    self.need_full = True
                    return
            self.need_full = True
            return
        # desktop icons
        for app, label, ix, iy in self.icons:
            if ix - 6 <= x < ix + 40 and iy - 4 <= y < iy + 62:
                self.open_app(app)
                return
        if self.active is not None:
            self.active = None
            self.need_full = True

    def mouse_motion(self, dx, dy):
        if dx or dy:
            # /dev/input/mice uses the classic PS/2 protocol: positive dy is
            # mouse-up, while screen coordinates grow downward.
            self.mx = max(0, min(self.W - 1, self.mx + dx))
            self.my = max(0, min(self.H - 1, self.my - dy))
            if self.drag is not None:
                win, ox, oy = self.drag
                nx = self.mx - ox
                ny = self.my - oy
                nx = max(-win.w + 80, min(self.W - 80, nx))
                ny = max(0, min(self.H - self.TASKBAR_H - 20, ny))
                if nx != win.x or ny != win.y:
                    win.x, win.y = nx, ny
                    self.need_full = True

    def mouse_press_release(self, left):
        if self.mouse_left and not left:
            self.drag = None
        self.mouse_left = left

    def on_mouse_bytes(self, data):
        n = len(data) // 3
        if n == 0:
            return
        old_mx, old_my = self.mx, self.my
        changed = False
        for i in range(n):
            b0, b1, b2 = data[i * 3], data[i * 3 + 1], data[i * 3 + 2]
            if not (b0 & 8):
                continue
            dx = b1 - 256 if b1 & 0x80 else b1
            dy = b2 - 256 if b2 & 0x80 else b2
            left = bool(b0 & 1)
            ox, oy = self.mx, self.my
            self.mouse_motion(dx, dy)
            changed = True
            if left and not self.mouse_left:
                self.mouse_left = True
                self.mouse_press(self.mx, self.my)
            elif not left and self.mouse_left:
                self.mouse_left = False
                self.drag = None
        if self.need_full:
            return
        if changed:
            # cursor moved without scene change: cheap partial update
            self.unplace_cursor()
            self.place_cursor()
            self.refresh_cursor(old_mx, old_my)

    def on_keys(self, data):
        i = 0
        while i < len(data):
            b = data[i]
            # Linux console function keys: ESC [ [ A/B/C/D/E = F1..F5
            if b == 0x1B and i + 3 < len(data) and data[i + 1] == 0x5B and data[i + 2] == 0x5B:
                code = data[i + 3]
                i += 4
                if code == 0x41:
                    self.open_app("welcome")
                elif code == 0x42:
                    self.open_app("terminal")
                elif code == 0x43:
                    self.open_app("about")
                continue
            # xterm-style function keys: ESC O P/Q/R or ESC [ 11~ / 12~ / 13~
            if b == 0x1B and i + 2 < len(data) and data[i + 1] == 0x4F and data[i + 2] in (0x50, 0x51, 0x52):
                code = data[i + 2]
                i += 3
                self.open_app({0x50: "welcome", 0x51: "terminal", 0x52: "about"}[code])
                continue
            if b == 0x1B and i + 4 < len(data) and data[i + 2:i + 4] in (b"11", b"12", b"13") and data[i + 4:i + 5] == b"~":
                num = data[i + 2:i + 4]
                i += 5
                self.open_app({"11": "welcome", "12": "terminal", "13": "about"}[num.decode()])
                continue
            if b == 0x1B and i + 2 < len(data) and data[i + 1] in (0x5B, 0x4F):
                code = data[i + 2]
                i += 3
                if code == 0x41:
                    self.key_down("UP")
                elif code == 0x42:
                    self.key_down("DOWN")
                elif code == 0x43:
                    self.key_down("RIGHT")
                elif code == 0x44:
                    self.key_down("LEFT")
                continue
            i += 1
            if b == 0x11:  # Ctrl+Q
                self.quit_ui()
                return
            if b in (0x1B,):
                # Esc single
                if self.start_open:
                    self.start_open = False
                    self.need_full = True
                continue
            if b in (0x0C,):  # Ctrl+L
                self.key_down("CTRL_L")
                continue
            if b in (0x03,):
                self.key_down("CTRL_C")
                continue
            if b in (0x0D, 0x0A):
                self.key_down("ENTER")
                continue
            if b in (0x7F, 0x08):
                self.key_down("BACKSPACE")
                continue
            if b == 0x09:
                continue
            if b == 0x00:
                continue
            # decode utf-8 sequence if needed
            if b < 0x80:
                ch = chr(b)
            else:
                need = 1 if b >= 0xC0 and b < 0xE0 else (2 if b >= 0xE0 and b < 0xF0 else 3)
                raw = bytes([b]) + data[i:i + need]
                i += len(raw) - 1
                try:
                    ch = raw.decode("utf-8")
                except Exception:
                    ch = ""
            if ch:
                self.key_char(ch)

    def _terminal_active(self):
        w = self.active
        return w is not None and w.app == "terminal" and not w.minimized

    def key_char(self, ch):
        if self._terminal_active():
            win = self.term if (self.term and self.term is self.active) else self.active
            if win and win.app == "terminal":
                st = win.state
                if st.get("proc") is not None:
                    return
                if len(st.get("input", "")) < 300:
                    st["input"] = st.get("input", "") + ch
                    self.need_full = True
            return
        if ch in ("q", "Q"):
            pass

    def key_down(self, name):
        global_wins = {
            "F1": "welcome", "F2": "terminal", "F3": "about",
        }
        if name == "CTRL_L":
            if self._terminal_active():
                self.active.state["lines"] = []
                self.need_full = True
            return
        if name == "CTRL_C":
            if self._terminal_active():
                self._kill_term_proc(self.active)
                self._term_add_line(self.active, "^C")
                self.need_full = True
            return
        if self._terminal_active():
            win = self.active
            st = win.state
            if name == "ENTER":
                cmd = st.get("input", "")
                st["input"] = ""
                self._term_add_line(win, "root@tempos:~# " + cmd)
                if cmd.strip():
                    st.setdefault("history", []).append(cmd)
                    st["hist_idx"] = len(st["history"])
                if cmd.strip() == "clear":
                    st["lines"] = []
                elif cmd.strip():
                    self.term_run(win, cmd)
                self.need_full = True
                return
            if name == "BACKSPACE":
                st["input"] = st.get("input", "")[:-1]
                self.need_full = True
                return
            if name in ("UP", "DOWN"):
                hist = st.get("history", [])
                if hist:
                    idx = st.get("hist_idx", len(hist))
                    if name == "UP":
                        idx = max(0, idx - 1)
                    else:
                        idx = min(len(hist), idx + 1)
                    st["hist_idx"] = idx
                    st["input"] = hist[idx] if idx < len(hist) else ""
                    self.need_full = True
                return
            if name == "LEFT":
                if self.start_open:
                    self.start_open = False
                    self.need_full = True
                return
            return
        # global functional keys ignored unless mapped
        return

    # -- event loop -----------------------------------------------------------
    def _setup_tty(self):
        try:
            if os.isatty(0):
                self.old_termios = termios.tcgetattr(0)
                tty.setraw(0)
        except Exception:
            self.old_termios = None
        # hide fb console cursor and quiet printk
        try:
            sys.stdout.write("\033[?25l")
            sys.stdout.flush()
        except Exception:
            pass
        try:
            with open("/proc/sys/kernel/printk", "w") as f:
                f.write("1 1 1 1\n")
        except Exception:
            pass

    def _restore_tty(self):
        try:
            sys.stdout.write("\033[?25h\033[0m\n")
            sys.stdout.flush()
        except Exception:
            pass
        if self.old_termios is not None:
            try:
                termios.tcsetattr(0, termios.TCSADRAIN, self.old_termios)
            except Exception:
                pass
            self.old_termios = None

    def _shutdown_ui(self):
        self._restore_tty()
        for win in list(self.windows):
            if win.app == "terminal":
                self._kill_term_proc(win)
        if self.mouse_fd is not None:
            try:
                os.close(self.mouse_fd)
            except Exception:
                pass
            self.mouse_fd = None
        if self.mem is not None:
            try:
                self.mem.close()
            except Exception:
                pass
            self.mem = None
        if self.fb is not None:
            try:
                self.fb.close()
            except Exception:
                pass
            self.fb = None

    def run(self):
        try:
            self.fb = open("/dev/fb0", "r+b", buffering=0)
        except Exception as e:
            self.fb = None
            if self.mem_phys:
                try:
                    mfd = open("/dev/mem", "r+b", buffering=0)
                    self.mem_len = self.stride * self.H
                    self.mem = mmap.mmap(mfd.fileno(), self.mem_len, offset=self.mem_phys)
                    mfd.close()
                except Exception as e2:
                    msg = "TempOS UI: /dev/fb0 (%s) and /dev/mem at 0x%x (%s) unavailable" % (e, self.mem_phys, e2)
                    sys.stderr.write(msg + "\n")
                    try:
                        with open("/dev/kmsg", "w") as k:
                            k.write(msg + "\n")
                    except Exception:
                        pass
                    return 1
            else:
                msg = "TempOS UI: cannot open /dev/fb0: %s (no vesafb address in dmesg)" % e
                sys.stderr.write(msg + "\n")
                try:
                    with open("/dev/kmsg", "w") as k:
                        k.write(msg + "\n")
                except Exception:
                    pass
                return 1
        self._setup_tty()
        mouse_fd = None
        try:
            mouse_fd = os.open("/dev/input/mice", os.O_RDONLY | os.O_NONBLOCK)
        except Exception:
            mouse_fd = None
        self.mouse_fd = mouse_fd
        self.open_app("welcome")
        self.render_scene()
        self.flush_all()
        last_tick = time.time()
        last_blink = 0
        while self.running:
            fds = [0]
            if self.mouse_fd is not None:
                fds.append(self.mouse_fd)
            try:
                r, _, _ = select.select(fds, [], [], 0.05)
            except (InterruptedError, OSError):
                r = []
            if 0 in r:
                try:
                    data = os.read(0, 512)
                except OSError:
                    data = b""
                if data:
                    self.on_keys(data)
                else:
                    time.sleep(0.05)
            if self.mouse_fd is not None and self.mouse_fd in r:
                try:
                    data = os.read(self.mouse_fd, 192)
                except OSError:
                    data = b""
                if data:
                    self.on_mouse_bytes(data)
            self.term_pump()
            # cursor blink in terminal while idle
            now = time.time()
            if now - last_blink > 0.5 and self._terminal_active():
                if self.active.state.get("proc") is None:
                    self.need_full = True
                last_blink = now
            if self.need_full and self.running:
                self.render_scene()
                self.flush_all()
        self._shutdown_ui()
        return 0

    # -- demo screenshot ------------------------------------------------------
    def demo_scene(self, path):
        self.open_app("welcome")
        self.open_app("terminal")
        tw = self.windows[-1]
        tw.x, tw.y = 330, 300
        self.term = tw
        tw.state["lines"] = [
            "TempOS terminal (Gentoo Linux live)",
            "root@tempos:~# uname -sr",
            "Linux 6.18.68",
            "root@tempos:~# df -h /",
            "Filesystem      Size  Used Avail Use% Mounted on",
            "LiveOS_rootfs   8.0G  120M  7.9G   2% /",
            "root@tempos:~# emerge --ask app-editors/nano",
            "[ebuild  R ] app-editors/nano-8.7 [1]",
        ]
        tw.state["input"] = "echo ok"
        self.windows[0].x, self.windows[0].y = 60, 60
        self.active = self.windows[0]
        self.start_open = False
        self.render_scene()
        self.write_ppm(path)

    def write_ppm(self, path):
        c = self.c
        out = bytearray()
        for y in range(self.H):
            off = y * self.stride
            if self.bpp == 2:
                row = c.buf[off:off + self.W * 2]
                for x in range(self.W):
                    v = row[x * 2] | (row[x * 2 + 1] << 8)
                    r = (v >> 11) & 31
                    g = (v >> 5) & 63
                    b = v & 31
                    out += bytes((r * 255 // 31, g * 255 // 63, b * 255 // 31))
            else:
                row = c.buf[off:off + self.W * 4]
                for x in range(self.W):
                    out += bytes((row[x * 4 + 2], row[x * 4 + 1], row[x * 4]))
        with open(path, "wb") as f:
            f.write(b"P6\n%d %d\n255\n" % (self.W, self.H))
            f.write(out)


def main():
    global FONT
    FONT = Font()
    args = sys.argv[1:]
    demo = None
    menu_demo = None
    i = 0
    while i < len(args):
        if args[i] == "--demo" and i + 1 < len(args):
            demo = args[i + 1]
            i += 2
        elif args[i] == "--demo-menu" and i + 1 < len(args):
            menu_demo = args[i + 1]
            i += 2
        else:
            i += 1
    if demo or menu_demo:
        ui = TempOS(demo=True)
        if menu_demo:
            ui.open_app("start")
            ui.start_open = True
            ui.windows = []
            ui.active = None
            ui.render_scene()
            ui.write_ppm(menu_demo)
        else:
            ui.demo_scene(demo)
        return 0
    try:
        ui = TempOS()
        return ui.run()
    except Exception as e:
        import traceback
        traceback.print_exc()
        return 1


if __name__ == "__main__":
    sys.exit(main())
