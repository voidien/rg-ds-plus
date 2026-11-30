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
# conflicts can only be in the upstream files listed below, and in CLAUDE.md (below); resolve, run the gates
git push -u origin sync/0.5.4      # PR into main on Forgejo
```

`VERSION` conflicts whenever upstream changed it (every release does), on purpose. Resolve it to the new BananaOS
release number with `-rgds.<n>` (Releases, below): `-rgds.1` when that number is new to the fork (`0.5.4-rgds.1`), or
the next `<n>` when it isn't. A `build/*` beta's `0.5.4-beta.2` is synced as `0.5.4-rgds.<n>` (the number alone), so
the final 0.5.4 synced later goes on counting. When it doesn't conflict, check it by hand all the same.

`CLAUDE.md` conflicts (add/add) at the first sync that brings upstream's own `CLAUDE.md` (it is on `build/0.5.4` and
later), and again (modify/modify) at every later sync where upstream changed theirs. Each time keep ours
(`git checkout --ours CLAUDE.md && git add CLAUDE.md`), and keep theirs beside it if it's useful:
`git show MERGE_HEAD:CLAUDE.md > docs/UPSTREAM-CLAUDE.md`.

When a sync changes `BUILDROOT_VERSION` (in the top `Makefile`), move the shared Buildroot to it before building
(the Makefile clones it only when `.buildroot` is missing):
`git -C .buildroot fetch --depth 1 origin tag <version> && git -C .buildroot checkout -q <version>` (its downloads,
`dl/`, stay; step 3 of Making a release says when to delete RetroArch's RGUI fonts and the four downloads named by
their tag alone). Then build `output/rgds-plus` from nothing, since Buildroot doesn't rebuild what the old version
built:
`rm -rf output/rgds-plus && make rgds-plus` (not `make clean`: it deletes all of `output/`, release builds and release
files too). A release build needs only the tag in `.buildroot` (the fetch above): it copies that version out
whatever `.buildroot` has checked out, so a release of an older tag still builds with that tag's Buildroot.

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
| `VERSION` | `0.5.3.6-rgds.1`: the fork's version, `<BananaOS version>-rgds.<n>` (no `(rg-ds-plus)` mark: the file is read whole, into `/etc/banana/version` and the package's name) | the handheld tells the fork's releases from BananaOS's by it (Releases, below). Conflicts whenever upstream changed it: see the sync section for the number to take |
| `system/rootfs/usr/libexec/banana/update` | a failed check carries over the last answer (the Update row's offer) only when this version found it, and `download` refuses an answer another version wrote; the version is compared as a check writes it (`CUR`, 0 with no version file) | bug fix: after an update, the first failed check offered what the version before had found (the version just installed, or an older one; on a card coming from BananaOS, BananaOS itself). Upstream still has it at `5412309`, `build/0.5.4` `d93a9c4` and `build/0.5.4.1` `cd7ad8c`. Its commit ("update: a failed check no longer offers what the version before the update found") is self-contained: it applies to upstream's script as it is |
| `tools/qemu-boot.sh` | upstream's `012c4a88`, cherry-picked unchanged as its own commit (no `(rg-ds-plus)` mark, on purpose: upstream's text merges cleanly): the key sequences for Settings as they are (Shut down under Y, Updates first in System) | the image gate (CLAUDE.md) stopped at the first shutdown, on `main` as on upstream's `main`. `012c4a88` is on `build/0.5.4`, so the sync that brings it merges cleanly; drop this row then |
| `system/rootfs/usr/libexec/banana/update` | `FEED=` is `voidien/rg-ds-plus`'s releases, and a list another version fetched is asked for again; `BETA_FEED=` empty, so there is no beta channel (`beta-login` and `beta-on` refuse, and a beta password a card kept from BananaOS has its channel marked off in `banana/updates/.channel`, as `beta-off` does); while a `-rgds.<n>` version runs, a release counts only if its package's version is one too (`skipped_not_rgds=` in `.check`), and `download` fetches no other package | a build of this fork never offers BananaOS as an "update" |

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
zlib imagemagick aarch64-linux-gnu-gcc curl libssh2 openssl cmake`. With Arch's OpenSSL 4 (2026-11), `make ui` stops at
`banana-bshare` (`ui/src/bshare.cpp:194`: `X509_get_subject_name` returns a const pointer now) after building
`banana-ui`, so `make test` doesn't start. `banana-ui`'s own tests (`ui/tests/ota.sh` and the like) run all the same.
The image build is not affected: it uses Buildroot's OpenSSL.

For `ui/tests/ota.sh` and the other tests that need only `banana-ui`, `make -C ui host` builds just that.

The gates in CLAUDE.md also need `busybox` (`SH="busybox ash" ...`) and, for `tools/qemu-boot.sh`, `qemu-system-aarch64
qemu-img qemu-hw-display-virtio-gpu qemu-hw-display-virtio-gpu-pci mtools` (Arch ships QEMU's virtio GPU apart).
Give `qemu-boot.sh` an output folder under `output/`: git ignores it, and QEMU's monitor socket path (inside it) must
stay under 108 bytes. A passing run's last line starts "qemu boot test: 48 passed, 0 failed" (the folder follows). A
run that fails part-way can leave its VM running (the script stops only its subshell):
`pkill -f '^qemu-system-aarch64 .* -kernel <its output folder, absolute>/Image '` stops that VM and nothing else.

## Putting a test build on the handheld

Copy `output/rgds-plus/images/banana-rgds-plus-<version>.update.tar` into `banana/updates/` on the card, then go
to Settings › System › Updates › Update. It installs into the card's other system slot. If the build misbehaves,
Settings › System › Updates › Previous version gets the last one back after a restart. Logs are in `banana/logs/` on
the card. Don't install a build whose version has no `-rgds.` in it. Builds from before lane 1 ask BananaOS's releases,
and their Update page offers upstream BananaOS as an "update".

## Releases

**Versions** are `<the BananaOS release number it is based on>-rgds.<n>`, e.g. `0.5.3.6-rgds.1`, in `VERSION`. `<n>` goes
up by one each release, and starts again at 1 when a sync brings a release number new to the fork (`0.5.4-rgds.1`;
see the sync section for a beta followed by its release). The newest is the one
with the newest BananaOS part, then the highest `<n>` (`0.5.3.6-rgds.10` after `-rgds.9`). Nothing else goes after the
number: `0.5.4-rgds.1-rc.1` is never offered. A skipped `<n>` is fine (a tag that never got its release, say). That
order is the update check's. The other readers of the version
(`/etc/banana/version`) see it their own way, and none of them is changed:
- The home screen's note beside the logo (`ui/src/main.cpp`) shows the stage (`/etc/banana/stage`, "Beta") and the
  version up to its first `-`: a fork build reads "BETA 0.5.3.6", as BananaOS 0.5.3.6 does. The whole version is on
  Settings › System › Updates › Update ("Running 0.5.3.6-rgds.1, slot a") and in Credits.
- `/etc/os-release` (written by `post-build.sh`) says `NAME=BananaOS`, `VERSION="0.5.3.6-rgds.1"` and BananaOS's
  `HOME_URL`.
- Settings › System › Updates › Update's X (remove the packages not newer than this version) ranks `-rgds.<n>` as a
  pre-release of its base and weighs the numbers after the `-`. On `0.5.3.6-rgds.<n>` it keeps a BananaOS `0.5.3.6`
  package (as newer), and a `0.5.3.6-beta.<m>` package only while m > n (on `-rgds.1`, `-beta.2` stays and `-beta.1`
  goes). Move a package kept as the way back out of `banana/updates/` before pressing X.
- The Store's `requires.bananaos` check (from BananaOS's live catalog) reads every number in it: `0.5.3.6-rgds.1` is
  0.5.3.6.1. On a three-part base, `0.5.4-rgds.2` reads as 0.5.4.2, so an app that needs BananaOS 0.5.4.1 or 0.5.4.2
  is let in. Look at this after a sync to a three-part version.

**What the handheld does.** Settings › System › Updates › Update › Check for updates asks
`api.github.com/repos/voidien/rg-ds-plus/releases` (no token: the repository must stay public; GitHub allows 60 such
requests an hour per address). While a fork version runs, a release counts only when its package's version is one too,
so a BananaOS release (`0.5.4`, `0.5.4-beta.1`) is never offered, whichever feed it is on. As before, it takes the
newest release that has `banana-rgds-plus-<version>.update.tar` and `SHA256SUMS-rgds-plus.txt`, never a draft, and a
pre-release unless Settings › System › Updates › Test versions is "Left out" (it is "Included" by default). Download
checks the package's SHA-256 against that file, and Install checks every file inside against the package's own
`sha256sums`. What a BananaOS version's update check left on the card is never offered either: its last answer isn't
carried over by the fork's first failed check, and its cached release list is asked for again. Packages in
`banana/updates/` are another matter: one copied there by hand, or one BananaOS's own Download left there, is still
listed (A installs it) whatever it is, and X keeps a BananaOS one of the same base as newer (Versions, above). That
is the way back to upstream BananaOS, should you want it; otherwise delete it with Y.

**No beta channel.** BananaOS's is its own server's test builds; the fork's test builds are GitHub pre-releases instead.
The Update page's Beta channel row is BananaOS's, unchanged (the owner's choice): its help still names
bananaos-cfw.dev, and A opens the password keyboard, but START is answered "The password couldn't be checked: this
build has no beta channel (its updates are rg-ds-plus releases from GitHub)", and the password goes nowhere. A beta
password a card kept from BananaOS stays on it, unused. The script marks that channel off in `banana/updates/.channel`
whenever it runs, and the file is on the card, so a BananaOS booted from the same card afterwards (Previous version)
finds its beta channel off, the password kept, until A is pressed there.

**Making a release** (for `0.5.3.6-rgds.2`):

1. On a branch, set `VERSION` to `0.5.3.6-rgds.2` and merge it on Forgejo as any PR.
2. On the Arch PC, tag the merged commit (it must be on Forgejo's `main`: the tools check) and push the tag **to Forgejo**:
   `git switch main && git pull && git tag -a v0.5.3.6-rgds.2 -m "rg-ds-plus 0.5.3.6-rgds.2" && git push origin v0.5.3.6-rgds.2`.
   Never make the tag on GitHub (its release page offers to). The push mirror deletes every ref that isn't on Forgejo,
   so the tag would be gone at the next sync, and a release whose tag is gone turns into a draft, which is never offered.
3. `fork/tools/release-build.sh` builds the tag from nothing in `output/release-build/0.5.3.6-rgds.2/`. `VERSION` in the
   checkout names it. It refuses unless `VERSION` has the fork's form and `v0.5.3.6-rgds.2` has that `VERSION`, is on
   Forgejo on the same commit, and that commit is on Forgejo's `main`; and unless the shared Buildroot clone
   (`.buildroot`) has the tag's `BUILDROOT_VERSION` as a tag (the sync section says how to fetch another). It exports
   the tag's commit (`git archive`, into the folder's `src/`) and that Buildroot version (into `buildroot/`), checks
   each export against its commit's files (git's replace refs aren't followed), and takes its sources from those
   alone. So nothing else in the checkout or in `.buildroot` can get in (changes, files of their own, another version
   checked out, even while it runs), and both can be used meanwhile, with one exception: the downloads. The build gets
   a downloads folder of its own (`dl/` in the build folder): hard links to the files in `.buildroot/dl` (copies
   across filesystems), which it never changes, so other builds can run meanwhile. Buildroot checks a download only
   against its package's `.hash`, and the kernel, U-Boot and 21 of BananaOS's own packages (BananaDS, RetroArch, the
   libretro cores and others) have none, so theirs are built as found: never put or change anything in `.buildroot/dl`
   by hand, but for what follows. Buildroot never fetches a file again while one of its name is there, and some names
   don't change with what they pin. RetroArch's RGUI fonts (`dl/retroarch/bitmap*.bin`, pinned by
   `RETROARCH_ASSETS_VERSION`) are left out of the build's folder, so a release fetches its tag's; for builds in the
   checkout, delete them from `.buildroot/dl` before any build whose tree has another `RETROARCH_ASSETS_VERSION` than
   the one they were fetched for: the first build after a PR or a sync changes it, and any later build of a tree that
   still has the old one. Four downloads are named by their tag alone, not by where they come from: the kernel's
   (`dl/linux/v<tag>.tar.gz`), U-Boot's (`dl/uboot/v<tag>.tar.gz`), RetroArch's
   (`dl/retroarch/retroarch-<tag>.tar.gz`) and libudev-zero's (`dl/libudev-zero/libudev-zero-<version>.tar.gz`); the
   other packages without a `.hash` are pinned to a commit, which their names carry. Delete one of those four from
   `.buildroot/dl` before any build whose tree names another site for it than the one its file came from: the first
   build after a PR or a sync moves it, and any later build of a tree that still names the old site. (Buildroot's git
   caches, `dl/<package>/git`, and their notes, `git.readme`, aren't linked, since it writes them in place; nor are
   its lock files, which, linked, would be the same locks as other builds'.) It records what it built
   (`rgds-built-from` in the images folder). A release is never the incremental build in `output/rgds-plus`:
   Buildroot copies `ui/` and `system/bananad/` once per output folder, applies patches once, and keeps files deleted
   from `system/rootfs/`, so that build can hold what the sources no longer say. It shares the compiler cache too: on
   the owner's PC it took 29 to 42 minutes in five runs, and 13 GB (2026-11-29 and 30; the first build there took about
   80 minutes). The folder can go once the release is uploaded.

   Steps 4 and 5 run the checkout's own tools and read its `VERSION`: run them from `main` with `VERSION` still the
   release's and `tools/` and `fork/tools/` as committed. Don't `make clean` (it deletes all of `output/`: this build,
   and step 5's files).
4. Boot it: `tools/qemu-boot.sh output/release-build/0.5.3.6-rgds.2/rgds-plus/images/banana-rgds-plus.img.gz
   output/release-build/0.5.3.6-rgds.2/qemu`. Its last line must start "qemu boot test: 48 passed, 0 failed". It boots
   the card image (the first boot, a DS and a GBA game, BananaDS), installs an update package it makes from the card's
   own slot a (the same system as the release's package: step 5 checks that), boots it, goes back with Previous
   version, and shuts down from the settings four times, with two restarts.
5. `fork/tools/release-files.sh` gathers the files into `output/release/0.5.3.6-rgds.2/`. It checks the tag as step 3
   did, that the images are `release-build.sh`'s build of the tag's commit and weren't changed since, that the package
   is that version's and whole, and that the card image is whole and holds the same system as the package. The files:
   - `banana-rgds-plus-0.5.3.6-rgds.2.update.tar` (as built): what the handheld downloads
   - `banana-rgds-plus-0.5.3.6-rgds.2.img.gz` (the build's `banana-rgds-plus.img.gz`, renamed): for a new card
   - `SHA256SUMS-rgds-plus.txt`: both files' SHA-256. A release without it is skipped by the check, and one whose file
     doesn't list the package is offered but its download fails

   (`release-files.sh --no-git` takes any images folder, an incremental build's too, for a look: it checks neither the
   tag nor the build, writes into `output/release-check/<version>/`, and its files are never uploaded.)
6. Wait until the tag is on GitHub (`github.com/voidien/rg-ds-plus/tags`). The mirror syncs on a push. Otherwise use
   Forgejo › Settings › Repository › Push mirrors › Synchronize now.
7. GitHub › Releases › Draft a new release: **choose the existing tag**, title `rg-ds-plus 0.5.3.6-rgds.2`. The notes'
   first paragraph is what the handheld shows, as plain text: about four lines of it fit on the Update page (about 200
   characters; the check keeps 400). Upload the three files with their names unchanged. Tick "Set as a pre-release"
   for a test build. Publish.
8. Check: `curl -s https://api.github.com/repos/voidien/rg-ds-plus/releases | grep browser_download_url` lists the three
   files, and a handheld on an older fork version offers it. Then `output/release-build/0.5.3.6-rgds.2/` can be deleted.
   Keep `output/release/0.5.3.6-rgds.2/`: it is the only copy of the release's files besides GitHub's (move it out of
   `output/` before a `make clean`).

If step 3, 4 or 5 fails because of the sources, don't move the tag. Fix it in a PR that also sets the next `<n>`
(`0.5.3.6-rgds.3`), and start again at step 1. The pushed tag stays without a release, so no handheld is ever offered
it, and the skipped `<n>` does no harm. Delete the failed version's `output/release-build/<version>/` (about 13 GB):
nothing reuses or removes it. A build that failed for another reason (the network, the disk) is run again after its
folder is deleted.

A tag on the wrong commit (the tools refuse it before building: its `VERSION` isn't the release's, or the commit isn't
on Forgejo's `main`): while no GitHub release uses it, move it to the merged commit,
`git tag -f -a v0.5.3.6-rgds.2 -m "rg-ds-plus 0.5.3.6-rgds.2" <merged commit> && git push -f origin v0.5.3.6-rgds.2`
(the push mirror moves GitHub's copy too). Once a release uses it, leave it, and release the next `<n>` from step 1.

A release found bad after it was published: on GitHub, delete the release (the tag stays, and its files are in
`output/release/<version>/` if kept as step 8 says), or make it a draft again from the PC with
`gh release edit v<version> --draft -R voidien/rg-ds-plus`. Either way it is no longer offered. A handheld that
already found it goes on offering it until a check gets GitHub's answer again (a failed check keeps the last answer,
and one within 5 minutes of the last list reuses that list), though its download fails meanwhile. One that downloaded
it keeps it in `banana/updates/`: delete it there with Y. Then release the fix as the next `<n>`, never the same
version again.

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
