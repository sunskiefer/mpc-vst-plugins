#!/usr/bin/env python3
"""Package a built plugin as one shareable zip with an installer and generated install instructions.

  tools/release.py --so build/x.so --skin "build/skin/<vendor> - VST - <name>" --entry build/pluginlist-entry.xml \
      --version 1.0.0 [--extra DIR:sub] [--bench bench.json] [--about "one line"] [-o dist]

The zip unpacks to <Name>-<version>/ with:
  install.sh / uninstall.sh   run on the device as root (MPC is stopped and restarted, MPC.settings is backed up)
  portable/<skin>/            the plugin as ONE self-contained folder, copied into a Synths folder (default /sdcard/Synths):
                              version.xml, plugin-meta.xml (file="%payload-path%/<skin>/<so>", the installer fills in the
                              Synths folder), the .so, Plugin Skins/ and any extras (data next to the .so)
  INSTALL.md                  generated instructions (scripted and manual), requirements, bench results
  mpc-plugin.json             machine-readable manifest for the catalog (docs/CATALOG_SPEC.md)
  plugin_list.awk, SHA256SUMS
Standard library only. See docs/RELEASING.md.
"""
import argparse
import html
import hashlib
import json
import os
import re
import shutil
import stat
import sys
import tempfile
import zipfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from user_files import user_files_problems  # noqa: E402
from catalog_check import device_text, device_text_problems, max_glibc, render_installer  # noqa: E402
import skin_compat  # noqa: E402
import deps  # noqa: E402

HERE = os.path.dirname(os.path.abspath(__file__))


def walk(top):
    """Every file and symlink under top (symlinks, including ones to directories, are not followed)."""
    for d, dirs, files in os.walk(top):
        dirs.sort()
        for f in sorted(files + [x for x in dirs if os.path.islink(os.path.join(d, x))]):
            yield os.path.join(d, f)


def zip_rel(path, start):
    """A path inside the zip, SHA256SUMS and MODES: always with "/" (os.path.relpath gives backslashes on Windows)."""
    return os.path.relpath(path, start).replace(os.sep, "/")


def device_script(path):
    """A file the device runs with sh or awk (so it has to be LF, without a BOM): by its name, or by its shebang."""
    if path.lower().endswith((".sh", ".awk", ".bash")):
        return True
    with open(path, "rb") as f:
        head = f.readline(128)
    if not head.startswith(b"#!"):
        return False
    return any(os.path.basename(w).decode("ascii", "replace") in ("sh", "ash", "bash", "dash", "awk", "gawk", "mawk")
               for w in head[2:].split())


ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
ap.add_argument("--so", required=True)
ap.add_argument("--skin", required=True, help="the skin folder '<vendor> - VST - <name>'")
ap.add_argument("--entry", required=True, help="pluginlist-entry.xml from the port's build")
ap.add_argument("--version", required=True)
ap.add_argument("--extra", action="append", default=[], help="SRC:DEST extra data, DEST relative to the plugin folder (e.g. bin:engine/bin); a leading vst/ is accepted for old scripts")
ap.add_argument("--bench", help="JSON line from `tools/bench.sh ... -j` on a Gen1 device")
ap.add_argument("--about", default="", help="one-line description for INSTALL.md")
ap.add_argument("--folder-name", help="name part of the plugin folder when it differs from the plugin-list name (default: the list name); the folder name is kept so upgrades keep the user's data")
ap.add_argument("--asset-name", help="file-name stem of the release zips (<stem>-<version>-mpc-<arch>.zip) when it must stay as it was "
                "after a rename (default: from the folder name); letters, digits and hyphens")
ap.add_argument("--retire", action="append", default=[], metavar="FOLDER",
                help="'<vendor> - VST - <name>': an OLD plugin folder this package replaces under another name (a renamed plugin, same uid). The installer removes it, "
                     "but only if its mpc-plugin.json carries this package's id, and moves its --user-data files into the new folder")
ap.add_argument("--id", help="catalog id: lowercase letters, digits, hyphens (default: from the plugin name)")
ap.add_argument("--repo", help="source repo, owner/name (for the catalog manifest)")
ap.add_argument("--license", help="SPDX license id of the plugin (for the catalog manifest)")
ap.add_argument("--closed-source", action="store_true",
                help="mark the package \"source\": \"closed\" in mpc-plugin.json (catalog/closed/ entries; the Plugin Manager badges it)")
ap.add_argument("--requires", default="", help="extra requirements, one line (e.g. 'MPC OS 3.10.1 or later')")
ap.add_argument("--min-os", default="", metavar="VER",
                help="the generated install.sh refuses MPC OS older than VER (e.g. 3.10.1) before changing anything; the Plugin Manager's own "
                     "package uses it so an old Manager on firmware it no longer supports rolls the update back")
ap.add_argument("--depends", action="append", default=None, metavar="DEP",
                help="another catalog plugin this one needs, with optional version rules: tr-mpc=same, percolator>=2.0.0,<3.0.0 (repeat for more)")
ap.add_argument("--conflicts", action="append", default=None, metavar="ID",
                help="a catalog plugin that must not be installed beside this one (repeat for more)")
ap.add_argument("--user-data", action="append", default=[], metavar="REL",
                help="path inside the plugin folder where the USER puts their own files (ROMs, kits); the installer keeps it on upgrade and moves it in from the old /sdcard/vst layout")
ap.add_argument("--user-files", metavar="JSON",
                help="a JSON file describing the user's own files the plugin needs (ROMs): per folder, rules for what a good file is (docs/CATALOG_SPEC.md, user_files). "
                     "The desktop installer checks and uploads them. Each folder must be inside a --user-data folder")
ap.add_argument("--so-path", help="where the .so goes inside the plugin folder (default: its name, at the folder root); an Akai SDK "
                "build keeps it in VST/ (e.g. VST/simple-synth-arm32.so) and finds its folder by plugin.json, so the layout is kept")
ap.add_argument("-o", "--out", default="dist")
a = ap.parse_args()
if a.min_os and not re.fullmatch(r"[0-9]+(\.[0-9]+){1,3}", a.min_os):
    raise SystemExit("--min-os must be a version like 3.10.1")

entry = open(a.entry).read().strip()
attr = {k: html.unescape(v) for k, v in re.findall(r'(\w+)="([^"]*)"', entry)}
name, so_name = attr["name"], os.path.basename(attr["file"])
so_path = a.so_path or so_name
if not re.fullmatch(r"[A-Za-z0-9._-]+(/[A-Za-z0-9._-]+)*", so_path) or ".." in so_path.split("/") or os.path.basename(so_path) != so_name:
    raise SystemExit("--so-path must be a relative path ending in %s (letters, digits, . _ - and /): %r" % (so_name, so_path))
if os.path.basename(a.so) != so_name:
    raise SystemExit("entry file= is %s but --so is %s" % (so_name, os.path.basename(a.so)))
skin_name = os.path.basename(os.path.normpath(a.skin))
fname = a.folder_name or name
if skin_name != "%s - VST - %s" % (attr["manufacturer"], fname):
    raise SystemExit("skin folder must be named '%s - VST - %s'" % (attr["manufacturer"], fname))
# The folder name goes into plugin-meta.xml's file= as it is: install.sh finds the entry it wrote with a plain-text grep for
# file="<path>", so an XML-escaped name (L&#x27;Cronx) is never found and the install rolls back (#1816). ' and > are legal in a
# double-quoted XML attribute; & < " are not, and no plain-text match can work with them, so refuse those instead.
if any(c in skin_name for c in '&<"'):
    raise SystemExit("the skin folder name can't contain & < or \" (it goes unescaped into MPC.settings' file=): %r" % skin_name)
for need in ("version.xml", "Plugin Skins/TUI.json"):
    if not os.path.exists(os.path.join(a.skin, need)):
        raise SystemExit("skin is missing " + need)
bench = json.loads(open(a.bench).read().strip().splitlines()[-1]) if a.bench else None

slug = re.sub(r"[^A-Za-z0-9]+", "-", fname).strip("-")
if a.asset_name:
    if not re.fullmatch(r"[A-Za-z0-9]+(-[A-Za-z0-9]+)*", a.asset_name):
        raise SystemExit("--asset-name must be letters, digits and single hyphens: %r" % a.asset_name)
    slug = a.asset_name
top = "%s-%s" % (slug, a.version)
stage = tempfile.mkdtemp()
root = os.path.join(stage, top)
os.makedirs(root)
# The plugin is ONE folder: the skin, the .so and its data. plugin-meta.xml names the .so with a %payload-path% placeholder that
# the installer fills in with wherever it puts the folder (e.g. /sdcard/Synths or /media/<card>/Synths). Engines find their data
# next to the .so (wrapper/plugin_dir.h, MODULE_SUBDIR), so extras go inside the same folder.
folder = "portable/" + skin_name
pdir = os.path.join(root, "portable", skin_name)
shutil.copytree(a.skin, pdir)
os.makedirs(os.path.dirname(os.path.join(pdir, so_path)), exist_ok=True)
shutil.copy2(a.so, os.path.join(pdir, so_path))
extras = []
for spec in a.extra:
    src, _, dest = spec.rpartition(":")   # from the right: a Windows source path starts with its drive letter (C:\build\engine)
    dest = dest[4:] if dest.startswith("vst/") else dest
    if not src or not os.path.exists(src):
        raise SystemExit("--extra needs SRC:DEST, SRC an existing file or folder and DEST relative to the plugin folder "
                         "(a Windows source path's drive colon is not the separator): %r" % spec)
    if not re.fullmatch(r"[A-Za-z0-9._-]+(/[A-Za-z0-9._-]+)*", dest) or ".." in dest.split("/"):
        raise SystemExit("--extra DEST must be a relative path of letters, digits, . _ - and / (no spaces or ..): %r" % dest)
    d = os.path.join(pdir, dest)
    os.makedirs(os.path.dirname(d), exist_ok=True)
    shutil.copytree(src, d, symlinks=True) if os.path.isdir(src) else shutil.copy2(src, d)
    # a payload's own shell and awk scripts run on the device too, and a Windows build folder has CRLF in them
    for p in (walk(d) if os.path.isdir(d) else [d]):
        if os.path.islink(p) or not device_script(p):
            continue
        with open(p, "rb") as f:
            raw = f.read()
        fixed = device_text(raw)
        if fixed != raw:
            print("note: %s: LF line endings, no BOM (it runs on the device)" % zip_rel(p, pdir))
            with open(p, "wb") as f:
                f.write(fixed)
    extras.append(dest)
meta = re.sub(r'(\s)file="[^"]*"', lambda m: '%sfile="%%payload-path%%/%s/%s"' % (m.group(1), skin_name, so_path), entry, count=1)
open(os.path.join(pdir, "plugin-meta.xml"), "w", newline="\n").write(meta + "\n")
# plugin_list.awk runs on the device, so it has to ship with LF line endings: with CRLF the device awk stops at
# the first line of code ("Unexpected token"), and a Windows checkout (core.autocrlf) has CRLF in tools/release/.
# Every other text file here is written with an explicit LF; this one is copied, so normalise it here too.
with open(os.path.join(HERE, "release", "plugin_list.awk"), "rb") as f:
    awk_program = device_text(f.read())
with open(os.path.join(root, "plugin_list.awk"), "wb") as f:
    f.write(awk_program)


for d in a.user_data:
    if not re.fullmatch(r"[A-Za-z0-9._-]+(/[A-Za-z0-9._-]+)*", d) or ".." in d.split("/"):
        raise SystemExit("--user-data must be a relative path of letters, digits, . _ - and / (no spaces or ..): %r" % d)
user_files = []
if a.user_files:
    user_files = json.load(open(a.user_files))
    problems = user_files_problems(user_files, a.user_data)
    if problems:
        raise SystemExit("--user-files: " + "; ".join(problems))
for r in a.retire:
    if not re.fullmatch(r"[^/:\\\"'$`&|;<>*?#@,^]+ - VST - [^/:\\\"'$`&|;<>*?#@,^]+", r) or r == skin_name:
        raise SystemExit("--retire must be an old plugin folder '<vendor> - VST - <name>' other than this one, without / : \\ \" ' $ ` & | ; < > * ? # @ , ^: %r" % r)
plugin_id = a.id or re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")
if not re.fullmatch(r"[a-z0-9]+(-[a-z0-9]+)*", plugin_id):
    raise SystemExit("--id must be lowercase letters, digits and hyphens")
legacy_so = "/sdcard/vst/" + so_name   # where the previous layout installed the .so (and its data, next to it)
sub = {"@NAME@": name, "@SO_NAME@": so_path, "@SKIN@": skin_name,
       "@EXTRAS@": " ".join("'%s'" % e for e in extras), "@VERSION@": a.version,
       "@UID@": attr["uid"], "@LEGACY_SO@": legacy_so, "@USER_DATA@": " ".join(a.user_data),
       "@RETIRE@": ":".join(a.retire), "@ID@": plugin_id, "@MIN_OS@": a.min_os}
for script in ("install.sh", "uninstall.sh"):
    text = render_installer(open(os.path.join(HERE, "release", script)).read(), sub)
    p = os.path.join(root, script)
    open(p, "w", newline="\n").write(text)
    os.chmod(p, 0o755)

def executable(path):
    """The file's exec bit. Windows has none: there scripts (#!) and ELF binaries count as executable, as they would be
    in a git checkout on macOS or Linux."""
    if os.name != "nt":
        return bool(os.stat(path).st_mode & stat.S_IXUSR)
    with open(path, "rb") as f:
        head = f.read(4)
    return head == b"\x7fELF" or head[:2] == b"#!"


def elf_machine(path):
    d = open(path, "rb").read(20)
    if d[:4] != b"\x7fELF":
        return "not-elf"
    arch = {40: "armv7", 62: "x86_64", 183: "aarch64", 3: "x86"}.get(int.from_bytes(d[18:20], "little"), "unknown")
    return arch if arch != "armv7" or d[4:6] == b"\x01\x01" else "unknown"   # ARM, but not 32-bit little-endian

# INSTALL.md
gen2 = elf_machine(a.so) == "aarch64"   # a Gen2 (64-bit) build: its INSTALL.md names the Gen2 device class, drive and plugin-list key
SYNTHS = "<your Synths folder>" if gen2 else "/sdcard/Synths"   # Gen2: /nvme/Synths on a Live III, /storage/Synths on a One (docs/GEN2.md)
kind = "instrument" if attr.get("isInstrument") == "1" else "effect"
b = ""
if bench:
    b = ("\n## CPU\n\nMeasured on a Gen1 device (MPC Live/One/X/Force class, Cortex-A17) with `tools/bench.sh` from "
         "[mpc-vst-plugins](https://github.com/open-mpc/mpc-vst-plugins): worst p99 **%.1f%%** of one audio block, worst "
         "block %.1f%%, verdict **%s**. As a rule of thumb, several instances run comfortably when p99 is under 15%%.\n"
         % (bench["p99_pct"], bench["max_pct"], bench["verdict"]))
extra_md = "".join("- `%s` (data next to the plugin)\n" % e for e in extras)
user_md = ("\nYour own files go in %s inside the plugin folder (`%s/%s/`); the installer keeps them when you upgrade "
           "and uninstall, and moves them there from the old `/sdcard/vst` location if you had installed the plugin that way.\n"
           % (", ".join("`%s/`" % d for d in a.user_data), SYNTHS, skin_name)) if a.user_data else ""
REQ_GEN1 = """- A first-generation MPC OS standalone device (32-bit ARM, like the Force, MPC Live / Live II, One, X and Key 61).
  The installer refuses anything else. Newer models are untested.
- **Root shell access** (SSH) to the device, for the scripted install below. Stock MPC OS doesn't offer this; you need a
  modded unit. On MPC OS 3.10.1 and later you can skip it entirely: copy the plugin folder into `VST2 Plugins` (next section).
- Installing plugins this way is unofficial: back up first, use at your own risk."""
REQ_GEN2 = """- A Gen2 MPC OS standalone device (64-bit ARM, aarch64: MPC Live III and the other 64-bit models) on MPC OS 3.x.
  The installer refuses anything else (the 32-bit Force, MPC Live / Live II, One, X and Key 61 need the `-mpc-armv7.zip` build).
- **Root shell access** (SSH) to the device, for the scripted install below. Stock MPC OS doesn't offer this; you need a
  modded unit. On MPC OS 3.10.1 and later you can skip it entirely: copy the plugin folder into `VST2 Plugins` (next section).
- On MPC OS 3.10.1 and later, plugins go in `VST2 Plugins/` at the root of a drive (**`/nvme/VST2 Plugins`** on a Live III),
  which is not a content location: no `MPC.settings` entry and no `SynthContentLocations` check apply to it.
- Before MPC OS 3.10.1, Gen2 devices keep plugins in the internal drive's Synths folder, and the folder differs:
  **`/nvme/Synths`** on a Live III, **`/storage/Synths`** on an MPC One. It must be one of the folders listed under
  `SynthContentLocations` in `/data/Settings/MPC/MPC.settings` (MPC draws a plugin's skin only from a listed folder):
  `grep -A6 SynthContentLocations /data/Settings/MPC/MPC.settings`. Use that folder wherever this guide says
  `<your Synths folder>`.
  Tested on an MPC Live III. Installing plugins this way is unofficial: back up first, use at your own risk."""
install_md = """# {name} {ver}

{about}A native MPC OS plugin ({kind}) with its own MPC screen skin, loaded by MPC's built-in plugin host.

## Requirements

{requirements}

## MPC OS 3.10.1 and later

With Preferences, Enhancements, **External Plugin Support** on, MPC lists the plugin folders in `VST2 Plugins/` at the root
of a drive (`/sdcard/VST2 Plugins/` on a Gen1 internal drive, `/nvme/VST2 Plugins/` on a Live III). Copy `portable/{skin}/`
there and restart MPC: no root shell and no settings edit needed. Create the folder first if the drive hasn't got one yet.
The scripted install below uses that folder too, and finds it once it exists.

## Install (scripted)

1. Unzip, then copy the whole folder to the device, e.g. `scp -r {top} root@<device-ip>:/tmp/`
2. Run it: `ssh root@<device-ip> sh /tmp/{top}/install.sh{install_args}`{install_args_note}

The installer checks the device, **stops MPC** (save your project first), copies `portable/{skin}/` (the plugin, its skin
and its data, as one folder) into the folder this MPC OS loads plugins from (on MPC OS 3.10.1 and later `<drive>/VST2 Plugins`
on an internal or external drive, when that folder exists or already holds this plugin; before 3.10.1 `{synths}`; it prints
the one it uses), backs up
`MPC.settings`, adds the plugin to MPC's plugin list from the folder's `plugin-meta.xml` and starts MPC again. Running it again upgrades in place, keeping your own files.
An older install of this plugin (the previous layout, with the `.so` in `/sdcard/vst`) is replaced, not duplicated.
`-y` skips the confirmation prompt; `-t <folder>` installs into another Synths folder (for example on a card).
{user_md}
Then add **{name}** to a track from the plugin browser ({where}). Its screen appears in the plugin view,
and the Q-Links follow the page.

## Uninstall

`ssh root@<device-ip> sh /tmp/{top}/uninstall.sh` removes the plugin folder and the plugin-list entry (it also stops and
restarts MPC). Projects that use the plugin will load without it. Files you added yourself are kept.

## Install by hand (MPC OS before 3.10.1)

1. Copy `portable/{skin}/` to `{synths}/{skin}/`. It holds `{so}`, `plugin-meta.xml`, `version.xml`, `Plugin Skins/`
   and the data:
{extra_md}2. Stop MPC: `systemctl stop acvs`. If there is no `acvs` service (`systemctl cat acvs` fails, as on some MPC OS 2.x versions and on Hakai-enabled systems), use `systemctl stop inmusic-mpc`.
3. Back up the settings file, `MPC.settings` (on a Force: `/media/az01-internal/Settings/MPC/MPC.settings`).
4. In `MPC.settings`, inside `<VALUE name="{listkey}"><KNOWNPLUGINS>`, add the line from `plugin-meta.xml` with
   `%payload-path%` replaced by `{synths}`. If there is no `{listkey}` value yet, add one just before `</PROPERTIES>`:
   ```xml
   <VALUE name="{listkey}">
     <KNOWNPLUGINS>
       (the line from plugin-meta.xml)
     </KNOWNPLUGINS>
   </VALUE>
   ```
5. Start MPC: `systemctl start acvs`, or `systemctl start inmusic-mpc` if that is the service you stopped. If MPC shows default settings, restore your backup (the XML was malformed).

Edit `MPC.settings` only while MPC is stopped: MPC can save its own copy over a change made while it runs. Tools that
rebuild the whole plugin list from the plugin folders in `Synths` keep this plugin, because it is such a folder.
{bench}
## Files

See `SHA256SUMS`. Made with [mpc-vst-plugins](https://github.com/open-mpc/mpc-vst-plugins).
""".format(name=name, ver=a.version, about=(a.about + "\n\n") if a.about else "", kind=kind, top=top, so=so_name,
           skin=skin_name, extra_md=extra_md, bench=b, user_md=user_md, synths=SYNTHS, listkey="pluginList-arm-64bit" if gen2 else "pluginList-arm",
           install_args=" -t '<your Synths folder>'" if gen2 else "",
           install_args_note=" (on MPC OS 3.10.1 and later, leave out `-t`)" if gen2 else "", requirements=REQ_GEN2 if gen2 else REQ_GEN1,
           where="Instrument plugins" if kind == "instrument" else "Insert effects")
open(os.path.join(root, "INSTALL.md"), "w", newline="\n").write(install_md)


def _json_or_none(path):
    try:
        return json.load(open(path))
    except (OSError, ValueError):
        return None


# which MPC OS generations the skin and library work on: ["2.x", "3.x"] or ["3.x"] (tools/skin_compat.py, docs/OS2_SKINS.md)
os_compat, os_why = skin_compat.os_compat(max_glibc(a.so), _json_or_none(os.path.join(pdir, "Plugin Skins", "TUI.json")),
                                          _json_or_none(os.path.join(pdir, "Plugin Skins", "Q-Links.json")))
if elf_machine(a.so) == "aarch64":
    os_compat, os_why = ["3.x"], ["Gen2 runs MPC OS 3.x only"]
print("MPC OS compatibility: %s%s" % (" and ".join(os_compat), "" if "2.x" in os_compat else " only (not 2.x: %s)" % "; ".join(os_why[:2])))

for problem in deps.check_lists(a.depends, a.conflicts, plugin_id):
    raise SystemExit("--depends/--conflicts: " + problem)
manifest = {
    "schema": 1,
    "id": plugin_id,
    "name": name,
    "version": a.version,
    "kind": kind,
    "uid": attr["uid"],
    "manufacturer": attr["manufacturer"],
    "layout": "portable",
    "so": so_path,
    "skin": skin_name,
    "folder": folder,
    "extras": extras,
    "user_data": a.user_data,
    "retire": a.retire,
    "user_files": user_files,
    "arch": elf_machine(a.so),
    "max_glibc": max_glibc(a.so),
    "os_compat": os_compat,
    "param_compat": int(a.version.split(".")[0]),
    "about": a.about,
    "requires": a.requires,
    **({"min_os": a.min_os} if a.min_os else {}),   # install.sh refuses older firmware (--min-os)
    **({"depends": a.depends} if a.depends is not None else {}),   # absent unless given: the registry entry may hold them (docs/CATALOG_SPEC.md)
    **({"conflicts": a.conflicts} if a.conflicts is not None else {}),
    "source_repo": a.repo,
    **({"source": "closed"} if a.closed_source else {}),
    "license": a.license,
    "cpu": {"p99_pct": bench["p99_pct"], "max_pct": bench["max_pct"], "verdict": bench["verdict"]} if bench else None,
}
# MPC OS 3.10.1 and later list plugins from "<drive>/VST2 Plugins/<Manufacturer> - VST - <Name>/" with a plugin.json (Akai's plugin
# folder format). This folder works there as it is: plugin.json names the .so at the folder root (file32 on Gen1, file64 on Gen2), so
# engines still find their data next to it. Older firmware ignores the file; install.sh keeps registering the folder in MPC.settings.
if manifest["arch"] in ("armv7", "aarch64"):
    if not re.fullmatch(r"[0-9a-fA-F]{1,8}", attr["uid"]):
        raise SystemExit("the plugin-list entry's uid must be hex for plugin.json: %r" % attr["uid"])
    pj = {"name": name, "manufacturer": attr["manufacturer"], "version": a.version, "format": "vst2",   # Akai's schema requires "format"
          "kind": "effect" if kind == "effect" else "instrument", "uid": "0x%08x" % int(attr["uid"], 16),
          "category": attr.get("category") or ("Effect" if kind == "effect" else "Synth"),
          "numInputs": int(attr.get("numInputs", "2" if kind == "effect" else "0")), "numOutputs": int(attr.get("numOutputs", "2")),
          ("file64" if manifest["arch"] == "aarch64" else "file32"): so_path}
    if pj["numOutputs"] <= 0:
        raise SystemExit("numOutputs must be more than 0: MPC 3.10.1 does not list a plugin with no outputs")
    for k, v in (("description", a.about), ("license", a.license), ("url", "https://github.com/" + a.repo if a.repo else "")):
        if v:
            pj[k] = v
    # the MPC Sample's Knob FX knobs (1.4+, Akai's SDK docs/knob-fx.md), from gen_vst.py's knob_fx() next to the entry
    kfx = os.path.join(os.path.dirname(os.path.abspath(a.entry)), "knob-fx.json")
    if kind == "effect" and os.path.exists(kfx):
        pj.update({k: v for k, v in json.load(open(kfx)).items() if k in ("knobs", "shiftKnobs", "shortName")})
    open(os.path.join(pdir, "plugin.json"), "w", newline="\n").write(json.dumps(pj, indent=2) + "\n")
    manifest["vst2"] = True
open(os.path.join(root, "mpc-plugin.json"), "w", newline="\n").write(json.dumps(manifest, indent=2) + "\n")
# a copy travels with the installed folder, so a device-side manager can tell which version is installed
open(os.path.join(pdir, "mpc-plugin.json"), "w", newline="\n").write(json.dumps(manifest, indent=2) + "\n")

# MODES: the executable files and symlinks inside the plugin folder (tab separated: "x<TAB>path", "l<TAB>path<TAB>target").
# A zip unpacked on Windows, or copied file by file, loses exec bits and turns symlinks into small text files; install.sh
# re-applies this list after copying so an engine's bundled binaries (yt-dlp, ffmpeg, a private Python) still run.
modes = []
for p in walk(pdir):
    rel = zip_rel(p, pdir)
    if "\t" in rel or "\n" in rel:
        raise SystemExit("a file name with a tab or newline can't go in MODES: %r" % rel)
    if os.path.islink(p):
        modes.append("l\t%s\t%s" % (rel, os.readlink(p)))
    elif executable(p):
        modes.append("x\t" + rel)
open(os.path.join(root, "MODES"), "w", newline="\n").write("\n".join(modes) + ("\n" if modes else ""))

sums = []
for p in walk(root):
    if not os.path.islink(p):
        sums.append("%s  %s" % (hashlib.sha256(open(p, "rb").read()).hexdigest(), zip_rel(p, root)))
open(os.path.join(root, "SHA256SUMS"), "w", newline="\n").write("\n".join(sums) + "\n")

# The device reads these with sh, awk and sha256sum, and each stops at a CR ("Unexpected token" at the first line of
# code) or reads a BOM as part of the first line: a CRLF plugin_list.awk shipped once and the plugin never got
# registered. Everything above writes LF, so this only fires when a future edit copies a file in instead; fail here
# rather than in the installer on the device.
for f in ("install.sh", "uninstall.sh", "plugin_list.awk", "SHA256SUMS", "MODES"):
    with open(os.path.join(root, f), "rb") as fh:
        problem = device_text_problems(f, fh.read())
    if problem:
        raise SystemExit(problem)

os.makedirs(a.out, exist_ok=True)
zpath = os.path.join(a.out, "%s-mpc-%s.zip" % (top, "aarch64" if manifest["arch"] == "aarch64" else "armv7"))   # -mpc-armv7.zip (Gen1) or -mpc-aarch64.zip (Gen2)
with zipfile.ZipFile(zpath, "w", zipfile.ZIP_DEFLATED) as z:
    for p in walk(root):
        info = zipfile.ZipInfo(zip_rel(p, stage), date_time=(2026, 1, 1, 0, 0, 0))
        info.create_system = 3   # unix, so modes and symlinks survive
        if os.path.islink(p):
            info.external_attr = (stat.S_IFLNK | 0o777) << 16
            z.writestr(info, os.readlink(p))
        else:
            info.compress_type = zipfile.ZIP_DEFLATED
            info.external_attr = (stat.S_IFREG | (0o755 if executable(p) else 0o644)) << 16
            with open(p, "rb") as f:
                z.writestr(info, f.read())
shutil.rmtree(stage)
print("%s (%d files, %.1f MB)" % (zpath, len(sums) + 1, os.path.getsize(zpath) / 1e6))
