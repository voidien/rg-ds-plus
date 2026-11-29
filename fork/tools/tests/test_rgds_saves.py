#!/usr/bin/env python3
"""rgds-saves.py against made-up cards: a stock card, a BananaOS data partition and a hub, all plain folders.

    python3 -I fork/tools/tests/test_rgds_saves.py
"""
import importlib.util
import io
import os
import struct
import sys
import tempfile
import time
import unittest
from contextlib import redirect_stdout, redirect_stderr

HERE = os.path.dirname(os.path.abspath(__file__))
spec = importlib.util.spec_from_file_location("rgds_saves", os.path.join(HERE, "..", "rgds-saves.py"))
rs = importlib.util.module_from_spec(spec)
spec.loader.exec_module(rs)

GAME = "Pokemon - White Version 2 (USA, Europe) [!]"
SNIP = b"|<--Snip above here to create a raw sav by excluding this DeSmuME savedata footer:"


def footer(padded, raw_size=None):
    raw_size = padded if raw_size is None else raw_size
    return SNIP + struct.pack("<6I", raw_size, padded, 1, 2, raw_size, 0) + rs.DESMUME_COOKIE


def real(n=8192):
    return os.urandom(n)


class Cards(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        t = self.tmp.name
        self.hub = os.path.join(t, "hub")
        self.stock = os.path.join(t, "STOCK")
        self.banana = os.path.join(t, "BANANA")
        for d in ("Roms/NDS", "save_nds", "saves_RA/Roms/GBA", "Roms/GBA"):
            os.makedirs(os.path.join(self.stock, d))
        for d in ("banana", "roms/nds", "roms/gba", "saves/nds", "saves/gba", "drastic/backup"):
            os.makedirs(os.path.join(self.banana, d))
        for root in (self.stock, self.banana):
            sysdir = "Roms" if root == self.stock else "roms"
            self.write(os.path.join(root, sysdir, "NDS" if root == self.stock else "nds", GAME + ".nds"), b"rom")
            self.write(os.path.join(root, sysdir, "GBA" if root == self.stock else "gba", "Emerald.gba"), b"rom")

    def tearDown(self):
        self.tmp.cleanup()

    @staticmethod
    def write(path, data, mtime=None):
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "wb") as f:
            f.write(data)
        if mtime:
            os.utime(path, (mtime, mtime))

    @staticmethod
    def read(path):
        with open(path, "rb") as f:
            return f.read()

    def run_tool(self, *args):
        out, err = io.StringIO(), io.StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            code = rs.main(list(args) + ["--hub", self.hub])
        return code, out.getvalue(), err.getvalue()

    def sync(self, osname):
        path = self.stock if osname == "stock" else self.banana
        return self.run_tool("sync", osname, path, "-y")

    # paths
    def st_nds(self, ext=".sav"):
        return os.path.join(self.stock, "save_nds", GAME + ext)

    def bn_sav(self):
        return os.path.join(self.banana, "saves", "nds", GAME + ".sav")

    def bn_dsv(self):
        return os.path.join(self.banana, "drastic", "backup", GAME + ".dsv")

    # -- tests ------------------------------------------------------------
    def test_ds_round_trip(self):
        s = real()
        self.write(self.st_nds(), s)
        self.assertEqual(self.sync("stock")[0], 0)
        self.assertEqual(self.sync("banana")[0], 0)
        self.assertEqual(self.read(self.bn_sav()), s)
        self.assertEqual(self.read(self.bn_dsv()), s)
        # played on BananaOS: back to stock through the hub, the stock copy it replaced kept
        b = real()
        self.write(self.bn_sav(), b)
        self.write(self.bn_dsv(), b)
        self.sync("banana")
        self.sync("stock")
        self.assertEqual(self.read(self.st_nds()), b)
        backups = [os.path.join(d, f) for d, _, fs in os.walk(os.path.join(self.hub, "backups")) for f in fs]
        self.assertTrue(any(self.read(p) == s for p in backups), "the replaced stock save is in backups/")

    def test_blank_never_replaces_a_save(self):
        s = real()
        self.write(self.st_nds(), s)
        self.sync("stock")
        self.sync("banana")
        # BananaOS's emulator made an empty (all 0xFF) save, newer: the hub's real one goes over it, not the other way
        self.write(self.bn_sav(), b"\xff" * 8192, time.time() + 60)
        self.write(self.bn_dsv(), b"\xff" * 8192, time.time() + 60)
        self.sync("banana")
        self.assertEqual(self.read(os.path.join(self.hub, "saves", "nds", GAME + ".sav")), s)
        self.assertEqual(self.read(self.bn_sav()), s)

    def test_footer_kept_and_damaged_footer(self):
        raw = real()
        self.write(self.st_nds(".dsv"), raw + footer(8192))
        self.sync("stock")
        self.assertEqual(self.read(os.path.join(self.hub, "saves", "nds", GAME + ".sav")), raw)
        self.sync("banana")
        b = real()
        self.write(self.bn_sav(), b)
        self.write(self.bn_dsv(), b)
        self.sync("banana")
        self.sync("stock")
        on_stock = self.read(self.st_nds(".dsv"))
        self.assertEqual(on_stock[:8192], b)
        self.assertTrue(on_stock.endswith(rs.DESMUME_COOKIE) and len(on_stock) == 8192 + 122)
        # a damaged padded size (inside the footer) leaves no footer bytes on the raw save
        v, f = rs.nds_split(raw + footer(8242, 8192))
        self.assertEqual((len(v), v == raw, len(f)), (8192, True, 122))

    def test_gba_retroarch(self):
        g = real(131072)
        self.write(os.path.join(self.stock, "saves_RA", "Roms", "GBA", "Emerald.srm"), g)
        self.sync("stock")
        self.sync("banana")
        self.assertEqual(self.read(os.path.join(self.banana, "saves", "gba", "Emerald.srm")), g)

    def test_dry_run_changes_nothing(self):
        self.write(self.st_nds(), real())
        code, out, _ = self.run_tool("sync", "stock", self.stock, "--dry-run")
        self.assertEqual(code, 0)
        self.assertIn("[dry run]", out)
        self.assertFalse(os.path.exists(os.path.join(self.hub, "saves")))


if __name__ == "__main__":
    unittest.main(verbosity=2)
