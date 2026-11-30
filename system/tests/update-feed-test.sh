#!/bin/sh
# (rg-ds-plus) The update script's fork rules (FORK.md, "Releases") against ui/tests/fake-http.py standing in for
# GitHub: on a fork version (<BananaOS version>-rgds.<n>) only this fork's releases count, never a BananaOS one, with
# the package and SHA256SUMS checks as before; the default feed is github.com/voidien/rg-ds-plus and nothing else is
# asked; there is no beta channel, and a BananaOS beta password on the card stays there unused; what a BananaOS
# version left on the card (its last offer, its cached list) is never offered; VERSION is a fork version; and what
# fork/tools/release-files.sh makes is what the script downloads and checks. Nothing leaves the PC: its curl refuses
# any URL but the test server's. ui/tests/ota.sh covers the rest, unchanged (BananaOS's own versions, its beta
# channel).
#   sh system/tests/update-feed-test.sh     (SH="busybox ash": the script under BusyBox's shell and applets)
cd "$(dirname "$0")/../.." || exit 1
R=$PWD
UPD=$R/system/rootfs/usr/libexec/banana/update
SH=${SH:-sh}
T=$(mktemp -d)
SRV=
trap '[ -n "$SRV" ] && kill $SRV 2>/dev/null; chmod -R u+w "$T" 2>/dev/null; rm -rf "$T"' EXIT
trap 'exit 1' INT TERM HUP      # (BusyBox ash and dash run the EXIT trap on a signal only so)
passed=0 failed=0
check() { if [ "$1" = "$2" ]; then passed=$((passed + 1)); echo "  ok: $3"; else failed=$((failed + 1)); echo "  FAIL: $3 (got '$1', want '$2')"; fi; }

# under BusyBox: its applets first on the script's PATH, as on the handheld (curl stays this machine's: BusyBox has
# none, the image has curl)
HPATH=$PATH
case $SH in *busybox*)
    bb=$(command -v busybox) || { echo "update-feed: no busybox on PATH"; exit 1; }
    mkdir -p "$T/bb"; for a in $("$bb" --list); do [ "$a" = curl ] || ln -s "$bb" "$T/bb/$a"; done
    HPATH=$T/bb:$PATH ;;
esac
# curl reads no config file of this machine's (~/.curlrc: a proxy, -f...): -q, its first argument. And the test never
# reaches the network: a call that names any URL but the test server's, or none of its, is refused as a host that
# can't be reached would be (exit 6), and written down in $T/cq/refused (checked at the end). (Run on a script without
# the fork's feeds, main's for one, the Settings section would otherwise ask BananaOS's beta server, with the test
# card's made-up password.)
mkdir -p "$T/cq"
cat > "$T/cq/curl" <<EOF
#!/bin/sh
ok=
for a in "\$@"; do
    case \$a in
    http://127.0.0.1:*) ok=1 ;;
    *://*) printf '%s\\n' "\$a" >> "$T/cq/refused"; exit 6 ;;
    esac
done
[ -n "\$ok" ] || { echo "a call naming no URL of the test server's" >> "$T/cq/refused"; exit 6; }
exec $(command -v curl) -q "\$@"
EOF
chmod +x "$T/cq/curl"
HPATH=$T/cq:$HPATH

python3 -I "$R/ui/tests/fake-http.py" "$T/web" "$T/port" &
SRV=$!
mkdir -p "$T/web"
for i in 1 2 3 4 5 6 7 8 9 10 11 12 13 14 15 16 17 18 19 20; do [ -s "$T/port" ] && break; sleep 0.25; done
[ -s "$T/port" ] || { echo "FAIL update-feed: the test server didn't start"; exit 1; }
WEB=http://127.0.0.1:$(cat "$T/port")

# feeds laid out as api.github.com/repos/.../releases answers, each <name>/feed.json, its files in <name>/files/<tag>/
python3 -I - "$T/web" "$WEB" <<'PY'
import hashlib, io, json, os, random, sys, tarfile
web, base = sys.argv[1], sys.argv[2]
rnd = random.Random(5)
def pkg(board, ver):
    b = io.BytesIO()
    with tarfile.open(fileobj=b, mode='w') as t:
        for name, data in (('VERSION', ver + '\n'), ('board', board + '\n'), ('noise', bytes(rnd.getrandbits(8) for _ in range(20000)))):
            data = data if isinstance(data, bytes) else data.encode()
            i = tarfile.TarInfo('banana-%s-%s.update/%s' % (board, ver, name)); i.size = len(data); t.addfile(i, io.BytesIO(data))
    return b.getvalue()
def feed(name, releases, bad_sums=False):
    out = []
    for rel in releases:
        tag, pre, draft, boards = rel[:4]
        v = rel[4] if len(rel) > 4 else tag[1:]         # (the package's version: the tag's unless given)
        d = '%s/%s/files/%s' % (web, name, tag)
        os.makedirs(d)
        assets = []
        for board in boards:
            pn = 'banana-%s-%s.update.tar' % (board, v); data = pkg(board, v)
            open('%s/%s' % (d, pn), 'wb').write(data)
            h = '0' * 64 if bad_sums else hashlib.sha256(data).hexdigest()
            sn = 'SHA256SUMS-%s.txt' % board
            open('%s/%s' % (d, sn), 'w').write('%s  banana-%s-%s.img.gz\n%s  %s\n' % ('1' * 64, board, v, h, pn))
            for n in (pn, sn):
                assets.append({"name": n, "size": os.path.getsize('%s/%s' % (d, n)), "state": "uploaded",
                    "browser_download_url": '%s/%s/files/%s/%s' % (base, name, tag, n)})
        out.append({"tag_name": tag, "name": "rg-ds-plus " + v, "draft": draft, "prerelease": pre, "assets": assets,
            "body": "rg-ds-plus %s." % v})
    json.dump(out, open('%s/%s/feed.json' % (web, name), 'w'), indent=2)
os.makedirs(web + '/empty')
feed('empty', [])
#       tag                 pre-release  draft  boards
feed('mixed', [
    ("v0.6.0",             False, False, ("rgds", "rgds-plus")),  # BananaOS's
    ("v0.5.4-rgds.9",      False, False, ("rgds-plus",), "0.6.0"),  # a fork tag, BananaOS's package: the package decides
    ("v0.5.4-rgds.3-rc.1", True,  False, ("rgds-plus",)),         # more after the fork number
    ("v0.6.0-beta.1-rgds.1", False, False, ("rgds-plus",)),       # more before it (a BananaOS beta's number)
    ("v0.5.4-beta.1",      True,  False, ("rgds-plus",)),         # BananaOS's test build
    ("v0.5.4-rgds.2",      True,  True,  ("rgds-plus",)),         # the fork's, a draft
    ("v0.5.4-rgds.1",      True,  False, ("rgds-plus",)),         # the fork's test build
    ("v0.5.3.7-rgds",      False, False, ("rgds-plus",)),         # no fork number
    ("v0.5.3.6-rgds.3",    False, False, ("rgds",)),              # the fork's, the RG DS's only
    ("v0.5.3.6-rgds.2",    False, False, ("rgds-plus",)),         # the fork's
    ("v0.5.3.6",           False, False, ("rgds-plus",)),         # BananaOS's, the version the fork's are based on
])
feed('upstream', [("v0.6.0", False, False, ("rgds-plus",)), ("v0.5.4-beta.1", True, False, ("rgds-plus",)),
                  ("v0.5.3.6", False, False, ("rgds-plus",))])
feed('order', [("v0.5.3.6-rgds.9", False, False, ("rgds-plus",)), ("v0.5.3.6-rgds.10", False, False, ("rgds-plus",))])
feed('bad', [("v0.5.3.6-rgds.2", False, False, ("rgds-plus",))], bad_sums=True)
PY

# u <case> <command>...: the update script on a card of its own (<case>/data, <case>/run), the RG DS Plus on $V,
# FEED's list (a name: <name>/feed.json on the test server; a URL; empty: the script's own default), no beta feed,
# a list fetched REUSE seconds ago used again (0)
u() {
    c=$1; shift
    mkdir -p "$T/$c/data" "$T/$c/run"
    case $FEED in '') url= ;; http*) url=$FEED ;; *) url=$WEB/$FEED/feed.json ;; esac
    env -u http_proxy -u https_proxy -u HTTP_PROXY -u HTTPS_PROXY -u all_proxy -u ALL_PROXY -u no_proxy -u NO_PROXY \
        -u BANANA_UPDATE_FEED -u BANANA_UPDATE_BETA_FEED -u BANANA_UPDATE_CURL -u BANANA_UPDATE_FREE_KB \
        PATH="${UPATH:-$HPATH}" BANANA_DATA="$T/$c/data" BANANA_RUN="$T/$c/run" BANANA_BOARD=rgds-plus BANANA_VERSION=$V \
        BANANA_UPDATE_REUSE=${REUSE:-0} ${url:+BANANA_UPDATE_FEED=$url} $SH "$UPD" "$@" > "$T/$c.out" 2> "$T/$c.err"
}
asks() { grep -c "^/$1 " "$T/port.log"; }      # asks <path>: how often the test server was asked for it
line() { grep -c -x -F -- "$2" "$T/$1.out"; }          # line <case> <text>: 1 when the answer has that line
has() { check "$(line "$1" "$2")" 1 "$1: $2"; }
hasnt() { check "$(grep -c "^$2" "$T/$1.out")" 0 "$1: no $2"; }

echo "a fork version is offered the fork's releases only"
FEED=mixed V=0.5.3.6-rgds.1 u fork check; check "$?" 0 "check: exit 0"
has fork state=newer; has fork latest=0.5.4-rgds.1; has fork prerelease=1; has fork file=banana-rgds-plus-0.5.4-rgds.1.update.tar
has fork skipped_not_rgds=7; has fork skipped_other_board=1
mkdir -p "$T/stable/data"; echo "update_prerelease = off" > "$T/stable/data/settings.conf"
FEED=mixed V=0.5.3.6-rgds.1 u stable check
has stable state=newer; has stable latest=0.5.3.6-rgds.2; has stable prerelease=0; has stable skipped_prerelease=3; has stable skipped_not_rgds=5
FEED=mixed V=0.5.4-rgds.1 u same check
has same state=current; has same latest=0.5.4-rgds.1
FEED=mixed V=0.5.4-rgds.2 u ahead check
check "$(line ahead state=current) $(line ahead latest=0.6.0)" "1 0" "ahead of every fork release: current, and BananaOS 0.6.0 isn't newer"
FEED=upstream V=0.5.3.6-rgds.1 u up check
has up state=none; hasnt up latest=; has up skipped_not_rgds=3
FEED=empty V=0.5.3.6-rgds.1 u empty check
has empty state=none; has empty skipped_not_rgds=0
FEED=order V=0.5.3.6-rgds.1 u order check
has order latest=0.5.3.6-rgds.10
# (the rule follows the version running: on a BananaOS version the script is upstream's, as ui/tests/ota.sh checks)
FEED=mixed V=0.5.3.6 u banana check
check "$(line banana latest=0.6.0) $(grep -c '^skipped_not_rgds=' "$T/banana.out")" "1 0" "a BananaOS version running: BananaOS's rules (ota.sh's)"

echo "the download: the package and its SHA256SUMS as before"
FEED=mixed V=0.5.3.6-rgds.1 u stable download; check "$?" 0 "download: exit 0"
P=$T/stable/data/updates/banana-rgds-plus-0.5.3.6-rgds.2.update.tar
check "$(tail -n 1 "$T/stable.out") $(cat "$T/stable/run/update-download")" "$P ready $P" "ready in banana/updates"
check "$(cmp -s "$P" "$T/web/mixed/files/v0.5.3.6-rgds.2/banana-rgds-plus-0.5.3.6-rgds.2.update.tar" && echo same)" same "the release's package"
check "$(grep -c 'downloaded banana-rgds-plus-0.5.3.6-rgds.2.update.tar (SHA-256 checked)' "$T/stable/data/logs/updates.log")" 1 "logged"
FEED=mixed V=0.5.3.6-rgds.1 u stable list
check "$(cat "$T/stable.out")" "$(printf '%s\t0.5.3.6-rgds.2\trgds-plus' "$P")" "update list: version 0.5.3.6-rgds.2, the RG DS Plus's"
FEED=bad V=0.5.3.6-rgds.1 u bad check; has bad state=newer
FEED=bad V=0.5.3.6-rgds.1 u bad download
check "$? $(grep -c 'damaged' "$T/bad/run/update-download") $(ls -A "$T/bad/data/updates" "$T/bad/data/updates/.partial" | grep -c 'update.tar$')" "1 1 0" "a package its SHA256SUMS doesn't match: refused and deleted"

echo "what BananaOS left on the card is never offered"
# BananaOS 0.5.3.6 checked last (the script on a BananaOS version is upstream's): BananaOS 0.6.0 is newer
FEED=mixed V=0.5.3.6 u stale check; has stale latest=0.6.0
# then the fork, installed by hand: its first check fails (GitHub's hourly limit, no Wi-Fi...)
FEED=$WEB/limited V=0.5.3.6-rgds.1 u stale check; check "$?" 1 "the fork's first check fails: exit 1"
check "$(line stale state=error) $(line stale current=0.5.3.6-rgds.1) $(grep -c -E '^(last_state|latest|file|url)=' "$T/stale.out")" "1 1 0" "nothing BananaOS's check found is kept"
n=$(asks mixed/files/v0.6.0/banana-rgds-plus-0.6.0.update.tar)
FEED=mixed V=0.5.3.6-rgds.1 u stale download
check "$? $(grep -c 'no newer version' "$T/stale/run/update-download") $(asks mixed/files/v0.6.0/banana-rgds-plus-0.6.0.update.tar)" "1 1 $n" "download: nothing to download, nothing fetched"
# an answer another version wrote (no check since the update) isn't downloaded
FEED=mixed V=0.5.3.6-rgds.1 u old check; sed -i 's/^current=.*/current=0.5.3.6-rgds.0/' "$T/old/data/updates/.check"
FEED=mixed V=0.5.3.6-rgds.1 u old download
check "$? $(grep -c 'that check was made on version 0.5.3.6-rgds.0' "$T/old/run/update-download")" "1 1" "download: a check by another version is refused"
# a .check naming a BananaOS package on a fork version (written by hand: no check of this script's would)
FEED=mixed V=0.5.3.6-rgds.1 u forged check
# forge <release dir> <package version>: the answer's file, url and sums made that release's (its own files are on the
# test server: without the guard the download would go through)
forge() {
    sed -i -e "s|^file=.*|file=banana-rgds-plus-$2.update.tar|" \
        -e "s|^url=.*|url=$WEB/mixed/files/$1/banana-rgds-plus-$2.update.tar|" \
        -e "s|^sums=.*|sums=$WEB/mixed/files/$1/SHA256SUMS-rgds-plus.txt|" "$T/forged/data/updates/.check"
}
fetched_from() { echo $(( $(asks "mixed/files/$1/SHA256SUMS-rgds-plus.txt") + $(asks "mixed/files/$1/banana-rgds-plus-$2.update.tar") )); }
forge v0.6.0 0.6.0
FEED=mixed V=0.5.3.6-rgds.1 u forged download
check "$? $(grep -c "isn't a version of this fork's" "$T/forged/run/update-download") $(fetched_from v0.6.0 0.6.0)" "1 1 0" "download: a BananaOS package is refused before anything is fetched"
FEED=mixed V=0.5.3.6-rgds.1 u forged check; forge v0.5.4-rgds.3-rc.1 0.5.4-rgds.3-rc.1
FEED=mixed V=0.5.3.6-rgds.1 u forged download
check "$? $(grep -c "isn't a version of this fork's" "$T/forged/run/update-download") $(fetched_from v0.5.4-rgds.3-rc.1 0.5.4-rgds.3-rc.1)" "1 1 0" "download: a fork number with more after it is refused too"
# BananaOS's list, fetched a minute before the fork's first check, isn't used again: the fork's feed is asked
FEED=upstream V=0.5.3.6 u cache check; n=$(asks mixed/feed.json)
FEED=mixed REUSE=300 V=0.5.3.6-rgds.1 u cache check
check "$(( $(asks mixed/feed.json) - n )) $(line cache latest=0.5.4-rgds.1)" "1 1" "another version's cached list: the fork's feed asked"
n=$(asks mixed/feed.json); FEED=mixed REUSE=300 V=0.5.3.6-rgds.1 u cache check
check "$(( $(asks mixed/feed.json) - n )) $(line cache latest=0.5.4-rgds.1)" "0 1" "its own list, a moment old, used again (as before)"
# no version file at all (a build without /etc/banana/version): the check writes current=0, and that is what the rest
# compares with: the download goes through, and a failed check keeps the offer, twice in a row
FEED=mixed V= u nover check; has nover current=0
FEED=mixed V= u nover download; check "$? $(tail -n 1 "$T/nover.out" | grep -c 'update.tar$')" "0 1" "no version: the download goes through"
FEED=$WEB/limited V= u nover check; FEED=$WEB/limited V= u nover check
check "$(line nover current=0) $(line nover last_state=newer)" "1 1" "no version: two failed checks keep the offer"
n=$(asks mixed/feed.json); FEED=mixed REUSE=300 V= u nover2 check; FEED=mixed REUSE=300 V= u nover2 check
check "$(( $(asks mixed/feed.json) - n ))" 1 "no version: its own list is used again"

echo "the defaults: voidien/rg-ds-plus's releases, nothing else asked"
# a curl that writes down what it was asked and answers as an unreachable server would (exit 22, no retry)
mkdir -p "$T/fc"; printf '#!/bin/sh\nfor a in "$@"; do printf "%%s\\n" "$a"; done >> "%s/fc/log"\necho ---- >> "%s/fc/log"\nexit 22\n' "$T" "$T" > "$T/fc/curl"
chmod +x "$T/fc/curl"
asked() { cat "$T/fc/log" 2>/dev/null | grep -c -- "$1"; }
# a card from BananaOS with its beta password kept and the channel on
mkdir -p "$T/card/data/updates"; printf 'user = "beta:secret"\n' > "$T/card/data/updates/.beta"; cp "$T/card/data/updates/.beta" "$T/beta.orig"
FEED= UPATH=$T/fc:$HPATH V=0.5.3.6-rgds.1 u card check; check "$?" 1 "check: exit 1 (the fake curl fails)"
check "$(grep -c -x -F 'https://api.github.com/repos/voidien/rg-ds-plus/releases?per_page=10' "$T/fc/log") $(asked '^----$')" "1 1" "one request, to voidien/rg-ds-plus's release list"
check "$(asked bananaos-cfw) $(asked JorreFog) $(asked '^-K') $(asked '^--config') $(asked 'updates/\.beta') $(asked secret)" "0 0 0 0 0 0" "not BananaOS's servers, and the beta password (nor its file) not handed to curl"
has card channel=github
check "$(cat "$T/card/data/updates/.channel") $(cmp -s "$T/beta.orig" "$T/card/data/updates/.beta" && echo kept)" "github kept" "the beta channel marked off (as Settings reads it), the password left on the card"
# Settings opens Updates with update list: a card's channel is marked off then too, before the page reads it
mkdir -p "$T/card2/data/updates"; printf 'user = "beta:secret"\n' > "$T/card2/data/updates/.beta"; : > "$T/fc/log"
FEED= UPATH=$T/fc:$HPATH V=0.5.3.6-rgds.1 u card2 list
check "$(cat "$T/card2/data/updates/.channel" 2>/dev/null) $(asked .)" "github 0" "update list marks it off, asking nothing"
# a card whose banana/updates can't be written: the mark-off fails without a word (update list's output is Settings')
mkdir -p "$T/card3/data/updates"; printf 'user = "beta:secret"\n' > "$T/card3/data/updates/.beta"; chmod 555 "$T/card3/data/updates"
if ( : > "$T/card3/data/updates/.probe" ) 2>/dev/null; then
    rm -f "$T/card3/data/updates/.probe"; echo "  skipped: an unwritable card (this user writes a 555 folder all the same: root?)"
else
    FEED= UPATH=$T/fc:$HPATH V=0.5.3.6-rgds.1 u card3 list
    check "$? $(wc -c < "$T/card3.err" | tr -d ' ') $([ -e "$T/card3/data/updates/.channel" ] && echo written)" "0 0 " "an unwritable card: update list still works, and says nothing"
fi
chmod 755 "$T/card3/data/updates"
: > "$T/fc/log"
echo password | FEED= UPATH=$T/fc:$HPATH V=0.5.3.6-rgds.1 u nobeta beta-login
check "$? $(asked .) $(ls -A "$T/nobeta/data/updates" 2>/dev/null | wc -l | tr -d ' ') $(ls -A "$T/nobeta/run" 2>/dev/null | wc -l | tr -d ' ')" "1 0 0 0" "beta-login: refused, nothing asked or written (on the card or in run/)"
check "$(cat "$T/nobeta.out")" "this build has no beta channel (its updates are rg-ds-plus releases from GitHub)" "beta-login says why (Settings shows it)"
FEED= UPATH=$T/fc:$HPATH V=0.5.3.6-rgds.1 u card beta-on
check "$? $(cat "$T/card.out") $(cat "$T/card/data/updates/.channel")" "1 this build has no beta channel github" "beta-on: refused, the channel stays off"
FEED= UPATH=$T/fc:$HPATH V=0.5.3.6-rgds.1 u card beta-forget
check "$(cat "$T/card.out") $(ls -A "$T/card/data/updates" | grep -c '^\.beta$')" "forgotten 0" "beta-forget still forgets it (Settings: X, X)"

echo "this checkout's version"
check "$(grep -Ecx '[0-9]+(\.[0-9]+)*-rgds\.[0-9]+' VERSION)" 1 "VERSION ($(cat VERSION)) is a fork version"

echo "a release made by fork/tools/release-files.sh, downloaded and checked"
RV=0.5.3.6-rgds.4
mkdir -p "$T/rrepo"; echo $RV > "$T/rrepo/VERSION"
python3 -I "$R/fork/tools/tests/fake-build.py" "$T/rimg" rgds-plus $RV
sh "$R/fork/tools/release-files.sh" --repo "$T/rrepo" --images "$T/rimg" --out "$T/web/rel/files/v$RV" --no-git > /dev/null
check "$?" 0 "release-files.sh: exit 0"
python3 -I - "$T/web/rel" "$WEB/rel" "$RV" <<'PY'
import json, os, sys
d, base, v = sys.argv[1:]
files = sorted(os.listdir('%s/files/v%s' % (d, v)))
json.dump([{"tag_name": "v" + v, "draft": False, "prerelease": False, "body": "rg-ds-plus " + v, "assets": [
    {"name": n, "size": os.path.getsize('%s/files/v%s/%s' % (d, v, n)), "browser_download_url": '%s/files/v%s/%s' % (base, v, n)}
    for n in files]}], open(d + '/feed.json', 'w'))
PY
FEED=rel V=0.5.3.6-rgds.1 u rel check; has rel state=newer; has rel latest=$RV
FEED=rel V=0.5.3.6-rgds.1 u rel download; check "$?" 0 "download: exit 0"
check "$(cmp -s "$T/rimg/banana-rgds-plus-$RV.update.tar" "$T/rel/data/updates/banana-rgds-plus-$RV.update.tar" && echo same)" same "the build's package, its SHA-256 checked against the tool's SHA256SUMS"

echo "Settings > System > Updates, headless (banana-ui reads the beta files itself)"
if [ -x "$R/ui/banana-ui" ]; then
    FX=$T/fx; sh "$R/ui/tests/fixture.sh" "$FX" > /dev/null 2>&1
    mkdir -p "$FX/data/updates" "$T/ui/run"; printf 'user = "beta:secret"\n' > "$FX/data/updates/.beta"; cp "$FX/data/updates/.beta" "$T/ui-beta.orig"
    printf '#!/bin/sh\n[ "$1" = apply ] && exit 1\nexec %s "%s" "$@"\n' "$SH" "$UPD" > "$T/update-tool"; chmod +x "$T/update-tool"
    # Settings > System > Updates > Update (ota.sh's way there); A checks; the beta row: A, a password, START
    env -u http_proxy -u https_proxy -u HTTP_PROXY -u HTTPS_PROXY -u all_proxy -u ALL_PROXY -u no_proxy -u NO_PROXY \
        -u BANANA_UPDATE_BETA_FEED -u BANANA_UPDATE_CURL -u BANANA_UPDATE_FREE_KB PATH="$HPATH" BANANA_UPDATE="$T/update-tool" BANANA_DATA="$FX/data" BANANA_RUN="$T/ui/run" \
        BANANA_BOARD=rgds-plus BANANA_VERSION=0.5.3.6-rgds.1 BANANA_UPDATE_FEED="$WEB/mixed/feed.json" BANANA_UPDATE_REUSE=0 \
        "$R/ui/banana-ui" --headless "$T/ui/shot-" --size 640x480 --assets "$R/ui/assets/rnds" \
        --systems "$R/system/rootfs/etc/banana/systems.conf" --roms "$FX/roms" --data "$FX/data" \
        --script "home 0; press start; press r; press r; press r; press r; press r; press a; press a; press a; upstate; press a; upstate; press down; press a; type secret; press start; upstate" \
        2> "$T/ui.log"
    check "$?" 0 "banana-ui ran the page"
    ups() { grep 'upstate: ' "$T/ui.log" | sed -n "$1p"; }
    check "$(ups 1 | grep -c ' beta off$')" 1 "the page opens with the beta channel off (the password kept: $(ups 1 | sed 's/.*message/message/'))"
    check "$(ups 2 | grep -c 'row "Download Banana 0.5.4-rgds.1" .* state newer latest 0.5.4-rgds.1 .* beta off$')" 1 "A: the fork's newest is offered ($(ups 2 | sed 's/ tag .*//; s/.*upstate: //'))"
    check "$(ups 3 | grep -c 'message "The password couldn.t be checked: this build has no beta channel (its updates are rg-ds-plus releases from GitHub)." beta off$')" 1 "the beta row: the password refused, and why"
    check "$(grep -c secret "$T/ui.log") $(ls -A "$T/ui/run" | grep -c beta) $(cmp -s "$T/ui-beta.orig" "$FX/data/updates/.beta" && echo kept)" "0 0 kept" "the password is in neither the log nor run/, and the card's copy is as it was"
else
    echo "  skipped: no ui/banana-ui (make ui builds it)"
fi

echo "the network"
check "$(cat "$T/cq/refused" 2>/dev/null | wc -l | tr -d ' ')" 0 "nothing but the test server was asked$( [ -s "$T/cq/refused" ] && printf ' (refused: %s)' "$(head -n 3 "$T/cq/refused" | tr '\n' ' ')")"

echo "update-feed: $passed passed, $failed failed"
[ "$failed" = 0 ]
