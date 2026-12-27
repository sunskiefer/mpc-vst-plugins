#!/usr/bin/env python3
"""Validate catalog/controllers.json: MIDI controller scripts for the standalone MPCs and Force (MPC OS 3.11+: a `.ini` file and the `.lua` script
it names), shown on the catalog page's Controllers tab and installed by the Plugin Manager into `Devices/` inside `MPC Documents` (`Force Documents`
on a Force) on the internal drive, where MPC scans for them at start and when scripts are reloaded. Not plugins and not part of `catalog.json`.
Pinned by hand like the Apps shelf: a release zip with its sha256, so a new release is a PR. A script runs in MPC's sandboxed Lua (base, string,
table, math only: no files, no network, no programs), so there are no risk flags (one that loads a native library belongs in catalog/devices/); what a person has to know is that MPC skips a script that has no
valid checksum unless the UNVERIFIED CONTROLLER SCRIPTS enhancement is on, which the card and the Manager say.
{"schema": 1, "controllers": [...]}, each entry: id, title, summary, author, license, repo, release (https), version, `works_with` (the controllers it
is for, as named in its .ini `device` line), `download` {url (https), sha256}, `install` {"type": "controller", "folder": the one folder in the zip,
"min_os": "3.11", "script": the .lua base name (MPC refuses a second script of the same base name)}, `tested` (a report from a real device that covers
install, normal-use and uninstall, for this version, with the MPC OS and the model and the hardware used), `content` (source_complete and
no_manufacturer_branding true) and optionally `screenshot`, `docs`, `models`.

`kind` is optional: "controller" (default) is a script that gives MPC a MIDI controller (pads, faders, lights), as above; "script" is a
Lua-only device script that is not a MIDI controller mapping (a workflow or utility script that works inside a project, e.g. a command
run from MPC's own buttons or on a track change). A "script" entry needs no `works_with` and its `tested` report needs no `controller`;
everything else (zip layout, `install` block, one script name, device report, content claims) is the same. Usage: controllers_check.py
[controllers.json]. Returns (errors, entries)."""
import argparse
import os
import re
import sys

ID_RE = re.compile(r"^[a-z0-9]+(-[a-z0-9]+)*$")
SHA256 = re.compile(r"^[0-9a-f]{64}$")
DATE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
REPO = re.compile(r"^[\w.-]+/[\w.-]+$")
MIN_OS = re.compile(r"^\d+\.\d+(\.\d+)*$")
FOLDER = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_+-]*$")   # the folder and the script name go into paths and shell words: plain characters only
KINDS = ("controller", "script")   # "controller": maps a MIDI controller; "script": a Lua-only device script that is not a controller mapping
REQUIRED = ("id", "title", "summary", "author", "license", "repo", "release", "version")
COVERED = ("install", "normal-use", "uninstall")
MODELS = ("MPC Live", "MPC Live II", "MPC Live III", "MPC One", "MPC One+", "MPC One G2", "MPC X", "MPC X SE", "MPC Key 37", "MPC Key 61",
          "MPC Key G2", "MPC XL", "Force")


def check(doc):
    errors, entries = [], doc.get("controllers") if isinstance(doc, dict) else None
    if not isinstance(doc, dict) or doc.get("schema") != 1 or not isinstance(entries, list):
        return ["controllers.json must be an object with schema 1 and a 'controllers' list"], []
    seen, scripts, folders = set(), {}, {}
    for i, s in enumerate(entries):
        w = "controllers[%d]" % i
        err = lambda m, w=w: errors.append("%s: %s" % (w, m))
        if not isinstance(s, dict):
            err("must be an object"); continue
        for k in REQUIRED:
            if not s.get(k):
                err("missing '%s'" % k)
        if s.get("id") and not ID_RE.match(s["id"]):
            err("id must be lowercase words joined by hyphens")
        if s.get("id") in seen:
            err("duplicate id %r" % s["id"])
        seen.add(s.get("id"))
        kind = s.get("kind", "controller")
        if kind not in KINDS:
            err("kind must be one of %s (default controller)" % ", ".join(KINDS))
        ww = s.get("works_with")
        if kind == "controller":
            if ww is None:
                err("missing 'works_with': the controllers it is for, as named in its .ini device line (a script that is not a MIDI controller mapping sets \"kind\": \"script\")")
            elif not isinstance(ww, list) or not ww or not all(isinstance(x, str) and x.strip() for x in ww):
                err("works_with must list the controllers it is for, as named in its .ini device line")
        elif ww is not None and (not isinstance(ww, list) or not ww or not all(isinstance(x, str) and x.strip() for x in ww)):
            err("works_with, when given, must list controllers or devices as named in the .ini device line")
        if s.get("repo") and not REPO.match(s["repo"]):
            err("repo must be owner/name")
        for k in ("release", "screenshot", "docs"):
            if s.get(k) and not str(s[k]).startswith("https://"):
                err("%s must be an https URL" % k)
        models = s.get("models")
        if models is not None and (not isinstance(models, list) or not models or not set(models) <= set(MODELS)):
            err("models, when given, must list the standalone models it was made for, from: %s" % ", ".join(MODELS))
        dl = s.get("download") or {}
        if not str(dl.get("url", "")).startswith("https://") or not SHA256.match(str(dl.get("sha256", ""))):
            err("download needs an https url and a sha256 (64 lowercase hex characters)")
        inst = s.get("install")
        if not isinstance(inst, dict) or inst.get("type") != "controller" or not FOLDER.match(str(inst.get("folder", ""))) \
                or not FOLDER.match(str(inst.get("script", ""))) or not MIN_OS.match(str(inst.get("min_os", ""))):
            err("install must be {\"type\": \"controller\", \"folder\": the one folder in the zip, \"script\": the .lua file's name without .lua, \"min_os\": \"3.11\"}")
        else:
            if inst["script"] in scripts:
                err("script %r is also in %s: MPC loads only one script of a name" % (inst["script"], scripts[inst["script"]]))
            scripts.setdefault(inst["script"], s.get("id"))
            if inst["folder"] in folders:
                err("folder %r is also in %s" % (inst["folder"], folders[inst["folder"]]))
            folders.setdefault(inst["folder"], s.get("id"))
        reports = s.get("tested") or []
        if not reports:
            err("tested needs at least one device report from a real device")
        current = False
        for j, t in enumerate(reports):
            tw = "tested[%d]" % j
            if not t.get("by") or not DATE.match(str(t.get("date", ""))) or not t.get("version"):
                err("%s: needs by, date (YYYY-MM-DD) and the version tested" % tw)
            if not MIN_OS.match(str(t.get("firmware", ""))):
                err("%s: firmware must be the MPC OS version it was tested on (3.11.0.12)" % tw)
            if t.get("device") not in MODELS:
                err("%s: device must be the MPC model, one of: %s" % (tw, ", ".join(MODELS)))
            if kind != "script" and not t.get("controller"):
                err("%s: controller must name the hardware it was tested with (kind \"script\" entries need no controller)" % tw)
            missing = [c for c in COVERED if c not in (t.get("covered") or [])]
            if missing:
                err("%s: covered is missing %s" % (tw, ", ".join(missing)))
            current = current or (t.get("version") == s.get("version") and not missing)
        if reports and not current:
            err("no complete device report for version %r (the one listed)" % s.get("version"))
        c = s.get("content") or {}
        for k, m in (("source_complete", "the .lua source is the script that ships (no minified or generated script without its source)"),
                     ("no_manufacturer_branding", "no manufacturer logos or artwork (CATALOG.md principle 6); naming the controller it works with is fine")):
            if c.get(k) is not True:
                err("content.%s must be true: %s" % (k, m))
        if "checksum" in (s.get("install") or {}):
            err("a checksum is for Akai's official scripts only: omit it")
    return errors, entries


if __name__ == "__main__":
    import json
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("path", nargs="?", default="catalog/controllers.json")
    a = ap.parse_args()
    errs, entries = check(json.load(open(a.path, encoding="utf-8")))
    print("\n".join(errs) or "OK (%d controllers)" % len(entries))
    sys.exit(1 if errs else 0)
