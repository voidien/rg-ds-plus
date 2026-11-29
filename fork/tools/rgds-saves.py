#!/usr/bin/env python3
"""
rgds-saves - keep game saves in step between the operating systems you boot on
an Anbernic RG DS Plus (stock Anbernic Linux, BananaOS, GammaOS), through one
"hub" folder on your PC.

Each OS keeps saves in its own folders and formats, so a game saved on one card
is invisible on another. This script copies in-game saves (not save states)
between one OS and the hub. The newest save wins, and anything it is about to
overwrite is backed up first.

  OS      reached through                saves it handles
  ------  -----------------------------  -------------------------------------
  stock   card reader: the TF1 card's    RetroArch   saves_RA/Roms/<SYS>/...srm
          ROMS partition and/or the TF2  standalone  save/Roms/<SYS>/...
          card                           NNDDSS (DS) found automatically, below
                                         PPSSPP      a PSP/SAVEDATA folder, if any
  banana  card reader: the card's        RetroArch   saves/<game>.srm, saves/gba/
          BANANA (exFAT) partition       BananaDS    saves/nds/<game>.sav
                                         DraStic     drastic/backup/<game>.dsv
  gamma   adb over USB (GammaOS running, RetroArch   next to the ROM, ROMs/<sys>/
          USB debugging on), or folders  DraStic     drastic-nano/saves/*.dsv
          you mounted yourself           melonDS     melonds-nano/saves/*.sav
                                         PPSSPP      PSP/SAVEDATA/<game id>/

USAGE
  rgds-saves.py scan stock              # what it finds on the card; changes nothing
  rgds-saves.py sync stock --dry-run    # what it would copy
  rgds-saves.py sync stock              # copy
  rgds-saves.py sync banana /run/media/$USER/BANANA
  rgds-saves.py sync gamma              # over adb
  rgds-saves.py hub                     # what the hub holds

  With no paths, stock and banana use the cards your desktop has mounted under
  /run/media, /media or /mnt (it asks before writing), and gamma uses adb.
  For stock with two cards, mount both (TF1's ROMS partition and TF2).

A ROUND TRIP
  1. Play on stock. Make a real in-game save, then power off.
  2. Card(s) into the PC: rgds-saves.py sync stock      (stock saves -> hub)
  3. Card(s) back, BananaOS card in: rgds-saves.py sync banana
                                                        (hub -> BananaOS, and back)
  4. Run sync for an OS before you play on it and after you play on it.

HOW "NEWEST WINS" WORKS
  The hub remembers the last copy it synced with each OS. If only one side
  changed since then, that side wins, whatever the clocks say. If both changed,
  the newer file (by its date) wins and the other is kept in backups/. An empty
  or blank save (all 0x00/0xFF, or a DS file under 512 bytes) never replaces one
  with data in it. The script never deletes a save. The one exception is a file
  inside a PSP save folder that the winning copy no longer has, and that file
  is backed up first.

  Saves match by ROM file name: "Pokemon Emerald (USA).gba" on one card only
  finds "Pokemon Emerald (USA).srm" on another. Keep your ROM names the same on
  every card.

DS SAVES
  The hub keeps raw .sav files (what melonDS/BananaDS use). DraStic's own .dsv
  is the same raw data. A .dsv with DeSmuME's 122-byte footer has the footer
  stripped. When the script overwrites a file that already has that footer, it
  keeps the footer. BananaOS gets both copies (BananaDS and DraStic). GammaOS
  gets one in every DS data folder it has.

  NNDDSS (stock): its save folder isn't documented, so the script looks for
  files named like your DS ROMs (.sav/.dsv/.sram) anywhere on the stock card(s),
  and uses the folder that holds the most of them. It also checks save_nds/ and
  save/Roms/NDS. If it finds nothing yet, make one in-game save on stock and
  sync again, or name the folder: --stock-nds-dir save_nds. Flags like that are
  remembered in the hub. If NNDDSS keeps its saves on one of the card's ext4
  partitions, mount that one too, and run with sudo if writing is refused.

TURN OFF AUTO-LOADED STATES
  A save state holds the game's old save memory. If an emulator loads a state
  when a game starts (Quick Resume, RetroArch "Auto Load State", DraStic Nano
  "Auto Load State on Launch"), the game can write that old memory back over the
  save you just synced. GammaOS's RetroArch does this by default. Turn those off,
  or start the game fresh once after a sync.

  NNDDSS's save format isn't documented either. The first time you push DS
  saves to stock, check that one game loads. The file it replaced is in
  backups/ if not.

LIMITS
  Save states, resume points and RetroArch's auto states are not synced:
  emulators can't read each other's states. N64 on GammaOS (standalone
  Mupen64Plus) and 3DS are left alone. Different cores for one system on two
  OSes (e.g. pcsx_rearmed vs another PS1 core) usually share .srm formats, but
  not always.

Needs Python 3.8+, and android-tools (adb) for gamma. The hub defaults to
~/RG-DS-Saves (set it with --hub or $RGDS_HUB). Backups go in <hub>/backups/
and are never pruned, since saves are small.
"""

import argparse
import hashlib
import json
import os
import posixpath
import re
import shlex
import shutil
import struct
import subprocess
import sys
import tempfile
import time

VERSION = "1.1.2"

# --------------------------------------------------------------------------- systems

# ROM folder name (lower case) on any of the three OSes -> the hub's system id
ALIASES = {
    "nds": "nds", "ds": "nds",
    "gba": "gba",
    "gb": "gb",
    "gbc": "gbc",
    "nes": "nes", "fc": "nes", "famicom": "nes",
    "snes": "snes", "sfc": "snes", "superfamicom": "snes",
    "md": "md", "genesis": "md", "megadrive": "md",
    "sms": "sms", "mastersystem": "sms",
    "gg": "gg", "gamegear": "gg",
    "ps": "psx", "psx": "psx", "ps1": "psx", "playstation": "psx",
    "n64": "n64",
    "pce": "pce", "pcengine": "pce", "tg16": "pce", "turbografx16": "pce",
    "ngp": "ngp", "ngpc": "ngp",
    "ws": "ws", "wsc": "ws", "wonderswan": "ws", "wonderswancolor": "ws",
    "lynx": "lynx", "atarilynx": "lynx",
    "psp": "psp",
}
# folder a system's RetroArch saves go in when the card has no such folder yet
STOCK_FOLDER = {"nds": "NDS", "gba": "GBA", "gb": "GB", "gbc": "GBC", "nes": "FC", "snes": "SFC",
                "md": "MD", "sms": "SMS", "gg": "GG", "psx": "PS", "n64": "N64", "pce": "PCE",
                "ngp": "NGP", "ws": "WS", "lynx": "LYNX", "psp": "PSP"}
GAMMA_FOLDER = {"nds": "nds", "gba": "gba", "gb": "gb", "gbc": "gbc", "nes": "nes", "snes": "snes",
                "md": "genesis", "sms": "mastersystem", "gg": "gamegear", "psx": "psx",
                "pce": "pcengine", "ngp": "ngpc", "ws": "wonderswan", "lynx": "lynx", "psp": "psp"}
# systems BananaOS runs with RetroArch out of the box (their saves sit flat in saves/)
BANANA_FLAT = {"gb", "gbc", "nes", "snes", "md", "psx", "n64"}
# BananaOS legacy per-core save folders (before 0.5.3) that hold GBA saves
GBA_CORES = {"gpsp", "mgba", "vba-m", "vbam", "vba next", "vba-next", "meteor"}

SAVE_EXTS = {".srm", ".sav", ".dsv", ".sram"}
NOT_ROM_EXTS = SAVE_EXTS | {".dss", ".bak", ".png", ".jpg", ".jpeg", ".gif", ".bmp", ".webp", ".xml",
                            ".txt", ".cfg", ".json", ".db", ".log", ".ini", ".nfo", ".pdf", ".md",
                            ".mp4", ".sh", ".ml0", ".ml1", ".ml2", ".ml3", ".ml4", ".ml5", ".ml6",
                            ".ml7", ".ml8", ".ml9", ".rtc", ".cht", ".tmp"}
ROM_SKIP_DIRS = {"media", "imgs", "images", "boxart", "apps", "covers", "snap", "snaps", "manuals",
                 "videos", ".trash", "saves", "states"}
DISCOVERY_SKIP_DIRS = {"saves_ra", "states_ra", "states", "imgs", "media", "apps", "lost+found",
                       "system volume information", ".trash-1000", "proc", "sys", "dev", "usr",
                       "lib", "lib64", "bin", "sbin", "etc", "boot", "run", "tmp", "var", "share"}

DESMUME_COOKIE = b"|-DESMUME SAVE-|"


def say(msg=""):
    print(msg, flush=True)


def warn(msg):
    print("warning: " + msg, file=sys.stderr, flush=True)


class Fail(Exception):
    pass


# --------------------------------------------------------------------------- formats

def nds_split(data):
    """(raw save, DeSmuME footer or b'') of a DS save file."""
    n = len(data)
    if n > 122 and data.endswith(DESMUME_COOKIE):
        # DeSmuME writes the save padded to its size, then the 122-byte footer: the raw save is everything before
        # the last 122 bytes. The padded-size field isn't believed (a damaged one either took up to 82 bytes of
        # footer text as save data, or cut the save short and took the rest of it for footer).
        return data[:n - 122], data[n - 122:]
    return data, b""


def vhash(v):
    if v is None:
        return None
    h = hashlib.sha256()
    if isinstance(v, dict):
        for k in sorted(v):
            h.update(k.encode("utf-8", "surrogateescape") + b"\0")
            h.update(hashlib.sha256(v[k]).digest())
        return "d:" + h.hexdigest()
    h.update(v)
    return h.hexdigest()


def is_blank(v, sysid):
    """No save in it: nothing, only 0x00 or only 0xFF bytes, or a DS file too small to be one."""
    if v is None:
        return True
    if isinstance(v, dict):
        return not v
    if not v:
        return True
    if sysid == "nds" and len(v) < 512:
        return True
    if v.count(0) == len(v) or v.count(255) == len(v):
        return True
    # save memory is a power of two in size; up to 64 bytes after it are an emulator's own (an RTC's time)
    p = 1 << (len(v).bit_length() - 1)
    if p >= 512 and 0 < len(v) - p <= 64:
        head = v[:p]
        return head.count(0) == p or head.count(255) == p
    return False


def other_format(cur, w, sysid):
    """A real save of a clearly different size from the one being synced: another emulator's format (an N64 game's
    standalone save and RetroArch's .srm, say), which one mustn't be written over the other."""
    if cur is None or w is None or isinstance(cur, dict) or isinstance(w, dict):
        return False
    if is_blank(cur, sysid) or is_blank(w, sysid):
        return False
    return abs(len(cur) - len(w)) > 64


def stem_ext(name):
    stem, ext = os.path.splitext(name)
    return stem, ext.lower()


def is_rom_name(name):
    if name.startswith("."):
        return False
    _, ext = stem_ext(name)
    return ext not in NOT_ROM_EXTS and not ext.startswith(".state") and not ext.startswith(".png")


def when(ts):
    return time.strftime("%Y-%m-%d %H:%M", time.localtime(ts)) if ts else "unknown time"


# --------------------------------------------------------------------------- filesystems

class LocalFS:
    kind = "local"

    def isdir(self, p):
        return os.path.isdir(p)

    def exists(self, p):
        return os.path.exists(p)

    def listdir(self, p):
        try:
            return sorted(os.listdir(p))
        except OSError:
            return []

    def walk_files(self, top, maxdepth=None, skip=()):
        """[(path, size, mtime)] of the regular files under top (maxdepth 1: top's own files)."""
        out = []
        if not os.path.isdir(top):
            return out
        top = os.path.normpath(top)
        base = top.count(os.sep) if top != os.sep else 0
        for dirpath, dirnames, filenames in os.walk(top, onerror=lambda e: None):
            depth = (dirpath.count(os.sep) - base) if dirpath != top else 0
            if maxdepth is not None and depth + 1 >= maxdepth:
                dirnames[:] = []
            dirnames[:] = [d for d in dirnames if d.lower() not in skip and not d.startswith(".rgds")]
            if maxdepth is not None and depth + 1 > maxdepth:
                continue
            for name in filenames:
                if name.startswith(".rgds-tmp-"):
                    continue
                p = os.path.join(dirpath, name)
                try:
                    st = os.lstat(p)
                except OSError:
                    continue
                if not os.path.isfile(p) or os.path.islink(p):
                    continue
                out.append((p, st.st_size, st.st_mtime))
        return out

    def find_dirs(self, top, name, maxdepth=5, skip=()):
        """Directories called name (any case) under top."""
        out = []
        top = os.path.normpath(top)
        base = top.count(os.sep)
        for dirpath, dirnames, _ in os.walk(top, onerror=lambda e: None):
            if dirpath.count(os.sep) - base >= maxdepth:
                dirnames[:] = []
            keep = []
            for d in dirnames:
                if d.lower() == name.lower():
                    out.append(os.path.join(dirpath, d))
                elif d.lower() not in skip:
                    keep.append(d)
            dirnames[:] = keep
        return out

    def read(self, p):
        with open(p, "rb") as f:
            return f.read()

    def stat(self, p):
        try:
            st = os.stat(p)
            return st.st_size, st.st_mtime
        except OSError:
            return None

    def write(self, path, data, mtime):
        d = os.path.dirname(path)
        os.makedirs(d, exist_ok=True)
        tmp = os.path.join(d, ".rgds-tmp-" + hashlib.sha1(os.fsencode(path)).hexdigest()[:16])
        try:
            with open(tmp, "wb") as f:
                f.write(data)
                f.flush()
                os.fsync(f.fileno())
            os.replace(tmp, path)
        finally:
            if os.path.exists(tmp):
                os.remove(tmp)
        if mtime:
            try:
                os.utime(path, (mtime, mtime))
            except OSError:
                pass
        if os.path.getsize(path) != len(data):
            raise Fail("short write (card full?): " + path)

    def remove(self, p):
        os.remove(p)


class AdbFS:
    """The handheld's storage over adb, with the same calls as LocalFS."""
    kind = "adb"

    def __init__(self, serial=None):
        self.adb = shutil.which("adb")
        if not self.adb:
            raise Fail("adb not found: sudo pacman -S android-tools")
        self.base = [self.adb] + (["-s", serial] if serial else [])
        r = subprocess.run([self.adb, "devices"], capture_output=True, text=True)
        devs = [ln.split("\t") for ln in r.stdout.splitlines()[1:] if "\t" in ln]
        if serial:
            devs = [d for d in devs if d[0] == serial]
        if not devs:
            raise Fail("no adb device. Boot GammaOS, plug in USB, turn on USB debugging "
                       "(Settings > Developer Options), then try again.")
        if len(devs) > 1:
            raise Fail("more than one adb device: pick one with --serial (" +
                       ", ".join(d[0] for d in devs) + ")")
        if devs[0][1] != "device":
            raise Fail("adb device is '%s': accept the 'Allow USB debugging?' prompt on the "
                       "handheld" % devs[0][1])
        self.serial = devs[0][0]

    def _run(self, args, check=True):
        r = subprocess.run(self.base + args, capture_output=True)
        if check and r.returncode != 0:
            raise Fail("adb %s failed: %s" % (" ".join(args[:2]),
                                              (r.stderr or r.stdout).decode(errors="replace").strip()))
        return r

    def sh(self, cmd):
        return self._run(["shell", cmd], check=False).stdout.decode("utf-8", "surrogateescape")

    @staticmethod
    def q(p):
        return shlex.quote(p + "/" if p == "/sdcard" else p)

    def isdir(self, p):
        return self.sh("[ -d %s ] && echo y" % self.q(p)).strip() == "y"

    def exists(self, p):
        return self.sh("[ -e %s ] && echo y" % self.q(p)).strip() == "y"

    def listdir(self, p):
        out = self.sh("ls -1 %s 2>/dev/null" % shlex.quote(p.rstrip("/") + "/"))
        return sorted(x for x in out.splitlines() if x and x not in (".", ".."))

    def walk_files(self, top, maxdepth=None, skip=()):
        md = "-maxdepth %d " % maxdepth if maxdepth else ""
        prune = ""
        if skip:
            names = " -o ".join("-iname %s" % shlex.quote(s) for s in sorted(skip))
            prune = "\\( -type d \\( %s \\) -prune \\) -o " % names
        cmd = ("find %s %s%s-type f -exec stat -c '%%Y %%s %%n' {} + 2>/dev/null"
               % (self.q(top), md, prune))
        out = []
        for ln in self.sh(cmd).splitlines():
            parts = ln.split(" ", 2)
            if len(parts) != 3 or not parts[0].isdigit():
                continue
            path = posixpath.normpath(parts[2])
            if posixpath.basename(path).startswith(".rgds-tmp-"):
                continue
            out.append((path, int(parts[1]), float(parts[0])))
        return out

    def find_dirs(self, top, name, maxdepth=5, skip=()):
        cmd = "find %s -maxdepth %d -type d -iname %s 2>/dev/null" % (self.q(top), maxdepth,
                                                                    shlex.quote(name))
        return [posixpath.normpath(x) for x in self.sh(cmd).splitlines() if x]

    def read(self, p):
        # adb exec-out's exit status is 0 whatever cat did: a failed read gave nothing (taken as an empty save) or
        # cat's error text (taken as the save). The file's size is asked first and the bytes that came must match.
        st = self.stat(p)
        if not st:
            raise Fail("couldn't read %s over adb (no such file?)" % p)
        r = self._run(["exec-out", "cat " + shlex.quote(p)], check=False)
        if r.returncode != 0 or len(r.stdout) != st[0]:
            raise Fail("couldn't read %s over adb (%d of %d bytes came)" % (p, len(r.stdout), st[0]))
        return r.stdout

    def stat(self, p):
        out = self.sh("stat -c '%%s %%Y' %s 2>/dev/null" % shlex.quote(p)).split()
        if len(out) == 2 and out[0].isdigit():
            return int(out[0]), float(out[1])
        return None

    def write(self, path, data, mtime):
        with tempfile.TemporaryDirectory() as td:
            tmp = os.path.join(td, "save")
            with open(tmp, "wb") as f:
                f.write(data)
            if mtime:
                os.utime(tmp, (mtime, mtime))
            self.sh("mkdir -p %s" % shlex.quote(posixpath.dirname(path)))
            self._run(["push", tmp, path])
        st = self.stat(path)
        if not st or st[0] != len(data):
            raise Fail("write over adb didn't stick: " + path)

    def remove(self, p):
        self.sh("rm -f %s" % shlex.quote(p))

    def storage_roots(self):
        roots = ["/sdcard"]
        for name in self.listdir("/storage"):
            if name not in ("emulated", "self") and self.isdir("/storage/" + name):
                roots.append("/storage/" + name)
        return roots


def find_child(fs, parent, name):
    """parent/<name>, matched without regard to case, if it's a directory."""
    want = name.lower()
    for n in fs.listdir(parent):
        if n.lower() == want:
            p = posixpath.join(parent, n)
            if fs.isdir(p):
                return p
    return None


def find_path(fs, parent, names):
    p = parent
    for n in names:
        p = find_child(fs, p, n)
        if not p:
            return None
    return p


# --------------------------------------------------------------------------- save locations

class Loc:
    """One place a save is (or will be) kept. fmt: raw | nds | dir (a PSP save folder)."""

    def __init__(self, fs, path, fmt, size=-1, mtime=0.0):
        self.fs, self.path, self.fmt, self.size, self.mtime = fs, path, fmt, size, mtime
        self.value = None    # canonical contents: bytes, or {relpath: bytes} for dir
        self.orig = None     # contents exactly as on disk
        self.footer = b""
        self.keep_footer = True   # rewritten with the footer it had (the hub's own files never get one)
        self.loaded = False

    @property
    def exists(self):
        return self.size >= 0

    def load(self):
        if self.loaded or not self.exists:
            return
        if self.fmt == "dir":
            val, mt = {}, 0.0
            for p, _size, mtime in self.fs.walk_files(self.path):
                val[posixpath.relpath(p, self.path)] = self.fs.read(p)
                mt = max(mt, mtime)
            self.value = self.orig = val
            self.mtime = mt or self.mtime
        else:
            data = self.fs.read(self.path)
            # (a read cut short, or a file still being written, is no save to sync)
            if self.size >= 0 and len(data) != self.size:
                raise Fail("%s changed size while it was read (%d, then %d bytes)" % (self.path, self.size, len(data)))
            self.orig = data
            if self.fmt == "nds":
                self.value, self.footer = nds_split(data)
            else:
                self.value = data
        self.loaded = True

    def encode(self, w):
        if (self.fmt == "nds" and self.keep_footer and self.footer and self.value is not None
                and len(self.value) == len(w)):
            return w + self.footer
        return w

    def write(self, w, mtime):
        if self.fmt == "dir":
            for rel, data in sorted(w.items()):
                self.fs.write(posixpath.join(self.path, rel), data, mtime)
            keep = {r.casefold() for r in w}
            for rel in (self.value or {}):
                if rel.casefold() not in keep:
                    self.fs.remove(posixpath.join(self.path, rel))
        else:
            self.fs.write(self.path, self.encode(w), mtime)

    def where(self):
        return ("adb:" if self.fs.kind == "adb" else "") + self.path


def file_loc(fs, path, fmt, size=None, mtime=None):
    if size is None:
        st = fs.stat(path)
        size, mtime = (st if st else (-1, 0.0))
    return Loc(fs, path, fmt, size, mtime)


def dir_loc(fs, path):
    files = fs.walk_files(path) if fs.isdir(path) else []
    if not files:
        return Loc(fs, path, "dir")
    return Loc(fs, path, "dir", sum(f[1] for f in files), max(f[2] for f in files))


class Card:
    def __init__(self):
        self.items = {}      # (system, game) -> [Loc]
        self.roms = {}       # (system, game) -> [rom path]
        self.notes = []
        self.unsorted = []   # [Loc] saves it couldn't put a system on
        self.info = []       # lines for `scan`

    def add(self, key, loc):
        locs = self.items.setdefault(key, [])
        if all(l.path != loc.path for l in locs):
            locs.append(loc)

    def add_rom(self, key, path):
        self.roms.setdefault(key, []).append(path)


def index_roms(fs, card, romsdir, skip_system=()):
    """Index every system folder of a ROMs folder; returns {system: folder path}."""
    folders = {}
    for folder in fs.listdir(romsdir):
        sysid = ALIASES.get(folder.lower())
        path = posixpath.join(romsdir, folder)
        if not sysid or sysid in skip_system or not fs.isdir(path):
            continue
        folders.setdefault(sysid, path)
        for p, _size, _mt in fs.walk_files(path, skip=ROM_SKIP_DIRS):
            name = posixpath.basename(p)
            if is_rom_name(name):
                card.add_rom((sysid, stem_ext(name)[0]), p)
    return folders


# --------------------------------------------------------------------------- the three OSes

class StockOS:
    name = "stock"
    title = "Stock Anbernic Linux"

    def __init__(self, roots, opts):
        self.fs = LocalFS()
        self.roots = [os.path.abspath(r) for r in roots]
        self.opts = opts
        for r in self.roots:
            if not os.path.isdir(r):
                raise Fail("not a folder: " + r)

    def root_of(self, path):
        return max((r for r in self.roots if path == r or path.startswith(r.rstrip("/") + "/")),
                   key=len, default=self.roots[0])

    def scan(self, hubkeys):
        fs, c = self.fs, Card()
        self.sysfolders, rom_count = {}, {}
        for root in self.roots:
            before = sum(len(v) for v in c.roms.values())
            roms = find_child(fs, root, "roms")
            if roms:
                for sysid, path in index_roms(fs, c, roms).items():
                    self.sysfolders.setdefault(sysid, (root, posixpath.basename(path)))
            rom_count[root] = sum(len(v) for v in c.roms.values()) - before
            c.info.append("card folder %s: %d ROMs" % (root, rom_count[root]))
            # RetroArch: saves_RA/<ROM path relative to the card>, e.g. saves_RA/Roms/GBA/Game.srm
            ra = find_path(fs, root, ["saves_RA", "Roms"])
            for folder in (fs.listdir(ra) if ra else []):
                sysid = ALIASES.get(folder.lower())
                if not sysid or sysid == "psp":
                    continue
                for p, size, mt in fs.walk_files(posixpath.join(ra, folder)):
                    stem, ext = stem_ext(posixpath.basename(p))
                    if ext == ".srm" or (sysid == "nds" and ext in SAVE_EXTS):
                        c.add((sysid, stem), Loc(fs, p, "nds" if sysid == "nds" else "raw", size, mt))
            # standalone emulators: save/Roms/<SYS>/...
            st = find_path(fs, root, ["save", "Roms"])
            for folder in (fs.listdir(st) if st else []):
                sysid = ALIASES.get(folder.lower())
                if not sysid or sysid == "psp":
                    continue
                for p, size, mt in fs.walk_files(posixpath.join(st, folder)):
                    stem, ext = stem_ext(posixpath.basename(p))
                    if ext in SAVE_EXTS:
                        c.add((sysid, stem), Loc(fs, p, "nds" if sysid == "nds" else "raw", size, mt))
        self.primary = max(self.roots, key=lambda r: rom_count.get(r, 0))
        self._find_nds(c)
        self._find_psp(c)
        return c

    def _resolve_dir(self, d):
        if os.path.isabs(d):
            return d
        for r in self.roots:
            p = os.path.join(r, d)
            if os.path.isdir(p):
                return p
        return os.path.join(self.primary, d)

    def _find_nds(self, c):
        fs = self.fs
        self.nds_dir, self.nds_ext, how = None, ".sav", ""
        self.nds_skip, self.found_nds_dir = False, None
        if self.opts.stock_nds_dir:
            self.nds_dir, how = self._resolve_dir(self.opts.stock_nds_dir), "set with --stock-nds-dir"
        else:
            ds_games = {g for (s, g) in c.roms if s == "nds"}
            hits = {}
            for root in self.roots:
                for p, _size, _mt in fs.walk_files(root, skip=DISCOVERY_SKIP_DIRS):
                    stem, ext = stem_ext(posixpath.basename(p))
                    if ext in (".sav", ".dsv", ".sram") and stem in ds_games:
                        d = hits.setdefault(posixpath.dirname(p), {})
                        d[ext] = d.get(ext, 0) + 1
            if len(hits) > 1:
                # (a folder of old saves copied onto the card took over as "the folder with the most", and its
                # old saves won as "changed on stock"): none is used until it is named
                c.notes.append("DS saves named like your DS games are in %d folders on the stock card: %s. Name "
                               "NNDDSS's with --stock-nds-dir (it is remembered); DS saves aren't synced with "
                               "stock until then." % (len(hits), ", ".join(sorted(hits))))
                c.info.append("NNDDSS saves: %d candidate folders, none used" % len(hits))
                self.nds_skip = True
                return
            if hits:
                best = next(iter(hits))
                self.nds_dir = best
                self.nds_ext = max(hits[best], key=hits[best].get)
                self.found_nds_dir = posixpath.relpath(best, self.root_of(best))
                how = "found %d DS save(s) there; remembered" % sum(hits[best].values())
            else:
                for cand in (["save_nds"], ["save", "Roms", "NDS"], ["saves", "NDS"]):
                    for root in self.roots:
                        p = find_path(fs, root, cand)
                        if p:
                            self.nds_dir, how = p, "empty, but it's where Anbernic's DS saves go"
                            break
                    if self.nds_dir:
                        break
        if not self.nds_dir:
            c.notes.append("NNDDSS save folder not found yet: DS saves won't be copied TO stock. "
                           "Make one in-game DS save on stock and sync again, or name the folder "
                           "with --stock-nds-dir.")
            c.info.append("NNDDSS saves: folder not found")
            return
        exts = {}
        for p, size, mt in fs.walk_files(self.nds_dir, maxdepth=1):
            stem, ext = stem_ext(posixpath.basename(p))
            if ext in (".sav", ".dsv", ".sram"):
                c.add(("nds", stem), Loc(fs, p, "nds", size, mt))
                exts[ext] = exts.get(ext, 0) + 1
        # a new save gets the extension the folder's saves have (a folder named with --stock-nds-dir got .sav
        # whatever was in it, and NNDDSS, DraStic underneath, reads backup/<game>.dsv)
        if exts:
            self.nds_ext = max(sorted(exts), key=exts.get)
        c.info.append("NNDDSS saves: %s (%s; writes %s)" % (self.nds_dir, how, self.nds_ext))

    def _find_psp(self, c):
        fs = self.fs
        self.psp_dir = None
        if self.opts.stock_psp_dir:
            self.psp_dir = self._resolve_dir(self.opts.stock_psp_dir)
        else:
            cands = [d for root in self.roots
                     for d in fs.find_dirs(root, "SAVEDATA", maxdepth=5, skip={"roms"} | DISCOVERY_SKIP_DIRS)
                     if posixpath.basename(posixpath.dirname(d)).lower() == "psp"]
            if cands:
                cands.sort(key=lambda d: (d.count("/"), d))
                self.psp_dir = cands[0]
                if len(cands) > 1:
                    c.notes.append("several PSP/SAVEDATA folders on the stock card; using %s (--stock-psp-dir "
                                   "names another): %s" % (cands[0], ", ".join(cands[1:])))
        if self.psp_dir and fs.isdir(self.psp_dir):
            for sub in fs.listdir(self.psp_dir):
                p = posixpath.join(self.psp_dir, sub)
                if fs.isdir(p):
                    c.add(("psp", sub), dir_loc(fs, p))
        c.info.append("PSP saves: " + (self.psp_dir or "no PSP/SAVEDATA folder on the card"))

    def targets(self, key, locs, ctx):
        # every copy the card has, plus the one the emulator that runs the game reads (NNDDSS's folder, PPSSPP's,
        # RetroArch's saves_RA path): a save only in saves_RA or save/Roms/NDS never reached NNDDSS, which then
        # made a fresh one that went over the real save as "changed on stock". Each target is looked at (stat)
        # first, so a file already there is loaded and backed up before it is replaced (a target taken as missing
        # was overwritten with no backup).
        sysid, game = key
        fs, out = self.fs, {l.path: l for l in locs}

        def want(p, fmt):
            if p not in out:
                out[p] = dir_loc(fs, p) if fmt == "dir" else file_loc(fs, p, fmt)

        if sysid == "nds":
            if self.nds_skip:
                return [], "NNDDSS's save folder isn't known (several candidates)"
            if self.nds_dir:
                want(posixpath.join(self.nds_dir, game + self.nds_ext), "nds")
            elif not out:
                return [], "NNDDSS save folder not known yet"
            return list(out.values()), None
        if sysid == "psp":
            if self.psp_dir:
                want(posixpath.join(self.psp_dir, game), "dir")
            elif not out:
                return [], "no PSP save folder on the stock card"
            return list(out.values()), None
        roms = ctx.card.roms.get(key)
        if roms:
            root = self.root_of(roms[0])
            rel = posixpath.relpath(posixpath.dirname(roms[0]), root)
            base = find_child(fs, root, "saves_RA") or posixpath.join(root, "saves_RA")
            want(posixpath.join(base, rel, game + ".srm"), "raw")
            return list(out.values()), None
        if out:
            return list(out.values()), None
        if sysid in self.sysfolders:
            root, folder = self.sysfolders[sysid]
        elif sysid in STOCK_FOLDER:
            root, folder = self.primary, STOCK_FOLDER[sysid]
        else:
            return [], "stock has no folder for this system"
        base = find_child(fs, root, "saves_RA") or posixpath.join(root, "saves_RA")
        roms_name = posixpath.basename(find_child(fs, root, "roms") or "Roms")
        want(posixpath.join(base, roms_name, folder, game + ".srm"), "raw")
        return list(out.values()), None


class BananaOS:
    name = "banana"
    title = "BananaOS"

    def __init__(self, roots, opts):
        self.fs = LocalFS()
        self.opts = opts
        roots = [os.path.abspath(r) for r in roots]
        data = [r for r in roots if find_child(self.fs, r, "banana")]
        if len(data) != 1:
            raise Fail("give exactly one BananaOS data partition (the BANANA one, with a banana/ "
                       "folder in it); found %d" % len(data))
        self.data = data[0]
        self.extra = [r for r in roots if r != self.data]   # e.g. a second SD card with games

    def scan(self, hubkeys):
        fs, c = self.fs, Card()
        self.present = set()
        romroots = [find_child(fs, self.data, "roms")] + [find_child(fs, r, "roms") for r in self.extra]
        for rr in [r for r in romroots if r]:
            self.present |= set(index_roms(fs, c, rr))
        c.info.append("data partition %s: %d ROMs%s" % (
            self.data, sum(len(v) for v in c.roms.values()),
            (" (with %s)" % ", ".join(self.extra)) if self.extra else ""))
        saves = posixpath.join(self.data, "saves")
        for p, size, mt in fs.walk_files(posixpath.join(saves, "nds"), maxdepth=1):
            name = posixpath.basename(p)
            if name.endswith(".sav") and not name.endswith(".resume.sav"):
                c.add(("nds", name[:-4]), Loc(fs, p, "nds", size, mt))
        for p, size, mt in fs.walk_files(posixpath.join(self.data, "drastic", "backup"), maxdepth=1):
            stem, ext = stem_ext(posixpath.basename(p))
            if ext == ".dsv":
                c.add(("nds", stem), Loc(fs, p, "nds", size, mt))
        for p, size, mt in fs.walk_files(posixpath.join(saves, "gba"), maxdepth=1):
            stem, ext = stem_ext(posixpath.basename(p))
            if ext == ".srm":
                c.add(("gba", stem), Loc(fs, p, "raw", size, mt))
        # every other system: flat saves/<game>.srm (and per-core folders from before 0.5.3)
        for p, size, mt in fs.walk_files(saves, maxdepth=2):
            stem, ext = stem_ext(posixpath.basename(p))
            sub = posixpath.relpath(posixpath.dirname(p), saves)
            if ext != ".srm" or sub.lower() in ("nds", "gba", "cdata"):
                continue
            loc = Loc(fs, p, "raw", size, mt)
            sysid = "gba" if sub.lower() in GBA_CORES else self.resolve(stem, c, hubkeys)
            if sysid:
                c.add((sysid, stem), loc)
            else:
                c.unsorted.append(loc)
        n = sum(len(v) for v in c.items.values())
        c.info.append("saves: %d in %s and drastic/backup" % (n, saves))
        if c.unsorted:
            names = [posixpath.basename(l.path) for l in c.unsorted]
            c.notes.append("%d save(s) in saves/ match no game on the card, or match games in two "
                           "systems, so they're kept in the hub's unsorted/banana/ but not synced: "
                           "%s%s" % (len(names), ", ".join(names[:3]), " ..." if len(names) > 3 else ""))
        return c

    @staticmethod
    def resolve(game, card, hubkeys):
        hits = {s for (s, g) in card.roms if g == game and s not in ("nds", "psp")}
        if len(hits) == 1:
            return hits.pop()
        if hits:
            return None
        hub_hits = {s for (s, g) in hubkeys if g == game and s not in ("nds", "psp")}
        return hub_hits.pop() if len(hub_hits) == 1 else None

    def targets(self, key, locs, ctx):
        sysid, game = key
        fs, out = self.fs, {l.path: l for l in locs}

        def want(*parts, fmt="raw"):
            p = posixpath.join(self.data, *parts)
            if p not in out:
                out[p] = file_loc(fs, p, fmt)

        if sysid == "nds":
            want("saves", "nds", game + ".sav", fmt="nds")
            want("drastic", "backup", game + ".dsv", fmt="nds")
        elif sysid == "psp":
            return list(out.values()), (None if out else "BananaOS has no PSP emulator")
        elif sysid == "gba":
            want("saves", "gba", game + ".srm")
        else:
            if sysid not in BANANA_FLAT and sysid not in self.present and not out:
                return [], "BananaOS doesn't run this system"
            others = {s for (s, g) in set(ctx.all_keys) | set(ctx.card.roms)
                      if g == game and s != sysid and s not in ("nds", "gba", "psp")}
            if others and not out:
                mine = (sysid, game) in ctx.card.roms
                theirs = any((s, game) in ctx.card.roms for s in others)
                if not mine or theirs:
                    return [], "the same name is a %s game too: BananaOS keeps one flat save per name" \
                        % "/".join(sorted(others))
            want("saves", game + ".srm")
        unsorted = {l.path for l in ctx.card.unsorted}
        if any(p in unsorted for p in out):
            return [], "its flat save is shared with another system's game of the same name: left alone"
        return list(out.values()), None


class GammaOS:
    name = "gamma"
    title = "GammaOS"

    def __init__(self, roots, opts):
        self.opts = opts
        if roots:
            self.fs, self.local = LocalFS(), True
            self.storage = [os.path.abspath(r) for r in roots]
        else:
            self.fs, self.local = AdbFS(opts.serial), False
            self.storage = self.fs.storage_roots()

    def scan(self, hubkeys):
        fs, c = self.fs, Card()
        self.romdirs, self.sysfolders = [], {}
        c.info.append(("adb device %s, storage: " % self.fs.serial if not self.local else "folders: ")
                      + ", ".join(self.storage))
        for root in self.storage:
            rd = find_child(fs, root, "roms")
            if not rd:
                continue
            self.romdirs.append(rd)
            for folder in fs.listdir(rd):
                sysid = ALIASES.get(folder.lower())
                fp = posixpath.join(rd, folder)
                if not sysid or not fs.isdir(fp):
                    continue
                self.sysfolders.setdefault(sysid, fp)
                for p, size, mt in fs.walk_files(fp, skip=ROM_SKIP_DIRS):
                    name = posixpath.basename(p)
                    stem, ext = stem_ext(name)
                    if ext == ".srm":            # RetroArch keeps saves beside the game
                        c.add((sysid, stem), Loc(fs, p, "raw", size, mt))
                    elif is_rom_name(name):
                        c.add_rom((sysid, stem), p)
        c.info.append("ROM folders: %s (%d ROMs)" % (", ".join(self.romdirs) or "none",
                                                    sum(len(v) for v in c.roms.values())))
        # DS: DraStic Nano and melonDS Nano data folders
        self.ds_dirs, self.ds_default = [], []
        for emu, ext, override in (("drastic-nano", ".dsv", self.opts.gamma_drastic_dir),
                                   ("melonds-nano", ".sav", self.opts.gamma_melonds_dir)):
            cands = [override] if override else [posixpath.join(r, emu) for r in self.storage]
            found = [d for d in cands if fs.isdir(d)]
            for d in found:
                sd = posixpath.join(d, "saves")
                self.ds_dirs.append((sd, ext))
                for p, size, mt in fs.walk_files(sd, maxdepth=1):
                    stem, e = stem_ext(posixpath.basename(p))
                    if e in (".dsv", ".sav"):
                        c.add(("nds", stem), Loc(fs, p, "nds", size, mt))
                c.info.append("%s saves: %s" % (emu, sd))
            if not found and not self.local:
                self.ds_default.append((posixpath.join(override or "/sdcard/" + emu, "saves"), ext))
        # PSP: PPSSPP's memory stick folder
        self.psp_dirs = [d for d in (find_path(fs, r, ["PSP", "SAVEDATA"]) for r in self.storage) if d]
        for d in self.psp_dirs:
            for sub in fs.listdir(d):
                p = posixpath.join(d, sub)
                if fs.isdir(p):
                    c.add(("psp", sub), dir_loc(fs, p))
        self.psp_default = None if (self.psp_dirs or self.local) else "/sdcard/PSP/SAVEDATA"
        c.info.append("PSP saves: " + (", ".join(self.psp_dirs) or "none yet"))
        if self.local and not self.ds_dirs:
            c.notes.append("no drastic-nano/melonds-nano folder in these folders: GammaOS keeps them "
                           "on internal storage unless moved. Use adb (no paths) to reach them.")
        return c

    def targets(self, key, locs, ctx):
        sysid, game = key
        fs, out = self.fs, {l.path: l for l in locs}

        def want(p, fmt):
            if p not in out:
                out[p] = file_loc(fs, p, fmt) if fmt != "dir" else dir_loc(fs, p)

        if sysid == "nds":
            for sd, ext in (self.ds_dirs or self.ds_default):
                want(posixpath.join(sd, game + ext), "nds")
            if not out:
                return [], "no DraStic/melonDS data folder found"
        elif sysid == "psp":
            if not out:
                d = (self.psp_dirs or [self.psp_default])[0]
                if not d:
                    return [], "no PSP/SAVEDATA folder found"
                want(posixpath.join(d, game), "dir")
        else:
            if sysid == "n64" and not out:
                return [], "GammaOS runs N64 in standalone Mupen64Plus; its saves aren't handled"
            for rom in ctx.card.roms.get(key, []):
                want(posixpath.join(posixpath.dirname(rom), game + ".srm"), "raw")
            if not out:
                if not self.opts.all:
                    return [], "game isn't on this device (--all copies it anyway)"
                folder = self.sysfolders.get(sysid)
                if not folder and self.romdirs and sysid in GAMMA_FOLDER:
                    folder = posixpath.join(self.romdirs[0], GAMMA_FOLDER[sysid])
                if not folder:
                    return [], "no ROMs folder found"
                want(posixpath.join(folder, game + ".srm"), "raw")
        return list(out.values()), None


OSES = {"stock": StockOS, "banana": BananaOS, "gamma": GammaOS}


# --------------------------------------------------------------------------- the hub

class Hub:
    def __init__(self, root):
        self.root = os.path.abspath(os.path.expanduser(root))
        self.fs = LocalFS()
        self.saves = os.path.join(self.root, "saves")
        self.meta = os.path.join(self.root, ".rgds")

    def path_for(self, key):
        sysid, game = key
        if sysid == "psp":
            return os.path.join(self.saves, "psp", game)
        return os.path.join(self.saves, sysid, game + (".sav" if sysid == "nds" else ".srm"))

    def scan(self):
        items = {}
        for sysid in self.fs.listdir(self.saves):
            d = os.path.join(self.saves, sysid)
            if not os.path.isdir(d):
                continue
            if sysid == "psp":
                for sub in self.fs.listdir(d):
                    if os.path.isdir(os.path.join(d, sub)):
                        items[("psp", sub)] = dir_loc(self.fs, os.path.join(d, sub))
                continue
            want = ".sav" if sysid == "nds" else ".srm"
            for p, size, mt in self.fs.walk_files(d, maxdepth=1):
                stem, ext = stem_ext(os.path.basename(p))
                if ext == want:
                    loc = Loc(self.fs, p, "nds" if sysid == "nds" else "raw", size, mt)
                    loc.keep_footer = False
                    items[(sysid, stem)] = loc
        return items

    def loc(self, key):
        p = self.path_for(key)
        return dir_loc(self.fs, p) if key[0] == "psp" else file_loc(self.fs, p, "raw")

    def _json(self, name, default):
        try:
            with open(os.path.join(self.meta, name)) as f:
                return json.load(f)
        except (OSError, ValueError):
            return default

    def _save_json(self, name, data):
        os.makedirs(self.meta, exist_ok=True)
        tmp = os.path.join(self.meta, name + ".tmp")
        with open(tmp, "w") as f:
            json.dump(data, f, indent=1, sort_keys=True)
        os.replace(tmp, os.path.join(self.meta, name))

    def state(self):
        return self._json("state.json", {})

    def save_state(self, st):
        self._save_json("state.json", st)

    def config(self):
        return self._json("config.json", {})

    def save_config(self, cfg):
        self._save_json("config.json", cfg)

    def backup(self, stamp, side, loc, rel=None):
        if side == "hub":
            rel = os.path.relpath(loc.path, self.root)
        elif rel is None:
            rel = loc.path.lstrip("/")
        dest = os.path.join(self.root, "backups", stamp, side, rel)
        if loc.fmt == "dir":
            for r, data in (loc.orig or {}).items():
                self.fs.write(os.path.join(dest, r), data, loc.mtime)
        elif loc.orig is not None:
            self.fs.write(dest, loc.orig, loc.mtime)

    def lock(self):
        os.makedirs(self.meta, exist_ok=True)
        path = os.path.join(self.meta, "lock")
        for _ in range(2):
            try:
                fd = os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
                os.write(fd, str(os.getpid()).encode())
                os.close(fd)
                return path
            except FileExistsError:
                try:
                    pid = int(open(path).read().strip() or 0)
                    if pid <= 0:
                        raise ValueError("no pid")
                    os.kill(pid, 0)
                    raise Fail("another rgds-saves (pid %d) is using this hub" % pid)
                except (ValueError, ProcessLookupError):
                    os.remove(path)
                except PermissionError:
                    raise Fail("another rgds-saves is using this hub")
        raise Fail("couldn't lock the hub")


# --------------------------------------------------------------------------- sync

class Ctx:
    def __init__(self, card, all_keys, opts):
        self.card, self.all_keys, self.opts = card, all_keys, opts


def pick_card_value(locs, sysid, base=None):
    """The card's save: of the copies with data in them (or all), the ones that changed since the last sync, and
    of those the newest. (By time alone, an untouched copy whose clock ran ahead went over the one just played.)"""
    have = [l for l in locs if l.loaded and l.value is not None]
    if not have:
        return None, None
    pool = [l for l in have if not is_blank(l.value, sysid)] or have
    changed = [l for l in pool if vhash(l.value) != base]
    best = max(changed or pool, key=lambda l: l.mtime)
    return best.value, best


def short_path(osobj, path):
    """A card path as <card folder name>/<path on the card>, for the backups folder."""
    roots = getattr(osobj, "roots", None) or getattr(osobj, "storage", None) or \
        [osobj.data] + list(getattr(osobj, "extra", []))
    if getattr(osobj, "local", True) is False:
        return path.lstrip("/")
    for r in sorted(roots, key=len, reverse=True):
        if path.startswith(r.rstrip("/") + "/"):
            return posixpath.join(posixpath.basename(r.rstrip("/")) or "card",
                                  posixpath.relpath(path, r))
    return path.lstrip("/")


def label(key):
    return "%s/%s" % key


def run_sync(osobj, hub, opts, dry):
    now = time.time()
    stamp = time.strftime("%Y%m%d-%H%M%S", time.localtime(now)) + ".%06d-" % int(now % 1 * 1e6) + osobj.name
    backed_up = False
    state = hub.state()
    base_of = state.setdefault(osobj.name, {})
    hubitems = hub.scan()
    card = osobj.scan(set(hubitems))
    for n in card.notes:
        warn(n)
    keys = sorted(set(card.items) | set(hubitems))
    ctx = Ctx(card, set(keys), opts)
    counts = {"pull": 0, "push": 0, "same": 0, "conflict": 0, "skip": 0, "error": 0}
    skipped = {}
    tag = "[dry run] " if dry else ""

    # the saves kept as unsorted read before anything is written (the copy "kept safe" was read after the sync
    # had written over it)
    for l in card.unsorted:
        try:
            l.load()
        except (OSError, Fail) as e:
            warn("%s: %s" % (l.where(), e))

    # names that differ only in case are one file on FAT and exFAT: those games are left alone (the hub's save of
    # one went over the card's save of the other, with no backup)
    folded = {}
    for k in keys:
        folded.setdefault((k[0], k[1].casefold()), []).append(k)
    clash = {k for ks in folded.values() if len(ks) > 1 for k in ks}
    for ks in folded.values():
        if len(ks) > 1:
            warn("%s: the same name in different case; left alone until one of them is renamed"
                 % " and ".join(label(k) for k in ks))

    for key in keys:
        sysid, game = key
        if key in clash:
            counts["skip"] += 1
            continue
        try:
            locs = []
            for l in card.items.get(key, []):
                try:
                    l.load()
                    locs.append(l)
                except (OSError, Fail) as e:
                    raise Fail("can't read %s, so this game is left as it is: %s" % (l.where(), e))
            hloc = hubitems.get(key)
            if hloc:
                hloc.load()
            base = base_of.get(label(key))
            cv, cl = pick_card_value(locs, sysid, base)
            hv = hloc.value if hloc else None
            ch, hh = vhash(cv), vhash(hv)
            if len({vhash(l.value) for l in locs if l.value is not None and vhash(l.value) != base
                    and not is_blank(l.value, sysid)}) > 1:
                warn("%s: two copies on the card both changed since the last sync; the newer is taken, the "
                     "other is in backups" % label(key))
            conflict = False
            if ch is None and hh is None:
                continue
            if ch == hh:
                w, wmt, why = hv, hloc.mtime, "in sync"
            elif ch is None:
                w, wmt, why = hv, hloc.mtime, "not on %s yet" % osobj.name
            elif hh is None:
                w, wmt, why = cv, cl.mtime, "new"
            elif is_blank(cv, sysid) and not is_blank(hv, sysid):
                w, wmt, why = hv, hloc.mtime, "the card's copy is empty"
            elif is_blank(hv, sysid) and not is_blank(cv, sysid):
                w, wmt, why = cv, cl.mtime, "the hub's copy is empty"
            elif base == hh:
                w, wmt, why = cv, cl.mtime, "changed on %s" % osobj.name
            elif base == ch:
                w, wmt, why = hv, hloc.mtime, "changed elsewhere"
            else:
                conflict = True
                if cl.mtime >= hloc.mtime:
                    w, wmt = cv, cl.mtime
                    why = "changed on both sides; %s's is newer (%s)" % (osobj.name, when(cl.mtime))
                else:
                    w, wmt = hv, hloc.mtime
                    why = "changed on both sides; the hub's is newer (%s)" % when(hloc.mtime)
            wh = vhash(w)

            targets, reason = osobj.targets(key, locs, ctx)
            for t in targets:
                if t.exists and not t.loaded:
                    t.load()
            # a copy of a clearly different size is another emulator's format: never written over
            writes, held = [], []
            if wh != hh:
                if hloc is not None and other_format(hv, w, sysid):
                    held.append("%s (%d bytes)" % (hloc.path, len(hv)))
                else:
                    writes.append(("hub", hloc or hub.loc(key)))
            for t in targets:
                if t.exists and t.loaded and vhash(t.value) == wh:
                    continue
                if t.exists and t.loaded and other_format(t.value, w, sysid):
                    held.append("%s (%d bytes)" % (t.where(), len(t.value)))
                else:
                    writes.append((osobj.name, t))
            if held:
                warn("%s: left alone, a different size from the save being synced (%d bytes), so probably another "
                     "emulator's format: %s" % (label(key), len(w), ", ".join(held)))
                if not writes:
                    counts["skip"] += 1
                    continue

            if ch is None and not targets:
                counts["skip"] += 1
                if opts.verbose:
                    say("  skip  %s  (%s)" % (label(key), reason or "nowhere to put it"))
                skipped.setdefault(reason or "nowhere to put it", []).append(label(key))
                continue
            if not writes:
                counts["same"] += 1
                base_of[label(key)] = wh
                if opts.verbose:
                    say("  same  %s" % label(key))
                continue

            verb = "pull" if any(s == "hub" for s, _ in writes) else "push"
            if ch == hh:
                why = "another copy on the card was out of date"
            arrow = ("%s -> hub" % osobj.name) if verb == "pull" else ("hub -> %s" % osobj.name)
            if verb == "pull" and any(s != "hub" for s, _ in writes):
                arrow += " (+ the card's other copies)"
            say("%s%s%s  %s  %s  (%s)" % (tag, "CONFLICT " if conflict else "", verb.ljust(5),
                                         label(key), arrow, why))
            if opts.verbose:
                for side, l in writes:
                    say("            -> %s%s" % (l.where() if side != "hub" else l.path,
                                                 "  (backed up first)" if l.exists else ""))
            if not dry:
                for side, l in writes:
                    if l.exists:
                        hub.backup(stamp, side, l, None if side == "hub" else short_path(osobj, l.path))
                    l.write(w, wmt)
                    backed_up = backed_up or l.exists
                    if side == "hub" and wh == ch:
                        # the hub now has the card's save: a later write failing on the card mustn't leave the
                        # record at the old one (it made a spurious conflict that the older save could win)
                        base_of[label(key)] = wh
            counts[verb] += 1
            if conflict:
                counts["conflict"] += 1
            if dry:
                continue
            if ch == wh or any(s != "hub" for s, _ in writes):
                base_of[label(key)] = wh
        except PermissionError as e:
            counts["error"] += 1
            warn("%s: permission denied (%s). If that's an ext4 partition of the card, run with sudo."
                 % (label(key), e.filename))
        except (OSError, Fail) as e:
            counts["error"] += 1
            warn("%s: %s" % (label(key), e))
        finally:
            if not dry:
                hub.save_state(state)

    # saves BananaOS keeps flat that no system could be put on: kept safe, not synced
    for l in card.unsorted:
        try:
            l.load()
            dest = os.path.join(hub.root, "unsorted", osobj.name, posixpath.basename(l.path))
            old = hub.fs.read(dest) if os.path.exists(dest) else None
            if old != l.orig:
                say("%skeep  %s  -> unsorted/%s/ (no matching game)" % (tag, posixpath.basename(l.path),
                                                                         osobj.name))
                if not dry:
                    hub.fs.write(dest, l.orig, l.mtime)
        except (OSError, Fail) as e:
            warn("%s: %s" % (l.where(), e))

    if not dry:
        hub.save_state(state)
        try:
            os.sync()
        except AttributeError:
            pass
    say("")
    for reason, names in sorted(skipped.items()):
        say("not copied to %s, %d save(s): %s%s" % (osobj.name, len(names), reason,
                                                   "" if opts.verbose else "  (-v lists them)"))
    say("%s%s: %d copied to hub, %d copied to %s, %d already in step, %d conflict(s), "
        "%d skipped, %d error(s)" % (tag, osobj.title, counts["pull"], counts["push"], osobj.name,
                                    counts["same"], counts["conflict"], counts["skip"],
                                    counts["error"]))
    if backed_up:
        say("The copies it replaced are in %s" % os.path.join(hub.root, "backups", stamp))
    if not dry and osobj.name != "gamma" and counts["push"]:
        say("Eject the card(s) before you pull them out.")
    return 1 if counts["error"] else 0


def run_scan(osobj, hub):
    card = osobj.scan(set(hub.scan()))
    say(osobj.title)
    for line in card.info:
        say("  " + line)
    per = {}
    for (sysid, _), locs in card.items.items():
        per[sysid] = per.get(sysid, 0) + 1
    roms = {}
    for (sysid, _) in card.roms:
        roms[sysid] = roms.get(sysid, 0) + 1
    say("  %-6s %6s %6s" % ("system", "games", "saves"))
    for sysid in sorted(set(per) | set(roms)):
        say("  %-6s %6d %6d" % (sysid, roms.get(sysid, 0), per.get(sysid, 0)))
    for n in card.notes:
        say("  note: " + n)
    if card.unsorted:
        for l in card.unsorted[:10]:
            say("  unsorted: " + l.path)
    return 0


def run_hub(hub):
    items = hub.scan()
    say("hub: " + hub.root)
    per = {}
    for (sysid, _) in items:
        per[sysid] = per.get(sysid, 0) + 1
    for sysid in sorted(per):
        say("  %-6s %d save(s)" % (sysid, per[sysid]))
    state = hub.state()
    for name in sorted(state):
        say("  last synced with %s: %d save(s)" % (name, len(state[name])))
    bdir = os.path.join(hub.root, "backups")
    runs = hub.fs.listdir(bdir)
    say("  backups: %d run(s)%s" % (len(runs), (", newest " + runs[-1]) if runs else ""))
    return 0


# --------------------------------------------------------------------------- mounts

def mounted_dirs():
    out = []
    try:
        with open("/proc/mounts") as f:
            lines = f.read().splitlines()
    except OSError:
        return out
    for ln in lines:
        parts = ln.split()
        if len(parts) < 3:
            continue
        mp = re.sub(r"\\(\d{3})", lambda m: chr(int(m.group(1), 8)), parts[1])
        if re.match(r"^/(run/media|media)/[^/]+/[^/]+$", mp) and os.path.isdir(mp):
            out.append(mp)
    return sorted(set(out))


def autodetect(osname):
    fs = LocalFS()
    found = []
    for mp in mounted_dirs():
        if find_child(fs, mp, "android"):        # a GammaOS (Android) card
            continue
        if osname == "banana" and find_child(fs, mp, "banana"):
            found.append(mp)
        elif (osname == "stock" and find_child(fs, mp, "roms") and not find_child(fs, mp, "banana")
              and any(find_child(fs, mp, m) for m in ("saves_RA", "save", "save_nds"))):
            found.append(mp)
    if osname == "stock" and len(found) > 2:
        raise Fail("%d mounted folders look like stock cards (%s): give the one or two to use"
                   % (len(found), ", ".join(found)))
    return found


# --------------------------------------------------------------------------- main

def main(argv=None):
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(errors="backslashreplace")
        except (AttributeError, ValueError):
            pass
    ap = argparse.ArgumentParser(
        prog="rgds-saves.py", formatter_class=argparse.RawDescriptionHelpFormatter,
        description="Sync RG DS Plus saves between stock, BananaOS and GammaOS through a hub on "
                    "this PC.", epilog=__doc__)
    ap.add_argument("--version", action="version", version=VERSION)
    sub = ap.add_subparsers(dest="cmd", required=True)
    for cmd in ("scan", "sync"):
        p = sub.add_parser(cmd, help="show what's on a card" if cmd == "scan" else
                           "sync one OS's saves with the hub")
        p.add_argument("os", choices=sorted(OSES))
        p.add_argument("paths", nargs="*", help="mounted card folders (default: find them)")
        p.add_argument("--hub", default=os.environ.get("RGDS_HUB", "~/RG-DS-Saves"))
        p.add_argument("--serial", help="adb device serial (gamma)")
        p.add_argument("--stock-nds-dir", help="NNDDSS save folder, relative to a stock card or absolute")
        p.add_argument("--stock-psp-dir", help="PPSSPP SAVEDATA folder on stock")
        p.add_argument("--gamma-drastic-dir", help="DraStic Nano data folder if you moved it")
        p.add_argument("--gamma-melonds-dir", help="melonDS Nano data folder if you moved it")
        p.add_argument("-v", "--verbose", action="store_true")
        if cmd == "sync":
            p.add_argument("-n", "--dry-run", action="store_true", help="show, don't copy")
            p.add_argument("-y", "--yes", action="store_true", help="don't ask about found cards")
            p.add_argument("--all", action="store_true",
                           help="gamma: copy RetroArch saves even for games not on the device")
    p = sub.add_parser("hub", help="list what the hub holds")
    p.add_argument("--hub", default=os.environ.get("RGDS_HUB", "~/RG-DS-Saves"))
    opts = ap.parse_args(argv)

    hub = Hub(opts.hub)
    if opts.cmd == "hub":
        return run_hub(hub)

    # folder overrides: given ones are remembered in the hub, remembered ones used when not given
    cfg = hub.config()
    mine = cfg.setdefault(opts.os, {})
    changed = False
    for k in ("stock_nds_dir", "stock_psp_dir", "gamma_drastic_dir", "gamma_melonds_dir"):
        if getattr(opts, k):
            if mine.get(k) != getattr(opts, k):
                mine[k], changed = getattr(opts, k), True
        elif mine.get(k):
            setattr(opts, k, mine[k])
    if not hasattr(opts, "all"):
        opts.all = False
    dry = getattr(opts, "dry_run", False)

    paths = opts.paths
    if not paths and opts.os != "gamma":
        paths = autodetect(opts.os)
        if not paths:
            raise Fail("no mounted %s card found under /run/media/<you> or /media/<you>: mount it (open it in "
                       "your file manager) or give its folder%s" % (opts.os, " (a stock card is recognised by "
                       "its saves_RA/ or save/ folder)" if opts.os == "stock" else ""))
        say("Using %s: %s" % (opts.os, ", ".join(paths)))
        if opts.cmd == "sync" and not dry and not opts.yes:
            if input("Sync these? [y/N] ").strip().lower() not in ("y", "yes"):
                return 1
    osobj = OSES[opts.os](paths, opts)

    if opts.cmd == "scan":
        return run_scan(osobj, hub)
    lockfile = None if dry else hub.lock()
    try:
        if changed and not dry:
            hub.save_config(cfg)
        code = run_sync(osobj, hub, opts, dry)
        found = getattr(osobj, "found_nds_dir", None)
        if found and not dry and not mine.get("stock_nds_dir"):
            mine["stock_nds_dir"] = found
            hub.save_config(cfg)
            say("NNDDSS's save folder (%s) is remembered; --stock-nds-dir changes it." % found)
        return code
    finally:
        if lockfile and os.path.exists(lockfile):
            os.remove(lockfile)
        fix_owner(hub.root)


def fix_owner(root):
    """Run with sudo: hand the hub back to the user who ran sudo."""
    if os.geteuid() != 0 or "SUDO_UID" not in os.environ or not os.path.isdir(root):
        return
    uid, gid = int(os.environ["SUDO_UID"]), int(os.environ.get("SUDO_GID", os.environ["SUDO_UID"]))
    for dirpath, dirnames, filenames in os.walk(root):
        for n in [dirpath] + [os.path.join(dirpath, x) for x in dirnames + filenames]:
            try:
                os.lchown(n, uid, gid)
            except OSError:
                pass


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Fail as e:
        print("rgds-saves: " + str(e), file=sys.stderr)
        sys.exit(2)
    except KeyboardInterrupt:
        sys.exit(130)
