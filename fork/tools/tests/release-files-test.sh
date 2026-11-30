#!/bin/sh
# (rg-ds-plus) fork/tools/release-build.sh and release-files.sh against made-up builds (fake-build.py, and a stand-in
# for make that writes one) and a made-up repository with its own "origin" and Buildroot clone. release-build.sh: its
# refusals before building (a version not the fork's, an unknown board or option, the tag missing, not pushed, on a
# commit with another VERSION or not on origin's main (a branch's, or local main's unpushed), no Buildroot clone, a
# Buildroot that isn't one, or a clone without the tag's version, a folder not empty), an export that fails or isn't the
# commit's files (attributes and filters from outside the commit: the repository's info/attributes,
# ~/.config/git/attributes, a smudge filter, core.autocrlf, tar.umask; the Buildroot clone's too), with --no-git a
# VERSION that isn't HEAD's, downloads that can't be linked or copied, a build that fails or makes no package (no
# record); that it builds the tag's commit alone (not a later commit, nor changed, new or ignored files, nor a change
# during the build, nor the checkout's git) with the tag's own Buildroot version, copied from the clone (not what the
# clone has checked out, its changes, files of its own or ones git ignores, nor a change to it during the build, nor a
# tree replaced with git replace) and the clone's downloads, linked into a folder of the build's own without git caches
# and their notes, lock files or RetroArch's RGUI fonts, and left as they were (not even written in place), the linking
# tried again once if it fails, its complaints shown only then (a relative BR2_DL_DIR is the clone's); that the export
# check takes file names starting with - or " and ones with backslashes or spaces; that the refusals name the command to
# run, and --no-git and another board print the right next steps; that origin's main moving on is fine, that a relative
# BUILDROOT_DIR is the one used, and that its record brackets the build. release-files.sh: the files and their
# SHA256SUMS, and its refusals (a version not the fork's; a package of another version or board, one whose sha256sums
# leaves a file out or doesn't match, one whose tar ends in junk; an unknown option; an image cut short, another
# build's, without a GPT header or laid out otherwise; a folder not empty; the tag missing, not pushed, moved; a build
# that isn't release-build.sh's of the tag's commit, a record of another version, board or Buildroot (the tag's, not the
# checkout's) or damaged, files changed since; a copy of the package or the image that comes out wrong, SHA256SUMS that
# can't be written), with nothing left behind when it refuses or fails; --no-git's files never where a release's go. And
# FORK.md's layout end to end: both tools run from the repository with no options, into its ignored output/.
#   sh fork/tools/tests/release-files-test.sh
cd "$(dirname "$0")/../../.." || exit 1
R=$PWD
TOOL=$R/fork/tools/release-files.sh
FAKE=$R/fork/tools/tests/fake-build.py
T=$(mktemp -d)
trap 'rm -rf "$T"' EXIT
trap 'exit 1' INT TERM HUP
# (the stand-in make's switches and the tools' own variables come from this test alone)
unset BUILDROOT_DIR BR2_DL_DIR RELEASE_MAKE MAKE_TOUCH MAKE_FAIL MAKE_NOPKG MAKE_SLOW
passed=0 failed=0
check() { if [ "$1" = "$2" ]; then passed=$((passed + 1)); echo "  ok: $3"; else failed=$((failed + 1)); echo "  FAIL: $3 (got '$1', want '$2')"; fi; }
# git here is the test's alone: no signing, no hooks, no user config of this machine's (nor its ~/.config/git ignore and
# attributes files, which git reads with no config at all), and never the repository this runs from (a hook or
# `git rebase -x` sets GIT_DIR and the like: the test's commits and tags would land there)
unset GIT_DIR GIT_WORK_TREE GIT_INDEX_FILE GIT_COMMON_DIR GIT_OBJECT_DIRECTORY GIT_ALTERNATE_OBJECT_DIRECTORIES GIT_NAMESPACE GIT_PREFIX GIT_CEILING_DIRECTORIES \
    GIT_CONFIG_PARAMETERS GIT_CONFIG_COUNT GIT_TEMPLATE_DIR GIT_NO_REPLACE_OBJECTS GIT_REPLACE_REF_BASE GIT_CONFIG
export GIT_CONFIG_GLOBAL=/dev/null GIT_CONFIG_NOSYSTEM=1 GIT_AUTHOR_NAME=t GIT_AUTHOR_EMAIL=t@example.invalid \
    GIT_COMMITTER_NAME=t GIT_COMMITTER_EMAIL=t@example.invalid XDG_CONFIG_HOME=$T/xdg
mkdir -p "$T/xdg"
V=0.5.3.6-rgds.1
# repo <version>: a fresh checkout ($T/repo) with VERSION (and, as BananaOS has, a script and a link to a path that is
# only there on the handheld), and an empty bare origin ($T/origin.git)
repo() {
    rm -rf "$T/repo" "$T/origin.git"
    git init -q -b main "$T/repo" && git init -q --bare "$T/origin.git"
    printf '%s\n' "$1" > "$T/repo/VERSION"; echo notes > "$T/repo/README"; echo 'BUILDROOT_VERSION = 2026.02.3' > "$T/repo/Makefile"
    printf '#!/bin/sh\n' > "$T/repo/run.sh"; chmod +x "$T/repo/run.sh"; ln -s /run/banana/x "$T/repo/link"
    git -C "$T/repo" add VERSION README Makefile run.sh link && git -C "$T/repo" commit -qm "version $1"
    git -C "$T/repo" remote add origin "$T/origin.git"
    [ "$(git -C "$T/repo" rev-parse --absolute-git-dir)" = "$T/repo/.git" ] || { echo "release-files: the test's repository isn't its own"; exit 1; }
}
# fakebr <dir> <tag>...: a stand-in for a Buildroot clone with those releases, each a commit whose Makefile says
# "buildroot <tag>", tagged; the last is checked out (in $T/br, another version than the tag's)
fakebr() { _b=$1; shift; rm -rf "$_b"; git init -q "$_b" || return 1; for _t in "$@"; do echo "buildroot $_t" > "$_b/Makefile"; git -C "$_b" add Makefile && git -C "$_b" commit -qm "$_t" && git -C "$_b" tag "$_t"; done; }
fakebr "$T/br" 2026.02.3 2026.08.1; fakebr "$T/br-old" 2026.02.2
# build <version> [fake-build options]: a fresh images folder ($T/img)
build() { rm -rf "$T/img"; v=$1; shift; python3 -I "$FAKE" "$T/img" "${B:-rgds-plus}" "$v" "$@"; }
rel() { rm -rf "$T/out"; sh "$TOOL" --repo "$T/repo" --images "$T/img" --out "$T/out" "$@" > "$T/stdout" 2> "$T/stderr"; }
# a stand-in for `make -C <src> OUT=<out> BUILDROOT_DIR=<dir> <board>`: fake-build.py's images in <out>/<board>/images,
# beside them what the build saw (files.txt: <src>'s files; README.built: its README; git.txt: a git repository seen
# from <src>; buildroot.txt: BUILDROOT_DIR; brfiles.txt, brmake.txt, brgit.txt: its files, its Makefile, a git
# repository seen from it; dl.txt: BR2_DL_DIR; dlseen.txt: the files in it). It then writes foo/git.readme there in
# place, as Buildroot's git backend does.
# MAKE_TOUCH: a file it writes meanwhile (a change to the checkout during the build); MAKE_FAIL: it fails; MAKE_NOPKG:
# it makes no package
cat > "$T/fakemake.sh" <<EOF
while [ \$# -gt 0 ]; do case \$1 in -C) src=\$2; shift ;; OUT=*) out=\${1#OUT=} ;; BUILDROOT_DIR=*) br=\${1#BUILDROOT_DIR=} ;; *) board=\$1 ;; esac; shift; done
echo called >> "$T/make.log"
[ -z "\${MAKE_TOUCH:-}" ] || echo x > "\$MAKE_TOUCH"
[ -z "\${MAKE_SLOW:-}" ] || { date +%s > "\$out/make-started"; sleep 1.2; }
[ -z "\${MAKE_FAIL:-}" ] || exit 2
python3 -I "$FAKE" "\$out/\$board/images" "\$board" "\$(cat "\$src/VERSION")"
(cd "\$src" && find . -type f | LC_ALL=C sort) > "\$out/\$board/images/files.txt"
cp "\$src/README" "\$out/\$board/images/README.built"; echo "\$br" > "\$out/\$board/images/buildroot.txt"
git -C "\$src" rev-parse --absolute-git-dir > "\$out/\$board/images/git.txt" 2>/dev/null || echo none > "\$out/\$board/images/git.txt"
(cd "\$br" && find . -type f | LC_ALL=C sort) > "\$out/\$board/images/brfiles.txt"; cat "\$br/Makefile" > "\$out/\$board/images/brmake.txt"
git -C "\$br" rev-parse --absolute-git-dir > "\$out/\$board/images/brgit.txt" 2>/dev/null || echo none > "\$out/\$board/images/brgit.txt"
echo "\${BR2_DL_DIR:-}" > "\$out/\$board/images/dl.txt"
(cd "\${BR2_DL_DIR:-/nonexistent}" 2>/dev/null && find . -type f | LC_ALL=C sort | tr '\n' ' ') > "\$out/\$board/images/dlseen.txt"
[ ! -d "\${BR2_DL_DIR:-/nonexistent}/foo" ] || echo written > "\$BR2_DL_DIR/foo/git.readme"     # (as Buildroot's git backend, in place)
[ -z "\${MAKE_NOPKG:-}" ] || rm -f "\$out/\$board/images/"*.update.tar
EOF
# rb [options]: release-build.sh into $T/rb; relb [options]: release-files.sh on that build
rb() { rm -rf "$T/rb"; : > "$T/make.log"; BUILDROOT_DIR=${RB_BR:-$T/br} RELEASE_MAKE="sh $T/fakemake.sh" sh "$R/fork/tools/release-build.sh" --repo "$T/repo" --out "$T/rb" "$@" > "$T/stdout" 2> "$T/stderr"; }
relb() { rm -rf "$T/out"; sh "$TOOL" --repo "$T/repo" --images "$T/rb/rgds-plus/images" --out "$T/out" "$@" > "$T/stdout" 2> "$T/stderr"; }
made() { grep -c called "$T/make.log"; }
rec() { sed -n "s/^$1=//p" "$T/rb/rgds-plus/images/rgds-built-from" 2>/dev/null; }
err() { grep -c -- "$1" "$T/stderr"; }
nout() { find "$T/out" -type f 2>/dev/null | wc -l | tr -d ' '; }

echo "a good build: the three files, named for the release, and their sums"
repo $V; build $V
rel --no-git; check "$?" 0 "exit 0"
P=banana-rgds-plus-$V.update.tar I=banana-rgds-plus-$V.img.gz
check "$(cd "$T/out" && ls | LC_ALL=C sort | tr '\n' ' ')" "SHA256SUMS-rgds-plus.txt $I $P " "the package, the image with its version, SHA256SUMS-rgds-plus.txt"
check "$(cd "$T/out" && sha256sum -c --quiet SHA256SUMS-rgds-plus.txt > /dev/null 2>&1 && echo good)" good "SHA256SUMS checks out"
check "$(awk '{ print $2 }' "$T/out/SHA256SUMS-rgds-plus.txt" | tr '\n' ' ')" "$P $I " "it lists the files by their names alone (what the handheld's script looks for)"
check "$(cmp -s "$T/img/$P" "$T/out/$P" && cmp -s "$T/img/banana-rgds-plus.img.gz" "$T/out/$I" && echo same)" same "the copies are the build's, byte for byte"
check "$(grep -c "^Not a release (--no-git" "$T/stdout") $(grep -c 'Choose the existing tag' "$T/stdout")" "1 0" "--no-git: it says the files aren't a release, and prints no upload steps"

echo "refused, with nothing written"
repo 0.5.3.6; build 0.5.3.6
rel --no-git; check "$? $(err 'not a fork version') $(nout)" "1 1 0" "VERSION is a BananaOS version (0.5.3.6)"
repo 0.5.3.6-rgds; build 0.5.3.6-rgds
rel --no-git; check "$? $(err 'not a fork version') $(nout)" "1 1 0" "VERSION has no fork number (0.5.3.6-rgds)"
repo 0.5.3.6-rgds.1-rc.1; build 0.5.3.6-rgds.1-rc.1
rel --no-git; check "$? $(err 'not a fork version') $(nout)" "1 1 0" "VERSION has more after the fork number"
repo $V; rm -rf "$T/img"; mkdir -p "$T/img"
rel --no-git; check "$? $(grep -c -F 'build the release first (fork/tools/release-build.sh), or give the board it was built for (--board)' "$T/stderr") $(nout)" "1 1 0" "no package of this version: refused, the tool to build it with named"
build 0.5.3.6-rgds.0; mv "$T/img/banana-rgds-plus-0.5.3.6-rgds.0.update.tar" "$T/img/$P"
rel --no-git; check "$? $(err 'has no banana-rgds-plus-'"$V"'.update folder') $(nout)" "1 1 0" "another version's package renamed"
build $V --inner-version 0.5.3.6-rgds.0
rel --no-git; check "$? $(err "says it is version '0.5.3.6-rgds.0'") $(nout)" "1 1 0" "the package's VERSION is another"
build $V --damaged
rel --no-git; check "$? $(err 'the package is damaged') $(nout)" "1 1 0" "a file in the package doesn't match its sha256sums"
build $V --inner-board rgds
rel --no-git; check "$? $(err "the package is for 'rgds', not rgds-plus") $(nout)" "1 1 0" "the package's board is another"
build $V --sums-without Image
rel --no-git; check "$? $(err "doesn't list Image") $(nout)" "1 1 0" "sha256sums leaves the kernel out"
build $V --sums-without rootfs.squashfs
rel --no-git; check "$? $(err "doesn't list rootfs.squashfs") $(nout)" "1 1 0" "sha256sums leaves the root out"
build $V --sums-without rk3568-anbernic-rg-ds-plus.dtb
rel --no-git; check "$? $(err 'lists no device tree') $(nout)" "1 1 0" "sha256sums leaves the device tree out"
build $V; head -c 20000 "$T/img/banana-rgds-plus.img.gz" > "$T/cut"; mv "$T/cut" "$T/img/banana-rgds-plus.img.gz"
rel --no-git; check "$? $(err 'gzip -t fails') $(nout)" "1 1 0" "an image cut short"
build $V --other-image
rel --no-git; check "$? $(err 'holds another system') $(nout)" "1 1 0" "the image is another build's"
build $V --gpt-signature 'NOT GPT!'
rel --no-git; check "$? $(err 'has no GPT') $(nout)" "1 1 0" "an image whose GPT header is wrong (its entries right): refused, nothing taken"
build $V --part-name banana-data
rel --no-git; check "$? $(err "second partition is 'banana-data'") $(nout)" "1 1 0" "the image isn't laid out as Banana's"
build $V; rm "$T/img/banana-rgds-plus.img.gz"
rel --no-git; check "$? $(err 'no .*banana-rgds-plus.img.gz') $(nout)" "1 1 0" "no image"
build $V; rm -rf "$T/out"; mkdir -p "$T/out"; echo mine > "$T/out/notes.txt"
sh "$TOOL" --repo "$T/repo" --images "$T/img" --out "$T/out" --no-git > /dev/null 2> "$T/stderr"
check "$? $(err "isn't empty") $(ls "$T/out" | tr '\n' ' ')$(cat "$T/out/notes.txt")" "1 1 notes.txt mine" "a folder that isn't empty is left as it was"
rm -rf "$T/out"; mkdir -p "$T/out"
sh "$TOOL" --repo "$T/repo" --images "$T/img" --out "$T/out" --no-git > /dev/null 2>&1
check "$? $(nout)" "0 3" "an empty folder that is there already is used"
rel --no-git --board rgds; check "$? $(err 'no .*banana-rgds-0') $(err 'give the board it was built for (--board)') $(nout)" "1 1 1 0" "--board rgds on an RG DS Plus build: no RG DS package, nothing taken, --board named"
build $V; python3 -I -c 'import sys, tarfile; p = sys.argv[1]; t = tarfile.open(p); m = t.getmembers()[-1]; end = m.offset_data + (m.size + 511) // 512 * 512; t.close(); f = open(p, "r+b"); f.seek(end); f.write(b"junk" * 128)' "$T/img/$P"
rel --no-git; check "$? $(err "can't be unpacked") $(nout)" "1 1 0" "a package whose tar ends in junk (every file in it fine): refused, nothing taken"
rel --no-git --ouput "$T/elsewhere"; check "$? $(err 'unknown option --ouput') $(nout)" "1 1 0" "an unknown option (a typo): refused, nothing taken"

echo "release-build.sh: what it checks before building"
repo 0.5.3.6; rb; check "$? $(err 'not a fork version') $(made)" "1 1 0" "VERSION a BananaOS version: refused, nothing built"
repo 0.5.3.6-rgds; rb; check "$? $(err 'not a fork version') $(made)" "1 1 0" "VERSION without a fork number: refused, nothing built"
repo $V
rb --board clean; check "$? $(err 'no such board') $(made)" "1 1 0" "an unknown board: refused, nothing built"
rb --ouput "$T/elsewhere"; check "$? $(err 'unknown option --ouput') $(made)" "1 1 0" "an unknown option (a typo): refused, nothing built"
rb; check "$? $(err "there is no tag v$V") $(grep -c -F "git tag -a v$V -m 'rg-ds-plus $V' <commit> && git push origin v$V" "$T/stderr") $(made)" "1 1 1 0" "no tag: refused, the tag and push to make named, nothing built"
git -C "$T/repo" tag -a "v$V" -m "rg-ds-plus $V"
rb; check "$? $(err "isn't on origin yet") $(grep -c -F "git push origin v$V" "$T/stderr") $(made)" "1 1 1 0" "the tag not on origin: refused, the push named, nothing built"
git -C "$T/repo" push -q origin main "v$V"
# a tag made on the wrong commit: VERSION there is another
git -C "$T/repo" tag -a v0.5.3.6-rgds.2 -m wrong; git -C "$T/repo" push -q origin v0.5.3.6-rgds.2; echo 0.5.3.6-rgds.2 > "$T/repo/VERSION"
rb; check "$? $(err "VERSION at v0.5.3.6-rgds.2 is '$V'") $(err 'FORK.md, Making a release: a tag on the wrong commit') $(made)" "1 1 1 0" "a tag on a commit with another VERSION: refused, FORK.md's recovery named, nothing built"
git -C "$T/repo" checkout -q VERSION
mkdir -p "$T/rb"; echo mine > "$T/rb/keep"
: > "$T/make.log"; BUILDROOT_DIR=$T/br RELEASE_MAKE="sh $T/fakemake.sh" sh "$R/fork/tools/release-build.sh" --repo "$T/repo" --out "$T/rb" > /dev/null 2> "$T/stderr"
check "$? $(err "isn't empty") $(made) $(cat "$T/rb/keep")" "1 1 0 mine" "a build folder that isn't empty: refused, left as it was"
MAKE_FAIL=1 rb; check "$? $(err 'the build failed') $(rec commit)" "1 1 " "a failed build: no record"
MAKE_NOPKG=1 rb; check "$? $(err 'the build made no') $(rec commit)" "1 1 " "a build that made no package: no record"
RB_BR=$T/br-old rb; check "$? $(err 'has no tag 2026.02.3') $(grep -c -F "git -C $T/br-old fetch --depth 1 origin tag 2026.02.3" "$T/stderr") $(made) $([ -e "$T/rb" ] && echo written)" "1 1 1 0 " "a Buildroot clone without the tag's version: refused, the fetch in that clone named, nothing written or built"
RB_BR=$T/none rb
check "$? $(grep -c -F "no Buildroot clone in $T/none: git clone --depth 1 --branch 2026.02.3 https://github.com/buildroot/buildroot $T/none" "$T/stderr") $(made)" "1 1 0" "no Buildroot clone: refused, the clone to make named, nothing built"
mkdir -p "$T/plain"; echo buildroot > "$T/plain/Makefile"
RB_BR=$T/plain rb; check "$? $(grep -c -F "$T/plain isn't a git clone of Buildroot" "$T/stderr") $(grep -c -F 'clone one into a new folder, git clone --depth 1 --branch 2026.02.3 https://github.com/buildroot/buildroot <folder>, and set BUILDROOT_DIR to it' "$T/stderr") $(made)" "1 1 1 0" "a Buildroot that isn't a git clone (a release tarball): refused, a clone into a new folder named, nothing built"
# a tag pushed on a commit that isn't on origin's main (a branch's, unreviewed)
git -C "$T/repo" switch -q -c side; echo side >> "$T/repo/README"; git -C "$T/repo" commit -qam side
git -C "$T/repo" tag -f -a "v$V" -m side > /dev/null; git -C "$T/repo" push -q -f origin "v$V"
rb; check "$? $(err "isn't on origin's main") $(err 'FORK.md, Making a release: a tag on the wrong commit') $(made)" "1 1 1 0" "a tag on a commit not on origin's main: refused, FORK.md's recovery named, nothing built"
git -C "$T/repo" switch -q main; git -C "$T/repo" tag -f -a "v$V" -m "rg-ds-plus $V" main > /dev/null; git -C "$T/repo" push -q -f origin "v$V"
# a tag on a commit of local main that was never pushed
pushed=$(git -C "$T/repo" rev-parse main); echo local >> "$T/repo/README"; git -C "$T/repo" commit -qam unpushed
git -C "$T/repo" tag -f -a "v$V" -m unpushed main > /dev/null; git -C "$T/repo" push -q -f origin "v$V"
rb; check "$? $(err "isn't on origin's main") $(made)" "1 1 0" "a tag on local main's unpushed commit: refused, nothing built"
git -C "$T/repo" reset -q --hard "$pushed"; git -C "$T/repo" tag -f -a "v$V" -m "rg-ds-plus $V" main > /dev/null; git -C "$T/repo" push -q -f origin "v$V"
# origin's main moves on after the tag (another PR merged): fine, and fetched to be sure
git clone -q -b main "$T/origin.git" "$T/other"; echo next >> "$T/other/README"; git -C "$T/other" commit -qam next; git -C "$T/other" push -q origin main
next=$(git -C "$T/other" rev-parse HEAD); rm -rf "$T/other"
rb; check "$? $(rec commit) $(git -C "$T/repo" cat-file -t "$next" 2>/dev/null)" "0 $pushed commit" "origin's main moved on since the tag: built, origin's main fetched"
# a git archive that fails after writing a whole tar (tar alone would take it)
mkdir -p "$T/failgit"; printf '#!/bin/sh
%s "$@"; rc=$?
case " $* " in *" archive "*) exit 128 ;; esac
exit $rc
' "$(command -v git)" > "$T/failgit/git"; chmod +x "$T/failgit/git"
PATH=$T/failgit:$PATH rb; check "$? $(err "can't export") $(made) $(rec commit)" "1 1 0 " "a git archive that fails after a whole tar: no build, no record"
# an export that fails (a blob of the tag's missing from the repository)
cp -a "$T/repo" "$T/repo.good"
b=$(git -C "$T/repo" rev-parse "v$V:README"); rm -f "$T/repo/.git/objects/$(echo "$b" | cut -c1-2)/$(echo "$b" | cut -c3-)"
rb; check "$? $(err "can't export") $(made) $(rec commit)" "1 1 0 " "an export that fails: no build, no record"
rm -rf "$T/repo"; mv "$T/repo.good" "$T/repo"
# git archive applies attributes and filters from outside the commit: the export is then not the commit's files
xp() { rb; check "$? $(err "isn't the commit's files") $(made) $(rec commit)" "1 1 0 " "$1: refused, nothing built"; }
printf 'README export-ignore\n' > "$T/repo/.git/info/attributes"; xp "the checkout's info/attributes leaves a file out"
rm -f "$T/repo/.git/info/attributes"
mkdir -p "$T/xdg/git"; printf 'README export-ignore\n' > "$T/xdg/git/attributes"; xp "the user's ~/.config/git/attributes leaves a file out"
rm -rf "$T/xdg/git"
printf 'README filter=up\n' > "$T/repo/.git/info/attributes"; git -C "$T/repo" config filter.up.smudge 'tr a-z A-Z'
xp "a smudge filter changes a file"
rm -f "$T/repo/.git/info/attributes"; git -C "$T/repo" config --unset filter.up.smudge
git -C "$T/repo" config core.autocrlf true; xp "core.autocrlf changes the line ends"
git -C "$T/repo" config --unset core.autocrlf
git -C "$T/repo" config tar.umask 0111; xp "tar.umask takes the script's executable bit away"
git -C "$T/repo" config --unset tar.umask
printf 'link export-ignore\n' > "$T/repo/.git/info/attributes"; xp "the checkout's info/attributes leaves a link out"
rm -f "$T/repo/.git/info/attributes"
printf 'Makefile export-ignore\n' > "$T/br/.git/info/attributes"; xp "the Buildroot clone's info/attributes leaves a file out"
rm -f "$T/br/.git/info/attributes"

echo "release-lib.sh's export_tree: names git allows"
# a file whose name starts with - or ", files with a backslash (back\tslash, executable, and no\tx) and a link with one
# (ln\tk), one with a space, and a link named with a -
# (hash-object would unquote a path starting with ", readlink would take one starting with - for an option, an echo that
# expands escapes, as dash's does, would turn \t into a tab: export_tree runs here with such an echo)
rm -rf "$T/odd" "$T/oddx"; git init -q "$T/odd"
echo a > "$T/odd/-dash"; echo b > "$T/odd/\"quoted"; echo c > "$T/odd/with space"; ln -s -- -dash "$T/odd/-link"
echo d > "$T/odd/back\\tslash"; chmod +x "$T/odd/back\\tslash"; ln -s -- -dash "$T/odd/ln\\tk"; echo e > "$T/odd/no\\tx"
git -C "$T/odd" add -A && git -C "$T/odd" commit -qm odd
(die() { printf 'die: %s\n' "$*"; exit 1; }; echo() { printf '%b\n' "$*"; }; . "$R/fork/tools/release-lib.sh"; export_tree "$T/odd/.git" HEAD "$T/oddx") > "$T/stdout" 2>&1
check "$? $(ls -A "$T/oddx" | LC_ALL=C sort | tr '\n' '|')$(readlink "$T/oddx/-link") $(readlink "$T/oddx/ln\\tk") $([ -x "$T/oddx/back\\tslash" ] && echo x)" "0 \"quoted|-dash|-link|back\\tslash|ln\\tk|no\\tx|with space|-dash -dash x" "names starting with - or \", with a backslash or a space, and such a link: exported and checked (with an echo that expands \\t, as dash's)"
rm -rf "$T/odd" "$T/oddx"

echo "release-build.sh: the tag's Buildroot is built with, and nothing else of the clone's"
# the clone has another version checked out (2026.08.1), a staged change and one not staged, a file of its own (a
# patch: Buildroot applies every one in a package's folder), one git ignores, and a change while the build runs
echo staged >> "$T/br/Makefile"; git -C "$T/br" add Makefile; echo changed >> "$T/br/Makefile"
mkdir -p "$T/br/package/foo"; echo extra > "$T/br/package/foo/0001-extra.patch"; echo hidden > "$T/br/package/foo/0002-hidden.patch"
echo '*-hidden.patch' >> "$T/br/.git/info/exclude"
MAKE_TOUCH=$T/br/Makefile rb
check "$? $(rec buildroot) $(cat "$T/rb/rgds-plus/images/buildroot.txt" 2>/dev/null)" "0 2026.02.3 $T/rb/buildroot" "built: with the tag's Buildroot version, copied into the build folder, and recorded"
check "$(tr '\n' ' ' < "$T/rb/rgds-plus/images/brfiles.txt")$(cat "$T/rb/rgds-plus/images/brmake.txt")" "./Makefile buildroot 2026.02.3" "the build saw that tag's files alone (not the clone's checkout, changes, own or ignored files, nor its change during the build)"
check "$(cat "$T/rb/rgds-plus/images/dl.txt")" "$T/rb/dl" "the build has a downloads folder of its own (BR2_DL_DIR)"
git -C "$T/br" reset -q --hard 2026.08.1; rm -rf "$T/br/package"; sed -i '/hidden/d' "$T/br/.git/info/exclude"
# the shared downloads: two tarballs, a git cache and a lock file, and two of RetroArch's RGUI fonts (named without their
# pin). The build's folder gets the tarballs as hard links and nothing else, and the shared one doesn't change
mkdir -p "$T/br/dl/retroarch" "$T/br/dl/foo/git"; echo src > "$T/br/dl/retroarch/retroarch-v1.22.2.tar.gz"
echo old > "$T/br/dl/retroarch/bitmap10x10_eng.bin"; echo old > "$T/br/dl/retroarch/bitmap6x10_lse.bin"
echo cache > "$T/br/dl/foo/git/HEAD"; : > "$T/br/dl/foo/.lock"; echo foo > "$T/br/dl/foo/foo-1.tar.gz"; echo note > "$T/br/dl/foo/git.readme"
shared=$(cd "$T/br/dl" && find . -type f -printf '%i %s %T@ %p\n' | LC_ALL=C sort | tr '\n' ' ')
rb; check "$? $(cat "$T/rb/rgds-plus/images/dlseen.txt")" "0 ./foo/foo-1.tar.gz ./retroarch/retroarch-v1.22.2.tar.gz " "the build's downloads while make runs: the tarballs, not the git cache or its note, the lock file or RetroArch's RGUI fonts (fetched for the tag)"
check "$([ "$T/rb/dl/foo/foo-1.tar.gz" -ef "$T/br/dl/foo/foo-1.tar.gz" ] && echo linked) $(cd "$T/br/dl" && find . -type f -printf '%i %s %T@ %p\n' | LC_ALL=C sort | tr '\n' ' ')" "linked $shared" "hard links to the shared downloads, and nothing there changed, not even in place (each file's inode, size and time)"
mkdir -p "$T/failcpio"; printf '#!/bin/sh\necho "cpio: the reason" >&2\nexit 1\n' > "$T/failcpio/cpio"; chmod +x "$T/failcpio/cpio"
PATH=$T/failcpio:$PATH rb; check "$? $(grep -c -F "can't fill $T/rb/dl from $T/br/dl" "$T/stderr") $(err 'cpio: the reason') $(made)" "1 1 1 0" "downloads that can't be linked or copied: refused, cpio's reason shown, nothing built"
# a cpio that fails once (a download another build renamed meanwhile), then works; and one that complains but works
printf '#!/bin/sh\nif [ ! -e "%s/cpio-once" ]; then : > "%s/cpio-once"; echo "cpio: Cannot stat" >&2; exit 2; fi\nexec %s "$@"\n' "$T" "$T" "$(command -v cpio)" > "$T/failcpio/cpio"
rm -f "$T/cpio-once"; PATH=$T/failcpio:$PATH rb; check "$? $(made) $(cat "$T/rb/rgds-plus/images/dlseen.txt")" "0 1 ./foo/foo-1.tar.gz ./retroarch/retroarch-v1.22.2.tar.gz " "a fill that fails once: tried again, and built"
printf '#!/bin/sh\necho "cpio: cannot link x to y: Invalid cross-device link" >&2\nexec %s "$@"\n' "$(command -v cpio)" > "$T/failcpio/cpio"
PATH=$T/failcpio:$PATH rb; check "$? $(err 'cannot link') $([ -e "$T/rb/dl.err" ] && echo left)" "0 0 " "cpio's complaints on a fill that works (copies across filesystems) aren't shown, nor left behind"
mkdir -p "$T/dl/bar"; echo bar > "$T/dl/bar/bar-2.tar.gz"
BR2_DL_DIR=$T/dl rb; check "$? $(cat "$T/rb/rgds-plus/images/dlseen.txt")" "0 ./bar/bar-2.tar.gz " "BR2_DL_DIR, when set, is the shared downloads' folder"
BR2_DL_DIR=dl rb; check "$? $(cat "$T/rb/rgds-plus/images/dlseen.txt")" "0 ./foo/foo-1.tar.gz ./retroarch/retroarch-v1.22.2.tar.gz " "a relative BR2_DL_DIR is the clone's (as for make in the checkout), not the copy's"
(cd "$T" && RB_BR=br rb); check "$? $(cat "$T/rb/rgds-plus/images/dlseen.txt" 2>/dev/null) $(rec buildroot)" "0 ./foo/foo-1.tar.gz ./retroarch/retroarch-v1.22.2.tar.gz  2026.02.3" "a relative BUILDROOT_DIR: that clone, and its downloads, are the ones used"
rm -rf "$T/br/dl" "$T/dl"

echo "release-build.sh: the tag's commit is built, and nothing else"
tagged=$(git -C "$T/repo" rev-parse "v$V^{commit}")
# the checkout moves on: a later commit, a change, a new file and an ignored one, and a change during the build
printf '*.local\n' > "$T/repo/.gitignore"; echo 'BUILDROOT_VERSION = 2026.08.1' > "$T/repo/Makefile"   # (a sync's new Buildroot)
git -C "$T/repo" add .gitignore Makefile; git -C "$T/repo" commit -qm later
echo changed >> "$T/repo/README"; echo new > "$T/repo/new.txt"; mkdir -p "$T/repo/system"; echo x > "$T/repo/system/x.local"
MAKE_TOUCH=$T/repo/VERSION rb
check "$? $(made) $(rec commit) $(rec version) $(rec board)" "0 1 $tagged $V rgds-plus" "built: the record names the tag's commit, the version, the board"
check "$(tr '\n' ' ' < "$T/rb/rgds-plus/images/files.txt")$(readlink "$T/rb/src/link") $([ -x "$T/rb/src/run.sh" ] && echo x)" "./Makefile ./README ./VERSION ./run.sh /run/banana/x x" "the build saw the tag's files alone (not the later commit's, the new or the ignored), its link and script as committed"
check "$(cat "$T/rb/rgds-plus/images/README.built")" "notes" "the tag's README, not the checkout's changed one"
check "$(cat "$T/rb/src/VERSION") $(rec buildroot) $(cat "$T/rb/rgds-plus/images/brmake.txt")" "$V 2026.02.3 buildroot 2026.02.3" "a change during the build doesn't reach it; the tag's Buildroot version, not the later commit's, is built with and recorded"
check "$(grep -c -x -F "  tools/qemu-boot.sh $T/rb/rgds-plus/images/banana-rgds-plus.img.gz $T/rb/qemu" "$T/stdout") $(grep -c "release-files.sh --images $T/rb/rgds-plus/images" "$T/stdout")" "1 1" "the next steps printed: the boot test, then release-files.sh"
git -C "$T/repo" checkout -q README VERSION; rm -rf "$T/repo/new.txt" "$T/repo/system"
# git replace: the tag's tree replaced by the later commit's in the repository, and 2026.02.3's by 2026.08.1's in the
# Buildroot clone. Both sides of the export's comparison would read the replacement alike
rt=$(git -C "$T/repo" rev-parse "v$V^{tree}"); bt=$(git -C "$T/br" rev-parse "2026.02.3^{tree}")
git -C "$T/repo" replace "$rt" "$(git -C "$T/repo" rev-parse "HEAD^{tree}")"; git -C "$T/br" replace "$bt" "$(git -C "$T/br" rev-parse "2026.08.1^{tree}")"
rb; check "$? $(tr '\n' ' ' < "$T/rb/rgds-plus/images/files.txt")$(rec buildroot) $(cat "$T/rb/rgds-plus/images/brmake.txt")" "0 ./Makefile ./README ./VERSION ./run.sh 2026.02.3 buildroot 2026.02.3" "a tree replaced (git replace) in the repository and in the Buildroot clone: the tag's own files are built"
relb; check "$? $(nout)" "0 3" "...and release-files.sh, reading the tag's own Makefile and VERSION, takes that build"
git -C "$T/repo" replace -d "$rt" > /dev/null; git -C "$T/br" replace -d "$bt" > /dev/null
rb --board rgds; check "$? $(grep -c -F "fork/tools/release-files.sh --board rgds --images $T/rb/rgds/images" "$T/stdout")" "0 1" "another board: the next step it prints names the board"
rb --no-git --board rgds; check "$? $(grep -c -F "fork/tools/release-files.sh --no-git --board rgds --images $T/rb/rgds/images" "$T/stdout")" "0 1" "another board, --no-git: its next step names the board too"
MAKE_SLOW=1 rb; rc=$?; m=$(stat -c %Y "$T/rb/rgds-plus/images/$P" 2>/dev/null || echo 0); ms=$(cat "$T/rb/make-started" 2>/dev/null || echo 0)
st=$(rec started); fi_=$(rec finished)
check "$rc $(( ${st:-0} <= ms && ${st:-0} < m && m <= ${fi_:-0} ))" "0 1" "the record's times bracket the build"
rb --no-git; check "$? $(rec commit) $(rec buildroot) $(cat "$T/rb/rgds-plus/images/brmake.txt")" "0 $(git -C "$T/repo" rev-parse HEAD) 2026.08.1 buildroot 2026.08.1" "--no-git: HEAD's commit built, with HEAD's Buildroot version, and recorded"
check "$(grep -c '^Built HEAD .*not a release' "$T/stdout") $(grep -c 'Making a release' "$T/stdout") $(grep -c -x -F "  tools/qemu-boot.sh $T/rb/rgds-plus/images/banana-rgds-plus.img.gz $T/rb/qemu" "$T/stdout") $(grep -c -F 'fork/tools/release-files.sh --no-git --images' "$T/stdout")" "1 0 1 1" "--no-git: it says the build isn't a release, and its next steps are the boot test and release-files.sh --no-git"
echo 0.5.3.6-rgds.7 > "$T/repo/VERSION"
rb --no-git; check "$? $(err "the export's VERSION isn't 0.5.3.6-rgds.7") $(made)" "1 1 0" "--no-git with the checkout's VERSION changed (not HEAD's): refused, nothing built"
git -C "$T/repo" checkout -q VERSION

echo "release-files.sh: the tag and the build record"
rb; relb; check "$? $(nout)" "0 3" "release-build.sh's build of the tag: released"
check "$(grep -c "^Release v$V: the files are in $T/out\$" "$T/stdout") $(grep -c "Choose the existing tag v$V " "$T/stdout")" "1 1" "it names the tag to release, and how to upload"
echo changed >> "$T/repo/README"; echo new > "$T/repo/new.txt"
relb; check "$? $(nout)" "0 3" "the checkout ahead of the tag (another BUILDROOT_VERSION too) and changed doesn't matter (the build was of the tag)"
git -C "$T/repo" checkout -q README; rm -f "$T/repo/new.txt"
build $V; rm -rf "$T/out"; sh "$TOOL" --repo "$T/repo" --images "$T/img" --out "$T/out" > /dev/null 2> "$T/stderr"
check "$? $(grep -c -F "it isn't a release build (fork/tools/release-build.sh makes one)" "$T/stderr") $(nout)" "1 1 0" "a build without a record (an incremental one): refused, the tool that makes one named"
REC=$T/rb/rgds-plus/images/rgds-built-from
recedit() { rb; sed -i "$1" "$REC"; relb; }
recedit 's/^commit=.*/commit=0123456789abcdef0123456789abcdef01234567/'
check "$? $(err 'was built from 0123456789abcdef') $(grep -c -F 'build it with fork/tools/release-build.sh' "$T/stderr") $(nout)" "1 1 1 0" "a record of another commit: refused, the tool to build it with named"
recedit 's/^version=.*/version=0.5.3.6-rgds.9/'; check "$? $(err 'is a build of 0.5.3.6-rgds.9') $(nout)" "1 1 0" "a record of another version: refused"
recedit 's/^board=.*/board=rgds/'; check "$? $(err 'for the rgds$') $(nout)" "1 1 0" "a record of another board: refused"
recedit 's/^buildroot=.*/buildroot=2026.02.2/'; check "$? $(err "built with Buildroot '2026.02.2'") $(nout)" "1 1 0" "a record of another Buildroot: refused"
recedit 's/^started=.*/started=/'; check "$? $(err 'is damaged') $(nout)" "1 1 0" "a record with no start time: refused"
recedit 's/^finished=.*/finished=12x/'; check "$? $(err 'is damaged') $(nout)" "1 1 0" "a record with a damaged time: refused"
rb; touch -d '2001-01-01' "$T/rb/rgds-plus/images/$P"
relb; check "$? $(err "wasn't made by that build") $(nout)" "1 1 0" "a package older than the build: refused"
rb; touch -d '2099-01-01' "$T/rb/rgds-plus/images/banana-rgds-plus.img.gz"
relb; check "$? $(err "wasn't made by that build") $(nout)" "1 1 0" "an image changed after the build: refused"
# the tag moved (here and on origin) after the build: the build isn't the tag's any more
rb; git -C "$T/repo" tag -f -a "v$V" -m moved HEAD > /dev/null; git -C "$T/repo" push -q -f origin main "v$V"   # (HEAD merged too)
relb; check "$? $(err 'was built from') $(nout)" "1 1 0" "the tag moved after the build: refused"
# moved back here, not on origin
git -C "$T/repo" tag -f -a "v$V" -m back "$tagged" > /dev/null
relb; check "$? $(err "origin's v$V is another commit") $(nout)" "1 1 0" "origin's tag on another commit: refused"
# a lightweight tag works too (ls-remote lists no ^{} line for it)
repo $V; git -C "$T/repo" tag "v$V"; git -C "$T/repo" push -q origin main "v$V"
rb; relb; check "$? $(nout)" "0 3" "a lightweight tag on origin"

echo "FORK.md's layout: both tools from the repository, no options, into its ignored output/"
repo $V; mkdir -p "$T/repo/fork/tools"; cp "$R"/fork/tools/release-build.sh "$R"/fork/tools/release-files.sh "$R"/fork/tools/release-lib.sh "$T/repo/fork/tools/"
printf '/output/\n/.buildroot/\n' > "$T/repo/.gitignore"; git -C "$T/repo" add .gitignore fork; git -C "$T/repo" commit -qm tools
git -C "$T/repo" tag -a "v$V" -m "rg-ds-plus $V"; git -C "$T/repo" push -q origin main "v$V"
git clone -q "$T/br" "$T/repo/.buildroot"
: > "$T/make.log"; (cd "$T/repo" && RELEASE_MAKE="sh $T/fakemake.sh" sh fork/tools/release-build.sh) > "$T/stdout" 2> "$T/stderr"
I2=$T/repo/output/release-build/$V/rgds-plus/images
check "$? $(made) $(sed -n 's/^commit=//p' "$I2/rgds-built-from" 2>/dev/null)" "0 1 $(git -C "$T/repo" rev-parse HEAD)" "release-build.sh: into output/release-build/$V, the tag recorded"
check "$(cat "$I2/buildroot.txt") $(cat "$I2/dl.txt") $(cat "$I2/git.txt") $(cat "$I2/brgit.txt")" "$T/repo/output/release-build/$V/buildroot $T/repo/output/release-build/$V/dl none none" "its .buildroot's tag, copied into the build folder, its own downloads folder, and no git repository visible from either export (not the checkout's)"
mkdir -p "$T/repo/output/release-build/$V/qemu"; echo boot > "$T/repo/output/release-build/$V/qemu/serial.log"   # (step 4's boot test)
(cd "$T/repo" && sh fork/tools/release-files.sh --no-git --images "$I2") > "$T/stdout" 2> "$T/stderr"
check "$? $(ls "$T/repo/output/release-check/$V" 2>/dev/null | wc -l | tr -d ' ') $([ -e "$T/repo/output/release/$V" ] && echo there) $(grep -c 'Choose the existing tag' "$T/stdout")" "0 3  0" "release-files.sh --no-git: into output/release-check/$V, never output/release/$V, and no upload steps"
(cd "$T/repo" && sh fork/tools/release-files.sh) > "$T/stdout" 2> "$T/stderr"
check "$? $(ls "$T/repo/output/release/$V" | wc -l | tr -d ' ') $(git -C "$T/repo" status --porcelain | wc -l | tr -d ' ')" "0 3 0" "release-files.sh: the three files in output/release/$V, the checkout still clean"

echo "a run that fails while writing leaves nothing behind"
rb
# a cp that fails on the image (a full disk, say), after the package was written
mkdir -p "$T/failcp"; printf '#!/bin/sh\ncase "$*" in *.img.gz.new*) exit 1 ;; esac\nexec %s "$@"\n' "$(command -v cp)" > "$T/failcp/cp"; chmod +x "$T/failcp/cp"
rm -rf "$T/out"; PATH=$T/failcp:$PATH sh "$TOOL" --repo "$T/repo" --images "$T/rb/rgds-plus/images" --out "$T/out" > /dev/null 2> "$T/stderr"
check "$? $(err "can't write .*img.gz") $([ -e "$T/out" ] && echo there || echo gone)" "1 1 gone" "the folder it made is gone"
mkdir -p "$T/out"; PATH=$T/failcp:$PATH sh "$TOOL" --repo "$T/repo" --images "$T/rb/rgds-plus/images" --out "$T/out" > /dev/null 2> "$T/stderr"
check "$? $([ -d "$T/out" ] && echo there) $(ls -A "$T/out" | wc -l | tr -d ' ')" "1 there 0" "an empty folder given to it stays, empty"
# a cp that fails on the package, the first file written
printf '#!/bin/sh\ncase "$*" in *.update.tar.new*) exit 1 ;; esac\nexec %s "$@"\n' "$(command -v cp)" > "$T/failcp/cp"
rm -rf "$T/out"; PATH=$T/failcp:$PATH sh "$TOOL" --repo "$T/repo" --images "$T/rb/rgds-plus/images" --out "$T/out" > /dev/null 2> "$T/stderr"
check "$? $(err "can't write .*update.tar") $([ -e "$T/out" ] && echo there || echo gone)" "1 1 gone" "a cp that fails on the package: refused, the folder it made is gone"
# a cp that writes a copy with a byte wrong and says nothing (a disk or filesystem failing quietly): the SHA256SUMS,
# made from the copies, would vouch for it. The package's copy, then the image's
mkdir -p "$T/badcp"
for pat in '*.update.tar.new*' '*.img.gz.new*'; do
    cat > "$T/badcp/cp" <<EOF
#!/bin/sh
$(command -v cp) "\$@" || exit
case "\$*" in $pat) python3 -I -c 'import sys; f = open(sys.argv[1], "r+b"); f.seek(100); b = f.read(1); f.seek(100); f.write(bytes([b[0] ^ 1]))' "\$2" ;; esac
EOF
    chmod +x "$T/badcp/cp"
    rm -rf "$T/out"; PATH=$T/badcp:$PATH sh "$TOOL" --repo "$T/repo" --images "$T/rb/rgds-plus/images" --out "$T/out" > /dev/null 2> "$T/stderr"
    check "$? $(err "differ from the build's") $([ -e "$T/out" ] && echo there || echo gone)" "1 1 gone" "a copy (${pat%.new\*}) that comes out wrong without an error: refused, nothing left"
done

# a sha256sum that fails on the release's two files (SHA256SUMS can't be written)
mkdir -p "$T/failsum"; printf '#!/bin/sh\ncase "$1" in *.update.tar) exit 1 ;; esac\nexec %s "$@"\n' "$(command -v sha256sum)" > "$T/failsum/sha256sum"; chmod +x "$T/failsum/sha256sum"
rm -rf "$T/out"; PATH=$T/failsum:$PATH sh "$TOOL" --repo "$T/repo" --images "$T/rb/rgds-plus/images" --out "$T/out" > /dev/null 2> "$T/stderr"
check "$? $(err "can't write .*SHA256SUMS-rgds-plus.txt") $([ -e "$T/out" ] && echo there || echo gone)" "1 1 gone" "SHA256SUMS that can't be written: refused, nothing left"

echo "--help"
check "$(sh "$TOOL" --help | grep -c 'release-files.sh \[--board')" 1 "prints its usage"

echo "release-files: $passed passed, $failed failed"
[ "$failed" = 0 ]
