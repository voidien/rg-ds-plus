# Handoff: rg-ds-plus

State as of 2026-11-29. Written for the next agent picking up this repo.

> **Later on 2026-11-29 the repository became the OS itself.** BananaLinux's tree, with its history, is now at the
> root (branch `main`), and everything below moved under `research/` unchanged. Paths in this file are relative to
> `research/`. For the fork, start with `/CLAUDE.md` and `/FORK.md`. The branch notes in "Repo and GitHub state"
> describe the repository before that move. Added since: `research/tools/dtcompare.py` and `fdt.py` (stock vs
> BananaOS device trees), `fork/tools/rgds-saves.py` (the owner's PC save sync), and on the device
> `system/rootfs/usr/libexec/banana/stock-saves`.

## What this repo is

Research notes and starter code for writing custom software for the **Anbernic RG DS Plus**: a
handheld with a Rockchip RK3568 chip, two stacked 4.3" 1024x768 screens (touch on the bottom one
only), 1 GB RAM, and no eMMC (it boots from microSD). So far the work is docs plus three small C
examples that drive both screens. **Nothing in this repo has been run on the real device.** Every
hardware claim comes from reading the stock firmware or other projects' source code.

The owner's goal is their own software on the device, ending with their own Buildroot image
("path b" in `docs/RESEARCH.md`). BananaLinux is the template for that.

## Repo and GitHub state

- **`ccr-ebbfc43c-hv0vmb`** is the default branch (there is no `main`). It has 5 commits, all from
  2026-10-24, all by an earlier Claude session. Latest is `c894d50`. No PRs, no issues.
- **`ccr-6627bf0a-zy8ee4`** is `c894d50` plus one commit from 2026-11-29: this file, and the doc
  corrections described below. Its GitHub copy had been deleted, and this session pushed it again.
  It is **not merged** into the default branch; open a PR only if the owner asks.
- Firmware images and anything extracted from them are deliberately left out (`.gitignore`;
  Anbernic owns them). The analysis in `docs/FINDINGS.md` can't be redone without downloading the
  stock image from Anbernic's Google Drive (sha256 values are in FINDINGS.md).

## Layout (22 files plus this one, about 1,900 lines)

| Path | What it is |
|---|---|
| `README.md` | Index and suggested next steps |
| `docs/RESEARCH.md` | Feasibility report, community projects, four development paths, open questions |
| `docs/FINDINGS.md` | Facts from the stock image: partitions, boot chain, kernel 6.1 BSP, dual-screen setup, device-tree hardware map, comparison with ROCKNIX's device tree. **The most authoritative doc.** |
| `docs/UART.md` | Checklist for finding the debug serial pads (UART2, 1.5 Mbaud, likely 3.3 V; pads not located) and reading the `Vboot=` line |
| `docs/BANANA.md` | What BananaLinux's build files show: mainline kernel 7.2.7 plus ROCKNIX patches, U-Boot 2026.01, image layout |
| `docs/DUAL_SCREEN_KMS.md` | How BananaLinux drives both panels: one CRTC per DSI connector, dumb buffers, page flips, DRM leases, sleep |
| `docs/GPU_PATH.md` | Design and test status of the GBM + EGL + GLES2 example |
| `docs/CROSS_COMPILE.md` | aarch64 cross-build setup, and how to run the examples on stock firmware or BananaLinux |
| `tools/extract_firmware.py` | Standard-library-only unpacker: reads the partition table, splits the FIT images, pulls out the kernel and its config, decompiles device trees (with `dtc`), checks for a U-Boot signature node |
| `tools/cross_build.sh` | Downloads arm64 -dev packages into a sysroot (installs nothing) and builds the examples into `build/aarch64/` |
| `examples/dualscreen/` | SDL2, one fullscreen window per display, to learn which display index is the top screen. Runs under stock Weston. |
| `examples/kms_dualscreen/` | Direct DRM/KMS, CPU-drawn dumb buffers on both panels, no compositor |
| `examples/gbm_egl_dualscreen/` | GPU path: GBM + EGL + GLES2 per panel, page-flipped. `scene.c` holds the GL drawing, kept separate so `test_scene.c` can check it headless. |
| `examples/launchers/` | `stock_dualscreen.sh` (Apps-menu launcher for the SDL2 test) and `stock_kms.sh` (stops Weston, runs a KMS example for 8 s, then **reboots**) |

## Key facts (details and sources are in the docs)

- **Top screen is `DSI-2`** (controller `fe070000`); bottom is `DSI-1` (`fe060000`), which has the
  touch controller (Goodix GT911 on I2C5 `fe5e0000`). This comes from BananaLinux's source and is
  **not yet confirmed on hardware**. All examples hard-code it, using `connector_type_id == 2`.
- Stock OS: Rockchip Buildroot SDK, Linux 6.1.141 BSP, Weston with two DRM outputs, SDL2 2.32.10
  (Wayland and KMSDRM), Mali blob for GPU, glibc 2.41.
- Boot: loader at sector 64, then U-Boot (stock 2017.09 vendor fork), then the FIT `boot` partition
  or extlinux. Secure boot is almost certainly not enforced: U-Boot's device tree has no signature
  key, and community images boot. Confirm by reading `Vboot=` over UART. Risk of bricking is low,
  since a bad image is fixed by swapping the SD card.
- When writing your own device tree, use the stock charger limits (2 A, 4.4 V, 100 mA term).

## What I re-checked today (2026-11-29) in a fresh container

- `make` in all three example directories (native x86-64, gcc 13.3): builds, **no warnings**.
- `make -C examples/gbm_egl_dualscreen test` (headless, Mesa llvmpipe): **PASS**. Seam brightness
  765/765.
- `tools/cross_build.sh`, following `docs/CROSS_COMPILE.md` step by step on Ubuntu 24.04: builds
  aarch64 `kms_dualscreen` and `gbm_egl_dualscreen`, both needing GLIBC_2.38 (stock has 2.41, so
  fine). `dualscreen` was skipped because it needs `STOCK_SDL2_DIR` (the SDL2 library from the stock
  rootfs), which isn't available here.
- `extract_firmware.py --help` and `sh -n` on all scripts: OK. I did not run the extractor
  end-to-end because no image is available.
- **Still never tested:** the DRM/GBM page-flip path (this sandbox has no `/dev/dri`), all
  launchers, and anything on the device.

To reproduce, the container needs: `apt-get install libdrm-dev libgbm-dev libegl-dev libgles-dev
libegl-mesa0 libgl1-mesa-dri libsdl2-dev gcc-aarch64-linux-gnu device-tree-compiler`, plus the
arm64 apt source from `docs/CROSS_COMPILE.md` for the cross build. A fresh container has none of
these.

## Upstream has moved since the docs were written (checked 2026-11-29)

The docs are pinned to BananaLinux `6d48eb5` (v0.4.2) and ROCKNIX `651150f`, both from
2026-10-24. Since then:

**BananaLinux (now called "BananaOS"), latest is beta 0.5.3.6 (2026-11-17), 835 commits newer:**
- Unchanged: Linux 7.2.7, Buildroot 2026.02.3, `DSI-2` as top, and the env var names
  (`DSFLIP_TOP`, `BANANADS_TOP`, `SDL_KMSDRM_FIRST`, `SDL_BANANA_PANELS/TOP`,
  `BANANA_DRM_LEASE_FD`).
- **Corrected in BANANA.md** (new "Update (2026-11-29)" section, plus inline fixes): Bluetooth is now
  enabled (`CONFIG_BT_HCIUART_RTL`; headphones tested). It has clearly booted on hardware (QA'd on both
  handhelds, reviewed on YouTube, 9.8 s to menu). Charging while off works, but there's no LED and the
  percentage reads wrong. Install is now the 0.5.0 card image followed by an over-the-air update.
- **Added to DUAL_SCREEN_KMS.md** (new "Changes since `6d48eb5`" section): `kms.cpp` gained 349 lines.
  Flips now survive EINTR, DRM master is taken back after a failed flip, leases can include a free
  overlay plane, plane `rotation` is reset to upright, and panels are powered on from `rcS`
  (`banana-ui --panels-on`). The most useful new technique is a new SDL2 patch
  (`0002-banana-zero-copy-panels.patch`): **one GBM buffer covers both panels, and each CRTC's plane
  shows its half through a source offset.** Frame time dropped from about 125 ms (GL read-back) to
  about 15 ms. `bananad.c` also gained about 1,300 lines; I didn't review those.

**ROCKNIX `distribution`, HEAD `e1ccfe5` (2026-11-28):**
- The Plus device tree now pulls in a shared `rk3568-anbernic-rg-ds.dtsi`, and there are
  Plus-specific ALSA UCM, inputplumber and wireplumber configs, so Plus support has progressed.
  Whether official Plus images are published is still unverified (open question 1).
- **Corrected in FINDINGS.md:** `constant-charge-current-max-microamp` is now **1.5 A**, not 10 A
  (the "likely incorrect" comment about 10 A is still there). Either it changed upstream or the
  earlier session misread the comment. Only the charger values and file layout were rechecked; the
  panel init sequences and GPIOs were not compared again.
- RESEARCH.md's community table and GPU_PATH.md's next steps are updated to match.

All of the above is tagged [V]/[I]/[?] in the docs and comes from reading their git trees in a
scratch directory. Nothing from upstream was built or run.

## Small code notes (not bugs on the device, but worth knowing)

- `kms_dualscreen.c` doesn't reset `p[].conn` before trying the next `/dev/dri/cardN`
  (`gbm_egl_dualscreen.c` does). This doesn't matter with one DRM card, which is the case on the
  device.
- Both KMS examples ignore the return value of `drmSetMaster`, and pick top/bottom by
  `connector_type_id` rather than by connector name.
- `stock_kms.sh` reboots on purpose at the end. Nobody has checked that `S49weston stop` actually
  releases DRM master.
- `docs/UART.md` says to save logs to `docs/logs/`, which doesn't exist yet.

## Next steps (these need the owner's hardware, so ask them)

1. Run `dualscreen` on stock firmware (Roms/APPS, then Apps menu) and read `dualscreen.log`. Does
   SDL2 see 2 displays, and which index is on top? This settles open question 4.
2. Run `kms_dualscreen`, then `gbm_egl_dualscreen`, through `stock_kms.sh`, and read their logs.
   Order and pass criteria are in `docs/CROSS_COMPILE.md`, "First-run checklist".
3. UART: find the pads and capture the stock boot log for the `Vboot=` line (`docs/UART.md`).
4. Build BananaOS (`make rgds-plus`, likely tens of GB and an hour or more), then fork it into the
   owner's own image.

Work that needs no hardware:
- Bring the examples in line with upstream's `kms.cpp` fixes: take DRM master back after a failed
  flip, and reset plane `rotation`. A signal is already harmless in the examples, because they
  `poll` in a loop.
- Try the zero-copy layout (one buffer, two plane offsets) in `gbm_egl_dualscreen` as a second mode.
- A full re-diff of ROCKNIX's Plus device tree (now split into `.dts` + `.dtsi`) against stock.
- Touch input for the bottom panel (evdev on `fe5e0000.i2c`), as listed in GPU_PATH.md.

## Conventions used in this repo

- Claims are tagged **[V]** (read directly from a file), **[I]** (inferred), **[?]** (unknown).
  Keep doing this, and say plainly what was and wasn't run.
- Plain C, `-Wall -Wextra` with no warnings. Link libraries by soname so the device's own copies
  are used. Keep GL drawing separate from the DRM setup so it stays testable headless.
- Never commit firmware or files extracted from it. Treat downloaded images as untrusted (output to
  a new empty directory).
- Third-party licences: BananaLinux code is MIT. ROCKNIX patches, device trees and the panel driver
  are GPL-2.0. Rockchip blobs are under Rockchip's binary licence. NNDDSS and DraStic are closed.
