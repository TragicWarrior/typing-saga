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
import gen_lessons
import gen_map
import glyphs
import keys
import student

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

    def __init__(self, disk, printer=False):
        self.disk = os.path.abspath(disk)
        self.printer = printer
        self.print_path = os.path.join(ROOT, "build", "print", "device4.txt")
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
        cmd = ["x64sc", "-ntsc", "+sound", "+confirmonexit",
               "-warp", "-autostart-warp",
               "-remotemonitor",
               "-remotemonitoraddress", "ip4://127.0.0.1:%d" % PORT,
               "+drive8truedrive", "-virtualdev8", "-iecdevice8",
               "-attach8rw",
               "-autostartprgmode", "1"]
        if self.printer:
            # Same device-4 text file play.sh --printer asks VICE for.
            os.makedirs(os.path.dirname(self.print_path), exist_ok=True)
            try:
                os.remove(self.print_path)
            except FileNotFoundError:
                pass
            # -device4 1 is the filesystem printer. VICE 3.9 leaves it
            # off the bus until -iecdevice4, so OPEN looks fine and
            # CHKOUT then reports device not present.
            cmd += ["-device4", "1", "-iecdevice4", "-pr4drv", "ascii",
                    "-pr4output", "text", "-pr4txtdev", "0",
                    "-prtxtdev1", self.print_path]
        cmd.append(self.disk)
        self.vice = subprocess.Popen(
            cmd, stdout=self.log, stderr=subprocess.STDOUT, env=env, cwd=ROOT)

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


def wait_frames(mon, lab, n, timeout=15):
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


def cell_ink(mon, c, row, col):
    return mon.peek(c["COLORRAM"] + row * 40 + col)[0] & 15


def peek_chars(mon, addr, n):
    """Screen codes with the reverse bit cleared."""
    return bytes(b & 0x7F for b in mon.peek(addr, n))


def vic_color(mon, addr):
    """VIC colour registers read back with the high nibble set."""
    return mon.peek(addr)[0] & 15


def wait_settled_map(mon, lab, c, zone, name, start_i, start, timeout=15):
    """Wait until show_map has finished, not merely until prog_zone changes.

    prog_zone and screen_id flip before the new image and sprite are
    written, so a wait on those two alone samples the old screen.
    """
    name_col = (40 - len(name)) // 2
    sprite_x = start["col"] * 8 + c["SPRITE_X0"]
    want_x = sprite_x & 255
    want_y = start["row"] * 8 + c["SPRITE_Y0"]
    want_hi = 2 if sprite_x >= 256 else 0
    deadline = time.time() + timeout
    while time.time() < deadline:
        if (mon.peek(lab["prog_zone"])[0] == zone
                and mon.peek(lab["screen_id"])[0] == c["SCR_MAP"]
                and mon.peek(lab["map_node"])[0] == start_i
                and peek_chars(mon, cell_addr(c, 0, name_col), len(name))
                == name.encode()
                and mon.peek(0xD002)[0] == want_x
                and mon.peek(0xD003)[0] == want_y
                and (mon.peek(0xD010)[0] & 2) == want_hi):
            wait_frames(mon, lab, 2)
            return True
        time.sleep(0.05)
    return False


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


def glyph_key(by_name, ch):
    """Matrix key that types this lesson character unshifted."""
    if ch == " ":
        return by_name["space"]
    if ch in (";", ":"):
        return by_name["colon"]
    return by_name[ch.upper()]


def type_chars(mon, lab, by_name, text):
    """Type text. The debug clock is set before the last key, so the
    grade does not depend on the CIA."""
    if not text:
        return
    last = len(text) - 1
    for index, ch in enumerate(text):
        if index == last:
            mon.poke_many([
                (lab["dbg_secs"], 10),
                (lab["dbg_secs"] + 1, 0),
                (lab["dbg_time"], 1),
            ])
        tap(mon, lab, glyph_key(by_name, ch))


def wait_node(mon, lab, node, timeout=4):
    """Poll until the traveller's node matches. Returns the last id."""
    deadline = time.time() + timeout
    got = None
    while time.time() < deadline:
        got = mon.peek(lab["map_node"])[0]
        if got == node:
            return got
        time.sleep(0.02)
    return got


def node_named(built, kind, number=None):
    for index, node in enumerate(built["nodes"]):
        if node["type"] != kind:
            continue
        if number is None or node["number"] == number:
            return index, node
    raise SystemExit("missing node")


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


def c1541_dir(path):
    proc = subprocess.run(
        ["c1541", path, "-dir"], capture_output=True, text=True)
    return proc.stdout


REPORT_TEXT = (
    "TYPING SAGA REPORT CARD\n"
    "NAME ADA\n"
    "SESSION 4\n"
    "LAYOUT Mimic PC layout\n"
    "Z1 S1 NET 36 ACC 97 **\n"
    "Z1 S2 NET 20 ACC 90 *\n"
    "BEST 36\n"
    "GRADE B\n"
    "WORST f d\n"
    "CHANGE +6\n"
)


def check_report(mon, lab, c, by_name, check):
    """STOP back to the menu, poke this session, and print the card.

    show_map replaces NODE_NONE with the start cell, and leave_map
    saves that cell. Restore the sentinel first so ADA.TS stays the
    lesson result. The session pokes happen after that save.
    """
    mon.poke_many([(lab["map_node"], 0xFF)])
    tap(mon, lab, by_name["stop"])
    item = peek_chars(mon, cell_addr(
        c, c["MENU_ITEM2_ROW"], c["MENU_ITEM_COL"]), c["MENU_PRINT_LEN"])
    check("report_menu",
          mon.peek(lab["screen_id"])[0] == c["SCR_MENU"]
          and mon.peek(lab["menu_sel"])[0] == 0
          and item == b"Print report card",
          "id=%d sel=%d %r" % (
              mon.peek(lab["screen_id"])[0],
              mon.peek(lab["menu_sel"])[0], item))
    plain = mon.peek(lab["pc_plain"], 64)
    try:
        fi = plain.index(ord("f"))
        di = plain.index(ord("d"))
    except ValueError:
        check("report_keys", False, "pc_plain has no f/d")
        return
    counts = bytearray(64)
    counts[fi] = 3
    counts[di] = 1
    mon.poke_many([
        (lab["sess_n"], 2),
        (lab["sess_log"], bytes([
            1, 1, 36, 97, 2,
            1, 2, 20, 90, 1,
        ])),
        (lab["sess_prior"], bytes([30, 0, 0, 0, 0, 0, 0, 0])),
        (lab["sessions"], bytes([4, 0])),
        (lab["layout_mode"], 0),
        (lab["sess_keys"], bytes(counts)),
    ])
    tap(mon, lab, by_name["cud"])
    tap(mon, lab, by_name["cud"])
    check("report_sel", mon.peek(lab["menu_sel"])[0] == 2,
          "sel=%d" % mon.peek(lab["menu_sel"])[0])
    tap(mon, lab, by_name["return"])
    banner = peek_chars(mon, cell_addr(
        c, c["DISK_MSG_ROW"], c["DISK_MSG_COL"]), c["MSG_PRINTED_LEN"])
    ink = cell_ink(mon, c, c["DISK_MSG_ROW"], c["DISK_MSG_COL"])
    check("report_printed",
          mon.peek(lab["screen_id"])[0] == c["SCR_MENU"]
          and banner == b"PRINTED" and ink == c["LES_OK"],
          "id=%d %r ink=%d" % (
              mon.peek(lab["screen_id"])[0], banner, ink))


def check_report_file(check):
    """VICE's ascii driver writes the page as the printer channel closes."""
    path = os.path.join(ROOT, "build", "print", "device4.txt")
    try:
        raw = open(path, "rb").read()
    except OSError as exc:
        check("report_page", False, str(exc))
        return
    text = raw.replace(b"\r\n", b"\n").replace(b"\r", b"\n").decode("latin1")
    check("report_page", text.strip("\n") == REPORT_TEXT.strip("\n"),
          repr(raw[:400]))


def check_student_disk(disk, lab, c, by_name, check):
    """The suite leaves ADA.TS. Final zone is 1: the last save is the
    tunnel home. Passed stops, the lesson-1 scores, and one session
    are what that save should hold. A .TN-only disk is then renamed
    by the roster on the next boot."""
    listing = c1541_dir(disk).lower()
    check("dir_ada", '"ada.ts"' in listing and "seq" in listing, listing[-300:])
    try:
        raw = student.read_named(disk, "ADA.TS")
        got = student.decode(raw)
    except (SystemExit, ValueError) as exc:
        check("student_file", False, str(exc))
        return
    ok = (got["ver"] == 1 and got["zone"] == 1 and got["node"] == 0xFF
          and got["passed"][0] == 7 and (got["open"] & 2) != 0
          and got["wpm"][0] == 36 and got["acc"][0] == 97
          and got["stars"][0] == 2 and got["sessions"] >= 1
          and any(got["keys"]))
    check("student_file", ok,
          "zone=%d node=%d passed=%d open=%d wpm=%d acc=%d stars=%d sess=%d" % (
              got["zone"], got["node"], got["passed"][0], got["open"],
              got["wpm"][0], got["acc"][0], got["stars"][0], got["sessions"]))
    if not ok:
        return
    student.rename_entry(disk, "ADA.TS", "ADA.TN")
    renamed = c1541_dir(disk).lower()
    check("dir_tn", '"ada.tn"' in renamed and '"ada.ts"' not in renamed,
          renamed[-300:])
    with Emulator(disk) as mon:
        ready = wait_ready(mon, lab)
        if ready is not True:
            check("recover_boot", False, str(ready))
            return
        tap(mon, lab, by_name["return"])
        ada = peek_chars(mon, cell_addr(
            c, c["WHO_ROW0"], c["MENU_ITEM_COL"]), 3)
        check("recover_who",
              mon.peek(lab["screen_id"])[0] == c["SCR_WHO"] and ada == b"ADA",
              "id=%d %r" % (mon.peek(lab["screen_id"])[0], ada))
        tap(mon, lab, by_name["return"])
        check("recover_load",
              mon.peek(lab["screen_id"])[0] == c["SCR_MENU"]
              and mon.peek(lab["prog_zone"])[0] == 1
              and mon.peek(lab["prog_passed"])[0] == 7,
              "id=%d zone=%d passed=%d" % (
                  mon.peek(lab["screen_id"])[0],
                  mon.peek(lab["prog_zone"])[0],
                  mon.peek(lab["prog_passed"])[0]))
        tap(mon, lab, by_name["cud"])
        tap(mon, lab, by_name["cud"])
        tap(mon, lab, by_name["return"])
        missing = peek_chars(mon, cell_addr(
            c, c["DISK_MSG_ROW"], c["DISK_MSG_COL"]), c["MSG_NOPRN_LEN"])
        check("report_none",
              mon.peek(lab["screen_id"])[0] == c["SCR_MENU"]
              and mon.peek(lab["menu_sel"])[0] == 2
              and missing == b"NO PRINTER",
              "id=%d sel=%d %r" % (
                  mon.peek(lab["screen_id"])[0],
                  mon.peek(lab["menu_sel"])[0], missing))
    time.sleep(0.5)
    done = c1541_dir(disk).lower()
    check("dir_recovered",
          '"ada.ts"' in done and '"ada.tn"' not in done, done[-300:])


def main():
    disk, lbl_path = sys.argv[1], sys.argv[2]
    lab = labels(lbl_path)
    for name in ("ready", "layout_mode", "frames", "dbg_row", "dbg_col",
                 "dbg_shift", "screen_id", "menu_sel", "dbg_mouse",
                 "mouse_x", "mouse_y", "map_node", "prog_zone",
                 "prog_passed", "dbg_pass", "dbg_stars",
                 "sess_gross", "sess_net", "sess_acc", "sess_stars",
                 "les_errors", "dbg_time", "dbg_secs", "name_len",
                 "sess_n", "sess_log", "sess_prior", "sess_keys",
                 "sessions", "pc_plain", "stu_name"):
        if name not in lab:
            raise SystemExit("label file has no %s" % name)
    c = consts.load()
    built = keys.build()
    by_name = {key["name"]: key for key in built["keys"]}
    color_bin = open(os.path.join(ROOT, "src", "gen", "color.bin"), "rb").read()
    shots = os.path.join(ROOT, "build", "shots")
    os.makedirs(shots, exist_ok=True)
    # Saves land on this copy. build/typingsaga.d64 stays the image make wrote.
    disk = os.path.join(ROOT, "build", "test-run.d64")
    shutil.copyfile(sys.argv[1], disk)
    fails = []

    def check(name, ok, detail=""):
        if ok:
            print("PASS %s" % name)
        else:
            extra = (" " + detail) if detail else ""
            print("FAIL %s%s" % (name, extra))
            fails.append(name)

    try:
        student._self_check()
        check("student_py", True)
    except SystemExit as exc:
        check("student_py", False, str(exc))
        return 1

    with Emulator(disk, printer=True) as mon:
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
        y0 = mon.peek(lab["mouse_y"])[0]
        mon.poke_many([(lab["dbg_poty"], 8)])
        wait_frames(mon, lab, 4)
        y1 = mon.peek(lab["mouse_y"])[0]
        check("mouse_dy_up", y1 == (y0 - 4) & 255, "y %d -> %d" % (y0, y1))

        poke_mouse(mon, lab, 100, 80, 0)
        sx = mon.peek(0xD000)[0]
        sy = mon.peek(0xD001)[0]
        sh = mon.peek(0xD010)[0]
        check("mouse_sprite", sx == 124 and sy == 130 and (sh & 1) == 0,
              "sprite %d,%d hi=%02x" % (sx, sy, sh))

        tap(mon, lab, by_name["return"])
        who = peek_chars(mon, cell_addr(
            c, c["MENU_TITLE_ROW"], c["WHO_TITLE_COL"]), c["WHO_TITLE_LEN"])
        newbie = peek_chars(mon, cell_addr(
            c, c["WHO_ROW0"], c["MENU_ITEM_COL"]), c["NEW_LEN"])
        check("who_empty",
              mon.peek(lab["screen_id"])[0] == c["SCR_WHO"]
              and who == b"WHO'S TYPING?" and newbie == b"NEW STUDENT"
              and mon.peek(lab["menu_sel"])[0] == 0,
              "id=%d %r %r" % (mon.peek(lab["screen_id"])[0], who, newbie))
        check("shot_who", shot(mon, os.path.join(shots, "09_who.png")))

        tap(mon, lab, by_name["return"])
        hint = peek_chars(mon, cell_addr(
            c, c["NAME_HINT_ROW"], c["NAME_HINT_COL"]), c["NAME_HINT_LEN"])
        check("name_screen",
              mon.peek(lab["screen_id"])[0] == c["SCR_NAME"]
              and hint == b"LETTERS DIGITS SPACE .",
              "id=%d %r" % (mon.peek(lab["screen_id"])[0], hint))
        check("shot_name", shot(mon, os.path.join(shots, "10_name.png")))
        tap(mon, lab, by_name["comma"])
        check("name_comma", mon.peek(lab["name_len"])[0] == 0,
              "len=%d" % mon.peek(lab["name_len"])[0])
        for letter in ("A", "D", "A"):
            tap(mon, lab, by_name[letter])
        typed = peek_chars(mon, cell_addr(
            c, c["NAME_ROW"], c["NAME_COL"]), 3)
        check("name_ada",
              typed == b"ADA" and mon.peek(lab["name_len"])[0] == 3,
              "%r len=%d" % (typed, mon.peek(lab["name_len"])[0]))
        tap(mon, lab, by_name["return"])
        start = peek_chars(mon, cell_addr(
            c, c["MENU_ITEM0_ROW"], c["MENU_ITEM_COL"]), c["MENU_START_LEN"])
        check("menu",
              mon.peek(lab["screen_id"])[0] == c["SCR_MENU"]
              and start == b"Start" and mon.peek(lab["menu_sel"])[0] == 0,
              "id=%d sel=%d %r" % (mon.peek(lab["screen_id"])[0],
                                   mon.peek(lab["menu_sel"])[0], start))
        check("shot_menu", shot(mon, os.path.join(shots, "02_menu.png")))

        poke_mouse(mon, lab, 160, 100, 2)
        poke_mouse(mon, lab, 160, 100, 0)
        ada = peek_chars(mon, cell_addr(
            c, c["WHO_ROW0"], c["MENU_ITEM_COL"]), 3)
        check("right_back",
              mon.peek(lab["screen_id"])[0] == c["SCR_WHO"] and ada == b"ADA",
              "id=%d %r" % (mon.peek(lab["screen_id"])[0], ada))
        tap(mon, lab, by_name["cud"])
        tap(mon, lab, by_name["return"])
        for letter in ("A", "D", "A"):
            tap(mon, lab, by_name[letter])
        tap(mon, lab, by_name["return"])
        taken = peek_chars(mon, cell_addr(
            c, c["DISK_MSG_ROW"], c["DISK_MSG_COL"]), c["MSG_TAKEN_LEN"])
        check("name_taken",
              mon.peek(lab["screen_id"])[0] == c["SCR_NAME"]
              and taken == b"THAT NAME IS TAKEN",
              "id=%d %r" % (mon.peek(lab["screen_id"])[0], taken))
        tap(mon, lab, by_name["stop"])
        ada = peek_chars(mon, cell_addr(
            c, c["WHO_ROW0"], c["MENU_ITEM_COL"]), 3)
        check("who_back",
              mon.peek(lab["screen_id"])[0] == c["SCR_WHO"] and ada == b"ADA",
              "id=%d %r" % (mon.peek(lab["screen_id"])[0], ada))
        tap(mon, lab, by_name["return"])
        check("menu_again", mon.peek(lab["screen_id"])[0] == c["SCR_MENU"],
              "id=%d" % mon.peek(lab["screen_id"])[0])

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
        mark0 = mon.peek(cell_addr(c, c["MENU_ITEM0_ROW"], c["MARK_COL"]))[0]
        mark1 = mon.peek(cell_addr(c, c["MENU_ITEM1_ROW"], c["MARK_COL"]))[0]
        hi0 = mon.peek(cell_addr(c, c["MENU_ITEM0_ROW"], c["MENU_ITEM_COL"]))[0]
        check("layout_mark_pc",
              mark0 == c["CHECK_CH"] and mark1 == 32 and (hi0 & 128) != 0,
              "mark %d %d hi=%d" % (mark0, mark1, hi0))
        tap(mon, lab, by_name["cud"])
        mark0 = mon.peek(cell_addr(c, c["MENU_ITEM0_ROW"], c["MARK_COL"]))[0]
        mark1 = mon.peek(cell_addr(c, c["MENU_ITEM1_ROW"], c["MARK_COL"]))[0]
        hi1 = mon.peek(cell_addr(c, c["MENU_ITEM1_ROW"], c["MENU_ITEM_COL"]))[0]
        check("layout_mark_stays",
              mark0 == c["CHECK_CH"] and mark1 == 32
              and mon.peek(lab["menu_sel"])[0] == 1
              and mon.peek(lab["layout_mode"])[0] == 0
              and (hi1 & 128) != 0,
              "mark %d %d sel=%d mode=%d" % (
                  mark0, mark1, mon.peek(lab["menu_sel"])[0],
                  mon.peek(lab["layout_mode"])[0]))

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

        z1 = gen_map.build(os.path.join(ROOT, "maps", "zone1.txt"))
        z2 = gen_map.build(os.path.join(ROOT, "maps", "zone2.txt"))
        _start_i, start = node_named(z1, gen_map.START)
        lesson_i, lesson = node_named(z1, gen_map.LESSON, 1)
        _lock_i, locked = node_named(z1, gen_map.LESSON, 2)
        _tun_i, tunnel = node_named(z1, gen_map.TUNNEL)
        gate_i, _gate = node_named(z1, gen_map.GATE)
        z2_start_i, z2_start = node_named(z2, gen_map.START)
        z2_tun_i, _z2_tun = node_named(z2, gen_map.TUNNEL)
        name_col = (40 - len(z1["name"])) // 2
        zone_name = peek_chars(mon, cell_addr(c, 0, name_col), len(z1["name"]))
        sx = mon.peek(0xD002)[0]
        sy = mon.peek(0xD003)[0]
        sh = mon.peek(0xD010)[0]
        want_x = (start["col"] * 8 + c["SPRITE_X0"]) & 255
        want_y = start["row"] * 8 + c["SPRITE_Y0"]
        check("map_zone1",
              mon.peek(lab["screen_id"])[0] == c["SCR_MAP"]
              and vic_color(mon, 0xD021) == z1["bg"]
              and zone_name == z1["name"].encode()
              and mon.peek(lab["map_node"])[0] == z1["start"]
              and (mon.peek(0xD015)[0] & 2) == 2
              and sx == want_x and sy == want_y and (sh & 2) == 0,
              "id=%d bg=%d %r node=%d sprite %d,%d hi=%02x" % (
                  mon.peek(lab["screen_id"])[0], vic_color(mon, 0xD021),
                  zone_name, mon.peek(lab["map_node"])[0], sx, sy, sh))
        check("shot_map", shot(mon, os.path.join(shots, "06_map.png")))
        # Code 32 is the space glyph. It has to be blank, not the path tile.
        blank = bytes(mon.peek(c["FONT"] + 32 * 8, 8))
        gap = z1["name"].index(" ")
        name_space = mon.peek(cell_addr(c, 0, name_col + gap))[0]
        check("map_space", blank == bytes(8) and name_space == 32,
              "glyph=%s cell=%d" % (list(blank), name_space))
        dot = z1["rows"][5].index(".")
        pcode = mon.peek(cell_addr(c, 6, dot))[0]
        check("path_tile", pcode == glyphs.TILE_PATH and pcode != 32,
              "code=%d" % pcode)
        plate = mon.peek(cell_addr(c, lesson["row"], lesson["col"]))[0]
        check("stop_plate", plate == glyphs.PLATE_1, "code=%d" % plate)
        open_ink = mon.peek(
            c["COLORRAM"] + lesson["row"] * 40 + lesson["col"])[0] & 15
        lock_ink = mon.peek(
            c["COLORRAM"] + locked["row"] * 40 + locked["col"])[0] & 15
        check("stop_open", open_ink == 7 and lock_ink == c["COL_LOCKED"],
              "open=%d locked=%d" % (open_ink, lock_ink))

        # Start's left edge is the tunnel. Its right edge is lesson 1.
        # Both cursor directions have to move the traveller.
        sideways = by_name["clr"]
        tap(mon, lab, sideways, shift=1)
        got = wait_node(mon, lab, _tun_i)
        check("walk_left", got == _tun_i, "node=%s" % got)
        tap(mon, lab, sideways)
        got = wait_node(mon, lab, z1["start"])
        check("walk_right", got == z1["start"], "node=%s" % got)
        tap(mon, lab, sideways)
        got = wait_node(mon, lab, lesson_i)
        check("walk_lesson", got == lesson_i, "node=%s" % got)
        tap(mon, lab, by_name["return"])
        title = peek_chars(mon, cell_addr(c, c["TITLE_ROW"], c["TITLE_NAME_COL"]), 8)
        check("lesson_screen",
              mon.peek(lab["screen_id"])[0] == c["SCR_LESSON"]
              and vic_color(mon, 0xD021) == c["BG"]
              and title == b"LESSON 1",
              "id=%d bg=%d %r" % (
                  mon.peek(lab["screen_id"])[0], vic_color(mon, 0xD021), title))
        hud = peek_chars(mon, cell_addr(c, c["HUD_ROW"], 0), 30)
        check("hud_row",
              hud == b"TIME 0:00   WPM   0   ACC 100%",
              "got %r" % hud)

        kb_off = c["KB_ROW"] * 40
        kb = mon.peek(c["COLORRAM"] + kb_off, 400)
        want = list(color_bin[kb_off:kb_off + 400])
        # Lesson open holds the next key down. Its hires legend keeps the
        # finger ink; the three multicolor cells become the black face.
        # Every other keyboard cell still matches the baked picture.
        prompt = by_name["F"]
        lit = (1 << 3) | c["LIT_FACE"]
        for off, col in prompt["cells"]:
            rel = off - kb_off
            if 0 <= rel < len(want) and (col & 8):
                want[rel] = lit
        got = [byte & 0x0F for byte in kb]
        bad = [(i, a, b) for i, (a, b) in enumerate(zip(got, want)) if a != b]
        inks = (c["COL_INDEX"] == 7 and c["COL_MIDDLE"] == 3
                and c["COL_RING"] == 5 and c["COL_PINKY"] == 1
                and c["COL_THUMB"] == 4)
        letter = by_name["A"]
        space = by_name["space"]
        space_ink = next(col for _off, col in space["cells"] if col & 8) & 7
        check("finger_colors",
              len(bad) == 0 and inks and letter["cells"][0][1] == c["COL_PINKY"]
              and space_ink == c["COL_THUMB"]
              and mon.peek(lab["screen_id"])[0] == c["SCR_LESSON"],
              "%d colour bytes differ %s" % (len(bad), bad[:6]))

        layout = mon.peek(lab["layout_mode"])[0]
        check("layout_pc", layout == 0, "mode=%d" % layout)
        lesson_text = gen_lessons.text_for(1, 1, "pc")
        shown = peek_chars(
            mon, cell_addr(c, c["LES_ROW0"], c["LES_COL"]),
            min(c["LES_W"], len(lesson_text)))
        check("lesson_text",
              shown == lesson_text[:c["LES_W"]].encode(),
              "got %r" % shown)
        cur = mon.peek(cell_addr(c, c["LES_CUR_ROW"], c["LES_COL"]))[0]
        check("lesson_cursor", cur == c["CURSOR_CH"], "cell=%d" % cur)
        fkey = by_name["F"]
        f_glyph = mon.peek(c["SCREEN"] + fkey["cells"][0][0])[0]
        check("next_key", f_glyph == ord("F"), "glyph=%d" % f_glyph)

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
        colon = by_name["colon"]
        colon_addr = c["SCREEN"] + colon["cells"][0][0]

        tap(mon, lab, by_name["f1"])
        check("f1_ignored", mon.peek(lab["layout_mode"])[0] == 0,
              "mode=%d" % mon.peek(lab["layout_mode"])[0])

        # Lesson BACK is the map. Map BACK is the menu. Start returns
        # to the same stop, and Return enters it again.
        tap(mon, lab, by_name["stop"])
        check("lesson_back_map",
              mon.peek(lab["screen_id"])[0] == c["SCR_MAP"]
              and vic_color(mon, 0xD021) == z1["bg"]
              and mon.peek(lab["prog_passed"])[0] == 0,
              "id=%d bg=%d passed=%d" % (
                  mon.peek(lab["screen_id"])[0], vic_color(mon, 0xD021),
                  mon.peek(lab["prog_passed"])[0]))
        tap(mon, lab, by_name["stop"])
        tap(mon, lab, by_name["cud"])
        tap(mon, lab, by_name["return"])
        tap(mon, lab, by_name["cud"])
        tap(mon, lab, by_name["return"])
        mark0 = mon.peek(cell_addr(c, c["MENU_ITEM0_ROW"], c["MARK_COL"]))[0]
        mark1 = mon.peek(cell_addr(c, c["MENU_ITEM1_ROW"], c["MARK_COL"]))[0]
        check("layout_mark_c64",
              mark0 == 32 and mark1 == c["CHECK_CH"]
              and mon.peek(lab["layout_mode"])[0] == 1,
              "mark %d %d mode=%d" % (mark0, mark1, mon.peek(lab["layout_mode"])[0]))
        tap(mon, lab, by_name["stop"])
        tap(mon, lab, by_name["return"])
        tap(mon, lab, by_name["return"])
        layout = mon.peek(lab["layout_mode"])[0]
        legend = mon.peek(colon_addr)[0]
        check("layout_c64", layout == 1, "mode=%d" % layout)
        check("legend_c64", legend == (ord(":") | 128), "glyph=%d" % legend)

        c64_png = os.path.join(shots, "05_c64.png")
        check("shot_c64", shot(mon, c64_png), c64_png)

        tap(mon, lab, by_name["stop"])
        tap(mon, lab, by_name["stop"])
        tap(mon, lab, by_name["cud"])
        tap(mon, lab, by_name["return"])
        tap(mon, lab, by_name["cud"], shift=1)
        tap(mon, lab, by_name["return"])
        tap(mon, lab, by_name["stop"])
        tap(mon, lab, by_name["return"])
        tap(mon, lab, by_name["return"])
        layout = mon.peek(lab["layout_mode"])[0]
        legend = mon.peek(colon_addr)[0]
        check("layout_pc_again", layout == 0, "mode=%d" % layout)
        check("legend_pc_again", legend == (ord(";") | 128), "glyph=%d" % legend)

        # One wrong key turns the current cell red and leaves the next
        # cell white. The right key then turns the typed cell green.
        want = gen_lessons.grade(
            len(lesson_text) + 1, len(lesson_text), 1, 10, 1)
        tap(mon, lab, by_name["D"])
        bad_ink = cell_ink(mon, c, c["LES_ROW0"], c["LES_COL"])
        next_ink = cell_ink(mon, c, c["LES_ROW0"], c["LES_COL"] + 1)
        check("typed_wrong",
              bad_ink == c["LES_BAD"] and next_ink == c["LES_AHEAD"],
              "ink %d %d" % (bad_ink, next_ink))
        check("shot_lesson",
              shot(mon, os.path.join(shots, "08_lesson.png")))
        tap(mon, lab, glyph_key(by_name, lesson_text[0]))
        ok_ink = cell_ink(mon, c, c["LES_ROW0"], c["LES_COL"])
        cur_ink = cell_ink(mon, c, c["LES_ROW0"], c["LES_COL"] + 1)
        check("typed_green",
              ok_ink == c["LES_OK"] and cur_ink == c["LES_AHEAD"],
              "ink %d %d" % (ok_ink, cur_ink))
        type_chars(mon, lab, by_name, lesson_text[1:])
        deadline = time.time() + 5
        sid = 0
        while time.time() < deadline:
            sid = mon.peek(lab["screen_id"])[0]
            if sid == c["SCR_RESULT"]:
                break
            time.sleep(0.05)
        gross = mon.peek(lab["sess_gross"])[0]
        net = mon.peek(lab["sess_net"])[0]
        acc = mon.peek(lab["sess_acc"])[0]
        stars_n = mon.peek(lab["sess_stars"])[0]
        errs = mon.peek(lab["les_errors"])[0]
        check("grade_lesson",
              sid == c["SCR_RESULT"]
              and gross == want["gross"] and net == want["net"]
              and acc == want["acc"] and stars_n == want["stars"]
              and errs == 1,
              "id=%d gross=%d net=%d acc=%d stars=%d err=%d want %s" % (
                  sid, gross, net, acc, stars_n, errs, want))
        gross_at = peek_chars(
            mon, cell_addr(c, c["RES_GROSS_ROW"], c["RES_NUM_COL"]), 3)
        acc_at = peek_chars(
            mon, cell_addr(c, c["RES_ACC_ROW"], c["RES_NUM_COL"]), 4)
        star_g = mon.peek(cell_addr(
            c, c["RES_STAR_ROW"], c["RES_STAR_COL"]), 3)
        star_c = [
            cell_ink(mon, c, c["RES_STAR_ROW"], c["RES_STAR_COL"] + i)
            for i in range(3)]
        verdict = peek_chars(
            mon, cell_addr(c, c["RES_PASS_ROW"], 1), c["RES_PASS_LEN"])
        verdict_ink = cell_ink(mon, c, c["RES_PASS_ROW"], 1)
        worst = [
            mon.peek(cell_addr(
                c, c["RES_WORST_ROW"], c["RES_WORST_COL"] + i * 2))[0]
            for i in range(3)]
        check("result_row",
              gross_at == b" 42" and acc_at == b" 97%"
              and list(star_g) == [c["STAR_CH"], c["STAR_CH"], c["STAR_EMPTY"]]
              and star_c == [c["COL_STAR"], c["COL_STAR"], c["COL_TEXT"]]
              and verdict == b"PASSED" and verdict_ink == c["LES_OK"]
              and worst[0] == ord("f") and worst[1] == 32 and worst[2] == 32,
              "gross %r acc %r stars %s ink %s verdict %r %d worst %s" % (
                  gross_at, acc_at, list(star_g), star_c, verdict,
                  verdict_ink, worst))
        typed_png = os.path.join(shots, "04_typed.png")
        check("shot_typed", shot(mon, typed_png), typed_png)
        tap(mon, lab, by_name["return"])
        star_at = c["SCREEN"] + lesson["row"] * 40 + lesson["col"] + 1
        stars = mon.peek(star_at, 3)
        passed_ink = mon.peek(
            c["COLORRAM"] + lesson["row"] * 40 + lesson["col"])[0] & 15
        check("pass_stars",
              mon.peek(lab["screen_id"])[0] == c["SCR_MAP"]
              and mon.peek(lab["prog_passed"])[0] == 1
              and stars_n >= 1
              and bytes(stars[:stars_n]) == bytes([c["STAR_CH"]] * stars_n)
              and (stars_n == 3 or stars[stars_n] != c["STAR_CH"])
              and passed_ink == c["COL_PASSED"],
              "passed=%d stars=%s ink=%d" % (
                  mon.peek(lab["prog_passed"])[0], list(stars), passed_ink))

        tx = tunnel["col"] * 8 + 4
        ty = tunnel["row"] * 8 + 4
        poke_mouse(mon, lab, tx, ty, 1)
        poke_mouse(mon, lab, tx, ty, 0)
        got = wait_node(mon, lab, _tun_i)
        check("click_tunnel", got == _tun_i, "node=%s" % got)
        tap(mon, lab, by_name["return"])
        meadow = peek_chars(
            mon, cell_addr(c, c["MENU_ITEM0_ROW"], c["MENU_ITEM_COL"]),
            c["ZONE1_NAME_LEN"])
        other = peek_chars(
            mon, cell_addr(c, c["MENU_ITEM1_ROW"], c["MENU_ITEM_COL"]),
            c["ZONE2_NAME_LEN"])
        check("tunnel_one",
              mon.peek(lab["screen_id"])[0] == c["SCR_TUNNEL"]
              and meadow == b"HOME MEADOW" and other != b"TOP RIDGE",
              "id=%d %r %r" % (mon.peek(lab["screen_id"])[0], meadow, other))
        tap(mon, lab, by_name["stop"])

        mon.poke_many([
            (lab["prog_passed"], z1["stops"] - 1),
            (lab["map_node"], gate_i),
            (lab["dbg_stars"], 1),
            (lab["dbg_pass"], 1),
        ])
        wait_settled_map(
            mon, lab, c, 2, z2["name"], z2_start_i, z2_start)
        z2_col = (40 - len(z2["name"])) // 2
        ridge = peek_chars(mon, cell_addr(c, 0, z2_col), len(z2["name"]))
        sx = mon.peek(0xD002)[0]
        sy = mon.peek(0xD003)[0]
        sh = mon.peek(0xD010)[0]
        want_x = (z2_start["col"] * 8 + c["SPRITE_X0"]) & 255
        want_y = z2_start["row"] * 8 + c["SPRITE_Y0"]
        check("zone2",
              mon.peek(lab["prog_zone"])[0] == 2
              and mon.peek(lab["screen_id"])[0] == c["SCR_MAP"]
              and vic_color(mon, 0xD021) == z2["bg"]
              and ridge == z2["name"].encode()
              and mon.peek(lab["map_node"])[0] == z2_start_i
              and sx == want_x and sy == want_y and (sh & 2) == 2,
              "zone=%d id=%d bg=%d %r node=%d sprite %d,%d hi=%02x" % (
                  mon.peek(lab["prog_zone"])[0], mon.peek(lab["screen_id"])[0],
                  vic_color(mon, 0xD021), ridge, mon.peek(lab["map_node"])[0],
                  sx, sy, sh))
        check("shot_zone2", shot(mon, os.path.join(shots, "07_zone2.png")))

        tap(mon, lab, by_name["clr"])
        got = wait_node(mon, lab, z2_tun_i)
        check("walk_tunnel2", got == z2_tun_i, "node=%s" % got)
        tap(mon, lab, by_name["return"])
        meadow = peek_chars(
            mon, cell_addr(c, c["MENU_ITEM0_ROW"], c["MENU_ITEM_COL"]),
            c["ZONE1_NAME_LEN"])
        ridge_item = peek_chars(
            mon, cell_addr(c, c["MENU_ITEM1_ROW"], c["MENU_ITEM_COL"]),
            c["ZONE2_NAME_LEN"])
        check("tunnel_both",
              meadow == b"HOME MEADOW" and ridge_item == b"TOP RIDGE"
              and mon.peek(lab["menu_sel"])[0] == 0,
              "%r %r sel=%d" % (meadow, ridge_item, mon.peek(lab["menu_sel"])[0]))
        tap(mon, lab, by_name["return"])
        wait_settled_map(
            mon, lab, c, 1, z1["name"], z1["start"], start)
        meadow = peek_chars(mon, cell_addr(c, 0, name_col), len(z1["name"]))
        check("tunnel_home",
              mon.peek(lab["prog_zone"])[0] == 1
              and vic_color(mon, 0xD021) == z1["bg"]
              and meadow == b"HOME MEADOW"
              and mon.peek(lab["map_node"])[0] == z1["start"],
              "zone=%d bg=%d %r node=%d" % (
                  mon.peek(lab["prog_zone"])[0], vic_color(mon, 0xD021),
                  meadow, mon.peek(lab["map_node"])[0]))
        check_report(mon, lab, c, by_name, check)

    check_report_file(check)
    if not fails:
        time.sleep(0.5)
        check_student_disk(disk, lab, c, by_name, check)
    return 1 if fails else 0


if __name__ == "__main__":
    sys.exit(main())
