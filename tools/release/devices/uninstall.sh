#!/bin/sh
# Remove a devices add-in (the one mpc-plugin.json describes): delete the files its installer put in its folder in MPC's Devices folder, and
# the folder once that is empty, then restart MPC. Files you added there stay, and so do the copies an update kept of scripts you edited.
#   sh uninstall.sh [-y] [-n] [-t <Devices folder>]
# The installed folder holds a copy of this script, which removes the folder it is in.
# mpc-vst-plugins tools/release/devices: identical in every devices add-in release (docs/ADDINS.md).
set -e
cd "$(dirname "$0")"
YES=0; RESTART=1; DEVICES=""; DEFER=1
die() { echo "error: $*" >&2; exit 1; }
while [ $# -gt 0 ]; do
    case "$1" in
        -y) YES=1; shift ;;
        -n) RESTART=0; shift ;;
        -t) [ -n "$2" ] || die "-t needs a folder"; DEVICES="$2"; shift 2 ;;
        *) die "usage: sh uninstall.sh [-y] [-n] [-t <Devices folder>]" ;;
    esac
done
. ./devices-lib.sh
load_manifest
[ -n "$DEVICES_INSTALL_TEST" ] || [ "$(id -u)" = 0 ] || die "run as root"
if [ -f install.sh ] || [ -n "$DEVICES" ]; then find_devices; DIR="$DEVICES/$FOLDER"; else DIR=$(pwd); fi   # the release, or the installed copy
[ ! -L "$DIR" ] && [ "$(json_value "$DIR/mpc-plugin.json" id)" = "$ID" ] || die "$NAME is not installed in $DIR"
echo "Removing $NAME $(json_value "$DIR/mpc-plugin.json" version) from $DIR/"
for f in $(edited_files); do echo "  you changed $f: your changes go with it"; done
if [ $YES = 0 ]; then
    printf "Remove it%s? [y/N] " "$([ $RESTART = 1 ] && echo ' and restart MPC')"; read -r ok
    case "$ok" in y|Y|yes) ;; *) echo "cancelled"; exit 1 ;; esac
fi
FILES=$(installed_files)
cd /
trap '' HUP INT TERM   # a dropped connection doesn't stop it halfway
for f in $FILES devices-lib.sh uninstall.sh SHA256SUMS mpc-plugin.json; do   # the manifest last: without it this folder is nobody's
    for p in "${DIR:?}/${f:?}.new" "${DIR:?}/${f:?}"; do [ -d "$p" ] && [ ! -L "$p" ] || rm -f "$p"; done   # a folder there is the user's
done
rmdir "$DIR" 2>/dev/null || echo "kept $DIR: other files are still in it"
sync
if [ $RESTART = 1 ]; then svc restart "$(mpc_service)"; fi   # after the files are gone: MPC reads its scripts at its start
echo "Removed $NAME."
