#!/bin/sh
# (rg-ds-plus) The files for a GitHub release of this fork, from one build, checked, in a new folder: the update
# package, the card image named with the version, and SHA256SUMS-<board>.txt, which the handheld's update check needs
# beside the package (a release without it is skipped; one whose file doesn't list the package is offered, and its
# download then fails). FORK.md, "Releases".
#   fork/tools/release-files.sh [--board rgds-plus] [--images DIR] [--out DIR] [--repo DIR] [--no-git]
#     --images  the build's images folder (default <repo>/output/release-build/<version>/<board>/images: where
#               fork/tools/release-build.sh builds a release)
#     --out     a new or empty folder for the files (default <repo>/output/release/<version>; with --no-git,
#               <repo>/output/release-check/<version>)
#     --repo    the checkout whose VERSION and tag are released (default the one this script is in)
#     --no-git  skip the tag and build-record checks: any images folder is taken, an incremental build's too (the tests,
#               or a look at a build). Its files are never a release's: they go elsewhere by default, and no upload
#               steps are printed
# It checks, and stops at the first that fails (nothing is written before they all pass):
#   - VERSION is a fork version, <BananaOS version>-rgds.<n> (the update check offers only those)
#   - the tag v<version> exists, has that VERSION, is on origin (Forgejo) on the same commit, and that commit is on
#     origin's main: the push mirror copies it to GitHub, and a tag made on GitHub alone is deleted at the mirror's
#     next sync
#   - the images folder is fork/tools/release-build.sh's build of the tag's commit (its rgds-built-from), with the
#     tag's Buildroot version, and the package and the image are the ones that build made (their times within it):
#     not an incremental build, nor another commit's, nor files copied in later. (The checkout's VERSION names the
#     release; its files aren't what is released: the build was of an export of the tag.)
#   - the package is that version's and board's, and every file in it matches its sha256sums
#   - the card image is whole (gzip -t) and holds the same system as the package (its banana-root-a partition is the
#     package's rootfs.squashfs, byte for byte): an image left over from another build isn't released
set -u
die() { echo "release-files: $*" >&2; exit 1; }
export GIT_NO_REPLACE_OBJECTS=1     # (what is read is the commit's own objects, never a `git replace` of them)
. "$(dirname "$0")/release-lib.sh"
BOARD=rgds-plus IMAGES= OUT= GIT=1
REPO=$(cd "$(dirname "$0")/../.." && pwd)
while [ $# -gt 0 ]; do
    case $1 in
    --board) BOARD=${2:?}; shift ;;
    --images) IMAGES=${2:?}; shift ;;
    --out) OUT=${2:?}; shift ;;
    --repo) REPO=${2:?}; shift ;;
    --no-git) GIT= ;;
    -h|--help) sed -n '2,/^set -u/p' "$0" | sed '$d; s/^# \{0,1\}//'; exit 0 ;;
    *) die "unknown option $1 (--help)" ;;
    esac
    shift
done
case $BOARD in rgds|rgds-plus|universal) ;; *) die "no such board: $BOARD" ;; esac
V=$(fork_version "$REPO") || exit 1
TAG=v$V
IMAGES=${IMAGES:-$REPO/output/release-build/$V/$BOARD/images}
if [ -n "$GIT" ]; then OUT=${OUT:-$REPO/output/release/$V}; else OUT=${OUT:-$REPO/output/release-check/$V}; fi
[ -z "$GIT" ] || { t=$(tag_commit "$REPO" "$TAG" "$V") || exit 1; }

P=$IMAGES/banana-$BOARD-$V.update.tar
IMG=$IMAGES/banana-$BOARD.img.gz
[ -f "$P" ] || die "no $P: build the release first (fork/tools/release-build.sh), or give the board it was built for (--board)"
[ -f "$IMG" ] || die "no $IMG"
if [ -n "$GIT" ]; then
    B=$IMAGES/rgds-built-from
    [ -f "$B" ] || die "$IMAGES has no rgds-built-from: it isn't a release build (fork/tools/release-build.sh makes one)"
    bv() { sed -n "s/^$1=//p" "$B" | head -n 1; }
    [ "$(bv commit)" = "$t" ] || die "$IMAGES was built from $(bv commit), not $TAG ($t): build it with fork/tools/release-build.sh"
    [ "$(bv version)" = "$V" ] && [ "$(bv board)" = "$BOARD" ] || die "$IMAGES is a build of $(bv version) for the $(bv board)"
    want=$(git -C "$REPO" show "$t:Makefile" 2>/dev/null | sed -n 's/^BUILDROOT_VERSION *= *//p')
    [ -n "$want" ] && [ "$(bv buildroot)" = "$want" ] || die "$IMAGES was built with Buildroot '$(bv buildroot)', $TAG needs '$want'"
    s=$(bv started) e=$(bv finished)
    for n in "$s" "$e"; do case $n in ''|*[!0-9]*) die "$B is damaged: build again" ;; esac; done
    for f in "$P" "$IMG"; do
        m=$(stat -c %Y "$f")
        [ "$m" -ge "$s" ] && [ "$m" -le "$e" ] || die "$f wasn't made by that build (changed or copied in later): build again"
    done
fi
if [ -e "$OUT" ] && [ -n "$(ls -A "$OUT" 2>/dev/null)" ]; then
    die "$OUT isn't empty: nothing is written over (an earlier run's files? delete the folder, or give another --out)"
fi
PN=banana-$BOARD-$V.update.tar IN=banana-$BOARD-$V.img.gz SUMS=SHA256SUMS-$BOARD.txt

W=$(mktemp -d) || die "no temporary folder"
trap 'rm -rf "$W"' EXIT
tar -xf "$P" -C "$W" || die "$P can't be unpacked"
D=$W/banana-$BOARD-$V.update
[ -d "$D" ] || die "$P has no banana-$BOARD-$V.update folder"
[ "$(cat "$D/VERSION" 2>/dev/null)" = "$V" ] || die "the package says it is version '$(cat "$D/VERSION" 2>/dev/null)', not $V"
[ "$(cat "$D/board" 2>/dev/null)" = "$BOARD" ] || die "the package is for '$(cat "$D/board" 2>/dev/null)', not $BOARD"
for f in Image rootfs.squashfs; do grep -Eq "^[0-9a-f]{64} [ *]$f\$" "$D/sha256sums" 2>/dev/null || die "the package's sha256sums doesn't list $f"; done
grep -Eq '^[0-9a-f]{64} [ *][^/]*\.dtb$' "$D/sha256sums" || die "the package's sha256sums lists no device tree"
(cd "$D" && sha256sum -c --quiet sha256sums) > "$W/sums.out" 2>&1 || die "the package is damaged: $(tr '\n' ' ' < "$W/sums.out")"

gzip -t "$IMG" 2>/dev/null || die "$IMG is damaged (cut short?): gzip -t fails"
# the image's banana-root-a: GPT entry 2 (U-Boot isn't in the table), its first LBA at 1152 + 32, its name at 1152 + 56
gunzip -c "$IMG" 2>/dev/null | head -c 2048 > "$W/gpt" || true
[ "$(dd if="$W/gpt" bs=1 skip=512 count=8 2>/dev/null)" = "EFI PART" ] || die "$IMG has no GPT"
name=$(dd if="$W/gpt" bs=1 skip=1208 count=72 2>/dev/null | tr -d '\000')
[ "$name" = banana-root-a ] || die "$IMG's second partition is '$name', not banana-root-a"
lba=$(od -An -tu8 -j 1184 -N 8 "$W/gpt" | tr -d ' ')
size=$(wc -c < "$D/rootfs.squashfs" | tr -d ' ')
root=$(sed -n 's/^\([0-9a-f]\{64\}\) [ *]rootfs\.squashfs$/\1/p' "$D/sha256sums")
img_root=$(gunzip -c "$IMG" 2>/dev/null | tail -c +$((lba * 512 + 1)) | head -c "$size" | sha256sum | cut -d' ' -f1)
[ "$img_root" = "$root" ] || die "$IMG holds another system than the package (another build's image?): build again"

# from here on, a run that stops takes away what it wrote (OUT held nothing of anyone's: checked above)
made=; [ -d "$OUT" ] || made=1
whole=
trap 'rm -rf "$W"; [ -n "$whole" ] || { rm -f "$OUT/$PN.new" "$OUT/$IN.new" "$OUT/$SUMS.new" "$OUT/$PN" "$OUT/$IN" "$OUT/$SUMS"; [ -z "$made" ] || rmdir "$OUT" 2>/dev/null; }' EXIT
mkdir -p "$OUT" || die "can't make $OUT"
cp "$P" "$OUT/$PN.new" && mv "$OUT/$PN.new" "$OUT/$PN" || die "can't write $OUT/$PN"
cp "$IMG" "$OUT/$IN.new" && mv "$OUT/$IN.new" "$OUT/$IN" || die "can't write $OUT/$IN"
# (the sums are of the copies, so the copies are first compared with what was checked above)
cmp -s "$P" "$OUT/$PN" && cmp -s "$IMG" "$OUT/$IN" || die "the copies in $OUT differ from the build's: the disk?"
(cd "$OUT" && sha256sum "$PN" "$IN" > "$SUMS.new" && mv "$SUMS.new" "$SUMS") || die "can't write $OUT/$SUMS"
whole=1

if [ -z "$GIT" ]; then
    cat <<EOF
Not a release (--no-git: neither the tag nor the build was checked). The files are in $OUT, for a look only:
  $PN  ($(wc -c < "$OUT/$PN" | tr -d ' ') bytes)
  $IN
  $SUMS
EOF
    exit 0
fi
cat <<EOF
Release $TAG: the files are in $OUT
  $PN  ($(wc -c < "$OUT/$PN" | tr -d ' ') bytes)
  $IN
  $SUMS
On GitHub (github.com/voidien/rg-ds-plus/releases/new), once the mirror has copied $TAG there:
  1. Choose the existing tag $TAG (never "create new tag": the mirror would delete it, and the release with it
     would turn into a draft, which is never offered).
  2. Title: rg-ds-plus $V. The notes' first paragraph is what the handheld shows, as plain text: about four lines
     of it fit on the Update page (the check keeps 400 characters).
  3. Upload the three files above, names unchanged.
  4. Tick "Set as a pre-release" for a test build. Handhelds are offered pre-releases unless Settings > System >
     Updates > Test versions is "Left out" (it is "Included" by default). Publish (not a draft).
EOF
