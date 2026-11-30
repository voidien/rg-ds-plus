#!/bin/sh
# (rg-ds-plus) A release's build: the tag's commit, exported from git, built from nothing in an output folder of its
# own, with a record of what was built, which fork/tools/release-files.sh requires. FORK.md, "Releases".
#   fork/tools/release-build.sh [--board rgds-plus] [--out DIR] [--repo DIR] [--no-git]
#     --out     a new or empty folder for the build (default <repo>/output/release-build/<version>)
#     --repo    the repository (default the one this script is in). Its VERSION names the release: v<VERSION> is built
#     --no-git  build HEAD's commit, with no tag checks (the tests)
# What is built is the tag's commit and nothing else: `git archive` puts it in <out>/src, and the Buildroot is the tag's
# BUILDROOT_VERSION, exported the same way from the shared clone (<repo>/.buildroot, or BUILDROOT_DIR) into
# <out>/buildroot. Each export is checked against its commit's files (git's replace refs aren't followed). The build
# reads its sources from those two folders, so neither the checkout's own files (changed, new or ignored) nor the
# Buildroot clone's (what it has checked out, its changes, its other files) can get in, even if they change while it
# runs, and both can be used meanwhile (this step only: steps 4 and 5 run the checkout's tools). git's search for a
# repository stops at <out> during the build, so Buildroot doesn't take the checkout's commit for the build's. Nor can
# what an incremental build in output/<board> carries: Buildroot copies ui/ and system/bananad/ once per folder,
# applies patches once, and keeps files deleted from system/rootfs/ in its target/. The exception is the downloads.
# The build gets a downloads folder of its own, <out>/dl: hard links to the files of the shared one (copies across
# filesystems), the clone's dl/ or BR2_DL_DIR (a relative one is the clone's, as for make), which it never changes, so
# other builds can use it meanwhile. Left out: Buildroot's git caches (dl/<package>/git) and their notes (git.readme),
# which it writes in place; its lock files, which, linked, would be the same locks as other builds'; and RetroArch's RGUI
# fonts (dl/retroarch/bitmap*.bin), whose names don't change with their pin: the build fetches its tag's. Buildroot checks a download only against its package's .hash; the kernel, U-Boot and
# 21 of BananaOS's own packages have none, so theirs are built as found. FORK.md, step 3, says which other downloads
# are named by a tag alone, and when to delete them from the shared folder.
# The compiler cache (~/.buildroot-ccache) is shared too:
# on the owner's PC a build took 29 to 42 minutes in five runs, and 13 GB (the first build there, about 80 minutes).
# The folder can be deleted once the release is uploaded.
# Before building: VERSION is a fork version and the tag v<version> exists, has that VERSION, is on origin on the same
# commit, and that commit is on origin's main; the Buildroot clone has the tag's BUILDROOT_VERSION as a tag. After:
# <out>/<board>/images/rgds-built-from says commit=, version=, board=, buildroot=, started=, finished= (seconds).
# (The tests set RELEASE_MAKE to a stand-in for make.)
set -u
die() { echo "release-build: $*" >&2; exit 1; }
export GIT_NO_REPLACE_OBJECTS=1     # (what is read is the commit's own objects, never a `git replace` of them)
. "$(dirname "$0")/release-lib.sh"
BOARD=rgds-plus OUT= GIT=1
REPO=$(cd "$(dirname "$0")/../.." && pwd)
while [ $# -gt 0 ]; do
    case $1 in
    --board) BOARD=${2:?}; shift ;;
    --out) OUT=${2:?}; shift ;;
    --repo) REPO=${2:?}; shift ;;
    --no-git) GIT= ;;
    -h|--help) sed -n '2,/^set -u/p' "$0" | sed '$d; s/^# \{0,1\}//'; exit 0 ;;
    *) die "unknown option $1 (--help)" ;;
    esac
    shift
done
case $BOARD in rgds|rgds-plus|universal) ;; *) die "no such board: $BOARD" ;; esac
REPO=$(cd "$REPO" && pwd) || die "no such folder: $REPO"
V=$(fork_version "$REPO") || exit 1
TAG=v$V
if [ -n "$GIT" ]; then C=$(tag_commit "$REPO" "$TAG" "$V") || exit 1
else C=$(git -C "$REPO" rev-parse -q --verify HEAD) || die "$REPO isn't a git repository"; fi
# the Buildroot: the tag's own BUILDROOT_VERSION (its Makefile's), taken as a tag from the shared clone, whatever the
# clone has checked out
BR=${BUILDROOT_DIR:-$REPO/.buildroot}
case $BR in /*) ;; *) BR=$PWD/$BR ;; esac
want=$(git -C "$REPO" show "$C:Makefile" 2>/dev/null | sed -n 's/^BUILDROOT_VERSION *= *//p')
[ -n "$want" ] || die "the Makefile at $C names no BUILDROOT_VERSION"
if [ ! -e "$BR/.git" ]; then
    [ -n "$(ls -A "$BR" 2>/dev/null)" ] &&
        die "$BR isn't a git clone of Buildroot (a release takes the tag $want out of one): clone one into a new folder, git clone --depth 1 --branch $want https://github.com/buildroot/buildroot <folder>, and set BUILDROOT_DIR to it"
    die "no Buildroot clone in $BR: git clone --depth 1 --branch $want https://github.com/buildroot/buildroot $BR"
fi
BC=$(git --git-dir="$BR/.git" rev-parse -q --verify "refs/tags/$want^{commit}") ||
    die "the Buildroot clone in $BR has no tag $want: git -C $BR fetch --depth 1 origin tag $want (what it has checked out stays)"
G=$(git -C "$REPO" rev-parse --absolute-git-dir) || die "$REPO isn't a git repository"
OUT=${OUT:-$REPO/output/release-build/$V}
if [ -e "$OUT" ] && [ -n "$(ls -A "$OUT" 2>/dev/null)" ]; then
    die "$OUT isn't empty: a release is built from nothing (delete it, or give another --out)"
fi
mkdir -p "$OUT" && OUT=$(cd "$OUT" && pwd) || die "can't make $OUT"

export_tree "$G" "$C" "$OUT/src"
[ "$(cat "$OUT/src/VERSION")" = "$V" ] || die "the export's VERSION isn't $V"
export_tree "$BR/.git" "$BC" "$OUT/buildroot"
DL=${BR2_DL_DIR:-$BR/dl}
case $DL in /*) ;; *) DL=$BR/$DL ;; esac     # (relative: the clone's, as Buildroot reads it for make in the checkout)
# the build's own downloads: the shared files as hard links (cpio copies across filesystems), but for git caches and
# their notes, lock files, and RetroArch's RGUI fonts (named without their pin: fetched for the tag's
# RETROARCH_ASSETS_VERSION). cpio's complaints (one per file it copies rather than links) are shown only if it fails;
# it is tried twice, since a download another build renames or removes at that moment makes it fail.
fill() {
    (cd "$DL" && find . -path './*/git' -prune -o -type f ! -name .lock ! -name git.readme ! -path './retroarch/bitmap*.bin' \
        -print | cpio -pdlm --quiet "$OUT/dl") 2> "$OUT/dl.err"
}
mkdir "$OUT/dl" || die "can't make $OUT/dl"
if [ -d "$DL" ]; then
    fill || { rm -rf "$OUT/dl" && mkdir "$OUT/dl" && fill; } ||
        { cat "$OUT/dl.err" >&2; die "can't fill $OUT/dl from $DL (hard links or copies)"; }
    rm -f "$OUT/dl.err"
fi
started=$(date +%s)
BR2_DL_DIR=$OUT/dl GIT_CEILING_DIRECTORIES=$OUT \
    ${RELEASE_MAKE:-make} -C "$OUT/src" OUT="$OUT" BUILDROOT_DIR="$OUT/buildroot" "$BOARD" ||
    die "the build failed (its output is above)"
finished=$(date +%s)
I=$OUT/$BOARD/images
[ -f "$I/banana-$BOARD-$V.update.tar" ] || die "the build made no $I/banana-$BOARD-$V.update.tar"
printf 'commit=%s\nversion=%s\nboard=%s\nbuildroot=%s\nstarted=%s\nfinished=%s\n' "$C" "$V" "$BOARD" "$want" "$started" "$finished" > "$I/rgds-built-from.new" &&
    mv "$I/rgds-built-from.new" "$I/rgds-built-from" || die "can't write $I/rgds-built-from"
b=; [ "$BOARD" = rgds-plus ] || b=" --board $BOARD"
if [ -z "$GIT" ]; then
    cat <<EOF
Built HEAD ($C) from nothing in $OUT ($(( (finished - started) / 60 )) min): not a release (--no-git: no tag was
checked). To look at it:
  tools/qemu-boot.sh $I/banana-$BOARD.img.gz $OUT/qemu
  fork/tools/release-files.sh --no-git$b --images $I
EOF
    exit 0
fi
cat <<EOF
Built $TAG ($C) from nothing in $OUT ($(( (finished - started) / 60 )) min).
Next (FORK.md, "Making a release"):
  tools/qemu-boot.sh $I/banana-$BOARD.img.gz $OUT/qemu
  fork/tools/release-files.sh$b --images $I
EOF
