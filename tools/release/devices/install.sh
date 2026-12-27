#!/bin/sh
# Install a devices add-in (the one mpc-plugin.json describes) on an MPC OS device: controller scripts and the programs they start, in one
# folder of their own in MPC's Devices folder. Run on the device as root, from the unpacked folder:
#   sh install.sh [-y] [-n] [-t <Devices folder>]
# Writes only <Devices folder>/<folder>/ and restarts MPC, which reads its scripts at its start. A script you edited is kept beside the new
# one under a name MPC does not load. The folder also gets uninstall.sh, so `sh <that folder>/uninstall.sh` removes the add-in later.
#   -y  don't ask   -n  don't restart MPC (the caller stops and starts it; the add-in starts with MPC's next start)
# mpc-vst-plugins tools/release/devices: identical in every devices add-in release (docs/ADDINS.md).
set -e
cd "$(dirname "$0")"
YES=0; RESTART=1; DEVICES=""; DEFER=1   # DEFER: this installer understands -n (batch installers look for it)
die() { echo "error: $*" >&2; exit 1; }
while [ $# -gt 0 ]; do
    case "$1" in
        -y) YES=1; shift ;;
        -n) RESTART=0; shift ;;
        -t) [ -n "$2" ] || die "-t needs a folder"; DEVICES="$2"; shift 2 ;;
        *) die "usage: sh install.sh [-y] [-n] [-t <Devices folder>]" ;;
    esac
done
. ./devices-lib.sh
load_manifest
if [ -z "$DEVICES_INSTALL_TEST" ]; then
    [ "$(id -u)" = 0 ] || die "run as root"
    case "$PKG_ARCH:$(uname -m)" in
        armv7:armv7*|aarch64:aarch64) ;;
        armv7:aarch64) die "this build is for Gen1 (32-bit ARM) devices; this one is Gen2 (aarch64)" ;;
        *) die "this build is for $PKG_ARCH devices; this one is $(uname -m)" ;;
    esac
fi
# The version is read from the running MPC, else from its program, as the plugin installer does. One that cannot be read does not refuse.
OSV=${MPC_TEST_OSV:-$([ -r /tmp/com.akaipro.mpc.version ] && tr -d '\r\n ' < /tmp/com.akaipro.mpc.version || true)}
[ -n "$OSV" ] || OSV=$(grep -ao '3\.[0-9][0-9]*\.[0-9][0-9]*\(\.[0-9][0-9]*\)*' /usr/bin/MPC 2>/dev/null | sort -uV | tail -n 1)
if [ -n "$MIN_OS" ] && [ -n "$OSV" ] && [ "$(printf '%s\n%s\n' "$MIN_OS" "$OSV" | sort -V | head -n 1)" != "$MIN_OS" ]; then
    die "$NAME $VERSION needs MPC OS $MIN_OS or later; this is $OSV. Nothing was changed."
fi
[ -d "$FOLDER" ] || die "this package is damaged: $FOLDER is missing"
sha256sum -c SHA256SUMS >/dev/null 2>&1 || die "files damaged (SHA256SUMS mismatch): copy the folder again"
SUMS=$(sed -n "s#^\([0-9a-f]\{64\}\)  $FOLDER/\([A-Za-z0-9][A-Za-z0-9._+-]*\)\$#\1  \2#p" SHA256SUMS)
FILES=$(printf '%s\n' "$SUMS" | cut -c67-)   # plain names, so they can be split at spaces
for f in "$FOLDER"/*; do listed "${f##*/}" "$FILES" || die "this package is damaged: SHA256SUMS does not list $f"; done

find_devices
DIR="$DEVICES/$FOLDER"
OLD=""
if [ -e "$DIR" ] || [ -L "$DIR" ]; then
    THEIRS="$DIR is already there and this installer did not make it: move it out of $DEVICES first. Nothing was changed."
    [ ! -L "$DIR" ] && [ -d "$DIR" ] || die "$THEIRS"
    if [ -e "$DIR/mpc-plugin.json" ]; then
        [ "$(json_value "$DIR/mpc-plugin.json" id)" = "$ID" ] || die "$THEIRS"
        OLD=$(json_value "$DIR/mpc-plugin.json" version); case "$OLD" in ""|*[!0-9.]*) OLD=old ;; esac
    else   # what an uninstall or a stopped install left (kept copies, the user's own files): fine while nothing there would be replaced
        for f in $FILES $SELF_FILES; do [ ! -e "$DIR/$f" ] || die "$THEIRS"; done
    fi
fi
for f in $FILES $SELF_FILES SHA256SUMS; do
    for p in "$DIR/$f" "$DIR/$f.new"; do [ ! -d "$p" ] || die "$p is a folder, and this add-in has a file of that name: move it away first. Nothing was changed."; done
done
# MPC loads one script of each name, wherever in Devices it is; upper and lower case count as the same, as in the catalog
if [ -d "$DEVICES" ]; then
    for f in $FILES; do
        case "$f" in *.lua) ;; *) continue ;; esac
        other=$(cd "$DEVICES" && find . ! -type d -iname "$f" | grep -v "^\./$FOLDER/[^/]*\$" | head -n 1)
        [ -z "$other" ] || die "$DEVICES/${other#./} has the name of a script in this add-in, and MPC loads only one of them: delete it first, or move it out of $DEVICES. Nothing was changed."
    done
fi

EDITED=""; [ -z "$OLD" ] || EDITED=$(edited_files "$FOLDER")
kept_as() {   # file: the name its copy gets, one that is free or already holds the same text
    n="$1.edited-$OLD"; k="$n"; i=2
    while [ -e "$DIR/$k" ] && [ "$(sha "$DIR/$k")" != "$(sha "$DIR/$1")" ]; do k="$n-$i"; i=$((i + 1)); done
    echo "$k"
}
PROGRAMS=""; for f in $FILES; do if is_program "$FOLDER/$f"; then PROGRAMS="$PROGRAMS${PROGRAMS:+, }$f"; fi; done

BASE="$DEVICES"; [ -d "$BASE" ] || BASE=${DEVICES%/*}
# room for every file at once: they are all staged before the first one is renamed
BLOCK=$(stat -f -c %S "$BASE" 2>/dev/null || true); case "$BLOCK" in ""|*[!0-9]*|0) BLOCK=4096 ;; esac
file_kb() { ls -lnL "$1" 2>/dev/null | awk -v b="$BLOCK" '/^-/ { n = int(($5 + b - 1) / b) * b } END { print int((n + 1023) / 1024) }'; }
NEED=1024
for f in $FILES; do NEED=$((NEED + $(file_kb "$FOLDER/$f"))); done
for f in $EDITED; do NEED=$((NEED + $(file_kb "$DIR/$f"))); done
for f in $SELF_FILES SHA256SUMS; do NEED=$((NEED + $(file_kb "$f"))); done
FREE=$(df -Pk "$BASE" 2>/dev/null | awk 'NR==2 { print $4 }'); case "$FREE" in ""|*[!0-9]*) FREE=$NEED ;; esac   # unknown: let the copy tell
[ "$FREE" -ge "$NEED" ] || die "not enough free space on the drive of $DEVICES: this needs about $(((NEED + 1023) / 1024)) MB, $((FREE / 1024)) MB free. Nothing was changed."

echo "Installing $NAME $VERSION:"
echo "  $DIR/"
[ -z "$PROGRAMS" ] || echo "  MPC runs its programs as root: $PROGRAMS"
for f in $EDITED; do echo "  you changed $f: your copy is kept as $(kept_as "$f")"; done
# the mount that applies is the longest mount point the folder is in (the last one listed of equal length), as in the plugin installer
OPTS=$(cd "$BASE" && D=$(pwd -P) awk '{ m = $2; gsub(/\\040/, " ", m)
    if ((ENVIRON["D"] == m || index(ENVIRON["D"], m (m == "/" ? "" : "/")) == 1) && length(m) >= best) { best = length(m); o = $4 } }
    END { print o }' "${MPC_MOUNTS:-/proc/mounts}" 2>/dev/null)
case ",$OPTS," in *,noexec,*) echo "warning: $DEVICES is on a noexec mount, so MPC will not be able to start this add-in's programs from it" ;; esac
if [ $RESTART = 1 ]; then echo "  then MPC restarts: save your project first"; fi
if [ $YES = 0 ]; then
    printf "Continue? [y/N] "; read -r ok
    case "$ok" in y|Y|yes) ;; *) echo "cancelled"; exit 1 ;; esac
fi

mkdir -p "$DIR"
unstage() { for f in $FILES $EDITED $SELF_FILES SHA256SUMS; do rm -f "${DIR:?}/${f:?}.new"; done; }
# however this ends, no half-made copy stays behind; the folder goes too when nothing was in it
trap 'unstage || true; rmdir "$DIR" 2>/dev/null || true' EXIT
trap 'exit 1' HUP INT TERM   # Ctrl-C or a dropped connection cleans up too
unstage   # what a killed run left, and any link there: a copy would be written to where it points
for f in $EDITED; do   # first, so an edit is never only in a file that is about to be replaced
    k=$(kept_as "$f"); cp "$DIR/$f" "$DIR/$f.new"; chmod 644 "$DIR/$f.new"; mv "$DIR/$f.new" "$DIR/$k"
done
for f in $FILES; do   # executable by content: a copy through a FAT or exFAT card or stick loses the bit
    cp "$FOLDER/$f" "$DIR/$f.new"
    if is_program "$FOLDER/$f"; then chmod 755 "$DIR/$f.new"; else chmod 644 "$DIR/$f.new"; fi
done
for f in $SELF_FILES; do cp "$f" "$DIR/$f.new"; chmod 644 "$DIR/$f.new"; done
HAD=$(installed_files)
write_list() { cat > "$DIR/SHA256SUMS.new"; chmod 644 "$DIR/SHA256SUMS.new"; }
# While files change places, the list names the last version's files and this one's, so whatever stops this script, running it again or
# uninstall.sh finds them all.
{ installed_sums; printf '%s\n' "$SUMS" | while read -r h f; do listed "$f" "$HAD" || echo "$h  $f"; done; } | write_list
sync
trap '' HUP INT TERM   # from here it takes a moment, and finishing leaves a whole version
mv "$DIR/SHA256SUMS.new" "$DIR/SHA256SUMS"
# Renamed, so a running MPC keeps the old files. In an update mpc-plugin.json comes last: until everything is in place it names the version
# that was there, and an update cut off by a power cut is offered again. A first install needs it first, to know the folder as its own.
LAST=""; [ -z "$OLD" ] || LAST=mpc-plugin.json
for f in $SELF_FILES $FILES; do [ "$f" = "$LAST" ] || mv "$DIR/$f.new" "$DIR/$f"; done
for f in $HAD; do   # what the last version had and this one doesn't
    if listed "$f" "$FILES" || [ -d "$DIR/$f" ]; then continue; fi
    for n in $FILES; do [ ! "$DIR/$f" -ef "$DIR/$n" ] || continue 2; done   # a new spelling of the same name on a FAT or exFAT card
    rm -f "${DIR:?}/${f:?}"
done
[ -z "$LAST" ] || mv "$DIR/$LAST.new" "$DIR/$LAST"
printf '%s\n' "$SUMS" | write_list
mv "$DIR/SHA256SUMS.new" "$DIR/SHA256SUMS"
sync
if [ $RESTART = 1 ]; then svc restart "$(mpc_service)"; echo "Done. MPC restarted."
else echo "Done. The add-in starts with MPC's next start."; fi
echo "MPC loads it only while the UNVERIFIED CONTROLLER SCRIPTS enhancement is on."
