# The devices add-in installer (mpc-vst-plugins tools/release/devices, docs/ADDINS.md): shared by install.sh and uninstall.sh, identical in
# every release; only mpc-plugin.json and the add-in's folder differ. tools/release_devices.py puts them together.
# Tests set DEVICES_INSTALL_TEST=1, SYSTEMD_ROOT (a scratch tree holding the unit files), DEVICES_TEST_ROOT (one holding the drives),
# DEVICES_TEST_LOG, MPC_MOUNTS, MPC_TEST_OSV and DEVICES_TEST_MODEL.

SELF_FILES="mpc-plugin.json devices-lib.sh uninstall.sh"   # copied into the installed folder, beside its own SHA256SUMS

svc() {   # systemctl; under test, a log line that also says what the folder holds at that moment
    if [ -n "$DEVICES_INSTALL_TEST" ]; then echo "systemctl $*:" "$DIR"/* >> "${DEVICES_TEST_LOG:-/dev/null}"; return 0; fi
    systemctl "$@"
}

# MPC's service: acvs on stock Gen1/Gen2/Force, inmusic-mpc on some modified ones.
mpc_service() {
    for s in acvs inmusic-mpc; do
        for d in /etc/systemd/system /run/systemd/system /usr/lib/systemd/system /lib/systemd/system; do
            [ -f "$SYSTEMD_ROOT$d/$s.service" ] && { echo "$s"; return; }
        done
    done
    echo acvs
}

# A top-level text value of mpc-plugin.json. release_devices.py writes one key per line, and catalog_check.py checks that this reads the same.
json_value() {   # file key
    sed -n 's/^  "'"$2"'": "\([^"\\]*\)",\{0,1\}$/\1/p' "$1" 2>/dev/null | head -n 1
}

load_manifest() {
    [ -f mpc-plugin.json ] || die "mpc-plugin.json is missing next to this script"
    [ "$(json_value mpc-plugin.json layout)" = devices ] || die "mpc-plugin.json is not a devices add-in's"
    ID=$(json_value mpc-plugin.json id); NAME=$(json_value mpc-plugin.json name); VERSION=$(json_value mpc-plugin.json version)
    FOLDER=$(json_value mpc-plugin.json folder); PKG_ARCH=$(json_value mpc-plugin.json arch); MIN_OS=$(json_value mpc-plugin.json min_os)
    case "$ID" in ""|*[!a-z0-9-]*) die "mpc-plugin.json: bad id '$ID'" ;; esac
    case "$FOLDER" in ""|[!A-Za-z0-9]*|*[!A-Za-z0-9_+-]*) die "mpc-plugin.json: bad folder '$FOLDER'" ;; esac
    case "$VERSION" in [0-9]*.[0-9]*.[0-9]*) ;; *) die "mpc-plugin.json: bad version '$VERSION'" ;; esac
    case "$VERSION$MIN_OS" in *[!0-9.]*) die "mpc-plugin.json: bad version '$VERSION' or min_os '$MIN_OS'" ;; esac
    [ -n "$NAME" ] || NAME="$ID"
}

device_model() {   # "Akai Professional Force"
    if [ -n "$DEVICES_INSTALL_TEST" ]; then echo "$DEVICES_TEST_MODEL"; else tr -d '\000' 2>/dev/null < /proc/device-tree/model || true; fi
}

# Sets DEVICES, the folder MPC reads controller scripts from: -t, else Devices in the content folder of the first drive that has one, in
# the order Addin Restore uses. A drive can hold both content folders (a Force with an old MPC Documents on it, a card used in both): the
# model decides then, and one that cannot be read asks for -t.
find_devices() {
    if [ -n "$DEVICES" ]; then
        case "$DEVICES" in /*) ;; *) die "-t must be an absolute path" ;; esac
        DEVICES=${DEVICES%/}
        case "$DEVICES/" in */./*|*/../*|*//*) die "the folder may not contain . or .. segments" ;; esac
        [ "${DEVICES##*/}" = Devices ] || die "-t must name a Devices folder: .../MPC Documents/Devices"
        [ -d "${DEVICES%/*}" ] || die "${DEVICES%/*} does not exist"
        return 0
    fi
    for r in /nvme /sdcard /data/UserData /storage; do
        r="$DEVICES_TEST_ROOT$r"
        if [ -d "$r/MPC Documents" ] && [ -d "$r/Force Documents" ]; then
            case "$(device_model)" in
                *Force*) DEVICES="$r/Force Documents/Devices"; return 0 ;;
                *MPC*) DEVICES="$r/MPC Documents/Devices"; return 0 ;;
            esac
            die "$r has both MPC Documents and Force Documents: name the right one with -t \"$r/<one of them>/Devices\""
        fi
        for c in "MPC Documents" "Force Documents"; do
            [ -d "$r/$c" ] && { DEVICES="$r/$c/Devices"; return 0; }
        done
    done
    die "no MPC Documents or Force Documents folder on /nvme, /sdcard, /data/UserData or /storage: name the folder with -t"
}

sha() { sha256sum < "$1" | cut -d' ' -f1; }
is_elf() { case "$(dd if="$1" bs=4 count=1 2>/dev/null | tr -d '\000\177')" in ELF*) return 0 ;; esac; return 1; }
is_program() { case "$(dd if="$1" bs=4 count=1 2>/dev/null | tr -d '\000\177')" in ELF*|'#!'*) return 0 ;; esac; return 1; }
installed_sums() {   # "<sha256>  <file>" for each file the installed version put in $DIR; anything that is not a plain file name is left out
    [ ! -f "$DIR/SHA256SUMS" ] || sed -n 's/^\([0-9a-f]\{64\}\)  \([A-Za-z0-9][A-Za-z0-9._+-]*\)$/\1  \2/p' "$DIR/SHA256SUMS"
}
installed_files() { installed_sums | cut -c67-; }
listed() { printf '%s\n' "$2" | grep -qxF -- "$1"; }   # name list

# The files in $DIR that hold the user's own changes: installed files that are no longer what was installed and, where $1 is the folder of
# a new version, not what comes now either; and files of the user's that the new version would replace. The add-in's binaries are left out.
edited_files() {   # [new folder]
    installed_sums | while read -r h f; do
        [ -f "$DIR/$f" ] || continue
        now=$(sha "$DIR/$f")
        [ "$now" != "$h" ] || continue
        [ -z "$1" ] || [ ! -f "$1/$f" ] || [ "$now" != "$(sha "$1/$f")" ] || continue
        is_elf "$DIR/$f" || echo "$f"
    done
    [ -n "$1" ] || return 0
    had=$(installed_files)
    for f in "$1"/*; do
        f=${f##*/}
        [ -f "$DIR/$f" ] && ! listed "$f" "$had" || continue
        now=$(sha "$DIR/$f")
        [ "$now" = "$(sha "$1/$f")" ] || installed_sums | grep -q "^$now " || echo "$f"   # what was installed under another spelling is no edit
    done
    return 0
}
