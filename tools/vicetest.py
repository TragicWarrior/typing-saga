#!/usr/bin/env python3
"""Headless stage-1 checks for Typing Saga.

Boots the disk on Xvfb (no desktop window), then pokes the matrix-scan
debug port. It does not use VICE's keymap: PC mode is a position table
inside the program, and a real C64 is the target.

    python3 tools/vicetest.py build/typingsaga.d64 build/main.lbl
"""

import os
import re
import shutil
import socket
import subprocess
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import consts
import keys

PORT = int(os.environ.get("VICE_PORT", "6610"))
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def labels(path):
    out = {}
    for line in open(path):
        parts = line.split()
        if len(parts) == 3 and parts[0] == "al":
            out[parts[2].lstrip(".")] = int(parts[1], 16)
    return out


class Monitor:
    """One socket for the whole run.

    VICE 3.9 serves a single monitor client. Closing that socket makes
    the next connection read nothing, so this socket stays open and each
    command ends with x, which resumes the CPU.
    """

    PROMPT = re.compile(rb"\(C:\$[0-9a-f]{4}\) $")

    def __init__(self):
        self.held = None

    def attach(self, timeout=25):
        deadline = time.time() + timeout
        last = "not started"
        while time.time() < deadline:
            try:
                self.held = socket.create_connection(
                    ("127.0.0.1", PORT), timeout=2)
                return
            except OSError as exc:
                last = str(exc)
                time.sleep(0.15)
        raise SystemExit("FAIL monitor: %s" % last)

    def close(self):
        sock = self.held
        self.held = None
        if sock is None:
            return
        try:
            sock.sendall(b"quit\n")
        except OSError:
            pass
        try:
            sock.close()
        except OSError:
            pass

    def cmd(self, text, wait=0.25):
        if self.held is None:
            self.attach()
        sock = self.held
        out = b""
        try:
            for line in text.split("\n"):
                sock.sendall((line + "\n").encode())
                chunk = b""
                deadline = time.time() + 5 + wait
                late = False
                sock.settimeout(0.2)
                done = False
                while not done:
                    if time.time() >= deadline:
                        if not late and not self.PROMPT.search(chunk):
                            late = True
                            deadline = time.time() + 10
                            continue
                        break
                    try:
                        data = sock.recv(65536)
                    except socket.timeout:
                        data = b""
                    if data:
                        chunk += data
                    elif not chunk:
                        continue
                    while True:
                        prompts = list(self.PROMPT.finditer(chunk))
                        if not prompts or prompts[-1].end() != len(chunk):
                            break
                        sock.settimeout(0.06)
                        try:
                            more = sock.recv(65536)
                        except socket.timeout:
                            more = b""
                        sock.settimeout(0.2)
                        if more:
                            chunk += more
                            continue
                        if b"\n" in chunk or line[:1] in ">sxq":
                            done = True
                        break
                out += chunk
        except OSError:
            self.held = None
            try:
                sock.close()
            except OSError:
                pass
            return out.decode(errors="replace")
        try:
            if self.PROMPT.search(out):
                sock.sendall(b"x\n")
            else:
                self.held = None
                sock.close()
        except OSError:
            self.held = None
            try:
                sock.close()
            except OSError:
                pass
        return out.decode(errors="replace")

    def peek(self, addr, n=1):
        return self.peek_many([(addr, n)])[0]

    def peek_many(self, ranges):
        text = "\n".join("m %04x %04x" % (a, a + n - 1) for a, n in ranges)
        total = sum(n for _, n in ranges)
        last = ""
        for attempt in range(3):
            out = self.cmd(text, wait=0.3 + total / 1500 + 0.2 * attempt)
            try:
                return self._mem_from(out, ranges)
            except RuntimeError:
                last = out
                time.sleep(0.1)
        raise RuntimeError("short memory dump: %r" % (last[:240],))

    def poke_many(self, writes):
        lines = []
        for addr, val in writes:
            if isinstance(val, int):
                blob = "%02x" % (val & 0xFF)
            else:
                blob = " ".join("%02x" % (b & 0xFF) for b in val)
            lines.append("> %04x %s" % (addr, blob))
        self.cmd("\n".join(lines), wait=0.15)

    def _mem_from(self, out, ranges):
        mem = {}
        for line in out.splitlines():
            match = re.search(r">C:([0-9a-f]{4})\s+(.*)", line)
            if not match:
                continue
            addr = int(match.group(1), 16)
            hexpart = re.split(r"\s{3,}", match.group(2), maxsplit=1)[0]
            for tok in hexpart.split()[:16]:
                if not re.fullmatch(r"[0-9a-f]{2}", tok):
                    break
                mem[addr] = int(tok, 16)
                addr += 1
        try:
            return [[mem[a + i] for i in range(n)] for a, n in ranges]
        except KeyError:
            raise RuntimeError("short memory dump")


class Emulator:
    """x64sc on a private Xvfb display. No window on the desktop."""

    def __init__(self, disk):
        self.disk = os.path.abspath(disk)
        self.xvfb = None
        self.vice = None
        self.log = None
        self.mon = None

    def __enter__(self):
        try:
            self._launch()
            self.mon = Monitor()
            self.mon.attach()
            return self.mon
        except BaseException:
            self._kill()
            raise

    def _launch(self):
        env = dict(os.environ)
        env["DISPLAY"] = self._start_xvfb()
        env.pop("WAYLAND_DISPLAY", None)
        env["GDK_BACKEND"] = "x11"
        log_path = os.path.join(ROOT, "build", "vice-test.log")
        self.log = open(log_path, "w")
        self.vice = subprocess.Popen(
            ["x64sc", "-ntsc", "+sound", "+confirmonexit",
             "-warp", "-autostart-warp",
             "-remotemonitor",
             "-remotemonitoraddress", "ip4://127.0.0.1:%d" % PORT,
             "-autostartprgmode", "1", self.disk],
            stdout=self.log, stderr=subprocess.STDOUT, env=env, cwd=ROOT)

    def _start_xvfb(self):
        if not shutil.which("Xvfb"):
            raise SystemExit("Xvfb is not installed")
        read_fd, write_fd = os.pipe()
        self.xvfb = subprocess.Popen(
            ["Xvfb", "-displayfd", str(write_fd),
             "-screen", "0", "1024x768x24", "-nolisten", "tcp"],
            pass_fds=(write_fd,),
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        os.close(write_fd)
        with os.fdopen(read_fd) as handle:
            num = handle.readline().strip()
        if not num:
            raise SystemExit("Xvfb did not start")
        return ":" + num

    def __exit__(self, *exc):
        if self.mon:
            self.mon.close()
        self._kill()
        return False

    def _kill(self):
        time.sleep(0.3)
        for proc in (self.vice, self.xvfb):
            if proc and proc.poll() is None:
                proc.terminate()
                try:
                    proc.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    proc.kill()
        if self.log:
            self.log.close()
            self.log = None


def u16(data):
    return data[0] + 256 * data[1]


def wait_frames(mon, lab, n, timeout=5):
    """Let at least n raster frames run. The monitor pauses the CPU,
    so the count is the gap between peeks."""
    start = u16(mon.peek(lab["frames"], 2))
    deadline = time.time() + timeout
    while True:
        now = u16(mon.peek(lab["frames"], 2))
        if ((now - start) & 0xFFFF) >= n:
            return now
        if time.time() > deadline:
            raise RuntimeError("frames stuck at %d" % now)
        time.sleep(0.02)


def wait_ready(mon, lab, timeout=60):
    deadline = time.time() + timeout
    last = None
    while time.time() < deadline:
        try:
            flag = mon.peek(lab["ready"])[0]
        except (RuntimeError, OSError) as exc:
            last = str(exc)
            time.sleep(0.2)
            continue
        if flag == 1:
            wait_frames(mon, lab, 2)
            return True
        time.sleep(0.1)
    return last


def shot(mon, path):
    mon.cmd('screenshot "%s" 2' % path, wait=1.0)
    return os.path.isfile(path) and os.path.getsize(path) > 1000


def tap(mon, lab, key, shift=0):
    """Press and release one matrix key. Two stable frames arm it."""
    mon.poke_many([
        (lab["dbg_col"], key["col"]),
        (lab["dbg_shift"], 1 if shift else 0),
        (lab["dbg_row"], key["row"]),
    ])
    wait_frames(mon, lab, 4)
    mon.poke_many([
        (lab["dbg_row"], 0xFF),
        (lab["dbg_shift"], 0),
    ])
    wait_frames(mon, lab, 4)


def text_at(c, row, col):
    return c["SCREEN"] + (c["TEXT_ROW"] + row) * 40 + c["TEXT_COL"] + col


def cell_addr(c, row, col):
    return c["SCREEN"] + row * 40 + col


def peek_chars(mon, addr, n):
    """Screen codes with the reverse bit cleared."""
    return bytes(b & 0x7F for b in mon.peek(addr, n))


def poke_mouse(mon, lab, x, y, btn):
    """Absolute pointer poke. The CPU stays frozen until the pokes land."""
    mon.poke_many([
        (lab["dbg_mx"], x & 255),
        (lab["dbg_mx"] + 1, (x >> 8) & 255),
        (lab["dbg_my"], y & 255),
        (lab["dbg_mbtn"], btn & 255),
        (lab["dbg_mouse"], 1),
    ])
    wait_frames(mon, lab, 4)


def screen_text(data):
    chars = []
    for byte in data:
        if 1 <= byte <= 26:
            chars.append(chr(byte + 64))
        elif 32 <= byte < 127:
            chars.append(chr(byte))
        else:
            chars.append(".")
    return "".join(chars)


def main():
    disk, lbl_path = sys.argv[1], sys.argv[2]
    lab = labels(lbl_path)
    for name in ("ready", "layout_mode", "frames", "dbg_row", "dbg_col",
                 "dbg_shift", "screen_id", "menu_sel", "dbg_mouse",
                 "mouse_x", "mouse_y"):
        if name not in lab:
            raise SystemExit("label file has no %s" % name)
    c = consts.load()
    built = keys.build()
    by_name = {key["name"]: key for key in built["keys"]}
    color_bin = open(os.path.join(ROOT, "src", "gen", "color.bin"), "rb").read()
    shots = os.path.join(ROOT, "build", "shots")
    os.makedirs(shots, exist_ok=True)
    fails = []

    def check(name, ok, detail=""):
        if ok:
            print("PASS %s" % name)
        else:
            extra = (" " + detail) if detail else ""
            print("FAIL %s%s" % (name, extra))
            fails.append(name)

    with Emulator(disk) as mon:
        ready = wait_ready(mon, lab)
        if ready is not True:
            try:
                raw = mon.peek(0x0400, 240)
                shown = screen_text(raw)
            except (RuntimeError, OSError) as exc:
                shown = "no dump (%s)" % exc
            log_path = os.path.join(ROOT, "build", "vice-test.log")
            print("FAIL boot ready flag never set (%s)" % ready)
            print("screen $0400: %s" % shown)
            print("log: %s" % log_path)
            return 1
        check("boot", True)

        dd00 = mon.peek(0xDD00)[0]
        d018 = mon.peek(0xD018)[0]
        d016 = mon.peek(0xD016)[0]
        d011 = mon.peek(0xD011)[0]
        # $D018 bit 0 is not stored by the VIC, so a write of $12 reads
        # back as $13. The screen and font pointers are bits 1-7.
        check("vic_bank",
              (dd00 & 3) == c["VIC_BANK_BITS"] and (d018 & 0xFE) == c["D018_VALUE"],
              "dd00=%02x d018=%02x" % (dd00, d018))
        check("vic_mode",
              (d016 & 0x18) == 0x18 and (d011 & 0x20) == 0 and (d011 & 0x10) != 0,
              "d016=%02x d011=%02x" % (d016, d011))

        play = open(os.path.join(ROOT, "play.sh")).read()
        check("play_mouse", "-controlport1device 3" in play)

        title = peek_chars(mon, cell_addr(
            c, c["TITLE_NAME_ROW"], c["TITLE_NAME_COL"]), c["TITLE_NAME_LEN"])
        hint = peek_chars(mon, cell_addr(
            c, c["TITLE_HINT_ROW"], c["TITLE_HINT_COL"]), c["TITLE_HINT_LEN"])
        check("title",
              title == b"TYPING SAGA" and hint == b"PRESS RETURN OR CLICK"
              and mon.peek(lab["screen_id"])[0] == c["SCR_TITLE"],
              "got %r %r id=%d" % (title, hint, mon.peek(lab["screen_id"])[0]))
        check("shot_title", shot(mon, os.path.join(shots, "01_title.png")))
        check("sprite_on", (mon.peek(0xD015)[0] & 1) == 1,
              "d015=%02x" % mon.peek(0xD015)[0])

        # Raw pot 8 -> count 4. From a synced 0 that is +4 pixels.
        # Raw 124 -> count 62. (62 - 4) & 63 = 58, which is -6.
        mon.poke_many([
            (lab["dbg_potx"], 0),
            (lab["dbg_poty"], 0),
            (lab["dbg_psync"], 1),
            (lab["dbg_mouse"], 2),
        ])
        wait_frames(mon, lab, 4)
        x0 = u16(mon.peek(lab["mouse_x"], 2))
        mon.poke_many([(lab["dbg_potx"], 8)])
        wait_frames(mon, lab, 4)
        x1 = u16(mon.peek(lab["mouse_x"], 2))
        check("mouse_dx", x1 == x0 + 4, "x %d -> %d" % (x0, x1))
        mon.poke_many([(lab["dbg_potx"], 124)])
        wait_frames(mon, lab, 4)
        x2 = u16(mon.peek(lab["mouse_x"], 2))
        check("mouse_wrap", x2 == x1 - 6, "x %d -> %d" % (x1, x2))

        poke_mouse(mon, lab, 100, 80, 0)
        sx = mon.peek(0xD000)[0]
        sy = mon.peek(0xD001)[0]
        sh = mon.peek(0xD010)[0]
        check("mouse_sprite", sx == 124 and sy == 130 and (sh & 1) == 0,
              "sprite %d,%d hi=%02x" % (sx, sy, sh))

        tap(mon, lab, by_name["return"])
        start = peek_chars(mon, cell_addr(
            c, c["MENU_ITEM0_ROW"], c["MENU_ITEM_COL"]), c["MENU_START_LEN"])
        check("menu",
              mon.peek(lab["screen_id"])[0] == c["SCR_MENU"]
              and start == b"Start" and mon.peek(lab["menu_sel"])[0] == 0,
              "id=%d sel=%d %r" % (mon.peek(lab["screen_id"])[0],
                                   mon.peek(lab["menu_sel"])[0], start))
        check("shot_menu", shot(mon, os.path.join(shots, "02_menu.png")))

        hx = c["MENU_ITEM_COL"] * 8 + 4
        hy = c["MENU_ITEM1_ROW"] * 8 + 4
        poke_mouse(mon, lab, hx, hy, 0)
        check("menu_hover", mon.peek(lab["menu_sel"])[0] == 1,
              "sel=%d" % mon.peek(lab["menu_sel"])[0])
        poke_mouse(mon, lab, hx, hy, 1)
        poke_mouse(mon, lab, hx, hy, 0)
        pc_item = peek_chars(mon, cell_addr(
            c, c["MENU_ITEM0_ROW"], c["MENU_ITEM_COL"]), c["SET_PC_LEN"])
        c64_item = peek_chars(mon, cell_addr(
            c, c["MENU_ITEM1_ROW"], c["MENU_ITEM_COL"]), c["SET_C64_LEN"])
        check("settings_click",
              mon.peek(lab["screen_id"])[0] == c["SCR_SETTINGS"]
              and pc_item == b"Mimic PC layout (default)"
              and c64_item == b"Use C64 layout",
              "id=%d %r %r" % (mon.peek(lab["screen_id"])[0], pc_item, c64_item))
        check("shot_settings", shot(mon, os.path.join(shots, "03_settings.png")))

        tap(mon, lab, by_name["stop"])
        check("menu_back", mon.peek(lab["screen_id"])[0] == c["SCR_MENU"],
              "id=%d" % mon.peek(lab["screen_id"])[0])
        tap(mon, lab, by_name["cud"])
        check("menu_down", mon.peek(lab["menu_sel"])[0] == 1,
              "sel=%d" % mon.peek(lab["menu_sel"])[0])
        tap(mon, lab, by_name["cud"], shift=1)
        check("menu_up", mon.peek(lab["menu_sel"])[0] == 0,
              "sel=%d" % mon.peek(lab["menu_sel"])[0])
        tap(mon, lab, by_name["return"])

        kb_off = c["KB_ROW"] * 40
        kb = mon.peek(c["COLORRAM"] + kb_off, 400)
        want = list(color_bin[kb_off:kb_off + 400])
        got = [byte & 0x0F for byte in kb]
        bad = sum(1 for a, b in zip(got, want) if a != b)
        inks = (c["COL_INDEX"] == 7 and c["COL_MIDDLE"] == 3
                and c["COL_RING"] == 5 and c["COL_PINKY"] == 1
                and c["COL_THUMB"] == 4)
        letter = by_name["A"]
        space = by_name["space"]
        space_ink = next(col for _off, col in space["cells"] if col & 8) & 7
        check("finger_colors",
              bad == 0 and inks and letter["cells"][0][1] == c["COL_PINKY"]
              and space_ink == c["COL_THUMB"]
              and mon.peek(lab["screen_id"])[0] == c["SCR_TYPE"],
              "%d colour bytes differ" % bad)

        status_addr = c["SCREEN"] + c["STATUS_ROW"] * 40 + c["STATUS_COL"]
        pc_text = "Mimic PC layout (default)"
        c64_text = "Use C64 layout".ljust(c["STATUS_LEN"])
        status = mon.peek(status_addr, c["STATUS_LEN"])
        layout = mon.peek(lab["layout_mode"])[0]
        check("layout_pc", layout == 0, "mode=%d" % layout)
        check("status_pc", bytes(status) == pc_text.encode(),
              "got %r" % bytes(status))

        tap(mon, lab, letter)
        cell = mon.peek(text_at(c, 0, 0))[0]
        cursor = mon.peek(text_at(c, 0, 1))[0]
        check("echo_a", cell == ord("a") and cursor == c["CURSOR_CH"],
              "cell=%d cursor=%d" % (cell, cursor))

        legend_off, legend_col = letter["cells"][0]
        body_off, body_col = next(
            pair for pair in letter["cells"] if pair[1] & 8)
        mon.poke_many([
            (lab["dbg_col"], letter["col"]),
            (lab["dbg_shift"], 0),
            (lab["dbg_row"], letter["row"]),
        ])
        wait_frames(mon, lab, 4)
        legend_at = c["SCREEN"] + legend_off
        lit_legend = mon.peek(c["COLORRAM"] + legend_off)[0] & 0x0F
        lit_body = mon.peek(c["COLORRAM"] + body_off)[0] & 0x0F
        lit_glyph = mon.peek(legend_at)[0]
        mon.poke_many([
            (lab["dbg_row"], 0xFF),
            (lab["dbg_shift"], 0),
        ])
        wait_frames(mon, lab, 4)
        dim_legend = mon.peek(c["COLORRAM"] + legend_off)[0] & 0x0F
        dim_body = mon.peek(c["COLORRAM"] + body_off)[0] & 0x0F
        dim_glyph = mon.peek(legend_at)[0]
        # Held: normal letter in the finger ink, black multicolor face.
        # Released: reverse glyph (code + 128) and the original colours.
        check("key_light",
              lit_glyph == ord("A") and lit_legend == legend_col
              and lit_body == ((1 << 3) | c["LIT_FACE"])
              and dim_glyph == (ord("A") | 128)
              and dim_legend == (legend_col & 0x0F)
              and dim_body == (body_col & 0x0F),
              "lit %d/%d g%d dim %d/%d g%d" % (
                  lit_legend, lit_body, lit_glyph, dim_legend, dim_body, dim_glyph))
        # The hold above typed a second "a". Delete it so later cells line up.
        tap(mon, lab, by_name["del"])

        tap(mon, lab, by_name["2"], shift=1)
        at_cell = mon.peek(text_at(c, 0, 1))[0]
        check("echo_shift2_pc", at_cell == ord("@"), "cell=%d" % at_cell)

        tap(mon, lab, by_name["del"])
        after_del = mon.peek(text_at(c, 0, 1))[0]
        kept = mon.peek(text_at(c, 0, 0))[0]
        check("echo_del", kept == ord("a") and after_del == c["CURSOR_CH"],
              "kept=%d cursor=%d" % (kept, after_del))

        tap(mon, lab, by_name["return"])
        row1 = mon.peek(text_at(c, 1, 0))[0]
        check("echo_return", row1 == c["CURSOR_CH"], "cell=%d" % row1)

        colon = by_name["colon"]
        colon_addr = c["SCREEN"] + colon["cells"][0][0]
        tap(mon, lab, colon)
        semi = mon.peek(text_at(c, 1, 0))[0]
        check("echo_colon_pc", semi == ord(";"), "cell=%d" % semi)

        typed_png = os.path.join(shots, "04_typed.png")
        check("shot_typed", shot(mon, typed_png), typed_png)

        tap(mon, lab, by_name["f1"])
        check("f1_ignored", mon.peek(lab["layout_mode"])[0] == 0,
              "mode=%d" % mon.peek(lab["layout_mode"])[0])

        # Settings, then back through the menu onto a fresh typing screen.
        tap(mon, lab, by_name["stop"])
        tap(mon, lab, by_name["cud"])
        tap(mon, lab, by_name["return"])
        tap(mon, lab, by_name["cud"])
        tap(mon, lab, by_name["return"])
        tap(mon, lab, by_name["stop"])
        tap(mon, lab, by_name["return"])
        layout = mon.peek(lab["layout_mode"])[0]
        status = bytes(mon.peek(status_addr, c["STATUS_LEN"]))
        legend = mon.peek(colon_addr)[0]
        check("layout_c64", layout == 1, "mode=%d" % layout)
        check("status_c64", status == c64_text.encode(), "got %r" % status)
        check("legend_c64", legend == (ord(":") | 128), "glyph=%d" % legend)

        tap(mon, lab, colon)
        colon_c64 = mon.peek(text_at(c, 0, 0))[0]
        check("echo_colon_c64", colon_c64 == ord(":"), "cell=%d" % colon_c64)

        tap(mon, lab, by_name["2"], shift=1)
        quote = mon.peek(text_at(c, 0, 1))[0]
        check("echo_shift2_c64", quote == ord('"'), "cell=%d" % quote)

        c64_png = os.path.join(shots, "05_c64.png")
        check("shot_c64", shot(mon, c64_png), c64_png)

        tap(mon, lab, by_name["stop"])
        tap(mon, lab, by_name["cud"])
        tap(mon, lab, by_name["return"])
        tap(mon, lab, by_name["cud"], shift=1)
        tap(mon, lab, by_name["return"])
        tap(mon, lab, by_name["stop"])
        tap(mon, lab, by_name["return"])
        layout = mon.peek(lab["layout_mode"])[0]
        status = bytes(mon.peek(status_addr, c["STATUS_LEN"]))
        legend = mon.peek(colon_addr)[0]
        check("layout_pc_again", layout == 0, "mode=%d" % layout)
        check("status_pc_again", status == pc_text.encode(), "got %r" % status)
        check("legend_pc_again", legend == (ord(";") | 128), "glyph=%d" % legend)

    return 1 if fails else 0


if __name__ == "__main__":
    sys.exit(main())
