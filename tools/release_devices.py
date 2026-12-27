#!/usr/bin/env python3
"""Package a devices addin (controller scripts and the programs they start, one folder in MPC's Devices folder) as one shareable zip.

  tools/release_devices.py --dir build/Pad-One --id pad-one --name "Pad One" --version 1.0.0 --repo owner/name --license MIT
                           [--about "one line"] [--requires "one line"] [--folder-name Pad-One] [-o dist]

--dir holds exactly what goes into Devices/<folder>/: the .lua scripts, one .ini for each, the programs (dynamically linked, all for one CPU)
and any other file they read. The zip, <folder>-<version>-mpc-armv7.zip or -mpc-aarch64.zip, unpacks to <folder>-<version>/ with:
  <folder>/                   those files
  install.sh, uninstall.sh,   the installer from tools/release/devices (docs/ADDINS.md, "Controller scripts with a program")
  devices-lib.sh
  INSTALL.md                  generated instructions
  mpc-plugin.json             the catalog manifest (kind "addin", layout "devices", docs/CATALOG_SPEC.md)
  SHA256SUMS
The zip is reproducible: the same files give the same sha256. It is checked with tools/catalog_check.py's rules before it is written.
A script that needs no program is a controller script: tools/package_controller.py. Standard library only.
"""
import argparse
import hashlib
import json
import os
import shutil
import stat
import sys
import tempfile
import zipfile

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import catalog_check  # noqa: E402
from package_controller import SKIP  # noqa: E402

INSTALL_MD = """# {name} {version}

{about}A controller script with a helper, for MPC OS standalone devices. MPC loads the script when it starts, and the script starts or loads the
helper, which runs as root, as MPC does: {programs}.

## Requirements

- {device}
- MPC OS {min_os} or later, with the **UNVERIFIED CONTROLLER SCRIPTS** enhancement on.
{requires}- Installing scripts this way is unofficial: back up first, use at your own risk.

## Install by hand

Works on a stock device.

1. Unzip, and copy only the inner folder, `{folder}/`, into `MPC Documents/Devices/` on the device's drive (`Force Documents/Devices/` on a Force).
   Replace the old one when you update.
2. Restart the device.

To uninstall, delete that folder and restart. The installer below won't touch a folder you copied by hand: delete it first if you change over.

## Install over SSH

Needs root shell access, which stock MPC OS doesn't offer.

1. Unzip, then copy the whole folder to the device, e.g. `scp -r {top} root@<device-ip>:/tmp/`
2. Run it: `ssh -t root@<device-ip> sh /tmp/{top}/install.sh`

The installer copies the files into `{folder}/` in MPC's `Devices` folder (in `MPC Documents`, or `Force Documents` on a Force) and **restarts MPC**
(save your project first). It shows the full path before it asks. `-t <Devices folder>` names another `Devices` folder, `-y` skips the question,
and `-n` leaves the restart to you.

Run a newer version's installer to update. If you changed a script, your copy is kept beside the new one, as `<script>.lua.edited-<version>`.

### Uninstall

Run `uninstall.sh` in the installed folder, or in this one: `ssh -t root@<device-ip> sh /tmp/{top}/uninstall.sh`. It deletes the files the installer
put there, and the folder if nothing else is in it, and restarts MPC.

## Files

See `SHA256SUMS`. Made with [mpc-vst-plugins](https://github.com/open-mpc/mpc-vst-plugins) (`docs/ADDINS.md`).
"""


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--dir", required=True, help="folder with the scripts, their .ini files and the programs")
    ap.add_argument("--id", required=True, help="catalog id; never changes")
    ap.add_argument("--name", required=True, help="the name people see")
    ap.add_argument("--version", required=True)
    ap.add_argument("--repo", help="source repo, owner/name (for the catalog manifest)")
    ap.add_argument("--license", help="SPDX license id (for the catalog manifest)")
    ap.add_argument("--about", default="", help="one-line description")
    ap.add_argument("--requires", default="", help="extra requirements, one line")
    ap.add_argument("--folder-name", help="the folder in Devices (default: the name of --dir); never changes")
    ap.add_argument("-o", "--out", default="dist")
    a = ap.parse_args()

    if not catalog_check.SEMVER.fullmatch(a.version):
        raise SystemExit("--version must be X.Y.Z")
    folder = a.folder_name or os.path.basename(os.path.abspath(a.dir))
    names = sorted(f for f in os.listdir(a.dir) if f not in SKIP and not f.startswith("."))
    for f in names:
        if not os.path.isfile(os.path.join(a.dir, f)):
            raise SystemExit("%s is not a file: a devices addin is one folder with no sub-folders" % f)
    files = {f: open(os.path.join(a.dir, f), "rb").read() for f in names}
    elfs = {f: d for f, d in files.items() if d[:4] == b"\x7fELF"}
    if not elfs:
        raise SystemExit("no program in %s: a controller script on its own is packaged with tools/package_controller.py" % a.dir)
    arch = "aarch64" if all(catalog_check.arm64(d) for d in elfs.values()) else "armv7"   # a mix is refused below, naming the file

    manifest = {
        "schema": 1, "id": a.id, "name": a.name, "version": a.version, "param_compat": int(a.version.split(".")[0]),
        "kind": "addin", "layout": "devices", "folder": folder, "scripts": [f[:-4] for f in names if f.endswith(".lua")],
        "native": sorted(elfs), "files": names, "arch": arch, "max_glibc": catalog_check.newest_glibc(elfs.values()),
        "min_os": catalog_check.DEVICES_MIN_OS[0], "about": a.about, "requires": a.requires, "source_repo": a.repo, "license": a.license,
    }
    top = "%s-%s" % (folder, a.version)
    pack = {folder + "/" + f: d for f, d in files.items()}
    for f in catalog_check.DEVICES_SCRIPTS:
        pack[f] = catalog_check.device_text(open(os.path.join(HERE, "release", "devices", f), "rb").read())
    pack["mpc-plugin.json"] = (json.dumps(manifest, indent=2, ensure_ascii=False) + "\n").encode()
    pack["INSTALL.md"] = INSTALL_MD.format(
        name=a.name, version=a.version, about=(a.about + "\n\n") if a.about else "", programs=", ".join("`%s`" % f for f in sorted(elfs)),
        device=("A Gen2 MPC (aarch64: Live III, One G2, Key(s) G2). The installer refuses anything else." if arch == "aarch64" else
                "A Gen1 MPC or a Force (32-bit ARM: MPC Live / Live II, One, X, Key 61, Key 37). The installer refuses anything else."),
        min_os=manifest["min_os"], requires=("- %s\n" % a.requires) if a.requires else "", top=top, folder=folder).encode()
    pack["SHA256SUMS"] = "".join("%s  %s\n" % (hashlib.sha256(d).hexdigest(), f) for f, d in sorted(pack.items())).encode()

    stage = tempfile.mkdtemp()
    try:
        zname = "%s-mpc-%s.zip" % (top, arch)
        zpath = os.path.join(stage, zname)
        with zipfile.ZipFile(zpath, "w", zipfile.ZIP_DEFLATED) as z:
            for f, d in sorted(pack.items()):
                info = zipfile.ZipInfo(top + "/" + f, date_time=(2026, 1, 1, 0, 0, 0))
                info.create_system = 3
                info.compress_type = zipfile.ZIP_DEFLATED
                info.external_attr = (stat.S_IFREG | (0o755 if f in ("install.sh", "uninstall.sh") or d[:4] == b"\x7fELF" else 0o644)) << 16
                z.writestr(info, d)
        errors, warnings, _ = catalog_check.check(zpath)
        for w in warnings:
            print("warning: " + w, file=sys.stderr)
        if errors:
            raise SystemExit("\n".join("error: " + e for e in errors))
        os.makedirs(a.out, exist_ok=True)
        shutil.move(zpath, os.path.join(a.out, zname))
    finally:
        shutil.rmtree(stage)
    out = os.path.join(a.out, zname)
    print("%s (%d files, %.1f MB)\nsha256 %s" % (out, len(pack), os.path.getsize(out) / 1e6, hashlib.sha256(open(out, "rb").read()).hexdigest()))


if __name__ == "__main__":
    main()
