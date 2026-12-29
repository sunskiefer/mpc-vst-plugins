# Addins

The catalog site's Addins shelf lists anything that extends MPC OS, in three types shown as tiles at the top of the shelf: **Preload** (the `LD_PRELOAD` libraries described below: `kind: "addin"` in `catalog/plugins/`, loaded by MPC at start and running as root), **Script** (scripts that map no MIDI controller: Lua-only ones, `kind: "script"` in `catalog/controllers.json`, installed into `Devices/` by the Plugin Manager and running in MPC's sandbox; and ones with a helper whose `catalog/devices/` entry says `"controller": false`) and **Device patch** (community patches in `catalog/patches.json`, run by hand). The data stays where it is; the site works out the type from where the entry lives, and each card says how it runs ("Preloaded library, runs as root", "MPC script, Lua only, sandboxed", "MPC script, includes a native library"). All three use the same card as a plugin; a script or a patch opens its own page with the details.

An addin is a library that MPC OS standalone devices (MPC Live/One/X/Key, Force) load into the MPC process through
`LD_PRELOAD` when MPC starts, rather than a plugin that MPC's host loads on a track. Examples: a remote-control web
server, the MPC as a USB audio interface, a rolling recorder that saves the last seconds on a double press. Addins are listed in the catalog next to plugins (kind `addin`), released as
one zip each, and installed by the same tools: the zip's own `install.sh`, `tools/mpc-store.sh` on the device, or the
desktop app (`tools/desktop`).

Controller scripts that come with a program use a layout and an installer of their own: "Controller scripts with a program" below. The rest of
this page is about the Preload (`LD_PRELOAD`) kind.

Each addin lives in `/data/mpc-addins/<id>/`: on these devices the root filesystem is read-only and nearly full, and
`/data` is not.

## The LD_PRELOAD rules

systemd's `Environment=LD_PRELOAD=...` replaces the variable; it doesn't append to it. An addin that wrote its own
drop-in would silently drop every library the service already preloads (the firmware's own, another mod's, another
addin). So every addin installs the same way, with the installer in `tools/release/addin/` (`install.sh`,
`uninstall.sh`, `addin-lib.sh`), identical in every release:

- If a writable unit file or drop-in of MPC's service (`acvs`, or `inmusic-mpc` on some modified firmware) already
  sets `LD_PRELOAD`, the one that takes effect (the last one systemd reads) is edited in place: the addin's `.so` is
  appended, and a backup (`<file>.bak-mpc-addins`) is kept from before the first edit. Quoted, space-separated lists
  stay quoted and are written back with `:`.
- Otherwise (nothing sets it, or, as on these devices, the unit sits on the read-only root), one drop-in shared by
  every addin sets it: `/etc/systemd/system/<service>.service.d/90-mpc-addins.conf`, holding the list the unit sets,
  then the addins. It records that list (`# base:`); when a firmware update changes it, the next install or uninstall
  rebuilds the drop-in from the new list, so the firmware's own libraries are never shadowed for long. Re-run an
  addin's `install.sh` after a firmware update.
- Uninstalling takes only that addin's `.so` out, and removes the shared drop-in once no addin is left in it.
- The shared drop-in records its format (`# lib: <n>`, `ADDIN_LIB_VERSION` in `addin-lib.sh`; a drop-in without the line
  is format 2). Every installed addin carries its own copy of the installer, so copies of different ages edit the same
  file. The rule: an installer refuses to touch a drop-in written by a newer format (it says to install a newer release
  of the addin), and a new format must still read every older one. Bump the number whenever the drop-in's format
  changes.
- A folder is "writable" only if a probe file can be created in it: BusyBox's `[ -w ]` says yes to root on a
  read-only mount.

`install.sh [-y] [-n] [-t <folder>]` copies the files (each staged as `<file>.new`, then renamed, since a running
MPC keeps the old `.so` mapped), installs the settings file only when the folder has none (the user's edits survive
an upgrade), adds the `.so` to `LD_PRELOAD` and restarts MPC. `-n` leaves MPC alone: the caller stops and starts it
once for a batch (`DEFER=1` in the script tells batch installers so). The folder also gets `uninstall.sh`,
`install.sh`, `addin-lib.sh`, `mpc-plugin.json` and `addin.manifest`, so `sh /data/mpc-addins/<id>/uninstall.sh`
removes the addin later, and `sh /data/mpc-addins/<id>/install.sh -y -n -t /data/mpc-addins/<id>` reinstalls it
in place, both without the release zip; `mpc-store.sh remove`/the desktop app use the former, and a device with no
persistent `/etc` (below) needs the latter after every reboot.

Files in `ADDIN_FILES` that are programs (an ELF binary or a `#!` script, by their first bytes, or already executable)
are installed `755`, the rest `644`, so a command-line tool shipped beside the addin (Scale Mode's `padctl`) runs even
after a copy through a FAT or exFAT card or stick, which keeps no file modes (2026-11-06, offline: `tools/test_addin.sh`;
`release_addin.py` keeps the bit in the zip).

Before anything changes, `install.sh` checks the `.so` on the device: it must be an ELF 32-bit little-endian ARM shared
object, since anything else in `LD_PRELOAD` stops MPC from starting. The folder (`-t`, default
`/data/mpc-addins/<id>`) must be an absolute path named after the addin (`.../<id>`), with no `.` or `..` segments.
`uninstall.sh` deletes only the files the installer put there: the `.so`, the files in `ADDIN_FILES`, **the settings
file** (so the user's edits to it are lost; copy it first to keep them) and the installer's own three files. It then
removes the folder if it is empty, and otherwise keeps it and says so. When that was the last addin and nothing else is in
`/data/mpc-addins`, that folder goes too. An addin that makes files while it runs (a cache in its folder, a folder in
`/run`) or starts a unit of its own names a script in `ADDIN_REMOVE`. `uninstall.sh` runs it with `sh`, given the folder,
before the files go. A backup the installer kept of a unit or launcher it edited (`.bak-mpc-addins`) is deleted once
the last addin is out of that file and it is the same as the backup again.

An addin runs inside MPC before MPC sets itself up, so it must not take anything MPC needs first. The DRM card is
the known case: whatever opens `/dev/dri/card*` first, while the card has no master, becomes the
master, and MPC then fails with "Failed to initialise display". An addin (or a helper tool) that opens the card must
call `DRM_IOCTL_DROP_MASTER` right after opening it (NOTES.md, 2026-10-03).

### Launchers that set LD_PRELOAD themselves

Some firmware mods start MPC from their own `boot.sh` with `export LD_PRELOAD="$(cat /dev/shm/.LD_PRELOAD)"`, a list the `AddOns/run_*.sh`
scripts fill in. The systemd line or drop-in above never reaches MPC there, so an addin installed only that way is
silently not loaded. When such a mod's card (its `env.sh` marker and an `AddOns` folder) is found (via `/dev/shm/.mmPath`, else
`/media/*`), `install.sh` also writes `AddOns/run_<id>.sh` and adds the `.so` to that file straight away, so the restart
that follows loads it; `uninstall.sh` removes both. The hook adds the `.so` only if it is missing, under the same
`/dev/shm/.LD_PRELOAD.lock` the mod's own scripts use, does it before anything else (boot.sh starts every hook in the
background and launches MPC a second later) and does nothing on `kill`. Tests: case 12 in `tools/test_addin.sh`.

### Hakai: the launcher sets LD_PRELOAD itself

On Hakai, the script MPC's service runs, `/usr/bin/az01-launch-MPC`, sets `LD_PRELOAD` itself (Hakai's own libraries, then
`$CURSOR_SO`), which replaces the service's list: an addin in the drop-in above is installed but never loaded
(jacob-sabella/mpc-addin-usb-audio#4, HAKAI 3.9.1 and 3.10 on an MPC One: four `export LD_PRELOAD="... $CURSOR_SO"`
lines, one per branch; jacob-sabella/mpc-addin-remote#7). Stock firmware has the same file with no `LD_PRELOAD` line, and the
installer leaves it alone. Where the launcher has one, `install.sh` also adds the addin's `.so` to the end of the first
`LD_PRELOAD` assignment on each line of it (a quoted list gains ` <so>`, an unquoted one `:<so>`; comment lines are
skipped, and so is a name that only ends in `LD_PRELOAD`, such as `FOO_LD_PRELOAD=`). `uninstall.sh` takes out exactly that.
The root is remounted writable around the edit, and the new file is staged and renamed. An assignment it can't parse (an
unclosed quote), or a root that can't be remounted, leaves the launcher untouched with a warning; then add the `.so` by
hand, after `$CURSOR_SO`. The drop-in is still written. A Hakai update replaces the launcher: install the addin again
afterwards (`install.sh` warns after the restart when MPC came up without it). Tests: case 19 in `tools/test_addin.sh`.
Offline only (2026-11-17): not yet run on a Hakai device.

- **The backup**, `az01-launch-MPC.bak-mpc-addins` next to the launcher, is the launcher as it was before the first addin
  edited it. Nothing reads it back (uninstall edits in place), it is not refreshed when a Hakai update replaces the
  launcher, and uninstalling doesn't remove it. Don't restore from it after a Hakai update: it would put back the old
  version's launcher.
- **The button remap patch** (`tools/mpc_patch/hwremap`) edits the same launcher, and its uninstall (or a rolled-back
  install) puts back the copy it saved when it was installed. Any addin installed after that copy was saved loses its
  `.so` from the launcher, with no warning. After removing the button remap on Hakai, run each addin's `install.sh`
  again. The other order is safe.

### After a reboot: `/etc` is mounted after systemd reads its units

On MPC OS 3.x `/etc` is an overlay (upper layer on `/data`) that systemd mounts itself, a few seconds into boot
(`etc.mount`). By then systemd has read its units from the read-only `/etc` underneath, so it does not see the shared
drop-in, and MPC's first start after a boot runs without the addins until something runs `systemctl daemon-reload`
(reinstalling an addin does). Reported on a Key 37 and a Live II (mpc-addin-usb-audio #1 and #2), and seen on a Key 37
(NOTES.md, 2026-10-11).

So when an addin is loaded from a drop-in (the shared one, or another file in `/etc` it was added to, such as
`hwremap.conf`) and `/etc` is an overlay, the installer also writes
`/usr/lib/systemd/system/mpc-addins-reload.service` on the root filesystem, linked from `acvs.service.wants/`. It runs once
per boot after `etc.mount` and before MPC, and only runs `systemctl daemon-reload`. It does nothing while MPC's service has
no drop-in (`ConditionDirectoryNotEmpty`), and a failure is ignored, so MPC then starts as it did before. The root is mounted
read-only: the installer remounts it writable for that one write and read-only again, and warns and carries on if it
cannot. The first install writes it, later installs leave the root alone, and the uninstall after which no drop-in loads
an addin deletes it. A file of that name the installer did not write is never touched. A firmware update replaces the
root filesystem, so the unit goes with it: re-run an addin's installer afterwards, as for the drop-in. Without the overlay
(MPC OS 2.x, or a unit edited in place) nothing is written. Tests: case 14 in `tools/test_addin.sh`.

A side effect: an addin that crashes MPC now does so after a reboot too. Before, a reboot happened to start MPC without
the addins. The steps below still apply.

### A device with no persistent `/etc` at all (Gen2, verity rootfs)

Every device above still has *some* way to make the shared drop-in's folder persist: a plain writable root, or an
`/etc` overlay on `/data`. Gen2's Live III (2026-10-23) has neither -- `/` is `dm-verity` (`/dev/dm-0`), and `mount
-o remount,rw /` is refused outright ("cannot remount /dev/root read-write, is write-protected"), not just denied by
permissions. There is no way to write under `/etc` on this device, ever.

The installer falls back to `/run/systemd/system/<service>.service.d/90-mpc-addins.conf` instead (`resolve_dropin_root()`
in `addin-lib.sh`, tried only after a plain root and an `/etc` overlay have both been ruled out). systemd merges `/run`
drop-ins with the same priority as `/etc`'s, so this works exactly the same way once written -- but `/run` is tmpfs: it
does not survive a reboot, and `install.sh` says so ("not persistent, reinstall after a reboot"). `/data/mpc-addins/<id>/`
itself is unaffected (it is on `/data`, which does persist), so the fix is cheap: `sh /data/mpc-addins/<id>/install.sh -y
-n -t /data/mpc-addins/<id>` from the folder itself, no release zip needed (the folder keeps its own copy of `install.sh`
and `mpc-plugin.json` for exactly this). The USB stick (`docs/USB_STICK.md`) does this for every installed addin on each
boot it is inserted for, so reinserting it restores both root/SSH access and every addin in one step.

**MPC OS 3.10 (Live III, device 2026-11-03):** `/etc` is still an overlay, but mounted `ro` with lower layers only
(`lowerdir=/usr/lib/az0x/user-access/etc-overlay:/etc`, no `upperdir`). Installers before this fix took any `/etc` overlay
for a writable one, tried `/etc/systemd/system/<service>.service.d/` and failed ("Read-only file system"). The overlay now
counts only when it is mounted `rw` (`etc_overlay_rw()`), so 3.10 gets the `/run` drop-in like the case above, and no
boot-reload unit. Addin folders installed from older releases carry the older `addin-lib.sh`: re-run the install from a
current release (or copy a current `addin-lib.sh` next to the folder's `install.sh`).

**MPC OS 3.10.1 with Akai's user access on (Key 37, device 2026-11-12):** `/etc` is two overlays: the writable one from
3.x (`upperdir=/data/system/etc/overlay`) with Akai's read-only one stacked on top (`lowerdir=<user-access etc>:/etc`).
Only the top mount counts (`etc_overlay_rw()` reads the last `/etc` line of `/proc/mounts`); the installer writes the
drop-in in the writable overlay's upper layer instead (`etc_stacked_upper()`), where it persists across reboots, then
drops the kernel's dentry cache (`etc_refresh()`) because the read-only overlay keeps showing the old file until then,
and keeps the boot-reload unit. Before this, installs on such a device failed with "Read-only file system". The update
to 3.10.1 also replaces the root filesystem, which removes the boot-reload unit and any libraries the drop-in's base
listed from a mod: re-run an addin's installer from a current release afterwards, which rebuilds both. **On a Gen1 MPC
with 3.10.1 and user access, reinstall your addins from a release built with this installer** (an addin released with
`addin-release.yml` at or after this change); an older release's `install.sh` fails with "Read-only file system".
`etc_refresh` drops the system's dentry and inode caches while MPC is still running (just before the installer restarts
it); a batch caller that installs with `-n` should do it with MPC stopped, to avoid a possible short stall.

Tests: case 15 (remount succeeds, so `/etc` is used), case 16 (remount refused, so `/run` is used), case 17 (3.10's
read-only `/etc` overlay, so `/run` is used) and case 18 (3.10.1's read-only overlay stacked on a writable one, so the
writable layer is used) in `tools/test_addin.sh`; case 3c there covers the folder's own `install.sh` redoing the `/run` entry after a simulated
reboot, without the original release.

### Two addins that replace the same function
An addin hooks a call by defining a function of the same name (`snd_pcm_writei`, `snd_rawmidi_read`). When two preloaded libraries define it,
the first in `LD_PRELOAD` gets MPC's calls, and the other sees them only if the first passes each call on. So a hook must find the next
definition with `dlsym(RTLD_NEXT, name)`, never by opening `libasound` itself, and should fetch libc's own `dlsym` with `dlvsym` in case
another addin replaces `dlsym` (NOTES.md, 2026-10-13). Export nothing else: build with `-fvisibility=hidden` and mark only the hooks and
the start function visible, so a helper's name can't collide by accident. The catalog reads what each addin's library defines and
imports: two addins that define the same name are shown on both cards, and in both installers, only when one of them imports neither
`dlsym` nor `dlvsym` or opens libasound itself (`shares_hooks`, docs/CATALOG_SPEC.md; 2026-10-26).

## When an addin stops MPC from starting

An addin runs inside MPC, so a broken one can crash MPC at every start. SSH stays up (it is a separate service), and
everything an addin changed can be undone from there:

1. Stop MPC: `systemctl stop acvs` (`inmusic-mpc` on some modified firmware; `systemctl list-units | grep -i mpc`
   shows which).
2. **One addin:** run its `sh /data/mpc-addins/<id>/uninstall.sh -y -n`. If that fails, take its `.so` path out of the
   `Environment=LD_PRELOAD=` line of `/etc/systemd/system/acvs.service.d/90-mpc-addins.conf` by hand (leave the `# base:`
   line and the libraries before the addins alone). If the addins went into a unit file that already set
   `LD_PRELOAD`, edit that file instead (`grep -rl LD_PRELOAD /etc/systemd/system/acvs.service*`).
3. **Every addin at once:** delete `/etc/systemd/system/acvs.service.d/90-mpc-addins.conf`, and restore every
   `<file>.bak-mpc-addins` backup over the file it was taken from
   (`find /etc/systemd/system -name '*.bak-mpc-addins'`). That puts back the list the firmware set; the addins' folders
   stay in `/data/mpc-addins/` and do nothing until they are installed again. On Hakai, also take the addins out of
   `/usr/bin/az01-launch-MPC` (`mount -o remount,rw /` first): delete each `/data/mpc-addins/...` path from its
   `LD_PRELOAD` lines. Restore `az01-launch-MPC.bak-mpc-addins` instead only if Hakai hasn't been updated since the
   first addin was installed (see "Hakai" above).
4. `systemctl daemon-reload`, then `systemctl start acvs`.

Most addins also have an off switch in their settings file (`enabled=0`), which leaves the library loaded but idle.

## Addins that listen on the network

An addin that serves something over the network must listen on the device only by default (`bind=127.0.0.1`),
must say in its catalog `summary` what it exposes and how to reach it, and must have a `bind` setting. Addins run as
root inside MPC and most of the ones below have no login, so the network is opt-in.

To reach one from a computer, open an SSH tunnel to the device and leave it running, then use `localhost` on that
computer:

```sh
ssh -N -L 6730:127.0.0.1:6730 root@<device address>     # one -L per addin: 6720 remote, 6730 commander, 6760 filebrowser
```

`bind=0.0.0.0` in the addin's settings file opens it to every network interface instead (settings are read when MPC
starts). The ones in the catalog, and what anyone who can reach the port can then do:

| Addin | Port | Login | Who can reach it can |
|---|---|---|---|
| `remote` | HTTP 6720 | none | see and touch the screen, send any MIDI into MPC, and read text files in the `mcp_files` folders through its MCP endpoint (read-only; `mcp=0` turns MCP off). The MCP endpoint refuses requests from a web page on another site (`Origin` and `Host` checks); the rest of the server has no such check |
| `commander` | HTTP and WebSocket 6730 | none | change any parameter of the VST plugins MPC has loaded, send MIDI and transport commands into MPC, write to the control-surface injector file, read the most recent project file and the plugins' skins. There is no `Origin` check yet, so a web page open in a browser on the same network can reach it too |
| `filebrowser` | HTTP 6760 | password: `admin`, default `mpcadmin` (the same on every device until changed: in FileBrowser, or `password=` in the settings) | after logging in as admin: read, upload, change and delete any file in the folders it shows (`sources`, default `/media:/storage`; on Gen1 `/media/az01-internal` is all of `/data`, MPC's settings included). FileBrowser Quantum runs as root, as its own process beside MPC |
| `gateway` | HTTPS 443, plus port + 10000 for each declared addin without `ADDIN_WEB_PATH` | password: `mpc`, default `mpc` (the same on every device until changed on its Settings page) | after logging in: everything every declared addin's page allows (the rows above), and change the gateway's own settings (its password, `bind`, forwards). Caddy runs as root, as its own process beside MPC |

`install.sh` asks about this itself for an addin with `ADDIN_NETWORK=1`, on a first interactive install (`-y` keeps the safe default), and after restarting MPC it checks that the library is in the new MPC's `LD_PRELOAD`, warning if a launcher dropped it.

An upgrade keeps the user's settings file, so a device that installed an older release with `bind=0.0.0.0` keeps
listening on the network until `bind` is changed by hand.

### One address with one password: the gateway

The `gateway` addin (jacob-sabella/mpc-addin-gateway) runs Caddy beside MPC as a single HTTPS address (port 443, one login:
`mpc` / `mpc` until changed on its Settings page, which edits all its settings; certificates from a certificate authority
the device makes itself) in front of the addins' web pages, so one tunnel, or `bind=0.0.0.0` on the gateway alone, reaches all of them while each addin keeps listening on
127.0.0.1. Its start page lists the addins that declare a web page (below), each marked running or not from the kernel's
socket table. It never finds services any other way.

### Declaring a web page

An addin with a web page says so in its `addin.manifest`, and the installer and `tools/catalog_check.py` check the values:

- `ADDIN_WEB_PORT`: the port its server listens on, on 127.0.0.1.
- `ADDIN_WEB_PORT_SETTING`: the key in its settings file (`ADDIN_CONF`, which it then needs) that moves that port; a reader takes the
  port from there when the key holds one.
- `ADDIN_WEB_PATH`: `/name/` (one or more plain path segments, each ending in `/`) when every page and link works under that
  prefix. The gateway then serves it at `https://<device>/name/`. Without it, the gateway gives it a port of its own, its port
  plus 10000, since the addin holds its own port.
- `ADDIN_LOGIN=1`, for an addin whose network service has a password of its own (the gateway, FileBrowser).

The setting and the path need `ADDIN_WEB_PORT`. A reader treats the manifest as text (`sed`), never sources it. A request
through the gateway arrives with `Host: 127.0.0.1:<port>`, as through a tunnel.

## addin.manifest

Next to the addin's files, in its build output. `install.sh` sources it as root, so it may hold only plain
assignments of these keys, comments and blank lines (`tools/catalog_check.py` refuses anything else: no `$`,
backquotes or backslashes):

```sh
ADDIN_ID=remote                       # the folder, /data/mpc-addins/remote; the catalog id (lowercase, digits, -)
ADDIN_NAME="MPC Remote"               # shown to the user
ADDIN_SO=mpc_remote_addin.so          # preloaded into MPC
ADDIN_CONF=mpc_remote_addin.conf      # installed only when the folder has none ("" none)
ADDIN_FILES="standalone"              # other files, replaced on every install ("" none)
ADDIN_DONE="Open http://<device>:6720 in a browser."   # printed at the end ("" none)
ADDIN_NETWORK=1                       # the settings file has bind=127.0.0.1: a first interactive install asks to open it ("" none)
ADDIN_LOGIN=1                         # its network service asks for a password: the install prompt says so instead of "no login" ("" none)
ADDIN_WEB_PORT=6720                   # it serves a web page on 127.0.0.1:<port> (1-65535; "" none): see "Declaring a web page"
ADDIN_WEB_PORT_SETTING=port           # optional: the key in ADDIN_CONF that changes that port (letters, digits, _ . -)
ADDIN_WEB_PATH=/files/                # optional: its pages work under this path (all links relative or under it)
ADDIN_REMOVE=""                       # optional: one of ADDIN_FILES, run by uninstall.sh to take away what it made while running
```

`ADDIN_VERSION` is added by `tools/release_addin.py`. File names are plain names (no `/`, no leading `.`) and may not
be the installer's own. Only `ADDIN_SO` is preloaded; a second `.so` goes in `ADDIN_FILES` (after a reboot, Addin Restore before 1.3.1
could preload that one instead). An addin finds its settings file in its own folder (the `.so`'s folder, through
`/proc/self/maps`, as `wrapper/plugin_dir.h` does for plugins).

## Releasing

1. Build the `.so` for armhf (an older glibc than the device's, as for plugins: `docs/RELEASING.md`) into a folder with `addin.manifest`
   and the files it names. For Gen2 (aarch64) too: a second build into a separate folder, same `addin.manifest` and files,
   `arm64v8/gcc:12-bookworm` under QEMU (no older-glibc ceiling to respect: Gen2 only runs MPC OS 3.x, glibc 2.39) --
   optional, and the only thing that changes in step 2 is a second `release_addin.py --dir` for it (named by the
   built `.so`'s own arch, same as a plugin's zip).
2. Package and check it:
   ```sh
   tools/release_addin.py --dir build/package --version 1.0.0 --repo owner/mpc-addin-<name> --license MIT \
       --about "One line." -o dist
   tools/catalog_check.py dist/<Name>-1.0.0-mpc-armv7.zip --catalog --expect-id <id> --expect-repo owner/mpc-addin-<name>
   ```
   The zip unpacks to `<Name>-<version>/` with the installer, `addin.manifest` (with `ADDIN_VERSION`), the addin's
   files, `INSTALL.md`, `mpc-plugin.json` (`kind` and `layout` `"addin"`, `docs/CATALOG_SPEC.md`) and `SHA256SUMS`,
   and nothing else.
3. Test it on a device: `sh install.sh`, use it, `sh /data/mpc-addins/<id>/uninstall.sh`.
4. Publish it as a GitHub release of the addin's repo and add a registry entry with `"kind": "addin"`
   (`catalog/README.md`). Addins are always release entries, never build-yourself.

### Releasing from CI
`.github/workflows/addin-release.yml` does steps 1, 2 and 4's upload in GitHub Actions: it builds under QEMU, runs the
host test, packages and checks the zip, and attaches it to a **draft** release in the addin's repo. Step 3 stays on a
device, with the draft's zip; publishing the draft creates the tag. Call it from the addin's repo with a
`workflow_dispatch` workflow that takes the version, pinning this repo to one commit in both places:
```yaml
jobs:
  addin:
    uses: open-mpc/mpc-vst-plugins/.github/workflows/addin-release.yml@<sha>
    permissions: { contents: write }
    with:
      tag: my-addin-v${{ inputs.version }}
      version: ${{ inputs.version }}
      tools_ref: <sha>                 # the same commit
      package_dir: build/package       # the build writes addin.manifest, the .so and the files it names here
      build: tools/build_armhf.sh      # run from the repo root; MPC_VST is set
      package_dir_aarch64: build/aarch64   # optional: a Gen2 build too, same layout; omit for an armv7-only addin
      build_aarch64: tools/build_aarch64.sh
      host_test: tools/test_host.sh    # optional; MPC_VST is set
      about: One line about the addin.
      license: MIT                     # needed to be listed in the catalog
      dry_run: ${{ inputs.dry_run }}   # optional: the zip as a run artifact only
```
With both `package_dir_aarch64`/`build_aarch64` set, one run builds and attaches **both** zips to the same draft
release (mpc-addin-remote and mpc-addin-commander do this; mpc-addin-skipback releases by hand instead, `tools/build_aarch64.sh`
+ `tools/release_addin.py` run directly). Re-running with the same version replaces the draft's zip(s); a version
that is already published is refused.

Addin repos are named `mpc-addin-<name>`. For a quick test without a release, unzip the package from step 2 (or copy
the three installer files next to the build output) and run its `install.sh`.

## Controller scripts with a program (`layout: "devices"`) (2026-12-26, offline: unit tests and `tools/test_devices.sh`)

MPC OS 3.11 reads controller scripts from the `Devices` folder in `MPC Documents`. A script that only needs its `.ini` and `.lua` is a controller
script (`ADDING_TO_THE_CATALOG.md`). One that also starts a program or loads a native library, to draw on a controller's screen for example, is a
**controller script with a helper**: `kind: "addin"`, `layout: "devices"`. It adds nothing to `LD_PRELOAD` and changes no service. Its programs run as root,
because MPC does.

### Rules

- Everything goes into one folder, `Devices/<folder>/`, with no sub-folders: the `.lua` scripts, one `.ini` for each, the programs, and any other file
  they read. The folder and script names never change once released, and no other catalog entry may use them (MPC loads one script of each name).
- Every program and library (ELF) is dynamically linked against glibc, so the calls it makes can be read, and is for one CPU per zip.
- The source of every program is public, with the script that builds it.
- The card says that it runs a program as root or loads a native library, that it needs MPC's **UNVERIFIED CONTROLLER SCRIPTS** enhancement, and the MPC OS versions it was
  tested on.
- A program must stop when MPC stops, and leave nothing behind outside its folder.

### Package it

```sh
tools/release_devices.py --dir build/Pad-One --id pad-one --name "Pad One" --version 1.0.0 --repo owner/pad-one --license MIT \
    --about "One line." -o dist
```
`--dir` holds exactly what goes into `Devices/Pad-One/`. The zip, `Pad-One-1.0.0-mpc-armv7.zip` (or `-mpc-aarch64.zip`), holds that folder,
`install.sh`, `uninstall.sh` and `devices-lib.sh` (`tools/release/devices/`, identical in every release), `INSTALL.md`, `mpc-plugin.json` and `SHA256SUMS`.
The packager runs the checker, so a zip it writes passes `catalog_check.py`.

### What the installer does

`sh install.sh [-y] [-n] [-t <Devices folder>]`

- **Where:** `Devices` in `MPC Documents`, or `Force Documents` on a Force, on the first of `/nvme`, `/sdcard`, `/data/UserData` and `/storage` that has
  one. This is Addin Restore's order. If a drive has both folders, the device's model decides (`/proc/device-tree/model`); the installer asks for `-t`
  only when it can't tell (2026-12-27, offline).
- **Before it writes:** it checks the CPU, the MPC OS version, the checksums, the free space, that no other folder in `Devices` has a script of the same
  name, and that a folder already in its place is its own or holds none of its files. It shows the full path and the programs that run as root, and asks. A `noexec` drive gets
  a warning.
- **Installing and updating:** it copies every file as `<file>.new`, renames them (in an update `mpc-plugin.json` last, so a cut-off one still names the old version), and removes the files the last version had and this one doesn't. An
  install, update or uninstall that was cut short can be run again. The folder also gets `mpc-plugin.json`, `devices-lib.sh`, `uninstall.sh`, and a `SHA256SUMS` that lists the add-in's own files.
- **Your edits:** a script you changed is kept as `<script>.lua.edited-<version>`, a name MPC does not load, and the installer says so. It compares
  each file with the installed `SHA256SUMS`.
- **Uninstalling:** `uninstall.sh`, in the installed folder or the release, deletes the files that list names and its own, then the folder if it is
  empty. Files you added and the copies an update kept stay. A script you edited since goes with the add-in, and `uninstall.sh` names it before it asks.
- **MPC restarts** after an install, an update and an uninstall. `-n` leaves that to the caller (`DEFER=1`, as for other addins).

### Release it

1. Test it on a device: install, use, update and uninstall. The PR's device report covers all four.
2. Publish the zip as a release of the add-in's own repo.
3. Add `catalog/devices/<id>.json` (fields: `CATALOG_SPEC.md`, "Controller scripts with a helper"). The build writes these entries to `catalog-devices.json`, never to
   `catalog.json`, so a client that doesn't know the layout doesn't see them.
4. **Gen2:** a release may carry an aarch64 zip from the start. It is listed once the entry has `"builds": ["armv7", "aarch64"]`, which a maintainer
   adds after an install, update and uninstall on a Gen2 device.

The website shows them on the **Controllers** shelf, with the controller mappings, or under **Addins → Script** when the entry says `"controller": false` (2026-12-28, offline), labelled "includes a native library" or "runs a program as root" and with
their flags. Plugin Manager 3.0.3 and later installs, updates and removes them (host tests only, no device run; 2026-12-28); the version after 3.0.3 lists one
with `"controller": false` under Addins, as the website does. The desktop app doesn't show them, and the zip's `INSTALL.md` has the steps by hand.

## Tests

- `tools/test_devices.sh` (run by `tools/test_catalog.py`, `DevicesTest`): the devices installer against scratch content drives: a first install, the same
  version again, an update with edited, dropped and new files, a downgrade, uninstalling from the folder and from the release, each drive and
  content folder, `-t`, every refusal (another folder with the script, a folder it did not make, a link, an older MPC OS, damaged or extra
  files, a full drive), a `noexec` drive, a copy that fails, links at the staging names, and installs, updates and uninstalls stopped at each step. `BUSYBOX=/path/to/busybox` runs it
  with the device's shell and tools (the default when `busybox` is on the PATH).
- `tools/test_addin.sh` (run by `tools/test_catalog.py`): the installer against scratch systemd trees with two
  addins side by side: appending to a list, idempotency, settings kept, one uninstall leaving the other, the quoted
  form, the shared drop-in, the winning drop-in, `inmusic-mpc`, a read-only unit and a firmware update changing its
  list, the folder's own uninstaller, refusals of odd folders (`/`, `/etc`, `..`, a folder not named after the addin)
  and bad manifests, a library that is not a 32-bit ARM shared object, a drop-in from a newer format, an
  uninstall that keeps a file the user added, mod launcher hooks, Hakai's launcher (its quoted and inline lists, the stock
  launcher left alone, a read-only root, a shape it can't parse), and the reload unit for an `/etc` overlay (written once,
  removed with the last addin, never over someone else's file, nothing without an overlay). `BUSYBOX=/path/to/busybox` runs it
  in the device's shell (the default when `busybox` is on the PATH).
- `tools/test_catalog.py` (`AddinTest`, `StoreTest`): packaging, validation and tampering, registry and
  `catalog.tsv`, and `mpc-store.sh` installing, updating and removing an addin alongside a plugin.
- `tools/desktop`: `go test ./...` (`addin_test.go`) and `ui_test/ui_addins.py`.
