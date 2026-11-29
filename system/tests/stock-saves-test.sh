#!/bin/sh
# (rg-ds-plus) stock-saves against a made-up data partition (BANANA_ROOT) and a made-up stock card (STOCK_ROOT): both
# directions, the three-way rule, empty saves, DeSmuME footers, two sizes, where NNDDSS's saves are looked for,
# nds-saves leaving a synced save alone, and the sync after a game has ended (start/watch, pending).
#   sh system/tests/stock-saves-test.sh          (SH=busybox ash: under BusyBox's shell, as on the handheld)
cd "$(dirname "$0")/../.." || exit 1
L=$PWD/system/rootfs/usr/libexec/banana
SH=${SH:-sh}
T=$(mktemp -d)
trap 'rm -rf "$T"' EXIT
passed=0 failed=0
check() { if [ "$1" = "$2" ]; then passed=$((passed + 1)); echo "  ok: $3"; else failed=$((failed + 1)); echo "  FAIL: $3 (got '$1', want '$2')"; fi; }

G="Pokemon - White Version 2 (USA, Europe) [!]"
D= S=
# fresh: a new data partition and stock card (save_nds/ on it, NNDDSS's folder for these tests)
fresh() {
    rm -rf "$T/d" "$T/s" "$T/run"; mkdir -p "$T/d/banana" "$T/d/saves/nds" "$T/d/drastic/backup" "$T/s/save_nds" "$T/run"
    D=$T/d S=$T/s
}
ss() { BANANA_ROOT=$D STOCK_ROOT=$S BANANA_RUN=$T/run NDS_SAVES=$L/nds-saves $SH "$L/stock-saves" "$@" 2> "$T/err"; }
save() { mkdir -p "${1%/*}"; head -c "${2:-8192}" /dev/urandom > "$1"; }          # save <file> [bytes]: a real save
ffs() { mkdir -p "${1%/*}"; head -c "${2:-8192}" /dev/zero | tr '\000' '\377' > "$1"; }   # an empty one (all 0xFF)
same() { cmp -s "$1" "$2" && echo same || echo different; }
sum() { sha256sum < "$1" | cut -c1-16; }
nbak() { find "$D/banana/stock-saves/backups" -type f 2>/dev/null | wc -l | tr -d ' '; }
footer() {      # footer <padded size> [<raw size>]: DeSmuME's 122-byte footer with those size fields
    printf '|<--Snip above here to create a raw sav by excluding this DeSmuME savedata footer:'
    for v in "${2:-$1}" "$1" 1 2 "${2:-$1}" 0; do printf "\\$(printf %03o $((v & 255)))\\$(printf %03o $((v >> 8 & 255)))\\$(printf %03o $((v >> 16 & 255)))\\$(printf %03o $((v >> 24 & 255)))"; done
    printf '|-DESMUME SAVE-|'
}
SAV() { echo "$D/saves/nds/$G.sav"; }
DSV() { echo "$D/drastic/backup/$G.dsv"; }
ST() { echo "$S/save_nds/$G.sav"; }

echo "stock-saves: a save only on stock comes here, into both emulators' files"
fresh; save "$(ST)"
ss sync "/roms/nds/$G.nds"; check "$?" 0 "exit 0"
check "$(same "$(ST)" "$(SAV)") $(same "$(ST)" "$(DSV)")" "same same" "BananaDS's .sav and DraStic's .dsv are the stock save"
check "$(grep -c "stock -> here" "$D/banana/logs/stock-saves.log")" 1 "logged"
# nds-saves (run by the emulators' launchers after stock-saves) finds nothing to do
out=$(BANANA_ROOT=$D sh "$L/nds-saves" "/roms/nds/$G.nds"); check "[$out] $(same "$(ST)" "$(SAV)")" "[] same" "nds-saves leaves them as they are"
ss sync "/roms/nds/$G.nds"; check "$(grep -c . "$D/banana/logs/stock-saves.log") $(nbak)" "1 0" "a second sync: nothing to do"

echo "the three-way rule"
before=$(sum "$(ST)")
save "$(SAV)"; touch -d '2001-01-01' "$(SAV)"; cp -p "$(SAV)" "$(DSV)"         # played here (its clock far behind)
ss sync "/roms/nds/$G.nds"
check "$(same "$(SAV)" "$(ST)")" same "played here since the sync: here -> stock, however old the time"
check "$(sum "$(find "$D/banana/stock-saves/backups" -path '*/stock/*' -type f | head -n 1)")" "$before" "the stock save it replaced is in backups"
save "$(ST)"; touch -d '2001-01-01' "$(ST)"                                     # played on stock
ss sync "/roms/nds/$G.nds"
check "$(same "$(ST)" "$(SAV)") $(same "$(ST)" "$(DSV)")" "same same" "played on stock since the sync: stock -> here"
save "$(ST)"; touch -d '2020-01-01' "$(ST)"; save "$(SAV)"; cp -p "$(SAV)" "$(DSV)"   # both: here is newer
mine=$(sum "$(SAV)"); n=$(nbak)
ss sync "/roms/nds/$G.nds"
check "$(sum "$(ST)") $(( $(nbak) - n ))" "$mine 1" "changed on both sides: the newer (here) wins, the other one backed up"
save "$(SAV)"; cp -p "$(SAV)" "$(DSV)"; touch -d '2020-01-01' "$(SAV)" "$(DSV)"; save "$(ST)"
theirs=$(sum "$(ST)")
ss sync "/roms/nds/$G.nds"
check "$(sum "$(SAV)") $(sum "$(DSV)")" "$theirs $theirs" "changed on both sides: the newer (stock) wins"

echo "empty saves never go over real ones"
fresh; save "$(SAV)"; cp -p "$(SAV)" "$(DSV)"; ffs "$(ST)"; touch -d '2030-01-01' "$(ST)"
ss sync "/roms/nds/$G.nds"; check "$(same "$(SAV)" "$(ST)")" same "stock's all-0xFF file (newer) gets this system's save"
fresh; save "$(ST)"; ffs "$(SAV)"; cp -p "$(SAV)" "$(DSV)"; touch -d '2030-01-01' "$(SAV)" "$(DSV)"
ss sync "/roms/nds/$G.nds"; check "$(same "$(SAV)" "$(ST)")" same "this system's all-0xFF file (newer) gets stock's save"
fresh; save "$(ST)"; head -c 100 /dev/urandom > "$T/tiny"; mkdir -p "$D/saves/nds"; cp "$T/tiny" "$(SAV)"; touch -d '2030-01-01' "$(SAV)"
ss sync "/roms/nds/$G.nds"; check "$(same "$(SAV)" "$(ST)")" same "a 100-byte file is no save either"

echo "DeSmuME footers"
fresh; save "$T/raw"; { cat "$T/raw"; footer 8192; } > "$S/save_nds/$G.dsv"
check "$(wc -c < "$S/save_nds/$G.dsv" | tr -d ' ')" 8314 "(the made-up .dsv is 8192 + 122 bytes)"
ss sync "/roms/nds/$G.nds"
check "$(same "$T/raw" "$(SAV)")" same "pulled without the footer"
save "$(SAV)"; cp -p "$(SAV)" "$(DSV)"; touch -d '2030-01-01' "$(SAV)" "$(DSV)"
ss sync "/roms/nds/$G.nds"
check "$(wc -c < "$S/save_nds/$G.dsv" | tr -d ' ') $(tail -c 16 "$S/save_nds/$G.dsv")" "8314 |-DESMUME SAVE-|" "pushed: the stock file keeps its footer"
check "$(head -c 8192 "$S/save_nds/$G.dsv" | sha256sum | cut -c1-16)" "$(sum "$(SAV)")" "... in front of this system's save"
# a damaged footer: the padded size pointing inside the footer itself
fresh; save "$T/raw"; { cat "$T/raw"; footer 8242; } > "$S/save_nds/$G.dsv"
ss sync "/roms/nds/$G.nds"; check "$(wc -c < "$(SAV)" | tr -d ' ') $(same "$T/raw" "$(SAV)")" "8192 same" "a damaged footer's size isn't believed: none of the footer comes along"

fresh; save "$T/raw"; { cat "$T/raw"; footer 4096 8192; } > "$S/save_nds/$G.dsv"
ss sync "/roms/nds/$G.nds"; check "$(wc -c < "$(SAV)" | tr -d ' ') $(same "$T/raw" "$(SAV)")" "8192 same" "... nor one that would cut the save short (4096 of 8192)"

echo "a pulled save gets this system's time, not the stock file's (stock's clock can be far off)"
fresh; save "$(ST)"; touch -d '2035-01-01' "$(ST)"
ss sync "/roms/nds/$G.nds"
# (the stock file is dated 2035: a copy here with its time would be no older than it)
check "$( [ "$(ST)" -nt "$(SAV)" ] && echo local-time || echo stock-time) $( { [ "$(SAV)" -nt "$(DSV)" ] || [ "$(DSV)" -nt "$(SAV)" ]; } && echo apart || echo together)" "local-time together" "both copies here have one time, this system's"
sleep 1; save "$(DSV)"                              # DraStic plays it (BusyBox's -nt counts whole seconds)
out=$(BANANA_ROOT=$D sh "$L/nds-saves" "/roms/nds/$G.nds"); check "$(same "$(DSV)" "$(SAV)")" same "... so the game just played in DraStic is the one nds-saves keeps"

echo "two real saves of different sizes are left alone"
fresh; save "$(ST)" 8192; save "$(SAV)" 524288; cp -p "$(SAV)" "$(DSV)"
a=$(sum "$(ST)") b=$(sum "$(SAV)")
ss sync "/roms/nds/$G.nds"; check "$? $(sum "$(ST)") $(sum "$(SAV)")" "1 $a $b" "exit 1, both as they were"
check "$(grep -c "different sizes" "$T/err")" 1 "said why"

echo "where NNDDSS's saves are"
fresh; rmdir "$S/save_nds"; save "$(SAV)"; cp -p "$(SAV)" "$(DSV)"
ss sync "/roms/nds/$G.nds"; check "$? $(find "$S" -type f | wc -l | tr -d ' ')" "1 0" "no folder known: nothing written to stock, exit 1"
check "$(grep -c stock_nds_dir "$T/err")" 1 "... and it says how to name one"
mkdir -p "$S/MySaves"; echo "stock_nds_dir = MySaves" > "$D/banana/settings.conf"
ss sync "/roms/nds/$G.nds"; check "$(same "$(SAV)" "$S/MySaves/$G.sav")" same "settings.conf's stock_nds_dir: a new save made there"
fresh; rmdir "$S/save_nds"; save "$S/apps/nnddss/data/$G.sav"; save "$S/backup/old/$G.sav"
ss sync "/roms/nds/$G.nds"
check "$(same "$S/apps/nnddss/data/$G.sav" "$(SAV)") $(cat "$D/banana/stock-saves/nds_dir")" "same apps/nnddss/data" "found anywhere on the card (not in a backup folder), and remembered"
fresh; rmdir "$S/save_nds"; save "$S/backup/$G.sav"; mkdir -p "$S/save/Roms/NDS"
ss sync "/roms/nds/$G.nds"; check "$(find "$D/saves" -type f 2>/dev/null | wc -l | tr -d ' ')" 0 "a backup folder's copy is never taken for NNDDSS's"
fresh; rmdir "$S/save_nds"; save "$S/apps/nnddss/$G.sav"; save "$S/old-saves/$G.sav"
ss sync "/roms/nds/$G.nds"; check "$(find "$D/saves" -type f 2>/dev/null | wc -l | tr -d ' ') $(grep -c 'several folders' "$T/err")" "0 1" "saves for it in two folders: neither taken, and it says to set stock_nds_dir"

fresh; rmdir "$S/save_nds"; mkdir -p "$S/Roms/NDS"; save "$(SAV)"; cp -p "$(SAV)" "$(DSV)"
ss sync "/roms/nds/$G.nds"; check "$? $(find "$S" -type f | wc -l | tr -d ' ')" "1 0" "no new save beside the games (Roms/NDS/)"
save "$S/Roms/NDS/$G.sav"; ss sync "/roms/nds/$G.nds"; check "$(same "$S/Roms/NDS/$G.sav" "$(SAV)")" same "... but one already there is used"

echo "NNDDSS's own folder (save_nnddss/backup, DraStic's layout) is the only one used when it's there"
fresh; mkdir -p "$S/save_nnddss/backup" "$S/save_nnddss/savestates"
save "$T/raw" 524288; { cat "$T/raw"; footer 524288; } > "$S/save_nnddss/backup/$G.dsv"
save "$S/save_nds/backup/$G.dsv" 524410; touch -d '2030-01-01' "$S/save_nds/backup/$G.dsv"   # an older folder's copy, newer
ss sync "/roms/nds/$G.nds"; check "$(same "$T/raw" "$(SAV)")" same "taken from save_nnddss/backup, not the newer copy elsewhere"
save "$(SAV)" 524288; cp -p "$(SAV)" "$(DSV)"; touch -d '2031-01-01' "$(SAV)" "$(DSV)"
ss sync "/roms/nds/$G.nds"
check "$(head -c 524288 "$S/save_nnddss/backup/$G.dsv" | sha256sum | cut -c1-16) $(wc -c < "$S/save_nnddss/backup/$G.dsv" | tr -d ' ')" "$(sum "$(SAV)") 524410" "played here: written back there, footer kept"
H="Other Game"; save "$D/saves/nds/$H.sav"; cp -p "$D/saves/nds/$H.sav" "$D/drastic/backup/$H.dsv"
ss sync "/roms/nds/$H.nds"; check "$(same "$D/saves/nds/$H.sav" "$S/save_nnddss/backup/$H.dsv")" same "a game with no stock save yet: a new .dsv there"

echo "after the game: start, watch and pending"
fresh; save "$(ST)"
sleep 3 & P=$!
ss start "/roms/nds/$G.nds" "$P"
check "$(same "$(ST)" "$(SAV)") $(grep -c . "$D/banana/stock-saves/pending")" "same 1" "start: synced before the game, the game waiting in pending"
save "$(SAV)"; cp -p "$(SAV)" "$(DSV)"          # the game saves while it runs
wait $P
for i in 1 2 3 4 5 6 7 8 9 10; do cmp -s "$(SAV)" "$(ST)" && break; sleep 1; done
check "$(same "$(SAV)" "$(ST)") $(grep -c . "$D/banana/stock-saves/pending" 2>/dev/null)" "same 0" "watch: once the game ended, here -> stock, and out of pending"
sleep 3 & P=$!
ss start "/roms/nds/$G.nds" "$P"; : > "$T/run/powering-off"
save "$(SAV)"; cp -p "$(SAV)" "$(DSV)"; wait $P; sleep 4
check "$(same "$(SAV)" "$(ST)")" different "shutting down: the watcher leaves it to rcK"
ss pending; check "$(same "$(SAV)" "$(ST)") $(grep -c . "$D/banana/stock-saves/pending" 2>/dev/null)" "same 0" "pending (rcK): synced"

echo "no stock card: the game waits in pending"
fresh; save "$(SAV)"; cp -p "$(SAV)" "$(DSV)"
BANANA_ROOT=$D STOCK_ROOT=$T/none BANANA_RUN=$T/run NDS_SAVES=$L/nds-saves $SH "$L/stock-saves" start "/roms/nds/$G.nds" $$ 2> "$T/err"
check "$? $(grep -c . "$D/banana/stock-saves/pending")" "0 1" "start: exit 0, the game in pending"
ss pending; check "$(same "$(SAV)" "$(ST)") $(grep -c . "$D/banana/stock-saves/pending")" "same 0" "the card back: pending pushes it"

echo "nds-saves (BananaOS's): a damaged DeSmuME footer's size isn't believed either"
for f in 8242 4096 1; do
    fresh; save "$T/raw"; { cat "$T/raw"; footer $f 8192; } > "$(DSV)"
    BANANA_ROOT=$D sh "$L/nds-saves" "/roms/nds/$G.nds" > /dev/null
    check "$(wc -c < "$(SAV)" | tr -d ' ') $(same "$T/raw" "$(SAV)")" "8192 same" "padded-size field $f: BananaDS's .sav is the raw 8192 bytes"
done

echo "stock_saves = off"
fresh; save "$(ST)"; echo "stock_saves = off" > "$D/banana/settings.conf"
ss sync "/roms/nds/$G.nds"; check "$(find "$D/saves" -type f 2>/dev/null | wc -l | tr -d ' ')" 0 "nothing done"

echo "stock-saves: $passed passed, $failed failed"
[ "$failed" = 0 ]
