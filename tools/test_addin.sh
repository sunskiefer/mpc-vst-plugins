#!/usr/bin/env bash
# The addin installer (tools/release/addin: install.sh, uninstall.sh, addin-lib.sh) against scratch systemd layouts, with two
# addins side by side: the cases listed in docs/ADDINS.md, Tests. BUSYBOX=/path/to/busybox runs them in the device's shell (the
# default when busybox is installed).
set -euo pipefail
cd "$(dirname "$0")/release/addin"
SH="sh"; BB="${BUSYBOX:-$(command -v busybox || true)}"; [ -n "$BB" ] && SH="$BB sh"
T=$(mktemp -d); trap 'chmod -R u+w "$T"; rm -rf "$T"' EXIT
fails=0
ok() { echo "ok   $1"; }
bad() { echo "FAIL $1"; fails=$((fails + 1)); }
# The devices' BusyBox (1.36.1) has no head -c and no head -<N> (docs/NOTES.md, 2026-11-09); a full BusyBox or the host has.
if grep -nE 'head +-c|head +-[0-9]' ./*.sh; then bad "the installer uses head -c or head -<N>"; else ok "no head -c or head -<N> in the installer"; fi
elf() {   # elf <file> <class+data> <e_type> <e_machine>: the first 20 bytes of an ELF header, then padding
    printf "\\177ELF$2\\001\\000\\000\\000\\000\\000\\000\\000\\000\\000$3$4padding" > "$1"
}
pkg() {   # pkg <id>: a package folder for a fake addin
    rm -rf "$T/pkg-$1"; mkdir -p "$T/pkg-$1"
    cp install.sh uninstall.sh addin-lib.sh "$T/pkg-$1/"
    printf '{"arch": "armv7"}\n' > "$T/pkg-$1/mpc-plugin.json"   # install.sh reads "arch" from this for the device check
    printf 'ADDIN_ID=%s\nADDIN_NAME="Test %s"\nADDIN_SO=lib%s.so\nADDIN_CONF=%s.conf\nADDIN_FILES="%s.dat"\nADDIN_DONE="see %s"\nADDIN_VERSION=1.2.3\n' "$1" "$1" "$1" "$1" "$1" "$1" > "$T/pkg-$1/addin.manifest"
    elf "$T/pkg-$1/lib$1.so" '\001\001' '\003\000' '\050\000'; echo "default=1" > "$T/pkg-$1/$1.conf"; echo data > "$T/pkg-$1/$1.dat"
}
run() {   # run <id> <script> [args]: as the device would, with the addin folder under the scratch tree
    ADDIN_INSTALL_TEST=1 SYSTEMD_ROOT="$T/root" ADDIN_TEST_LOG="$T/log" $SH "$T/pkg-$1/$2" -y -t "$T/addins/$1" "${@:3}" > "$T/out" 2>&1 || { cat "$T/out"; return 1; }
}
A="$T/addins/a/liba.so"; B="$T/addins/b/libb.so"
unit() { mkdir -p "$T/root/usr/lib/systemd/system"; printf '[Unit]\nDescription=MPC\n\n[Service]\n%s\nExecStart=/usr/bin/az01-launch-MPC\n' "$1" > "$T/root/usr/lib/systemd/system/acvs.service"; }
line() { grep '^Environment' "$T/root/usr/lib/systemd/system/acvs.service" || true; }
fresh() { [ ! -d "$T/root" ] || chmod -R u+w "$T/root"; rm -rf "$T/root" "$T/addins" "$T/log"; pkg a; pkg b; }
ro() { chmod "$1" "$T/root/usr/lib/systemd/system" "$T/root/usr/lib/systemd/system/acvs.service"; }   # a-w | u+w
DROP="$T/root/etc/systemd/system/acvs.service.d/90-mpc-addins.conf"
printf '/dev/root / ext4 rw,relatime 0 0\n' > "$T/mounts-plain"; export ADDIN_MOUNTS="$T/mounts-plain"   # no /etc overlay unless a case says so

# 1. the service already preloads two libraries (the stock layout with a mouse and a MIDI shim)
fresh; unit 'Environment=LD_PRELOAD=/usr/lib/x.so:/usr/lib/y.so'
run a install.sh
[ "$(line)" = "Environment=LD_PRELOAD=/usr/lib/x.so:/usr/lib/y.so:$A" ] && ok "appended to the existing list" || bad "append: $(line)"
[ -f "$T/root/usr/lib/systemd/system/acvs.service.bak-mpc-addins" ] && ok "backup kept" || bad "no backup"
[ -f "$A" ] && [ -f "$T/addins/a/a.conf" ] && [ -f "$T/addins/a/a.dat" ] && ok "files installed" || bad "files"
grep -q "systemctl restart acvs" "$T/log" && grep -q "see a" "$T/out" && ok "MPC restarted, done line shown" || bad "restart/done"
echo "mine=1" > "$T/addins/a/a.conf"; echo old > "$T/addins/a/a.dat"
run a install.sh -n
[ "$(line)" = "Environment=LD_PRELOAD=/usr/lib/x.so:/usr/lib/y.so:$A" ] && ok "installing again changes nothing" || bad "idempotent: $(line)"
grep -q "mine=1" "$T/addins/a/a.conf" && grep -q data "$T/addins/a/a.dat" && ok "settings kept, data files replaced" || bad "conf/data"
for f in addin.manifest addin-lib.sh uninstall.sh; do cmp -s "$T/pkg-a/$f" "$T/addins/a/$f" || bad "$f not copied into the folder"; done
grep -q "Test a 1.2.3" "$T/out" && ok "the folder carries its uninstaller; the version is shown" || bad "self files / version"
[ "$(grep -c restart "$T/log")" = 1 ] && ok "-n doesn't restart" || bad "-n restarted"
run b install.sh
[ "$(line)" = "Environment=LD_PRELOAD=/usr/lib/x.so:/usr/lib/y.so:$A:$B" ] && ok "a second addin joins the list" || bad "second: $(line)"
run a uninstall.sh
[ "$(line)" = "Environment=LD_PRELOAD=/usr/lib/x.so:/usr/lib/y.so:$B" ] && [ ! -e "$T/addins/a" ] && [ -f "$B" ] \
  && ok "uninstalling one leaves the other" || bad "uninstall one: $(line)"
run b uninstall.sh
[ "$(line)" = "Environment=LD_PRELOAD=/usr/lib/x.so:/usr/lib/y.so" ] && ok "back to the original line" || bad "restore: $(line)"
[ ! -e "$T/root/usr/lib/systemd/system/acvs.service.bak-mpc-addins" ] && ok "the backup goes once the unit is as it was" || bad "backup left behind"
fresh; unit 'Environment=LD_PRELOAD=/usr/lib/x.so'; run a install.sh
sed -i 's/^Description=MPC/Description=MPC changed/' "$T/root/usr/lib/systemd/system/acvs.service"; run a uninstall.sh
[ -f "$T/root/usr/lib/systemd/system/acvs.service.bak-mpc-addins" ] && ok "a unit changed since keeps its backup" || bad "backup of a changed unit removed"

# 2. quoted, space-separated, with another variable on the line
fresh; unit 'Environment="LD_PRELOAD=/usr/lib/x.so /usr/lib/y.so" FOO=1'
run a install.sh
[ "$(line)" = "Environment=\"LD_PRELOAD=/usr/lib/x.so:/usr/lib/y.so:$A\" FOO=1" ] && ok "quoted form" || bad "quoted: $(line)"
run a uninstall.sh
[ "$(line)" = 'Environment="LD_PRELOAD=/usr/lib/x.so:/usr/lib/y.so" FOO=1' ] && ok "quoted form uninstall" || bad "quoted uninstall: $(line)"

# 3. nothing preloaded yet: one shared drop-in for both addins, gone with the last one
fresh; unit 'Restart=always'
run a install.sh
grep -qx "Environment=LD_PRELOAD=$A" "$DROP" && ok "a drop-in when nothing preloads" || bad "drop-in"
run b install.sh
grep -qx "Environment=LD_PRELOAD=$A:$B" "$DROP" && [ "$(ls "$(dirname "$DROP")" | wc -l)" = 1 ] && ok "the second addin shares it" || bad "shared drop-in: $(cat "$DROP")"
run a uninstall.sh
grep -qx "Environment=LD_PRELOAD=$B" "$DROP" && ok "uninstalling the first keeps the drop-in for the second" || bad "drop-in after a: $(cat "$DROP" 2>&1)"
run b uninstall.sh
[ ! -e "$DROP" ] && ok "the drop-in goes with the last addin" || bad "drop-in left"

# 3b. removing from the installed folder itself, without the release, and reinstalling from it
fresh; unit 'Environment=LD_PRELOAD=/usr/lib/x.so'
run a install.sh
selfrun() { ADDIN_INSTALL_TEST=1 SYSTEMD_ROOT="$T/root" ADDIN_TEST_LOG="$T/log" $SH "$T/addins/a/$1" -y -n -t "$T/addins/a" > "$T/out" 2>&1 || cat "$T/out"; }
for f in addin.manifest addin-lib.sh uninstall.sh install.sh mpc-plugin.json; do [ -f "$T/addins/a/$f" ] || bad "$f not copied into the folder"; done
selfrun uninstall.sh
[ "$(line)" = "Environment=LD_PRELOAD=/usr/lib/x.so" ] && [ ! -e "$T/addins/a" ] && ok "the folder's own uninstall.sh removes it" || bad "self uninstall: $(line)"

# 3c. the folder's own install.sh redoes the shared drop-in after a reboot wipes /run (the Live III scenario, case
# 16 above): the installed folder is on /data, which survives, with install.sh/mpc-plugin.json/addin-lib.sh copied
# into it, so it can redo the LD_PRELOAD entry without the original release zip. This is what the USB stick's
# run.sh does for every installed addin on each boot it is inserted.
printf '/dev/root / ext4 ro,relatime 0 0\n' > "$T/mounts-ro-noovl"; export ADDIN_MOUNTS="$T/mounts-ro-noovl"
fresh; unit 'Environment=LD_PRELOAD=/usr/lib/x.so'; ro a-w
ADDIN_REMOUNT_FAILS=1 run a install.sh
RUNDROP="$T/root/run/systemd/system/acvs.service.d/90-mpc-addins.conf"
grep -qx "Environment=LD_PRELOAD=/usr/lib/x.so:$A" "$RUNDROP" || bad "setup: expected the /run drop-in"
rm -rf "$T/pkg-a" "$T/root/run"   # the release is gone and /run is wiped, as after a reboot; /data (addins/) stays
ADDIN_REMOUNT_FAILS=1 selfrun install.sh
grep -qx "Environment=LD_PRELOAD=/usr/lib/x.so:$A" "$RUNDROP" && ok "the folder's own install.sh redoes the /run drop-in after a reboot, without the release" || bad "self install after reboot: $(cat "$T/out")"
export ADDIN_MOUNTS="$T/mounts-plain"

# 4. a line holding only this addin: uninstall drops the assignment
fresh; unit "Environment=LD_PRELOAD=$A"
run a uninstall.sh
[ -z "$(line)" ] && ok "a line holding only this addin goes away" || bad "only: $(line)"

# 5. another drop-in sets LD_PRELOAD (it wins over the unit): that one is edited
fresh; unit 'Environment=LD_PRELOAD=/usr/lib/x.so'
mkdir -p "$T/root/etc/systemd/system/acvs.service.d"
printf '[Service]\nEnvironment=LD_PRELOAD=/usr/lib/x.so:/data/nam.so\n' > "$T/root/etc/systemd/system/acvs.service.d/10-nam.conf"
run a install.sh
grep -qx "Environment=LD_PRELOAD=/usr/lib/x.so:/data/nam.so:$A" "$T/root/etc/systemd/system/acvs.service.d/10-nam.conf" \
  && [ "$(line)" = "Environment=LD_PRELOAD=/usr/lib/x.so" ] && ok "the winning drop-in is the one edited" || bad "drop-in precedence"

# 6. the inmusic-mpc service name
fresh; mkdir -p "$T/root/usr/lib/systemd/system"; printf '[Service]\nEnvironment=LD_PRELOAD=/usr/lib/x.so\n' > "$T/root/usr/lib/systemd/system/inmusic-mpc.service"
run a install.sh
grep -qF "$A" "$T/root/usr/lib/systemd/system/inmusic-mpc.service" && grep -q "restart inmusic-mpc" "$T/log" && ok "inmusic-mpc service" || bad "inmusic-mpc"

# 7. the unit is on a read-only root (as on the devices): the shared drop-in repeats its list, then the addins
fresh; unit 'Environment=LD_PRELOAD=/usr/lib/x.so:/usr/lib/y.so'; ro a-w
U0=$(cat "$T/root/usr/lib/systemd/system/acvs.service")
run a install.sh; run b install.sh; out=$(cat "$T/out")
case "$out" in *"the list from $T/root/usr/lib/systemd/system/acvs.service, then the addins"*) ok "the second install names the unit's list, not the drop-in" ;;
  *) bad "second install's summary: $(echo "$out" | tr "\n" "/")" ;; esac
grep -qx "Environment=LD_PRELOAD=/usr/lib/x.so:/usr/lib/y.so:$A:$B" "$DROP" && grep -qx "# base: /usr/lib/x.so:/usr/lib/y.so" "$DROP" \
  && [ "$(cat "$T/root/usr/lib/systemd/system/acvs.service")" = "$U0" ] && ok "read-only unit: the drop-in carries its list" || bad "read-only: $(cat "$DROP" 2>&1)"
ro u+w; unit 'Environment=LD_PRELOAD=/usr/lib/x.so:/usr/lib/z.so'; ro a-w   # a firmware update changes the unit
run a install.sh -n
grep -qx "Environment=LD_PRELOAD=/usr/lib/x.so:/usr/lib/z.so:$A:$B" "$DROP" && ok "a new base list is picked up, addins kept" || bad "rebase: $(cat "$DROP")"
run a uninstall.sh
grep -qx "Environment=LD_PRELOAD=/usr/lib/x.so:/usr/lib/z.so:$B" "$DROP" && ok "read-only unit: uninstalling one keeps the other" || bad "ro uninstall: $(cat "$DROP")"
run b uninstall.sh
[ ! -e "$DROP" ] && [ ! -e "$(dirname "$DROP")" ] && ok "read-only unit: the drop-in goes with the last addin" || bad "ro drop-in left"
fresh; unit 'Environment="LD_PRELOAD=/usr/lib/x.so /usr/lib/y.so" FOO=1'; ro a-w
run a install.sh
grep -qx "Environment=LD_PRELOAD=/usr/lib/x.so:/usr/lib/y.so:$A" "$DROP" && ok "read-only unit, quoted list" || bad "ro quoted: $(cat "$DROP")"
fresh; unit 'Restart=always'; ro a-w
run a install.sh
grep -qx "Environment=LD_PRELOAD=$A" "$DROP" && ok "read-only unit without LD_PRELOAD" || bad "ro none: $(cat "$DROP")"

# 8. refusals: odd folders, bad manifests, missing files
refused() {   # refused <what> <id> [args]: install must fail
    if ADDIN_INSTALL_TEST=1 SYSTEMD_ROOT="$T/root" $SH "$T/pkg-$2/install.sh" -y "${@:3}" >/dev/null 2>&1; then bad "$1 accepted"; else ok "$1 refused"; fi
}
fresh; unit 'Environment=LD_PRELOAD=/usr/lib/x.so'
refused "an odd folder" a -t '/data/x;rm'
refused "a relative folder" a -t 'rel/dir'
for m in 'ADDIN_VERSION=1.x' 'ADDIN_VERSION="1.0.0;x"' 'ADDIN_CONF=uninstall.sh' 'ADDIN_FILES=addin-lib.sh' 'ADDIN_ID="../x"' 'ADDIN_ID=' 'ADDIN_SO=../../usr/lib/evil.so' 'ADDIN_SO=liba.txt' 'ADDIN_CONF=/etc/passwd' 'ADDIN_FILES="ok.dat ../x"' 'ADDIN_WEB_PORT=99999' 'ADDIN_WEB_PORT=x1' 'ADDIN_WEB_PATH=/files/' 'ADDIN_LOGIN=yes'; do
    pkg a; echo "$m" >> "$T/pkg-a/addin.manifest"; refused "manifest $m" a -t "$T/addins/a"
done
pkg a; rm "$T/pkg-a/a.dat"; refused "a missing file" a -t "$T/addins/a"
[ "$(line)" = "Environment=LD_PRELOAD=/usr/lib/x.so" ] && ok "refusals changed nothing" || bad "a refusal changed the unit: $(line)"
pkg a; echo n | ADDIN_INSTALL_TEST=1 SYSTEMD_ROOT="$T/root" $SH "$T/pkg-a/install.sh" > "$T/out" 2>&1 || true
grep -q "/data/mpc-addins/a/" "$T/out" && grep -q cancelled "$T/out" && [ "$(line)" = "Environment=LD_PRELOAD=/usr/lib/x.so" ] \
  && ok "the default folder is /data/mpc-addins/<id>; answering no changes nothing" || bad "default folder / cancel: $(cat "$T/out")"

# 9. the library is checked before it goes into LD_PRELOAD
fresh; unit 'Environment=LD_PRELOAD=/usr/lib/x.so'
pkg a; echo so > "$T/pkg-a/liba.so"; refused "a .so that is not ELF" a -t "$T/addins/a"
pkg a; elf "$T/pkg-a/liba.so" '\002\001' '\003\000' '\050\000'; refused "a 64-bit .so" a -t "$T/addins/a"
pkg a; elf "$T/pkg-a/liba.so" '\001\001' '\003\000' '\076\000'; refused "an x86-64 .so" a -t "$T/addins/a"
pkg a; elf "$T/pkg-a/liba.so" '\001\001' '\002\000' '\050\000'; refused "an ARM executable" a -t "$T/addins/a"
[ "$(line)" = "Environment=LD_PRELOAD=/usr/lib/x.so" ] && [ ! -e "$T/addins/a" ] && ok "a bad .so changes nothing" || bad "bad .so: $(line)"

# 10. uninstall only ever deletes what the addin installed, in a folder named after it
uremoved() {   # uremoved <what> <folder>: uninstall must refuse, and the folder must survive
    mkdir -p "$2" 2>/dev/null || true
    if ADDIN_INSTALL_TEST=1 SYSTEMD_ROOT="$T/root" ADDIN_TEST_LOG="$T/log" $SH "$T/pkg-a/uninstall.sh" -y -n -t "$2" >/dev/null 2>&1; then bad "uninstall -t $1 accepted"; else ok "uninstall -t $1 refused"; fi
}
fresh; unit 'Environment=LD_PRELOAD=/usr/lib/x.so'
mkdir -p "$T/victim/a"; echo keep > "$T/victim/keep"
uremoved "/" /
uremoved "/etc" /etc
uremoved "a folder not named after the addin" "$T/victim"
uremoved "with a .. segment" "$T/victim/x/../a"
uremoved "with a . segment" "$T/victim/./a"
uremoved "ending in /" "$T/victim/a/"
[ -f "$T/victim/keep" ] && [ -d /etc ] && ok "refused uninstalls deleted nothing" || bad "a refused uninstall deleted files"
run a install.sh; echo mine > "$T/addins/a/notes.txt"
run a uninstall.sh
[ -f "$T/addins/a/notes.txt" ] && [ ! -e "$T/addins/a/liba.so" ] && [ ! -e "$T/addins/a/a.conf" ] && [ ! -e "$T/addins/a/uninstall.sh" ] && grep -q "kept" "$T/out" \
  && ok "uninstall deletes the addin's files and keeps the user's" || bad "uninstall with a user file: $(ls "$T/addins/a" 2>&1)"

# 11. the shared drop-in records its format; an older installer leaves a newer one alone
fresh; unit 'Restart=always'; ro a-w
run a install.sh
grep -qx "# lib: 2" "$DROP" && ok "the drop-in records its format" || bad "no lib line: $(cat "$DROP")"
sed -i 's/^# lib: 2$/# lib: 99/' "$DROP"; cp "$DROP" "$T/drop.before"
refused "a drop-in from a newer installer (install)" b -t "$T/addins/b"
if ADDIN_INSTALL_TEST=1 SYSTEMD_ROOT="$T/root" $SH "$T/pkg-a/uninstall.sh" -y -n -t "$T/addins/a" >/dev/null 2>&1; then bad "uninstall under a newer drop-in accepted"; else ok "a drop-in from a newer installer (uninstall) refused"; fi
cmp -s "$DROP" "$T/drop.before" && [ -f "$A" ] && ok "a newer drop-in is left as it was" || bad "a newer drop-in changed"
sed -i '/^# lib:/d' "$DROP"
run b install.sh
grep -qx "# lib: 2" "$DROP" && grep -qx "Environment=LD_PRELOAD=$A:$B" "$DROP" && ok "a drop-in without a format line is read as format 2" || bad "old drop-in: $(cat "$DROP")"

# 12. a firmware mod's card: its boot.sh exports LD_PRELOAD from a file the AddOns/run_*.sh scripts fill in, so the installer
# writes a hook (and arms the file now); the hook is idempotent; uninstall removes both
fresh; unit 'Restart=always'; ro a-w
export MOCKBA_PRELOAD_FILE="$T/shm-ld" MOCKBA_MMPATH="$T/shm-mm" MOCKBA_ROOTS="$T/none"
mkdir -p "$T/card/MockbaMod" "$T/card/AddOns"; : > "$T/card/MockbaMod/env.sh"; echo "$T/card" > "$MOCKBA_MMPATH"
echo "/m/mockbaMagic.so /m/anyctrl.so " > "$MOCKBA_PRELOAD_FILE"
run a install.sh
H="$T/card/AddOns/run_a.sh"
[ -x "$H" ] && grep -qF "$A" "$MOCKBA_PRELOAD_FILE" && grep -qF "/m/mockbaMagic.so" "$MOCKBA_PRELOAD_FILE" \
  && ok "MockbaMod: hook written and the preload file armed" || bad "mockba install: $(cat "$MOCKBA_PRELOAD_FILE" 2>&1)"
sed -i "s| *$A||" "$MOCKBA_PRELOAD_FILE"; $SH "$H"; $SH "$H"
[ "$(grep -o "$A" "$MOCKBA_PRELOAD_FILE" | wc -l)" = 1 ] && ok "MockbaMod: the hook arms once, however often it runs" || bad "hook: $(cat "$MOCKBA_PRELOAD_FILE")"
cp "$MOCKBA_PRELOAD_FILE" "$T/ld.before"; $SH "$H" kill; cmp -s "$MOCKBA_PRELOAD_FILE" "$T/ld.before" && ok "MockbaMod: the hook leaves the file alone on kill" || bad "kill changed the file"
run a uninstall.sh
[ ! -e "$H" ] && ! grep -qF "$A" "$MOCKBA_PRELOAD_FILE" && grep -qF "/m/anyctrl.so" "$MOCKBA_PRELOAD_FILE" && ok "MockbaMod: uninstall removes the hook and only this addin" || bad "mockba uninstall: $(cat "$MOCKBA_PRELOAD_FILE") $(ls "$T/card/AddOns")"
fresh; rm -rf "$T/card"; run a install.sh
[ ! -e "$T/card" ] && ok "no MockbaMod: nothing extra is written" || bad "wrote files without MockbaMod"
unset MOCKBA_PRELOAD_FILE MOCKBA_MMPATH MOCKBA_ROOTS

# 13. ADDIN_NETWORK: a first interactive install asks about bind; -y and reinstalls leave it
fresh; unit 'Restart=always'; ro a-w
echo 'ADDIN_NETWORK=1' >> "$T/pkg-a/addin.manifest"; echo 'bind=127.0.0.1' > "$T/pkg-a/a.conf"
printf 'y\ny\n' | ADDIN_INSTALL_TEST=1 SYSTEMD_ROOT="$T/root" ADDIN_TEST_LOG="$T/log" $SH "$T/pkg-a/install.sh" -t "$T/addins/a" > "$T/out" 2>&1
grep -qx 'bind=0.0.0.0' "$T/addins/a/a.conf" && ok "ADDIN_NETWORK: a yes opens it" || bad "bind: $(cat "$T/addins/a/a.conf") $(cat "$T/out")"
fresh; echo 'ADDIN_NETWORK=1' >> "$T/pkg-a/addin.manifest"; echo 'bind=127.0.0.1' > "$T/pkg-a/a.conf"
printf 'y\nn\n' | ADDIN_INSTALL_TEST=1 SYSTEMD_ROOT="$T/root" ADDIN_TEST_LOG="$T/log" $SH "$T/pkg-a/install.sh" -t "$T/addins/a" > "$T/out" 2>&1
grep -q "It has no login" "$T/out" && ok "ADDIN_NETWORK: without ADDIN_LOGIN the question says it has no login" || bad "prompt: $(cat "$T/out")"
run a install.sh
grep -qx 'bind=127.0.0.1' "$T/addins/a/a.conf" && ok "ADDIN_NETWORK: a no, and -y, keep it local" || bad "bind: $(cat "$T/addins/a/a.conf")"
fresh; printf 'ADDIN_NETWORK=1\nADDIN_LOGIN=1\nADDIN_WEB_PORT=6790\nADDIN_WEB_PORT_SETTING=port\nADDIN_WEB_PATH=/a/\n' >> "$T/pkg-a/addin.manifest"; echo 'bind=127.0.0.1' > "$T/pkg-a/a.conf"
printf 'y\nn\n' | ADDIN_INSTALL_TEST=1 SYSTEMD_ROOT="$T/root" ADDIN_TEST_LOG="$T/log" $SH "$T/pkg-a/install.sh" -t "$T/addins/a" > "$T/out" 2>&1
grep -q "It asks for a password" "$T/out" && ! grep -q "It has no login" "$T/out" && ok "ADDIN_LOGIN=1: the question says it asks for a password (web keys accepted)" || bad "prompt: $(cat "$T/out")"

# 13b. the root can be made writable but not read-only again (busy, just after MPC restarted): a warning, and the install goes on
fresh; unit 'Environment=LD_PRELOAD=/usr/lib/x.so'
printf '/dev/root / ext4 ro,relatime 0 0\n' > "$T/mounts-ro"
ADDIN_MOUNTS="$T/mounts-ro" ADDIN_REMOUNT_RO_FAILS=1 run a install.sh && [ -f "$A" ] && { grep -qs "$A" "$DROP" || line | grep -q "$A"; } && grep -q "still writable" "$T/out" \
  && ok "a busy root: the install warns and finishes" || bad "busy root: $(cat "$T/out")"

# 14. /etc is an overlay that systemd mounts after reading its units (MPC OS 3.x), on a read-only root: the drop-in alone is
# not seen at boot, so the first install adds a reload unit pulled in by MPC's service, and the last uninstall removes it
fresh; unit 'Environment=LD_PRELOAD=/usr/lib/x.so'; ro a-w; chmod u+w "$T/root/usr/lib/systemd/system"   # the remount makes the root writable
printf '/dev/root / ext4 ro,relatime 0 0\noverlay /etc overlay rw,lowerdir=/etc,upperdir=/data/system/etc/overlay 0 0\n' > "$T/mounts-ovl"
export ADDIN_MOUNTS="$T/mounts-ovl"
BU="$T/root/usr/lib/systemd/system/mpc-addins-reload.service"; BW="$T/root/usr/lib/systemd/system/acvs.service.wants/mpc-addins-reload.service"
run a install.sh
grep -qx "After=etc.mount" "$BU" && grep -qx "Before=acvs.service" "$BU" && grep -qx "ExecStart=-/bin/systemctl daemon-reload" "$BU" \
  && grep -qx "ConditionDirectoryNotEmpty=/etc/systemd/system/acvs.service.d" "$BU" && [ "$(readlink "$BW")" = "../mpc-addins-reload.service" ] \
  && ok "overlay /etc: a reload unit, pulled in by MPC's service" || bad "boot unit: $(cat "$BU" 2>&1)"
grep -q "mount -o remount,rw /" "$T/log" && [ "$(tail -n 3 "$T/log" | grep -c 'remount,ro /')" = 1 ] && ok "overlay /etc: the root is made writable for it, then read-only again" || bad "remount: $(cat "$T/log")"
n=$(grep -c remount "$T/log"); run b install.sh
[ "$(grep -c remount "$T/log")" = "$n" ] && ok "overlay /etc: a second addin leaves the root alone" || bad "second addin remounted"
run a uninstall.sh
[ -f "$BU" ] && [ -L "$BW" ] && ok "overlay /etc: the unit stays while an addin is left" || bad "unit removed early"
run b uninstall.sh
[ ! -e "$BU" ] && [ ! -e "$BW" ] && [ ! -e "$(dirname "$BW")" ] && ok "overlay /etc: the last uninstall removes the unit" || bad "unit left: $(ls "$(dirname "$BU")")"
fresh; unit 'Environment=LD_PRELOAD=/usr/lib/x.so'; run a install.sh   # a writable unit is edited in place: no drop-in, no unit
[ ! -e "$BU" ] && ! grep -q remount "$T/log" && ok "overlay /etc, unit edited in place: no reload unit" || bad "unit for an in-place edit"
fresh; unit 'Restart=always'; ro a-w; chmod u+w "$T/root/usr/lib/systemd/system"
printf '# written by someone else\n' > "$BU"; run a install.sh; cp "$T/out" "$T/out.a"; run a uninstall.sh
[ "$(cat "$BU")" = "# written by someone else" ] && grep -q "not written by this installer" "$T/out.a" && ok "overlay /etc: a unit of the same name that is not ours is never touched" || bad "foreign unit: $(cat "$BU")"
export ADDIN_MOUNTS="$T/mounts-plain"; fresh; unit 'Restart=always'; ro a-w; chmod u+w "$T/root/usr/lib/systemd/system"; run a install.sh
[ ! -e "$BU" ] && ! grep -q remount "$T/log" && ok "no /etc overlay: no reload unit, no remount" || bad "unit without an overlay"

# 15. a read-only root with NO /etc overlay at all (a verity rootfs, e.g. Gen2 Live III: /etc sits directly on the
# read-only root, nothing mounts an overlay over it) -- unlike case 7's "unit is read-only", here the shared drop-in's
# own folder needs the same remount boot_reload_add already does for its unit, which preload_add/preload_remove did
# not do (found on a real device: install failed with "Read-only file system" writing the drop-in)
printf '/dev/root / ext4 ro,relatime 0 0\n' > "$T/mounts-ro-noovl"; export ADDIN_MOUNTS="$T/mounts-ro-noovl"
fresh; unit 'Environment=LD_PRELOAD=/usr/lib/x.so'; ro a-w; chmod u+w "$T/root"   # the remount makes / (so etc/) writable
run a install.sh
grep -qx "Environment=LD_PRELOAD=/usr/lib/x.so:$A" "$DROP" && ok "read-only root, no /etc overlay, remount works: the drop-in is written to /etc" || bad "ro/no-overlay write: $(cat "$T/out")"
[ "$(grep -c 'mount -o remount,rw /' "$T/log")" = 2 ] && [ "$(grep -c 'mount -o remount,ro /' "$T/log")" = 2 ] \
  && ok "remounted twice (resolving where the drop-in goes, then the real write), rw/ro paired each time" || bad "remount count: $(cat "$T/log")"
run a uninstall.sh
[ ! -e "$DROP" ] && grep -q "mount -o remount,rw /" "$T/log" && ok "uninstall also remounts to remove the drop-in" || bad "uninstall remount: $(cat "$T/log")"

# 16. same, but the remount itself is refused outright (true dm-verity, not just a plain ro mount -- found on the
# real Live III: "mount: /: cannot remount /dev/root read-write, is write-protected"): the drop-in goes to /run
# (tmpfs) instead, with a clear non-persistence warning, rather than failing the install
fresh; unit 'Environment=LD_PRELOAD=/usr/lib/x.so'; ro a-w
RUNDROP="$T/root/run/systemd/system/acvs.service.d/90-mpc-addins.conf"
ADDIN_REMOUNT_FAILS=1 run a install.sh
grep -qx "Environment=LD_PRELOAD=/usr/lib/x.so:$A" "$RUNDROP" && [ ! -e "$DROP" ] && ok "remount refused: the drop-in goes to /run instead" || bad "run fallback: $(cat "$T/out")"
grep -q "not persistent" "$T/out" && ok "remount refused: install.sh warns it needs reinstalling after a reboot" || bad "no non-persistence warning: $(cat "$T/out")"
[ "$(grep -c remount "$T/log")" = 1 ] && grep -q "mount -o remount,rw /" "$T/log" && ok "remount refused: one failed attempt, no retry, no remount back (nothing was made writable)" || bad "remount attempts: $(cat "$T/log")"
ADDIN_REMOUNT_FAILS=1 run a uninstall.sh
[ ! -e "$RUNDROP" ] && ok "remount refused: uninstall removes the /run drop-in the same way" || bad "run drop-in left: $(ls "$(dirname "$RUNDROP")" 2>&1)"
export ADDIN_MOUNTS="$T/mounts-plain"

# 17. MPC OS 3.10 on the Live III (device 2026-11-03): verity root (remount refused) AND /etc an overlay mounted ro with lower
# layers only. The overlay must not be taken for a writable /etc: the drop-in goes to /run, and no boot-reload unit is written
printf '/dev/root / ext4 ro,relatime 0 0\noverlay /etc overlay ro,relatime,lowerdir=/usr/lib/az0x/user-access/etc-overlay:/etc 0 0\n' > "$T/mounts-310"
export ADDIN_MOUNTS="$T/mounts-310"
fresh; unit 'Environment=LD_PRELOAD=/usr/lib/x.so'; ro a-w
RUNDROP="$T/root/run/systemd/system/acvs.service.d/90-mpc-addins.conf"
ADDIN_REMOUNT_FAILS=1 run a install.sh
grep -qx "Environment=LD_PRELOAD=/usr/lib/x.so:$A" "$RUNDROP" && [ ! -e "$DROP" ] && ok "3.10 (ro /etc overlay): the drop-in goes to /run" || bad "3.10 run fallback: $(cat "$T/out")"
[ ! -e "$T/root/usr/lib/systemd/system/mpc-addins-reload.service" ] && ok "3.10: no boot-reload unit on a read-only /etc" || bad "3.10: boot unit written"
ADDIN_REMOUNT_FAILS=1 run a uninstall.sh
[ ! -e "$RUNDROP" ] && ok "3.10: uninstall removes the /run drop-in" || bad "3.10: run drop-in left"
export ADDIN_MOUNTS="$T/mounts-plain"

# 18. MPC OS 3.10.1 on a Key 37 with Akai's user access on (device 2026-11-12): /etc is a writable overlay (upper layer on
# /data) with a read-only one stacked on top. Only the top mount counts, so the drop-in is written in the writable overlay's
# upper layer, the cached view is refreshed, and the boot-reload unit is kept. The firmware update also emptied the unit's
# LD_PRELOAD, so the existing drop-in's base is rebuilt (its old base libraries are gone), keeping the addins.
printf '/dev/root / ext4 ro,relatime 0 0\noverlay /etc overlay rw,relatime,lowerdir=/etc,upperdir=/data/system/etc/overlay,workdir=/data/system/etc/.work 0 0\noverlay /etc overlay ro,relatime,lowerdir=/usr/lib/az0x/user-access/etc-overlay:/etc,redirect_dir=on 0 0\n' > "$T/mounts-3101"
export ADDIN_MOUNTS="$T/mounts-3101"
fresh; unit 'Restart=always'; ro a-w; chmod u+w "$T/root/usr/lib/systemd/system"
UP="$T/root/data/system/etc/overlay/systemd/system/acvs.service.d/90-mpc-addins.conf"
mkdir -p "$(dirname "$UP")"
printf '[Service]\n# lib: 2\n# base: /usr/lib/old.so\nEnvironment=LD_PRELOAD=/usr/lib/old.so:%s\n' "$B" > "$UP"
run a install.sh
grep -qx "Environment=LD_PRELOAD=$B:$A" "$UP" && grep -qx "# base: " "$UP" && [ ! -e "$DROP" ] \
  && ok "stacked /etc: the drop-in is rewritten in the writable layer, old base dropped, addins kept" || bad "stacked write: $(cat "$UP" 2>&1; cat "$T/out")"
grep -qx drop_caches "$T/log" && ok "stacked /etc: the cached view is refreshed after writing" || bad "no refresh: $(cat "$T/log")"
[ -f "$BU" ] && [ -L "$BW" ] && ok "stacked /etc: the boot-reload unit is written" || bad "stacked: no boot unit: $(cat "$T/out")"
run a uninstall.sh; run b uninstall.sh
[ ! -e "$UP" ] && [ ! -e "$BU" ] && ok "stacked /etc: the last uninstall removes the drop-in from the writable layer, and the unit" || bad "stacked uninstall: $(ls "$(dirname "$UP")" 2>&1)"
fresh; unit 'Restart=always'; ro a-w; chmod u+w "$T/root/usr/lib/systemd/system"; run a install.sh   # a first addin on such a device
[ -f "$UP" ] && grep -qx "Environment=LD_PRELOAD=$A" "$UP" && [ ! -e "$DROP" ] && ok "stacked /etc: a first install also writes the writable layer" || bad "stacked first: $(cat "$T/out")"
# 18b. Force 3.10.1 (device 2026-11-25): the same stacked /etc, and another addin's drop-in (hwremap.conf) already sets
# LD_PRELOAD. It sorts after 90-mpc-addins.conf, so systemd reads it last and it replaces our list: the shared drop-in would never
# load. The addin goes into that file in the writable layer instead (the read-only view of it cannot be edited), and comes out again.
export ADDIN_MOUNTS="$T/mounts-3101"
fresh; unit 'Restart=always'; ro a-w; chmod u+w "$T/root/usr/lib/systemd/system"
HW="$T/root/data/system/etc/overlay/systemd/system/acvs.service.d/hwremap.conf"; HWV="$T/root/etc/systemd/system/acvs.service.d/hwremap.conf"
mkdir -p "$(dirname "$HW")" "$(dirname "$HWV")"
printf '[Service]\nEnvironment="LD_PRELOAD=/data/hw.so:/data/r.so"\n' | tee "$HW" > "$HWV"
chmod a-w "$(dirname "$HWV")" "$HWV"
run a install.sh
grep -qx "Environment=\"LD_PRELOAD=/data/hw.so:/data/r.so:$A\"" "$HW" && [ ! -e "$DROP" ] && [ ! -e "$T/root/data/system/etc/overlay/systemd/system/acvs.service.d/90-mpc-addins.conf" ] \
  && ok "shadowing drop-in: the addin is added to the later-sorting file in the writable layer, no shared drop-in" || bad "shadowing install: $(cat "$HW" 2>&1; cat "$T/out")"
grep -qx drop_caches "$T/log" && ok "shadowing drop-in: the cached view is refreshed" || bad "shadowing: no refresh: $(cat "$T/log")"
[ -f "$BU" ] && [ -L "$BW" ] && ok "shadowing drop-in: the boot-reload unit is written without a shared drop-in" || bad "shadowing: no boot unit: $(cat "$T/out")"
run b install.sh
cp "$HW" "$HWV.new" 2>/dev/null || true; chmod u+w "$(dirname "$HWV")" "$HWV"; cp "$HW" "$HWV"; rm -f "$HWV.new"   # the view after the cache refresh
run a uninstall.sh
[ -f "$BU" ] && [ -L "$BW" ] && ok "shadowing drop-in: the unit stays while another addin is listed there" || bad "shadowing: unit removed too early: $(cat "$T/out")"
cp "$HW" "$HWV"
run b uninstall.sh
grep -qx 'Environment="LD_PRELOAD=/data/hw.so:/data/r.so"' "$HW" && ok "shadowing drop-in: uninstall takes the addins out again" || bad "shadowing uninstall: $(cat "$HW" 2>&1)"
cp "$HW" "$HWV"; run a install.sh; cp "$HW" "$HWV"; run a uninstall.sh
[ ! -e "$BU" ] && [ ! -e "$BW" ] && ok "shadowing drop-in: the unit goes with the last addin" || bad "shadowing: unit left behind"
chmod -R u+w "$T/root"
export ADDIN_MOUNTS="$T/mounts-plain"

printf '/dev/root / ext4 ro,relatime 0 0\noverlay /etc overlay rw,lowerdir=/etc,upperdir=/data/my\\040etc 0 0\noverlay /etc overlay ro,lowerdir=/u:/etc 0 0\n' > "$T/mounts-3101-esc"
export ADDIN_MOUNTS="$T/mounts-3101-esc"
fresh; unit 'Restart=always'; ro a-w; chmod u+w "$T/root/usr/lib/systemd/system"; run a install.sh
[ -f "$T/root/data/my etc/systemd/system/acvs.service.d/90-mpc-addins.conf" ] && ok "stacked /etc: an upper layer path with a space (\\040 in /proc/mounts) is decoded" || bad "escaped upperdir: $(find "$T/root/data" 2>&1 | head -5)"
export ADDIN_MOUNTS="$T/mounts-plain"

# ADDIN_FILES tools copied without their execute bit (a FAT card or stick drops it): an ELF binary or a #! script is installed 755, data 644
fresh; unit 'Restart=always'
sed -i 's/^ADDIN_FILES=.*/ADDIN_FILES="a.dat tool run.sh"/' "$T/pkg-a/addin.manifest"
elf "$T/pkg-a/tool" '\001\001' '\003\000' '\050\000'; printf '#!/bin/sh\necho hi\n' > "$T/pkg-a/run.sh"; chmod 644 "$T/pkg-a/tool" "$T/pkg-a/run.sh"
run a install.sh
[ -x "$T/addins/a/tool" ] && [ -x "$T/addins/a/run.sh" ] && [ ! -x "$T/addins/a/a.dat" ] && ok "tools without the bit installed executable, data not" \
    || bad "modes: $(ls -l "$T/addins/a" | tr '\n' ' ')"

# 19. Hakai: /usr/bin/az01-launch-MPC sets LD_PRELOAD itself, replacing the service's list (mpc-addin-usb-audio#4, device:
# HAKAI 3.9.1 and 3.10 on an MPC One, four `export LD_PRELOAD="... $CURSOR_SO"` lines in branches; mpc-addin-remote#7).
# The launcher's own assignments gain the addin as well; the stock launcher (no LD_PRELOAD line) is never touched.
L="$T/root/usr/bin/az01-launch-MPC"
hakai() {   # shaped like Hakai's: quoted lists ending in $CURSOR_SO (one indented in a branch), plus an inline unquoted one
    mkdir -p "$T/root/usr/bin"
    cat > "$L" <<'EOF'
#!/bin/sh
# LD_PRELOAD=/commented/out.so
CURSOR_SO=/usr/lib/libforce_cursor.so
export LD_PRELOAD="/usr/lib/hakai_driver.so /usr/lib/customBufferSizeMPC.so $CURSOR_SO"
if [ -n "$X" ]; then
    export LD_PRELOAD="/usr/lib/hakai_driver.so $CURSOR_SO"
    LD_PRELOAD=/usr/lib/hakai_driver.so:$CURSOR_SO exec /usr/bin/MPC "$@"
fi
exec /usr/bin/MPC "$@"
EOF
    chmod 755 "$L"
}
preload_seen() {   # what MPC would get from the launcher: its exec lines print LD_PRELOAD instead ($1: X set or not)
    sed 's|exec /usr/bin/MPC "\$@"|printenv LD_PRELOAD; exit|' "$L" > "$T/launch-probe"; X="$1" sh "$T/launch-probe" 2>/dev/null
}
fresh; unit 'Restart=always'; hakai; cp "$L" "$T/launcher-orig"
run a install.sh; run b install.sh
[ "$(preload_seen '')" = "/usr/lib/hakai_driver.so /usr/lib/customBufferSizeMPC.so /usr/lib/libforce_cursor.so $A $B" ] \
  && ok "Hakai: the launcher's quoted list gains both addins" || bad "Hakai quoted: $(preload_seen '')"
[ "$(preload_seen 1)" = "/usr/lib/hakai_driver.so:/usr/lib/libforce_cursor.so:$A:$B" ] \
  && ok "Hakai: an inline unquoted assignment gains them too" || bad "Hakai inline: $(preload_seen 1)"
grep -qx '# LD_PRELOAD=/commented/out.so' "$L" && [ -x "$L" ] && cmp -s "$L.bak-mpc-addins" "$T/launcher-orig" \
  && ok "Hakai: comments left alone, still executable, backup from before the first edit" || bad "Hakai: comment/mode/backup"
grep -q "sets LD_PRELOAD itself (Hakai)" "$T/out" && grep -qx "Environment=LD_PRELOAD=$A:$B" "$DROP" \
  && ok "Hakai: the install says so; the drop-in is still written" || bad "Hakai summary: $(cat "$T/out")"
run a install.sh -n
[ "$(grep -o "$A" "$L" | wc -l)" = 3 ] && ok "Hakai: installing again adds nothing" || bad "Hakai idempotent: $(cat "$L")"
run a uninstall.sh
[ "$(preload_seen '')" = "/usr/lib/hakai_driver.so /usr/lib/customBufferSizeMPC.so /usr/lib/libforce_cursor.so $B" ] \
  && [ "$(preload_seen 1)" = "/usr/lib/hakai_driver.so:/usr/lib/libforce_cursor.so:$B" ] \
  && ok "Hakai: uninstalling one leaves the other" || bad "Hakai uninstall a: $(cat "$L")"
run b uninstall.sh
cmp -s "$L" "$T/launcher-orig" && ok "Hakai: the last uninstall gives back the original launcher" || bad "Hakai restore: $(diff "$T/launcher-orig" "$L")"
# the stock launcher (a Force: the same file, no LD_PRELOAD line) is not touched
fresh; unit 'Environment=LD_PRELOAD=/usr/lib/x.so'; mkdir -p "$T/root/usr/bin"; printf '#!/bin/sh\nexec /usr/bin/MPC "$@"\n' > "$L"; cp "$L" "$T/launcher-orig"
run a install.sh
cmp -s "$L" "$T/launcher-orig" && [ ! -e "$L.bak-mpc-addins" ] && ! grep -q Hakai "$T/out" && ok "stock launcher left alone" || bad "stock launcher edited"
# a read-only root: remounted around the edit; a remount that is refused leaves the launcher as it was, with a warning
printf '/dev/root / ext4 ro,relatime 0 0\n' > "$T/mounts-ro"; export ADDIN_MOUNTS="$T/mounts-ro"
fresh; unit 'Restart=always'; hakai; run a install.sh
grep -qF "$A" "$L" && grep -q "remount,rw" "$T/log" && [ "$(tail -n 1 "$T/log")" != "mount -o remount,rw /" ] \
  && ok "Hakai: a read-only root is remounted for the edit, and back" || bad "Hakai ro: $(cat "$T/log")"
fresh; unit 'Restart=always'; hakai; cp "$L" "$T/launcher-orig"; ADDIN_REMOUNT_FAILS=1 run a install.sh
cmp -s "$L" "$T/launcher-orig" && grep -q "could not be edited" "$T/out" && ok "Hakai: no remount, launcher untouched, warned" || bad "Hakai no remount: $(cat "$T/out")"
export ADDIN_MOUNTS="$T/mounts-plain"
# a launcher that is a symlink: the file it points to is edited, the link stays
fresh; unit 'Restart=always'; hakai; mv "$L" "$T/root/usr/bin/hakai-launch"; ln -s hakai-launch "$L"; run a install.sh
[ -L "$L" ] && grep -qF "$A" "$T/root/usr/bin/hakai-launch" && [ -f "$T/root/usr/bin/hakai-launch.bak-mpc-addins" ] \
  && ok "Hakai: a symlinked launcher keeps its link; the target is edited" || bad "Hakai symlink: $(ls -l "$T/root/usr/bin")"
# a name that only ends in LD_PRELOAD is not an assignment: no summary line, no backup, no rewrite, no warning
fresh; unit 'Restart=always'; mkdir -p "$T/root/usr/bin"; printf '#!/bin/sh\nFOO_LD_PRELOAD=/x.so\nexec /usr/bin/MPC\n' > "$L"; cp "$L" "$T/launcher-orig"
run a install.sh
cmp -s "$L" "$T/launcher-orig" && [ ! -e "$L.bak-mpc-addins" ] && ! grep -q "Hakai\|could not be edited" "$T/out" \
  && ok "Hakai: FOO_LD_PRELOAD= is not taken for an assignment" || bad "Hakai FOO_LD_PRELOAD: $(cat "$T/out")"
# a shape it cannot edit (an unclosed quote): nothing is changed, with a warning
fresh; unit 'Restart=always'; mkdir -p "$T/root/usr/bin"; printf '#!/bin/sh\nexport LD_PRELOAD="/usr/lib/x.so \\\n /usr/lib/y.so"\nexec /usr/bin/MPC\n' > "$L"; cp "$L" "$T/launcher-orig"
run a install.sh
cmp -s "$L" "$T/launcher-orig" && [ ! -e "$L.new" ] && grep -q "could not be edited" "$T/out" && ok "Hakai: an assignment it cannot parse leaves the launcher alone" || bad "Hakai odd shape: $(cat "$L"; cat "$T/out")"

# a drive without room: refused before anything changes; a copy that fails leaves no half-made file (it would keep the drive full)
export ADDIN_MOUNTS="$T/mounts-plain"
stub() {   # stub <name> <body>: a folder holding a replacement for one command
    mkdir -p "$T/stub-$1"; printf '#!/bin/sh\n%s\n' "$2" > "$T/stub-$1/$1"; chmod 755 "$T/stub-$1/$1"
}
stubrun() {   # stubrun <name>: install a, with that command replaced (the host sh: a BusyBox sh may run its own applet instead)
    ADDIN_INSTALL_TEST=1 SYSTEMD_ROOT="$T/root" ADDIN_TEST_LOG="$T/log" PATH="$T/stub-$1:$PATH" sh "$T/pkg-a/install.sh" -y -t "$T/addins/a" > "$T/out" 2>&1
}
stub df 'echo "Filesystem 1024-blocks Used Available Capacity Mounted"; echo "x 100 99 1 99% /"'
stub cp 'for last; do :; done; case "$last" in *a.dat.new) echo partial > "$last"; echo "cp: No space left on device" >&2; exit 1 ;; esac; exec /bin/cp "$@"'
fresh; unit 'Restart=always'; run a install.sh; echo old > "$T/addins/a/a.dat"; : > "$T/log"
! stubrun df && grep -q "not enough free space" "$T/out" && grep -q old "$T/addins/a/a.dat" && ! grep -q restart "$T/log" \
  && ok "no room: refused, the installed addin untouched" || bad "no room: $(cat "$T/out")"
! stubrun cp && [ -z "$(ls "$T/addins/a" | grep '\.new$')" ] && grep -q old "$T/addins/a/a.dat" \
  && ok "a failed copy leaves no .new file" || bad "failed copy: $(ls "$T/addins/a"; cat "$T/out")"
fresh; unit 'Restart=always'; ! stubrun df && [ ! -e "$T/addins/a" ] && ok "no room on a fresh install: no empty folder left" || bad "fresh, no room: $(ls "$T/addins/a" 2>&1)"

# uninstall leaves nothing: ADDIN_REMOVE takes away what the addin made while it ran, and the shared folder goes with the last addin
fresh; unit 'Restart=always'; pkg c
printf 'mkdir -p "$1/made" && echo "$1" > "%s/hook-ran"; rm -rf "$1/made" "$1/cache.fw"\n' "$T" > "$T/pkg-c/c-remove.sh"
sed -i 's/^ADDIN_FILES=.*/ADDIN_FILES="c.dat c-remove.sh"\nADDIN_REMOVE=c-remove.sh/' "$T/pkg-c/addin.manifest"
creal() { ADDIN_INSTALL_TEST=1 SYSTEMD_ROOT="$T/root" ADDIN_TEST_LOG="$T/log" $SH "$T/pkg-c/$1" -y -t "$T/mpc-addins/c" > "$T/out" 2>&1 || cat "$T/out"; }
creal install.sh; echo per-build > "$T/mpc-addins/c/cache.fw"; mkdir -p "$T/mpc-addins/c/made"; creal uninstall.sh
grep -qx "$T/mpc-addins/c" "$T/hook-ran" 2>/dev/null && [ ! -e "$T/mpc-addins" ] && ok "ADDIN_REMOVE ran, and the empty mpc-addins folder went" \
  || bad "remove hook / folder: $(cat "$T/out"; ls -R "$T/mpc-addins" 2>&1)"
mkdir -p "$T/mpc-addins/other"; creal install.sh; creal uninstall.sh
[ -d "$T/mpc-addins/other" ] && ok "mpc-addins stays while something else is in it" || bad "mpc-addins removed with another folder in it"
rm -rf "$T/mpc-addins"
sed -i 's/^ADDIN_REMOVE=.*/ADDIN_REMOVE=nothere.sh/' "$T/pkg-c/addin.manifest"
! ADDIN_INSTALL_TEST=1 SYSTEMD_ROOT="$T/root" ADDIN_TEST_LOG="$T/log" $SH "$T/pkg-c/install.sh" -y -t "$T/mpc-addins/c" > "$T/out" 2>&1 && grep -q "ADDIN_REMOVE must be one of ADDIN_FILES" "$T/out" \
  && ok "ADDIN_REMOVE must be one of the addin's files" || bad "ADDIN_REMOVE not checked: $(cat "$T/out")"

[ $fails = 0 ] && echo "installer: all passed" || { echo "installer: $fails FAILED"; exit 1; }
