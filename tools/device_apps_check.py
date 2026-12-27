#!/usr/bin/env python3
"""Validate catalog/device_apps.json: alternative OSes (standalone apps that run on the stock system and take the stock MPC app's place at boot;
they do not replace the firmware) for the MPC Sample
(`device` "mpc-sample") or the standalone MPCs and Force (`device` "mpc", with the `models` it runs on), shown on the catalog page's
Apps tab, which follows the device switch (MPC Sample OS / Apps). Not plugins and never installed by the catalog: each card
links to a pinned release zip. The rules are the entry requirements agreed in issue #958 (docs/CATALOG.md, "Alternative OS entries"):
a device report covering first boot, normal use, returning to stock and uninstall; pinned stock firmware; no root filesystem
writes; a documented way to skip it at boot; stock user data left alone (an entry may change named MPC settings, listed in user_data.mpc_settings
and reviewed by a maintainer in mpc_settings_reviewed, issue #2046); a pinned release; cleared content and full source;
bundled catalog plugins pinned; and risky behaviour (root, kernel modules, USB gadget changes, network services) declared and
reviewed by a maintainer. A second kind, `"kind": "tool"`, is a launcher app that runs beside the stock app instead of taking its place (the Plugin
Manager itself): no stock firmware pin, boot skip or footprint (it replaces nothing), but a device report that covers its first run, normal use
and uninstall, a pinned release, an `install` block ({"type": "launcher", "folder", "min_os"}: the zip holds that one folder, which the Plugin
Manager copies into Launchers/ after checking the sha256; nothing else installs from this list), an `uninstall` line, everything it writes
outside its folder listed, and the same content and reviewed-flags rules. Usage: device_apps_check.py [device_apps.json] [--plugins catalog/plugins]. Returns (errors, systems) from check()."""
import argparse
import os
import re
import sys

ID_RE = re.compile(r"^[a-z0-9]+(-[a-z0-9]+)*$")
SHA256 = re.compile(r"^[0-9a-f]{64}$")
HASH = re.compile(r"^([0-9a-f]{32}|[0-9a-f]{64})$")   # md5 (like patches.json mpc_md5) or sha256 of the stock binary
DATE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
REPO = re.compile(r"^[\w.-]+/[\w.-]+$")
LOGIN = re.compile(r"^[A-Za-z0-9](-?[A-Za-z0-9])*$")
SETTING = re.compile(r"^[A-Za-z][A-Za-z0-9_-]*(\.[A-Za-z0-9_-]+)*$")   # a value's name in MPC.settings (<VALUE name="...">), e.g. TUI.Screensaver.Timeout
REQUIRED = ("id", "title", "summary", "author", "license", "repo", "release", "version", "boot_skip")
REQUIRED_TOOL = ("id", "title", "summary", "author", "license", "repo", "release", "version", "uninstall")   # a tool replaces nothing: no boot_skip
COVERED_TOOL = ("first-run", "normal-use", "uninstall")
KINDS = ("os", "tool")
MIN_OS = re.compile(r"^\d+\.\d+(\.\d+)*$")
COVERED = ("first-boot", "normal-use", "return-to-stock", "uninstall")   # what a device report must have covered
FLAGS = ("root", "kernel_modules", "usb_gadget")
DEVICES = ("mpc-sample", "mpc")
MODELS = ("MPC Live", "MPC Live II", "MPC Live III", "MPC One", "MPC One+", "MPC One G2", "MPC X", "MPC X SE", "MPC Key 37", "MPC Key 61",
          "MPC Key G2", "MPC XL", "Force")   # "mpc" entries: the standalone models (as the site's report form names them)


def flagged(s):
    """The risky things this system declares: a maintainer must review each (`flags_reviewed`) and the card shows them."""
    f = s.get("flags") or {}
    return [k for k in FLAGS if f.get(k)] + (["network"] if f.get("network") else [])


def mpc_settings(s):
    """The MPC.settings values an entry says it changes (user_data.mpc_settings, each {name, purpose}), as a list of names, or None when the
    list is missing, empty or malformed. A maintainer reviews exactly these (`mpc_settings_reviewed`) and the card shows them."""
    m = (s.get("user_data") or {}).get("mpc_settings")
    if not isinstance(m, list) or not m:
        return None
    names = []
    for x in m:
        if not isinstance(x, dict) or set(x) - {"name", "purpose"} or not SETTING.match(str(x.get("name", ""))) \
                or not isinstance(x.get("purpose"), str) or not x["purpose"].strip() or x["name"] in names:
            return None
        names.append(x["name"])
    return names


def check(doc, plugins_dir=None):
    errors, systems = [], doc.get("systems") if isinstance(doc, dict) else None
    if not isinstance(doc, dict) or doc.get("schema") != 1 or not isinstance(systems, list):
        return ["device_apps.json must be an object with schema 1 and a 'systems' list"], []
    seen = set()
    for i, s in enumerate(systems):
        w = "systems[%d]" % i
        err = lambda m, w=w: errors.append("%s: %s" % (w, m))
        if not isinstance(s, dict):
            err("must be an object"); continue
        kind = s.get("kind", "os")
        tool = kind == "tool"
        if kind not in KINDS:
            err("kind must be one of %s" % ", ".join(KINDS))
        for k in (REQUIRED_TOOL if tool else REQUIRED):
            if not s.get(k):
                err("missing '%s'" % k)
        if s.get("id") and not ID_RE.match(s["id"]):
            err("id must be lowercase words joined by hyphens")
        if s.get("id") in seen:
            err("duplicate id %r" % s["id"])
        seen.add(s.get("id"))
        if s.get("device") not in DEVICES:
            err("device must be one of %s" % ", ".join(DEVICES))
        models = s.get("models") or []
        if s.get("device") == "mpc" and (not models or not set(models) <= set(MODELS)):
            err("models must list the standalone models it runs on, from: %s" % ", ".join(MODELS))
        if s.get("device") == "mpc-sample" and models:
            err("models is only for device \"mpc\"")
        if s.get("repo") and not REPO.match(s["repo"]):
            err("repo must be owner/name")
        for k in ("release", "screenshot", "docs"):
            if s.get(k) and not str(s[k]).startswith("https://"):
                err("%s must be an https URL" % k)
        # pinned release
        dl = s.get("download") or {}
        if not str(dl.get("url", "")).startswith("https://") or not SHA256.match(str(dl.get("sha256", ""))):
            err("download needs an https url and a sha256 (64 lowercase hex characters)")
        # what the Plugin Manager may install (a tool only); an alternative OS is listed, never installed
        inst = s.get("install")
        if tool:
            if not isinstance(inst, dict) or inst.get("type") != "launcher" or not ID_RE.match(str(inst.get("folder", ""))) or not MIN_OS.match(str(inst.get("min_os", ""))):
                err("install must be {\"type\": \"launcher\", \"folder\": the one folder in the zip, \"min_os\": \"3.11\"}")
            elif not isinstance(inst.get("conflicts", []), list) or not all(isinstance(c, str) and ID_RE.match(c) for c in inst.get("conflicts", [])):
                err("install.conflicts must be a list of add-in ids that have to be removed first")
            if s.get("stock_firmware") or s.get("boot_skip") or s.get("footprint"):
                err("stock_firmware, boot_skip and footprint are for an alternative OS, not a tool")
        elif inst is not None:
            err("install is only for kind \"tool\": an alternative OS is listed, never installed")
        # pinned stock firmware
        fw = s.get("stock_firmware") or []
        if not fw and not tool:
            err("stock_firmware must list the stock versions it starts on, each with the stock binary's hash it checks")
        for j, f in enumerate(fw):
            if not f.get("version") or not HASH.match(str(f.get("binary_hash", ""))):
                err("stock_firmware[%d]: needs a version and binary_hash (md5 or sha256, lowercase hex)" % j)
        versions = {f.get("version") for f in fw}
        # device report
        reports = s.get("tested") or []
        if not reports:
            err("tested needs at least one device report from a real device")
        current = False
        for j, t in enumerate(reports):
            tw = "tested[%d]" % j
            if not t.get("by") or not DATE.match(str(t.get("date", ""))) or not t.get("version"):
                err("%s: needs by, date (YYYY-MM-DD) and the version tested" % tw)
            if tool and not t.get("firmware"):
                err("%s: firmware must say the MPC OS version it was tested on" % tw)
            elif not tool and t.get("firmware") not in versions:
                err("%s: firmware must be one of stock_firmware's versions" % tw)
            if s.get("device") == "mpc" and t.get("device") not in models:
                err("%s: device must be one of the entry's models" % tw)
            missing = [c for c in (COVERED_TOOL if tool else COVERED) if c not in (t.get("covered") or [])]
            if missing:
                err("%s: covered is missing %s" % (tw, ", ".join(missing)))
            current = current or (t.get("version") == s.get("version") and not missing)
        if reports and not current:
            err("no complete device report for version %r (the one listed)" % s.get("version"))
        # leaves the system alone (an alternative OS; a tool replaces nothing and lists what it writes under user_data instead)
        fp = s.get("footprint") or {}
        if not tool:
            if fp.get("rootfs_writes") is not False:
                err("footprint.rootfs_writes must be false: it runs from the card and RAM and writes nothing to the root filesystem")
            if fp.get("without_media") != "stock":
                err("footprint.without_media must be \"stock\": booting without its card or drive gives the stock device")
            if not fp.get("uninstall"):
                err("footprint.uninstall must say how to remove it (deleting one folder)")
        # user data: the stock app's projects and samples are never touched; its settings only as listed in mpc_settings and reviewed
        ud = s.get("user_data") or {}
        if not isinstance(ud.get("writes_outside", []), list):
            err("user_data.writes_outside must be a list of paths outside its own folder")
        changes = ud.get("changes_stock_data")
        mset = ud.get("mpc_settings")
        mrev = s.get("mpc_settings_reviewed")
        if changes is False:
            if mset:
                err("user_data.mpc_settings is only for changes_stock_data true")
            if mrev is not None:
                err("mpc_settings_reviewed is only for an entry that lists user_data.mpc_settings")
        elif changes is True:
            names = mpc_settings(s)
            if names is None:
                err("user_data.changes_stock_data is true, so user_data.mpc_settings must list each MPC setting it changes as {name, purpose} (name as in MPC.settings, "
                    "e.g. TUI.Screensaver.Timeout), each name once")
            elif not isinstance(mrev, dict) or not LOGIN.match(str(mrev.get("by", ""))) or not DATE.match(str(mrev.get("date", ""))) \
                    or not isinstance(mrev.get("settings"), list) or sorted(mrev["settings"]) != sorted(names):
                err("mpc_settings_reviewed needs a maintainer's login (by), the date and exactly the settings reviewed: %s" % ", ".join(names))
        else:
            err("user_data.changes_stock_data must be false (it leaves the stock app's projects, samples and settings alone), or true with "
                "the MPC settings it changes listed in user_data.mpc_settings and reviewed by a maintainer")
        # licence and source
        c = s.get("content") or {}
        for k, m in (("source_complete", "source for everything it runs, kernel modules included"),
                     ("third_party_cleared", "no third-party banks, samples, ROMs or firmware without permission"),
                     ("no_manufacturer_branding", "no manufacturer branding (CATALOG.md principle 6)")):
            if c.get(k) is not True:
                err("content.%s must be true: %s" % (k, m))
        # bundled plugins
        for j, b in enumerate(s.get("bundled_plugins") or []):
            if not b.get("id") or not b.get("version") or not SHA256.match(str(b.get("sha256", ""))):
                err("bundled_plugins[%d]: needs the catalog id, version and the upstream release zip's sha256" % j)
            elif plugins_dir and not os.path.isfile(os.path.join(plugins_dir, b["id"] + ".json")):
                err("bundled_plugins[%d]: %r is not a catalog plugin" % (j, b["id"]))
        # flags
        f = s.get("flags")
        if not isinstance(f, dict) or any(not isinstance(f.get(k), bool) for k in FLAGS) or not isinstance(f.get("network"), list):
            err("flags must say root, kernel_modules and usb_gadget (true/false) and list network services ([] for none)")
            f = {}
        for j, n in enumerate(f.get("network") or []):
            if not isinstance(n.get("port"), int) or not isinstance(n.get("auth"), bool) or not n.get("purpose"):
                err("flags.network[%d]: needs port (number), auth (true/false) and purpose" % j)
        need = flagged(s)
        rev = s.get("flags_reviewed") or {}
        if need and (not LOGIN.match(str(rev.get("by", ""))) or not DATE.match(str(rev.get("date", ""))) or set(rev.get("flags") or []) != set(need)):
            err("flags_reviewed needs a maintainer's login (by), the date and exactly the flags reviewed: %s" % ", ".join(need))
    return errors, systems


if __name__ == "__main__":
    import json
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("path", nargs="?", default="catalog/device_apps.json")
    ap.add_argument("--plugins", default="catalog/plugins", help="registry folder, to check bundled_plugins ids")
    a = ap.parse_args()
    errs, systems = check(json.load(open(a.path, encoding="utf-8")), a.plugins if os.path.isdir(a.plugins) else None)
    print("\n".join(errs) or "OK (%d systems)" % len(systems))
    sys.exit(1 if errs else 0)
