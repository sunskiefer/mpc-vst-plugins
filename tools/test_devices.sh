#!/usr/bin/env bash
# The devices add-in installer (tools/release/devices: install.sh, uninstall.sh, devices-lib.sh) against scratch content drives: the cases
# listed in docs/ADDINS.md, "Tests". BUSYBOX=/path/to/busybox runs it in the device's shell with the device's tools (the default when busybox is installed).
set -euo pipefail
cd "$(dirname "$0")/release/devices"
SH="sh"; BB="${BUSYBOX:-$(command -v busybox || true)}"; [ -n "$BB" ] && SH="$BB sh"
T=$(mktemp -d); trap 'chmod -R u+w "$T"; rm -rf "${T:?}"' EXIT
APPLETS=""; STAND=""   # BusyBox's own tools, first on the installer's PATH; stand-ins a test puts before them
if [ -n "$BB" ]; then
    APPLETS="$T/applets"; mkdir "$APPLETS"; have=$($BB --list)
    for a in awk cat chmod cp cut dd df dirname find grep head id ls mkdir mv rm rmdir sed sha256sum sort stat sync tail tr uname; do
        case " $(echo $have) " in *" $a "*) printf '#!/bin/sh\nexec %s %s "$@"\n' "$BB" "$a" > "$APPLETS/$a"; chmod +x "$APPLETS/$a" ;; esac
    done
fi
fails=0
ok() { echo "ok   $1"; }
bad() { echo "FAIL $1"; fails=$((fails + 1)); }
is() { if [ "$2" = "$3" ]; then ok "$1"; else bad "$1: got '$2', want '$3'"; fi; }
has() { case "$(cat "$T/out")" in *"$2"*) ok "$1" ;; *) bad "$1: $(tr '\n' '/' < "$T/out")" ;; esac; }
if grep -nE 'head +-c|head +-[0-9]' ./*.sh; then bad "the installer uses head -c or head -<N>"; else ok "no head -c or head -<N> in the installer"; fi

# pkg <version> <file=text ...>: a release of a fake add-in in $T/pkg; a text starting ELF makes a program
pkg() {
    local v=$1 kv; shift
    [ ! -e "$T/pkg" ] || rm -r "${T:?}/pkg"; mkdir -p "$T/pkg/Pad-One"
    cp install.sh uninstall.sh devices-lib.sh "$T/pkg/"
    printf '{\n  "schema": 1,\n  "id": "pad-one",\n  "name": "Pad One",\n  "version": "%s",\n  "kind": "addin",\n  "layout": "devices",\n  "folder": "Pad-One",\n  "arch": "armv7",\n  "min_os": "3.11"\n}\n' "$v" > "$T/pkg/mpc-plugin.json"
    for kv in "$@"; do
        case "${kv#*=}" in ELF*) printf '\177%s' "${kv#*=}" > "$T/pkg/Pad-One/${kv%%=*}" ;; *) echo "${kv#*=}" > "$T/pkg/Pad-One/${kv%%=*}" ;; esac
    done
    (cd "$T/pkg" && sha256sum Pad-One/* ./*.sh mpc-plugin.json | sed 's#  \./#  #' > SHA256SUMS)
}
V1=("pad.lua=one" "pad.ini=ini" "padhelper=ELF one" "gone.lua=old")
V2=("pad.lua=two" "pad.ini=ini" "padhelper=ELF two" "new.lua=new")
fresh() { [ ! -e "$T/root" ] || rm -r "${T:?}/root"; rm -f "$T/log"; mkdir -p "$T/root/sdcard/MPC Documents"; D="$T/root/sdcard/MPC Documents/Devices"; P="$D/Pad-One"; }
OSV=3.11.0.12; MODEL=""; printf '/dev/root / ext4 rw 0 0\n' > "$T/mounts"
dev() {   # dev <script> [args]: as the device would
    PATH="${STAND:+$STAND:}${APPLETS:+$APPLETS:}$PATH" DEVICES_INSTALL_TEST=1 DEVICES_TEST_ROOT="$T/root" SYSTEMD_ROOT="$T/root" DEVICES_TEST_LOG="$T/log" MPC_TEST_OSV="$OSV" DEVICES_TEST_MODEL="$MODEL" MPC_MOUNTS="$T/mounts" \
        $SH "$@" > "$T/out" 2>&1
}
install() { dev "$T/pkg/install.sh" -y "$@" || { cat "$T/out"; bad "install failed"; }; }
refused() { local why=$1 text=$2; shift 2; if dev "$T/pkg/install.sh" -y "$@"; then bad "$why: not refused"; else has "$why" "$text"; fi; }
tree() { (cd "$T/root" && find . -type f | sort | tr '\n' ' '); }
restarts() { grep -c '^systemctl restart acvs:' "$T/log" 2>/dev/null || true; }

# 1. a first install: the files, the bookkeeping, one restart
fresh; pkg 1.0.0 "${V1[@]}"; install
is "the add-in's files and its own uninstaller, and nothing else" "$(ls "$P" | tr '\n' ' ')" "SHA256SUMS devices-lib.sh gone.lua mpc-plugin.json pad.ini pad.lua padhelper uninstall.sh "
is "a program can be run, a script is plain" "$(stat -c %a "$P/padhelper" "$P/pad.lua" | tr '\n' ' ')" "755 644 "
is "MPC restarts once" "$(restarts)" 1
at_restart() { tail -n 1 "$T/log" | sed "s#$P/##g; s#^[^:]*: ##"; }   # what the folder held when MPC was restarted
is "and only when every file is in place" "$(at_restart)" "SHA256SUMS devices-lib.sh gone.lua mpc-plugin.json pad.ini pad.lua padhelper uninstall.sh"
is "the installed list checks out" "$(cd "$P" && sha256sum -c SHA256SUMS 2>&1 | grep -c ': OK$')" 4
has "the full path is shown" "  $P/"
has "it says what runs as root" "as root: padhelper"
has "it names the enhancement MPC needs" "UNVERIFIED CONTROLLER SCRIPTS"

# 2. the same version again changes nothing and keeps nothing
B=$(cd "$P" && sha256sum ./*); install -n
is "installing again changes nothing" "$(cd "$P" && sha256sum ./*)" "$B"
is "-n leaves the restart to the caller" "$(restarts)" 1

# 3. an update: new files, the old version's are gone, the user's own stay, and an edited script is kept under another name
echo "my edit" > "$P/pad.lua"; echo mine > "$P/notes.txt"; pkg 1.1.0 "${V2[@]}"; install
is "updated" "$(cat "$P/pad.lua") $(sed -n 's/.*"version": "\(.*\)",/\1/p' "$P/mpc-plugin.json")" "two 1.1.0"
[ ! -e "$P/gone.lua" ] && [ -f "$P/new.lua" ] && ok "a file the new version dropped is removed" || bad "dropped file"
is "the edited script is kept, not as a .lua" "$(cat "$P/pad.lua.edited-1.0.0")" "my edit"
has "and the installer says so" "you changed pad.lua: your copy is kept as pad.lua.edited-1.0.0"
is "the user's own file stays" "$(cat "$P/notes.txt")" mine
is "one .lua of each name for MPC to load" "$(find "$D" -name '*.lua' | sed 's#.*/##' | sort | tr '\n' ' ')" "new.lua pad.lua "
echo "edit two" > "$P/pad.lua"; pkg 1.1.0 "${V2[@]}"; install; echo "edit three" > "$P/pad.lua"; install; echo "edit two" > "$P/pad.lua"; install
is "a second edit doesn't replace the first copy, the same edit isn't kept twice" "$(cat "$P"/pad.lua.edited-1.1.0*| tr '\n' ' ')$(ls "$P" | grep -c edited)" "edit two edit three 3"
fresh; pkg 1.0.0 "${V1[@]}"; install; echo "keep me" > "$P/gone.lua"; echo "mine" > "$P/new.lua"; pkg 1.1.0 "${V2[@]}"; install
is "an edited script the new version drops is kept" "$(cat "$P/gone.lua.edited-1.0.0")" "keep me"
is "a file of the user's that the new version brings is kept" "$(cat "$P/new.lua.edited-1.0.0") $(cat "$P/new.lua")" "mine new"
fresh; pkg 1.0.0 "${V1[@]}"; install; echo two > "$P/pad.lua"; printf 'x' >> "$P/padhelper"; pkg 1.1.0 "${V2[@]}"; install
is "an edit that is what the new version has, or a changed program, is not kept" "$(ls "$P" | grep -c edited || true)" 0
fresh; pkg 1.1.0 "${V2[@]}"; install; pkg 1.0.0 "${V1[@]}"; install
is "going back to an older version works the same" "$(cat "$P/pad.lua") $(ls "$P" | grep -c 'new.lua' || true)" "one 0"

# 4. uninstall, from the installed folder and from the release
fresh; mkdir -p "$D/Other"; echo x > "$D/Other/other.lua"; pkg 1.0.0 "${V1[@]}"; A=$(tree); install; dev "$P/uninstall.sh" -y || bad "uninstall failed"
is "the folder's own uninstall.sh leaves everything as it was" "$(tree)" "$A"
[ ! -e "$P" ] && ok "the empty folder goes" || bad "folder left"
is "uninstall restarts MPC" "$(restarts)" 2
is "after the files are gone, since MPC reads its scripts at its start" "$(at_restart)" "*"
install -n; dev "$T/pkg/uninstall.sh" -y -n || bad "uninstall failed"
is "the release's uninstall.sh does the same; -n doesn't restart" "$(tree)$(restarts)" "${A}2"
install; echo mine > "$P/notes.txt"; echo edit > "$P/pad.lua"; pkg 1.1.0 "${V2[@]}"; install; echo edit > "$P/new.lua"; dev "$P/uninstall.sh" -y || bad "uninstall failed"
is "the user's files and kept copies stay" "$(ls "$P" | tr '\n' ' ')" "notes.txt pad.lua.edited-1.0.0 "
has "it says the folder stays" "kept $P"
has "it names an edited script before it goes" "you changed new.lua"
install; is "it can be installed again beside them" "$(cat "$P/new.lua") $(cat "$P/notes.txt") $(cat "$P/pad.lua.edited-1.0.0")" "new mine edit"
dev "$P/uninstall.sh" -y || bad "uninstall failed"
if dev "$T/pkg/uninstall.sh" -y; then bad "uninstalling twice"; else has "uninstalling twice says it is not installed" "is not installed in"; fi

# a list or folder that is not what the installer wrote
fresh; install; echo mine > "$D/mine.txt"; echo mine > "$P/notes.txt"
printf '%064d  %s\n' 0 ../mine.txt 0 "*" 0 -rf 0 ./notes.txt 0 "notes.txt x" >> "$P/SHA256SUMS"; dev "$P/uninstall.sh" -y || bad "uninstall failed"
is "uninstall deletes only plain names in its own folder" "$(cat "$D/mine.txt") $(ls "$P")" "mine notes.txt"
fresh; install; sed -i 's/"id": "pad-one"/"id": "pad-two"/' "$P/mpc-plugin.json"; A=$(tree)
refused "another add-in in a folder of that name" "did not make it"
if dev "$T/pkg/uninstall.sh" -y; then bad "uninstalled another add-in"; else has "uninstall leaves another add-in alone" "is not installed in"; fi; is "nothing changed" "$(tree)" "$A"
fresh; install; mv "$P" "$T/root/elsewhere"; ln -s "$T/root/elsewhere" "$P"
if dev "$T/pkg/uninstall.sh" -y; then bad "uninstalled through a link"; else ok "uninstall doesn't follow a link"; fi; [ -f "$T/root/elsewhere/pad.lua" ] && ok "nothing deleted behind it" || bad "deleted behind a link"

# 5. where it goes: Addin Restore's order, a Force's folder, -t
for want in nvme sdcard data/UserData storage; do
    case $want in nvme) set -- storage data/UserData sdcard nvme ;; sdcard) set -- storage data/UserData sdcard ;; data/UserData) set -- storage data/UserData ;; *) set -- storage ;; esac
    fresh; rm -r "$T/root/sdcard"; for r in "$@"; do mkdir -p "$T/root/$r/MPC Documents"; done; pkg 1.0.0 "${V1[@]}"; install
    [ -f "$T/root/$want/MPC Documents/Devices/Pad-One/pad.lua" ] && ok "/$want when it is the first that has MPC Documents" || bad "/$want: $(tree)"
done
fresh; mv "$T/root/sdcard/MPC Documents" "$T/root/sdcard/Force Documents"; install
[ -f "$T/root/sdcard/Force Documents/Devices/Pad-One/pad.lua" ] && ok "Force Documents on a Force" || bad "Force: $(tree)"
fresh; mkdir "$T/root/sdcard/Force Documents"; A=$(tree); refused "both content folders on one drive, model unknown" "with -t"; is "nothing changed" "$(tree)" "$A"
for m in Force "MPC One"; do
    fresh; mkdir "$T/root/sdcard/Force Documents"; MODEL="Akai Professional $m"; install; W="$T/root/sdcard/${m%% *} Documents/Devices/Pad-One"
    [ -f "$W/pad.lua" ] && [ "$(find "$T/root" -name pad.lua | wc -l)" -eq 1 ] && ok "both content folders: ${m%% *} Documents on a $m" || bad "both on a $m: $(tree)"
    dev "$T/pkg/uninstall.sh" -y && [ ! -e "$W" ] && ok "and the release's uninstall.sh finds it there" || bad "uninstall on a $m: $(cat "$T/out")"; MODEL=""
done
fresh; mkdir -p "$T/root/media/My Card/MPC Documents"; install -t "$T/root/media/My Card/MPC Documents/Devices/"
[ -f "$T/root/media/My Card/MPC Documents/Devices/Pad-One/pad.lua" ] && [ ! -e "$D" ] && ok "-t names another Devices folder" || bad "-t: $(tree)"
fresh; rm -r "$T/root/sdcard"; refused "no content folder" "name the folder with -t"
fresh
refused "-t that is not a Devices folder" "must name a Devices folder" -t "$T/root/sdcard/MPC Documents"
refused "-t with .." "segments" -t "$T/root/../root/sdcard/MPC Documents/Devices"
refused "-t that is relative" "absolute" -t "MPC Documents/Devices"

# 6. what it refuses, with nothing changed
fresh; mkdir -p "$D/Komplete Old/sub"; echo x > "$D/Komplete Old/sub/pad.lua"; A=$(tree); refused "a script name another folder has" "Komplete Old/sub/pad.lua has the name"; is "nothing changed" "$(tree)" "$A"
fresh; mkdir -p "$D/Other"; echo x > "$D/Other/PAD.lua"; refused "the same name in upper case" "Other/PAD.lua has the name"
fresh; install; mkdir "$P/old"; echo x > "$P/old/pad.lua"; refused "a second copy further down in its own folder" "Pad-One/old/pad.lua has the name"
fresh; mkdir -p "$P"; echo x > "$P/pad.lua"; A=$(tree); refused "a folder of that name the installer did not make" "did not make it"; is "nothing changed" "$(tree)" "$A"
fresh; mkdir -p "$D" "$T/root/elsewhere"; ln -s "$T/root/elsewhere" "$P"; refused "a link in the folder's place" "did not make it"
fresh; OSV=3.10.1.20 refused "an older MPC OS" "needs MPC OS 3.11 or later; this is 3.10.1.20"; is "nothing written" "$(tree)" ""
OSV=3.9.0 refused "3.9 is older than 3.11" "needs MPC OS 3.11"
OSV=4.0.0 dev "$T/pkg/install.sh" -y && ok "a newer MPC OS is fine" || bad "4.0.0: $(cat "$T/out")"
fresh; echo changed >> "$T/pkg/Pad-One/pad.lua"; refused "a damaged file" "files damaged"; is "nothing written" "$(tree)" ""
pkg 1.0.0 "${V1[@]}"; echo x > "$T/pkg/Pad-One/extra.lua"; refused "a file the list doesn't name" "does not list Pad-One/extra.lua"
pkg 1.0.0 "${V1[@]}"; sed -i 's/"folder": "Pad-One"/"folder": "..\/x"/' "$T/pkg/mpc-plugin.json"; refused "a folder name with a path in it" "bad folder"
pkg 1.0.0 "${V1[@]}"; fresh
echo n | dev "$T/pkg/install.sh" && bad "answering no went on" || has "answering no cancels" "cancelled"; is "nothing written" "$(tree)" ""
echo y | dev "$T/pkg/install.sh" && [ -f "$P/pad.lua" ] && ok "answering yes installs" || bad "yes: $(cat "$T/out")"
echo n | dev "$P/uninstall.sh" && bad "uninstall: answering no went on" || { [ -f "$P/pad.lua" ] && ok "uninstall: answering no keeps it"; }

# 7. drives: no room, a noexec mount, a failed copy
mkdir "$T/bin"
standin() { printf '#!/bin/sh\n%s\nPATH=${PATH#*:} exec %s "$@"\n' "$2" "$1" > "$T/bin/$1"; chmod +x "$T/bin/$1"; STAND="$T/bin"; }   # standin <command> <what it does first>
nostandin() { rm -f "$T/bin"/*; STAND=""; }
DEVSH=$SH; standin df 'echo standin; exit'
if [ "$(PATH="$T/bin:$PATH" $SH -c df 2>/dev/null)" != standin ]; then SH=sh; fi   # a BusyBox built to prefer its own tools: the host's shell, still with them
fresh; standin df 'echo h; echo "/dev/x 100 90 10 90% /"; exit'; refused "a full drive" "not enough free space"; is "nothing written" "$(tree)" ""; nostandin
printf '/dev/root / ext4 rw 0 0\n/dev/sda1 %s ext4 rw,noexec 0 0\n' "$T/root/sdcard" > "$T/mounts"; install; has "a noexec drive gets a warning" "warning: $D is on a noexec mount"
printf '/dev/root / ext4 rw 0 0\n' > "$T/mounts"
fresh; install; mkdir "$P/padhelper.new"; A=$(tree); refused "a folder in a staged file's place" "is a folder"; is "nothing changed" "$(tree)" "$A"
fresh; install; A=$(tree); B=$(cat "$P/pad.lua"); pkg 1.1.0 "${V2[@]}"; standin cp 'case "$1" in */padhelper) exit 1 ;; esac'
if dev "$T/pkg/install.sh" -y; then bad "a failed copy went on"; else ok "a failed copy stops the update"; fi
is "the old version is still whole, with nothing staged left" "$(tree) $(cat "$P/pad.lua") $(sed -n 's/.*"version": "\(.*\)",/\1/p' "$P/mpc-plugin.json")" "$A $B 1.0.0"; nostandin
fresh; pkg 1.0.0 "${V1[@]}"; install; echo mine > "$P/gone.lua"; pkg 1.1.0 "${V2[@]}"; for f in pad.lua gone.lua SHA256SUMS mpc-plugin.json; do echo theirs > "$T/$f"; ln -s "$T/$f" "$P/$f.new"; done; install
is "a link at a staging name is replaced, not followed" "$(cat "$T/pad.lua" "$T/gone.lua" "$T/SHA256SUMS" "$T/mpc-plugin.json" | sort -u) $([ -L "$P/pad.lua" ] || cat "$P/pad.lua")" "theirs two"
# on a FAT or exFAT card pad.ini and Pad.ini are one file: a hard link made at the rename stands in for that
fresh; pkg 1.0.0 "Pad.ini=ini" "pad.lua=one"; install; pkg 1.1.0 "pad.ini=ini" "pad.lua=two"
standin mv 'case "$2" in */pad.ini) PATH=${PATH#*:}; mv "$@"; exec ln -f "$2" "${2%/*}/Pad.ini" ;; esac'; install; nostandin
[ -f "$P/Pad.ini" ] && [ -f "$P/pad.ini" ] && ok "a file that only changed its spelling is not deleted there" || bad "respelled: $(tree)"
# a dropped connection or Ctrl-C, while files are staged and while they change places
fresh; pkg 1.0.0 "${V1[@]}"; install; B=$(cd "$P" && sha256sum ./*); pkg 1.1.0 "${V2[@]}"; standin cp 'case "$1" in */padhelper) kill -TERM $PPID ;; esac'
if dev "$T/pkg/install.sh" -y; then bad "stopped while staging: went on"; fi; is "stopped while staging: the old version, with nothing staged left" "$(cd "$P" && sha256sum ./*)" "$B"; nostandin
standin mv 'case "$2" in */pad.lua) kill -TERM $PPID ;; esac'; install; nostandin; is "stopped while renaming: finishes" "$(cat "$P/pad.lua" "$P/new.lua" | tr '\n' ' ')" "two new "

# 8. stopped at each rename in turn: nothing half-made is left staged, and it can be run again, or removed
stopped() {   # false once the install ends before rename <n>
    echo 0 > "$T/n"; standin mv "n=\$((\$(cat '$T/n') + 1)); echo \$n > '$T/n'; [ \$n != $1 ] || exit 1"
    if dev "$T/pkg/install.sh" -y; then nostandin; return 1; fi; nostandin
}
whole() { (cd "$P" && sha256sum -c SHA256SUMS > /dev/null 2>&1 && ls | tr '\n' ' '); }
NEW="SHA256SUMS devices-lib.sh mpc-plugin.json new.lua pad.ini pad.lua padhelper uninstall.sh "; before=$fails
for first in 0 1; do
    n=1
    while :; do
        fresh; if [ $first = 0 ]; then pkg 1.0.0 "${V1[@]}"; install; B=$(cd "$P" && sha256sum ./*); fi; pkg 1.1.0 "${V2[@]}"
        stopped $n || break
        where="$([ $first = 1 ] && echo "a first install" || echo "an update") stopped at rename $n"
        [ -z "$(find "$D" -name '*.new')" ] || bad "$where: staged files left"
        [ $n != 1 ] || [ $first = 1 ] || is "$where changes nothing" "$(cd "$P" && sha256sum ./*)" "$B"
        [ $first = 1 ] || ! grep -q '"version": "1.1.0"' "$P/mpc-plugin.json" || [ "$(cat "$P/pad.lua" "$P/new.lua" "$P/padhelper" 2>/dev/null | tr -d '\177' | tr '\n' ' ')$([ ! -e "$P/gone.lua" ] || echo gone)" = "two new ELF two" ] || bad "$where says 1.1.0 with an old file in place"
        cp -r "$T/root" "$T/root.stopped"
        install; [ "$(whole)" = "$NEW" ] || bad "$where, run again: $(ls "$P" | tr '\n' ' ')"
        rm -r "${T:?}/root"; cp -r "$T/root.stopped" "$T/root"
        dev "$T/pkg/uninstall.sh" -y || true
        [ -z "$(find "$D" -name '*.lua' -o -name '*.ini' -o -name 'padhelper*' 2>/dev/null)" ] || bad "$where, then uninstalled: $(tree)"
        rm -r "${T:?}/root"; mv "$T/root.stopped" "$T/root"
        pkg 1.0.0 "${V1[@]}"; install; [ ! -e "$P/new.lua" ] && [ "$(cat "$P/pad.lua")" = one ] || bad "$where, then back to 1.0.0: $(tree)"
        n=$((n + 1))
    done
    [ $n -gt 8 ] || bad "only $n renames seen"
done
[ $fails = $before ] && ok "an install and an update stopped at any rename can be run again, removed, or replaced by another version"
n=1   # an uninstall stopped at each delete: it can be installed again, and uninstalled while anything of it is left
while :; do
    fresh; pkg 1.1.0 "${V2[@]}"; install; echo 0 > "$T/n"; standin rm "n=\$((\$(cat '$T/n') + 1)); echo \$n > '$T/n'; [ \$n != $n ] || exit 1"
    if dev "$T/pkg/uninstall.sh" -y; then nostandin; break; fi; nostandin
    cp -r "$T/root" "$T/root.stopped"; dev "$T/pkg/uninstall.sh" -y && [ ! -e "$P" ] || bad "an uninstall stopped at delete $n, run again: $(cat "$T/out")"
    rm -r "${T:?}/root"; mv "$T/root.stopped" "$T/root"; install; [ "$(whole)" = "$NEW" ] || bad "an uninstall stopped at delete $n, installed again: $(tree)"
    n=$((n + 1))
done
[ $n -gt 8 ] || bad "only $n deletes seen"; [ $fails = $before ] && ok "an uninstall stopped at any delete can be run again, or installed over"
fresh; install; rm "$P/new.lua"; mkdir "$P/new.lua"; echo x > "$P/pad.ini.new"; dev "$P/uninstall.sh" -y || bad "uninstall failed: $(cat "$T/out")"
is "a folder in a file's place stays, a leftover staged file goes" "$(ls "$P")" "new.lua"; SH=$DEVSH

# 9. MPC's service has another name on some modified devices
fresh; mkdir -p "$T/root/usr/lib/systemd/system"; : > "$T/root/usr/lib/systemd/system/inmusic-mpc.service"; install
is "inmusic-mpc is restarted there" "$(sed 's/:.*//' "$T/log")" "systemctl restart inmusic-mpc"

[ "$fails" = 0 ] && echo "devices installer: all passed" || { echo "$fails failed"; exit 1; }
