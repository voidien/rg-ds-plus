#!/usr/bin/python3 -I
"""(Written by the review agent for its repros, 2026-11-29; `pull` added for the states tests.)
A stand-in for `adb` (test harness only): runs device commands locally with /sdcard and /storage
mapped under $FAKE_ADB_ROOT. `shell` behaves like adb's shell protocol (exit status and stderr kept
apart); `exec-out` behaves the way I understand adb's raw exec: service to behave (stderr in the
same stream as stdout, adb's own exit status always 0). That exec-out behaviour is an ASSUMPTION
from adb's source as I remember it, not verified on a device.
FAKE_ADB_DENY=<substring>: a `cat` of a path containing it fails with 'Permission denied'."""
import os
import shutil
import subprocess
import sys

DEV = os.environ["FAKE_ADB_ROOT"]
args = sys.argv[1:]
if args[:1] == ["devices"]:
    sys.stdout.write("List of devices attached\nFAKE0001\tdevice\n\n")
    sys.exit(0)
if args[:1] == ["-s"]:
    args = args[2:]


def m(s):
    return s.replace("/sdcard", DEV + "/sdcard").replace("/storage", DEV + "/storage")


def unm(b):
    return b.replace(DEV.encode(), b"")


deny = os.environ.get("FAKE_ADB_DENY")
if args[0] == "shell":
    r = subprocess.run(["sh", "-c", m(" ".join(args[1:]))], capture_output=True)
    sys.stdout.buffer.write(unm(r.stdout))
    sys.stderr.buffer.write(unm(r.stderr))
    sys.exit(r.returncode)
if args[0] == "exec-out":
    cmd = " ".join(args[1:])
    if deny and deny in cmd:                      # what toybox cat prints, merged into stdout
        cmd = "cat /nonexistent-denied 2>/dev/null; echo 'cat: %s: Permission denied' 1>&2; exit 1" \
            % cmd[4:].strip("'").replace("'", "")
    sep = os.environ.get("FAKE_ADB_STDERR_SEPARATE")     # variant: stderr not in the stream
    r = subprocess.run(["sh", "-c", m(cmd)], stdout=subprocess.PIPE,
                       stderr=subprocess.DEVNULL if sep else subprocess.STDOUT)
    sys.stdout.buffer.write(unm(r.stdout))
    sys.exit(0)
if args[0] == "pull":
    remote, local = m(args[1]), args[2]
    if not os.path.isfile(remote):
        sys.stderr.write("adb: error: failed to stat remote object '%s': No such file or directory\n" % args[1])
        sys.exit(1)
    shutil.copy2(remote, local)
    print("%s: 1 file pulled" % args[1])
    sys.exit(0)
if args[0] == "push":
    local, remote = args[1], m(args[2])
    os.makedirs(os.path.dirname(remote), exist_ok=True)
    shutil.copy2(local, remote)
    print("%s: 1 file pushed" % local)
    sys.exit(0)
sys.exit("fake adb: unsupported " + repr(args))
