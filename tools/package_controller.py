#!/usr/bin/env python3
"""Package a controller script for the catalog (catalog/controllers.json): checks the folder against what MPC and the Plugin Manager need, writes the
release zip (one top folder holding the .ini and the .lua it names) and prints the sha256 and the catalog entry to fill in.

  package_controller.py <folder> --version 1.0.0 [--out dist] [--folder-name Name] [--kind controller|script]

The folder holds exactly what goes into Devices/<folder>/: one .ini whose [info] has device, script and scriptVersion (no checksum line: that is for Akai's
official scripts), the .lua it names, and optionally a README. Plain names only (letters, digits, - _ +), because the Plugin Manager puts them in paths.
The zip is `<Name>-<version>.zip` with one folder `<Name>/` (the folder name is the `install.folder` of the entry). It is reproducible: fixed times and
order, so the same files give the same sha256. Prints the entry's `download.sha256`; the url is where you upload the zip (a GitHub release asset).
Exit 1 with the problems listed when the folder is not ready. Used by docs/ADDING_TO_THE_CATALOG.md."""
import argparse
import configparser
import hashlib
import json
import os
import re
import sys
import zipfile

PLAIN = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_+-]*$")
SKIP = {".git", ".DS_Store", "__pycache__"}


def ini_problems(name, data, files, strict=False):
    """-> (problems, [info] section, script file name) of one .ini (its bytes) in a folder holding files.
    strict: a repeated section or key is a problem too."""
    errs, cp = [], configparser.RawConfigParser(strict=strict)
    cp.optionxform = str   # MPC keys are case-sensitive
    try:
        cp.read_string(data.decode("utf-8-sig").replace("\r\n", "\n").replace("\r", "\n"))
    except (configparser.Error, UnicodeDecodeError) as e:
        return ["%s: cannot be read as an .ini (%s)" % (name, e)], {}, ""
    sec = dict(cp.items("info")) if cp.has_section("info") else {}
    for k in ("device", "script", "scriptVersion"):
        if not str(sec.get(k, "")).strip():
            errs.append("%s: [info] needs %s" % (name, k))
    if "checksum" in sec:
        errs.append("%s: remove the checksum line: it is for Akai's official scripts, and a wrong one makes MPC skip the script" % name)
    script = str(sec.get("script", "")).strip()
    if script and (not script.endswith(".lua") or "/" in script or "\\" in script):
        errs.append("%s: script must be a .lua file name in the same folder (lower-case extension)" % name)
    elif script and script not in files:
        errs.append("%s names %s, which is not in the folder" % (name, script))
    return errs, sec, script


def not_lua_source(data):
    return len(data) > 2_000_000 or b"\0" in data


def inspect(folder):
    """The problems with a controller script folder (a list; empty means it can be packaged) and what was found."""
    errs, info = [], {}
    if not os.path.isdir(folder):
        return ["%s is not a folder" % folder], info
    files = sorted(f for f in os.listdir(folder) if f not in SKIP and not f.startswith("."))
    inis = [f for f in files if f.endswith(".ini")]
    if len(inis) != 1:
        return ["the folder must hold exactly one .ini file (it has %d)" % len(inis)], info
    ini_errs, sec, script = ini_problems(inis[0], open(os.path.join(folder, inis[0]), "rb").read(), files)
    if ini_errs and "cannot be read" in ini_errs[0]:
        return ini_errs, info
    errs += ini_errs
    base = script[:-4] if script.endswith(".lua") else ""
    if base and not PLAIN.match(base):
        errs.append("the script name %r must use letters, digits, - _ + only (the Plugin Manager puts it in paths)" % base)
    for f in files:
        if os.path.isdir(os.path.join(folder, f)):
            errs.append("%s: sub-folders are not packaged (keep the script and its .ini in one folder)" % f)
    for f in files:   # "Lua only" on the card has to be true
        p = os.path.join(folder, f)
        data = open(p, "rb").read() if os.path.isfile(p) else b""
        if data[:4] == b"\x7fELF":
            errs.append("%s is a program or library: package a script with a helper with tools/release_devices.py (docs/ADDINS.md)" % f)
        elif f.endswith(".lua") and b"loadlib" in data:
            errs.append("%s uses package.loadlib: package a script with a helper with tools/release_devices.py (docs/ADDINS.md)" % f)
    if script and script in files:
        src = open(os.path.join(folder, script), "rb").read()
        if not_lua_source(src):
            errs.append("%s does not look like Lua source (binary or over 2 MB): the catalog lists readable source only" % script)
    info = {"ini": inis[0], "device": str(sec.get("device", "")).strip(), "manufacturer": str(sec.get("manufacturer", "")).strip(),
            "script": base, "scriptVersion": str(sec.get("scriptVersion", "")).strip(), "files": files}
    return errs, info


def build(folder, name, version, out, kind="controller"):
    errs, info = inspect(folder)
    if not PLAIN.match(name):
        errs.append("the folder name %r must use letters, digits, - _ + only" % name)
    if not re.match(r"^\d+\.\d+\.\d+$", version):
        errs.append("version must look like 1.0.0")
    if kind not in ("controller", "script"):
        errs.append("kind must be controller or script")
    if errs:
        return errs, None
    os.makedirs(out, exist_ok=True)
    path = os.path.join(out, "%s-%s.zip" % (name, version))
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as z:
        for f in info["files"]:
            zi = zipfile.ZipInfo("%s/%s" % (name, f), (2026, 1, 1, 0, 0, 0))
            zi.external_attr = 0o644 << 16
            zi.compress_type = zipfile.ZIP_DEFLATED
            z.writestr(zi, open(os.path.join(folder, f), "rb").read())
    sha = hashlib.sha256(open(path, "rb").read()).hexdigest()
    report = {"by": "", "date": "", "version": version, "firmware": "3.11.0.12", "device": "", "controller": info["device"],
              "covered": ["install", "normal-use", "uninstall"]}
    entry = {"id": re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-"), "title": "", "summary": "", "author": "", "license": "", "repo": "", "release": "",
             "version": version, "works_with": [info["device"]],
             "download": {"url": "https://github.com/OWNER/REPO/releases/download/v%s/%s-%s.zip" % (version, name, version), "sha256": sha},
             "install": {"type": "controller", "folder": name, "script": info["script"], "min_os": "3.11"},
             "tested": [report],
             "content": {"source_complete": True, "no_manufacturer_branding": True}}
    if kind == "script":   # a Lua-only device script that is not a MIDI controller mapping: no controller to name
        del entry["works_with"]
        del report["controller"]
        entry["kind"] = "script"
    return [], (path, sha, entry)


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("folder")
    ap.add_argument("--version", required=True)
    ap.add_argument("--out", default="dist")
    ap.add_argument("--folder-name", help="the folder inside the zip (default: the folder's own name)")
    ap.add_argument("--kind", choices=("controller", "script"), default="controller",
                    help="controller (default): maps a MIDI controller; script: a Lua-only device script that is not a controller mapping (no works_with)")
    a = ap.parse_args()
    name = a.folder_name or os.path.basename(os.path.abspath(a.folder))
    errs, res = build(a.folder, name, a.version, a.out, kind=a.kind)
    if errs:
        print("\n".join("  - " + e for e in errs), file=sys.stderr)
        sys.exit(1)
    path, sha, entry = res
    print("wrote %s\nsha256 %s\n\nentry for catalog/controllers.json (fill in the empty fields, then run tools/controllers_check.py):\n%s" % (path, sha, json.dumps(entry, indent=2)))
