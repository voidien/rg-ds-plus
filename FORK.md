# rg-ds-plus: the fork

The owner's OS for the Anbernic RG DS Plus: a soft fork of [BananaLinux (BananaOS)](https://github.com/JorreFog/BananaLinux),
started from upstream `main` at `5412309` (BananaOS 0.5.3.6, 2026-11-17). The root of this repository is BananaOS's
tree with its full history. `research/` holds the earlier research on the stock firmware, and `fork/` holds the
fork's own tools. Agents: read `CLAUDE.md`.

## One-time setup: Forgejo first, GitHub as its mirror

The repository is on GitHub now (`voidien/rg-ds-plus`, default branch still `ccr-ebbfc43c-hv0vmb`; `main` is
this branch). To make Forgejo the main home:

1. Forgejo: **New migration → GitHub**, URL `https://github.com/voidien/rg-ds-plus`. It must **not** be a mirror (a pull
   mirror is read-only). Bring all branches. Then set the default branch to `main`.
2. Forgejo: repository **Settings → Repository → Push mirrors**: `https://github.com/voidien/rg-ds-plus.git`, a GitHub
   token with `repo` scope, and tick "sync when commits are pushed".
3. GitHub: set the default branch to `main`. In **Settings → Actions**, either turn Actions off or leave them on:
   BananaOS's `ci.yml` runs its checks for free on a public repository, but its `pages.yml` will fail, since Pages
   isn't set up.
4. From then on, push only to Forgejo. A Forgejo push mirror runs `git push --mirror`, which **deletes every GitHub
   branch that isn't on Forgejo**. That includes branches that cloud Claude sessions push to GitHub (`ccr-*`).
   Run agents on the Arch PC against Forgejo. If a cloud session does push to GitHub, pull its branch into Forgejo
   before the mirror's next sync. The old `ccr-*` branches can be deleted once `main` has everything.

On the Arch PC:

```sh
git clone <forgejo>/voidien/rg-ds-plus.git && cd rg-ds-plus
git remote add upstream https://github.com/JorreFog/BananaLinux.git
git config remote.upstream.tagOpt --no-tags      # our tags stay ours
git fetch upstream
```

## Syncing a BananaOS release

```sh
git fetch upstream
git switch -c sync/0.5.4 main
git merge upstream/main            # or a release: git fetch upstream tag v0.5.4 && git merge v0.5.4
# conflicts can only be in the upstream files listed below; resolve, then run the gates in CLAUDE.md
git push -u origin sync/0.5.4      # PR into main on Forgejo
```

Upstream's `main` is usually the latest release plus README changes. Its `build/*` branches are betas in progress,
so merge those only on purpose.

### What we changed in BananaOS's own files

Keep this list current. It shows what to look at when a sync conflicts. To see every change against upstream:
`git diff $(git merge-base main upstream/main) main --stat -- . ':!research' ':!fork' ':!CLAUDE.md' ':!FORK.md'`

| File | Change | Why |
|---|---|---|
| `system/rootfs/usr/libexec/banana/run-nds` | one line before the `exec`: `stock-saves start "$1" $$` | DS saves synced with a stock card |
| `system/rootfs/etc/init.d/rcK` | one line after bananad stops: `stock-saves pending` | the same, at shutdown |
| `system/rootfs/usr/libexec/banana/nds-saves` | a DeSmuME `.dsv`'s raw save is everything before its last 122 bytes; the footer's padded-size field isn't read | bug fix: a damaged field either added up to 82 bytes of footer text to the save or cut it short (upstream still has it at `5412309`) |

## Building (Arch)

```sh
sudo pacman -S --needed base-devel bc bison flex openssl libelf unzip rsync cpio wget file python swig gnutls
make rgds-plus      # output/rgds-plus/images/banana-rgds-plus.img.gz and the .update.tar beside it
```

The first build downloads Buildroot 2026.02.3 and everything it builds. Expect an hour or more and tens of GB.
BananaOS's own CI builds on Ubuntu 24.04. If a host tool fails to build with Arch's newer compiler, build in an
Ubuntu 24.04 container with the same packages as `.github/workflows/ci.yml`'s `image` job. Buildroot refuses to run
as root inside a container unless you set `FORCE_UNSAFE_CONFIGURE=1`.

The menu and its tests, with no image build: `make ui && make test`. On Arch that needs `freetype2 libdrm alsa-lib
zlib imagemagick aarch64-linux-gnu-gcc curl libssh2 openssl cmake`.

## Putting a test build on the handheld

Copy `output/rgds-plus/images/banana-rgds-plus-<version>.update.tar` into `banana/updates/` on the card, then go
to Settings › System › Updates › Update. It installs into the card's other system slot. If the build misbehaves,
Settings › System › Previous version gets the last one back after a restart. Logs are in `banana/logs/` on the
card. **Before installing any build of this fork, do CLAUDE.md lane 1.** Otherwise the Update page offers
upstream BananaOS releases as "updates".

## Baselines

Fill these in on your own unit before agents start optimising, and re-measure the same way after each change that
claims to be faster.

| What | How | BananaOS 0.5.3.6 | Stock |
|---|---|---|---|
| Power button to menu | stopwatch, 3 runs, median | | |
| Kernel start to menu | boot log in `banana/logs/` | | — |
| DS game start to first frame | stopwatch (pick 3 games, always the same ones) | | |
| DS fps / CPU % / temperature | BananaDS's FPS counter, 10 min of the same 3 games | | |
| Battery drain while asleep | % lost over 8 h with the lid shut | | |
| Sleep/resume | 20 lid closes during a game: how many came back cleanly | | |

## Saves with the stock OS

- **On the handheld (`stock-saves`).** Put the stock OS's card in the second slot. That can be a two-card setup's games
  card or the stock system card itself. Before a DS game starts, its save is synced both ways, and again once the
  game ends. Games that ended with no stock card in get synced at the next shutdown with the card in. Replaced
  files go to `banana/stock-saves/backups/`, and the log is `banana/logs/stock-saves.log`. `stock_saves = off` in
  `banana/settings.conf` turns it off. NNDDSS keeps its saves as `save_nnddss/backup/<game>.dsv` on the stock card
  (DraStic's layout, with DeSmuME's footer); `stock_nds_dir = <folder>` names another folder. DS only, for now.
- **On the PC (`fork/tools/rgds-saves.py`).** Syncs stock, BananaOS and GammaOS cards through a hub folder, and covers
  RetroArch systems and PSP too. Every sync also backs up that OS's save states to `<hub>/states/` (copy only, earlier
  versions kept, nothing deleted); `states <os> --restore` puts back what a card is missing, and `games` lists every
  game with its save, last sync and states. Run `fork/tools/rgds-saves.py --help` for details.

On the PC, name the folder once: `rgds-saves.py sync stock <card> --stock-nds-dir save_nnddss/backup` (it is
remembered). Older DraStic-style folders on the card (`save_nds/backup`, `Roms/NDS/backup`) are not synced. The first
time a game that had no save on stock gets one written there, check that it loads in NNDDSS (NNDDSS's own files
carry the footer, a new one doesn't).
