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


class ReviewRegressions(Cards):
    """The bugs the agent review reproduced (2026-11-29), each kept fixed."""

    def hub_nds(self):
        return os.path.join(self.hub, "saves", "nds", GAME + ".sav")

    def all_copies(self, data):
        roots = (self.stock, self.banana, self.hub)
        return [os.path.join(d, f) for r in roots for d, _, fs in os.walk(r) for f in fs
                if self.read(os.path.join(d, f)) == data]

    def test_stock_target_already_there_is_backed_up(self):
        # the default target existed (as a different-case name, or a copy that couldn't be read) and was overwritten
        # with no backup; now a name differing only in case leaves both games alone
        os.makedirs(os.path.join(self.hub, "saves", "gba"))
        self.write(os.path.join(self.hub, "saves", "gba", "Pokemon Emerald (USA).srm"), real(1024))
        stock_real = real(1024)
        self.write(os.path.join(self.stock, "saves_RA", "Roms", "GBA", "Pokemon emerald (USA).srm"), stock_real)
        _, _, err = self.sync("stock")
        self.assertIn("different case", err)
        self.assertTrue(self.all_copies(stock_real))

    def test_unreadable_card_copy_leaves_the_game_alone(self):
        p = os.path.join(self.stock, "saves_RA", "Roms", "GBA", "Emerald.srm")
        self.write(p, real(1024))
        self.sync("stock")
        mine = real(1024)
        self.write(p, mine)
        os.makedirs(os.path.join(self.hub, "saves", "gba"), exist_ok=True)
        self.write(os.path.join(self.hub, "saves", "gba", "Emerald.srm"), real(1024), time.time() + 99)
        orig = rs.LocalFS.read
        rs.LocalFS.read = lambda fs, path: (_ for _ in ()).throw(OSError(5, "Input/output error")) \
            if path == p else orig(fs, path)
        try:
            code, _, err = self.sync("stock")
        finally:
            rs.LocalFS.read = orig
        self.assertEqual(code, 1)
        self.assertEqual(self.read(p), mine)

    def test_save_only_in_saves_ra_also_reaches_nnddss(self):
        # a DS save only in saves_RA (RetroArch's DS core), NNDDSS's folder named but empty
        self.write(os.path.join(self.stock, "saves_RA", "Roms", "NDS", GAME + ".srm"), real())
        self.run_tool("sync", "stock", self.stock, "-y", "--stock-nds-dir", "save_nds")
        b = real()
        self.write(self.bn_sav(), b)
        self.sync("banana")
        self.sync("banana")
        self.sync("stock")
        self.assertEqual(self.read(self.st_nds()), b)

    def test_nnddss_folder_not_flipped_by_old_saves(self):
        cur = real()
        self.write(self.st_nds(), cur)
        self.sync("stock")
        cfg = os.path.join(self.hub, ".rgds", "config.json")
        self.assertIn("save_nds", self.read(cfg).decode())
        # an old backup folder with more matching files appears on the card later
        old = real()
        self.write(os.path.join(self.stock, "old", GAME + ".sav"), old)
        self.write(os.path.join(self.stock, "old", "Other.sav"), real())
        self.sync("stock")
        self.assertEqual(self.read(self.hub_nds()), cur)

    def test_several_nnddss_candidates_refused(self):
        os.rmdir(os.path.join(self.stock, "save_nds"))
        self.write(os.path.join(self.stock, "a", GAME + ".sav"), real())
        self.write(os.path.join(self.stock, "b", GAME + ".sav"), real())
        _, _, err = self.sync("stock")
        self.assertIn("folders on the stock card", err)
        self.assertFalse(os.path.exists(self.hub_nds()))

    def test_card_copy_that_changed_wins_over_a_newer_untouched_one(self):
        s = real()
        self.write(self.st_nds(), s)
        self.sync("stock")
        self.sync("banana")
        # the .sav untouched but dated 6 hours ahead (another OS's clock); DraStic's .dsv just played
        os.utime(self.bn_sav(), (time.time() + 6 * 3600,) * 2)
        played = real()
        self.write(self.bn_dsv(), played)
        self.sync("banana")
        self.assertEqual(self.read(self.hub_nds()), played)

    def test_flat_save_shared_by_two_systems_isnt_written(self):
        for root, sysdir, folder in ((self.banana, "roms", "gbc"), (self.banana, "roms", "n64")):
            self.write(os.path.join(root, sysdir, folder, "Mario Golf (USA).z64"), b"rom")
        os.makedirs(os.path.join(self.hub, "saves", "gbc"))
        self.write(os.path.join(self.hub, "saves", "gbc", "Mario Golf (USA).srm"), real(1024))
        self.sync("banana")
        self.assertFalse(os.path.exists(os.path.join(self.banana, "saves", "Mario Golf (USA).srm")))

    def test_fresh_save_with_rtc_trailer_is_blank(self):
        self.assertTrue(rs.is_blank(b"\xff" * 131072 + os.urandom(16), "gba"))
        self.assertFalse(rs.is_blank(b"\xff" * 131072 + os.urandom(100), "gba"))
        self.assertFalse(rs.is_blank(os.urandom(131072), "gba"))

    def test_footer_is_always_the_last_122_bytes(self):
        raw = real()
        for field in (8192, 8242, 4096, 1):
            v, f = rs.nds_split(raw + footer(field, 8192))
            self.assertEqual((v, len(f)), (raw, 122), field)

    def test_adb_read_cut_short_is_an_error(self):
        fs = object.__new__(rs.AdbFS)
        fs.stat = lambda p: (8192, 0.0)

        class R:
            returncode, stdout = 0, b"cat: Permission denied\n"
        fs._run = lambda args, check=True: R()
        with self.assertRaises(rs.Fail):
            fs.read("/sdcard/x.srm")
        R.stdout = b""
        with self.assertRaises(rs.Fail):
            fs.read("/sdcard/x.srm")

    def test_state_kept_when_a_run_stops_part_way(self):
        self.write(os.path.join(self.stock, "saves_RA", "Roms", "GBA", "Emerald.srm"), real(1024))
        self.write(os.path.join(self.stock, "Roms", "GBA", "Zelda.gba"), b"rom")
        self.write(os.path.join(self.stock, "saves_RA", "Roms", "GBA", "Zelda.srm"), real(1024))
        orig, n = rs.LocalFS.write, [0]

        def write(fs, path, data, mtime):
            n[0] += 1
            if n[0] == 2:
                raise KeyboardInterrupt
            return orig(fs, path, data, mtime)
        rs.LocalFS.write = write
        try:
            with self.assertRaises(KeyboardInterrupt):
                self.sync("stock")
        finally:
            rs.LocalFS.write = orig
        state = self.read(os.path.join(self.hub, ".rgds", "state.json")).decode()
        self.assertIn("gba/Emerald", state)

    def test_named_folder_new_saves_take_its_extension(self):
        # NNDDSS is DraStic underneath: save_nnddss/backup/<game>.dsv; a game with no save there yet gets a .dsv
        d = os.path.join(self.stock, "save_nnddss", "backup")
        self.write(os.path.join(d, "Other Game.dsv"), real())
        self.write(self.bn_sav(), real())
        self.sync("banana")
        code, out, _ = self.run_tool("sync", "stock", self.stock, "-y", "--stock-nds-dir", "save_nnddss/backup")
        self.assertEqual(code, 0)
        self.assertTrue(os.path.exists(os.path.join(d, GAME + ".dsv")), out)
        self.assertFalse(os.path.exists(os.path.join(d, GAME + ".sav")))

    def test_different_format_copies_never_written_over_each_other(self):
        # Ocarina of Time on the owner's stock card: two copies, two emulators' formats (sizes far apart)
        self.write(os.path.join(self.stock, "Roms", "N64", "Zelda OoT.z64"), b"rom")
        ra = real(296960)
        sa = real(32768)
        self.write(os.path.join(self.stock, "saves_RA", "Roms", "N64", "Zelda OoT.srm"), ra, time.time() - 99)
        self.write(os.path.join(self.stock, "save", "Roms", "N64", "Zelda OoT.srm"), sa)
        _, _, err = self.sync("stock")
        self.assertIn("another emulator's format", err)
        self.assertEqual(self.read(os.path.join(self.stock, "saves_RA", "Roms", "N64", "Zelda OoT.srm")), ra)
        self.assertEqual(self.read(os.path.join(self.stock, "save", "Roms", "N64", "Zelda OoT.srm")), sa)
        # and a later sync leaves them alone too
        self.sync("stock")
        self.assertEqual(self.read(os.path.join(self.stock, "saves_RA", "Roms", "N64", "Zelda OoT.srm")), ra)

    def test_empty_lock_file_is_stale(self):
        os.makedirs(os.path.join(self.hub, ".rgds"))
        self.write(os.path.join(self.hub, ".rgds", "lock"), b"")
        self.assertEqual(self.sync("stock")[0], 0)


class States(Cards):
    """Save states: backed up to <hub>/states/<os>/<card>/, never synced, never deleted."""

    def hub_state(self, osname, *rel):
        card = os.path.basename(self.stock if osname == "stock" else self.banana)
        return os.path.join(self.hub, "states", osname, card, *rel)

    def versions(self, osname):
        top = os.path.join(self.hub, "states", osname, ".versions")
        return [os.path.join(d, f) for d, _, fs in os.walk(top) for f in fs]

    def test_sync_backs_up_states_and_keeps_earlier_versions(self):
        dss = os.path.join(self.stock, "save_nnddss", "savestates", "Game_0.dss")
        bmp = os.path.join(self.stock, "save_nnddss", "savestates", "Game_0.bmp")
        ra = os.path.join(self.stock, "states_RA", "Roms", "GBA", "Emerald.state1")
        first = real(300000)
        self.write(dss, first)
        self.write(bmp, real(1000))
        self.write(ra, real(5000))
        _, out, _ = self.sync("stock")
        self.assertIn("States: 3 new", out)
        self.assertEqual(self.read(self.hub_state("stock", "save_nnddss", "savestates", "Game_0.dss")), first)
        self.assertEqual(self.read(self.hub_state("stock", "states_RA", "Roms", "GBA", "Emerald.state1")),
                         self.read(ra))
        _, out, _ = self.sync("stock")
        self.assertIn("0 new, 0 changed", out)
        second = real(300000)
        self.write(dss, second, os.path.getmtime(dss) + 0.5)     # same size, half a second later
        _, out, _ = self.sync("stock")
        self.assertIn("1 changed", out)
        self.assertEqual(self.read(self.hub_state("stock", "save_nnddss", "savestates", "Game_0.dss")), second)
        self.assertEqual([self.read(v) for v in self.versions("stock")], [first])
        # gone from the card: still in the hub
        os.remove(dss)
        self.sync("stock")
        self.assertEqual(self.read(self.hub_state("stock", "save_nnddss", "savestates", "Game_0.dss")), second)

    def test_same_state_with_another_time_isnt_a_new_version(self):
        dss = os.path.join(self.stock, "save_nnddss", "savestates", "Game_0.dss")
        self.write(dss, real(5000))
        self.sync("stock")
        os.utime(dss, (time.time() + 3600,) * 2)        # a time zone change on a FAT card
        _, out, _ = self.sync("stock")
        self.assertIn("0 changed", out)
        self.assertEqual(self.versions("stock"), [])

    def test_banana_states(self):
        st = os.path.join(self.banana, "states", "nds", "Game.ml1")
        dr = os.path.join(self.banana, "drastic", "savestates", "Game.resume.dss")
        self.write(st, real(4000))
        self.write(dr, real(4000))
        _, out, _ = self.sync("banana")
        self.assertIn("States: 2 new", out)
        self.assertEqual(self.read(self.hub_state("banana", "states", "nds", "Game.ml1")), self.read(st))
        self.assertEqual(self.read(self.hub_state("banana", "drastic", "savestates", "Game.resume.dss")),
                         self.read(dr))

    def test_restore_puts_back_only_what_is_missing(self):
        a = os.path.join(self.stock, "save_nnddss", "savestates", "A_0.dss")
        b = os.path.join(self.stock, "save_nnddss", "savestates", "B_0.dss")
        self.write(a, real(2000))
        self.write(b, real(2000))
        self.sync("stock")
        saved_a = self.read(a)
        os.remove(a)                                     # the card formatted, say
        newer_b = real(2000)
        self.write(b, newer_b)                           # and B played since
        code, out, _ = self.run_tool("states", "stock", self.stock, "--restore", "-y")
        self.assertEqual(code, 0)
        self.assertIn("1 copied back", out)
        self.assertEqual(self.read(a), saved_a)
        self.assertEqual(self.read(b), newer_b)

    def test_no_states_and_dry_run_copy_nothing(self):
        self.write(os.path.join(self.stock, "save_nnddss", "savestates", "A_0.dss"), real(2000))
        self.run_tool("sync", "stock", self.stock, "-y", "--no-states")
        self.assertFalse(os.path.exists(os.path.join(self.hub, "states")))
        _, out, _ = self.run_tool("states", "stock", self.stock, "--dry-run")
        self.assertIn("[dry run] States: 1 new", out)
        self.assertFalse(os.path.exists(os.path.join(self.hub, "states")))

    def test_states_command_alone(self):
        self.write(os.path.join(self.stock, "save_nnddss", "savestates", "A_0.dss"), real(2000))
        code, out, _ = self.run_tool("states", "stock", self.stock)
        self.assertEqual(code, 0)
        self.assertIn("States: 1 new", out)
        self.assertFalse(os.path.exists(os.path.join(self.hub, "saves")), "states alone touches no saves")
        code, out, _ = self.run_tool("hub")
        self.assertIn("states from stock: 1 file(s)", out)

    def test_gamma_folders_and_states_beside_games(self):
        g = os.path.join(self.tmp.name, "gamma")
        self.write(os.path.join(g, "ROMs", "gba", "Emerald.gba"), b"rom")
        self.write(os.path.join(g, "ROMs", "gba", "Emerald.state"), real(3000))
        self.write(os.path.join(g, "drastic-nano", "savestates", "Game_0.dss"), real(3000))
        self.write(os.path.join(g, "drastic-nano", "saves", "x.txt"), b"not a state")
        code, out, _ = self.run_tool("states", "gamma", g)
        self.assertEqual(code, 0)
        self.assertIn("States: 2 new", out)
        self.assertTrue(os.path.exists(os.path.join(self.hub, "states", "gamma", "gamma", "ROMs", "gba",
                                                    "Emerald.state")))


    def test_gamma_over_adb_backup_and_restore(self):
        # GammaOS reached over adb (tests/fake_adb.py: /sdcard mapped to a folder here)
        dev = os.path.join(self.tmp.name, "device")
        sd = os.path.join(dev, "sdcard")
        bindir = os.path.join(self.tmp.name, "bin")
        os.makedirs(bindir)
        os.symlink(os.path.join(HERE, "fake_adb.py"), os.path.join(bindir, "adb"))
        self.write(os.path.join(sd, "ROMs", "gba", "Emerald.gba"), b"rom")
        beside = os.path.join(sd, "ROMs", "gba", "Emerald.state")
        dss = os.path.join(sd, "drastic-nano", "savestates", "Game_0.dss")
        self.write(beside, real(3000))
        self.write(dss, real(70000))
        env = {"PATH": bindir + os.pathsep + os.environ["PATH"], "FAKE_ADB_ROOT": dev}
        old = {k: os.environ.get(k) for k in env}
        os.environ.update(env)
        try:
            code, out, err = self.run_tool("states", "gamma")
            self.assertEqual(code, 0, err)
            self.assertIn("States: 2 new", out)
            kept = os.path.join(self.hub, "states", "gamma", "sdcard", "drastic-nano", "savestates", "Game_0.dss")
            self.assertEqual(self.read(kept), self.read(dss))
            saved = self.read(dss)
            os.remove(dss)
            code, out, err = self.run_tool("states", "gamma", "--restore", "-y")
            self.assertEqual(code, 0, err)
            self.assertIn("1 copied back", out)
            self.assertEqual(self.read(dss), saved)
        finally:
            for k, v in old.items():
                if v is None:
                    os.environ.pop(k, None)
                else:
                    os.environ[k] = v


class Games(Cards):
    def test_games_lists_saves_sync_and_states(self):
        self.write(os.path.join(self.stock, "save_nnddss", "backup", GAME + ".dsv"), real() + footer(8192))
        self.write(os.path.join(self.stock, "save_nnddss", "savestates", GAME + "_0.dss"), real(3000))
        self.write(os.path.join(self.stock, "save_nnddss", "savestates", GAME + "_0.bmp"), real(300))
        self.write(os.path.join(self.stock, "save_nnddss", "savestates", GAME + "_1.dss"), real(3000))
        self.write(os.path.join(self.stock, "saves_RA", "Roms", "GBA", "Emerald.srm"), real(131072))
        self.write(os.path.join(self.stock, "states_RA", "Roms", "GBA", "Emerald.state1"), real(3000))
        self.write(os.path.join(self.stock, "states_RA", "Roms", "N64", "Mupen64Plus-Next", "Mario 64.state"),
                   real(3000))
        self.run_tool("sync", "stock", self.stock, "-y", "--stock-nds-dir", "save_nnddss/backup")
        self.sync("banana")
        code, out, _ = self.run_tool("games")
        self.assertEqual(code, 0)
        nds = next(ln for ln in out.splitlines() if ln.startswith("nds") and "White Version 2" in ln)
        self.assertIn("8.0 KiB", nds)
        self.assertIn("banana, stock", nds)
        self.assertIn("stock 2", nds)                    # two .dss, the .bmp not counted
        gba = next(ln for ln in out.splitlines() if ln.startswith("gba") and "Emerald" in ln)
        self.assertIn("128 KiB", gba)
        self.assertIn("stock 1", gba)
        n64 = next(ln for ln in out.splitlines() if ln.startswith("n64") and "Mario 64" in ln)
        self.assertIn(" - ", n64)                          # states only, no save
        self.assertIn("3 game(s): 2 with a save in the hub, 1 with states only", out)
        _, out, _ = self.run_tool("games", "emerald")
        self.assertIn("1 game(s)", out)
        _, out, _ = self.run_tool("games", "--system", "ds")
        self.assertIn("1 game(s)", out)

    def test_state_names(self):
        self.assertEqual(rs.state_game("save_nnddss/savestates/Game_0.dss"), ("nds", "Game"))
        self.assertIsNone(rs.state_game("save_nnddss/savestates/Game_0.bmp"))
        self.assertEqual(rs.state_game("states_RA/Roms/GBA/Emerald.state.auto"), ("gba", "Emerald"))
        self.assertEqual(rs.state_game("states/nds/Game.ml1"), ("nds", "Game"))
        self.assertEqual(rs.state_game("drastic/savestates/Game.resume.dss"), ("nds", "Game"))
        self.assertEqual(rs.state_game(".config/ppsspp/PSP/PPSSPP_STATE/ULUS10041_1.00_0.ppst"), ("psp", "ULUS10041"))
        self.assertEqual(rs.state_game("states/Game.state2"), (None, "Game"))


if __name__ == "__main__":
    unittest.main(verbosity=2)
