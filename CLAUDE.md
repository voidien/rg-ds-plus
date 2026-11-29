# rg-ds-plus: instructions for agents

This repository is the owner's operating system for the **Anbernic RG DS Plus** (RK3568, two 1024x768 DSI
panels, microSD boot). It is a **soft fork of BananaLinux (BananaOS)**: BananaOS's tree sits at the root with its
full git history, so upstream releases merge in (process in `FORK.md`). The owner's earlier research is under
`research/`, and the fork's own tools are under `fork/`. Builds and agent runs happen on the owner's Arch Linux PC.

Read first: `FORK.md` (remotes, syncing upstream, building, installing a test build, baselines),
`research/docs/FINDINGS.md` (what the stock firmware does: the reference for hardware facts), `docs/ARCHITECTURE.md`
(how BananaOS boots, updates and lays out the card), `research/HANDOFF.md` (state of the research work).

## Goals, in the owner's words

1. Faster boot and menu.
2. Better emulator performance (speed, heat).
3. Reliable sleep, battery and lid.
4. DS saves that work when swapping between this OS and the stock firmware.

Every change says which goal it serves and how it was measured or tested. "Faster" needs a number from the
owner's device, taken the same way before and after (see Baselines in `FORK.md`).

## Where things go

- **Fork-owned files** (no merge conflicts with upstream, ever): `CLAUDE.md`, `FORK.md`, `research/`, `fork/`,
  and any new file anywhere, e.g. `system/rootfs/usr/libexec/banana/stock-saves`, `system/tests/stock-saves-test.sh`.
  Prefer a new file over an edit to an upstream one.
- **Upstream files**: edit only when there's no other way, keep the edit small, mark it with a `(rg-ds-plus)`
  comment, and make it its own commit so it can be dropped or re-applied when syncing. The current list is in
  `FORK.md` ("What we changed in BananaOS's own files"); keep it up to date in the same PR.
- **A bug fix in upstream code** is its own commit, and its message says whether upstream still has the bug ("Upstream
  has the same line (checked at <sha>)"), so the owner can choose to send it back.

## Rules

- `origin` is the owner's Forgejo. GitHub is a **push mirror** of it: never push to GitHub directly, since the
  mirror's next sync deletes any branch that isn't on Forgejo. `upstream` is `https://github.com/JorreFog/BananaLinux`,
  fetched with `--no-tags`. Never rewrite history that is already on `main`.
- Work on a branch, open a PR on Forgejo. A **separate reviewer agent** reviews every PR. It never reviews its own
  work, and it re-runs the gates below rather than trusting the PR's description.
- Commit messages follow BananaOS's style: the subject says what changed in behaviour; the body says why, and what was
  and wasn't tested. End with the attribution lines the session gives you.
- **Never commit** firmware images, anything extracted from them (stock binaries, blobs, device trees), ROMs, BIOS
  files or saves. Anbernic owns the stock files, and NNDDSS and DraStic are closed source. Keep stock images and
  extractions outside the repo (e.g. `~/rgds-stock/`). Treat them as untrusted: write output to a new, empty
  directory and run Python on them with `python3 -I`. Facts learned from them (a voltage, a timing, a path) are
  fine to write down, with where they came from.
- In `research/` docs, tag claims **[V]** (read directly from a file), **[I]** (inferred) or **[?]** (unknown). Say plainly what
  was run and what wasn't. Nothing counts as working on the device until the owner has run it there.
- Saves are the owner's data. Code that writes saves never deletes one without a copy, checks every write's size, and
  replaces files whole (write beside, then rename). It comes with a test that uses made-up cards.

## Gates before a PR merges

Run what the change touches, and paste the results into the PR:

| Change touches | Run |
|---|---|
| anything | `for f in system/rootfs/etc/init.d/* system/rootfs/usr/bin/* system/rootfs/usr/libexec/banana/* system/rootfs/etc/banana/sleep.d/* buildroot/board/rgds/*.sh tools/*.sh; do case "$(head -n1 "$f")" in '#!'*python*) continue;; esac; sh -n "$f" \|\| echo "$f"; done` |
| `ui/` | `make test`; `make fuzz` when a reader of card files changed |
| launchers, saves | `sh system/tests/launchers-test.sh`; `sh system/tests/stock-saves-test.sh` and `SH="busybox ash" busybox ash system/tests/stock-saves-test.sh` |
| `system/bananad/` | `make -C system/bananad CFLAGS="-O2 -Werror"`; `sudo system/bananad/tests/sleep-test.sh` |
| `fork/tools/rgds-saves.py` | `python3 -I fork/tools/tests/test_rgds_saves.py` |
| the image (init, packages, update) | `make rgds-plus`, then `tools/qemu-boot.sh` |
| kernel, device tree, power, audio, display | all of the above, plus the **hardware checklist** below |

**Hardware checklist.** A PR that can only be proven on the device gets the label `needs-hardware` and a numbered
list of steps for the owner: what to install, what to do, what to look at, which log files to send back
(`banana/logs/` on the card). It isn't merged until the owner reports the results in the PR.

## Lanes

One agent per lane at a time. Each lane's first PR is a measurement or a reproduction, not a fix.

1. **Release plumbing (do this first).** `system/rootfs/usr/libexec/banana/update` checks
   `api.github.com/repos/JorreFog/BananaLinux/releases` (`FEED=` line). A build of this OS would offer to "update"
   itself to upstream BananaOS. Point the feed at the owner's own releases (or switch the check off) before any
   build is installed. Decide this with the owner, together with how versions are named (`VERSION` is upstream's).
2. **Saves.** `stock-saves` (on the device) and `fork/tools/rgds-saves.py` (on the PC). The open question is where NNDDSS
   keeps its DS saves, and in what format. Find it from the stock image's vendor and rootfs partitions
   (`research/tools/extract_firmware.py IMG OUT --partition vendor --partition rootfs`, then
   `research/tools/stock_survey.py SURVEY OUT/rootfs.img OUT/vendor.img`: its "NNDDSS" sections), or from one
   in-game save the owner makes on stock (`rgds-saves.py scan stock` prints the folder). Then make it the
   default in `stock-saves`. After that: the GBA and other RetroArch systems (stock's `saves_RA/Roms/<SYS>/`).
3. **Stock reference.** Run `research/tools/dtcompare.py` on the stock device tree (`boot_fdt.bin` from
   `extract_firmware.py`) and BananaOS's (`output/rgds-plus/images/*.dtb`, or the `.update.tar`). Write up every
   difference that matters in `research/docs/STOCK-VS-BANANA.md`, each one marked as a candidate fix or an
   intentional difference. Also compare the kernel configs (stock's `kernel.config` vs `buildroot/board/rgds/linux-*`).
4. **Boot.** Measure first (`banana/logs/` boot log, `initcall_debug`, a stopwatch for power-to-menu). Then work on the
   kernel config, built-in vs module, rcS ordering, U-Boot.
5. **Emulators and heat.** BananaDS's governor and per-game clocks, the CPU and GPU clock steps (from lane 3), and
   thermal trips. Measure fps, CPU use and temperature per game with the same games each time.
6. **Power.** bananad's sleep, lid and battery guard, and the rk817 gauge patches, compared with what stock does
   (stock's scripts are in its rootfs and vendor partitions).
7. **Bug hunt.** Fuzz harnesses (`ui/fuzz/`), ASan/UBSan builds of `ui/` and `system/bananad`, static analysis,
   and shell launchers run against made-up cards. Every finding is reproduced in a test before it is fixed. Bugs
   that could lose saves come first.
