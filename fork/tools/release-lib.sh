# (rg-ds-plus) What fork/tools/release-build.sh and release-files.sh both check. Sourced; the caller defines die().
# Every function here dies in a subshell when called as $(...), so call it as: x=$(f ...) || exit 1

# fork_version <repo>: VERSION, when it is a fork version (<BananaOS version>-rgds.<n>: the update check offers only those)
fork_version() {
    _v=$(cat "$1/VERSION" 2>/dev/null) || die "no VERSION in $1"
    printf '%s\n' "$_v" | grep -Eqx '[0-9]+(\.[0-9]+)*-rgds\.[0-9]+' ||
        die "VERSION is '$_v', not a fork version (<BananaOS version>-rgds.<n>, e.g. 0.5.3.6-rgds.1): the handheld would never be offered it"
    echo "$_v"
}

# tag_commit <repo> <tag> <version>: the tag's commit, when VERSION at the tag is <version>, origin (Forgejo) has the
# tag on the same commit, and that commit is on origin's main (merged: reviewed, not a branch's). The push mirror copies
# the tag to GitHub from there; a tag made on GitHub alone is deleted at the mirror's next sync. What is built and
# released is the tag's commit, whatever the checkout holds.
tag_commit() {
    _r=$1 _t=$2 _v=$3
    _c=$(git -C "$_r" rev-parse -q --verify "refs/tags/$_t^{commit}") ||
        die "there is no tag $_t: make it on the merged commit: git tag -a $_t -m 'rg-ds-plus $_v' <commit> && git push origin $_t"
    [ "$(git -C "$_r" show "$_t:VERSION" 2>/dev/null)" = "$_v" ] ||
        die "VERSION at $_t is '$(git -C "$_r" show "$_t:VERSION" 2>/dev/null)', not $_v: the tag is on the wrong commit (FORK.md, Making a release: a tag on the wrong commit)"
    _o=$(git -C "$_r" ls-remote origin "refs/tags/$_t^{}" "refs/tags/$_t") || die "origin couldn't be asked about $_t"
    _rt=$(printf '%s\n' "$_o" | awk 'index($2, "^{}") { print $1; exit }')     # (an annotated tag: its commit)
    [ -n "$_rt" ] || _rt=$(printf '%s\n' "$_o" | awk '{ print $1; exit }')
    [ -n "$_rt" ] || die "$_t isn't on origin yet: git push origin $_t"
    [ "$_rt" = "$_c" ] || die "origin's $_t is another commit ($_rt)"
    _m=$(git -C "$_r" ls-remote origin refs/heads/main | cut -f1)
    [ -n "$_m" ] || die "origin has no main branch to check $_t against"
    git -C "$_r" cat-file -e "$_m^{commit}" 2>/dev/null || git -C "$_r" fetch -q origin main 2>/dev/null ||
        die "origin's main ($_m) couldn't be fetched"
    git -C "$_r" merge-base --is-ancestor "$_c" "$_m" ||
        die "$_t ($_c) isn't on origin's main: the tag is on the wrong commit (FORK.md, Making a release: a tag on the wrong commit)"
    echo "$_c"
}

# export_tree <git dir> <commit> <folder>: the commit's files in <folder> (a new one), exactly. `git archive` writes
# them, through a file, so that an archive that fails part-way is caught by its own exit status, not tar's. git archive
# also applies attributes and filters from outside the commit (the repository's info/attributes, core.attributesFile or
# ~/.config/git/attributes, a smudge filter, core.autocrlf, tar.umask), which can leave a file out or change it, so the
# folder is then compared with the commit's tree: every file's content and executable bit and every link's target,
# nothing missing and nothing more. Any difference, and it dies. (It refuses, too, what git archive itself changes from
# the commit's own .gitattributes (export-ignore, export-subst, ident, eol), a submodule, and a name with a line break:
# none of them is in this fork or in Buildroot. The callers set GIT_NO_REPLACE_OBJECTS: a replaced tree would be read
# alike by both sides.)
export_tree() {
    _g=$1 _c=$2 _d=$3
    mkdir "$_d" && git --git-dir="$_g" archive --format=tar -o "$_d.tar" "$_c" && tar -xf "$_d.tar" -C "$_d" &&
        rm -f "$_d.tar" || die "can't export $_c into $_d"
    # each as "<mode> <blob> <path>" lines: the commit's tree, then the folder
    git --git-dir="$_g" ls-tree -r -z "$_c" > "$_d.tree" || die "can't list the files of $_c"
    tr '\0' '\n' < "$_d.tree" |
        awk '{ i = index($0, "\t"); split(substr($0, 1, i - 1), m, " "); print m[1] " " m[3] " " substr($0, i + 1) }' |
        LC_ALL=C sort > "$_d.want"
    # (the paths keep find's ./ until the end: hash-object would unquote a line starting with ", readlink would take a
    # name starting with - for an option; printf, not echo, which in dash would expand a backslash in a name)
    (cd "$_d" && find . -type f > "$_d.files" &&
        git --git-dir="$_g" hash-object --no-filters --stdin-paths < "$_d.files" > "$_d.blobs" &&
        paste -d ' ' "$_d.blobs" "$_d.files" | while IFS= read -r _l; do
            if [ -x "${_l#* }" ]; then printf '100755 %s\n' "$_l"; else printf '100644 %s\n' "$_l"; fi
        done &&
        find . -type l | while IFS= read -r _p; do
            printf '120000 %s %s\n' "$(printf %s "$(readlink "$_p")" | git --git-dir="$_g" hash-object --stdin)" "$_p"
        done) > "$_d.found" || die "can't read the export in $_d"
    sed 's|^\([0-7]* [0-9a-f]*\) \./|\1 |' "$_d.found" | LC_ALL=C sort > "$_d.have"
    cmp -s "$_d.want" "$_d.have" ||
        die "the export of $_c in $_d isn't the commit's files: git attributes or filters from outside it (the repository's info/attributes, core.attributesFile or ~/.config/git/attributes, a smudge filter, core.autocrlf, tar.umask), or what git archive does with the commit's own .gitattributes (export-ignore, export-subst, ident, eol), or a submodule? $(diff "$_d.want" "$_d.have" | grep '^[<>]' | head -n 4 | tr '\n' ' ')"
    rm -f "$_d.tree" "$_d.want" "$_d.files" "$_d.blobs" "$_d.found" "$_d.have"
}
