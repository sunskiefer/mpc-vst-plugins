# Adding things to the catalog

One page that says, for each kind of thing the catalog lists, **what to package, which file the entry goes in, which command checks it, and what a
maintainer looks at.** The rules behind each kind are in `CATALOG_SPEC.md`; the review checklist is `CATALOG_REVIEW.md`. Every change is a pull request to
`open-mpc/mpc-vst-plugins`; CI runs the checker named below, and a maintainer reads the zip against the entry before merging (nothing here is merged
unseen, and `flags_reviewed` is only ever set by a maintainer).

| What | Entry goes in | Checker | The Plugin Manager can install it |
|---|---|---|---|
| A plugin (VST2/VST3 for the standalone MPCs and Force) | `catalog/plugins/<id>.json` | `tools/catalog_build.py --require-portable <id>` | yes |
| An add-in (an `LD_PRELOAD` library or a service) | `catalog/plugins/<id>.json`, `kind: "addin"` | the same, plus `docs/ADDINS.md` | yes |
| A free closed-source plugin | `catalog/closed/<id>.json` | `tools/catalog_check.py` | yes |
| A **launcher app** (runs from MPC's Launchers menu, MPC OS 3.11+) | `catalog/device_apps.json`, `kind: "tool"` | `tools/device_apps_check.py` | yes |
| A **controller script** (a `.ini` and a Lua file, MPC OS 3.11+) | `catalog/controllers.json` | `tools/controllers_check.py` | yes |
| A **device script**: a Lua script that is not a MIDI controller mapping (a workflow or utility script, MPC OS 3.11+) | `catalog/controllers.json`, `kind: "script"` | `tools/controllers_check.py` | yes |
| A controller script **with a helper**: a program or native library (MPC OS 3.11+) | `catalog/devices/<id>.json`, `kind: "addin"`, `layout: "devices"` | `tools/catalog_build.py --require-portable <id>` | not yet: installed by hand |
| An alternative OS (takes the stock MPC app's place at boot) | `catalog/device_apps.json` | `tools/device_apps_check.py` | no: listed only |
| A companion app (desktop or phone app) | `catalog/apps.json` | `tools/app_check.py` | no: listed only |

Run the whole suite before you open the PR: `cd tools && python3 -m unittest test_catalog`.

## A controller script

MPC OS 3.11 reads a controller script from `Devices/` inside `MPC Documents` (`Force Documents` on a Force) on the internal drive: a `.ini` file that names the
MIDI ports and the Lua script, and the `.lua` itself (Akai's SDK, `midi-controller-scripts`). The catalog lists it, the Plugin Manager installs it.

1. **Get the folder right.** One folder with exactly one `.ini` (`[info]` has `device`, `script` and `scriptVersion`; **no `checksum` line**: that is for Akai's
   official scripts and a wrong one makes MPC skip yours), the `.lua` it names (a lower-case `.lua`, in the same folder, readable source), and optionally a
   README. No sub-folders. Names use letters, digits, `-`, `_`, `+` only, because the Plugin Manager puts them in paths. MPC loads one script per `.lua` base
   name, so pick a name nobody else uses (the checker refuses a duplicate in the list).
2. **Package it:** `python3 tools/package_controller.py path/to/MyPad --version 1.0.0 --out dist`. It checks the folder against the rules above, writes
   `MyPad-1.0.0.zip` (one folder `MyPad/`, reproducible: the same files give the same sha256) and prints the sha256 and the entry to fill in.
3. **Release it:** attach the zip to a GitHub release (tag `v1.0.0`) in the script's own repo. The URL in the entry is that asset's `releases/download/` URL. A
   new version is a new release and a PR that changes `version`, the URL and the sha256.
4. **Test it on a real device** (MPC OS 3.11 or later, standalone) and record it: copy the folder to `Devices/`, turn **UNVERIFIED CONTROLLER SCRIPTS** on in
   MPC (off and on if it is already on), plug the controller in, use it, then remove the folder. `tested` says who, when, which version, the MPC OS, the MPC
   model and the controller hardware, and that you covered `install`, `normal-use` and `uninstall`.
5. **Add the entry** to `catalog/controllers.json` (the packager's output is the skeleton): `id`, `title`, `summary` (one or two plain sentences), `author`,
   `license` (the script's), `repo`, `release` (the release page), `version`, `works_with` (the controllers, as the `.ini` `device` line names them), `download`,
   `install` (`{"type": "controller", "folder", "script", "min_os": "3.11"}`), `tested`, `content` (`source_complete` and `no_manufacturer_branding` true: no
   manufacturer logos or artwork; naming the controller is fine), optionally `screenshot`, `docs`, `models`.
6. **Check:** `python3 tools/controllers_check.py`, then the unit tests.

A script runs in MPC's sandboxed Lua (`base`, `string`, `table`, `math`: no files, network or programs), so an entry has no risk flags. One that loads a
native library with `package.loadlib` goes in `catalog/devices/` instead (next section). The reviewer reads the Lua, checks the zip against the entry (sha256, one folder, `.ini` fields, no `checksum`, the `script` name matches) and that the device report is real.

### A script that is not a MIDI controller (`kind: "script"`)

A Lua-only script that works inside a project rather than mapping a MIDI controller (a workflow or utility script: for example one that runs when MPC duplicates a track and copies its MIDI) is listed in the same file with the same zip layout, `install` block and review. On the catalog site it is shown under **Script** on the Addins shelf, not on the Controllers shelf (which shows controller mappings only). Set `"kind": "script"` in the entry and package it with `--kind script`:

```
python3 tools/package_controller.py path/to/MyScript --version 1.0.0 --kind script --out dist
```

Its skeleton has no `works_with` and no `controller` in `tested` (kind `"controller"` is the default, and needs both). Leave `works_with` out unless the script is for a named port or device, and test it on a real MPC the same way: the device report still covers `install`, `normal-use` and `uninstall`. In the `summary`, say what it does rather than calling it a controller.

Scripts that already exist in the community (see the `open-mpc/mpc-controllers` list) are packaged the same way: the author's repo stays the source, the
catalog entry points at a release of it. If the author has no release in this layout, open a PR to their repo that adds the folder layout and a release
workflow (or send them the zip and the steps above) before the catalog entry goes in.

## A controller script with a program

For a script that starts a program or loads a native library. It is shown on the Controllers shelf with the controller mappings, with a label that says so; if it maps no MIDI controller, set `"controller": false` in its entry and it is shown under Addins, Script. The rules, the packager and the installer are in `ADDINS.md`, "Controller scripts with a program".

1. **Package it:** `python3 tools/release_devices.py --dir build/Pad-One --id pad-one --name "Pad One" --version 1.0.0 --repo you/pad-one --license MIT -o dist`.
2. **Test the zip on a device:** install, use, update and uninstall it, by hand and with `install.sh`, and note the MPC OS version and the model.
3. **Publish it** as a release `v1.0.0` (not a pre-release: those aren't shown) in the script's own repo, with the source of every program and the script that builds it.
4. **Add the entry**, `catalog/devices/pad-one.json`:
   ```json
   { "id": "pad-one", "name": "Pad One", "author": "You", "repo": "you/pad-one", "kind": "addin", "layout": "devices", "license": "MIT",
     "min_os": "3.11", "folder": "Pad-One", "scripts": ["padOne"], "style": "control", "tags": ["remote", "network"],
     "summary": "What it does. Runs a program as root. Needs MPC's UNVERIFIED CONTROLLER SCRIPTS enhancement. Tested on MPC OS 3.11." }
   ```
5. **Check it:** `python3 tools/catalog_build.py --check-registry`, then `--require-portable pad-one` once the release is public.

A maintainer reads the source, the calls the checker found and the device report, and sets `flags_reviewed`.

## A launcher app

An app MPC OS 3.11 starts from the Launchers page of the Mode menu: a folder `Launchers/<id>/` with `launcher.json` (`{"name", "file32", "file64"}`), the
`button.png` and the program (Akai's SDK, `launchers`). The Plugin Manager itself is one. The entry is a `device_apps.json` system with `"kind": "tool"`
(spec: `CATALOG_SPEC.md`, "Launcher apps: kind tool").

1. **Layout:** the release zip holds exactly one folder, named like `install.folder`, with `launcher.json` at its top. Anything the app installs outside
   its folder (a library in MPC's preload, a service) must have an `uninstall.sh` in that folder that undoes it: the Plugin Manager runs it before it
   deletes the folder. A launcher app that replaces a catalog add-in lists that add-in's id in `install.conflicts`, so the Manager refuses to install both.
2. **Release:** a GitHub release with the zip; the entry pins the URL and the sha256 (`sha256sum file.zip`).
3. **Test on a device** (MPC OS 3.11 or later): install from the zip, run the app from the Launchers page, remove it. The report's `covered` has `first-run`,
   `normal-use` and `uninstall`, and `firmware` says the MPC OS version.
4. **Entry:** `kind: "tool"`, the common fields, `install` (`{"type": "launcher", "folder", "min_os": "3.11"}`), `uninstall` (one line), `user_data.writes_outside`
   (everything it writes outside its folder; `[]` for none), `content`, and `flags` for risky behaviour (root, a network service). A maintainer sets
   `flags_reviewed`; do not set it yourself. `user_data.changes_stock_data` is `false` unless the app changes values in `MPC.settings` (MPC's own
   preferences): then set it `true` and list each value in `user_data.mpc_settings` as `{"name": "TUI.Screensaver.Timeout", "purpose": "..."}`. Write only
   those, only while MPC is stopped, after a backup, and say in the PR how it protects the file. A maintainer reviews the list and sets
   `mpc_settings_reviewed`; do not set it yourself. Projects and samples stay untouched either way.
5. **Check:** `python3 tools/device_apps_check.py`.

## An alternative OS

Same file, `kind` left out (or `"os"`): a standalone system that takes the stock app's place at boot. It is listed, never installed by the Plugin Manager,
and has the strictest rules (pinned stock firmware, no root filesystem writes, a documented way to skip it at boot, reviewed flags). Read `CATALOG_SPEC.md`
"Alternative OS" and `CATALOG.md` "Alternative OS entries" first.

## A plugin, an add-in, a closed-source plugin, a companion app

These are the older paths, unchanged: `RELEASING.md` (packaging and the release workflow), `ADDINS.md` (the add-in manifest and the `LD_PRELOAD` rules),
`CLOSED_SOURCE.md`, and for a companion app `CATALOG_SPEC.md` "Companion apps" with `tools/app_check.py`.

## What the Plugin Manager checks before it installs a launcher app or a controller script

So you know what a zip must look like: the download is `https` and its sha256 matches the entry; the file list is read before anything is unpacked and
refused if any name is absolute or contains `..`, if there is more than one top folder or it is not the entry's folder, or if the required files are missing
(`launcher.json`; or a `.ini` and the `.lua` the entry names); the folder is unpacked beside the target and swapped in (the old one is put back if that fails);
the entry's version is written into the folder (`.pm-installed`) so UPDATE shows when the catalog has a newer one; REMOVE needs a second tap.
