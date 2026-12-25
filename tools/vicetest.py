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
import gen_words
import glyphs
import keys
import student
import teacher_pw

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

    def __init__(self, disk, printer=False, warp=True):
        self.disk = os.path.abspath(disk)
        self.printer = printer
        self.warp = warp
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
               "-autostart-warp",
               "-remotemonitor",
               "-remotemonitoraddress", "ip4://127.0.0.1:%d" % PORT,
               "+drive8truedrive", "-virtualdev8", "-iecdevice8",
               "-attach8rw",
               "-autostartprgmode", "1"]
        if self.warp:
            cmd.insert(4, "-warp")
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


def map_floor(mon, lab):
    """Zone colour last written while the raster was on the map picture.

    The monitor stops the CPU on the top border, where $D021 is black
    for the white title. Retries stay on that line, so they never see
    the floor. map_sync records the colour it stores into $D021.
    """
    return mon.peek(lab["map_bg_latch"])[0]


def vic_color(mon, addr, want=None, tries=1):
    """VIC colour registers read back with the high nibble set.

    On a map, $D021 is black during the title and the status row, and
    the zone colour for the picture. A monitor read stops on the top
    border, so it reports black. Map checks use map_floor for that.
    """
    last = None
    for _ in range(tries):
        last = mon.peek(addr)[0] & 15
        if want is None or last == want:
            return last
        time.sleep(0.005)
    return last


def wait_settled_map(mon, lab, c, zone, name, start_i, start, timeout=15):
    """Wait until show_map has finished, not merely until prog_zone changes.

    prog_zone and screen_id flip before the new image and sprite are
    written, so a wait on those two alone samples the old screen.
    """
    name_col = (40 - len(name)) // 2
    want_x, want_y, want_hi = trav_pos(c, start)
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


def trav_pos(c, node):
    """Sprite registers for a map metatile, feet on the panel."""
    sprite_x = node["col"] * 8 + c["SPRITE_X0"] + c["TRAV_DX"]
    want_y = node["row"] * 8 + c["SPRITE_Y0"] - c["TRAV_UP"]
    want_hi = 2 if sprite_x >= 256 else 0
    return sprite_x & 255, want_y & 255, want_hi


def edge_key(built, src, dest):
    """Cursor key that walks from src to the neighbouring dest."""
    for direction, nxt in enumerate(built["nodes"][src]["n"]):
        if nxt != dest:
            continue
        if direction == 0:
            return "cud", 1
        if direction == 1:
            return "cud", 0
        if direction == 2:
            return "clr", 1
        return "clr", 0
    raise SystemExit("no edge %d -> %d" % (src, dest))


def road_stops(built):
    """Node indexes in pass order. Start and the tunnel are omitted."""
    scored = [
        i for i, node in enumerate(built["nodes"]) if node["pass"] != 255]
    scored.sort(key=lambda i: built["nodes"][i]["pass"])
    return scored


def path_nodes(built, src, dest):
    """Indexes from src to dest, excluding src."""
    parent = {src: None}
    queue = [src]
    head = 0
    while head < len(queue):
        cur = queue[head]
        head += 1
        if cur == dest:
            break
        for nxt in built["nodes"][cur]["n"]:
            if nxt == 255 or nxt in parent:
                continue
            parent[nxt] = cur
            queue.append(nxt)
    if dest not in parent:
        return None
    path = []
    cur = dest
    while cur != src:
        path.append(cur)
        cur = parent[cur]
    path.reverse()
    return path


def walk_nodes(mon, lab, by_name, built, src, dest):
    """Cursor-walk one graph path. Returns the node where it stopped."""
    path = path_nodes(built, src, dest)
    if path is None:
        return None
    here = src
    for nxt in path:
        key, shift = edge_key(built, here, nxt)
        tap(mon, lab, by_name[key], shift=shift)
        got = wait_node(mon, lab, nxt, timeout=8)
        if got != nxt:
            return got
        here = nxt
    return dest


def pass_frontier(mon, lab, c, node, passed_addr, want):
    """Mark the frontier stop passed and wait until the map is back."""
    mon.poke_many([
        (lab["dbg_stars"], 1),
        (lab["dbg_pass"], 1),
    ])
    deadline = time.time() + 15
    while time.time() < deadline:
        if (mon.peek(passed_addr)[0] == want
                and mon.peek(lab["screen_id"])[0] == c["SCR_MAP"]
                and mon.peek(lab["map_node"])[0] == node
                and mon.peek(lab["dbg_pass"])[0] == 0):
            return True
        time.sleep(0.05)
    return False


def check_road(mon, lab, c, by_name, check, built, zone, skip_first_pass):
    """Walk from the start to the gate in road order.

    Each stop is passed with a poke, except the gate. The game is
    entered and left first, and the following stop must then be
    reachable. skip_first_pass leaves an already-saved lesson star
    slot alone.
    """
    stops = road_stops(built)
    start = built["start"]
    passed_addr = lab["prog_passed"] + zone - 1
    mon.poke_many([
        (passed_addr, 1 if skip_first_pass else 0),
        (lab["map_node"], start),
        (lab["prog_node"], start),
        (lab["dbg_pass"], 0),
    ])
    here = start
    tag = "z%d" % zone
    expect_next = False
    for index, stop in enumerate(stops):
        got = walk_nodes(mon, lab, by_name, built, here, stop)
        node = built["nodes"][stop]
        passed_now = mon.peek(passed_addr)[0]
        on_map = mon.peek(lab["screen_id"])[0] == c["SCR_MAP"]
        if got != stop or not on_map:
            check("road_%s" % tag, False,
                  "toward pass %d got %s id %d" % (
                      node["pass"], got,
                      mon.peek(lab["screen_id"])[0]))
            mon.poke_many([(lab["dbg_pass"], 0)])
            return
        if expect_next:
            check("game_next_%s" % tag,
                  got == stop and passed_now == node["pass"],
                  "node=%d passed=%d want=%d" % (
                      got, passed_now, node["pass"]))
            expect_next = False
        if node["type"] == gen_map.GAME:
            tap(mon, lab, by_name["return"])
            sid = wait_sid(mon, lab, c["SCR_GAME"], timeout=8)
            tap(mon, lab, by_name["stop"])
            back = wait_sid(mon, lab, c["SCR_MAP"], timeout=8)
            node_now = mon.peek(lab["map_node"])[0]
            check("game_enter_%s" % tag,
                  sid == c["SCR_GAME"] and back == c["SCR_MAP"]
                  and node_now == stop and passed_now == node["pass"],
                  "enter=%s back=%s node=%d passed=%d want=%d" % (
                      sid, back, node_now, passed_now, node["pass"]))
            if back != c["SCR_MAP"] or node_now != stop:
                mon.poke_many([(lab["dbg_pass"], 0)])
                check("road_%s" % tag, False, "left the game")
                return
            if not pass_frontier(
                    mon, lab, c, stop, passed_addr, node["pass"] + 1):
                check("road_%s" % tag, False,
                      "game pass stayed %d" % mon.peek(passed_addr)[0])
                mon.poke_many([(lab["dbg_pass"], 0)])
                return
            expect_next = True
            here = stop
            continue
        if node["type"] == gen_map.GATE:
            check("road_%s" % tag, passed_now == node["pass"],
                  "passed=%d gate=%d" % (passed_now, node["pass"]))
            return
        if skip_first_pass and index == 0:
            here = stop
            continue
        if not pass_frontier(
                mon, lab, c, stop, passed_addr, node["pass"] + 1):
            check("road_%s" % tag, False,
                  "pass %d stayed %d" % (
                      node["pass"], mon.peek(passed_addr)[0]))
            mon.poke_many([(lab["dbg_pass"], 0)])
            return
        here = stop
    check("road_%s" % tag, False, "no gate")


def lesson_bar(c, number, stars, play):
    """Status-bar bytes for a lesson stop, starting at column 2."""
    glyph = bytes([c["STAR_CH"]] * stars + [c["STAR_EMPTY"]] * (3 - stars))
    text = ("LESSON %d   " % number).encode("ascii") + glyph
    if play:
        text += b" RETURN=PLAY"
    return text


def node_named(built, kind, number=None):
    for index, node in enumerate(built["nodes"]):
        if node["type"] != kind:
            continue
        if number is None or node["number"] == number:
            return index, node
    raise SystemExit("missing node")


def target_line(c, zone, stars):
    """The results rung, the same choice as next_bar in lesson.s.

    Stars 0 names the pass line, 1 the two-star line, and 2 or 3 the
    three-star line. Three stars still compares against that top line.
    Zone 0 and zone 9 or higher are shown as zone 1.
    """
    if zone <= 0 or zone >= 9:
        zone = 1
    if stars <= 0:
        rung = "PASS"
    elif stars == 1:
        rung = "STAR2"
    else:
        rung = "STAR3"
    wpm = c["Z%d_%s_WPM" % (zone, rung)]
    acc = c["Z%d_%s_ACC" % (zone, rung)]
    if stars >= 3:
        text = b"ALL 3 STARS!"
    else:
        text = ("NEXT *: %02d WPM AND %02d%%" % (wpm, acc)).encode("ascii")
    return wpm, acc, text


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
    "Z1 S1 WPM 36 ACC 97 **\n"
    "Z1 S2 WPM 20 ACC 90 *\n"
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
          and banner == b"PRINTED" and ink == c["LES_OK"]
          and (mon.peek(0xD015)[0] & 4) == 0,
          "id=%d %r ink=%d d015=%02x" % (
              mon.peek(lab["screen_id"])[0], banner, ink,
              mon.peek(0xD015)[0]))
    tap(mon, lab, by_name["B"])
    check("report_b",
          mon.peek(lab["screen_id"])[0] == c["SCR_WHO"],
          "id=%d" % mon.peek(lab["screen_id"])[0])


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
    tunnel home. Passed stops, the lesson-1 scores, one session, and
    the sound flag are what that save should hold. A .TN-only disk is
    then renamed by the roster on the next boot."""
    listing = c1541_dir(disk).lower()
    check("dir_ada", '"ada.ts"' in listing and "seq" in listing, listing[-300:])
    try:
        raw = student.read_named(disk, "ADA.TS")
        got = student.decode(raw)
    except (SystemExit, ValueError) as exc:
        check("student_file", False, str(exc))
        return
    lesson1 = gen_lessons.text_for(1, 1, "pc")
    scored = gen_lessons.grade(
        len(lesson1) + 1, len(lesson1), 1, 10, 1)
    ok = (got["ver"] == 2 and got["sound"] == 1
          and got["zone"] == 1 and got["node"] == 0xFF
          and got["passed"][0] == 7 and (got["open"] & 2) != 0
          and got["wpm"][0] == scored["gross"] and got["acc"][0] == scored["acc"]
          and got["stars"][0] == scored["stars"] and got["sessions"] >= 1
          and any(got["keys"]))
    check("student_file", ok,
          "zone=%d node=%d passed=%d open=%d wpm=%d acc=%d stars=%d sess=%d snd=%d" % (
              got["zone"], got["node"], got["passed"][0], got["open"],
              got["wpm"][0], got["acc"][0], got["stars"][0], got["sessions"],
              got["sound"]))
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
        check("recover_role",
              mon.peek(lab["screen_id"])[0] == c["SCR_ROLE"],
              "id=%d" % mon.peek(lab["screen_id"])[0])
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


def check_unlock(disk, lab, c, by_name, check):
    """A save that passed every Top Ridge stop opens Sand Dunes at login.

    The file is v1, the old 271-byte shape: zone 2 fully passed, zone 3
    not open. Login reads it, marks zone 3 open in memory, and leaves
    the file's version and size alone — no migration is written back.
    Start then loads zone 2, and its tunnel lists all three zones.
    """
    rdisk = os.path.join(ROOT, "build", "unlock.d64")
    shutil.copyfile(disk, rdisk)

    def c1541(args):
        return subprocess.run(
            ["c1541", rdisk] + args, capture_output=True, text=True)

    def put_file(diskname, data):
        blob = os.path.join(ROOT, "build", "ul-" + diskname.lower())
        with open(blob, "wb") as fh:
            fh.write(data)
        r = c1541(["-write", blob, diskname.lower() + ",s"])
        assert r.returncode == 0, "write %s %s" % (
            diskname, r.stderr.strip())

    # A clean student set, then one old-shaped file. c1541 -write takes
    # a local file then the on-disk name with an ,s type suffix.
    for ent in student.entries(open(rdisk, "rb").read()):
        top = ent["name"].upper()
        if (top.endswith(".TS") or top.endswith(".TN")
                or top.endswith(".PW")):
            c1541(["-delete", ent["name"].lower()])
    gus = {
        "ver": 1, "layout": 0, "zone": 2, "node": 0xFF, "open": 3,
        "passed": [7, 7, 0, 0, 0, 0, 0, 0],
        "stars": [0] * 64, "wpm": [0] * 64, "acc": [0] * 64,
        "keys": [0] * 64, "sessions": 0,
    }
    put_file("GUS.TS", student.encode(gus))

    z2 = gen_map.build(os.path.join(ROOT, "maps", "zone2.txt"))
    z2_start_i, z2_start = node_named(z2, gen_map.START)
    z2_tun_i, _z2_tun = node_named(z2, gen_map.TUNNEL)

    with Emulator(rdisk) as mon:
        ready = wait_ready(mon, lab)
        if ready is not True:
            check("ul_boot", False, str(ready))
            return
        tap(mon, lab, by_name["return"])
        check("ul_role",
              mon.peek(lab["screen_id"])[0] == c["SCR_ROLE"],
              "id=%d" % mon.peek(lab["screen_id"])[0])
        tap(mon, lab, by_name["return"])
        gus = peek_chars(mon, cell_addr(
            c, c["WHO_ROW0"], c["MENU_ITEM_COL"]), 3)
        check("ul_who",
              mon.peek(lab["screen_id"])[0] == c["SCR_WHO"] and gus == b"GUS",
              "id=%d %r" % (mon.peek(lab["screen_id"])[0], gus))
        tap(mon, lab, by_name["return"])
        check("ul_open",
              mon.peek(lab["screen_id"])[0] == c["SCR_MENU"]
              and mon.peek(lab["prog_zone"])[0] == 2
              and mon.peek(lab["prog_open"])[0] == 7,
              "id=%d zone=%d open=%d" % (
                  mon.peek(lab["screen_id"])[0],
                  mon.peek(lab["prog_zone"])[0],
                  mon.peek(lab["prog_open"])[0]))

        # The migrated save plays on: Start loads zone 2, and its
        # tunnel now offers Sand Dunes. Neither path saves.
        tap(mon, lab, by_name["return"])
        if not wait_settled_map(
                mon, lab, c, 2, z2["name"], z2_start_i, z2_start):
            check("ul_zone2", False, "zone 2 did not settle")
        mon.poke_many([(lab["map_node"], z2_tun_i)])
        tap(mon, lab, by_name["return"])
        tid = wait_sid(mon, lab, c["SCR_TUNNEL"], timeout=15)
        dunes = peek_chars(
            mon, cell_addr(c, c["MENU_ITEM2_ROW"], c["MENU_ITEM_COL"]),
            c["ZONE3_NAME_LEN"])
        check("ul_tunnel",
              tid == c["SCR_TUNNEL"]
              and dunes == b"SAND DUNES"
              and mon.peek(lab["menu_sel"])[0] == 0,
              "id=%d %r sel=%d" % (
                  tid, dunes, mon.peek(lab["menu_sel"])[0]))
        tap(mon, lab, by_name["B"])

    time.sleep(0.5)
    try:
        raw = student.read_named(rdisk, "GUS.TS")
        got = student.decode(raw)
    except (SystemExit, ValueError) as exc:
        check("ul_file", False, str(exc))
        return
    check("ul_file",
          len(raw) in (student.STU_SIZE_V1, student.STU_SIZE_V1 + 2)
          and got["ver"] == 1 and got["open"] == 3,
          "len=%d ver=%d open=%d" % (len(raw), got["ver"], got["open"]))


def wait_sid(mon, lab, sid, timeout=15):
    """Poll until screen_id matches. Returns the last id seen."""
    deadline = time.time() + timeout
    got = 0
    while time.time() < deadline:
        got = mon.peek(lab["screen_id"])[0]
        if got == sid:
            return got
        time.sleep(0.05)
    return got


def meteor_slot(mon, c, index):
    base = c["MET_SLOTS"] + index * c["MET_WSIZE"]
    raw = mon.peek(base, c["MET_WSIZE"])
    length = raw[c["W_LEN"]]
    if length > 7:
        length = 7
    return {
        "i": index,
        "row": raw[c["W_ROW"]],
        "col": raw[c["W_COL"]],
        "len": raw[c["W_LEN"]],
        "pos": raw[c["W_POS"]],
        "phase": raw[c["W_PHASE"]],
        "text": bytes(raw[c["W_TEXT"]:c["W_TEXT"] + length]),
    }


def meteor_falling(mon, c):
    """Lowest falling word, then the left one. None when the sky is empty."""
    found = None
    for index in range(c["MET_NSLOT"]):
        slot = meteor_slot(mon, c, index)
        if slot["phase"] != c["PHASE_FALL"]:
            continue
        if found is None:
            found = slot
            continue
        if slot["row"] > found["row"] or (
                slot["row"] == found["row"] and slot["col"] < found["col"]):
            found = slot
    return found


def freeze_meteor(mon, lab, c):
    """One step needs 255 frames, so peeks between checks do not drop a word."""
    lo = mon.peek(lab["frames"])[0]
    mon.poke_many([
        (c["MET_EVERY"], 255),
        (c["MET_ACC"], 0),
        (c["MET_MARK"], lo),
    ])


def force_one_step(mon, lab, c):
    """Cross the step threshold once. The accumulator saturates at 255,
    and the step is 255, so one poll moves a word at most one row."""
    every = mon.peek(c["MET_EVERY"])[0] or 255
    lo = mon.peek(lab["frames"])[0]
    mon.poke_many([
        (c["MET_MARK"], lo),
        (c["MET_ACC"], (every - 1) & 0xFF),
    ])
    wait_frames(mon, lab, 3)
    freeze_meteor(mon, lab, c)


def enter_meteor(mon, lab, c, by_name, game_i, freeze=True, begin=True):
    """Return on the game stop. The caller has to be on the map.

    begin presses SPACE (any key will do), which leaves the ready prompt and spawns the
    first meteor. freeze then keeps that word from falling.
    """
    if mon.peek(lab["screen_id"])[0] != c["SCR_MAP"]:
        return False
    mon.poke_many([(lab["map_node"], game_i)])
    tap(mon, lab, by_name["return"])
    got = wait_sid(mon, lab, c["SCR_GAME"], timeout=8)
    if got != c["SCR_GAME"]:
        return False
    if not begin:
        return True
    tap(mon, lab, by_name["space"])
    wait_frames(mon, lab, 4)
    if freeze:
        freeze_meteor(mon, lab, c)
    return True


def flop_at_corner(mon, c):
    """Sprite 2 enabled, hires, and sitting in the bottom right."""
    return ((mon.peek(0xD015)[0] & 4) == 4
            and (mon.peek(0xD010)[0] & 4) == 4
            and (mon.peek(0xD01C)[0] & 4) == 0
            and mon.peek(0xD004)[0] == (c["FLOP_X"] & 255)
            and mon.peek(0xD005)[0] == c["FLOP_Y"]
            and mon.peek(c["SCREEN"] + 0x03FA)[0] == c["FLOP_SLOT"]
            and (mon.peek(0xD029)[0] & 15) == c["COL_FLOP"])


def type_word(mon, lab, by_name, text, arm_clock=False):
    last = len(text) - 1
    for index, ch in enumerate(text):
        if arm_clock and index == last:
            mon.poke_many([
                (lab["dbg_secs"], 10),
                (lab["dbg_secs"] + 1, 0),
                (lab["dbg_time"], 1),
            ])
        tap(mon, lab, glyph_key(by_name, ch))


def check_meteor(disk, lab, c, by_name, check):
    """Spawn, fall, blast, and a city hit, then one passing round and
    one failing round. Realtime, so a 36-frame step is not eaten by warp.
    The student file checks have already finished."""
    missing = [
        name for name in ("les_typed", "best_wpm", "prog_stars", "sessions",
                          "dbg_snd", "sound_on")
        if name not in lab]
    if missing:
        check("meteor_labels", False, " ".join(missing))
        return
    z1 = gen_map.build(os.path.join(ROOT, "maps", "zone1.txt"))
    game_i, game = node_named(z1, gen_map.GAME)
    slot_i = game["pass"]
    with Emulator(disk, warp=False) as mon:
        ready = wait_ready(mon, lab)
        if ready is not True:
            check("meteor_boot", False, str(ready))
            return
        tap(mon, lab, by_name["return"])
        tap(mon, lab, by_name["return"])
        tap(mon, lab, by_name["return"])
        tap(mon, lab, by_name["return"])
        got = wait_sid(mon, lab, c["SCR_MAP"])
        if got != c["SCR_MAP"] or mon.peek(lab["prog_zone"])[0] != 1:
            check("meteor_map", False,
                  "id=%d zone=%d" % (got, mon.peek(lab["prog_zone"])[0]))
            return
        check("meteor_map", True)
        sessions0 = u16(mon.peek(lab["sessions"], 2))

        if not enter_meteor(mon, lab, c, by_name, game_i,
                            begin=False, freeze=False):
            check("meteor_open", False,
                  "id=%d" % mon.peek(lab["screen_id"])[0])
            return
        prompt = peek_chars(mon, cell_addr(
            c, c["HUD_ROW"], c["MET_READY_COL"]), c["MET_READY_LEN"])
        check("meteor_ready",
              meteor_falling(mon, c) is None
              and mon.peek(c["MET_RUN"])[0] == 0
              and mon.peek(c["MET_SPAWNED"])[0] == 0
              and mon.peek(lab["les_typed"])[0] == 0
              and mon.peek(lab["les_errors"])[0] == 0
              and mon.peek(lab["tod_on"])[0] == 0
              and prompt == b"PRESS ANY KEY TO START"
              and (mon.peek(0xD015)[0] & 2) == 0,
              "run=%d spawned=%d typed=%d err=%d tod=%d %r d015=%02x" % (
                  mon.peek(c["MET_RUN"])[0], mon.peek(c["MET_SPAWNED"])[0],
                  mon.peek(lab["les_typed"])[0], mon.peek(lab["les_errors"])[0],
                  mon.peek(lab["tod_on"])[0], prompt, mon.peek(0xD015)[0]))
        # Any key starts the round. That key is not typed, and the
        # clock waits for the first letter after it.
        tap(mon, lab, by_name["A"])
        wait_frames(mon, lab, 4)
        check("meteor_ready_key",
              mon.peek(lab["les_typed"])[0] == 0
              and mon.peek(lab["les_errors"])[0] == 0
              and mon.peek(lab["tod_on"])[0] == 0
              and mon.peek(c["MET_RUN"])[0] == 1,
              "typed=%d err=%d tod=%d run=%d" % (
                  mon.peek(lab["les_typed"])[0], mon.peek(lab["les_errors"])[0],
                  mon.peek(lab["tod_on"])[0], mon.peek(c["MET_RUN"])[0]))
        freeze_meteor(mon, lab, c)
        title = peek_chars(mon, cell_addr(c, 0, c["MET_TITLE_COL"]),
                           c["MET_TITLE_LEN"])
        hint = peek_chars(mon, cell_addr(c, 24, c["MET_HINT_COL"]),
                          c["MET_HINT_LEN"])
        zone_ch = peek_chars(mon, cell_addr(c, 0, c["MET_ZONE_COL"]), 2)
        slot = meteor_falling(mon, c)
        spawned = mon.peek(c["MET_SPAWNED"])[0]
        grass = mon.peek(c["COLORRAM"] + 21 * 40)[0]
        tree = mon.peek(cell_addr(c, 21, 3))[0]
        rock = mon.peek(cell_addr(c, 21, 5))[0]
        rock_ink = mon.peek(c["COLORRAM"] + 21 * 40 + 5)[0]
        shown = b""
        if slot is not None and 0 < slot["len"] <= 7:
            shown = peek_chars(mon, cell_addr(c, slot["row"], slot["col"]),
                               slot["len"])
        check("meteor_spawn",
              slot is not None
              and spawned == 1
              and c["MET_ROW0"] <= slot["row"] < c["MET_CITY"]
              and 3 <= slot["len"] <= 5
              and shown == slot["text"]
              and title == b"METEOR SHOWER"
              and hint == b"TYPE THE LOWEST WORD"
              and mon.peek(lab["tod_on"])[0] == 0
              and zone_ch == b"Z1"
              and vic_color(mon, 0xD021) == 0
              and vic_color(mon, 0xD022) == c["MET_MC1"]
              and vic_color(mon, 0xD023) == c["MET_MC2"]
              and cell_ink(mon, c, 0, c["MET_TITLE_COL"]) == c["COL_TEXT"]
              and (grass & 15) == c["CITY_GRASS"]
              and tree == c["TILE_TREE"]
              and rock == c["TILE_ROCK"]
              and (rock_ink & 15) == c["CITY_ROCK"],
              "spawned=%d slot=%s shown=%r title=%r hint=%r zone=%r "
              "bg=%d mc=%d,%d grass=%d tree=%d rock=%d ink=%d" % (
                  spawned, slot, shown, title, hint, zone_ch,
                  vic_color(mon, 0xD021), vic_color(mon, 0xD022),
                  vic_color(mon, 0xD023), grass, tree, rock, rock_ink))
        if slot is None:
            return
        back = peek_chars(mon, cell_addr(
            c, c["MET_BACK_ROW"], c["BACK_HINT_COL"]), c["BACK_HINT_LEN"])
        check("meteor_back_hint", back == b"SHIFT+B = BACK", repr(back))
        cannon_x = slot["col"] * 8 + c["SPRITE_X0"]
        cannon_y = c["MET_CANNON"] * 8 + c["SPRITE_Y0"]
        cannon_sp = mon.peek(c["SCREEN"] + 0x3F9)[0]
        check("meteor_cannon",
              mon.peek(0xD002)[0] == (cannon_x & 255)
              and mon.peek(0xD003)[0] == (cannon_y & 255)
              and (mon.peek(0xD010)[0] & 2) == (2 if cannon_x >= 256 else 0)
              and vic_color(mon, 0xD028) == c["RAB_LINE_COL"]
              and (mon.peek(0xD015)[0] & 2) == 2,
              "sprite %d,%d want %d,%d d015=%02x d028=%02x" % (
                    mon.peek(0xD002)[0], mon.peek(0xD003)[0],
                    cannon_x & 255, cannon_y & 255,
                    mon.peek(0xD015)[0], mon.peek(0xD028)[0]))
        check("rab_meteor",
              (mon.peek(0xD015)[0] & 8) == 8
              and cannon_sp in range(c["RAB_LINE_SLOT0"],
                                     c["RAB_LINE_SLOT0"] + 4)
              and (mon.peek(0xD01C)[0] & 2) == 0
              and vic_color(mon, 0xD028) == c["RAB_LINE_COL"],
              "d015=%02x d01c=%02x line_ptr=%d d028=%d (want spr3 on, "
              "cannon slot %d-%d, hires, RAB_LINE_COL)" % (
                  mon.peek(0xD015)[0], mon.peek(0xD01C)[0], cannon_sp,
                  vic_color(mon, 0xD028),
                  c["RAB_LINE_SLOT0"], c["RAB_LINE_SLOT0"] + 3))

        row0 = slot["row"]
        col0 = slot["col"]
        word = slot["text"]
        force_one_step(mon, lab, c)
        nxt = meteor_slot(mon, c, slot["i"])
        old = peek_chars(mon, cell_addr(c, row0, col0), len(word))
        moved = peek_chars(mon, cell_addr(c, nxt["row"], nxt["col"]),
                           len(word))
        check("meteor_fall",
              nxt["phase"] == c["PHASE_FALL"]
              and nxt["row"] == row0 + 1
              and nxt["text"] == word
              and old == b" " * len(word)
              and moved == word,
              "row %d -> %d phase=%d old=%r moved=%r" % (
                  row0, nxt["row"], nxt["phase"], old, moved))

        typed0 = mon.peek(lab["les_typed"])[0]
        err0 = mon.peek(lab["les_errors"])[0]
        spawned0 = mon.peek(c["MET_SPAWNED"])[0]
        remain = slot["len"] - slot["pos"]
        mon.poke_many([(c["MET_SLOTS"] + slot["i"] * c["MET_WSIZE"]
                        + c["W_ROW"], 20)])
        force_one_step(mon, lab, c)
        # The hit clears the word, then the same step spawns the next one
        # because the quota is not finished. The slot is in use again.
        # Each untyped letter counts as typed-and-wrong.
        nxt = meteor_falling(mon, c)
        check("meteor_city",
              mon.peek(lab["les_errors"])[0] == err0 + remain
              and mon.peek(lab["les_typed"])[0] == typed0 + remain
              and typed0 == 0 and err0 == 0 and remain > 0
              and mon.peek(c["MET_SPAWNED"])[0] == spawned0 + 1
              and nxt is not None
              and nxt["row"] <= c["MET_ROW0"] + 1,
              "err %d -> %d typed %d -> %d remain %d spawned %d -> %d row=%s" % (
                  err0, mon.peek(lab["les_errors"])[0],
                  typed0, mon.peek(lab["les_typed"])[0], remain,
                  spawned0, mon.peek(c["MET_SPAWNED"])[0],
                  None if nxt is None else nxt["row"]))

        # A glyph the falling word does not need is always graded a miss,
        # because met_type matches only the next letter of the active word.
        # The miss must ring the gong while sound is on and stay silent
        # while sound is off. The wrong-key error counters do not matter
        # here: the abort check does not read them and a re-entry zeroes
        # them anyway.
        if nxt is not None:
            word_low = nxt["text"].decode("latin1").lower()
            wrong = None
            for ch in "abcdefghijklmnopqrstuvwxyz":
                if ch not in word_low:
                    wrong = glyph_key(by_name, ch)
                    break
            if wrong is not None:
                mon.poke_many([(lab["dbg_snd"], 0), (lab["sound_on"], 0)])
                tap(mon, lab, wrong)
                check("meteor_silent",
                      mon.peek(lab["dbg_snd"])[0] == 0,
                      "dbg_snd=%d with sound off"
                      % mon.peek(lab["dbg_snd"])[0])
                mon.poke_many([(lab["dbg_snd"], 0), (lab["sound_on"], 1)])
                tap(mon, lab, wrong)
                check("meteor_gong",
                      mon.peek(lab["dbg_snd"])[0] == 2,
                      "dbg_snd=%d with sound on"
                      % mon.peek(lab["dbg_snd"])[0])

        tap(mon, lab, by_name["stop"])
        back = wait_sid(mon, lab, c["SCR_MAP"], timeout=8)
        check("meteor_abort",
              back == c["SCR_MAP"]
              and u16(mon.peek(lab["sessions"], 2)) == sessions0
              and mon.peek(c["MET_RUN"])[0] == 0
              and mon.peek(c["MET_KIND"])[0] == 0,
              "id=%d sess=%d run=%d kind=%d" % (
                  back, u16(mon.peek(lab["sessions"], 2)),
                  mon.peek(c["MET_RUN"])[0], mon.peek(c["MET_KIND"])[0]))

        if not enter_meteor(mon, lab, c, by_name, game_i):
            check("meteor_blast", False, "did not re-enter")
            return
        slot = meteor_falling(mon, c)
        if slot is None:
            check("meteor_blast", False, "no word")
            return
        text = slot["text"].decode("latin1")
        if len(text) > 1:
            type_word(mon, lab, by_name, text[:-1])
        key = glyph_key(by_name, text[-1])
        mon.poke_many([
            (lab["dbg_col"], key["col"]),
            (lab["dbg_shift"], 0),
            (lab["dbg_row"], key["row"]),
        ])
        deadline = time.time() + 3
        phase = 0
        while time.time() < deadline:
            phase = mon.peek(
                c["MET_SLOTS"] + slot["i"] * c["MET_WSIZE"] + c["W_PHASE"])[0]
            if phase == c["PHASE_BLAST"]:
                break
        stars = peek_chars(mon, cell_addr(c, slot["row"], slot["col"]),
                           len(text))
        inks = [
            cell_ink(mon, c, slot["row"], slot["col"] + i)
            for i in range(len(text))]
        mon.poke_many([(lab["dbg_row"], 0xFF), (lab["dbg_shift"], 0)])
        wait_frames(mon, lab, 2)
        check("meteor_blast",
              phase == c["PHASE_BLAST"]
              and stars == bytes([c["STAR_CH"]]) * len(text)
              and inks == [c["COL_STAR"]] * len(text),
              "phase=%d stars=%r inks=%s word=%r" % (
                  phase, stars, inks, text))
        tap(mon, lab, by_name["stop"])
        if wait_sid(mon, lab, c["SCR_MAP"], timeout=8) != c["SCR_MAP"]:
            check("meteor_z2", False, "abort did not reach the map")
            return

        # The picture is still zone 1. Return will not enter a stop
        # zone 2 has not opened, so this counter matches the game's
        # pass index for the length of the visit.
        z2_passed = mon.peek(lab["prog_passed"] + 1)[0]
        mon.poke_many([
            (lab["prog_zone"], 2),
            (lab["prog_passed"] + 1, game["pass"]),
        ])
        if not enter_meteor(mon, lab, c, by_name, game_i):
            check("meteor_z2", False,
                  "id=%d" % mon.peek(lab["screen_id"])[0])
            mon.poke_many([
                (lab["prog_zone"], 1),
                (lab["prog_passed"] + 1, z2_passed),
            ])
            return
        quota = mon.peek(c["MET_QUOTA"])[0]
        limit = mon.peek(c["MET_MAX"])[0]
        # One forced row at a time. every=1 would spend a whole poll
        # walking the sky, and the stop key would sit in the queue.
        spawned = mon.peek(c["MET_SPAWNED"])[0]
        alive = 0
        for _ in range(6):
            force_one_step(mon, lab, c)
            alive = 0
            for index in range(c["MET_NSLOT"]):
                phase = mon.peek(
                    c["MET_SLOTS"] + index * c["MET_WSIZE"]
                    + c["W_PHASE"])[0]
                if phase != 0:
                    alive += 1
            spawned = mon.peek(c["MET_SPAWNED"])[0]
            if spawned >= 2 and alive >= 2:
                break
        tap(mon, lab, by_name["stop"])
        back = wait_sid(mon, lab, c["SCR_MAP"], timeout=8)
        mon.poke_many([
            (lab["prog_zone"], 1),
            (lab["prog_passed"] + 1, z2_passed),
        ])
        check("meteor_z2",
              quota == c["MET_Z2_QUOTA"]
              and limit == 2
              and spawned >= 2
              and alive >= 2
              and back == c["SCR_MAP"]
              and mon.peek(lab["prog_zone"])[0] == 1,
              "quota=%d max=%d spawned=%d alive=%d id=%d zone=%d" % (
                  quota, limit, spawned, alive, back,
                  mon.peek(lab["prog_zone"])[0]))

        before_wpm = mon.peek(lab["best_wpm"] + slot_i)[0]
        before_stars = mon.peek(lab["prog_stars"] + slot_i)[0]
        if not enter_meteor(mon, lab, c, by_name, game_i):
            check("meteor_pass", False, "did not enter")
            return
        quota = c["MET_Z1_QUOTA"]
        problem = ""
        misses = 0
        deadline = time.time() + 90
        while not problem:
            if time.time() > deadline:
                problem = "timeout spawned=%d id=%d" % (
                    mon.peek(c["MET_SPAWNED"])[0],
                    mon.peek(lab["screen_id"])[0])
                break
            if mon.peek(lab["screen_id"])[0] == c["SCR_RESULT"]:
                break
            slot = meteor_falling(mon, c)
            if slot is None:
                # Stars are not a falling word. A few frames finish a
                # counter that was poked to 1. Four misses is a stuck blast.
                misses += 1
                if misses > 4:
                    phases = [
                        meteor_slot(mon, c, i)["phase"]
                        for i in range(c["MET_NSLOT"])]
                    problem = "no word phases=%s spawned=%d id=%d" % (
                        phases, mon.peek(c["MET_SPAWNED"])[0],
                        mon.peek(lab["screen_id"])[0])
                    break
                wait_frames(mon, lab, 3)
                continue
            misses = 0
            # Hold the word still while the keys go in. The blast is
            # then cut to one frame and one step spawns or grades, so
            # the round does not wait out a 36-frame fall per word.
            freeze_meteor(mon, lab, c)
            slot = meteor_falling(mon, c)
            if slot is None:
                continue
            text = slot["text"].decode("latin1")
            seen = mon.peek(c["MET_SPAWNED"])[0]
            base = c["MET_SLOTS"] + slot["i"] * c["MET_WSIZE"]
            type_word(mon, lab, by_name, text, arm_clock=(seen >= quota))
            # The last tap already lets frames run, so a 20-frame blast
            # can finish before this peek. Phase 0 with the cursor past
            # the word is that case. A still-falling word was not typed.
            phase = mon.peek(base + c["W_PHASE"])[0]
            pos = mon.peek(base + c["W_POS"])[0]
            if phase == c["PHASE_FALL"] or pos < slot["len"]:
                problem = "not blast %r phase=%d pos=%d spawned=%d" % (
                    text, phase, pos, seen)
                break
            if phase == c["PHASE_BLAST"]:
                lo = mon.peek(lab["frames"])[0]
                mon.poke_many([
                    (base + c["W_BLAST"], 1),
                    (c["MET_EVERY"], 255),
                    (c["MET_ACC"], 0),
                    (c["MET_MARK"], lo),
                ])
                wait_frames(mon, lab, 3)
            force_one_step(mon, lab, c)
            if mon.peek(lab["screen_id"])[0] == c["SCR_RESULT"]:
                break
            spawned = mon.peek(c["MET_SPAWNED"])[0]
            if spawned == seen and meteor_falling(mon, c) is None:
                # A word before the quota must spawn on that one step.
                # The last word leaves an empty sky. Grading runs on
                # the next fall step, which a three-frame window can
                # miss, and the freeze then throws the step away.
                if seen >= quota:
                    lo = mon.peek(lab["frames"])[0]
                    mon.poke_many([
                        (c["MET_EVERY"], 1),
                        (c["MET_ACC"], 0),
                        (c["MET_MARK"], (lo - 1) & 0xFF),
                    ])
                    sid = mon.peek(lab["screen_id"])[0]
                    deadline = time.time() + 5
                    while sid != c["SCR_RESULT"] and time.time() < deadline:
                        wait_frames(mon, lab, 2)
                        sid = mon.peek(lab["screen_id"])[0]
                    if sid == c["SCR_RESULT"]:
                        break
                problem = "no spawn after %r spawned=%d id=%d run=%d" % (
                    text, spawned,
                    mon.peek(lab["screen_id"])[0],
                    mon.peek(c["MET_RUN"])[0])
                break
        if problem:
            check("meteor_pass", False, problem)
            return
        title = peek_chars(mon, cell_addr(
            c, c["TITLE_ROW"], c["TITLE_NAME_COL"]), c["MET_NAME_LEN"])
        verdict = peek_chars(mon, cell_addr(c, c["RES_PASS_ROW"], 1),
                             c["RES_PASS_LEN"])
        gross = mon.peek(lab["sess_gross"])[0]
        acc = mon.peek(lab["sess_acc"])[0]
        stars_n = mon.peek(lab["sess_stars"])[0]
        errs = mon.peek(lab["les_errors"])[0]
        check("meteor_pass",
              title == b"METEOR"
              and verdict == b"PASSED"
              and cell_ink(mon, c, c["RES_PASS_ROW"], 1) == c["LES_OK"]
              and errs == 0 and acc == 100 and gross >= 10 and stars_n >= 1,
              "title=%r verdict=%r gross=%d acc=%d stars=%d err=%d" % (
                  title, verdict, gross, acc, stars_n, errs))
        # The pass round had zero errors, so every key was correct and the
        # last correct key left the clack marker in dbg_snd. Nothing on the
        # result screen fires sfx without a keypress, so it still reads 1.
        check("meteor_clack",
              mon.peek(lab["dbg_snd"])[0] == 1,
              "dbg_snd=%d after a clean round"
              % mon.peek(lab["dbg_snd"])[0])
        tap(mon, lab, by_name["return"])
        back = wait_sid(mon, lab, c["SCR_MAP"])
        after_wpm = mon.peek(lab["best_wpm"] + slot_i)[0]
        after_stars = mon.peek(lab["prog_stars"] + slot_i)[0]
        want_wpm = gross if gross > before_wpm else before_wpm
        want_stars = stars_n if stars_n > before_stars else before_stars
        check("meteor_saved",
              back == c["SCR_MAP"]
              and mon.peek(lab["prog_zone"])[0] == 1
              and after_wpm == want_wpm
              and after_stars == want_stars
              and u16(mon.peek(lab["sessions"], 2)) == sessions0 + 1,
              "id=%d zone=%d wpm %d -> %d (want %d) stars %d -> %d "
              "(want %d) sess=%d" % (
                  back, mon.peek(lab["prog_zone"])[0],
                  before_wpm, after_wpm, want_wpm,
                  before_stars, after_stars, want_stars,
                  u16(mon.peek(lab["sessions"], 2))))

        if not enter_meteor(mon, lab, c, by_name, game_i):
            check("meteor_fail", False, "did not enter")
            return
        slot = meteor_falling(mon, c)
        if slot is None:
            check("meteor_fail", False, "no word")
            return
        mon.poke_many([
            (c["MET_QUOTA"], 1),
            (c["MET_SLOTS"] + slot["i"] * c["MET_WSIZE"] + c["W_ROW"], 20),
        ])
        force_one_step(mon, lab, c)
        sid = wait_sid(mon, lab, c["SCR_RESULT"], timeout=5)
        title = peek_chars(mon, cell_addr(
            c, c["TITLE_ROW"], c["TITLE_NAME_COL"]), c["MET_NAME_LEN"])
        verdict = peek_chars(mon, cell_addr(c, c["RES_PASS_ROW"], 1),
                             c["RES_AGAIN_LEN"])
        remain = slot["len"] - slot["pos"]
        stars_n = mon.peek(lab["sess_stars"])[0]
        gross = mon.peek(lab["sess_gross"])[0]
        acc = mon.peek(lab["sess_acc"])[0]
        errs = mon.peek(lab["les_errors"])[0]
        typed_n = mon.peek(lab["les_typed"])[0]
        zone = mon.peek(lab["prog_zone"])[0]
        bar_wpm, bar_acc, bar_text = target_line(c, zone, stars_n)
        nxt = peek_chars(
            mon, cell_addr(c, c["RES_NEXT_ROW"], 1), len(bar_text))
        gmark = mon.peek(cell_addr(
            c, c["RES_GROSS_ROW"], c["RES_MARK_COL"]))[0]
        amark = mon.peek(cell_addr(
            c, c["RES_ACC_ROW"], c["RES_MARK_COL"]))[0]
        gink = cell_ink(mon, c, c["RES_GROSS_ROW"], c["RES_MARK_COL"])
        aink = cell_ink(mon, c, c["RES_ACC_ROW"], c["RES_MARK_COL"])
        check("meteor_fail",
              sid == c["SCR_RESULT"]
              and title == b"METEOR"
              and verdict == b"TRY AGAIN"
              and cell_ink(mon, c, c["RES_PASS_ROW"], 1) == c["LES_BAD"]
              and stars_n == 0
              and errs == remain and typed_n == remain and remain > 0
              and gross == 0 and acc == 0
              and nxt == b"NEXT *: 10 WPM AND 90%"
              and bar_text == nxt
              and bar_wpm == 10 and bar_acc == 90
              and gmark == ord("X") and amark == ord("X")
              and gink == c["LES_BAD"] and aink == c["LES_BAD"],
              "id=%d title=%r verdict=%r stars=%d err=%d typed=%d "
              "gross=%d acc=%d next=%r marks=%d,%d ink=%d,%d" % (
                  sid, title, verdict, stars_n, errs, typed_n,
                  gross, acc, nxt, gmark, amark, gink, aink))


def check_fishing(disk, lab, c, by_name, check):
    """Zone 5's game node runs Fishing, not Meteor Shower. The picture
    is still zone 1's, so this fakes prog_zone the way the zone 2 round
    does, and builds a word blob in the free RAM below $6000 because
    zone 5's words ride in the zone file. The lake replaces the city,
    six catches pass the stop, and the result is titled FISHING."""
    z1 = gen_map.build(os.path.join(ROOT, "maps", "zone1.txt"))
    game_i, game = node_named(z1, gen_map.GAME)
    # The word blob: the zone 5 digit ring, eight words of three to
    # five characters, the same shape z5_blob writes into the zone file.
    # The quota is under the table size, so no word repeats in a round.
    digits = "47382910"
    words = ["".join(
        digits[(i % len(digits) + j) % len(digits)]
        for j in range(3 + i % 3)) for i in range(8)]
    blob = bytearray([len(words)])
    for word in words:
        blob.append(len(word))
        blob += word.encode("ascii")
    # The free gap below the map at $6000 holds the blob. It ends at
    # $5FFF, so it never collides with RODATA, whose end moves as the
    # program changes. The real z5 blob (121 bytes) is too big for the
    # gap; this eight-word blob is not.
    fish_blob = 0x6000 - len(blob)
    with Emulator(disk, warp=False) as mon:
        ready = wait_ready(mon, lab)
        if ready is not True:
            check("fishing_boot", False, str(ready))
            return
        for _ in range(4):
            tap(mon, lab, by_name["return"])
        got = wait_sid(mon, lab, c["SCR_MAP"])
        if got != c["SCR_MAP"] or mon.peek(lab["prog_zone"])[0] != 1:
            check("fishing_map", False,
                  "id=%d zone=%d" % (got, mon.peek(lab["prog_zone"])[0]))
            return
        check("fishing_map", True)
        # Zone 5 reads its quota from met_params and its words from the
        # blob the map header points at. The resident header is zone
        # 1's, so the test writes the blob and the header offset
        # itself: the header holds the offset from MAP_BASE and
        # met_blob_ptr rebases it, so a blob below $6000 wraps.
        # prog_passed is per zone: zone 5 is index 4, and the stop that
        # must open is the game node's pass index in the resident zone
        # 1 picture, exactly as the zone 2 round does.
        fish_off = (fish_blob - c["MAP_BASE"]) & 0xFFFF
        mon.poke_many(
            [(fish_blob + i, b) for i, b in enumerate(blob)]
            + [(c["MAP_BASE"] + c["MAP_MET"], fish_off & 0xFF),
               (c["MAP_BASE"] + c["MAP_MET"] + 1, fish_off >> 8),
               (lab["prog_zone"], 5),
               (lab["prog_passed"] + 4, game["pass"])])
        if not enter_meteor(mon, lab, c, by_name, game_i, freeze=False):
            check("fishing_open", False,
                  "id=%d" % mon.peek(lab["screen_id"])[0])
            return
        wait_frames(mon, lab, 2)
        # The spawn interval is read before the freeze overwrites it;
        # six frames stay inside the twelve-frame step, so the first
        # word has not moved when the freeze lands.
        every = mon.peek(c["MET_EVERY"])[0]
        freeze_meteor(mon, lab, c)
        quota = mon.peek(c["MET_QUOTA"])[0]
        limit = mon.peek(c["MET_MAX"])[0]
        title = peek_chars(mon, cell_addr(c, 0, c["MET_TITLE_COL"]),
                           c["MET_FISH_LEN"])
        hint = peek_chars(mon, cell_addr(c, 24, c["MET_HINT_COL"]),
                          c["MET_HINT_LEN"])
        zone_ch = peek_chars(mon, cell_addr(c, 0, c["MET_ZONE_COL"]), 2)
        back = peek_chars(mon, cell_addr(
            c, c["MET_BACK_ROW"], c["BACK_HINT_COL"]), c["BACK_HINT_LEN"])
        water = mon.peek(c["SCREEN"] + c["MET_CITY"] * 40, 40)
        water_ink = mon.peek(c["COLORRAM"] + c["MET_CITY"] * 40, 40)
        bank_ink = mon.peek(c["COLORRAM"] + (c["MET_CITY"] + 1) * 40)[0]
        check("fishing_screen",
              quota == c["MET_Z5_QUOTA"]
              and quota == 6
              and every == c["MET_Z5_EVERY"]
              and limit == 2
              and title == b"FISHING"
              and hint == b"TYPE THE LOWEST FISH"
              and zone_ch == b"Z5"
              and back == b"SHIFT+B = BACK"
              and set(water) == {c["TILE_WATER"]}
              # A colour cell's high nibble reads back as $F about half
              # the time; RAM holds the right colour and the VIC shows
              # only the low nibble, so mask it the way cell_ink and the
              # meteor checks do.
              and set(b & 15 for b in water_ink) == {c["CITY_WATER"]}
              and (bank_ink & 15) == c["CITY_GRASS"],
              "quota=%d every=%d max=%d title=%r hint=%r zone=%r back=%r "
              "water=%s ink=%s bank=%d" % (
                  quota, every, limit, title, hint, zone_ch, back,
                  sorted(set(water)), sorted(set(water_ink)), bank_ink))
        slot = meteor_falling(mon, c)
        shown = b"" if slot is None else slot["text"]
        check("fishing_words",
              slot is not None
              and 3 <= slot["len"] <= 5
              and shown.decode("latin1") in words,
              "slot=%s shown=%r want one of %s" % (slot, shown, words))
        # Six catches: type every word until the quota ends the round.
        problem = ""
        misses = 0
        deadline = time.time() + 90
        while not problem:
            if time.time() > deadline:
                problem = "timeout spawned=%d id=%d" % (
                    mon.peek(c["MET_SPAWNED"])[0],
                    mon.peek(lab["screen_id"])[0])
                break
            if mon.peek(lab["screen_id"])[0] == c["SCR_RESULT"]:
                break
            slot = meteor_falling(mon, c)
            if slot is None:
                # A blast is not a falling word. A few frames finish it.
                misses += 1
                if misses > 4:
                    problem = "no word, spawned=%d id=%d" % (
                        mon.peek(c["MET_SPAWNED"])[0],
                        mon.peek(lab["screen_id"])[0])
                    break
                wait_frames(mon, lab, 3)
                continue
            misses = 0
            # Hold the word still while the keys go in, so the round
            # does not wait out a fall per word.
            freeze_meteor(mon, lab, c)
            slot = meteor_falling(mon, c)
            if slot is None:
                continue
            text = slot["text"].decode("latin1")
            seen = mon.peek(c["MET_SPAWNED"])[0]
            base = c["MET_SLOTS"] + slot["i"] * c["MET_WSIZE"]
            type_word(mon, lab, by_name, text, arm_clock=(seen >= quota))
            # The last tap already lets frames run, so a blast can
            # finish before this peek. A still-falling word was not
            # typed: the keys must have missed their glyph.
            phase = mon.peek(base + c["W_PHASE"])[0]
            pos = mon.peek(base + c["W_POS"])[0]
            if phase == c["PHASE_FALL"] or pos < slot["len"]:
                problem = "not blast %r phase=%d pos=%d spawned=%d" % (
                    text, phase, pos, seen)
                break
            if phase == c["PHASE_BLAST"]:
                lo = mon.peek(lab["frames"])[0]
                mon.poke_many([
                    (base + c["W_BLAST"], 1),
                    (c["MET_EVERY"], 255),
                    (c["MET_ACC"], 0),
                    (c["MET_MARK"], lo),
                ])
                wait_frames(mon, lab, 3)
            force_one_step(mon, lab, c)
            if mon.peek(lab["screen_id"])[0] == c["SCR_RESULT"]:
                break
            spawned = mon.peek(c["MET_SPAWNED"])[0]
            if spawned == seen and meteor_falling(mon, c) is None:
                # A word before the quota must spawn on that one step.
                # The last word leaves an empty sky. Grading runs on
                # the next fall step, which a three-frame window can
                # miss, and the freeze then throws the step away.
                if seen >= quota:
                    lo = mon.peek(lab["frames"])[0]
                    mon.poke_many([
                        (c["MET_EVERY"], 1),
                        (c["MET_ACC"], 0),
                        (c["MET_MARK"], (lo - 1) & 0xFF),
                    ])
                    sid = mon.peek(lab["screen_id"])[0]
                    end = time.time() + 5
                    while sid != c["SCR_RESULT"] and time.time() < end:
                        wait_frames(mon, lab, 2)
                        sid = mon.peek(lab["screen_id"])[0]
                    if sid == c["SCR_RESULT"]:
                        break
                problem = "no spawn after %r spawned=%d id=%d run=%d" % (
                    text, spawned,
                    mon.peek(lab["screen_id"])[0],
                    mon.peek(c["MET_RUN"])[0])
                break
        if problem:
            check("fishing_pass", False, problem)
            return
        title = peek_chars(mon, cell_addr(
            c, c["TITLE_ROW"], c["TITLE_NAME_COL"]), c["MET_FISH_LEN"])
        verdict = peek_chars(mon, cell_addr(c, c["RES_PASS_ROW"], 1),
                             c["RES_PASS_LEN"])
        spawned = mon.peek(c["MET_SPAWNED"])[0]
        gross = mon.peek(lab["sess_gross"])[0]
        acc = mon.peek(lab["sess_acc"])[0]
        stars_n = mon.peek(lab["sess_stars"])[0]
        errs = mon.peek(lab["les_errors"])[0]
        check("fishing_pass",
              mon.peek(lab["screen_id"])[0] == c["SCR_RESULT"]
              and spawned == c["MET_Z5_QUOTA"]
              and title == b"FISHING"
              and verdict == b"PASSED"
              and cell_ink(mon, c, c["RES_PASS_ROW"], 1) == c["LES_OK"]
              and errs == 0 and acc == 100 and gross >= 10 and stars_n >= 1,
              "id=%d spawned=%d title=%r verdict=%r gross=%d acc=%d "
              "stars=%d err=%d" % (
                  mon.peek(lab["screen_id"])[0], spawned, title, verdict,
                  gross, acc, stars_n, errs))


def review_rows_expected(c, got):
    """Rows of the teacher review screen for one decoded student file:
    a list of (row, 40 screen bytes). Mirrors show_review: zone name,
    then one row per passed stop in road order, a blank row between
    zones, nothing past REV_LAST_ROW."""
    out = []
    row = c["REV_TOP_ROW"]
    for zi in range(c["ZONE_MAPS"]):
        name = "zone%d" % (zi + 1)
        built = gen_map.build(os.path.join(ROOT, "maps", name + ".txt"))
        scored = sorted(
            (n for n in built["nodes"]
             if n["type"] in (gen_map.LESSON, gen_map.GAME, gen_map.GATE)),
            key=lambda n: n["pass"])
        count = min(got["passed"][zi], len(scored))
        if count == 0:
            continue
        if row > c["REV_LAST_ROW"]:
            break
        line = bytearray(b" " * 40)
        title = built["name"].encode()
        line[c["REV_LABEL_COL"]:c["REV_LABEL_COL"] + len(title)] = title
        out.append((row, bytes(line)))
        row += 1
        for i in range(count):
            if row > c["REV_LAST_ROW"]:
                break
            node = scored[i]
            k = zi * 8 + i
            line = bytearray(b" " * 40)
            col = c["REV_LABEL_COL"]
            if node["type"] == gen_map.LESSON:
                line[col:col + 6] = b"LESSON"
                line[c["REV_NUM_COL"]] = 0x30 + node["number"]
            elif node["type"] == gen_map.GAME:
                line[col:col + 4] = b"GAME"
            else:
                line[col:col + 4] = b"TEST"
            for j in range(3):
                line[c["REV_STAR_COL"] + j] = (
                    c["STAR_CH"] if j < got["stars"][k] else c["STAR_EMPTY"])
            line[c["REV_WPM_LAB_COL"]:c["REV_WPM_LAB_COL"] + 3] = b"WPM"
            line[c["REV_WPM_COL"]:c["REV_WPM_COL"] + 3] = (
                b"%3d" % got["wpm"][k])
            line[c["REV_ACC_LAB_COL"]:c["REV_ACC_LAB_COL"] + 3] = b"ACC"
            line[c["REV_ACC_COL"]:c["REV_ACC_COL"] + 4] = (
                b"%3d%%" % got["acc"][k])
            out.append((row, bytes(line)))
            row += 1
        row += 1
    return out


def teacher_page_expected(c, got, name):
    """The printed student page, as VICE's ascii driver writes it: the
    header, one block per zone with passed stops (the label padded to
    ten, three star marks, best WPM and accuracy), and the PASSED total.
    Mirrors tp_body in src/teacher.s. name is the loaded student name."""
    lines = [
        "TYPING SAGA SCORES",
        "STUDENT " + name,
        "SESSIONS %d" % got["sessions"],
        "LAYOUT " + ("Mimic PC layout" if got["layout"] == 0
                     else "Use C64 layout"),
        "",
    ]
    total = 0
    any_zone = False
    for zi in range(c["ZONE_MAPS"]):
        zname = "zone%d" % (zi + 1)
        built = gen_map.build(os.path.join(ROOT, "maps", zname + ".txt"))
        scored = sorted(
            (n for n in built["nodes"]
             if n["type"] in (gen_map.LESSON, gen_map.GAME, gen_map.GATE)),
            key=lambda n: n["pass"])
        count = min(got["passed"][zi], len(scored))
        if count == 0:
            continue
        any_zone = True
        total += count
        lines.append(built["name"])
        for i in range(count):
            node = scored[i]
            k = zi * 8 + i
            if node["type"] == gen_map.LESSON:
                label = "LESSON %d" % node["number"]
            elif node["type"] == gen_map.GAME:
                label = "GAME"
            else:
                label = "TEST"
            stars = "".join(
                "*" if j < got["stars"][k] else "-" for j in range(3))
            lines.append("%-10s%s  WPM %d  ACC %d" % (
                label, stars, got["wpm"][k], got["acc"][k]))
        lines.append("")
    if not any_zone:
        lines.append("NO LESSONS PASSED YET")
    lines.append("PASSED %d STOPS" % total)
    return "\n".join(lines)


def check_teacher_review(disk, lab, c, by_name, check):
    """Teacher mode on the disk the suite leaves: ADA.TS with progress
    and TEACHER.PW (abcd, set by the pw_* checks). A copy gets an empty
    student, ZED.TS, for the nothing-passed screen. Mostly mouse: the
    student list, the review rows against the decoded file, Back,
    Log out, and no write to any student file."""
    rdisk = os.path.join(ROOT, "build", "teacher-review.d64")
    shutil.copyfile(disk, rdisk)
    blank = os.path.join(ROOT, "build", "zed.bin")
    with open(blank, "wb") as fh:
        fh.write(student.encode({}))
    subprocess.run(["c1541", rdisk, "-write", blank, "zed.ts,s"],
                   stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        ada_raw = student.read_named(rdisk, "ADA.TS")
        zed_raw = student.read_named(rdisk, "ZED.TS")
        pw_ok = teacher_pw.check(student.read_named(rdisk, "TEACHER.PW"), "abcd")
    except (SystemExit, ValueError) as exc:
        check("teacher_review_disk", False, str(exc))
        return
    check("teacher_review_disk", pw_ok, "TEACHER.PW is not abcd")
    if not pw_ok:
        return
    image = open(rdisk, "rb").read()
    names = [e["name"][:-3].encode() for e in student.entries(image)
              if e["name"].endswith(".TS")][:c["STU_SLOTS"]]
    mx = c["MENU_ITEM_COL"] * 8 + 4
    ada_i = names.index(b"ADA")
    name = names[ada_i].decode("latin1")

    def click(m, row):
        y = row * 8 + 4
        poke_mouse(m, lab, mx, y, 0)
        poke_mouse(m, lab, mx, y, 1)
        poke_mouse(m, lab, mx, y, 0)

    def row_bytes(row):
        return bytes(mon.peek(cell_addr(c, row, 0), 40))

    with Emulator(rdisk, printer=True) as mon:
        ready = wait_ready(mon, lab)
        if ready is not True:
            check("teacher_review_boot", False, str(ready))
            return
        tap(mon, lab, by_name["return"])
        click(mon, c["MENU_ITEM1_ROW"])
        sid = wait_sid(mon, lab, c["SCR_PW"], timeout=30)
        type_chars(mon, lab, by_name, "abcd")
        tap(mon, lab, by_name["return"])
        sid = wait_sid(mon, lab, c["SCR_THOME"], timeout=30)
        click(mon, c["WHO_ROW0"])
        sid = wait_sid(mon, lab, c["SCR_TLIST"], timeout=30)

        # Roster rows, then Back. The highlight reverses glyphs, so
        # compare the low seven bits.
        shown = []
        for i in range(len(names) + 1):
            raw = peek_chars(mon, cell_addr(
                c, c["WHO_ROW0"] + 2 * i, c["MENU_ITEM_COL"]), 12)
            shown.append(bytes(b & 0x7F for b in raw).rstrip(b" \x00"))
        want = names + [b"Back"]
        check("tlist_names",
              sid == c["SCR_TLIST"] and shown == want
              and mon.peek(lab["menu_count"])[0] == len(want),
              "id=%d %r want %r" % (sid, shown, want))

        # Click ADA. The review must match the file, row by row.
        click(mon, c["WHO_ROW0"] + 2 * ada_i)
        sid = wait_sid(mon, lab, c["SCR_REVIEW"], timeout=30)
        check("tlist_click", sid == c["SCR_REVIEW"], "id=%d" % sid)
        got = student.decode(ada_raw)
        expect = review_rows_expected(c, got)
        bad = [(r, row_bytes(r), want) for r, want in expect
               if row_bytes(r) != want]
        head = peek_chars(mon, cell_addr(c, c["REV_TITLE_ROW"], 0), 12)
        check("review_rows",
              expect and not bad and head == b" SCORES  ADA",
              "%d rows, bad %r head %r" % (len(expect), bad[:2], head))
        first = expect[1][0] if len(expect) > 1 else c["REV_TOP_ROW"]
        stars = row_bytes(first)[c["REV_STAR_COL"]:c["REV_STAR_COL"] + 3]
        star_ink = cell_ink(mon, c, first, c["REV_STAR_COL"])
        check("review_stars",
              all(s in (c["STAR_CH"], c["STAR_EMPTY"]) for s in stars)
              and (got["stars"][0] == 0 or star_ink == c["COL_STAR"]),
              "%r ink=%d" % (stars, star_ink))
        check("shot_review", shot(mon, os.path.join(
            ROOT, "build", "shots", "12_review.png")))

        # Print report: the printer banner on the still-up review screen.
        click(mon, c["REV_ITEM_ROW0"])
        banner = b""
        deadline = time.time() + 15
        while time.time() < deadline:
            banner = peek_chars(mon, cell_addr(
                c, c["DISK_MSG_ROW"], c["DISK_MSG_COL"]), c["MSG_PRINTED_LEN"])
            if banner == b"PRINTED":
                break
            time.sleep(0.05)
        ink = cell_ink(mon, c, c["DISK_MSG_ROW"], c["DISK_MSG_COL"])
        check("tprint_ok",
              mon.peek(lab["screen_id"])[0] == c["SCR_REVIEW"]
              and banner == b"PRINTED" and ink == c["LES_OK"],
              "id=%d %r ink=%d" % (
                  mon.peek(lab["screen_id"])[0], banner, ink))
        click(mon, c["REV_ITEM_ROW0"] + 2)
        sid = wait_sid(mon, lab, c["SCR_TLIST"], timeout=15)
        check("review_click_back", sid == c["SCR_TLIST"], "id=%d" % sid)

        # The empty student says so.
        zed_i = names.index(b"ZED") if b"ZED" in names else -1
        if zed_i >= 0:
            click(mon, c["WHO_ROW0"] + 2 * zed_i)
            sid = wait_sid(mon, lab, c["SCR_REVIEW"], timeout=30)
            none = peek_chars(mon, cell_addr(
                c, c["REV_TOP_ROW"], c["REV_LABEL_COL"]), c["REV_NONE_LEN"])
            check("review_empty",
                  sid == c["SCR_REVIEW"] and none == b"NO LESSONS PASSED YET",
                  "id=%d %r" % (sid, none))
            tap(mon, lab, by_name["B"], shift=1)
            wait_sid(mon, lab, c["SCR_TLIST"], timeout=15)
        else:
            check("review_empty", False, "ZED.TS not listed %r" % names)

        click(mon, c["WHO_ROW0"] + 2 * len(names))
        sid = wait_sid(mon, lab, c["SCR_THOME"], timeout=15)
        check("tlist_click_back",
              sid == c["SCR_THOME"],
              "id=%d" % sid)
        click(mon, c["WHO_ROW0"] + 6)
        sid = wait_sid(mon, lab, c["SCR_ROLE"], timeout=15)
        check("tlist_click_logout",
              sid == c["SCR_ROLE"] and mon.peek(lab["stu_on"])[0] == 0,
              "id=%d on=%d" % (sid, mon.peek(lab["stu_on"])[0]))

    # The printer wrote the page when the channel closed at exit.
    page_path = os.path.join(ROOT, "build", "print", "device4.txt")
    try:
        praw = open(page_path, "rb").read()
    except OSError as exc:
        check("tprint_page", False, str(exc))
    else:
        ptext = praw.replace(b"\r\n", b"\n").replace(b"\r", b"\n")
        check("tprint_page",
              ptext.decode("latin1").strip("\n")
              == teacher_page_expected(c, got, name).strip("\n"),
              repr(praw[:400]))

    # No printer: the same click says NO PRINTER in red.
    with Emulator(rdisk) as mon2:
        ready = wait_ready(mon2, lab)
        if ready is not True:
            check("tprint_none", False, str(ready))
        else:
            tap(mon2, lab, by_name["return"])
            click(mon2, c["MENU_ITEM1_ROW"])
            wait_sid(mon2, lab, c["SCR_PW"], timeout=30)
            type_chars(mon2, lab, by_name, "abcd")
            tap(mon2, lab, by_name["return"])
            wait_sid(mon2, lab, c["SCR_THOME"], timeout=30)
            click(mon2, c["WHO_ROW0"])
            sid = wait_sid(mon2, lab, c["SCR_TLIST"], timeout=30)
            click(mon2, c["WHO_ROW0"] + 2 * ada_i)
            sid = wait_sid(mon2, lab, c["SCR_REVIEW"], timeout=30)
            click(mon2, c["REV_ITEM_ROW0"])
            missing = b""
            deadline = time.time() + 15
            while time.time() < deadline:
                missing = peek_chars(mon2, cell_addr(
                    c, c["DISK_MSG_ROW"], c["DISK_MSG_COL"]),
                    c["MSG_NOPRN_LEN"])
                if missing == b"NO PRINTER":
                    break
                time.sleep(0.05)
            ink = cell_ink(mon2, c, c["DISK_MSG_ROW"], c["DISK_MSG_COL"])
            check("tprint_none",
                  sid == c["SCR_REVIEW"] and missing == b"NO PRINTER"
                  and ink == c["LES_BAD"],
                  "id=%d %r ink=%d" % (sid, missing, ink))
    check("teacher_no_save",
          student.read_named(rdisk, "ADA.TS") == ada_raw
          and student.read_named(rdisk, "ZED.TS") == zed_raw)


def check_teacher_pwchange(disk, lab, c, by_name, check):
    """The teacher changes the password from the home screen. The entry
    opens in SET1: a mismatch says DID NOT MATCH and keeps the old one,
    two matching entries write TEACHER.PW and return home with PASSWORD
    CHANGED. The new password then logs in; the old one is wrong."""
    rdisk = os.path.join(ROOT, "build", "pwchange.d64")
    shutil.copyfile(disk, rdisk)
    try:
        pw_ok = teacher_pw.check(student.read_named(rdisk, "TEACHER.PW"), "abcd")
    except (SystemExit, ValueError) as exc:
        check("pwchange_disk", False, str(exc))
        return
    check("pwchange_disk", pw_ok, "TEACHER.PW is not abcd")
    if not pw_ok:
        return
    mx = c["MENU_ITEM_COL"] * 8 + 4

    def click(m, row):
        y = row * 8 + 4
        poke_mouse(m, lab, mx, y, 0)
        poke_mouse(m, lab, mx, y, 1)
        poke_mouse(m, lab, mx, y, 0)

    with Emulator(rdisk) as mon:
        ready = wait_ready(mon, lab)
        if ready is not True:
            check("pwchange_boot", False, str(ready))
            return
        # Log in as the teacher (abcd): lands on the home screen.
        tap(mon, lab, by_name["return"])
        click(mon, c["MENU_ITEM1_ROW"])
        wait_sid(mon, lab, c["SCR_PW"], timeout=30)
        type_chars(mon, lab, by_name, "abcd")
        tap(mon, lab, by_name["return"])
        sid = wait_sid(mon, lab, c["SCR_THOME"], timeout=30)
        # Home: the title and the four items.
        title = peek_chars(mon, cell_addr(
            c, c["MENU_TITLE_ROW"], c["THOME_TITLE_COL"]), c["THOME_TITLE_LEN"])
        items = []
        for i, ln in enumerate(
                (c["THOME_STUDENTS_LEN"], c["THOME_PLAY_LEN"], c["THOME_PW_LEN"],
                 c["LOGOUT_LEN"])):
            raw = peek_chars(mon, cell_addr(
                c, c["WHO_ROW0"] + 2 * i, c["MENU_ITEM_COL"]), ln)
            items.append(bytes(b & 0x7F for b in raw).rstrip(b" \x00"))
        check("pwchange_home",
              sid == c["SCR_THOME"] and title == b"TEACHER"
              and items == [b"Students", b"Play lessons", b"Change password",
                            b"Log out"],
              "id=%d %r %r" % (sid, title, items))

        # Change password opens in SET1 (enter the new one).
        click(mon, c["WHO_ROW0"] + 4)
        wait_sid(mon, lab, c["SCR_PW"], timeout=30)
        set1 = peek_chars(mon, cell_addr(
            c, c["MENU_TITLE_ROW"], c["PW_SET_COL"]), c["PW_SET_LEN"])
        check("pwchange_set1",
              mon.peek(lab["screen_id"])[0] == c["SCR_PW"]
              and mon.peek(lab["pw_mode"])[0] == c["PW_MODE_SET1"]
              and set1 == b"NEW TEACHER PASSWORD",
              "id=%d mode=%d %r" % (
                  mon.peek(lab["screen_id"])[0],
                  mon.peek(lab["pw_mode"])[0], set1))
        # Back (the STOP key on an entry screen) leaves the change: home
        # again, the file untouched, and Change password opens again.
        tap(mon, lab, by_name["stop"])
        sid = wait_sid(mon, lab, c["SCR_THOME"], timeout=15)
        blob = student.read_named(rdisk, "TEACHER.PW")
        check("pwchange_back",
              sid == c["SCR_THOME"] and mon.peek(lab["pw_change"])[0] == 0
              and teacher_pw.check(blob, "abcd"),
              "id=%d change=%d" % (sid, mon.peek(lab["pw_change"])[0]))
        # Cursor keys + Return this time: two downs to Change password.
        tap(mon, lab, by_name["cud"])
        tap(mon, lab, by_name["cud"])
        tap(mon, lab, by_name["return"])
        sid = wait_sid(mon, lab, c["SCR_PW"], timeout=30)
        check("pwchange_keys",
              sid == c["SCR_PW"] and mon.peek(lab["pw_change"])[0] == 1
              and mon.peek(lab["pw_mode"])[0] == c["PW_MODE_SET1"],
              "id=%d change=%d" % (sid, mon.peek(lab["pw_change"])[0]))
        # Mismatch: the second entry differs -> DID NOT MATCH, stay SET1.
        type_chars(mon, lab, by_name, "pqrs")
        tap(mon, lab, by_name["return"])
        again = peek_chars(mon, cell_addr(
            c, c["MENU_TITLE_ROW"], c["PW_AGAIN_COL"]), c["PW_AGAIN_LEN"])
        check("pwchange_set2",
              mon.peek(lab["screen_id"])[0] == c["SCR_PW"]
              and mon.peek(lab["pw_mode"])[0] == c["PW_MODE_SET2"]
              and again == b"TYPE IT AGAIN",
              "id=%d mode=%d %r" % (
                  mon.peek(lab["screen_id"])[0],
                  mon.peek(lab["pw_mode"])[0], again))
        type_chars(mon, lab, by_name, "vwxy")
        tap(mon, lab, by_name["return"])
        nomatch = peek_chars(mon, cell_addr(
            c, c["DISK_MSG_ROW"], c["DISK_MSG_COL"]), c["PW_NOMATCH_LEN"])
        check("pwchange_nomatch",
              mon.peek(lab["screen_id"])[0] == c["SCR_PW"]
              and mon.peek(lab["pw_mode"])[0] == c["PW_MODE_SET1"]
              and nomatch == b"DID NOT MATCH",
              "id=%d mode=%d %r" % (
                  mon.peek(lab["screen_id"])[0],
                  mon.peek(lab["pw_mode"])[0], nomatch))
        # The real change: two matching entries write and say CHANGED.
        type_chars(mon, lab, by_name, "wxyz")
        tap(mon, lab, by_name["return"])
        type_chars(mon, lab, by_name, "wxyz")
        tap(mon, lab, by_name["return"])
        sid = wait_sid(mon, lab, c["SCR_THOME"], timeout=30)
        changed = peek_chars(mon, cell_addr(
            c, c["DISK_MSG_ROW"], c["DISK_MSG_COL"]), c["PW_CHANGED_LEN"])
        ink = cell_ink(mon, c, c["DISK_MSG_ROW"], c["DISK_MSG_COL"])
        check("pwchange_ok",
              sid == c["SCR_THOME"] and changed == b"PASSWORD CHANGED"
              and ink == c["COL_TITLE"],
              "id=%d %r ink=%d" % (sid, changed, ink))
        blob = student.read_named(rdisk, "TEACHER.PW")
        check("pwchange_file",
              teacher_pw.check(blob, "wxyz") and not teacher_pw.check(blob, "abcd"),
              "TEACHER.PW is not wxyz")
        pws = [e["name"] for e in student.entries(open(rdisk, "rb").read())
               if e["name"].upper() == "TEACHER.PW"]
        check("pwchange_one_file", len(pws) == 1, "%r" % pws)
        # Students, then the back key on the list (SHIFT+B) -> home.
        click(mon, c["WHO_ROW0"])
        sid = wait_sid(mon, lab, c["SCR_TLIST"], timeout=30)
        tap(mon, lab, by_name["B"], shift=1)
        check("pwchange_tlist_backkey",
              sid == c["SCR_TLIST"]
              and wait_sid(mon, lab, c["SCR_THOME"], timeout=15)
              == c["SCR_THOME"],
              "tlist=%d id=%d" % (sid, mon.peek(lab["screen_id"])[0]))
        # Log out, then log back in with the new password.
        click(mon, c["WHO_ROW0"] + 6)
        wait_sid(mon, lab, c["SCR_ROLE"], timeout=15)
        click(mon, c["MENU_ITEM1_ROW"])
        wait_sid(mon, lab, c["SCR_PW"], timeout=30)
        type_chars(mon, lab, by_name, "wxyz")
        tap(mon, lab, by_name["return"])
        check("pwchange_relogin",
              wait_sid(mon, lab, c["SCR_THOME"], timeout=30) == c["SCR_THOME"],
              "id=%d" % mon.peek(lab["screen_id"])[0])
        # The old password is now wrong.
        click(mon, c["WHO_ROW0"] + 6)
        wait_sid(mon, lab, c["SCR_ROLE"], timeout=15)
        click(mon, c["MENU_ITEM1_ROW"])
        wait_sid(mon, lab, c["SCR_PW"], timeout=30)
        type_chars(mon, lab, by_name, "abcd")
        tap(mon, lab, by_name["return"])
        wrong = peek_chars(mon, cell_addr(
            c, c["DISK_MSG_ROW"], c["DISK_MSG_COL"]), c["PW_WRONG_LEN"])
        check("pwchange_old_wrong",
              mon.peek(lab["screen_id"])[0] == c["SCR_PW"]
              and wrong == b"WRONG PASSWORD",
              "id=%d %r" % (mon.peek(lab["screen_id"])[0], wrong))


def check_teacher_play(disk, lab, c, by_name, check):
    """The teacher plays any lesson with no gates. Play lessons opens the
    world list first. Every stop is open, nothing is saved (stu_on stays
    0, so the student files are untouched), and BACK from the map returns
    to the teacher home instead of the student menu. The normal teacher
    flow still works after a play session."""
    rdisk = os.path.join(ROOT, "build", "teacher-play.d64")
    shutil.copyfile(disk, rdisk)
    try:
        pw_ok = teacher_pw.check(student.read_named(rdisk, "TEACHER.PW"), "abcd")
    except (SystemExit, ValueError) as exc:
        check("tplay_disk", False, str(exc))
        return
    check("tplay_disk", pw_ok, "TEACHER.PW is not abcd")
    if not pw_ok:
        return
    z1 = gen_map.build(os.path.join(ROOT, "maps", "zone1.txt"))
    z2 = gen_map.build(os.path.join(ROOT, "maps", "zone2.txt"))
    z3 = gen_map.build(os.path.join(ROOT, "maps", "zone3.txt"))
    z4 = gen_map.build(os.path.join(ROOT, "maps", "zone4.txt"))
    z5 = gen_map.build(os.path.join(ROOT, "maps", "zone5.txt"))
    worlds = (z1, z2, z3, z4, z5)
    start_i, start_node = node_named(z1, gen_map.START)
    game_i, _game = node_named(z1, gen_map.GAME)
    tun_i, _tun = node_named(z1, gen_map.TUNNEL)
    gate1_i, _g1 = node_named(z1, gen_map.GATE)
    z2_start_i, _z2s = node_named(z2, gen_map.START)
    z2_tun_i, _z2t = node_named(z2, gen_map.TUNNEL)
    gate2_i, _g2 = node_named(z2, gen_map.GATE)
    z3_start_i, _z3s = node_named(z3, gen_map.START)
    play_open = (1 << c["ZONE_MAPS"]) - 1
    all_passed = c["PLAY_ALL_PASSED"]
    def disk_state():
        """Directory names, and every .TS file's bytes."""
        image = open(rdisk, "rb").read()
        ents = student.entries(image)
        files = {e["name"]: student.read_chain(image, e["track"], e["sector"])
                 for e in ents if e["name"].endswith(".TS")}
        return sorted(e["name"] for e in ents), files

    before = disk_state()
    scored = [n for n in before[0] if n.endswith(".TS")]
    mx = c["MENU_ITEM_COL"] * 8 + 4

    def click(m, row):
        y = row * 8 + 4
        poke_mouse(m, lab, mx, y, 0)
        poke_mouse(m, lab, mx, y, 1)
        poke_mouse(m, lab, mx, y, 0)

    def home_items(m):
        out = []
        for i, ln in enumerate(
                (c["THOME_STUDENTS_LEN"], c["THOME_PLAY_LEN"],
                 c["THOME_PW_LEN"], c["LOGOUT_LEN"])):
            raw = peek_chars(m, cell_addr(
                c, c["WHO_ROW0"] + 2 * i, c["MENU_ITEM_COL"]), ln)
            out.append(bytes(b & 0x7F for b in raw).rstrip(b" \x00"))
        return out

    with Emulator(rdisk) as mon:
        ready = wait_ready(mon, lab)
        if ready is not True:
            check("tplay_boot", False, str(ready))
            return
        # Log in as the teacher (abcd): lands on the home screen.
        tap(mon, lab, by_name["return"])
        click(mon, c["MENU_ITEM1_ROW"])
        wait_sid(mon, lab, c["SCR_PW"], timeout=30)
        type_chars(mon, lab, by_name, "abcd")
        tap(mon, lab, by_name["return"])
        sid = wait_sid(mon, lab, c["SCR_THOME"], timeout=30)
        got = home_items(mon)
        check("tplay_home",
              sid == c["SCR_THOME"]
              and got == [b"Students", b"Play lessons", b"Change password",
                          b"Log out"]
              and mon.peek(lab["menu_count"])[0] == c["THOME_ITEMS"],
              "id=%d %r count=%d" % (
                  sid, got, mon.peek(lab["menu_count"])[0]))

        # Play lessons: the world list opens. Picking Home Meadow then
        # enters that map with every stop open and nothing saved.
        click(mon, c["WHO_ROW0"] + 2)
        sid = wait_sid(mon, lab, c["SCR_TUNNEL"], timeout=30)
        listed = []
        for i, zone in enumerate(worlds):
            row = c["MENU_ITEM0_ROW"] + 2 * i
            listed.append(bytes(peek_chars(
                mon, cell_addr(c, row, c["MENU_ITEM_COL"]),
                len(zone["name"]))))
        ids = list(mon.peek(lab["tunnel_id"], c["ZONE_MAPS"]))
        check("tplay_worlds",
              sid == c["SCR_TUNNEL"]
              and listed == [z["name"].encode() for z in worlds]
              and mon.peek(lab["menu_count"])[0] == c["ZONE_MAPS"] + 1
              and ids == list(range(1, c["ZONE_MAPS"] + 1))
              and mon.peek(lab["dbg_pass"])[0] == 0
              and mon.peek(lab["teach_play"])[0] == 1
              and mon.peek(lab["stu_on"])[0] == 0
              and mon.peek(lab["prog_open"])[0] == play_open,
              "id=%d %r count=%d ids=%s pass=%d play=%d on=%d open=%d" % (
                  sid, listed, mon.peek(lab["menu_count"])[0], ids,
                  mon.peek(lab["dbg_pass"])[0],
                  mon.peek(lab["teach_play"])[0],
                  mon.peek(lab["stu_on"])[0],
                  mon.peek(lab["prog_open"])[0]))
        tap(mon, lab, by_name["return"])
        sid = wait_sid(mon, lab, c["SCR_MAP"], timeout=30)
        settled = wait_settled_map(
            mon, lab, c, 1, z1["name"], start_i, start_node)
        passed = [mon.peek(lab["prog_passed"] + z)[0] for z in range(8)]
        check("tplay_enter",
              settled and sid == c["SCR_MAP"]
              and mon.peek(lab["prog_zone"])[0] == 1
              and mon.peek(lab["map_node"])[0] == start_i
              and mon.peek(lab["teach_play"])[0] == 1
              and mon.peek(lab["stu_on"])[0] == 0
              and mon.peek(lab["prog_open"])[0] == play_open
              and passed == [all_passed] * 8,
              "set=%s id=%d zone=%d node=%s play=%d on=%d open=%d %r" % (
                  settled, sid, mon.peek(lab["prog_zone"])[0],
                  mon.peek(lab["map_node"])[0],
                  mon.peek(lab["teach_play"])[0],
                  mon.peek(lab["stu_on"])[0],
                  mon.peek(lab["prog_open"])[0], passed))

        # A game opens and closes in play mode, staying on its node.
        here = walk_nodes(mon, lab, by_name, z1, start_i, game_i)
        check("tplay_walk_game", here == game_i, "node=%s want=%d" % (
            here, game_i))
        if here == game_i:
            tap(mon, lab, by_name["return"])
            gid = wait_sid(mon, lab, c["SCR_GAME"], timeout=8)
            tap(mon, lab, by_name["stop"])
            back = wait_sid(mon, lab, c["SCR_MAP"], timeout=8)
            check("tplay_game",
                  gid == c["SCR_GAME"] and back == c["SCR_MAP"]
                  and mon.peek(lab["map_node"])[0] == game_i,
                  "enter=%s back=%s node=%d" % (
                      gid, back, mon.peek(lab["map_node"])[0]))

        # Zone 1's test opens although nothing before it is passed. The
        # gate's minute test runs on the lesson screen (SCR_LESSON).
        got = walk_nodes(mon, lab, by_name, z1, game_i, gate1_i)
        gid = back = 0
        if got == gate1_i:
            tap(mon, lab, by_name["return"])
            gid = wait_sid(mon, lab, c["SCR_LESSON"], timeout=8)
            tap(mon, lab, by_name["stop"])
            back = wait_sid(mon, lab, c["SCR_MAP"], timeout=8)
        check("tplay_gate_open_z1",
              got == gate1_i and gid == c["SCR_LESSON"]
              and back == c["SCR_MAP"],
              "node=%s want=%d enter=%s back=%s" % (
                  got, gate1_i, gid, back))

        # The gate no longer blocks: walk on to the tunnel.
        got = walk_nodes(mon, lab, by_name, z1, gate1_i, tun_i)
        check("tplay_gate_z1", got == tun_i,
              "node=%s want=%d" % (got, tun_i))

        # The tunnel lists all three open zones; zone 2 then loads.
        if got == tun_i:
            tap(mon, lab, by_name["return"])
            zone2_item = peek_chars(
                mon, cell_addr(c, c["MENU_ITEM1_ROW"], c["MENU_ITEM_COL"]),
                c["ZONE2_NAME_LEN"])
            zone3_item = peek_chars(
                mon, cell_addr(c, c["MENU_ITEM2_ROW"], c["MENU_ITEM_COL"]),
                c["ZONE3_NAME_LEN"])
            check("tplay_tunnel_zones",
                  zone2_item == z2["name"].encode()
                  and zone3_item == z3["name"].encode()
                  and mon.peek(lab["prog_open"])[0] == play_open,
                  "%r %r open=%d" % (
                      zone2_item, zone3_item,
                      mon.peek(lab["prog_open"])[0]))
            tap(mon, lab, by_name["cud"])
            tap(mon, lab, by_name["return"])
            sid = wait_sid(mon, lab, c["SCR_MAP"], timeout=30)
            check("tplay_tunnel_z2",
                  sid == c["SCR_MAP"] and mon.peek(lab["prog_zone"])[0] == 2
                  and mon.peek(lab["map_node"])[0] == z2_start_i,
                  "id=%d zone=%d node=%s" % (
                      sid, mon.peek(lab["prog_zone"])[0],
                      mon.peek(lab["map_node"])[0]))
            # Zone 2's test opens too.
            got = walk_nodes(mon, lab, by_name, z2, z2_start_i, gate2_i)
            gid = back = 0
            if got == gate2_i:
                tap(mon, lab, by_name["return"])
                gid = wait_sid(mon, lab, c["SCR_LESSON"], timeout=8)
                tap(mon, lab, by_name["stop"])
                back = wait_sid(mon, lab, c["SCR_MAP"], timeout=8)
            check("tplay_gate_open_z2",
                  got == gate2_i and gid == c["SCR_LESSON"]
                  and back == c["SCR_MAP"],
                  "node=%s want=%d enter=%s back=%s" % (
                      got, gate2_i, gid, back))
            # And from zone 2's tunnel, zone 3 loads at its start.
            got = walk_nodes(mon, lab, by_name, z2, gate2_i, z2_tun_i)
            if got == z2_tun_i:
                tap(mon, lab, by_name["return"])
                tap(mon, lab, by_name["cud"])
                tap(mon, lab, by_name["cud"])
                tap(mon, lab, by_name["return"])
                sid = wait_sid(mon, lab, c["SCR_MAP"], timeout=30)
                check("tplay_tunnel_z3",
                      sid == c["SCR_MAP"]
                      and mon.peek(lab["prog_zone"])[0] == 3
                      and mon.peek(lab["map_node"])[0] == z3_start_i,
                      "id=%d zone=%d node=%s" % (
                          sid, mon.peek(lab["prog_zone"])[0],
                          mon.peek(lab["map_node"])[0]))

        # BACK from the map returns to the home screen, not the student menu.
        tap(mon, lab, by_name["B"])
        sid = wait_sid(mon, lab, c["SCR_THOME"], timeout=20)
        check("tplay_back",
              sid == c["SCR_THOME"] and mon.peek(lab["teach_play"])[0] == 0,
              "id=%d play=%d" % (sid, mon.peek(lab["teach_play"])[0]))

        # The roster still loads after playing. Open the first student's
        # review: stu_load sets stu_on and fills the stars. Then Back,
        # Back, Play lessons again: stu_on is 0 and no star or name of
        # that student is left in RAM, so nothing can save over the file.
        click(mon, c["WHO_ROW0"])
        tid = wait_sid(mon, lab, c["SCR_TLIST"], timeout=30)
        click(mon, c["WHO_ROW0"])
        rid = wait_sid(mon, lab, c["SCR_REVIEW"], timeout=30)
        rv_on = mon.peek(lab["stu_on"])[0]
        rv_stars = sum(mon.peek(lab["prog_stars"], 64))
        tap(mon, lab, by_name["B"], shift=1)
        wait_sid(mon, lab, c["SCR_TLIST"], timeout=30)
        tap(mon, lab, by_name["B"], shift=1)
        wait_sid(mon, lab, c["SCR_THOME"], timeout=15)
        click(mon, c["WHO_ROW0"] + 2)
        wait_sid(mon, lab, c["SCR_TUNNEL"], timeout=30)
        tap(mon, lab, by_name["return"])
        sid = wait_sid(mon, lab, c["SCR_MAP"], timeout=30)
        stars = sum(mon.peek(lab["prog_stars"], 64))
        check("tplay_after_review",
              tid == c["SCR_TLIST"] and rid == c["SCR_REVIEW"]
              and rv_on == 1 and rv_stars > 0
              and sid == c["SCR_MAP"] and mon.peek(lab["stu_on"])[0] == 0
              and mon.peek(lab["name_len"])[0] == 0 and stars == 0
              and mon.peek(lab["teach_play"])[0] == 1,
              "tlist=%d review=%d rv_on=%d rv_stars=%d id=%d on=%d "
              "name=%d stars=%d play=%d" % (
                  tid, rid, rv_on, rv_stars, sid,
                  mon.peek(lab["stu_on"])[0], mon.peek(lab["name_len"])[0],
                  stars, mon.peek(lab["teach_play"])[0]))

        # Q from that play session quits to the title, teach_play cleared.
        tap(mon, lab, by_name["Q"])
        sid = wait_sid(mon, lab, c["SCR_TITLE"], timeout=20)
        check("tplay_quit",
              sid == c["SCR_TITLE"] and mon.peek(lab["teach_play"])[0] == 0,
              "id=%d play=%d" % (sid, mon.peek(lab["teach_play"])[0]))

    after = disk_state()
    check("tplay_nosave",
          before[0] == after[0] and before[1] == after[1] and bool(scored),
          "%r -> %r, same bytes=%s" % (
               before[0], after[0], before[1] == after[1]))


def check_teacher_reset(disk, lab, c, by_name, check):
    """The teacher clears one stop's scores, or resets from a stop forward.

    A student with a passed stop gets a third review item, "Reset scores".
    It walks zone, stop, action (clear or reset-from-here), and a confirm.
    Clear zeroes the stars and best scores but keeps the stop passed. Reset
    from here keeps this stop passed, closes it and every later stop, zeroes
    their scores, and parks the student at the zone's start. The map then
    plays the frontier test directly (no gate screen)."""
    rdisk = os.path.join(ROOT, "build", "teacher-reset.d64")
    shutil.copyfile(disk, rdisk)

    def c1541(args):
        return subprocess.run(
            ["c1541", rdisk] + args, capture_output=True, text=True)

    # Start from a clean student set: wipe .TS/.TN/.PW, then write the
    # teacher password and two students. c1541 -write takes a local file
    # then the on-disk name with an ,s type suffix.
    def put_file(diskname, data):
        blob = os.path.join(ROOT, "build", "rs-" + diskname.lower())
        with open(blob, "wb") as fh:
            fh.write(data)
        r = c1541(["-write", blob, diskname.lower() + ",s"])
        assert r.returncode == 0, "write %s %s" % (
            diskname, r.stderr.strip())

    for ent in student.entries(open(rdisk, "rb").read()):
        top = ent["name"].upper()
        if (top.endswith(".TS") or top.endswith(".TN")
                or top.endswith(".PW")):
            c1541(["-delete", ent["name"].lower()])

    put_file("TEACHER.PW", teacher_pw.encode("abcd"))

    stars, wpm, acc = [0] * 64, [0] * 64, [0] * 64
    for k in range(7):            # HOME MEADOW, k=0..6
        stars[k], wpm[k], acc[k] = [1, 2, 3, 1, 2, 3, 1][k], 30 + k, 95 - k
    for k, s, w, a in ((8, 2, 37, 97), (9, 3, 38, 96), (10, 1, 39, 95)):
        stars[k], wpm[k], acc[k] = s, w, a     # TOP RIDGE, k=8,9,10
    rs = {
        "ver": 1, "layout": 0, "zone": 2, "node": 0xFF, "open": 3,
        "passed": [7, 3, 0, 0, 0, 0, 0, 0],
        "stars": stars, "wpm": wpm, "acc": acc,
        "keys": [3] + [0] * 63, "sessions": 9,
    }
    put_file("RS.TS", student.encode(rs))
    ns = {
        "ver": 1, "layout": 0, "zone": 1, "node": 0xFF, "open": 1,
        "passed": [0, 0, 0, 0, 0, 0, 0, 0],
        "stars": [0] * 64, "wpm": [0] * 64, "acc": [0] * 64,
        "keys": [0] * 64, "sessions": 0,
    }
    put_file("NS.TS", student.encode(ns))

    def disk_state():
        image = open(rdisk, "rb").read()
        ents = student.entries(image)
        files = {e["name"]: student.read_chain(
            image, e["track"], e["sector"])
            for e in ents if e["name"].endswith(".TS")}
        return sorted(e["name"] for e in ents), files

    before = disk_state()
    check("tr_setup",
          teacher_pw.check(student.read_named(rdisk, "TEACHER.PW"), "abcd")
          and student.decode(student.read_named(rdisk, "RS.TS"))["passed"]
          == [7, 3, 0, 0, 0, 0, 0, 0],
          "pw=%r" % (student.read_named(rdisk, "TEACHER.PW"),))

    # Expected file, updated in lockstep with each action.
    exp = {
        "passed": list(rs["passed"]), "stars": list(stars), "wpm": list(wpm),
        "acc": list(acc), "zone": rs["zone"], "node": rs["node"],
        "open": rs["open"],
    }

    def clear_at(k):
        exp["stars"][k] = exp["wpm"][k] = exp["acc"][k] = 0

    def reset_from(z, i):
        exp["passed"][z] = i
        for k in range(z * 8 + i, (z + 1) * 8):
            clear_at(k)
        for zz in range(z + 1, 8):
            exp["passed"][zz] = 0
            for k in range(zz * 8, zz * 8 + 8):
                clear_at(k)
            exp["open"] &= ~(1 << zz)
        if exp["zone"] - 1 >= z:
            exp["zone"], exp["node"] = z + 1, 0xFF

    def rs_ok(name):
        got = student.decode(student.read_named(rdisk, "RS.TS"))
        ok = (got["passed"] == exp["passed"] and got["stars"] == exp["stars"]
              and got["wpm"] == exp["wpm"] and got["acc"] == exp["acc"]
              and got["zone"] == exp["zone"] and got["node"] == exp["node"]
              and got["open"] == exp["open"])
        check(name, ok, "passed=%r zone=%d node=%d open=%d stars1=%d wpm1=%d"
              % (got["passed"], got["zone"], got["node"], got["open"],
                 got["stars"][1], got["wpm"][1]))

    # The roster lists .TS students in disk directory (creation) order, not
    # alphabetically, so resolve each student's row from the directory.
    ts = [e["name"] for e in student.entries(open(rdisk, "rb").read())
          if e["name"].upper().endswith(".TS")]

    def row_of(diskname):
        for i, nm in enumerate(ts):
            if nm.upper() == diskname.upper():
                return c["WHO_ROW0"] + 2 * i
        raise SystemExit("no roster row for %s" % diskname)

    rs_row = row_of("RS.TS")
    ns_row = row_of("NS.TS")

    mx = c["MENU_ITEM_COL"] * 8 + 4

    def click_rc(m, row, col):
        x = col * 8 + 4
        y = row * 8 + 4
        poke_mouse(m, lab, x, y, 0)
        poke_mouse(m, lab, x, y, 1)
        poke_mouse(m, lab, x, y, 0)

    def click(m, row):
        click_rc(m, row, c["MENU_ITEM_COL"])

    with Emulator(rdisk) as mon:
        ready = wait_ready(mon, lab)
        if ready is not True:
            check("tr_boot", False, str(ready))
            return

        def need(sid, name):
            got = wait_sid(mon, lab, sid, timeout=30)
            if got != sid:
                check("tr_wait_" + name, False,
                      "want %d got %d" % (sid, got))
            return got == sid

        def stu_nm():
            n = mon.peek(lab["name_len"])[0]
            if n < 1 or n > 16:
                n = 16
            return bytes(mon.peek(lab["stu_name"], n)).split(b"\x00")[0]

        # Log in as the teacher (abcd).
        tap(mon, lab, by_name["return"])
        click(mon, c["MENU_ITEM1_ROW"])
        if not need(c["SCR_PW"], "pw"):
            return
        type_chars(mon, lab, by_name, "abcd")
        tap(mon, lab, by_name["return"])
        if not need(c["SCR_THOME"], "thome"):
            return
        # Open the student roster, then RS (resolved from directory order).
        click(mon, c["WHO_ROW0"])
        if not need(c["SCR_TLIST"], "tlist"):
            return

        def open_rs():
            click(mon, rs_row)
            return need(c["SCR_REVIEW"], "open_rs")

        if not open_rs():
            return
        # rs_item: RS has passed a stop, so the review shows "Reset scores".
        got = peek_chars(mon, cell_addr(
            c, c["REV_ITEM_ROW0"] + 1, c["MENU_ITEM_COL"]), 12)
        count = mon.peek(lab["menu_count"])[0]
        check("rs_item", got == b"Reset scores" and count == 3,
              "%r count=%d name=%r" % (got, count, stu_nm()))
        # NS passed nothing: no reset item.
        tap(mon, lab, by_name["B"])
        if not need(c["SCR_TLIST"], "tlist"):
            return
        click(mon, ns_row)
        if not need(c["SCR_REVIEW"], "review"):
            return
        got = peek_chars(mon, cell_addr(
            c, c["REV_ITEM_ROW0"] + 1, c["MENU_ITEM_COL"]), 4)
        count = mon.peek(lab["menu_count"])[0]
        check("rs_item_ns", b"Reset" not in got and count == 2,
              "%r count=%d name=%r" % (got, count, stu_nm()))
        tap(mon, lab, by_name["B"])
        if not need(c["SCR_TLIST"], "tlist"):
            return
        if open_rs() is not True:
            return

        # rs_zone: Reset scores -> the zone list (both have passed stops).
        click_rc(mon, c["REV_ITEM_ROW0"] + 1, c["MENU_ITEM_COL"])
        if not need(c["SCR_RZONE"], "rzone"):
            return
        z1 = peek_chars(mon, cell_addr(
            c, c["WHO_ROW0"], c["MENU_ITEM_COL"]), 11)
        z2 = peek_chars(mon, cell_addr(
            c, c["WHO_ROW0"] + 2, c["MENU_ITEM_COL"]), 9)
        back = peek_chars(mon, cell_addr(
            c, c["WHO_ROW0"] + 4, c["MENU_ITEM_COL"]), 4)
        check("rs_zone", z1 == b"HOME MEADOW" and z2 == b"TOP RIDGE"
              and back == b"Back", "%r %r %r" % (z1, z2, back))

        # rs_stops: HOME MEADOW's stops in road order, then Back.
        click(mon, c["WHO_ROW0"])
        if not need(c["SCR_RSTOP"], "rstop"):
            return
        labels = [peek_chars(mon, cell_addr(
            c, c["WHO_ROW0"] + 2 * i, c["MENU_ITEM_COL"]), 9)
            .rstrip(b" \x00")
            for i in range(7)]
        back = peek_chars(mon, cell_addr(
            c, c["WHO_ROW0"] + 14, c["MENU_ITEM_COL"]), 4)
        check("rs_stops",
              labels == [b"LESSON 1", b"LESSON 2", b"LESSON 3", b"GAME",
                         b"LESSON 4", b"LESSON 5", b"TEST"]
              and back == b"Back", "%r back=%r" % (labels, back))

        # rs_no: LESSON 2 -> action -> clear -> confirm -> No -> back. No save.
        click(mon, c["WHO_ROW0"] + 2)
        if not need(c["SCR_RACT"], "ract"):
            return
        act = peek_chars(mon, cell_addr(
            c, c["RACT_ROW_CLEAR"], c["MENU_ITEM_COL"]), 12)
        rst = peek_chars(mon, cell_addr(
            c, c["RACT_ROW_RESET"], c["MENU_ITEM_COL"]), 15)
        check("rs_ract", act == b"Clear scores"
              and rst == b"Reset from here", "%r %r" % (act, rst))
        # rs_layout: the title is centred on row 2, the two hint lines on
        # 14 and 15, the last item is Back.
        lay_t = peek_chars(mon, cell_addr(
            c, c["MENU_TITLE_ROW"], c["RS_TITLE_COL"]), 12)
        lay_h = peek_chars(mon, cell_addr(
            c, c["RACT_HINT_ROW"], c["MENU_ITEM_COL"]), 33)
        lay_h2 = peek_chars(mon, cell_addr(
            c, c["RACT_HINT2_ROW"], c["MENU_ITEM_COL"]), 28)
        lay_b = peek_chars(mon, cell_addr(
            c, c["RACT_ROW_BACK"], c["MENU_ITEM_COL"]), 4)
        check("rs_layout",
              lay_t == b"RESET SCORES"
              and lay_h == b"CLEAR: STARS AND BEST SCORES ONLY"
              and lay_h2 == b"RESET: THIS AND ALL AFTER IT"
              and lay_b == b"Back",
              "%r %r %r %r" % (lay_t, lay_h, lay_h2, lay_b))
        click(mon, c["RACT_ROW_CLEAR"])
        if not need(c["SCR_RCONF"], "rconf"):
            return
        no = peek_chars(mon, cell_addr(c, c["RCONF_ROW_NO"], c["MENU_ITEM_COL"]), 11)
        yes = peek_chars(mon, cell_addr(c, c["RCONF_ROW_YES"], c["MENU_ITEM_COL"]), 10)
        check("rs_rconf", no == b"No, go back" and yes == b"Yes, clear",
              "%r %r" % (no, yes))
        # rs_conf_text: the clear confirm's title and body are exact.
        ct = peek_chars(mon, cell_addr(
            c, c["MENU_TITLE_ROW"], c["RCONF_CLEAR_T_COL"]), 13)
        cl1 = peek_chars(mon, cell_addr(
            c, c["RCONF_DESC1_ROW"], c["MENU_ITEM_COL"]), 33)
        cl2 = peek_chars(mon, cell_addr(
            c, c["RCONF_DESC2_ROW"], c["MENU_ITEM_COL"]), 16)
        check("rs_conf_text",
              ct == b"CLEAR SCORES?"
              and cl1 == b"Stars and best scores go to zero."
              and cl2 == b"It stays passed.",
              "%r %r %r" % (ct, cl1, cl2))
        click_rc(mon, c["RCONF_ROW_NO"], c["MENU_ITEM_COL"])
        if not need(c["SCR_RACT"], "ract"):
            return
        # RS.TS has only 3 of TOP RIDGE's stops passed, so the load-time
        # migration (needs all 7) leaves the open bits alone.
        rs_ok("rs_no_file")

        # rs_clear: clear -> confirm -> Yes -> the review says DONE, k=1 zeroed.
        click(mon, c["RACT_ROW_CLEAR"])
        if not need(c["SCR_RCONF"], "rconf"):
            return
        click_rc(mon, c["RCONF_ROW_YES"], c["MENU_ITEM_COL"])
        if not need(c["SCR_REVIEW"], "review"):
            return
        clear_at(1)
        done = peek_chars(mon, cell_addr(c, c["DISK_MSG_ROW"], c["DISK_MSG_COL"]), 4)
        check("rs_clear", done == b"DONE", "%r" % (done,))
        rs_ok("rs_clear_file")
        tap(mon, lab, by_name["B"])
        if not need(c["SCR_TLIST"], "tlist"):
            return

        # rs_keys: the same walk with the cursor keys and Return, clearing
        # TOP RIDGE's first stop (k=8).
        if open_rs() is not True:
            return
        tap(mon, lab, by_name["cud"])
        tap(mon, lab, by_name["return"])
        tap(mon, lab, by_name["cud"])
        tap(mon, lab, by_name["return"])
        tap(mon, lab, by_name["return"])
        tap(mon, lab, by_name["return"])
        tap(mon, lab, by_name["cud"])
        tap(mon, lab, by_name["return"])
        if not need(c["SCR_REVIEW"], "review"):
            return
        clear_at(8)
        done = peek_chars(mon, cell_addr(c, c["DISK_MSG_ROW"], c["DISK_MSG_COL"]), 4)
        check("rs_keys", done == b"DONE", "%r" % (done,))
        rs_ok("rs_keys_file")
        tap(mon, lab, by_name["B"])
        if not need(c["SCR_TLIST"], "tlist"):
            return

        # rs_from_z2: TOP RIDGE, 2nd stop, reset from here, Yes.
        if open_rs() is not True:
            return
        click_rc(mon, c["REV_ITEM_ROW0"] + 1, c["MENU_ITEM_COL"])
        if not need(c["SCR_RZONE"], "rzone"):
            return
        click(mon, c["WHO_ROW0"] + 2)
        if not need(c["SCR_RSTOP"], "rstop"):
            return
        click(mon, c["WHO_ROW0"] + 2)
        if not need(c["SCR_RACT"], "ract"):
            return
        click(mon, c["RACT_ROW_RESET"])
        if not need(c["SCR_RCONF"], "rconf"):
            return
        d1 = peek_chars(mon, cell_addr(
            c, c["RCONF_DESC1_ROW"], c["MENU_ITEM_COL"]), 32)
        check("rs_rconf_reset",
              d1 == b"This stop and every one after it", "%r" % (d1,))
        # rs_conf_text2: the reset confirm's title and body are exact.
        rt = peek_chars(mon, cell_addr(
            c, c["MENU_TITLE_ROW"], c["RCONF_RESET_T_COL"]), 16)
        rl2 = peek_chars(mon, cell_addr(
            c, c["RCONF_DESC2_ROW"], c["MENU_ITEM_COL"]), 21)
        check("rs_conf_text2",
              rt == b"RESET FROM HERE?" and rl2 == b"must be passed again.",
              "%r %r" % (rt, rl2))
        click_rc(mon, c["RCONF_ROW_YES"], c["MENU_ITEM_COL"])
        if not need(c["SCR_REVIEW"], "review"):
            return
        reset_from(1, 1)
        done = peek_chars(mon, cell_addr(c, c["DISK_MSG_ROW"], c["DISK_MSG_COL"]), 4)
        check("rs_from_z2", done == b"DONE", "%r" % (done,))
        rs_ok("rs_from_z2_file")
        tap(mon, lab, by_name["B"])
        if not need(c["SCR_TLIST"], "tlist"):
            return

        # rs_from_gate: HOME MEADOW, the test gate, reset from here, Yes.
        # Only HOME MEADOW has passed stops now, so it is the first zone item.
        if open_rs() is not True:
            return
        click_rc(mon, c["REV_ITEM_ROW0"] + 1, c["MENU_ITEM_COL"])
        if not need(c["SCR_RZONE"], "rzone"):
            return
        click(mon, c["WHO_ROW0"])
        if not need(c["SCR_RSTOP"], "rstop"):
            return
        click(mon, c["WHO_ROW0"] + 12)
        if not need(c["SCR_RACT"], "ract"):
            return
        click(mon, c["RACT_ROW_RESET"])
        if not need(c["SCR_RCONF"], "rconf"):
            return
        click_rc(mon, c["RCONF_ROW_YES"], c["MENU_ITEM_COL"])
        if not need(c["SCR_REVIEW"], "review"):
            return
        reset_from(0, 6)
        done = peek_chars(mon, cell_addr(c, c["DISK_MSG_ROW"], c["DISK_MSG_COL"]), 4)
        check("rs_from_gate", done == b"DONE", "%r" % (done,))
        rs_ok("rs_from_gate_file")

        # rs_others: the other student file is byte-identical to the start.
        after = disk_state()
        check("rs_others", after[0] == before[0]
              and after[1].get("NS.TS") == before[1].get("NS.TS"),
              "%r -> %r" % (before[0], after[0]))

        # rs_play_after: log out, log in as RS. The map opens on zone 1's
        # start; walking to the frontier test gate and pressing Return opens
        # the lesson directly (there is no gate screen for a frontier gate).
        z1m = gen_map.build(os.path.join(ROOT, "maps", "zone1.txt"))
        gate_i, _g = node_named(z1m, gen_map.GATE)
        start_i, _s = node_named(z1m, gen_map.START)
        tap(mon, lab, by_name["B"])
        tap(mon, lab, by_name["B"])
        if not need(c["SCR_THOME"], "thome"):
            return
        click(mon, c["WHO_ROW0"] + 6)       # Log out
        for _ in range(4):
            if mon.peek(lab["screen_id"])[0] == c["SCR_WHO"]:
                break
            tap(mon, lab, by_name["return"])
            wait_sid(mon, lab, c["SCR_WHO"], timeout=10)
        if mon.peek(lab["screen_id"])[0] != c["SCR_WHO"]:
            check("rs_play_login", False,
                  "id=%d" % mon.peek(lab["screen_id"])[0])
            return
        click(mon, rs_row)                  # RS
        if not need(c["SCR_MENU"], "rs_menu"):
            return
        tap(mon, lab, by_name["return"])
        sid = wait_sid(mon, lab, c["SCR_MAP"], timeout=30)
        zone = mon.peek(lab["prog_zone"])[0]
        node = mon.peek(lab["map_node"])[0]
        check("rs_play_map", sid == c["SCR_MAP"] and zone == 1
              and node == start_i,
              "id=%d zone=%d node=%d start=%d" % (sid, zone, node, start_i))
        here = walk_nodes(mon, lab, by_name, z1m, start_i, gate_i)
        enter = back = 0
        if here == gate_i:
            tap(mon, lab, by_name["return"])
            enter = wait_sid(mon, lab, c["SCR_LESSON"], timeout=10)
            check("rs_play_gate", enter == c["SCR_LESSON"],
                  "node=%s enter=%d" % (here, enter))
        else:
            check("rs_play_gate", False, "walked to %s want %d" % (here, gate_i))

    check("tr_done", True)


def check_teacher_room(disk, lab, c, by_name, check):
    """The TEACH module moved down to $A802 must not touch the map charset at
    $A000-$A7FF. Load the charset as a student (zone 1 map), quit to the title
    screen, then log in as the teacher: TEACH loads now while teach_loaded was
    0, and the charset bytes must still equal build/chr1.prg's body."""
    rdisk = os.path.join(ROOT, "build", "teach-room.d64")
    shutil.copyfile(disk, rdisk)
    z1 = gen_map.build(os.path.join(ROOT, "maps", "zone1.txt"))
    start_i, start_node = node_named(z1, gen_map.START)
    mx = c["MENU_ITEM_COL"] * 8 + 4

    def click(m, row):
        y = row * 8 + 4
        poke_mouse(m, lab, mx, y, 0)
        poke_mouse(m, lab, mx, y, 1)
        poke_mouse(m, lab, mx, y, 0)

    with Emulator(rdisk) as mon:
        ready = wait_ready(mon, lab)
        if ready is not True:
            check("troom_boot", False, str(ready))
            return
        # Student first: title -> role -> who -> menu -> map loads the zone 1
        # charset at $A000. Four returns walk the whole chain.
        for _ in range(4):
            tap(mon, lab, by_name["return"])
        settled = wait_settled_map(
            mon, lab, c, 1, z1["name"], start_i, start_node)
        check("troom_student_map",
              settled and mon.peek(lab["screen_id"])[0] == c["SCR_MAP"]
              and mon.peek(lab["prog_zone"])[0] == 1
              and mon.peek(lab["teach_loaded"])[0] == 0,
              "settled=%s id=%d zone=%d loaded=%d" % (
                  settled, mon.peek(lab["screen_id"])[0],
                  mon.peek(lab["prog_zone"])[0],
                  mon.peek(lab["teach_loaded"])[0]))
        if not settled:
            return
        # Quit to the title screen; the charset stays resident at $A000.
        tap(mon, lab, by_name["Q"])
        check("troom_quit",
              wait_sid(mon, lab, c["SCR_TITLE"], timeout=30) == c["SCR_TITLE"],
              "id=%d" % mon.peek(lab["screen_id"])[0])
        # Teacher login: TEACH loads here, after the charset is in place.
        tap(mon, lab, by_name["return"])
        click(mon, c["MENU_ITEM1_ROW"])
        wait_sid(mon, lab, c["SCR_PW"], timeout=30)
        type_chars(mon, lab, by_name, "abcd")
        tap(mon, lab, by_name["return"])
        sid = wait_sid(mon, lab, c["SCR_THOME"], timeout=30)
        chr1_prg = open(
            os.path.join(ROOT, "build", "chr1.prg"), "rb").read()[2:]
        charset = bytes(mon.peek(c["MAP_FONT"], 2048))
        check("teach_room",
              sid == c["SCR_THOME"]
              and mon.peek(lab["teach_loaded"])[0] == 1
              and len(chr1_prg) == 2048
              and charset == chr1_prg,
              "id=%d loaded=%d charset n=%d match=%s" % (
                  sid, mon.peek(lab["teach_loaded"])[0], len(chr1_prg),
                  charset == chr1_prg))


def check_roster_paging(disk, lab, c, by_name, check):
    """Who's typing is paged: STU_SLOTS names, a More/First row, then New
    student. Eight students force two pages. name_on_disk refuses a name
    that only exists on another page, a fresh name is created on the
    disk, and a load from the last page lands in the menu."""
    rdisk = os.path.join(ROOT, "build", "roster-paging.d64")
    shutil.copyfile(disk, rdisk)
    # c1541 -delete matches a lowercased name; the game stores ASCII
    # uppercase, so lower it here. Clear students and scratch alike.
    for ent in student.entries(open(rdisk, "rb").read()):
        top = ent["name"].upper()
        if top.endswith(".TS") or top.endswith(".TN"):
            subprocess.run(["c1541", rdisk, "-delete", ent["name"].lower()],
                           stdout=subprocess.DEVNULL,
                           stderr=subprocess.DEVNULL)
    for i in range(1, 9):
        blob = os.path.join(ROOT, "build", "pg-r%d.bin" % i)
        with open(blob, "wb") as fh:
            fh.write(student.encode({"zone": 2 if i == 8 else 1}))
        subprocess.run(["c1541", rdisk, "-write", blob, "s%d.ts,s" % i],
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    image = open(rdisk, "rb").read()
    names = [e["name"][:-3].encode() for e in student.entries(image)
             if e["name"].endswith(".TS")]
    check("pg_disk", sorted(names) == [b"S%d" % i for i in range(1, 9)],
          "%r" % names)
    if len(names) != 8:
        return
    slots = c["STU_SLOTS"]
    p1, p2 = names[:slots], names[slots:]
    load_zone = 2

    def row_of(index):
        return c["WHO_ROW0"] + 2 * index

    def click(m, index):
        x = c["MENU_ITEM_COL"] * 8 + 4
        y = row_of(index) * 8 + 4
        poke_mouse(m, lab, x, y, 0)
        poke_mouse(m, lab, x, y, 1)
        poke_mouse(m, lab, x, y, 0)

    def shown(m, first, count):
        out = []
        for i in range(count):
            out.append(peek_chars(
                m, cell_addr(c, row_of(first + i), c["MENU_ITEM_COL"]),
                12).rstrip(b" \x00"))
        return out

    def marker(m, index, want):
        return peek_chars(
            m, cell_addr(c, row_of(index), c["MENU_ITEM_COL"]), len(want))

    def wait_name(m, index, want, timeout=20):
        deadline = time.time() + timeout
        got = b""
        while time.time() < deadline:
            got = peek_chars(
                m, cell_addr(c, row_of(index), c["MENU_ITEM_COL"]), len(want))
            if got == want:
                wait_frames(m, lab, 2)
                return got
            time.sleep(0.02)
        return got

    with Emulator(rdisk) as mon:
        ready = wait_ready(mon, lab)
        if ready is not True:
            check("pg_boot", False, str(ready))
            return
        tap(mon, lab, by_name["return"])
        tap(mon, lab, by_name["return"])
        wait_name(mon, 0, p1[0])
        if mon.peek(lab["screen_id"])[0] != c["SCR_WHO"]:
            check("pg_who", False, "id=%d" % mon.peek(lab["screen_id"])[0])
            return
        check("pg_who", True)

        got = shown(mon, 0, slots)
        more = marker(mon, slots, b"More...")
        check("pg_page1",
              got == p1 and more == b"More...",
              "%r %r" % (got, more))

        click(mon, slots)
        wait_name(mon, 0, p2[0])
        got = shown(mon, 0, len(p2))
        first = marker(mon, len(p2), b"First page")
        check("pg_more",
              got == p2 and first == b"First page",
              "%r %r" % (got, first))

        click(mon, len(p2))
        wait_name(mon, 0, p1[0])
        got = shown(mon, 0, slots)
        more = marker(mon, slots, b"More...")
        check("pg_first",
              got == p1 and more == b"More...",
              "%r %r" % (got, more))

        click(mon, slots)
        wait_name(mon, 0, p2[0])
        click(mon, len(p2) - 1)
        sid = wait_sid(mon, lab, c["SCR_MENU"], timeout=30)
        check("pg_load",
              sid == c["SCR_MENU"] and mon.peek(lab["stu_on"])[0] == 1
              and mon.peek(lab["prog_zone"])[0] == load_zone,
              "id=%d on=%d zone=%d" % (
                  sid, mon.peek(lab["stu_on"])[0],
                  mon.peek(lab["prog_zone"])[0]))

        tap(mon, lab, by_name["B"])
        wait_name(mon, 0, p1[0])
        click(mon, slots + 1)
        wait_sid(mon, lab, c["SCR_NAME"], timeout=20)
        for letter in ("S", "7"):
            tap(mon, lab, by_name[letter])
        tap(mon, lab, by_name["return"])
        taken = peek_chars(mon, cell_addr(
            c, c["DISK_MSG_ROW"], c["DISK_MSG_COL"]), c["MSG_TAKEN_LEN"])
        check("pg_dup",
              mon.peek(lab["screen_id"])[0] == c["SCR_NAME"]
              and taken == b"THAT NAME IS TAKEN",
              "id=%d %r" % (mon.peek(lab["screen_id"])[0], taken))
        tap(mon, lab, by_name["B"], shift=1)
        wait_name(mon, 0, p1[0])

        click(mon, slots + 1)
        wait_sid(mon, lab, c["SCR_NAME"], timeout=20)
        for letter in ("B", "O", "B"):
            tap(mon, lab, by_name[letter])
        tap(mon, lab, by_name["return"])
        sid = wait_sid(mon, lab, c["SCR_MENU"], timeout=30)
        check("pg_new",
              sid == c["SCR_MENU"] and mon.peek(lab["stu_on"])[0] == 1,
              "id=%d on=%d" % (sid, mon.peek(lab["stu_on"])[0]))
    listing = c1541_dir(rdisk).lower()
    check("pg_new_file", "bob.ts" in listing, listing[-300:])

    # ---- the teacher's own list pages the same way ----
    # A fresh copy: the same eight students plus the teacher password, so
    # the teacher's list gets a More/First row and keeps Log out last.
    tdisk = os.path.join(ROOT, "build", "roster-paging-teacher.d64")
    shutil.copyfile(disk, tdisk)
    for ent in student.entries(open(tdisk, "rb").read()):
        top = ent["name"].upper()
        if (top.endswith(".TS") or top.endswith(".TN")
                or top.endswith(".PW")):
            subprocess.run(["c1541", tdisk, "-delete", ent["name"].lower()],
                           stdout=subprocess.DEVNULL,
                           stderr=subprocess.DEVNULL)
    for i in range(1, 9):
        blob = os.path.join(ROOT, "build", "pg-t%d.bin" % i)
        with open(blob, "wb") as fh:
            fh.write(student.encode({"zone": 2 if i == 8 else 1}))
        subprocess.run(["c1541", tdisk, "-write", blob, "s%d.ts,s" % i],
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    pwblob = os.path.join(ROOT, "build", "pg-teacher.pw")
    with open(pwblob, "wb") as fh:
        fh.write(teacher_pw.encode("abcd"))
    subprocess.run(["c1541", tdisk, "-write", pwblob, "teacher.pw,s"],
                   stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    td_names = [e["name"][:-3].encode() for e in student.entries(
        open(tdisk, "rb").read()) if e["name"].endswith(".TS")]
    check("tpage_disk",
          sorted(td_names) == [b"S%d" % i for i in range(1, 9)],
          "%r" % td_names)
    if len(td_names) != 8:
        return
    t1, t2 = td_names[:slots], td_names[slots:]

    def rclick(m, row):
        x = c["MENU_ITEM_COL"] * 8 + 4
        y = row * 8 + 4
        poke_mouse(m, lab, x, y, 0)
        poke_mouse(m, lab, x, y, 1)
        poke_mouse(m, lab, x, y, 0)

    with Emulator(tdisk) as mon:
        ready = wait_ready(mon, lab)
        if ready is not True:
            check("tpage_boot", False, str(ready))
            return
        tap(mon, lab, by_name["return"])
        rclick(mon, c["MENU_ITEM1_ROW"])
        sid = wait_sid(mon, lab, c["SCR_PW"], timeout=30)
        type_chars(mon, lab, by_name, "abcd")
        tap(mon, lab, by_name["return"])
        wait_sid(mon, lab, c["SCR_THOME"], timeout=30)
        rclick(mon, c["WHO_ROW0"])
        sid = wait_sid(mon, lab, c["SCR_TLIST"], timeout=30)
        wait_name(mon, 0, t1[0])

        # Page 1: five names, More..., then Back last.
        got = shown(mon, 0, slots)
        more = marker(mon, slots, b"More...")
        back = peek_chars(mon, cell_addr(
            c, row_of(slots + 1), c["MENU_ITEM_COL"]),
            c["PW_BACK_LEN"]).rstrip(b" \x00")
        check("tpage_names",
              sid == c["SCR_TLIST"] and got == t1
              and more == b"More..." and back == b"Back",
              "id=%d %r %r %r" % (sid, got, more, back))

        # More... flips to the second page, First page in its place.
        click(mon, slots)
        wait_name(mon, 0, t2[0])
        got = shown(mon, 0, len(t2))
        first = marker(mon, len(t2), b"First page")
        check("tpage_more_click",
              got == t2 and first == b"First page",
              "%r %r" % (got, first))

        # A second-page name loads: the review names that student.
        click(mon, 0)
        sid = wait_sid(mon, lab, c["SCR_REVIEW"], timeout=30)
        head = peek_chars(mon, cell_addr(c, c["REV_TITLE_ROW"], 0), 12)
        check("tpage_review",
              sid == c["SCR_REVIEW"] and head[:11] == b" SCORES  " + t2[0],
              "id=%d %r" % (sid, head))

        # Back resets to page 1; Back is still last and returns home.
        tap(mon, lab, by_name["B"], shift=1)
        wait_name(mon, 0, t1[0])
        on_tlist = mon.peek(lab["screen_id"])[0] == c["SCR_TLIST"]
        back = peek_chars(mon, cell_addr(
            c, row_of(slots + 1), c["MENU_ITEM_COL"]),
            c["PW_BACK_LEN"]).rstrip(b" \x00")
        click(mon, slots + 1)
        sid = wait_sid(mon, lab, c["SCR_THOME"], timeout=15)
        check("tpage_back",
              on_tlist and back == b"Back" and sid == c["SCR_THOME"],
               "tlist=%d %r id=%d" % (on_tlist, back, sid))
        click(mon, 3)
        sid = wait_sid(mon, lab, c["SCR_ROLE"], timeout=15)
        check("tpage_logout",
              sid == c["SCR_ROLE"] and mon.peek(lab["stu_on"])[0] == 0,
              "id=%d on=%d" % (sid, mon.peek(lab["stu_on"])[0]))


def check_back_items(disk, lab, c, by_name, check):
    """The Back item lands where SHIFT+B goes: role to the title, who to
    role, the main menu to who. Clicked, not keyed. A pristine image keeps
    the who list empty so the Back row is where an empty list puts it."""
    bdisk = os.path.join(ROOT, "build", "back-items.d64")
    shutil.copyfile(os.path.join(ROOT, "build", "typingsaga.d64"), bdisk)
    mx = c["MENU_ITEM_COL"] * 8 + 4

    def click_row(m, row):
        y = row * 8 + 4
        poke_mouse(m, lab, mx, y, 0)
        poke_mouse(m, lab, mx, y, 1)
        poke_mouse(m, lab, mx, y, 0)

    with Emulator(bdisk) as mon:
        ready = wait_ready(mon, lab)
        if ready is not True:
            check("back_items", False, str(ready))
            return
        tap(mon, lab, by_name["return"])
        sid = wait_sid(mon, lab, c["SCR_ROLE"], timeout=20)
        click_row(mon, c["MENU_ITEM2_ROW"])
        role_ok = wait_sid(mon, lab, c["SCR_TITLE"], timeout=15) == c["SCR_TITLE"]
        tap(mon, lab, by_name["return"])
        wait_sid(mon, lab, c["SCR_ROLE"], timeout=20)
        click_row(mon, c["MENU_ITEM0_ROW"])
        wait_sid(mon, lab, c["SCR_WHO"], timeout=20)
        click_row(mon, c["WHO_ROW0"] + 2)
        who_ok = wait_sid(mon, lab, c["SCR_ROLE"], timeout=15) == c["SCR_ROLE"]
        click_row(mon, c["MENU_ITEM0_ROW"])
        wait_sid(mon, lab, c["SCR_WHO"], timeout=20)
        click_row(mon, c["WHO_ROW0"])
        wait_sid(mon, lab, c["SCR_NAME"], timeout=20)
        for letter in ("Z", "Z"):
            tap(mon, lab, by_name[letter])
        tap(mon, lab, by_name["return"])
        wait_sid(mon, lab, c["SCR_MENU"], timeout=30)
        click_row(mon, c["MENU_ITEM3_ROW"])
        menu_ok = wait_sid(mon, lab, c["SCR_WHO"], timeout=15) == c["SCR_WHO"]
        check("back_items",
              sid == c["SCR_ROLE"] and role_ok and who_ok and menu_ok,
              "role=%d role_ok=%d who_ok=%d menu_ok=%d" % (
                  sid, role_ok, who_ok, menu_ok))


def check_static(check, built):
    """Zone-3 checks that need no emulator: drill text, word lists, and
    the packed zone files."""
    check("z3_pairs",
          gen_lessons.PAIRS[3] == ("vm", "c,", "x.", "z/")
          and gen_lessons.C64_PINKY[3] == "z/"
          and gen_lessons.GATE_PINKY[3] == "z",
          "pairs=%r pinky=%r gate=%r" % (
              gen_lessons.PAIRS[3], gen_lessons.C64_PINKY[3],
              gen_lessons.GATE_PINKY[3]))

    # Every character of every zone-3 lesson must be typeable on both
    # layouts, and the drills and the words are shared: the same keys
    # mean the same plain characters, so the text cannot differ.
    tables = keys.matrix_tables(built["keys"], built["c"])
    plain = {"pc": set(tables["pc_plain"]), "c64": set(tables["c64_plain"])}
    typeable = True
    shared = True
    letters = gen_lessons.letters_for(3)
    word_letters = True
    for ident, _flags, pc, c64 in gen_lessons.lesson_strings(3):
        for layout, text in (("pc", pc), ("c64", c64)):
            if any(ord(ch) not in plain[layout] for ch in text):
                typeable = False
        if ident in (1, 2, 3, 4) and pc != c64:
            shared = False
        if ident == 5 and any(
                ch.isalpha() and ch not in letters for ch in pc):
            word_letters = False
    check("z3_chars", typeable, "a lesson key is untypeable")
    check("z3_drills_shared", shared, "zone-3 drill text differs by layout")
    check("z3_words_letters", word_letters,
          "lesson 5 uses a letter zone 3 has not taught")

    # The meteor blob: 8 to CAP words, 4 to 7 characters, every letter
    # taught so far, and the zone file carries exactly this blob.
    blob = gen_words.z3_blob()
    count = blob[0]
    at = 1
    words = []
    for _ in range(count):
        ln = blob[at]
        words.append(blob[at + 1:at + 1 + ln].decode("ascii"))
        at += 1 + ln
    check("z3_met_words",
          8 <= count <= gen_words.CAP and at == len(blob)
          and all(4 <= len(w) <= 7 for w in words)
          and all(set(w) <= gen_words.Z3 for w in words),
          "n=%d" % count)
    z3bin = open(os.path.join(ROOT, "src", "gen", "zone3.bin"), "rb").read()
    off = z3bin[12] + 256 * z3bin[13]
    check("z3_met_blob",
          off > 0 and z3bin[off:] == blob,
          "off=%d same=%s" % (off, z3bin[off:] == blob))
    z1bin = open(os.path.join(ROOT, "src", "gen", "zone1.bin"), "rb").read()
    z2bin = open(os.path.join(ROOT, "src", "gen", "zone2.bin"), "rb").read()
    check("z12_met",
          z1bin[12] == 0 and z1bin[13] == 0
          and z2bin[12] == 0 and z2bin[13] == 0,
          "z1=%02x%02x z2=%02x%02x" % (
              z1bin[12], z1bin[13], z2bin[12], z2bin[13]))


def main():
    disk, lbl_path = sys.argv[1], sys.argv[2]
    lab = labels(lbl_path)
    for name in ("ready", "layout_mode", "frames", "dbg_row", "dbg_col",
                 "dbg_shift", "screen_id", "menu_sel", "dbg_mouse",
                 "mouse_x", "mouse_y", "map_node", "prog_zone",
                 "prog_open", "prog_passed", "dbg_pass", "dbg_stars",
                 "sess_gross", "sess_net", "sess_acc", "sess_stars",
                 "les_errors", "dbg_time", "dbg_secs", "name_len",
                 "sess_n", "sess_log", "sess_prior", "sess_keys",
                 "sessions", "pc_plain", "stu_name",
                 "les_on", "les_typed", "tod_on", "flop_hold", "flop_seen",
                 "teach_loaded", "stu_on", "pw_len", "pw_mode",
                 "music_on", "music_step"):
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
    try:
        teacher_pw._self_check()
        check("teacher_pw_py", True)
    except SystemExit as exc:
        check("teacher_pw_py", False, str(exc))
        return 1
    check_static(check, built)
    if fails:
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
        # Sprite 4 is the black outline, one pixel up and left of the
        # white pointer, hires, and it does not take the rabbit's colours.
        ox = mon.peek(0xD008)[0]
        oy = mon.peek(0xD009)[0]
        check("mouse_outline",
              ox == 123 and oy == 129
              and (mon.peek(0xD010)[0] & 0x10) == 0
              and (mon.peek(0xD015)[0] & 0x11) == 0x11
              and (mon.peek(0xD01C)[0] & 0x10) == 0
              and vic_color(mon, 0xD027) == c["COL_POINTER"]
              and vic_color(mon, 0xD02B) == c["COL_POINTER_LINE"]
              and mon.peek(c["SCREEN"] + 0x03FC)[0] == c["PTR_LINE_SLOT"],
              "outline %d,%d d015=%02x d01c=%02x col %d %d slot=%d" % (
                  ox, oy, mon.peek(0xD015)[0], mon.peek(0xD01C)[0],
                  vic_color(mon, 0xD027), vic_color(mon, 0xD02B),
                  mon.peek(c["SCREEN"] + 0x03FC)[0]))

        mon.poke_many([
            (lab["flop_hold"], 1),
            (lab["flop_seen"], 0),
        ])
        tap(mon, lab, by_name["return"])
        role_title = peek_chars(mon, cell_addr(
            c, c["MENU_TITLE_ROW"], c["ROLE_TITLE_COL"]),
            c["ROLE_TITLE_LEN"])
        stud = peek_chars(mon, cell_addr(
            c, c["MENU_ITEM0_ROW"], c["MENU_ITEM_COL"]), c["ROLE_STUDENT_LEN"])
        teach = peek_chars(mon, cell_addr(
            c, c["MENU_ITEM1_ROW"], c["MENU_ITEM_COL"]), c["ROLE_TEACHER_LEN"])
        check("role_screen",
              mon.peek(lab["screen_id"])[0] == c["SCR_ROLE"]
              and mon.peek(lab["menu_sel"])[0] == 0
              and role_title == b"WHO ARE YOU?"
              and stud == b"Student" and teach == b"Teacher",
              "id=%d sel=%d %r %r %r" % (
                  mon.peek(lab["screen_id"])[0],
                  mon.peek(lab["menu_sel"])[0], role_title, stud, teach))
        check("shot_role", shot(mon, os.path.join(shots, "11_role.png")))

        # The mouse drives the role menu: a hover moves the highlight,
        # a click on it picks.
        mx = c["MENU_ITEM_COL"] * 8 + 4
        ty = c["MENU_ITEM1_ROW"] * 8 + 4
        sy = c["MENU_ITEM0_ROW"] * 8 + 4
        poke_mouse(mon, lab, mx, ty, 0)
        check("role_hover", mon.peek(lab["menu_sel"])[0] == 1,
              "sel=%d" % mon.peek(lab["menu_sel"])[0])
        teach_body = open(
            os.path.join(ROOT, "build", "teach.prg"), "rb").read()[2:]
        poke_mouse(mon, lab, mx, ty, 1)
        poke_mouse(mon, lab, mx, ty, 0)
        tid = wait_sid(mon, lab, c["SCR_PW"], timeout=30)
        tcode = bytes(mon.peek(c["TEACH_BASE"], len(teach_body)))
        title = peek_chars(mon, cell_addr(
            c, c["MENU_TITLE_ROW"], c["PW_SET_COL"]),
            c["PW_SET_LEN"])
        check("teach_module",
              tid == c["SCR_PW"]
              and mon.peek(lab["teach_loaded"])[0] == 1
              and tcode == teach_body
              and title == b"SET TEACHER PASSWORD",
              "id=%d loaded=%d n=%d %r" % (
                  tid, mon.peek(lab["teach_loaded"])[0],
                  len(teach_body), title))
        check("teach_floppy", mon.peek(lab["flop_seen"])[0] == 1,
              "seen=%d" % mon.peek(lab["flop_seen"])[0])
        tap(mon, lab, by_name["B"], shift=1)
        check("teach_back_role",
              mon.peek(lab["screen_id"])[0] == c["SCR_ROLE"]
              and mon.peek(lab["stu_on"])[0] == 0,
              "id=%d on=%d" % (
                   mon.peek(lab["screen_id"])[0],
                   mon.peek(lab["stu_on"])[0]))
        # Teacher picks a password. First run sets one: the entry is
        # masked, two matching entries write the file, Back leaves.
        bky = c["PW_BACK_ROW"] * 8 + 4
        oky = c["PW_OK_ROW"] * 8 + 4
        poke_mouse(mon, lab, mx, ty, 0)
        poke_mouse(mon, lab, mx, ty, 1)
        poke_mouse(mon, lab, mx, ty, 0)
        sid = wait_sid(mon, lab, c["SCR_PW"], timeout=30)
        ptitle = peek_chars(mon, cell_addr(
            c, c["MENU_TITLE_ROW"], c["PW_SET_COL"]), c["PW_SET_LEN"])
        check("pw_set_screen",
              sid == c["SCR_PW"]
              and mon.peek(lab["pw_mode"])[0] == c["PW_MODE_SET1"]
              and ptitle == b"SET TEACHER PASSWORD",
              "id=%d mode=%d %r" % (
                  sid, mon.peek(lab["pw_mode"])[0], ptitle))
        type_chars(mon, lab, by_name, "abc")
        masked = peek_chars(mon, cell_addr(
            c, c["PW_ROW"], c["PW_COL"]), 3)
        check("pw_masked", masked == b"***", "%r" % masked)
        tap(mon, lab, by_name["return"])
        short = peek_chars(mon, cell_addr(
            c, c["DISK_MSG_ROW"], c["DISK_MSG_COL"]), c["PW_SHORT_LEN"])
        check("pw_short",
              mon.peek(lab["screen_id"])[0] == c["SCR_PW"]
              and short == b"AT LEAST 4 LETTERS",
              "id=%d %r" % (mon.peek(lab["screen_id"])[0], short))
        tap(mon, lab, by_name["D"])
        tap(mon, lab, by_name["return"])
        again = peek_chars(mon, cell_addr(
            c, c["MENU_TITLE_ROW"], c["PW_AGAIN_COL"]), c["PW_AGAIN_LEN"])
        check("pw_set_again",
              mon.peek(lab["screen_id"])[0] == c["SCR_PW"]
              and mon.peek(lab["pw_mode"])[0] == c["PW_MODE_SET2"]
              and again == b"TYPE IT AGAIN",
              "id=%d mode=%d %r" % (
                  mon.peek(lab["screen_id"])[0],
                  mon.peek(lab["pw_mode"])[0], again))
        type_chars(mon, lab, by_name, "wxyz")
        tap(mon, lab, by_name["return"])
        nomatch = peek_chars(mon, cell_addr(
            c, c["DISK_MSG_ROW"], c["DISK_MSG_COL"]), c["PW_NOMATCH_LEN"])
        check("pw_mismatch",
              mon.peek(lab["screen_id"])[0] == c["SCR_PW"]
              and mon.peek(lab["pw_mode"])[0] == c["PW_MODE_SET1"]
              and nomatch == b"DID NOT MATCH",
              "id=%d mode=%d %r" % (
                  mon.peek(lab["screen_id"])[0],
                  mon.peek(lab["pw_mode"])[0], nomatch))
        type_chars(mon, lab, by_name, "abcd")
        tap(mon, lab, by_name["return"])
        type_chars(mon, lab, by_name, "abcd")
        tap(mon, lab, by_name["return"])
        tid = wait_sid(mon, lab, c["SCR_THOME"], timeout=30)
        pw_blob = student.read_named(disk, "TEACHER.PW")
        check("pw_set_ok",
              tid == c["SCR_THOME"] and teacher_pw.check(pw_blob, "abcd"),
              "id=%d n=%d" % (tid, len(pw_blob)))
        tap(mon, lab, by_name["B"], shift=1)
        poke_mouse(mon, lab, mx, ty, 0)
        poke_mouse(mon, lab, mx, ty, 1)
        poke_mouse(mon, lab, mx, ty, 0)
        esid = wait_sid(mon, lab, c["SCR_PW"], timeout=30)
        check("pw_enter_screen",
              esid == c["SCR_PW"]
              and mon.peek(lab["pw_mode"])[0] == c["PW_MODE_ENTER"],
              "id=%d mode=%d" % (esid, mon.peek(lab["pw_mode"])[0]))
        poke_mouse(mon, lab, mx, bky, 0)
        poke_mouse(mon, lab, mx, bky, 1)
        poke_mouse(mon, lab, mx, bky, 0)
        check("pw_click_back",
              mon.peek(lab["screen_id"])[0] == c["SCR_ROLE"],
              "id=%d" % mon.peek(lab["screen_id"])[0])
        poke_mouse(mon, lab, mx, ty, 0)
        poke_mouse(mon, lab, mx, ty, 1)
        poke_mouse(mon, lab, mx, ty, 0)
        wait_sid(mon, lab, c["SCR_PW"], timeout=30)
        type_chars(mon, lab, by_name, "wxyz")
        tap(mon, lab, by_name["return"])
        wrong = peek_chars(mon, cell_addr(
            c, c["DISK_MSG_ROW"], c["DISK_MSG_COL"]), c["PW_WRONG_LEN"])
        check("pw_wrong",
              mon.peek(lab["screen_id"])[0] == c["SCR_PW"]
              and wrong == b"WRONG PASSWORD",
              "id=%d %r" % (mon.peek(lab["screen_id"])[0], wrong))
        type_chars(mon, lab, by_name, "abcd")
        tap(mon, lab, by_name["return"])
        check("pw_right",
              wait_sid(mon, lab, c["SCR_THOME"], timeout=30)
              == c["SCR_THOME"],
              "id=%d" % mon.peek(lab["screen_id"])[0])
        tap(mon, lab, by_name["B"], shift=1)
        poke_mouse(mon, lab, mx, ty, 0)
        poke_mouse(mon, lab, mx, ty, 1)
        poke_mouse(mon, lab, mx, ty, 0)
        wait_sid(mon, lab, c["SCR_PW"], timeout=30)
        type_chars(mon, lab, by_name, "abcd")
        poke_mouse(mon, lab, mx, oky, 0)
        poke_mouse(mon, lab, mx, oky, 1)
        poke_mouse(mon, lab, mx, oky, 0)
        check("pw_click_ok",
              wait_sid(mon, lab, c["SCR_THOME"], timeout=30)
              == c["SCR_THOME"],
              "id=%d" % mon.peek(lab["screen_id"])[0])
        tap(mon, lab, by_name["B"], shift=1)
        poke_mouse(mon, lab, mx, ty, 0)
        poke_mouse(mon, lab, mx, ty, 1)
        poke_mouse(mon, lab, mx, ty, 0)
        wait_sid(mon, lab, c["SCR_PW"], timeout=30)
        tap(mon, lab, by_name["B"])
        pbc = peek_chars(mon, cell_addr(c, c["PW_ROW"], c["PW_COL"]), 1)
        check("pw_plain_b",
              mon.peek(lab["screen_id"])[0] == c["SCR_PW"]
              and pbc == b"*"
              and mon.peek(lab["pw_len"])[0] == 1,
              "id=%d %r len=%d" % (
                  mon.peek(lab["screen_id"])[0], pbc,
                  mon.peek(lab["pw_len"])[0]))
        tap(mon, lab, by_name["B"], shift=1)
        poke_mouse(mon, lab, mx, ty, 0)
        poke_mouse(mon, lab, mx, ty, 1)
        poke_mouse(mon, lab, mx, ty, 0)
        wait_sid(mon, lab, c["SCR_PW"], timeout=30)
        poke_mouse(mon, lab, 160, 100, 2)
        poke_mouse(mon, lab, 160, 100, 0)
        check("pw_right_button",
              mon.peek(lab["screen_id"])[0] == c["SCR_ROLE"],
              "id=%d" % mon.peek(lab["screen_id"])[0])
        reset_disk = os.path.join(ROOT, "build", "pw-reset.d64")
        shutil.copyfile(disk, reset_disk)
        subprocess.run(
            ["c1541", reset_disk, "-delete", "teacher.pw"], check=True)
        global PORT
        saved_port = PORT
        PORT = saved_port + 1
        try:
            with Emulator(reset_disk, printer=True) as rmon:
                check("pw_reset_boot", wait_ready(rmon, lab) is True)
                tap(rmon, lab, by_name["return"])
                poke_mouse(rmon, lab, mx, ty, 0)
                poke_mouse(rmon, lab, mx, ty, 1)
                poke_mouse(rmon, lab, mx, ty, 0)
                rsid = wait_sid(rmon, lab, c["SCR_PW"], timeout=30)
                rtitle = peek_chars(rmon, cell_addr(
                    c, c["MENU_TITLE_ROW"], c["PW_SET_COL"]),
                    c["PW_SET_LEN"])
                check("pw_reset",
                      rsid == c["SCR_PW"]
                      and rmon.peek(lab["pw_mode"])[0] == c["PW_MODE_SET1"]
                      and rtitle == b"SET TEACHER PASSWORD",
                      "id=%d mode=%d %r" % (
                          rsid, rmon.peek(lab["pw_mode"])[0], rtitle))
        finally:
            PORT = saved_port
        # Student is item 0. The click lands on the roster.
        poke_mouse(mon, lab, mx, sy, 0)
        poke_mouse(mon, lab, mx, sy, 1)
        poke_mouse(mon, lab, mx, sy, 0)
        check("role_mouse",
              mon.peek(lab["screen_id"])[0] == c["SCR_WHO"],
              "id=%d" % mon.peek(lab["screen_id"])[0])

        # Back steps down: who to role, role to the title.
        tap(mon, lab, by_name["B"], shift=1)
        check("who_back_role",
              mon.peek(lab["screen_id"])[0] == c["SCR_ROLE"],
              "id=%d" % mon.peek(lab["screen_id"])[0])
        tap(mon, lab, by_name["B"], shift=1)
        check("role_back_title",
              mon.peek(lab["screen_id"])[0] == c["SCR_TITLE"]
              and (mon.peek(0xD018)[0] & 0xFE) == c["D018_VALUE"]
              and vic_color(mon, 0xD021) == c["BG"],
              "id=%d d018=%02x bg=%d" % (
                  mon.peek(lab["screen_id"])[0], mon.peek(0xD018)[0],
                  vic_color(mon, 0xD021)))
        tap(mon, lab, by_name["return"])
        tap(mon, lab, by_name["return"])
        who = peek_chars(mon, cell_addr(
            c, c["MENU_TITLE_ROW"], c["WHO_TITLE_COL"]), c["WHO_TITLE_LEN"])
        newbie = peek_chars(mon, cell_addr(
            c, c["WHO_ROW0"], c["MENU_ITEM_COL"]), c["NEW_LEN"])
        check("who_empty",
              mon.peek(lab["screen_id"])[0] == c["SCR_WHO"]
              and who == b"WHO'S TYPING?" and newbie == b"New student"
              and mon.peek(lab["menu_sel"])[0] == 0,
              "id=%d %r %r" % (mon.peek(lab["screen_id"])[0], who, newbie))
        check("shot_who", shot(mon, os.path.join(shots, "09_who.png")))
        bhint = peek_chars(mon, cell_addr(
            c, c["BACK_HINT_ROW"], c["B_HINT_COL"]), c["B_HINT_LEN"])
        check("who_b_hint", bhint == b"SHIFT+B = BACK", repr(bhint))
        check("disk_icon_on",
              flop_at_corner(mon, c) and mon.peek(lab["flop_seen"])[0] == 1,
              "d015=%02x d010=%02x x=%d y=%d ptr=%d seen=%d" % (
                  mon.peek(0xD015)[0], mon.peek(0xD010)[0],
                  mon.peek(0xD004)[0], mon.peek(0xD005)[0],
                  mon.peek(c["SCREEN"] + 0x03FA)[0],
                  mon.peek(lab["flop_seen"])[0]))
        mon.poke_many([(lab["flop_hold"], 0)])

        tap(mon, lab, by_name["return"])
        hint = peek_chars(mon, cell_addr(
            c, c["NAME_HINT_ROW"], c["NAME_HINT_COL"]), c["NAME_HINT_LEN"])
        check("name_screen",
              mon.peek(lab["screen_id"])[0] == c["SCR_NAME"]
              and hint == b"LETTERS DIGITS SPACE .",
              "id=%d %r" % (mon.peek(lab["screen_id"])[0], hint))
        check("shot_name", shot(mon, os.path.join(shots, "10_name.png")))
        stop_hint = peek_chars(mon, cell_addr(
            c, c["BACK_HINT_ROW"], c["BACK_HINT_COL"]), c["BACK_HINT_LEN"])
        check("name_stop_hint", stop_hint == b"SHIFT+B = BACK",
              repr(stop_hint))
        tap(mon, lab, by_name["B"])
        named = peek_chars(mon, cell_addr(
            c, c["NAME_ROW"], c["NAME_COL"]), 1)
        check("name_b",
              named == b"B" and mon.peek(lab["name_len"])[0] == 1,
              "%r len=%d" % (named, mon.peek(lab["name_len"])[0]))
        tap(mon, lab, by_name["del"])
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
        check("disk_icon_off", (mon.peek(0xD015)[0] & 4) == 0,
              "d015=%02x" % mon.peek(0xD015)[0])
        bhint = peek_chars(mon, cell_addr(
            c, c["BACK_HINT_ROW"], c["B_HINT_COL"]), c["B_HINT_LEN"])
        check("menu_b_hint", bhint == b"SHIFT+B = BACK", repr(bhint))
        tap(mon, lab, by_name["B"])
        check("menu_b",
              mon.peek(lab["screen_id"])[0] == c["SCR_WHO"],
              "id=%d" % mon.peek(lab["screen_id"])[0])
        tap(mon, lab, by_name["return"])
        check("menu_b_return",
              mon.peek(lab["screen_id"])[0] == c["SCR_MENU"],
              "id=%d" % mon.peek(lab["screen_id"])[0])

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
        # SHIFT+B is BACK on every screen, typing screens included.
        tap(mon, lab, by_name["B"], shift=1)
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
        snd_item = peek_chars(mon, cell_addr(
            c, c["MENU_ITEM2_ROW"], c["MENU_ITEM_COL"]), c["SET_SND_LEN"])
        back_item = peek_chars(mon, cell_addr(
            c, c["MENU_ITEM3_ROW"], c["MENU_ITEM_COL"]), c["SET_BACK_LEN"])
        check("settings_click",
              mon.peek(lab["screen_id"])[0] == c["SCR_SETTINGS"]
              and pc_item == b"Mimic PC layout (default)"
              and c64_item == b"Use C64 layout"
              and snd_item == b"Sound: on "
              and back_item == b"Back",
              "id=%d %r %r %r %r" % (
                  mon.peek(lab["screen_id"])[0], pc_item, c64_item,
                  snd_item, back_item))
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

        # Return applies the highlighted layout, parks on Back, and
        # a second Return leaves. Click does the same for the other row.
        tap(mon, lab, by_name["return"])
        mark0 = mon.peek(cell_addr(c, c["MENU_ITEM0_ROW"], c["MARK_COL"]))[0]
        mark1 = mon.peek(cell_addr(c, c["MENU_ITEM1_ROW"], c["MARK_COL"]))[0]
        back_hi = mon.peek(cell_addr(
            c, c["MENU_ITEM3_ROW"], c["MENU_ITEM_COL"]))[0]
        hint = peek_chars(mon, cell_addr(
            c, c["BACK_HINT_ROW"], c["B_HINT_COL"]), c["B_HINT_LEN"])
        check("layout_apply",
              mark0 == 32 and mark1 == c["CHECK_CH"]
              and mon.peek(lab["menu_sel"])[0] == 3
              and mon.peek(lab["layout_mode"])[0] == 1
              and mon.peek(lab["screen_id"])[0] == c["SCR_SETTINGS"]
              and (back_hi & 128) != 0
              and hint == b"SHIFT+B = BACK",
              "mark %d %d sel=%d mode=%d hi=%d hint=%r" % (
                  mark0, mark1, mon.peek(lab["menu_sel"])[0],
                  mon.peek(lab["layout_mode"])[0], back_hi, hint))
        tap(mon, lab, by_name["return"])
        check("settings_back_key",
              mon.peek(lab["screen_id"])[0] == c["SCR_MENU"]
              and mon.peek(lab["layout_mode"])[0] == 1,
              "id=%d mode=%d" % (
                  mon.peek(lab["screen_id"])[0],
                  mon.peek(lab["layout_mode"])[0]))
        tap(mon, lab, by_name["cud"])
        tap(mon, lab, by_name["return"])
        hx = c["MENU_ITEM_COL"] * 8 + 4
        hy = c["MENU_ITEM0_ROW"] * 8 + 4
        poke_mouse(mon, lab, hx, hy, 0)
        poke_mouse(mon, lab, hx, hy, 1)
        poke_mouse(mon, lab, hx, hy, 0)
        deadline = time.time() + 5
        while time.time() < deadline:
            if mon.peek(lab["menu_sel"])[0] == 3:
                break
            time.sleep(0.05)
        mark0 = mon.peek(cell_addr(c, c["MENU_ITEM0_ROW"], c["MARK_COL"]))[0]
        mark1 = mon.peek(cell_addr(c, c["MENU_ITEM1_ROW"], c["MARK_COL"]))[0]
        check("layout_apply_click",
              mon.peek(lab["screen_id"])[0] == c["SCR_SETTINGS"]
              and mon.peek(lab["layout_mode"])[0] == 0
              and mon.peek(lab["menu_sel"])[0] == 3
              and mark0 == c["CHECK_CH"] and mark1 == 32,
              "id=%d mode=%d sel=%d mark %d %d" % (
                  mon.peek(lab["screen_id"])[0],
                  mon.peek(lab["layout_mode"])[0],
                  mon.peek(lab["menu_sel"])[0], mark0, mark1))
        # The sound row toggles the flag; the bar stays on it and the
        # save picks the new value up.
        tap(mon, lab, by_name["cud"], shift=1)
        check("sound_row",
              mon.peek(lab["menu_sel"])[0] == 2
              and mon.peek(lab["sound_on"])[0] == 1,
              "sel=%d snd=%d" % (
                  mon.peek(lab["menu_sel"])[0], mon.peek(lab["sound_on"])[0]))
        tap(mon, lab, by_name["return"])
        snd = b""
        deadline = time.time() + 5
        while time.time() < deadline:
            snd = peek_chars(mon, cell_addr(
                c, c["MENU_ITEM2_ROW"], c["MENU_ITEM_COL"]), c["SET_SND_LEN"])
            if snd == b"Sound: off":
                break
            time.sleep(0.05)
        check("sound_toggle_off",
              snd == b"Sound: off" and mon.peek(lab["sound_on"])[0] == 0,
              "%r snd=%d" % (snd, mon.peek(lab["sound_on"])[0]))
        tap(mon, lab, by_name["return"])
        snd = b""
        deadline = time.time() + 5
        while time.time() < deadline:
            snd = peek_chars(mon, cell_addr(
                c, c["MENU_ITEM2_ROW"], c["MENU_ITEM_COL"]), c["SET_SND_LEN"])
            if snd == b"Sound: on ":
                break
            time.sleep(0.05)
        check("sound_toggle_on",
              snd == b"Sound: on " and mon.peek(lab["sound_on"])[0] == 1,
              "%r snd=%d" % (snd, mon.peek(lab["sound_on"])[0]))
        hy = c["MENU_ITEM3_ROW"] * 8 + 4
        poke_mouse(mon, lab, hx, hy, 0)
        poke_mouse(mon, lab, hx, hy, 1)
        poke_mouse(mon, lab, hx, hy, 0)
        got = wait_sid(mon, lab, c["SCR_MENU"], timeout=5)
        check("settings_back_click",
              got == c["SCR_MENU"] and mon.peek(lab["layout_mode"])[0] == 0,
              "id=%d mode=%d" % (got, mon.peek(lab["layout_mode"])[0]))
        tap(mon, lab, by_name["cud"])
        tap(mon, lab, by_name["return"])
        tap(mon, lab, by_name["B"])
        check("settings_b", mon.peek(lab["screen_id"])[0] == c["SCR_MENU"],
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
        gate2_i, _z2_gate = node_named(z2, gen_map.GATE)
        z3 = gen_map.build(os.path.join(ROOT, "maps", "zone3.txt"))
        z3_start_i, z3_start = node_named(z3, gen_map.START)
        z3_tun_i, _z3_tun = node_named(z3, gen_map.TUNNEL)
        name_col = (40 - len(z1["name"])) // 2
        zone_name = peek_chars(mon, cell_addr(c, 0, name_col), len(z1["name"]))
        sx = mon.peek(0xD002)[0]
        sy = mon.peek(0xD003)[0]
        s3x = mon.peek(0xD006)[0]
        s3y = mon.peek(0xD007)[0]
        sh = mon.peek(0xD010)[0]
        want_x, want_y, want_hi = trav_pos(c, start)
        d018 = mon.peek(0xD018)[0]
        chr1 = bytes(mon.peek(c["MAP_FONT"], 2048))
        check("map_zone1",
              mon.peek(lab["screen_id"])[0] == c["SCR_MAP"]
              and map_floor(mon, lab) == z1["bg"]
              and zone_name == z1["name"].encode()
              and mon.peek(lab["map_node"])[0] == z1["start"]
              and (mon.peek(0xD015)[0] & 2) == 2
              and (mon.peek(0xD015)[0] & 8) == 8
              and sx == want_x and sy == want_y and (sh & 2) == want_hi
              and s3x == want_x and s3y == want_y and (sh & 8) == (want_hi << 2)
              and (d018 & 0xFE) == c["MAP_D018"]
              and chr1 == z1["charset"]
              and (mon.peek(0xD01C)[0] & 8) == 8
              and (mon.peek(0xD01C)[0] & 2) == 0
              and vic_color(mon, 0xD025) == c["RAB_MC1"]
              and vic_color(mon, 0xD026) == c["RAB_MC2"]
              and vic_color(mon, 0xD028) == c["RAB_LINE_COL"]
              and vic_color(mon, 0xD02A) == c["RAB_BODY_COL"],
              "id=%d bg=%d %r node=%d sprite %d,%d hi=%02x body %d,%d "
              "d018=%02x mc=%02x colours %d %d %d %d chr=%s" % (
                   mon.peek(lab["screen_id"])[0], map_floor(mon, lab),
                   zone_name, mon.peek(lab["map_node"])[0], sx, sy, sh,
                   s3x, s3y, d018, mon.peek(0xD01C)[0],
                   vic_color(mon, 0xD025), vic_color(mon, 0xD026),
                   vic_color(mon, 0xD028), vic_color(mon, 0xD02A),
                    chr1 == z1["charset"]))
        # Map music: the tune runs while the map is up. One note
        # every NOTE_FRAMES frames, so thirty frames move the step
        # at least twice. The wait lets show_map finish first.
        wait_frames(mon, lab, 4)
        check("music_map_on", mon.peek(lab["music_on"])[0] == 1,
              "on=%d" % mon.peek(lab["music_on"])[0])
        step0 = mon.peek(lab["music_step"])[0]
        wait_frames(mon, lab, 30)
        step1 = mon.peek(lab["music_step"])[0]
        check("music_steps", step1 != step0,
              "step %d -> %d" % (step0, step1))
        sp1 = mon.peek(c["SCREEN"] + 0x3F9)[0]
        sp3 = mon.peek(c["SCREEN"] + 0x3FB)[0]
        rabbit_bin = open(
            os.path.join(ROOT, "src", "gen", "rabbit.bin"), "rb").read(512)
        rab_mem = bytes(mon.peek(c["RAB_DATA"], 512))
        check("rab_stand",
              (mon.peek(0xD015)[0] & 2) == 2 and (mon.peek(0xD015)[0] & 8) == 8
              and sx == s3x and sy == s3y
              and (sh & 2) == want_hi and (sh & 8) == (want_hi << 2)
              and (mon.peek(0xD01C)[0] & 2) == 0
              and (mon.peek(0xD01C)[0] & 8) == 8
              and vic_color(mon, 0xD028) == c["RAB_LINE_COL"]
              and vic_color(mon, 0xD025) == c["RAB_MC1"]
              and vic_color(mon, 0xD026) == c["RAB_MC2"]
              and vic_color(mon, 0xD02A) == c["RAB_BODY_COL"]
              and sp1 == c["RAB_LINE_SLOT0"] + c["RAB_IDLE"]
              and sp3 == c["RAB_BODY_SLOT0"] + c["RAB_IDLE"]
              and rab_mem == rabbit_bin,
              "sp1=%d sp3=%d want %d %d sx=%d s3x=%d sy=%d s3y=%d sh=%02x "
              "d015=%02x d01c=%02x cols %d %d %d %d bin=%s" % (
                  sp1, sp3, c["RAB_LINE_SLOT0"] + c["RAB_IDLE"],
                  c["RAB_BODY_SLOT0"] + c["RAB_IDLE"], sx, s3x, sy, s3y, sh,
                  mon.peek(0xD015)[0], mon.peek(0xD01C)[0],
                  vic_color(mon, 0xD028), vic_color(mon, 0xD025),
                  vic_color(mon, 0xD026), vic_color(mon, 0xD02A),
                  rab_mem == rabbit_bin))
        bar = bytes(mon.peek(cell_addr(c, 24, 2), 5))
        blank_bar = bytes(mon.peek(cell_addr(c, 23, 1), 8))
        check("map_back_hint", bar == b"START" and blank_bar == b" " * 8,
              "bar=%r row23=%r" % (bar, blank_bar))
        quit_hint = peek_chars(mon, cell_addr(
            c, 24, c["ST_QUIT_COL"]), c["ST_QUIT_LEN"])
        check("map_quit_hint", quit_hint == b"Q=QUIT", repr(quit_hint))
        tap(mon, lab, by_name["B"])
        check("map_b",
              mon.peek(lab["screen_id"])[0] == c["SCR_MENU"],
              "id=%d" % mon.peek(lab["screen_id"])[0])
        check("music_off_map", mon.peek(lab["music_on"])[0] == 0,
              "on=%d" % mon.peek(lab["music_on"])[0])
        tap(mon, lab, by_name["return"])
        got = wait_sid(mon, lab, c["SCR_MAP"])
        check("map_b_return", got == c["SCR_MAP"], "id=%d" % got)
        wait_frames(mon, lab, 4)
        check("music_restarts", mon.peek(lab["music_on"])[0] == 1,
              "on=%d" % mon.peek(lab["music_on"])[0])
        # The flag only moves on the settings screen, but the guard
        # in music_tick stops a tune that is already up. The save
        # that follows must still carry sound 1.
        mon.poke_many([(lab["sound_on"], 0)])
        wait_frames(mon, lab, 4)
        check("music_flag_off", mon.peek(lab["music_on"])[0] == 0,
              "on=%d" % mon.peek(lab["music_on"])[0])
        mon.poke_many([(lab["sound_on"], 1)])
        tap(mon, lab, by_name["Q"])
        got = wait_sid(mon, lab, c["SCR_TITLE"])
        try:
            saved = student.decode(student.read_named(disk, "ADA.TS"))
        except (SystemExit, ValueError, OSError) as exc:
            saved = None
            save_err = str(exc)
        else:
            save_err = ""
        check("map_q",
              got == c["SCR_TITLE"] and saved is not None
              and saved["zone"] == 1 and saved["node"] == z1["start"],
              "id=%d node=%s err=%s" % (
                  got,
                  None if saved is None else saved["node"],
                  save_err))
        q_title = peek_chars(mon, cell_addr(
            c, c["TITLE_NAME_ROW"], c["TITLE_NAME_COL"]), c["TITLE_NAME_LEN"])
        q_ink = cell_ink(mon, c, c["TITLE_NAME_ROW"], c["TITLE_NAME_COL"])
        check("map_q_title",
              (mon.peek(0xD018)[0] & 0xFE) == c["D018_VALUE"]
              and vic_color(mon, 0xD021) == c["BG"]
              and vic_color(mon, 0xD022) == c["MC1"]
              and vic_color(mon, 0xD023) == c["MC2"]
              and (mon.peek(0xD015)[0] & 2) == 0
              and q_title == b"TYPING SAGA"
              and q_ink == c["COL_TITLE"],
              "d018=%02x bg=%d mc=%d,%d d015=%02x %r ink=%d" % (
                  mon.peek(0xD018)[0], vic_color(mon, 0xD021),
                  vic_color(mon, 0xD022), vic_color(mon, 0xD023),
                  mon.peek(0xD015)[0], q_title, q_ink))
        tap(mon, lab, by_name["return"])
        tap(mon, lab, by_name["return"])
        tap(mon, lab, by_name["return"])
        tap(mon, lab, by_name["return"])
        got = wait_settled_map(mon, lab, c, 1, z1["name"], z1["start"], start)
        check("map_q_return", got is True, "settled=%s" % got)
        check("shot_map", shot(mon, os.path.join(shots, "06_map.png")))
        # Code 32 is the space glyph. It has to be blank, not the path tile.
        blank = bytes(mon.peek(c["FONT"] + 32 * 8, 8))
        gap = z1["name"].index(" ")
        name_space = mon.peek(cell_addr(c, 0, name_col + gap))[0]
        check("map_space", blank == bytes(8) and name_space == 32,
              "glyph=%s cell=%d" % (list(blank), name_space))
        road_gx = z1["rows"][1].index("=")
        road_col = 1 + road_gx * 2
        road_row = 1 + 1 * 2
        pcode = mon.peek(cell_addr(c, road_row, road_col))[0]
        want_road = z1["screen"][road_row * 40 + road_col]
        check("path_tile", pcode == want_road and pcode != 32,
              "code=%d want=%d" % (pcode, want_road))
        plate = mon.peek(cell_addr(c, lesson["row"], lesson["col"]))[0]
        want_plate = z1["screen"][lesson["row"] * 40 + lesson["col"]]
        check("stop_plate", plate == want_plate and plate != 32,
              "code=%d want=%d" % (plate, want_plate))
        open_ink = mon.peek(
            c["COLORRAM"] + lesson["row"] * 40 + lesson["col"])[0] & 15
        lock_ink = mon.peek(
            c["COLORRAM"] + locked["row"] * 40 + locked["col"])[0] & 15
        check("stop_open",
              open_ink == c["COL_OPEN"] and lock_ink == c["COL_LOCKED"],
              "open=%d locked=%d" % (open_ink, lock_ink))

        # Stand on the locked lesson without walking there. BACK saves
        # map_node, and Start on the menu draws that stop's status.
        mon.poke_many([
            (lab["map_node"], _lock_i),
            (lab["prog_node"], _lock_i),
        ])
        tap(mon, lab, by_name["stop"])
        tap(mon, lab, by_name["return"])
        locked_bar = bytes(mon.peek(cell_addr(c, 24, 2), 20))
        locked_text = lesson_bar(c, 2, 0, False)
        check("status_locked",
              mon.peek(lab["map_node"])[0] == _lock_i
              and locked_bar[:len(locked_text)] == locked_text
              and b"RETURN" not in locked_bar,
              "node=%d %r" % (mon.peek(lab["map_node"])[0], locked_bar))
        mon.poke_many([
            (lab["map_node"], z1["start"]),
            (lab["prog_node"], z1["start"]),
        ])
        tap(mon, lab, by_name["stop"])
        tap(mon, lab, by_name["return"])

        # Lesson 1 is the start's only neighbour (the tunnel sits past
        # the castle). Both cursor directions have to move the traveller:
        # out to lesson 1 and back to the start.
        key, shift = edge_key(z1, z1["start"], lesson_i)
        tap(mon, lab, by_name[key], shift=shift)
        got = wait_node(mon, lab, lesson_i)
        check("walk_right", got == lesson_i, "node=%s" % got)
        key, shift = edge_key(z1, lesson_i, z1["start"])
        tap(mon, lab, by_name[key], shift=shift)
        got = wait_node(mon, lab, z1["start"])
        check("walk_left", got == z1["start"], "node=%s" % got)
        key, shift = edge_key(z1, z1["start"], lesson_i)
        tap(mon, lab, by_name[key], shift=shift)
        got = wait_node(mon, lab, lesson_i)
        lx, ly, lhi = trav_pos(c, lesson)
        open_bar = bytes(mon.peek(cell_addr(c, 24, 2), 32))
        open_text = lesson_bar(c, 1, 0, True)
        check("walk_lesson",
              got == lesson_i
              and mon.peek(0xD002)[0] == lx
              and mon.peek(0xD003)[0] == ly
              and (mon.peek(0xD010)[0] & 2) == lhi
              and open_bar[:len(open_text)] == open_text,
              "node=%s sprite %d,%d bar=%r" % (
                   got, mon.peek(0xD002)[0], mon.peek(0xD003)[0], open_bar))
        # Hop walk: lesson 1 to lesson 2 is four metatiles (12 substeps
        # each). dbg_hop = 2 holds the walk; each 1 does one substep.
        _hops = [n for n in z1["nodes"][lesson_i]["n"]
                  if n != 255 and n != z1["start"]]
        if _hops:
            n2 = _hops[0]
            key, shift = edge_key(z1, lesson_i, n2)
            rab_along = [0,2,4,6,8,8,8,8,10,12,14,16]
            rab_dy = [0,-6,-8,-6,0,0,0,0,-6,-8,-6,0]
            rab_frames = [0,1,2,1,3,3,3,0,1,2,1,3]
            sp3 = c["SCREEN"] + 0x3FB
            base_x, base_y, base_hi = trav_pos(c, z1["nodes"][lesson_i])

            def frame():
                return mon.peek(sp3)[0] - c["RAB_BODY_SLOT0"]

            def x9():
                lo = mon.peek(0xD002)[0]
                d10 = mon.peek(0xD010)[0]
                return lo | ((d10 >> 1 & 1) << 8) | ((d10 >> 3 & 1) << 9)

            def step_once():
                mon.poke_many([(lab["dbg_hop"], 1)])
                dl = time.time() + 5
                while (time.time() < dl
                       and mon.peek(lab["dbg_hop"])[0] != 2):
                    time.sleep(0.005)

            old_prog = mon.peek(lab["prog_passed"])[0]
            mon.poke_many([
                (lab["prog_passed"], 1),
                (lab["dbg_hop"], 2),
            ])
            tap(mon, lab, by_name[key], shift=shift)
            errors = []
            for i in range(12):
                step_once()
                f = frame()
                x = x9()
                y = mon.peek(0xD003)[0]
                exp_x = (base_x + rab_along[i]) & 0x1FF
                exp_y = (base_y + rab_dy[i]) & 0xFF
                if f != rab_frames[i]:
                    errors.append("i=%d frame=%d want %d" % (i, f, rab_frames[i]))
                if x != exp_x:
                    errors.append("i=%d x=%d want %d" % (i, x, exp_x))
                if y != exp_y:
                    errors.append("i=%d y=%d want %d" % (i, y, exp_y))
                if mon.peek(lab["map_node"])[0] != lesson_i:
                    errors.append("i=%d node changed" % i)
            for _ in range(36):
                step_once()
            step_once()
            stop_frame = frame()
            stop_node = mon.peek(lab["map_node"])[0]
            stop_y = mon.peek(0xD003)[0]
            exp_stop_y = trav_pos(c, z1["nodes"][n2])[1]
            if stop_frame != c["RAB_IDLE"]:
                errors.append("stop frame=%d want %d" % (stop_frame, c["RAB_IDLE"]))
            if stop_node != n2:
                errors.append("stop node=%d want %d" % (stop_node, n2))
            if stop_y != exp_stop_y:
                errors.append("stop y=%d want %d" % (stop_y, exp_stop_y))
            mon.poke_many([
                (lab["dbg_hop"], 0),
                (lab["prog_passed"], old_prog),
                (lab["map_node"], lesson_i),
                (lab["prog_node"], lesson_i),
            ])
            check("rab_hop",
                  not errors,
                  "; ".join(errors[:6]) if errors else "ok 49 substeps")
            # Leftward hop: walk back from n2 to lesson_i.
            lkey, lshift = edge_key(z1, n2, lesson_i)
            base_x_l, base_y_l, _ = trav_pos(c, z1["nodes"][n2])
            old_prog2 = mon.peek(lab["prog_passed"])[0]
            mon.poke_many([
                (lab["prog_passed"], 1),
                (lab["dbg_hop"], 2),
                (lab["map_node"], n2),
                (lab["prog_node"], n2),
            ])
            tap(mon, lab, by_name[lkey], shift=lshift)
            lerrs = []
            for i in range(12):
                step_once()
                f = frame()
                x = x9()
                y = mon.peek(0xD003)[0]
                exp_x = (base_x_l - rab_along[i]) & 0x1FF
                exp_y = (base_y_l + rab_dy[i]) & 0xFF
                if f != rab_frames[i]:
                    lerrs.append("i=%d frame=%d want %d" % (i, f, rab_frames[i]))
                if x != exp_x:
                    lerrs.append("i=%d x=%d want %d" % (i, x, exp_x))
                if y != exp_y:
                    lerrs.append("i=%d y=%d want %d" % (i, y, exp_y))
            for _ in range(36):
                step_once()
            step_once()
            lstop_frame = frame()
            lstop_node = mon.peek(lab["map_node"])[0]
            lstop_y = mon.peek(0xD003)[0]
            exp_lstop_y = trav_pos(c, z1["nodes"][lesson_i])[1]
            if lstop_frame != c["RAB_IDLE"]:
                lerrs.append("stop frame=%d want %d" % (lstop_frame, c["RAB_IDLE"]))
            if lstop_node != lesson_i:
                lerrs.append("stop node=%d want %d" % (lstop_node, lesson_i))
            if lstop_y != exp_lstop_y:
                lerrs.append("stop y=%d want %d" % (lstop_y, exp_lstop_y))
            mon.poke_many([
                (lab["dbg_hop"], 0),
                (lab["prog_passed"], old_prog2),
                (lab["map_node"], lesson_i),
                (lab["prog_node"], lesson_i),
            ])
            check("rab_hop_left",
                  not lerrs,
                  "; ".join(lerrs[:6]) if lerrs else "ok 49 substeps left")
        # Lesson 1 counts as passed. Toward lesson 3 the traveller
        # stops on lesson 2. Return on locked lesson 3 stays on the map.
        passed_was = mon.peek(lab["prog_passed"])[0]
        mon.poke_many([(lab["prog_passed"], 1)])
        key, shift = edge_key(z1, lesson_i, _lock_i)
        tap(mon, lab, by_name[key], shift=shift)
        got = wait_node(mon, lab, _lock_i)
        l3_i, _l3 = node_named(z1, gen_map.LESSON, 3)
        key, shift = edge_key(z1, _lock_i, l3_i)
        tap(mon, lab, by_name[key], shift=shift)
        went = wait_node(mon, lab, l3_i, timeout=2)
        check("walk_frontier",
              got == _lock_i and went == _lock_i
              and mon.peek(lab["screen_id"])[0] == c["SCR_MAP"],
              "at2=%s toward3=%s id=%d" % (
                  got, went, mon.peek(lab["screen_id"])[0]))
        # A hop stays on the map, so the tune carries on through it.
        check("music_hop_on", mon.peek(lab["music_on"])[0] == 1,
              "on=%d" % mon.peek(lab["music_on"])[0])
        mon.poke_many([(lab["map_node"], l3_i)])
        tap(mon, lab, by_name["return"])
        check("locked_return",
              mon.peek(lab["screen_id"])[0] == c["SCR_MAP"]
              and mon.peek(lab["map_node"])[0] == l3_i,
              "id=%d node=%d" % (
                  mon.peek(lab["screen_id"])[0],
                  mon.peek(lab["map_node"])[0]))
        mon.poke_many([
            (lab["prog_passed"], passed_was),
            (lab["map_node"], lesson_i),
            (lab["prog_node"], lesson_i),
        ])
        tap(mon, lab, by_name["return"])
        title = peek_chars(mon, cell_addr(c, c["TITLE_ROW"], c["TITLE_NAME_COL"]), 8)
        les_hint = peek_chars(mon, cell_addr(
            c, c["HINT_ROW"], c["HINT_COL"]), c["BACK_HINT_LEN"])
        check("lesson_back_hint", les_hint == b"SHIFT+B = BACK",
              repr(les_hint))
        check("lesson_screen",
              mon.peek(lab["screen_id"])[0] == c["SCR_LESSON"]
              and vic_color(mon, 0xD021) == c["BG"]
              and title == b"LESSON 1"
              and (mon.peek(0xD018)[0] & 0xFE) == c["D018_VALUE"]
              and (mon.peek(0xD01C)[0] & 2) == 0
              and vic_color(mon, 0xD028) == c["COL_TRAV"],
              "id=%d bg=%d %r d018=%02x d01c=%02x d028=%d" % (
                  mon.peek(lab["screen_id"])[0], vic_color(mon, 0xD021), title,
                  mon.peek(0xD018)[0], mon.peek(0xD01C)[0],
                  vic_color(mon, 0xD028)))
        # Leaving the map stops the tune, even into a lesson.
        wait_frames(mon, lab, 3)
        check("music_lesson_off", mon.peek(lab["music_on"])[0] == 0,
              "on=%d" % mon.peek(lab["music_on"])[0])
        prompt = peek_chars(mon, cell_addr(
            c, c["HUD_ROW"], c["READY_COL"]), c["READY_LEN"])
        f_cell = by_name["F"]["cells"][0][0]
        j_cell = by_name["J"]["cells"][0][0]
        check("lesson_ready",
              prompt == b"START TYPING WHEN READY"
              and mon.peek(lab["les_on"])[0] == 0
              and mon.peek(lab["tod_on"])[0] == 0
              and mon.peek(lab["les_typed"])[0] == 0
              and mon.peek(lab["les_errors"])[0] == 0
              and mon.peek(c["SCREEN"] + f_cell)[0] == ord("F")
              and mon.peek(c["SCREEN"] + j_cell)[0] == ord("J"),
              "prompt=%r on=%d tod=%d typed=%d err=%d f=%d j=%d" % (
                  prompt, mon.peek(lab["les_on"])[0], mon.peek(lab["tod_on"])[0],
                  mon.peek(lab["les_typed"])[0], mon.peek(lab["les_errors"])[0],
                  mon.peek(c["SCREEN"] + f_cell)[0],
                  mon.peek(c["SCREEN"] + j_cell)[0]))
        # The first key is the first character of the drill: graded,
        # and the clock starts on it. Lesson 1 opens on "f".
        tap(mon, lab, by_name["F"])
        wait_frames(mon, lab, 4)
        hud_left = peek_chars(mon, cell_addr(c, c["HUD_ROW"], 0), 4)
        check("lesson_first_key",
              mon.peek(lab["les_on"])[0] == 1
              and mon.peek(lab["tod_on"])[0] == 1
              and mon.peek(lab["les_typed"])[0] == 1
              and mon.peek(lab["les_errors"])[0] == 0
              and hud_left == b"TIME",
              "on=%d tod=%d typed=%d err=%d %r" % (
                  mon.peek(lab["les_on"])[0], mon.peek(lab["tod_on"])[0],
                  mon.peek(lab["les_typed"])[0], mon.peek(lab["les_errors"])[0],
                  hud_left))
        hud = peek_chars(mon, cell_addr(c, c["HUD_ROW"], 0), 30)
        # The clock is already running from the first key, so the time
        # and speed are live; the layout and the accuracy are fixed.
        check("hud_row",
              re.fullmatch(rb"TIME \d:\d\d   WPM +\d+   ACC 100%", hud)
              is not None,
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
        # The first "f" is typed, so the cursor sits under the second.
        cur = mon.peek(cell_addr(c, c["LES_CUR_ROW"], c["LES_COL"] + 1))[0]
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
              and map_floor(mon, lab) == z1["bg"]
              and mon.peek(lab["prog_passed"])[0] == 0
              and (mon.peek(0xD018)[0] & 0xFE) == c["MAP_D018"],
              "id=%d bg=%d passed=%d d018=%02x" % (
                  mon.peek(lab["screen_id"])[0], map_floor(mon, lab),
                  mon.peek(lab["prog_passed"])[0], mon.peek(0xD018)[0]))
        wait_frames(mon, lab, 3)
        check("music_back_on", mon.peek(lab["music_on"])[0] == 1,
              "on=%d" % mon.peek(lab["music_on"])[0])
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
        typed0 = mon.peek(lab["les_typed"])[0]
        err0 = mon.peek(lab["les_errors"])[0]
        tap(mon, lab, by_name["B"])
        bad_ink = cell_ink(mon, c, c["LES_ROW0"], c["LES_COL"])
        next_ink = cell_ink(mon, c, c["LES_ROW0"], c["LES_COL"] + 1)
        check("typed_wrong",
              bad_ink == c["LES_BAD"] and next_ink == c["LES_AHEAD"],
              "ink %d %d" % (bad_ink, next_ink))
        check("lesson_b",
              mon.peek(lab["les_typed"])[0] == typed0 + 1
              and mon.peek(lab["les_errors"])[0] == err0 + 1,
              "typed %d -> %d err %d -> %d" % (
                  typed0, mon.peek(lab["les_typed"])[0],
                  err0, mon.peek(lab["les_errors"])[0]))
        check("lesson_gong",
              mon.peek(lab["dbg_snd"])[0] == 2,
              "snd=%d" % mon.peek(lab["dbg_snd"])[0])
        check("shot_lesson",
              shot(mon, os.path.join(shots, "08_lesson.png")))
        tap(mon, lab, glyph_key(by_name, lesson_text[0]))
        ok_ink = cell_ink(mon, c, c["LES_ROW0"], c["LES_COL"])
        cur_ink = cell_ink(mon, c, c["LES_ROW0"], c["LES_COL"] + 1)
        check("typed_green",
              ok_ink == c["LES_OK"] and cur_ink == c["LES_AHEAD"],
              "ink %d %d" % (ok_ink, cur_ink))
        check("lesson_clack",
              mon.peek(lab["dbg_snd"])[0] == 1,
              "snd=%d" % mon.peek(lab["dbg_snd"])[0])
        type_chars(mon, lab, by_name, lesson_text[1:])
        deadline = time.time() + 5
        sid = 0
        while time.time() < deadline:
            sid = mon.peek(lab["screen_id"])[0]
            if sid == c["SCR_RESULT"]:
                break
            time.sleep(0.05)
        gross = mon.peek(lab["sess_gross"])[0]
        acc = mon.peek(lab["sess_acc"])[0]
        stars_n = mon.peek(lab["sess_stars"])[0]
        errs = mon.peek(lab["les_errors"])[0]
        check("grade_lesson",
              sid == c["SCR_RESULT"]
              and gross == want["gross"]
              and acc == want["acc"] and stars_n == want["stars"]
              and errs == 1
              and mon.peek(lab["sess_net"])[0] == 0,
              "id=%d gross=%d acc=%d stars=%d err=%d net=%d want %s" % (
                  sid, gross, acc, stars_n, errs,
                  mon.peek(lab["sess_net"])[0], want))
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
        bar_wpm, bar_acc, bar_text = target_line(c, 1, want["stars"])
        nxt = peek_chars(
            mon, cell_addr(c, c["RES_NEXT_ROW"], 1), len(bar_text))
        gmark = mon.peek(cell_addr(
            c, c["RES_GROSS_ROW"], c["RES_MARK_COL"]))[0]
        amark = mon.peek(cell_addr(
            c, c["RES_ACC_ROW"], c["RES_MARK_COL"]))[0]
        filled = want["stars"]
        star_want = (
            [c["STAR_CH"]] * filled + [c["STAR_EMPTY"]] * (3 - filled))
        ink_want = (
            [c["COL_STAR"]] * filled + [c["COL_TEXT"]] * (3 - filled))
        gross_want = ("%3d" % want["gross"]).encode("ascii")
        acc_want = ("%3d%%" % want["acc"]).encode("ascii")
        tick = c["CHECK_CH"] if want["gross"] >= bar_wpm else ord("X")
        atick = c["CHECK_CH"] if want["acc"] >= bar_acc else ord("X")
        check("result_row",
              gross_at == gross_want and acc_at == acc_want
              and list(star_g) == star_want
              and star_c == ink_want
              and verdict == b"PASSED" and verdict_ink == c["LES_OK"]
              and worst[0] == ord("f") and worst[1] == 32 and worst[2] == 32
              and nxt == bar_text
              and gmark == tick and amark == atick,
              "gross %r acc %r stars %s ink %s verdict %r %d worst %s "
              "next %r marks %d %d" % (
                  gross_at, acc_at, list(star_g), star_c, verdict,
                  verdict_ink, worst, nxt, gmark, amark))
        typed_png = os.path.join(shots, "04_typed.png")
        check("shot_typed", shot(mon, typed_png), typed_png)
        res_hint = peek_chars(mon, cell_addr(
            c, c["BACK_HINT_ROW"], c["B_HINT_COL"]), c["B_HINT_LEN"])
        # The results screen has no back hint; RETURN CONTINUES is enough.
        check("result_no_hint", res_hint.strip(b" \x00") == b"", repr(res_hint))
        tap(mon, lab, by_name["B"])
        passed_ink = mon.peek(
            c["COLORRAM"] + lesson["row"] * 40 + lesson["col"])[0] & 15
        passed_bar = bytes(mon.peek(cell_addr(c, 24, 2), 32))
        passed_text = lesson_bar(c, 1, stars_n, True)
        check("pass_stars",
              mon.peek(lab["screen_id"])[0] == c["SCR_MAP"]
              and mon.peek(lab["prog_passed"])[0] == 1
              and stars_n >= 1
              and passed_bar[:len(passed_text)] == passed_text
              and passed_ink == c["COL_PASSED"],
              "passed=%d ink=%d bar=%r" % (
                  mon.peek(lab["prog_passed"])[0], passed_ink, passed_bar))

        # The tunnel sits past the castle. Before the castle is passed a
        # click on it does not bring the traveller there.
        here_was = mon.peek(lab["map_node"])[0]
        tx = tunnel["col"] * 8 + 4
        ty = tunnel["row"] * 8 + 4
        poke_mouse(mon, lab, tx, ty, 1)
        poke_mouse(mon, lab, tx, ty, 0)
        got = wait_node(mon, lab, _tun_i, timeout=4)
        check("tunnel_locked",
              got != _tun_i and mon.peek(lab["screen_id"])[0] == c["SCR_MAP"],
              "node=%s was=%d" % (got, here_was))
        # Let any partial walk toward the castle finish, then put the
        # traveller back where it was for the rest of the road checks.
        deadline = time.time() + 10
        while mon.peek(lab["walk_on"])[0] and time.time() < deadline:
            time.sleep(0.05)
        mon.poke_many([
            (lab["map_node"], here_was),
            (lab["prog_node"], here_was),
        ])

        # Lesson 1 is already passed. The walk passes the rest in
        # road order and stops on the gate, which this poke then takes.
        check_road(mon, lab, c, by_name, check, z1, 1, True)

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
        want_x, want_y, want_hi = trav_pos(c, z2_start)
        chr2 = bytes(mon.peek(c["MAP_FONT"], 2048))
        check("zone2",
              mon.peek(lab["prog_zone"])[0] == 2
              and mon.peek(lab["screen_id"])[0] == c["SCR_MAP"]
              and map_floor(mon, lab) == z2["bg"]
              and ridge == z2["name"].encode()
              and mon.peek(lab["map_node"])[0] == z2_start_i
              and sx == want_x and sy == want_y and (sh & 2) == want_hi
              and (mon.peek(0xD018)[0] & 0xFE) == c["MAP_D018"]
              and chr2 == z2["charset"],
              "zone=%d id=%d bg=%d %r node=%d sprite %d,%d hi=%02x "
              "d018=%02x chr=%s" % (
                  mon.peek(lab["prog_zone"])[0], mon.peek(lab["screen_id"])[0],
                  map_floor(mon, lab), ridge, mon.peek(lab["map_node"])[0],
                  sx, sy, sh, mon.peek(0xD018)[0], chr2 == z2["charset"]))
        check("shot_zone2", shot(mon, os.path.join(shots, "07_zone2.png")))

        check_road(mon, lab, c, by_name, check, z2, 2, False)
        mon.poke_many([
            (lab["map_node"], z2_start_i),
            (lab["prog_node"], z2_start_i),
            (lab["dbg_pass"], 0),
        ])

        key, shift = edge_key(z2, z2_start_i, z2_tun_i)
        tap(mon, lab, by_name[key], shift=shift)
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
              and map_floor(mon, lab) == z1["bg"]
              and meadow == b"HOME MEADOW"
              and mon.peek(lab["map_node"])[0] == z1["start"],
              "zone=%d bg=%d %r node=%d" % (
                  mon.peek(lab["prog_zone"])[0], map_floor(mon, lab),
                  meadow, mon.peek(lab["map_node"])[0]))

        # Click-walk checks. A click hops the road toward the target
        # and stops where the road stops being open: on the frontier
        # when the click points past a gate, all the way when every
        # node is passed. Each case pokes the progress it needs, then
        # the traveller goes back to the start and zone 1 stays fully
        # passed for the tunnel walk below.
        def click_walk(k, here, goal, timeout=30):
            mon.poke_many([
                (lab["prog_passed"], k),
                (lab["map_node"], here),
                (lab["prog_node"], here),
            ])
            node = z1["nodes"][goal]
            cx = node["col"] * 8 + 4
            cy = node["row"] * 8 + 4
            poke_mouse(mon, lab, cx, cy, 1)
            poke_mouse(mon, lab, cx, cy, 0)
            deadline = time.time() + 5
            while (mon.peek(lab["walk_on"])[0] == 0
                    and time.time() < deadline):
                time.sleep(0.02)
            deadline = time.time() + timeout
            while mon.peek(lab["walk_on"])[0] and time.time() < deadline:
                time.sleep(0.05)
            return mon.peek(lab["map_node"])[0]

        stops = road_stops(z1)
        # From the frontier a click on a passed node behind walks
        # back. The old path search never left a non-waypoint node.
        got = click_walk(1, stops[1], z1["start"])
        check("click_back_frontier", got == z1["start"],
              "node=%s want=%d" % (got, z1["start"]))
        # On the frontier, a click on the locked stop right ahead is
        # no step: the cut empties the visit list and the traveller
        # stays. The cut must test the node in each slot, not the
        # slot number itself.
        got = click_walk(0, stops[0], stops[1])
        check("click_locked_stop", got == stops[0],
              "node=%s want=%d" % (got, stops[0]))
        # The gate is past three passed stops and the game. The click
        # on the fort stops on the game, the frontier, not beyond.
        got = click_walk(3, z1["start"], gate_i)
        check("click_stop_gate", got == stops[3],
              "node=%s want=%d" % (got, stops[3]))
        # With every stop passed the whole road is open, so the click
        # on the tunnel walks all the way to it.
        got = click_walk(7, z1["start"], _tun_i)
        check("click_whole_road", got == _tun_i,
              "node=%s want=%d" % (got, _tun_i))
        mon.poke_many([
            (lab["prog_passed"], 7),
            (lab["map_node"], z1["start"]),
            (lab["prog_node"], z1["start"]),
            (lab["dbg_pass"], 0),
        ])

        # Zone 1 is passed now, so its tunnel past the castle is open:
        # walk the whole road to it and it offers both zones.
        got = walk_nodes(mon, lab, by_name, z1, z1["start"], _tun_i)
        check("click_tunnel", got == _tun_i, "node=%s want=%d" % (
            got, _tun_i))
        tap(mon, lab, by_name["return"])
        meadow = peek_chars(
            mon, cell_addr(c, c["MENU_ITEM0_ROW"], c["MENU_ITEM_COL"]),
            c["ZONE1_NAME_LEN"])
        other = peek_chars(
            mon, cell_addr(c, c["MENU_ITEM1_ROW"], c["MENU_ITEM_COL"]),
            c["ZONE2_NAME_LEN"])
        check("tunnel_one",
              mon.peek(lab["screen_id"])[0] == c["SCR_TUNNEL"]
              and meadow == b"HOME MEADOW" and other == b"TOP RIDGE",
              "id=%d %r %r" % (mon.peek(lab["screen_id"])[0], meadow, other))
        tun_hint = peek_chars(mon, cell_addr(
            c, c["BACK_HINT_ROW"], c["B_HINT_COL"]), c["B_HINT_LEN"])
        check("tunnel_b_hint", tun_hint == b"SHIFT+B = BACK", repr(tun_hint))
        tap(mon, lab, by_name["B"])
        check("tunnel_b",
              mon.peek(lab["screen_id"])[0] == c["SCR_MAP"],
              "id=%d" % mon.peek(lab["screen_id"])[0])

        # Zone 3, reached the way a player reaches it: the zone-1 tunnel
        # offers TOP RIDGE, its gate pass opens SAND DUNES, and that
        # tunnel lists all three zones. HOME MEADOW (sel 0) comes back.
        tap(mon, lab, by_name["return"])
        tid = wait_sid(mon, lab, c["SCR_TUNNEL"], timeout=15)
        check("z3_tunnel_two", tid == c["SCR_TUNNEL"], "id=%d" % tid)
        tap(mon, lab, by_name["cud"])
        tap(mon, lab, by_name["return"])
        if not wait_settled_map(
                mon, lab, c, 2, z2["name"], z2_start_i, z2_start):
            check("z3_via_z2", False, "zone 2 did not settle")
        mon.poke_many([
            (lab["prog_passed"] + 1, 6),
            (lab["map_node"], gate2_i),
            (lab["dbg_stars"], 1),
            (lab["dbg_pass"], 1),
        ])
        if not wait_settled_map(
                mon, lab, c, 3, z3["name"], z3_start_i, z3_start):
            check("zone3", False, "zone 3 did not settle")
        z3_col = (40 - len(z3["name"])) // 2
        dunes = peek_chars(mon, cell_addr(c, 0, z3_col), len(z3["name"]))
        sx = mon.peek(0xD002)[0]
        sy = mon.peek(0xD003)[0]
        sh = mon.peek(0xD010)[0]
        want_x, want_y, want_hi = trav_pos(c, z3_start)
        chr3 = bytes(mon.peek(c["MAP_FONT"], 2048))
        check("zone3",
              mon.peek(lab["prog_zone"])[0] == 3
              and mon.peek(lab["screen_id"])[0] == c["SCR_MAP"]
              and map_floor(mon, lab) == z3["bg"]
              and dunes == z3["name"].encode()
              and mon.peek(lab["map_node"])[0] == z3_start_i
              and sx == want_x and sy == want_y and (sh & 2) == want_hi
              and (mon.peek(0xD018)[0] & 0xFE) == c["MAP_D018"]
              and chr3 == z3["charset"]
              and mon.peek(lab["prog_open"])[0] == 7
              and mon.peek(lab["prog_passed"] + 1)[0] == 7,
              "zone=%d bg=%d %r node=%d open=%d p1=%d d018=%02x chr=%s" % (
                  mon.peek(lab["prog_zone"])[0], map_floor(mon, lab),
                  dunes, mon.peek(lab["map_node"])[0],
                  mon.peek(lab["prog_open"])[0],
                  mon.peek(lab["prog_passed"] + 1)[0],
                  mon.peek(0xD018)[0], chr3 == z3["charset"]))
        check("shot_zone3", shot(mon, os.path.join(shots, "12_zone3.png")))

        # Zone 3's own tunnel: three zones plus Back, sel 0.
        mon.poke_many([(lab["map_node"], z3_tun_i)])
        tap(mon, lab, by_name["return"])
        tid = wait_sid(mon, lab, c["SCR_TUNNEL"], timeout=15)
        meadow = peek_chars(
            mon, cell_addr(c, c["MENU_ITEM0_ROW"], c["MENU_ITEM_COL"]),
            c["ZONE1_NAME_LEN"])
        ridge_item = peek_chars(
            mon, cell_addr(c, c["MENU_ITEM1_ROW"], c["MENU_ITEM_COL"]),
            c["ZONE2_NAME_LEN"])
        dunes_item = peek_chars(
            mon, cell_addr(c, c["MENU_ITEM2_ROW"], c["MENU_ITEM_COL"]),
            c["ZONE3_NAME_LEN"])
        check("tunnel_all3",
              tid == c["SCR_TUNNEL"]
              and meadow == b"HOME MEADOW"
              and ridge_item == b"TOP RIDGE"
              and dunes_item == z3["name"].encode()
              and mon.peek(lab["menu_sel"])[0] == 0,
              "id=%d %r %r %r sel=%d" % (
                  tid, meadow, ridge_item, dunes_item,
                  mon.peek(lab["menu_sel"])[0]))
        tap(mon, lab, by_name["return"])
        if not wait_settled_map(
                mon, lab, c, 1, z1["name"], z1["start"], start):
            check("z3_tunnel_home", False, "zone 1 did not settle")
        check_report(mon, lab, c, by_name, check)

    check_report_file(check)
    if not fails:
        time.sleep(0.5)
        check_student_disk(disk, lab, c, by_name, check)
    if not fails:
        time.sleep(0.5)
        check_unlock(disk, lab, c, by_name, check)
    if not fails:
        time.sleep(0.5)
        check_meteor(disk, lab, c, by_name, check)
    if not fails:
        time.sleep(0.5)
        check_fishing(disk, lab, c, by_name, check)
    if not fails:
        time.sleep(0.5)
        check_teacher_review(disk, lab, c, by_name, check)
    if not fails:
        time.sleep(0.5)
        check_roster_paging(disk, lab, c, by_name, check)
    if not fails:
        time.sleep(0.5)
        check_teacher_pwchange(disk, lab, c, by_name, check)
    if not fails:
        time.sleep(0.5)
        check_teacher_play(disk, lab, c, by_name, check)
    if not fails:
        time.sleep(0.5)
        check_teacher_reset(disk, lab, c, by_name, check)
    if not fails:
        time.sleep(0.5)
        check_teacher_room(disk, lab, c, by_name, check)
    if not fails:
        time.sleep(0.5)
        check_back_items(disk, lab, c, by_name, check)
    return 1 if fails else 0


if __name__ == "__main__":
    sys.exit(main())
