#!/usr/bin/env python3
"""Survey the stock firmware's rootfs and vendor partitions for what the fork needs to know.

    stock_survey.py OUTDIR PART [PART ...]

Each PART is an ext4 partition image dumped by extract_firmware.py (--partition rootfs --partition vendor), or a
folder already unpacked. Images are unpacked without root, with debugfs's rdump (e2fsprogs), into OUTDIR/fs/<name>/.
Then OUTDIR/survey.md lists:

  - NNDDSS: its files, the libraries it loads, the save-like paths and extensions in its strings, and the scripts and
    config files that start or configure it (where it keeps DS saves is the open question for stock-saves);
  - saves in general: every path in scripts and configs that looks like a save folder;
  - power: lines about CPU/GPU clocks, governors, sleep, the lid and the battery in the scripts;
  - start-up: the init scripts in order, and what they start.

Nothing is run from the image. Symlinks are never followed out of it. OUTDIR must be new or empty. Run it with
python3 -I, as with anything that reads the stock image.
"""
import os
import re
import shutil
import subprocess
import sys

TEXT_MAX = 2 * 1024 * 1024        # scripts and configs bigger than this aren't read as text
ELF_MAX = 64 * 1024 * 1024
NNDDSS = re.compile(rb"nnddss|nndds|drastic", re.I)
SAVE_PATH = re.compile(rb"[\w./%${}-]*(?:/save[\w]*|saves?_?[A-Za-z]*/|/sav/)[\w./%${}-]*")
SAVE_EXT = re.compile(rb"[\w%${}-]*\.(?:sav|dsv|sram|srm|dss|ds[0-9]|state)\b")
POWER = {
    "cpu clock": re.compile(r"scaling_(?:governor|max_freq|min_freq|setspeed)|cpufreq|cpu[0-9]/online"),
    "gpu/memory clock": re.compile(r"devfreq|dmc|fde60000\.gpu|mali"),
    "sleep": re.compile(r"/sys/power/(?:state|mem_sleep)|suspend|freeze|\bmem\b.*power|wakeup"),
    "lid": re.compile(r"\blid\b|hall|SW_LID", re.I),
    "battery": re.compile(r"power_supply|capacity|battery|charg|shutdown_(?:voltage|cap)|anbernic_misc", re.I),
    "screens": re.compile(r"lcdoff|bl_power|backlight|tpctrl|weston_drm|DSI-[12]"),
}
SCRIPT_DIRS = ("etc", "usr/bin", "usr/sbin", "usr/local", "opt", "root", "home", "ctrl", "bin", "deep",
               "subscreen", "app", "apps", "userdata", "oem")
CONFIG_EXT = (".cfg", ".conf", ".ini", ".json", ".xml", ".toml", ".yaml", ".yml", ".sh", ".txt", ".lst")


def unpack(img, dest):
    if not shutil.which("debugfs"):
        sys.exit("debugfs not found (e2fsprogs): sudo pacman -S e2fsprogs")
    os.makedirs(dest)
    r = subprocess.run(["debugfs", "-R", "rdump / %s" % dest, img], capture_output=True, text=True)
    if not os.listdir(dest):
        sys.exit("%s: debugfs couldn't unpack it (not ext2/3/4?): %s" % (img, r.stderr.strip()[:300]))


def files(root):
    """(path, rel) of the regular files under root; symlinks and special files skipped, never followed."""
    for dirpath, dirnames, filenames in os.walk(root, followlinks=False):
        dirnames[:] = [d for d in dirnames if not os.path.islink(os.path.join(dirpath, d))]
        for n in filenames:
            p = os.path.join(dirpath, n)
            if os.path.islink(p) or not os.path.isfile(p):
                continue
            yield p, os.path.relpath(p, root)


def head(p, n=4):
    try:
        with open(p, "rb") as f:
            return f.read(n)
    except OSError:
        return b""


def is_text(p):
    b = head(p, 4096)
    return bool(b) and b"\0" not in b


def strings(data, minlen=4):
    return re.findall(rb"[\x20-\x7e]{%d,}" % minlen, data)


def needed(p):
    if not shutil.which("readelf"):
        return []
    r = subprocess.run(["readelf", "-d", p], capture_output=True, text=True)
    return re.findall(r"\(NEEDED\)\s+Shared library: \[([^\]]+)\]", r.stdout)


def symlink_targets(root):
    out = []
    for dirpath, dirnames, filenames in os.walk(root, followlinks=False):
        for n in dirnames + filenames:
            p = os.path.join(dirpath, n)
            if os.path.islink(p) and NNDDSS.search(os.fsencode(n + os.readlink(p))):
                out.append("%s -> %s" % (os.path.relpath(p, root), os.readlink(p)))
    return out


def main():
    if len(sys.argv) < 3:
        sys.exit(__doc__)
    outdir, parts = sys.argv[1], sys.argv[2:]
    if os.path.exists(outdir) and os.listdir(outdir):
        sys.exit("OUTDIR must be new or empty: " + outdir)
    os.makedirs(outdir, exist_ok=True)
    roots = []
    for part in parts:
        name = re.sub(r"\.(img|bin)$", "", os.path.basename(part.rstrip("/"))) or "part"
        if os.path.isdir(part):
            roots.append((name, os.path.abspath(part)))
        else:
            dest = os.path.join(outdir, "fs", name)
            print("unpacking %s into %s" % (part, dest))
            unpack(part, dest)
            roots.append((name, dest))

    md = ["# Stock firmware survey", "", "Partitions: " + ", ".join("`%s`" % n for n, _ in roots), ""]
    nn_files, nn_refs, save_refs, power, startup = [], [], {}, {k: [] for k in POWER}, []
    nn_strings, nn_libs, links = set(), set(), []

    for name, root in roots:
        links += ["%s: %s" % (name, l) for l in symlink_targets(root)]
        for p, rel in files(root):
            tag = "%s:/%s" % (name, rel)
            low = rel.lower()
            magic = head(p)
            size = os.path.getsize(p)
            if NNDDSS.search(os.fsencode(rel)):
                nn_files.append("%s (%d bytes%s)" % (tag, size, ", ELF" if magic == b"\x7fELF" else ""))
                if magic == b"\x7fELF" and size <= ELF_MAX:
                    with open(p, "rb") as f:
                        data = f.read()
                    for s in strings(data):
                        if SAVE_PATH.search(s) or SAVE_EXT.search(s):
                            nn_strings.add(s.decode("ascii", "replace")[:160])
                    nn_libs.update(needed(p))
            if size > TEXT_MAX or magic == b"\x7fELF" or not is_text(p):
                continue
            in_scripts = low.startswith(SCRIPT_DIRS) or low.endswith(CONFIG_EXT) or "init.d" in low
            if not in_scripts:
                continue
            try:
                with open(p, "r", errors="replace") as f:
                    lines = f.read().splitlines()
            except OSError:
                continue
            if "/init.d/" in "/" + rel and re.match(r"^etc/init\.d/[SK]\d", rel):
                starts = sorted({m for ln in lines for m in re.findall(r"(?:start-stop-daemon .*?-x |^\s*)(/[\w./-]+)", ln)
                                 if not m.startswith(("/dev", "/proc", "/sys", "/tmp", "/var/run"))})[:12]
                startup.append("%s: %s" % (tag, ", ".join(starts) or "-"))
            for i, ln in enumerate(lines, 1):
                b = ln.encode("utf-8", "replace")
                where = "%s:%d: %s" % (tag, i, ln.strip()[:200])
                if NNDDSS.search(b):
                    nn_refs.append(where)
                for m in SAVE_PATH.findall(b) + SAVE_EXT.findall(b):
                    save_refs.setdefault(m.decode("ascii", "replace"), []).append("%s:%d" % (tag, i))
                for k, rx in POWER.items():
                    if rx.search(ln) and not ln.lstrip().startswith("#"):
                        power[k].append(where)

    def section(title, items, cap=300):
        md.append("## " + title + "\n")
        if not items:
            md.append("- nothing found\n")
            return
        for x in items[:cap]:
            md.append("- `%s`" % x.replace("`", "'"))
        if len(items) > cap:
            md.append("- ... %d more" % (len(items) - cap))
        md.append("")

    section("NNDDSS: files", nn_files)
    section("NNDDSS: links pointing at it", links)
    section("NNDDSS: libraries it loads", sorted(nn_libs))
    section("NNDDSS: save-like paths and extensions in its binaries", sorted(nn_strings))
    section("NNDDSS: scripts and configs that mention it", nn_refs)
    section("Save-like paths in scripts and configs (path: where)",
            ["%s  <- %s" % (k, ", ".join(v[:4]) + (" ..." if len(v) > 4 else "")) for k, v in sorted(save_refs.items())])
    for k in POWER:
        section("Power: " + k, power[k], cap=150)
    section("Start-up: init scripts in order, and what they start", sorted(startup))
    with open(os.path.join(outdir, "survey.md"), "w") as f:
        f.write("\n".join(md) + "\n")
    print("wrote %s/survey.md (NNDDSS: %d files, %d script lines; %d save-like paths)" % (
        outdir, len(nn_files), len(nn_refs), len(save_refs)))


if __name__ == "__main__":
    main()
