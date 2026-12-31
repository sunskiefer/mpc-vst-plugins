#!/usr/bin/env python3
"""Build catalog.json from the registry (catalog/plugins/*.json) and the plugins' GitHub releases or tags.

  tools/catalog_build.py [--registry catalog/plugins] [--out catalog/dist] [--cache catalog/.cache]
                         [--yanked catalog/yanked.json] [--added catalog/added.json] [--keep 10] [--check-registry]

For every registry entry with distribution "release" (the default): list the repo's releases, download the asset
matching asset_pattern, validate it with tools/catalog_check.py (--catalog, id and repo must match the entry), and record
it. A release that fails is left out and reported in <out>/problems.json (the previous good versions stay listed).
Addins whose newest versions define the same functions, where one shows no sign of passing calls on, are listed in <out>/overlaps.json
and on each addin as shares_hooks; risky calls in <out>/flags.json.
Downloads are cached by asset id.

An entry with distribution "build-yourself" (a plugin that must never publish a built zip, because the build embeds
the user's own firmware) has no download: versions are the repo's vX.Y.Z git tags, and each tag must contain the
declared build script. A GitHub release that carries a *-mpc-armv7.zip asset is reported loudly (it would break the
licence position). No zip is fetched or validated.

Collections (catalog/collections/<id>.json): several entries from one repo (or, with "repos", one author's several repos: a suite)
shown as one card on the site. A member entry sets
"collection": "<id>"; it keeps its own release, versions, checks and tier. More than MAX_UNCOLLECTED entries from one repo by one
author without a collection is a registry error. catalog.json gets a collections[] list (members, kind counts, best tier, total downloads).

GITHUB_TOKEN (optional) raises the API rate limit. GitHub reads retry a server error (5xx, 429) or a timeout a few times. A plugin
whose tested.json still can't be read keeps the test results of --previous (the published catalog.json, a path or URL), and its
problem is marked "transient", so catalog_issues.py opens no issue for it. --check-registry only validates the registry files, and that no stray *.json sits beside them in catalog/ (for PRs).
Closed-source entries (catalog/closed/<id>.json, docs/CLOSED_SOURCE.md) are free plugins whose source is private. They take only
an Akai SDK zip, which is converted with our own installer, and go to <out>/catalog-closed.json, never to catalog.json: clients
that read only catalog.json have no badge or warning to show. Several closed entries may share one release repo, each picking its
own SDK zip with asset_pattern ("vocoder-fx-*-mpc-sdk.zip").
Devices addins (catalog/devices/<id>.json, docs/ADDINS.md: controller scripts with the programs they start) go to <out>/catalog-devices.json,
never to catalog.json: clients that read only catalog.json would install them as an LD_PRELOAD addin.

Standard library only. See docs/CATALOG.md and docs/CATALOG_SPEC.md.
"""
import argparse
import datetime
import fnmatch
import difflib
import glob
import hashlib
import json
import os
import re
import sys
import time
import urllib.error
import urllib.parse
import zipfile
import urllib.request

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import catalog_check  # noqa: E402
import sdk_release  # noqa: E402
import deps  # noqa: E402
import catalog_listings  # noqa: E402
import package_controller  # noqa: E402

ID = re.compile(r"[a-z0-9]+(-[a-z0-9]+)*")
REPO = re.compile(r"[\w.-]+/[\w.-]+")
KINDS = ("instrument", "effect")   # what a plugin (or a build-yourself component) is
ENTRY_KINDS = KINDS + ("addin",)    # an addin: a library MPC preloads (tools/release_addin.py, docs/ADDINS.md)
DISTRIBUTIONS = ("release", "build-yourself")
# devices an entry can be limited to ("devices": [...]): only those get it offered. The MPC Sample (AC50) runs MPC OS on aarch64,
# so it takes the Gen2 zip, but it is not a Gen2 MPC: addins written for its screen do nothing on a Live III (docs/CATALOG.md).
DEVICES = {"mpc-sample": "MPC Sample"}
# the fixed styles per kind (catalog/styles.json; "midi" is an instrument with role "midi"), 2026-11-23
STYLES_FILE = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "catalog", "styles.json")
STYLES = {k: [s["id"] for s in v] for k, v in json.load(open(STYLES_FILE, encoding="utf-8"))["styles"].items()} if os.path.isfile(STYLES_FILE) else {}
# the tag vocabulary (catalog/tags.json, 2026-12-07): every tag must be in one of its groups; aliases and retired tags are refused
TAGS_FILE = os.path.join(os.path.dirname(STYLES_FILE), "tags.json")
TAG_DOC = json.load(open(TAGS_FILE, encoding="utf-8")) if os.path.isfile(TAGS_FILE) else {}
TAG_VOCAB = {t for g in TAG_DOC.get("groups", []) for t in g["tags"]}
TAG_ALIASES = TAG_DOC.get("aliases", {})
TAG_RETIRED = set(TAG_DOC.get("retired", []))
BUILD_YOURSELF_FIELDS = ("requires_user_files", "build", "components")
TAG_VERSION = re.compile(r"v?(\d+)\.(\d+)\.(\d+)")
ZIP_PATTERN = "*-mpc-armv7.zip"
SDK_PATTERN = "*-mpc-sdk.zip"   # an Akai SDK-format zip (tools/sdk_zip.py)
# "min_os": the author supports only this MPC OS and later (2026-11-13). "3.10.1": not offered on 3.9.1 and earlier, where the plugin
# would install through the old Synths registration (the Plugin Manager hides it there; the site says "MPC OS 3.10.1 and later").
MIN_OS = ("3.10.1",)
# An entry limited to the MPC Sample alone ("devices": ["mpc-sample"]) uses min_os for the Sample's own firmware numbering instead
# ("MPC Sample 1.3.0": not MPC OS 3.x): the author supports only that firmware line and later (2026-12-03). Clients that know the
# Sample's version hide it on older firmware; the site says "MPC Sample firmware 1.4 and later".
MIN_OS_SAMPLE = ("1.3", "1.4")
# SPDX ids accepted as open source; anything else needs a human decision (edit this list in the PR that adds it).
MAX_SUMMARY = 350   # characters; longer detail belongs in the repo README (docs/CATALOG.md)
MAX_TAGS = 8
MIN_TAGS = 2   # a registry entry needs at least this many, so the tag chips find it (docs/CATALOG.md, "Tag vocabulary")
MAX_UNCOLLECTED = 5   # entries one repo may list per author without a collection (docs/CATALOG.md, "Collections")
COLLECTION_FIELDS = ("id", "title", "author", "repo", "summary")
CATALOG_FILES = {"added.json", "apps.json", "confirmed.json", "downloads.json", "patches.json", "device_apps.json", "controllers.json", "styles.json", "tags.json", "yanked.json"}   # the only JSON directly in catalog/; plugin entries live in plugins/
OPEN_LICENSES = {"MIT", "BSD-2-Clause", "BSD-3-Clause", "ISC", "Apache-2.0", "GPL-2.0-only", "GPL-2.0-or-later",
                 "GPL-3.0-only", "GPL-3.0-or-later", "LGPL-2.1-only", "LGPL-2.1-or-later", "LGPL-3.0-only",
                 "LGPL-3.0-or-later", "AGPL-3.0-only", "AGPL-3.0-or-later", "MPL-2.0", "Unlicense", "CC0-1.0", "Zlib"}


def is_open_license(lic):
    """An SPDX ID on OPEN_LICENSES, or several joined by AND/OR (a zip that bundles a program under another open licence,
    e.g. "MIT AND Apache-2.0"): open when every ID in it is."""
    ids = lic.replace("(", " ").replace(")", " ").split()
    return bool(ids) and len(ids) % 2 == 1 and all(t in OPEN_LICENSES for t in ids[::2]) \
        and all(t in ("AND", "OR") for t in ids[1::2])


def tag_problems(e, min_tags=0):
    """Problems with an entry's (or a listing's) tags against the vocabulary in catalog/tags.json."""
    tags = e.get("tags", [])
    if not (isinstance(tags, list) and all(isinstance(t, str) and ID.fullmatch(t) for t in tags)):
        return ["tags must be a list of lowercase slugs"]
    p = []
    if len(tags) > MAX_TAGS:
        p.append("%d tags, the limit is %d: keep the ones people would filter by" % (len(tags), MAX_TAGS))
    elif tags and len(tags) < min_tags:
        p.append("%d tag, give at least %d from catalog/tags.json so the tag filters find it" % (len(tags), min_tags))
    if len(set(tags)) != len(tags):
        p.append("tags repeat: %s" % ", ".join(sorted({t for t in tags if tags.count(t) > 1})))
    if not TAG_VOCAB:
        return p
    own = {e.get("kind"): "its kind", e.get("style"): "its style", "midi" if e.get("role") == "midi" else None: "its MIDI role"}
    for t in tags:
        if t in own and t:
            p.append("tag %r repeats %s, which the filters already use: drop it" % (t, own[t]))
        elif t in TAG_ALIASES:
            p.append("tag %r is spelled %r in catalog/tags.json: use that" % (t, TAG_ALIASES[t]))
        elif t in TAG_RETIRED:
            p.append("tag %r repeats what the catalog works out itself (kind, device generation, collection): drop it" % t)
        elif t not in TAG_VOCAB:
            near = difflib.get_close_matches(t, sorted(TAG_VOCAB | set(TAG_ALIASES)), n=3, cutoff=0.75)
            near = [TAG_ALIASES.get(x, x) for x in near]
            p.append("tag %r is not in catalog/tags.json: %s" % (t, ("use %s, or add it to the group it belongs in there, in this PR"
                     % " or ".join(repr(x) for x in dict.fromkeys(near))) if near else "add it to the group it belongs in there, in this PR"))
    return p


CLOSED_MIN_OS = "3.10.1"
# Fields a closed entry may not carry: nothing else in the catalog is wired to it (depends, conflicts, collection), and the lighter
# review has no source or risky-call review to record. Its asset_pattern, when it has one, names its SDK zip (sdk_pattern()).
CLOSED_NOT = ("source_available", "flags_reviewed", "depends", "conflicts", "collection", "devices") + BUILD_YOURSELF_FIELDS
CLOSED_LICENSE = re.compile(r"LicenseRef-[A-Za-z0-9.-]+")


# An entry of catalog/devices/: an addin of layout "devices". "folder" and "scripts" are here as well as in the zip, so that a clash with
# another entry or with catalog/controllers.json shows without a download; a release that has others is refused. "builds" says which
# builds are listed: a Gen2 zip on a release is left out until a maintainer has seen a report from a Gen2 device and adds aarch64.
DEVICES_NOT = ("source", "depends", "conflicts", "collection", "devices", "role") + BUILD_YOURSELF_FIELDS
DEVICES_BUILDS = (["armv7"], ["armv7", "aarch64"])


def check_devices_entry(e, fname=None):
    """Problems with one devices addin entry (catalog/devices/<id>.json): the rules of check_entry, and these."""
    p = check_entry(e, fname, devices_layout=True)
    if e.get("layout") != "devices" or e.get("kind") != "addin":
        p.append("an entry in catalog/devices/ needs \"kind\": \"addin\" and \"layout\": \"devices\"")
    if "min_os" not in e:
        p.append("a devices addin needs \"min_os\": \"%s\"" % catalog_check.DEVICES_MIN_OS[0])
    if e.get("distribution", "release") != "release":
        p.append("a devices addin is a release, not %s" % e["distribution"])
    p += ["%s does not apply to a devices addin" % k for k in DEVICES_NOT if k in e]
    plain = lambda v: isinstance(v, str) and bool(package_controller.PLAIN.fullmatch(v))
    if not plain(e.get("folder")):
        p.append("folder must be the folder it installs in Devices (letters, digits, - _ +)")
    s = e.get("scripts")
    if not isinstance(s, list) or not s or not all(plain(x) for x in s) or len({x.lower() for x in s}) != len(s):
        p.append("scripts must list the names of its .lua files, without .lua")
    if not str(e.get("asset_pattern", "-mpc-armv7.zip")).endswith("-mpc-armv7.zip"):
        p.append("asset_pattern names the armv7 zip, so it ends in -mpc-armv7.zip; the aarch64 zip beside it is found by the same name")
    if "builds" in e and e["builds"] not in DEVICES_BUILDS:
        p.append("builds must be [\"armv7\"] (the default) or [\"armv7\", \"aarch64\"]")
    if "controller" in e and not isinstance(e["controller"], bool):
        p.append("controller must be true (the default) or false (not a controller mapping)")
    return p


def check_closed_entry(e, fname=None):
    """Problems with one closed-source entry (catalog/closed/<id>.json): the rules of check_entry, with no SPDX or source rule and
    these instead (docs/CLOSED_SOURCE.md)."""
    return check_entry(e, fname, closed=True)


def check_entry(e, fname=None, closed=False, devices_layout=False):
    """Problems with one registry entry (a list of strings)."""
    p = []
    for k in ("id", "name", "author", "repo", "kind", "license", "summary"):
        if not isinstance(e.get(k), str) or not e[k].strip():
            p.append("missing " + k)
    if p:
        return p
    if not ID.fullmatch(e["id"]):
        p.append("bad id %r" % e["id"])
    if len(e["summary"]) > MAX_SUMMARY:
        p.append("summary is %d characters, the limit is %d: keep the card short and put the detail in the repo README"
                 % (len(e["summary"]), MAX_SUMMARY))
    if fname and os.path.splitext(os.path.basename(fname))[0] != e["id"]:
        p.append("file name must be <id>.json")
    prev = e.get("previous_repos", [])
    if not isinstance(prev, list) or any(not isinstance(r, str) or not REPO.fullmatch(r) or r.lower() == str(e.get("repo", "")).lower() for r in prev):
        p.append("previous_repos must be a list of other owner/name repos (where this plugin's older releases are)")
    if not REPO.fullmatch(e["repo"]):
        p.append("repo must be owner/name")
    if e["kind"] not in ENTRY_KINDS:
        p.append("kind must be one of %s" % ", ".join(ENTRY_KINDS))
    if closed:
        if e.get("source") != "closed":
            p.append("an entry in catalog/closed/ needs \"source\": \"closed\"")
        if not CLOSED_LICENSE.fullmatch(e["license"]):
            p.append("a closed-source entry's license is LicenseRef-Freeware (or the developer's own LicenseRef-...), not %r" % e["license"])
        if e["kind"] not in KINDS:
            p.append("a closed-source entry is an instrument or effect only")
        if e.get("min_os") != CLOSED_MIN_OS:
            p.append("a closed-source entry needs \"min_os\": \"%s\"" % CLOSED_MIN_OS)
        if e.get("distribution", "release") != "release":
            p.append("a closed-source entry is a release, not %s" % e["distribution"])
        p += ["%s does not apply to a closed-source entry" % k for k in CLOSED_NOT if k in e]
        if "asset_pattern" in e and not (isinstance(e["asset_pattern"], str) and e["asset_pattern"].endswith("-mpc-sdk.zip")
                                         and "/" not in e["asset_pattern"]):
            p.append("a closed-source entry's asset_pattern names its Akai SDK zip, so it ends in -mpc-sdk.zip "
                     "(\"vocoder-fx-*-mpc-sdk.zip\"), not %r" % e["asset_pattern"])
        if p:
            return p
    elif "source" in e:
        p.append("\"source\" is only for catalog/closed/: a closed-source plugin's entry goes there, not in catalog/plugins/")
    elif "controller" in e and not devices_layout:
        p.append("\"controller\" is only for catalog/devices/")
    elif "layout" in e and not devices_layout:
        p.append("\"layout\" is only for catalog/devices/: a devices addin's entry goes there, not in catalog/plugins/")
    elif not is_open_license(e["license"]) and e.get("source_available") is not True:
        p.append("license %r is not on the open-source list: set \"source_available\": true if the source is public "
                 "but the license limits use (shown as a badge), see docs/CATALOG.md" % e["license"])
    if "source_available" in e and not isinstance(e["source_available"], bool):
        p.append("source_available must be true or false")
    if "style" in e and not (isinstance(e["style"], str) and ID.fullmatch(e["style"])):
        p.append("style must be a lowercase slug, e.g. polysynth, drum-machine, reverb")
    elif "style" in e and STYLES:
        sk = "midi" if e.get("role") == "midi" else e.get("kind")
        if sk in STYLES and e["style"] not in STYLES[sk]:
            p.append("style %r is not one of the %s styles in catalog/styles.json: %s" % (e["style"], sk, ", ".join(STYLES[sk])))
    if "role" in e and not (e["role"] == "midi" and e.get("kind") == "instrument"):
        p.append("role must be \"midi\" and only on an instrument (a plugin that sends MIDI to other tracks instead of making sound)")
    if "tier" in e and e["tier"] != "experimental":
        p.append("tier can only be \"experimental\" (a cap; Verified and Listed are worked out from the releases), see docs/CATALOG.md")
    if "flags_reviewed" in e and not (isinstance(e["flags_reviewed"], list) and e["flags_reviewed"]
                                      and all(c in catalog_check.RISKY_CALLS for c in e["flags_reviewed"])):
        p.append("flags_reviewed must list risky-call categories a maintainer has reviewed: %s" % ", ".join(catalog_check.RISKY_CALLS))
    if "youtube" in e and not (isinstance(e["youtube"], str) and YOUTUBE.fullmatch(e["youtube"])):
        p.append("youtube must be an https://youtube.com/... or https://youtu.be/... link (a video or playlist; no spaces, at most 200 characters)")
    if "tip" in e and not (isinstance(e["tip"], str) and TIP.fullmatch(e["tip"])):
        p.append("tip must be an https link to ko-fi.com, buymeacoffee.com, github.com/sponsors, patreon.com, liberapay.com, paypal.me or opencollective.com (no spaces, at most 200 characters)")
    if "collection" in e and not (isinstance(e["collection"], str) and ID.fullmatch(e["collection"])):
        p.append("collection must be the id of a file in catalog/collections/ (a lowercase slug)")
    if "featured" in e and not isinstance(e["featured"], bool):
        p.append("featured must be true or false")
    if "devices" in e and not (isinstance(e["devices"], list) and e["devices"] and all(d in DEVICES for d in e["devices"])
                               and len(set(e["devices"])) == len(e["devices"])):
        p.append("devices must list the only devices it is for, from: %s (leave it out for every MPC)" % ", ".join(DEVICES))
    if "min_os" in e:
        sample_only = e.get("devices") == ["mpc-sample"]
        ok = catalog_check.DEVICES_MIN_OS if devices_layout else MIN_OS_SAMPLE if sample_only else MIN_OS
        if e["min_os"] not in ok and devices_layout:
            p.append("a devices addin's min_os must be one of %s" % ", ".join(ok))
        elif e["min_os"] not in ok:
            p.append("min_os must be one of %s%s (leave it out to support every %s the build runs on)" % (
                ", ".join(ok), " for an entry limited to the MPC Sample (its firmware, not MPC OS)" if sample_only else "",
                "firmware" if sample_only else "MPC OS"))
    if not e.get("style"):
        p.append("missing style: pick one of the %s styles in catalog/styles.json" % ("midi" if e.get("role") == "midi" else e["kind"]))
    if not e.get("tags"):
        p.append("missing tags: give %d to %d from catalog/tags.json (what it sounds like, what it is, what it is inspired by)" % (MIN_TAGS, MAX_TAGS))
    p += tag_problems(e, min_tags=MIN_TAGS)
    p += deps.check_lists(e.get("depends"), e.get("conflicts"), e["id"])
    if e.get("distribution", "release") != "release" and ("depends" in e or "conflicts" in e):
        p.append("depends and conflicts apply to release entries (the installers can't install a build-yourself plugin)")
    dist = e.get("distribution", "release")
    if dist not in DISTRIBUTIONS:
        p.append("distribution must be one of %s" % ", ".join(DISTRIBUTIONS))
    elif dist == "release":
        for k in BUILD_YOURSELF_FIELDS:
            if k in e:
                p.append("%s only applies to distribution \"build-yourself\"" % k)
    elif e["kind"] == "addin":
        p.append("an addin is distributed as a release zip (tools/release_addin.py), not build-yourself")
    else:
        p += check_build_yourself(e)
    return p


TIP = re.compile(r"https://(?:ko-fi\.com|(?:www\.)?buymeacoffee\.com|github\.com/sponsors|(?:www\.)?patreon\.com|liberapay\.com|(?:www\.)?paypal\.me|opencollective\.com)/[^\s]{2,150}")   # the optional "tip" line
YOUTUBE = re.compile(r"https://(?:(?:www\.|m\.|music\.)?youtube\.com/|youtu\.be/)[^\s]{4,170}")   # the optional "youtube" line of a registry entry
GEN2_DEVICE = re.compile(r"gen\s*2", re.I)   # a tested.json device naming Gen2, e.g. "MPC Live III (Gen2)" (docs/GEN2.md)
SAMPLE_DEVICE = re.compile(r"mpc\s*sample", re.I)   # a tested.json device naming the MPC Sample (its own badge, not Gen2)


def device_class(device):
    """What a tested.json device counts for: "sample" (the MPC Sample), "gen2" (a device naming Gen2) or "gen1" (anything else)."""
    return "sample" if SAMPLE_DEVICE.search(device) else "gen2" if GEN2_DEVICE.search(device) else "gen1"


def verified_on(versions):
    """Devices the newest stable, unyanked version has a tested.json entry for: "gen1" (a Gen1 device, the armv7 build), "gen2" (a
    device naming Gen2) and/or "sample" (the MPC Sample); the last two count only when that version has an aarch64 build."""
    live = [v for v in versions if v["channel"] == "stable" and not v["yanked"]]
    if not live:
        return []
    gens = {device_class(t.get("device", "")) for t in live[0].get("tested", [])}
    if not live[0].get("gen2"):
        gens -= {"gen2", "sample"}
    return sorted(gens)


def tier_of(entry, versions):
    """Trust tier of a plugin. experimental: the registry caps it ("tier": "experimental") or it has no stable, unyanked
    release (a beta alone, or nothing valid yet). verified: the newest stable, unyanked version has a tested.json entry
    (on either generation; verified_on says which). listed: everything else that passed the release checks."""
    live = [v for v in versions if v["channel"] == "stable" and not v["yanked"]]
    if entry.get("tier") == "experimental" or not live:
        return "experimental"
    return "verified" if verified_on(versions) else "listed"


UNANSWERED_DAYS = 60   # an open issue with no comment for this long counts as unanswered (docs/CATALOG_QUALITY.md, step 5)


def maintenance_of(raw, now):
    """The catalog's "maintenance" record from GitHub.maintenance() data, or None when it could not be read. Informational: it feeds
    the quality bar and the site's Maintenance row, never the tier (docs/CATALOG_QUALITY.md, step 5, "no time-based expiry")."""
    if not raw:
        return None
    cutoff = (now - datetime.timedelta(days=UNANSWERED_DAYS)).strftime("%Y-%m-%d")
    late = sorted(d for d in raw.get("unanswered", []) if d and d <= cutoff)
    out = {"archived": bool(raw.get("archived")), "open_issues": int(raw.get("open_issues", 0)), "unanswered": len(late)}
    if late:
        out["oldest_unanswered"] = late[0]
    return out


TEAM = ("OWNER", "MEMBER", "COLLABORATOR")   # GitHub author_association values that speak for the repo
CONFIRMED_LABELS = ("confirmed", "confirmed-bug", "bug-confirmed")   # set by the repo's own people (labels need triage access)
CLEARED_LABELS = ("user-error", "invalid", "wontfix", "not-planned", "works-for-me", "duplicate")
BROKEN_TICK = re.compile(r"^\s*[-*]\s*\[[xX]\]\s*It does not work", re.M)   # the prefilled Report an issue form's tick box
BREAKAGE_REPORTERS = 3    # route 3: this many different people ...
BREAKAGE_SILENCE_DAYS = 30   # ... on the same device class and MPC OS, with no reply from the repo's people for this long
REPORT_GEN2 = re.compile(r"gen ?2|\bg2\b|live ?(iii|3)\b|\bxl\b", re.I)


def report_class(device):
    """A free-text device from an issue: "sample", "gen2" (Gen2 models by name, or naming Gen2) or "gen1"."""
    return "sample" if SAMPLE_DEVICE.search(device) else "gen2" if REPORT_GEN2.search(device) else "gen1"


def report_fields(body):
    """{version, device, os, broken} from the prefilled Report an issue text (Plugin: <name> <version> / Device: / MPC OS:)."""
    def line(k):
        m = re.search(r"^\s*%s:[ \t]*(.*)$" % k, body, re.M | re.I)
        return m.group(1).strip() if m else ""
    v = re.search(r"(\d+\.\d+\.\d+)\s*$", line("Plugin"))
    osv = re.search(r"\d+(\.\d+)?", line("MPC OS"))
    return {"version": v.group(1) if v else "", "device": line("Device"), "os": osv.group(0) if osv else "",
            "broken": bool(BROKEN_TICK.search(body))}


def breakage_of(entry, latest, raw, confirmed, now, team_replied=None):
    """5b dry run (docs/CATALOG_QUALITY.md): would the newest stable version lose Verified? -> {version, route, issues, ...} or None.
    A user's "does not work" alone never counts. Routes: "author" (an open issue on this version labelled confirmed by the repo's
    people), "maintainer" (catalog/confirmed.json names "<id>@<version>"), "reports" (BREAKAGE_REPORTERS different people ticked
    "does not work" on this version, same device class and MPC OS, the oldest BREAKAGE_SILENCE_DAYS old, no reply from the repo's
    people). An issue labelled as user error, invalid and the like never counts. Works for me reports are not read yet."""
    if not latest:
        return None
    key = "%s@%s" % (entry["id"], latest)
    if key in confirmed:
        return {"version": latest, "route": "maintainer", "issues": [], "note": confirmed[key]}
    issues = []
    for i in (raw or {}).get("issues", []):
        f = report_fields(i["body"])
        if f["version"] == latest and not set(i["labels"]) & set(CLEARED_LABELS):
            issues.append(dict(i, **f))
    mine = [i for i in issues if set(i["labels"]) & set(CONFIRMED_LABELS)]
    if mine:
        return {"version": latest, "route": "author", "issues": sorted(i["number"] for i in mine)}
    cutoff = (now - datetime.timedelta(days=BREAKAGE_SILENCE_DAYS)).strftime("%Y-%m-%d")
    groups = {}
    for i in issues:
        if i["broken"] and not i["team"] and i["device"]:
            groups.setdefault((report_class(i["device"]), i["os"]), []).append(i)
    for (dev, osv), g in sorted(groups.items()):
        people = {i["user"] for i in g}
        if len(people) < BREAKAGE_REPORTERS or min(i["created"] for i in g) > cutoff:
            continue
        if team_replied and any(i["comments"] and team_replied(i["number"]) for i in g):
            continue
        return {"version": latest, "route": "reports", "device": dev, "os": osv, "people": len(people),
                "issues": sorted(i["number"] for i in g)}
    return None


ATTRIBUTION = {   # 2026-11-23 (docs/CATALOG.md "Risks"): the published data's licence and credit line
    "source": "OpenMPC", "url": "https://open-mpc.github.io", "license": "CC-BY-SA-4.0",
    "license_url": "https://creativecommons.org/licenses/by-sa/4.0/",
    "text": "Plugin list data from OpenMPC (https://open-mpc.github.io), licensed CC BY-SA 4.0. Reuse terms: catalog/README.md",
}


BAR = {   # id -> what the author sees. Informational: it never hides or demotes a plugin (docs/CATALOG_QUALITY.md, step 1).
    "stable-release": "publish a stable (non-beta) release",
    "screenshot": "add a screenshot of the plugin screen to the registry entry",
    "skin": "ship a native MPC skin",
    "cpu-fail": "bring the CPU use down (the bench verdict is FAIL)",
    "cpu-bench": "run the CPU bench (docs/BENCH.md) so the release records a figure",
    "tested": "add a tested.json entry for the newest release on a Gen1 device (device and MPC OS version)",
    "tested-gen2": "add a tested.json entry for the newest release's Gen2 build (a device naming Gen2, e.g. \"MPC Live III (Gen2)\")",
    "tested-sample": "add a tested.json entry for the newest release on an MPC Sample (device \"MPC Sample\")",
    "issues-unanswered": "answer the issues that have waited more than %d days with no reply" % UNANSWERED_DAYS,
    "archived": "the source repo is archived: unarchive it, or hand the plugin to a new maintainer",
}


def bar_of(entry, versions, maint=None):
    """Ids of the BAR items a plugin does not meet yet, in display order. maint: the plugin's maintenance record (maintenance_of)."""
    live = [v for v in versions if v["channel"] == "stable" and not v["yanked"]]
    m = (live[0].get("manifest") or {}) if live else {}
    out = []
    if not live:
        out.append("stable-release")
    if not entry.get("screenshot"):
        out.append("screenshot")
    if live and entry["kind"] != "addin" and entry.get("distribution", "release") == "release" and not m.get("skin"):
        out.append("skin")
    cpu = live[0].get("cpu") if live else None
    if cpu and cpu.get("verdict") == "FAIL":
        out.append("cpu-fail")
    elif live and entry["kind"] != "addin" and entry.get("distribution", "release") == "release" and not cpu:
        out.append("cpu-bench")
    if maint and maint["unanswered"]:
        out.append("issues-unanswered")
    if maint and maint["archived"]:
        out.append("archived")
    gens = verified_on(versions)
    if entry.get("devices"):   # an entry for named devices only: tested on those, Gen1/Gen2 tests don't apply
        if live and "mpc-sample" in entry["devices"] and "sample" not in gens:
            out.append("tested-sample")
        return out
    if live and "gen1" not in gens:
        out.append("tested")
    if live and live[0].get("gen2") and "gen2" not in gens:
        out.append("tested-gen2")
    return out


def _nonempty_str(v):
    return isinstance(v, str) and bool(v.strip())


def check_build_yourself(e):
    """Registry rules for a "build-yourself" entry (offline; the tag and script checks need GitHub, see build())."""
    p = []
    if not is_open_license(e["license"]):
        p.append("build-yourself needs an open-source SPDX license (source_available is not enough): the source must be "
                 "open even though no built zip is published")
    if e.get("source_available"):
        p.append("source_available cannot be combined with distribution \"build-yourself\"")
    for k in ("asset_pattern",):
        if k in e:
            p.append("%s makes no sense without a release zip" % k)
    files = e.get("requires_user_files")
    if not (isinstance(files, list) and files):
        p.append("requires_user_files must list the user's own files the build needs (non-empty)")
    else:
        for i, f in enumerate(files):
            if not (isinstance(f, dict) and _nonempty_str(f.get("name")) and _nonempty_str(f.get("description"))):
                p.append("requires_user_files[%d] needs a name and a description" % i)
    b = e.get("build")
    if not isinstance(b, dict):
        p.append("build must be an object with command, script, docs_url and needs")
    else:
        for k in ("command", "script", "docs_url"):
            if not _nonempty_str(b.get(k)):
                p.append("build.%s is required" % k)
        s = b.get("script")
        if _nonempty_str(s) and (s.startswith("/") or ".." in s.split("/") or "\\" in s):
            p.append("build.script must be a path inside the repo (no leading /, no ..)")
        if _nonempty_str(s) and _nonempty_str(b.get("command")) and s not in b["command"]:
            p.append("build.command must run build.script (%s)" % s)
        if _nonempty_str(b.get("docs_url")) and not b["docs_url"].startswith("https://"):
            p.append("build.docs_url must be an https:// link (\"{tag}\" in it becomes the shown version's git tag)")
        if "needs" in b and not (isinstance(b["needs"], list) and all(_nonempty_str(n) for n in b["needs"])):
            p.append("build.needs must be a list of strings")
        if "builds" in b and not (isinstance(b["builds"], list) and b["builds"] and len(set(b["builds"])) == len(b["builds"])
                                  and all(x in ("armv7", "aarch64") for x in b["builds"])):
            p.append("build.builds must be a non-empty list of \"armv7\" and/or \"aarch64\" (the builds the script makes), no repeats")
    comps = e.get("components")
    if comps is not None:
        if not (isinstance(comps, list) and comps):
            p.append("components must be a non-empty list when present")
        else:
            seen = set()
            for i, c in enumerate(comps):
                if not (isinstance(c, dict) and isinstance(c.get("id"), str) and ID.fullmatch(c["id"]) and _nonempty_str(c.get("name"))
                        and c.get("kind") in KINDS):
                    p.append("components[%d] needs a slug id, a name and a kind (%s)" % (i, ", ".join(KINDS)))
                    continue
                if c["id"] in seen:
                    p.append("duplicate component id %r" % c["id"])
                seen.add(c["id"])
                if "uid" in c and not (isinstance(c["uid"], str) and re.fullmatch(r"[ -~]{4}", c["uid"])):
                    p.append("components[%d].uid must be the four characters of the uid in vst.json (e.g. MnmO)" % i)
    return p


def load_closed(path, entries):
    """-> (closed-source entries, problems [(file, message)]) from catalog/closed/*.json. An id or a repo already used by an entry of
    catalog/plugins (entries) is refused: the two feeds share the ids, the converted zips and the installed folders."""
    taken_ids = {e["id"] for e in entries} | {c["id"] for e in entries for c in e.get("components", [])}
    taken_repos = {e["repo"].lower() for e in entries}
    closed, problems = load_registry(path, check_closed_entry)
    by_repo = {}
    for e in closed:
        by_repo.setdefault(e["repo"].lower(), []).append(e["id"])
    out = []
    for e in closed:
        f = os.path.join(path, e["id"] + ".json")
        others = [i for i in by_repo[e["repo"].lower()] if i != e["id"]]
        if e["id"] in taken_ids:
            problems.append((f, "id is already used in catalog/plugins/"))
        elif e["repo"].lower() in taken_repos:
            problems.append((f, "repo already listed in catalog/plugins/: a closed-source plugin needs a release repo of its own, "
                                "or one shared only with other closed-source plugins"))
        elif others and "asset_pattern" not in e:
            problems.append((f, "the release repo is shared with %s: give each closed-source plugin in it an asset_pattern that "
                                "matches only its own SDK zip (\"vocoder-fx-*-mpc-sdk.zip\")" % ", ".join(others)))
        else:
            out.append(e)
    return out, problems


def load_devices(path, entries, controllers=None):
    """-> (devices addin entries, problems [(file, message)]) from catalog/devices/*.json. entries: those of catalog/plugins and
    catalog/closed, whose ids and repos are taken. controllers: the path of catalog/controllers.json. A folder or a script name (upper or
    lower case) that a controller script or another devices addin uses is refused: they all go into MPC's Devices folder, and MPC loads one
    script of each name."""
    taken_ids = {e["id"] for e in entries} | {c["id"] for e in entries for c in e.get("components", [])}
    taken_repos = {e["repo"].lower() for e in entries}
    folders, scripts = {}, {}
    if controllers and os.path.isfile(controllers):
        for c in json.load(open(controllers, encoding="utf-8")).get("controllers", []):
            taken_ids.add(c.get("id"))
            inst = c.get("install") or {}
            folders[str(inst.get("folder")).lower()] = scripts[str(inst.get("script")).lower()] = "%s in controllers.json" % c.get("id")
    found, problems = load_registry(path, check_devices_entry)
    out = []
    for e in found:
        f, errs = os.path.join(path, e["id"] + ".json"), []
        if e["id"] in taken_ids:
            errs.append("id is already used by another entry")
        if e["repo"].lower() in taken_repos:
            errs.append("repo already listed in catalog/plugins/ or catalog/closed/: a devices addin needs a release repo of its own")
        if e["folder"].lower() in folders:
            errs.append("folder %r is also the one of %s" % (e["folder"], folders[e["folder"].lower()]))
        errs += ["script %r is also in %s: MPC loads only one script of a name" % (s, scripts[s.lower()]) for s in e["scripts"] if s.lower() in scripts]
        problems += [(f, x) for x in errs]
        if not errs:
            folders[e["folder"].lower()] = e["id"]
            scripts.update({s.lower(): e["id"] for s in e["scripts"]})
            out.append(e)
    return out, problems


def load_registry(path, check=None):
    entries, problems, ids, repos, comp_ids = [], [], {}, {}, {}
    for f in sorted(glob.glob(os.path.join(path, "*.json"))):
        try:
            e = json.load(open(f, encoding="utf-8"))
        except ValueError as ex:
            problems.append((f, "invalid JSON: %s" % ex))
            continue
        errs = (check or check_entry)(e, f)
        if not errs:
            if e["id"] in ids:
                errs.append("duplicate id, also in " + ids[e["id"]])
            rkey = (e["repo"].lower(), e.get("asset_pattern", ""))   # one repo may host several plugins, told apart by asset_pattern
            if rkey in repos:
                errs.append("repo already listed as " + repos[rkey] + (" (give each plugin in a shared repo its own asset_pattern)" if not rkey[1] else ""))
            for c in e.get("components", []):   # component ids share the id namespace with entries (its own id is fine)
                if c["id"] != e["id"] and (c["id"] in ids or c["id"] in comp_ids):
                    errs.append("component id %r is already used by %s" % (c["id"], ids.get(c["id"]) and c["id"] or comp_ids[c["id"]]))
            if e["id"] in comp_ids:
                errs.append("id is already a component of " + comp_ids[e["id"]])
        for x in errs:
            problems.append((f, x))
        if not errs:
            ids[e["id"]], repos[(e["repo"].lower(), e.get("asset_pattern", ""))] = f, e["id"]
            for c in e.get("components", []):
                comp_ids[c["id"]] = e["id"]
            entries.append(e)
    return entries, problems


def check_collection(c, fname=None):
    """Problems with one collection file (catalog/collections/<id>.json), on its own."""
    if not isinstance(c, dict):
        return ["must be an object with %s" % ", ".join(COLLECTION_FIELDS)]
    p = ["missing " + k for k in COLLECTION_FIELDS if not _nonempty_str(c.get(k))]
    if p:
        return p
    if not ID.fullmatch(c["id"]):
        p.append("bad id %r" % c["id"])
    if fname and os.path.splitext(os.path.basename(fname))[0] != c["id"]:
        p.append("file name must be <id>.json")
    if not REPO.fullmatch(c["repo"]):
        p.append("repo must be owner/name")
    if len(c["summary"]) > MAX_SUMMARY:
        p.append("summary is %d characters, the limit is %d: keep the card short and put the detail in the repo README"
                 % (len(c["summary"]), MAX_SUMMARY))
    if "screenshot" in c and not (isinstance(c["screenshot"], str) and c["screenshot"].startswith("https://")):
        p.append("screenshot must be an https:// link")
    if "repos" in c:   # a suite: one author's plugins kept in several repos (each member still has its own repo and releases)
        rs = c["repos"]
        if not (isinstance(rs, list) and rs and all(isinstance(r, str) and REPO.fullmatch(r) for r in rs)):
            p.append("repos must be a list of owner/name")
        elif len({r.lower() for r in rs} | {c["repo"].lower()}) != len(rs) + 1:
            p.append("repos must not repeat a repo (nor the collection's own repo)")
    extra = sorted(set(c) - set(COLLECTION_FIELDS) - {"screenshot", "repos"})
    if extra:
        p.append("unknown field%s %s" % ("s" if len(extra) > 1 else "", ", ".join(extra)))
    return p


def load_collections(path, entries, registry=None):
    """-> ({id: collection}, problems [(file, message)]). Reads catalog/collections/*.json and checks them against the registry
    entries: each member's collection exists and has the member's repo (its "repo", or one of its "repos" for a suite, whose members
    must then have the collection's author), each collection has at least two members, and no repo
    lists more than MAX_UNCOLLECTED entries by one author without a collection. Counting per author leaves alone a repo that hosts
    a few ports credited to different authors (sd88me/mpc-vst-TR-MPC: four drum machines by athousanddetails beside its own kit
    and FX), and still catches one author flooding the grid. A member whose collection is broken keeps its own listing
    (build() drops the link); the problem fails --check-registry."""
    cols, problems = {}, []
    for f in sorted(glob.glob(os.path.join(path, "*.json"))):
        try:
            with open(f, encoding="utf-8") as fh:
                c = json.load(fh)
        except ValueError as ex:
            problems.append((f, "invalid JSON: %s" % ex))
            continue
        errs = check_collection(c, f)
        if not errs and c["id"] in cols:
            errs.append("duplicate collection id")
        problems += [(f, x) for x in errs]
        if not errs:
            cols[c["id"]] = dict(c, _file=f)
    efile = lambda e: os.path.join(registry, e["id"] + ".json") if registry else e["id"]
    members = {}
    for e in entries:
        cid = e.get("collection")
        if cid is None:
            continue
        c = cols.get(cid)
        if not c:
            problems.append((efile(e), "collection %r has no file catalog/collections/%s.json" % (cid, cid)))
        elif e["repo"].lower() != c["repo"].lower() and e["repo"].lower() not in {r.lower() for r in c.get("repos", [])}:
            problems.append((efile(e), "collection %r is for repo %s, this entry's repo is %s: a collection holds one repo's entries "
                             "(a suite lists its other repos in \"repos\")" % (cid, c["repo"], e["repo"])))
        elif e["repo"].lower() != c["repo"].lower() and e["author"].strip().lower() != c["author"].strip().lower():
            problems.append((efile(e), "collection %r is %s's suite, this entry is by %s: a suite holds one author's repos"
                             % (cid, c["author"], e["author"])))
        else:
            members.setdefault(cid, []).append(e["id"])
    for cid, c in sorted(cols.items()):
        if len(members.get(cid, [])) < 2:
            problems.append((c["_file"], "a collection needs at least 2 member entries (\"collection\": \"%s\" in catalog/plugins/*.json), it has %d"
                             % (cid, len(members.get(cid, [])))))
    loose = {}
    for e in entries:
        if not e.get("collection"):
            loose.setdefault((e["repo"].lower(), e["author"].strip().lower()), []).append(e)
    for (repo, _), es in sorted(loose.items()):
        if len(es) > MAX_UNCOLLECTED:
            problems.append((registry or "catalog/plugins", "%d entries from %s by %s have no collection (the limit is %d per author): add "
                             "catalog/collections/<id>.json and set \"collection\" on them (%s), see catalog/README.md"
                             % (len(es), repo, es[0]["author"].strip(), MAX_UNCOLLECTED, ", ".join(sorted(e["id"] for e in es)))))
    ok = {cid: {k: v for k, v in c.items() if k != "_file"} for cid, c in cols.items() if len(members.get(cid, [])) >= 2}
    return ok, problems


TIER_RANK = {"verified": 0, "listed": 1, "experimental": 2}


def collections_of(plugins, collections):
    """The catalog's collections[] from the built plugins (members found by their "collection" field, which build() keeps
    only for a valid collection): members (ids, by name), kinds (count per kind), the best member tier, verified_on (the
    generations of the verified members), total downloads, updated (newest member update) and added (oldest member)."""
    out = []
    for cid, c in sorted(collections.items()):
        mem = [p for p in plugins if p.get("collection") == cid]
        if len(mem) < 2:
            continue
        kinds = {}
        for p in mem:
            kinds[p["kind"]] = kinds.get(p["kind"], 0) + 1
        tier = min((p["tier"] for p in mem), key=lambda t: TIER_RANK.get(t, 1))
        item = {k: c[k] for k in COLLECTION_FIELDS}
        if c.get("screenshot"):
            item["screenshot"] = c["screenshot"]
        if c.get("repos"):
            item["repos"] = list(c["repos"])
        item.update({
            "members": [p["id"] for p in mem],
            "kinds": kinds,
            "tier": tier,
            "verified_on": sorted({g for p in mem if p["tier"] == "verified" for g in p.get("verified_on", [])}),
            "downloads": sum(p.get("downloads", 0) for p in mem),
            "updated": max((p.get("updated") or "" for p in mem), default=""),
            "added": min((p.get("added") for p in mem if p.get("added")), default=""),
        })
        out.append(item)
    return out


def load_added(path):
    """-> ({id: "YYYY-MM-DD"}, problems [(file, message)]) from catalog/added.json (the date each entry joined the catalog)."""
    if not os.path.exists(path):
        return {}, []
    try:
        data = json.load(open(path, encoding="utf-8"))
    except ValueError as err:
        return {}, [(path, "not valid JSON: %s" % err)]
    if not isinstance(data, dict):
        return {}, [(path, "must be an object of id: date")]
    bad = [(path, "%r: %r is not a YYYY-MM-DD date" % (k, v)) for k, v in sorted(data.items())
           if not (isinstance(v, str) and re.fullmatch(r"\d{4}-\d{2}-\d{2}", v))]
    return ({k: v for k, v in data.items() if isinstance(v, str)}, bad)


def stray_files(catalog_dir):
    """JSON files directly in catalog/ other than CATALOG_FILES: usually a plugin entry added one folder too high (GitHub's
    "Create file" in catalog/), which the build never reads, so without this check CI passes an entry that is never listed."""
    return [(f, "not read by the build: a plugin entry goes in plugins/<id>.json")
            for f in sorted(glob.glob(os.path.join(catalog_dir, "*.json"))) if os.path.basename(f) not in CATALOG_FILES]


RETRY_DELAYS = (5, 20, 60)   # seconds between tries of a GitHub read: 4 tries in all (tests set it to zeros)
TESTED_PATIENCE = 300   # seconds a build may lose to failing tested.json reads; after that each is tried once


def transient(ex):
    """An error a later try can fix: a server error (5xx, e.g. raw.githubusercontent.com's "503 Backend.max_conn reached",
    2026-11-23), 429 Too Many Requests, a timeout or a dropped connection. A 404 or a bad file is not."""
    if isinstance(ex, urllib.error.HTTPError):
        return ex.code >= 500 or ex.code == 429
    return isinstance(ex, (urllib.error.URLError, TimeoutError, ConnectionError))


def read_json(req, timeout=60, patience=None):
    """urlopen + json.load, retried on a transient() error (RETRY_DELAYS). patience: [seconds left] shared by several reads, for
    reads with a fallback: failed tries and the waits between them come out of it, and no retry starts that it can't cover."""
    for delay in RETRY_DELAYS + (None,):
        start = time.monotonic()
        try:
            with urllib.request.urlopen(req, timeout=timeout) as r:
                return json.load(r)
        except Exception as ex:
            if not transient(ex):
                raise
            if patience is not None:
                patience[0] -= time.monotonic() - start
            if delay is None or (patience is not None and patience[0] < delay):
                raise
            time.sleep(delay)
            if patience is not None:
                patience[0] -= delay


def previous_tested(catalog):
    """{id: tested.json-style entries} from a published catalog.json (each version's tested list): what a build keeps for a
    plugin whose tested.json it could not read this time."""
    return {p["id"]: [dict(t, version=v["version"], id=p["id"]) for v in p.get("versions", []) for t in v.get("tested", [])]
            for p in (catalog or {}).get("plugins", [])}


def load_previous(where):
    """The published catalog.json from a path or an http(s) URL; {} (and a warning) when it can't be read."""
    if not where:
        return {}
    try:
        if re.match(r"https?://", where):
            return read_json(urllib.request.Request(where, headers={"User-Agent": "mpc-vst-catalog"}))
        return json.load(open(where, encoding="utf-8"))
    except Exception as ex:
        print("warning: --previous %s not read (%s): a tested.json that can't be read loses its results" % (where, ex), file=sys.stderr)
        return {}


def added_with_previous(added, previous, entries, today=None):
    """catalog/added.json, completed from the published catalog (2026-12-07): an entry without a line keeps the date the published
    catalog gave it, and an entry the published catalog does not list yet joins today. So the join date needs no maintainer step; a line
    in added.json still wins. Without a readable --previous nothing is added (derive() falls back to the oldest release); a published
    feed that is still empty counts as read, so its first entry joins today."""
    if not isinstance((previous or {}).get("plugins"), list):
        return dict(added or {})
    today = today or datetime.date.today().isoformat()
    old = {p.get("id"): p.get("added") or "" for p in previous["plugins"]}
    out = dict(added or {})
    for e in entries:
        i = e["id"]
        if i in out:
            continue
        if i not in old:
            out[i] = today
        elif old[i]:
            out[i] = old[i]
    return out


class GitHub:
    """Release listing and asset download over the GitHub API. Tests substitute a fake with the same two methods."""
    def __init__(self, token=None):
        self.headers = {"Accept": "application/vnd.github+json", "User-Agent": "mpc-vst-catalog"}
        self.patience = [TESTED_PATIENCE]
        if token:
            self.headers["Authorization"] = "Bearer " + token

    def list_releases(self, repo):
        out, page = [], 1
        while True:
            chunk = self._get("https://api.github.com/repos/%s/releases?per_page=100&page=%d" % (repo, page))
            out += chunk
            if len(chunk) < 100:
                return out
            page += 1

    def _get(self, url):
        return read_json(urllib.request.Request(url, headers=self.headers))

    def list_tags(self, repo):
        """[{name, sha}] for the repo's tags (sha = the tagged commit). Raises if the repo can't be read."""
        out, page = [], 1
        while True:
            chunk = self._get("https://api.github.com/repos/%s/tags?per_page=100&page=%d" % (repo, page))
            out += [{"name": t["name"], "sha": t["commit"]["sha"]} for t in chunk]
            if len(chunk) < 100:
                return out
            page += 1

    def tag_date(self, repo, sha):
        """YYYY-MM-DD of a commit."""
        c = self._get("https://api.github.com/repos/%s/commits/%s" % (repo, sha))
        return (c["commit"]["committer"]["date"] or "")[:10]

    def file_exists(self, repo, path, ref):
        try:
            self._get("https://api.github.com/repos/%s/contents/%s?ref=%s" % (repo, urllib.parse.quote(path), urllib.parse.quote(ref)))
            return True
        except urllib.error.HTTPError as ex:
            if ex.code == 404:
                return False
            raise

    def tested(self, repo):
        """Optional root tested.json: [{version, device, firmware, date, id?}]."""
        req = urllib.request.Request("https://raw.githubusercontent.com/%s/HEAD/tested.json" % repo,
                                     headers={"User-Agent": "mpc-vst-catalog"})
        # many of these fail together when raw.githubusercontent.com is busy, and a plugin whose read fails keeps its published results
        try:
            return read_json(req, timeout=20, patience=self.patience)
        except urllib.error.HTTPError as ex:
            if ex.code == 404:
                return []
            raise

    def maintenance(self, repo):
        """{archived, open_issues, unanswered: [YYYY-MM-DD opened]} for a repo, read once per build (a repo can host many entries).
        Open issues only, pull requests left out; unanswered = no comments and not opened by the repo owner. At most 300 issues."""
        cache = self.__dict__.setdefault("_maint", {})
        if repo.lower() not in cache:
            r = self._get("https://api.github.com/repos/%s" % repo)
            issues = []
            if r.get("has_issues", True):
                for page in (1, 2, 3):
                    chunk = self._get("https://api.github.com/repos/%s/issues?state=open&per_page=100&page=%d" % (repo, page))
                    issues += [i for i in chunk if "pull_request" not in i]
                    if len(chunk) < 100:
                        break
            owner = ((r.get("owner") or {}).get("login") or "").lower()
            def team(i):   # opened by the repo's own people (an org's members count as the owner)
                return i.get("author_association") in TEAM or ((i.get("user") or {}).get("login") or "").lower() == owner
            cache[repo.lower()] = {"archived": bool(r.get("archived")), "open_issues": len(issues),
                                   "unanswered": [(i.get("created_at") or "")[:10] for i in issues if not i.get("comments") and not team(i)],
                                   "issues": [{"number": i.get("number"), "created": (i.get("created_at") or "")[:10],
                                               "user": ((i.get("user") or {}).get("login") or "").lower(), "team": team(i),
                                               "labels": [(l.get("name") or "").lower() for l in i.get("labels") or []],
                                               "comments": i.get("comments") or 0, "body": i.get("body") or ""} for i in issues]}
        return cache[repo.lower()]

    def team_replied(self, repo, number):
        """Whether the repo's owner, a member or a collaborator has commented on the issue."""
        return any(c.get("author_association") in TEAM
                   for c in self._get("https://api.github.com/repos/%s/issues/%d/comments?per_page=100" % (repo, number)))

    def download(self, asset, dest):
        req = urllib.request.Request(asset["browser_download_url"], headers={"User-Agent": "mpc-vst-catalog"})
        with urllib.request.urlopen(req, timeout=300) as r, open(dest + ".part", "wb") as f:
            while True:
                b = r.read(1 << 20)
                if not b:
                    break
                f.write(b)
        os.replace(dest + ".part", dest)


# A release that carries only an Akai SDK-format zip (*-mpc-sdk.zip, no per-build zips) is converted here into the per-build zips every
# client installs (tools/sdk_release.py), so a developer who never runs our workflow still reaches MPC OS 3.9.1 and every Plugin Manager,
# installer and stick already out there. The converted zips are uploaded once to one release of the catalog's own repo (the catalog
# workflow does it, from <out>/sdk-converted.txt) and reused from there by later builds, so their URLs and checksums never change.
SDK_CONVERTED_REPO = os.environ.get("SDK_CONVERTED_REPO", "open-mpc/mpc-vst-plugins")
SDK_CONVERTED_TAG = "sdk-converted"
# Repaired zips (#1816): a release whose plugin-meta.xml file= is XML-escaped (L&#x27;Cronx) can't be installed (install.sh rolls
# back), and a published zip can't be changed. catalog_check.repair_escaped_meta() makes a copy with that one attribute fixed; it is
# hosted once in release REPAIRED_TAG of the catalog's own repo (the workflow uploads <out>/repaired.txt) and listed in place of the
# author's zip, named "repaired-<original asset id>-<original name>" so a new upload by the author is a new name.
REPAIRED_TAG = "repaired-zips"
REPAIRED_PENDING = []   # local paths of repaired zips this build made that are not hosted yet
REPAIRED_WHY = ("plugin-meta.xml's file= was XML-escaped, so install.sh rolled back (#1816): the catalog lists a copy with that one "
                "attribute fixed; the author's zip is unchanged")
SDK_PENDING = []   # local paths of converted zips this build made that are not hosted yet (main() writes them out)


def sdk_hosted(src, tag=SDK_CONVERTED_TAG):
    """{asset name: asset} of the zips already hosted in release `tag` (empty when the release does not exist yet)."""
    try:
        for r in src.list_releases(SDK_CONVERTED_REPO):
            if r.get("tag_name") == tag:
                return {a["name"]: a for a in r.get("assets", [])}
    except Exception:
        pass
    return {}


def sdk_pattern(e):
    """The pattern of the release asset that is this entry's Akai SDK zip. A closed entry's asset_pattern names it (several closed
    plugins in one release repo, each with its own zip); for every other entry, asset_pattern names its per-build zip instead."""
    return e.get("asset_pattern", SDK_PATTERN) if e.get("source") == "closed" else SDK_PATTERN


def closed_own_assets(rel):
    """The assets of a release that a closed-source release may not carry: per-build zips and install scripts are the developer's
    own, and nothing of theirs may run as root."""
    return sorted(a["name"] for a in rel.get("assets", []) if fnmatch.fnmatch(a["name"], "*-mpc-armv7.zip")
                  or fnmatch.fnmatch(a["name"], "*-mpc-aarch64.zip") or os.path.basename(a["name"]).lower() in ("install.sh", "uninstall.sh"))


def closed_release_problem(rel, pattern=SDK_PATTERN):
    """Why a closed-source entry's release is refused from its asset list alone, or "". Only an SDK zip is taken, exactly one that
    matches the entry's pattern (sdk_pattern())."""
    own = closed_own_assets(rel)
    if own:
        return "a closed-source release must not carry its own installer or per-build zips: %s" % ", ".join(own)
    sdk = [a for a in rel.get("assets", []) if fnmatch.fnmatch(a["name"], pattern)]
    if len(sdk) != 1:
        return "a closed-source release needs exactly one Akai SDK zip (%s), found %d" % (pattern, len(sdk))
    return ""


def sdk_converted_assets(e, rel, src, cache, hosted):
    """Per-build assets for a release whose only package is an SDK zip (the one sdk_pattern() picks): the hosted copies, or new
    conversions (marked _local)."""
    sdk = [a for a in rel.get("assets", []) if fnmatch.fnmatch(a["name"], sdk_pattern(e))]
    if len(sdk) != 1:
        return []
    zs = os.path.join(cache, "%s-%s.zip" % (e["id"], sdk[0]["id"]))
    if not os.path.exists(zs):
        src.download(sdk[0], zs)
    closed = e.get("source") == "closed"
    with zipfile.ZipFile(zs) as z:
        if closed:
            scripts = [n for n in z.namelist() if n.rstrip("/").rsplit("/", 1)[-1].lower() in ("install.sh", "uninstall.sh")]
            if scripts:
                raise ValueError("a closed-source SDK zip must not hold its own installer: %s" % ", ".join(sorted(scripts)))
        pjn = [n for n in z.namelist() if n.count("/") == 1 and n.endswith("/plugin.json")]
        if len(pjn) != 1:
            raise ValueError("the SDK zip should hold one '<maker> - VST - <name>/plugin.json'")
        pj = json.loads(z.read(pjn[0]))
    version = str(pj.get("version") or re.sub(r"^[^0-9]*", "", rel.get("tag_name") or ""))
    if not re.fullmatch(r"[0-9A-Za-z.+-]+", version):
        raise ValueError("no usable version in plugin.json or the tag")
    arches = [a for k, a in (("file32", "armv7"), ("file64", "aarch64")) if pj.get(k)]
    names = {a: "%s-%s-%s-mpc-%s.zip" % (e["id"], version, sdk[0]["id"], a) for a in arches}
    out, missing = [], [a for a in arches if names[a] not in hosted]
    made = {}
    if missing:
        conv = os.path.join(cache, "sdk-converted")
        tmp = os.path.join(conv, "tmp-%s" % sdk[0]["id"])
        made = sdk_release.convert(zs, version, tmp, plugin_id=e["id"], repo=e["repo"], license=e.get("license"),
                                   rest=("--closed-source",) if closed else ())
    for a in arches:
        if names[a] in hosted:
            out.append(dict(hosted[names[a]], _sdk_source=sdk[0]))
            continue
        dest = os.path.join(cache, "sdk-converted", names[a])
        os.replace(made[a], dest)
        SDK_PENDING.append(dest)
        out.append({"name": names[a], "id": "sdkconv-%s-%s" % (sdk[0]["id"], a), "download_count": 0, "_local": dest, "_sdk_source": sdk[0],
                    "browser_download_url": "https://github.com/%s/releases/download/%s/%s" % (
                        SDK_CONVERTED_REPO, SDK_CONVERTED_TAG, urllib.parse.quote(names[a]))})
    return out


def repaired_asset(src, asset, zpath, cache):
    """The hosted (or, new, pending) repaired copy of the release asset `asset` (downloaded at zpath), or None when repair_escaped_meta
    has nothing it can fix. Keeps the original in _repaired_from and its download count."""
    name = "repaired-%s-%s" % (asset["id"], asset["name"])
    hosted = sdk_hosted(src, REPAIRED_TAG)
    if name in hosted:
        return dict(hosted[name], download_count=asset.get("download_count", 0) + hosted[name].get("download_count", 0), _repaired_from=asset)
    dest = os.path.join(cache, "repaired", name)
    os.makedirs(os.path.dirname(dest), exist_ok=True)
    if not catalog_check.repair_escaped_meta(zpath, dest):
        return None
    REPAIRED_PENDING.append(dest)
    return {"name": name, "id": "repaired-%s" % asset["id"], "download_count": asset.get("download_count", 0), "_local": dest,
            "_repaired_from": asset, "browser_download_url": "https://github.com/%s/releases/download/%s/%s" % (
                SDK_CONVERTED_REPO, REPAIRED_TAG, urllib.parse.quote(name))}


def only_escaped_meta(errors):
    """True when the check failed for nothing but an XML-escaped plugin-meta.xml file= (what repaired_asset() fixes)."""
    return bool(errors) and all(catalog_check.ESCAPED_META in x for x in errors)


def fetch(src, asset, dest):
    """src.download, or a copy of a zip this build converted (not hosted yet)."""
    if asset.get("_local"):
        import shutil
        shutil.copyfile(asset["_local"], dest)
    else:
        src.download(asset, dest)


# What checking a release zip found is kept in <cache>/results, so a later build does not download the zip again (a full build fetched some
# 57 GB). The workflow carries that folder between runs. A result is reused only for the same asset (GitHub gives a replaced file a new id)
# checked by the same code: the key holds the contents of CHECK_FILES. CATALOG_FULL=1 checks everything again.
# What decides a check's result, under tools/: this file, catalog_check.py with what it imports and reads, and the installer templates.
# The rest of tools/ (the website, the PR checks, tests) leaves the kept results alone. test_catalog.py checks the imports are all here.
CHECK_FILES = ("catalog_build.py", "catalog_check.py", "deps.py", "package_controller.py", "release", "skin_compat.py", "skin_roles_2x.json", "user_files.py")
_TOOLS_HASH = []


def tools_hash(root=None):
    """A sha256 over CHECK_FILES under tools/ (name and contents), byte-compiled ones aside."""
    if root is None and _TOOLS_HASH:
        return _TOOLS_HASH[0]
    h = hashlib.sha256()
    top = root or os.path.dirname(os.path.abspath(__file__))
    for d, dirs, files in os.walk(top):
        dirs[:] = sorted(x for x in dirs if x != "__pycache__" and (d != top or x in CHECK_FILES))
        for n in sorted(f for f in files if not f.endswith(".pyc") and (d != top or f in CHECK_FILES)):
            path = os.path.join(d, n)
            h.update(os.path.relpath(path, top).encode() + b"\0")
            with open(path, "rb") as f:
                h.update(hashlib.sha256(f.read()).digest())
    if root is None:
        _TOOLS_HASH.append(h.hexdigest())
    return h.hexdigest()


def result_path(cache, asset, what):
    """Where the result of checking `asset` with the parameters `what` is kept, None for one that is not kept: a zip this build converted
    (no GitHub id yet)."""
    if asset.get("_local") or not isinstance(asset.get("id"), int):
        return None
    key = json.dumps([tools_hash(), asset["id"], asset.get("size"), asset.get("updated_at"), asset.get("browser_download_url"), what], sort_keys=True)
    return os.path.join(cache, "results", hashlib.sha256(key.encode()).hexdigest() + ".json")


def kept_result(path):
    if not path or os.environ.get("CATALOG_FULL"):
        return None
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return None


def keep_result(path, result):
    """Write the result, and return it as a later build would read it."""
    text = json.dumps(result)
    if path:
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path + ".part", "w", encoding="utf-8") as f:
            f.write(text)
        os.replace(path + ".part", path)
    return json.loads(text)


def checked(src, asset, cache, zpath, **kw):
    """catalog_check.check() of a release asset, and its vst2_folder(): from <cache>/results when this asset was checked before, else
    downloaded to zpath and checked. A download or a read that fails is not kept, nor is a failure repaired_asset() may fix (it needs the zip)."""
    path = result_path(cache, asset, ["check", kw])
    got = kept_result(path)
    if got is None:
        if not os.path.exists(zpath):
            fetch(src, asset, zpath)
        errors, warnings, rec = catalog_check.check(zpath, catalog=True, **kw)
        got = {"errors": errors, "warnings": warnings, "rec": rec, "vst2": None if errors else vst2_folder(zpath)}
        got = keep_result(None if only_escaped_meta(errors) else path, got)
    return got["errors"], got["warnings"], got["rec"], got["vst2"]


def checked_sdk(src, asset, cache, zpath, folder):
    """sdk_check() of a release's SDK-format zip with its size and sha256, kept the same way -> (errors, size, sha256)."""
    path = result_path(cache, asset, ["sdk", folder])
    got = kept_result(path)
    if got is None:
        if not os.path.exists(zpath):
            src.download(asset, zpath)
        errs = sdk_check(zpath, folder)
        with open(zpath, "rb") as f:
            data = f.read()
        got = keep_result(path, {"errors": errs, "size": len(data), "sha256": hashlib.sha256(data).hexdigest()})
    return got["errors"], got["size"], got["sha256"]


def tag_versions(e, src, yanked, tested, keep, problems):
    """Versions of a build-yourself entry: one per vX.Y.Z git tag that contains the declared build script.
    No download, checksum or size exists for these (nothing is published). Also reports any release zip on the repo."""
    repo, script = e["repo"], e["build"]["script"]
    try:
        tags = src.list_tags(repo)
    except Exception as ex:  # repo missing, private or unreachable
        problems.append({"id": e["id"], "tag": None, "unreadable": True,
                         "error": "cannot read the repo or its tags (does it exist and is it public?): %s" % ex})
        return []
    try:   # a built zip published on a release would break the licence position: shout, but keep the entry listed
        for rel in src.list_releases(repo):
            if rel.get("draft"):
                continue
            for a in rel.get("assets", []):
                if fnmatch.fnmatch(a["name"], ZIP_PATTERN):
                    problems.append({"id": e["id"], "tag": rel.get("tag_name"), "error":
                                     "LICENCE RISK: release asset %s is published, but a build-yourself plugin embeds the user's own "
                                     "firmware and must never ship a built zip. Delete the asset." % a["name"]})
    except Exception as ex:
        problems.append({"id": e["id"], "tag": None, "unreadable": True,
                         "error": "cannot check releases for a published zip: %s" % ex})
    semver = [(tuple(int(x) for x in m.groups()), t) for t in tags for m in [TAG_VERSION.fullmatch(t["name"])] if m]
    if not semver:
        problems.append({"id": e["id"], "tag": None, "error": "no vX.Y.Z tag found: tag a release to be listed"})
        return []
    builds = e["build"].get("builds") or ["armv7"]   # what the script makes; omitted = a Gen1 (armv7) build only
    versions = []
    ordered = sorted(semver, key=lambda kt: kt[0], reverse=True)[:keep]
    for i, (key, t) in enumerate(ordered):
        version = ".".join(map(str, key))
        try:
            if not src.file_exists(repo, script, t["name"]):
                # An old tag from before the script existed can never be fixed (tags are not moved), so it is skipped
                # quietly; only the newest tag failing is a problem worth an issue.
                if i == 0:
                    problems.append({"id": e["id"], "tag": t["name"], "error": "build script %s does not exist at this tag" % script})
                continue
            date = src.tag_date(repo, t["sha"])
            has_license = any(src.file_exists(repo, n, t["name"]) for n in ("LICENSE", "LICENSE.md", "LICENSE.txt", "COPYING"))
        except Exception as ex:
            problems.append({"id": e["id"], "tag": t["name"], "error": "cannot inspect tag: %s" % ex})
            continue
        versions.append({
            "version": version, "tag": t["name"], "date": date, "channel": "stable", "notes": "",
            "source_url": "https://github.com/%s/tree/%s" % (repo, t["name"]),
            "yanked": "%s@%s" % (e["id"], version) in yanked or "%s@*" % e["id"] in yanked,
            "downloads": 0,
            "warnings": [] if has_license else ["no LICENSE file at the root of this tag"],
            "tested": [{k: x.get(k, "") for k in ("device", "firmware", "date")} for x in tested if str(x["version"]).lstrip("v") == version],
        })
        if "aarch64" in builds:   # as for a release zip: a Gen2 test counts only on a version with an aarch64 build
            versions[-1]["gen2"] = True
            if "armv7" not in builds:
                versions[-1]["gen2_only"] = True
    return versions


catalog_breakage = []   # the last build()'s 5b dry-run list (kept out of catalog.json while it is a dry run)


def build(entries, src, cache, yanked, keep=10, now=None, require_portable=(), added=None, collections=None, confirmed=None, all_entries=None,
          previous=None):
    """-> (catalog dict, problems list [{id, tag, error, unreadable?, transient?, superseded?}]). "unreadable" marks a repo or
    release list that could not be read at all, as opposed to one that was read and found invalid. "transient": the read failed
    with a server error or timeout even after retries (transient()), so catalog_issues.py opens no issue for it.
    previous: the published catalog.json; a plugin whose tested.json can't be read this time keeps its test results from it.
    A plugin whose newest stable release is of the old layout (no "layout" field) gets a problem, so the catalog repo opens an
    issue for it. require_portable (entry ids): such a release is invalid instead (the PR check for new listings).
    all_entries: the whole registry when entries is only a part of it (the PR check builds just the entries under review); whether a
    repo is shared by several entries is decided from it, so the check judges a release the way the full build does.
    collections ({id: collection}, from load_collections): a member keeps its "collection" field only when the collection is
    in it with the same repo, and the catalog gets collections[] (collections_of)."""
    os.makedirs(cache, exist_ok=True)
    plugins, problems = [], []
    kept_tested = previous_tested(previous)
    hosted = None   # the converted SDK zips already hosted, read once when the first SDK-only release turns up
    for e in entries:
        versions = []
        closed = e.get("source") == "closed"
        devices = e.get("layout") == "devices"
        build_yourself = e.get("distribution", "release") == "build-yourself"
        releases = []
        all_time = 0   # every published release asset ever, whether or not it is listed (invalid, yanked or past --keep)
        siblings = [o for o in (entries if all_entries is None else all_entries) if o["repo"].lower() == e["repo"].lower() and o["id"] != e["id"]]
        shared_repo = bool(siblings)   # told apart by asset_pattern
        failed = []    # this entry's failing releases, with their publish time (see "superseded" below)
        if not build_yourself:
            try:
                releases = [dict(r, _repo=e["repo"]) for r in src.list_releases(e["repo"])]
            except Exception as ex:  # a repo we can't read: keep going, report it
                problems.append({"id": e["id"], "tag": None, "unreadable": True, "error": "cannot list releases: %s" % ex,
                                 **({"transient": True} if transient(ex) else {})})
            # a plugin that moved repo: its older releases (and their downloads) stay where they were published
            seen = {r.get("tag_name") for r in releases}
            for old in e.get("previous_repos", []):
                try:
                    releases += [dict(r, _repo=old) for r in src.list_releases(old) if r.get("tag_name") not in seen]
                except Exception as ex:
                    problems.append({"id": e["id"], "tag": None, "error": "cannot list releases of previous repo %s: %s" % (old, ex)})
        tested = []
        if hasattr(src, "tested"):
            try:
                tested = [t for t in src.tested(e["repo"]) if isinstance(t, dict) and t.get("version") and t.get("device")
                          and (t["id"] == e["id"] if "id" in t else not shared_repo)]
            except Exception as ex:  # optional file: a bad one only costs the badges
                if transient(ex):   # the server, not the file: keep what the published catalog had
                    tested = kept_tested.get(e["id"], [])
                    problems.append({"id": e["id"], "tag": None, "transient": True,
                                     "error": "tested.json not read (%s): kept %d published test results" % (ex, len(tested))})
                else:
                    problems.append({"id": e["id"], "tag": None, "error": "tested.json ignored: %s" % ex})
        if build_yourself:
            versions = tag_versions(e, src, yanked, tested, keep, problems)
        newest = max((r for r in releases if not r.get("draft")), key=lambda r: r.get("published_at") or "", default=None)
        own_prefixes = {tag_prefix(r.get("tag_name")) for r in releases if not r.get("draft") and any(
            fnmatch.fnmatch(a["name"], e.get("asset_pattern", "*-mpc-armv7.zip")) for a in r.get("assets", []))}
        for rel in releases:
            if rel.get("draft"):
                continue
            tag = rel.get("tag_name")
            # the version's main zip (a closed entry's asset_pattern names its SDK zip, which is converted into per-build zips below)
            want = "*-mpc-armv7.zip" if closed else e.get("asset_pattern", "*-mpc-armv7.zip")
            if closed:
                mine = [a["name"] for a in rel.get("assets", []) if fnmatch.fnmatch(a["name"], sdk_pattern(e))]
                if (not mine and "asset_pattern" in e and not closed_own_assets(rel)
                        and (shared_repo or rel is not newest or tag_prefix(tag) not in own_prefixes)):
                    continue   # another closed plugin's release in a shared repo, or one from before the pattern existed
                problem = closed_release_problem(rel, sdk_pattern(e))
                both = sorted(o["id"] for o in siblings if o.get("source") == "closed" and mine
                              and fnmatch.fnmatch(mine[0], sdk_pattern(o)))
                if not problem and both:
                    problem = "%s matches the asset_pattern of %s too: each plugin in a shared repo needs a pattern that matches only its own SDK zip" % (
                        mine[0], ", ".join(both))
                if problem:
                    failed.append(({"id": e["id"], "tag": tag, "error": problem}, rel.get("published_at") or ""))
                    continue
            if closed or ("asset_pattern" not in e and not any(fnmatch.fnmatch(a["name"], p) for a in rel.get("assets", [])
                                                                for p in ("*-mpc-armv7.zip", "*-mpc-aarch64.zip"))
                          and any(a["name"].endswith("-mpc-sdk.zip") for a in rel.get("assets", []))):
                try:
                    if hosted is None:
                        hosted = sdk_hosted(src)
                    conv = sdk_converted_assets(e, rel, src, cache, hosted)
                except (Exception, SystemExit) as ex:
                    failed.append(({"id": e["id"], "tag": tag, "error": "SDK zip could not be converted: %s" % ex}, rel.get("published_at") or ""))
                    continue
                if not conv:
                    failed.append(({"id": e["id"], "tag": tag, "error": "SDK zip could not be converted: its plugin.json names no file32 or file64 binary"},
                                   rel.get("published_at") or ""))
                    continue
                if not any(a["name"].endswith("-mpc-armv7.zip") for a in conv):
                    if closed:   # 64-bit only: a closed entry needs no 32-bit build, so the Gen2 zip is the version's one zip
                        want = "*-mpc-aarch64.zip"
                    else:
                        failed.append(({"id": e["id"], "tag": tag, "error": "SDK-only release with no 32-bit build: a Gen2-only plugin needs "
                                        "asset_pattern \"*-mpc-aarch64.zip\" and per-build zips (vst-release.yml sdk_project)"}, rel.get("published_at") or ""))
                        continue
                rel = dict(rel, assets=rel.get("assets", []) + conv)
            assets = [a for a in rel.get("assets", []) if fnmatch.fnmatch(a["name"], want)]
            # the Gen2 zip counts too, also on a release from before the plugin had a Gen1 build
            want64 = want.replace("armv7", "aarch64")
            all_time += sum(a.get("download_count", 0) for a in rel.get("assets", [])
                            if fnmatch.fnmatch(a["name"], want) or fnmatch.fnmatch(a["name"], want64))
            if not assets and "asset_pattern" in e and (shared_repo or rel is not newest or tag_prefix(tag) not in own_prefixes):
                continue   # another plugin's release in a shared repo, an old release from before the pattern existed, or another
                           # product's release in the same repo (its tags have another prefix: "desktop-v0.5.2" next to "v1.0.0")
            if len(assets) != 1:
                failed.append(({"id": e["id"], "tag": tag, "error": "expected one asset matching %s, found %d%s" % (
                                    want, len(assets), asset_hint(e, rel) if not assets else "")},
                               rel.get("published_at") or ""))
                continue
            pub = rel.get("published_at") or ""
            asset = assets[0]
            repaired = None   # set when the zip listed is the catalog's repaired copy of the author's (repaired_asset)
            zpath = os.path.join(cache, "%s-%s.zip" % (e["id"], asset["id"]))
            try:
                errors, warnings, rec, folder = checked(src, asset, cache, zpath, expect_id=e["id"], expect_repo=rel.get("_repo", e["repo"]),
                                                        require_portable=e["id"] in require_portable)
                if only_escaped_meta(errors) and (fixed := repaired_asset(src, asset, zpath, cache)):   # #1816: list a repaired copy
                    zpath = os.path.join(cache, "%s-%s.zip" % (e["id"], fixed["id"]))
                    errors, warnings, rec, folder = checked(src, fixed, cache, zpath, expect_id=e["id"], expect_repo=rel.get("_repo", e["repo"]),
                                                            require_portable=e["id"] in require_portable)
                    if not errors:
                        repaired = {"url": asset["browser_download_url"], "reason": REPAIRED_WHY}
                        asset = fixed
            except Exception as ex:
                failed.append(({"id": e["id"], "tag": tag, "error": "download/validate failed: %s" % ex}, pub))
                continue
            gen2_only = "aarch64" in want and "armv7" not in want   # a plugin with only a Gen2 build (docs/GEN2.md)
            if not errors and gen2_only and rec["manifest"].get("arch") != "aarch64":
                errors = ["the entry's asset_pattern is for the Gen2 build, but %s is arch %s" % (asset["name"], rec["manifest"].get("arch"))]
            if not errors and (rec["manifest"]["kind"] == "addin") != (e["kind"] == "addin"):
                errors = ["the release is a%s but the registry entry's kind is %s" % (
                    "n addin" if rec["manifest"]["kind"] == "addin" else " plugin", e["kind"])]
            if not errors:
                errors = devices_mismatch(e, rec["manifest"])
            if not errors and devices and rec["manifest"]["arch"] != "armv7":
                errors = ["%s is arch %s: a devices addin's main zip is the armv7 one" % (asset["name"], rec["manifest"]["arch"])]
            if errors:
                failed.append(({"id": e["id"], "tag": tag, "error": "; ".join(errors)}, pub))
                continue
            if any(v["version"] == rec["version"] for v in versions):
                failed.append(({"id": e["id"], "tag": tag, "error": "duplicate version %s" % rec["version"]}, pub))
                continue
            # Gen2: an optional sibling asset (armv7 -> aarch64 in the pattern) built from the same tag. It must pass the same checks
            # and agree with the armv7 zip on id, uid and version; a bad one is reported but never hides the Gen1 release.
            rec["assets"] = {("aarch64" if gen2_only else "armv7"): {k: rec[k] for k in ("sha256", "size") if k in rec} | {"url": asset["browser_download_url"]}}
            if gen2_only:   # the one zip IS the Gen2 build: url/sha256/size stay it (schema-1 readers), gen2_only tells the clients not to offer it on Gen1
                rec["gen2"] = True
                rec["gen2_only"] = True
            pat64 = want.replace("armv7", "aarch64") if not devices or "aarch64" in e.get("builds", ()) else want
            # a pattern with no "armv7" in it has no aarch64 sibling (it would match the armv7 zip again)
            a64 = [x for x in rel.get("assets", []) if fnmatch.fnmatch(x["name"], pat64)] if pat64 != want and not gen2_only else []
            if len(a64) == 1:
                z64 = os.path.join(cache, "%s-%s.zip" % (e["id"], a64[0]["id"]))
                try:
                    err64, warn64, rec64, folder64 = checked(src, a64[0], cache, z64, expect_id=e["id"], expect_repo=rel.get("_repo", e["repo"]))
                    if only_escaped_meta(err64) and (fixed := repaired_asset(src, a64[0], z64, cache)):   # #1816, as for the armv7 zip
                        z64 = os.path.join(cache, "%s-%s.zip" % (e["id"], fixed["id"]))
                        err64, warn64, rec64, folder64 = checked(src, fixed, cache, z64, expect_id=e["id"], expect_repo=rel.get("_repo", e["repo"]))
                        if not err64:
                            repaired = repaired or {"url": a64[0]["browser_download_url"], "reason": REPAIRED_WHY}
                            a64 = [fixed]
                    # an addin's manifest has no "uid" (that's a VST plugin's concept, for save-file compatibility
                    # across generations); expect_id above already ties both zips to the same catalog entry
                    if not err64 and (rec64["manifest"]["arch"] != "aarch64" or rec64["version"] != rec["version"]
                                      or rec64["manifest"].get("uid") != rec["manifest"].get("uid")):
                        err64 = ["aarch64 zip is not arch aarch64 with the same version and uid as the armv7 zip"]
                    err64 = err64 or devices_mismatch(e, rec64["manifest"])
                except Exception as ex:
                    err64 = ["download/validate failed: %s" % ex]
                if err64:
                    failed.append(({"id": e["id"], "tag": tag, "error": "aarch64 asset: " + "; ".join(err64)}, pub))
                else:
                    rec["assets"]["aarch64"] = {k: rec64[k] for k in ("sha256", "size") if k in rec64} | {"url": a64[0]["browser_download_url"]}
                    rec["gen2"] = True
                    for f, r in rec64.get("flags", {}).items():
                        rec.setdefault("flags", {})["aarch64: " + f] = r
                    if "hooks" in rec64:
                        rec["hooks"] = sorted(set(rec.get("hooks", [])) | set(rec64["hooks"]))
                    if "chains" in rec64:   # passes calls on only when both builds do
                        rec["chains"] = rec.get("chains", True) and rec64["chains"]
            elif len(a64) > 1:
                failed.append(({"id": e["id"], "tag": tag, "error": "expected one asset matching %s, found %d" % (pat64, len(a64))}, pub))
            if repaired:
                rec["repaired"] = repaired
                warnings = warnings + ["repaired by the catalog: " + repaired["reason"]]
            rec.update({
                "url": asset["browser_download_url"],
                "date": (rel.get("published_at") or "")[:10],
                "channel": "beta" if rel.get("prerelease") else "stable",
                "notes": rel.get("body") or "",
                "yanked": "%s@%s" % (e["id"], rec["version"]) in yanked or "%s@%s" % (e["id"], "*") in yanked,
                "warnings": warnings,
                "downloads": asset.get("download_count", 0) + sum(a.get("download_count", 0) for a in a64),
            })
            if closed:
                # a flat list of categories for the card ("network", "runs programs", ...): shown to the user, not reviewed
                rec["flags"] = sorted({c for r in rec.get("flags", {}).values() for c in r}, key=list(catalog_check.RISKY_CALLS).index)
            rec["_published"] = pub
            rec["_tag"] = tag
            # dependencies and conflicts: the zip's manifest when it says, else the registry entry (a maintainer's fallback for releases
            # made before the field); "same" becomes this version. apply_dependencies() checks them against the whole catalog.
            m = rec["manifest"]
            rec["depends"] = [dict(zip(("id", "rules"), deps.resolve(d, rec["version"]))) for d in
                              (m["depends"] if "depends" in m else e.get("depends", []))]
            rec["conflicts"] = list(m["conflicts"] if "conflicts" in m else e.get("conflicts", []))
            rec["tested"] = [{k: t.get(k, "") for k in ("device", "firmware", "date")} for t in tested
                             if str(t["version"]).lstrip("v") == rec["version"]]
            # MPC OS 3.10.1: is every build an Akai plugin folder (plugin.json naming its .so)? Then the per-build zip's portable
            # folder copies straight into "VST2 Plugins" (used for the site's hand-copy download; the Plugin Manager installs every plugin).
            folders = {folder} | ({folder64} if "aarch64" in rec["assets"] and not gen2_only else set())
            if len(folders) == 1 and None not in folders:
                rec["vst2"] = {"folder": folders.pop()}
            # the release's Akai SDK-format zip (tools/sdk_zip.py), when it has one: one folder for every MPC
            sdk = [x for x in rel.get("assets", []) if fnmatch.fnmatch(x["name"], sdk_pattern(e))]
            if len(sdk) == 1 and rec.get("vst2"):
                zs = os.path.join(cache, "%s-%s.zip" % (e["id"], sdk[0]["id"]))
                try:
                    errs, sdk_size, sdk_sha = checked_sdk(src, sdk[0], cache, zs, rec["vst2"]["folder"])
                except Exception as ex:
                    errs = ["download failed: %s" % ex]
                if errs:
                    rec["warnings"] = rec["warnings"] + ["SDK zip not listed: " + "; ".join(errs)]
                else:
                    rec["assets"]["sdk"] = {"url": sdk[0]["browser_download_url"], "size": sdk_size, "sha256": sdk_sha}
            versions.append(rec)
        # A failing release is "superseded" when a release published after it passes and is not yanked: the catalog
        # already serves the fix, and an old tag can't be rebuilt, so it is history, not something to report.
        newest_good = max((v["_published"] for v in versions if not v["yanked"] and v.get("_published")), default="")
        for prob, pub in failed:
            prob["superseded"] = bool(newest_good and pub and pub < newest_good)
            problems.append(prob)
        for v in versions:
            v.pop("_published", None)
        versions.sort(key=lambda v: deps.key(v["version"]), reverse=True)
        versions = versions[:keep]
        item = {k: e[k] for k in ("id", "name", "author", "repo", "kind", "license", "summary") }
        if closed:
            item["source"] = "closed"
        if devices:
            item.update({k: e[k] for k in ("layout", "folder", "scripts")})
            if e.get("controller") is False:
                item["controller"] = False
        for k in ("screenshot", "homepage", "style", "role", "devices", "youtube", "tip", "min_os"):
            if e.get(k):
                item[k] = e[k]
        col = (collections or {}).get(e.get("collection"))
        if col and e["repo"].lower() in {col["repo"].lower()} | {r.lower() for r in col.get("repos", [])}:
            item["collection"] = e["collection"]
        item["tags"] = e.get("tags", [])
        item["source_available"] = bool(e.get("source_available"))
        item["distribution"] = e.get("distribution", "release")
        if build_yourself:
            for k in BUILD_YOURSELF_FIELDS:
                if k in e:
                    item[k] = json.loads(json.dumps(e[k]))   # a copy: the registry entry stays untouched
            item["build"].setdefault("needs", [])
        item["versions"] = versions
        raw = None
        if hasattr(src, "maintenance"):
            try:
                raw = src.maintenance(e["repo"])
                m = maintenance_of(raw, now or datetime.datetime.now(datetime.timezone.utc))
            except Exception:   # informational: a failed read only leaves the row out
                m = raw = None
            if m:
                item["maintenance"] = m
        item["_issues"] = raw
        derive(item, e, added)
        item["downloads"] = all_time
        plugins.append(item)
    plugins.sort(key=lambda p: p["name"].lower())
    if apply_dependencies(plugins, problems):   # some versions were hidden: latest, tier and the rest follow what is left
        by_id = {e["id"]: e for e in entries}
        for p in plugins:
            derive(p, by_id[p["id"]], added)
    for p in plugins:   # after apply_dependencies: the newest version clients will install
        latest = next((v for v in p["versions"] if v["version"] == p.get("latest")), None)
        if latest and "manifest" in latest and latest["manifest"].get("layout") is None:
            problems.append({"id": p["id"], "tag": "v" + latest["version"], "superseded": False,
                             "error": "the newest release uses the old /sdcard/vst layout (no portable folder): MPC plugin managers "
                                      "and Synths-folder scanners will not list it; re-release with the current tools/release.py"})
        for v in p["versions"]:
            v.pop("_tag", None)
    breakage = []   # 5b dry run: listed in breakage.json and the log, the tier is not changed
    when = now or datetime.datetime.now(datetime.timezone.utc)
    by_id = {e["id"]: e for e in entries}
    for p in plugins:
        raw = p.pop("_issues", None)
        if p["tier"] != "verified":
            continue
        tr = (lambda n, repo=p["repo"]: src.team_replied(repo, n)) if hasattr(src, "team_replied") else None
        try:
            b = breakage_of(by_id[p["id"]], p.get("latest"), raw, confirmed or {}, when, tr)
        except Exception as ex:
            b = {"version": p.get("latest"), "route": "error", "issues": [], "note": str(ex)}
        if b and b["route"] != "error":
            breakage.append(dict(b, id=p["id"]))
    hook_overlaps_of(plugins)
    catalog = {"schema": 1, "generated": (now or datetime.datetime.now(datetime.timezone.utc)).strftime("%Y-%m-%dT%H:%M:%SZ"),
               "attribution": ATTRIBUTION, "bar": BAR, "plugins": plugins}
    catalog_breakage[:] = breakage
    if collections:
        catalog["collections"] = collections_of(plugins, collections)
        listed = {m for c in catalog["collections"] for m in c["members"]}
        for p in plugins:   # a collection left with fewer than 2 built members is not listed: its members stand alone
            if p.get("collection") and p["id"] not in listed:
                del p["collection"]
    return catalog, problems


def devices_mismatch(e, m):
    """Why a release (its manifest m) doesn't fit its entry's layout, folder and scripts: a list, empty when it does."""
    if (m.get("layout") == "devices") != (e.get("layout") == "devices"):
        return ["the release's layout is %s: %s" % (m.get("layout"), "its entry belongs in catalog/devices/" if m.get("layout") == "devices"
                                                    else "an entry in catalog/devices/ takes a zip made by tools/release_devices.py")]
    if m.get("layout") != "devices":
        return []
    out = []
    if m["folder"] != e["folder"]:
        out.append("the release installs the folder %r, the registry entry says %r: an update would leave the old folder behind" % (m["folder"], e["folder"]))
    extra = [s for s in m["scripts"] if s not in e["scripts"]]
    if extra:
        out.append("the registry entry doesn't list the script %s: add it to \"scripts\", so a clash with another entry is found" % ", ".join(extra))
    return out


def derive(item, e, added=None):
    """The fields worked out from a plugin's listed versions: tier, latest, updated and the rest."""
    versions = item["versions"]
    item["tier"] = tier_of(e, versions)
    item["verified_on"] = verified_on(versions) if item["tier"] == "verified" else []
    item["bar_missing"] = bar_of(e, versions, item.get("maintenance"))
    item["featured"] = bool(e.get("featured")) and item["tier"] != "experimental"
    item["latest"] = next((v["version"] for v in versions if v["channel"] == "stable" and not v["yanked"]), None)
    item["latest_beta"] = next((v["version"] for v in versions if v["channel"] == "beta" and not v["yanked"]), None)
    item["updated"] = max((v["date"] for v in versions if not v["yanked"]), default="")
    # when the entry joined the catalog (the site's "Newest in catalog" sort and its New row): catalog/added.json completed from the
    # published catalog (added_with_previous), else the oldest release
    item["added"] = (added or {}).get(e["id"]) or min((v["date"] for v in versions if not v["yanked"] and v.get("date")), default="")


ARCHES = ("armv7", "aarch64")


def device_gap(dependent_devices, dependency):
    """Why a plugin limited to dependent_devices (registry "devices", [] = every MPC) can't have dependency (a registry entry or a built
    plugin) on every device it is offered on, or "" when it can: a dependency limited to some devices is only for dependents limited to
    those too (an MPC Sample addin can't be installed on a Live III, so nothing offered there may need it)."""
    only = dependency.get("devices") or []
    if not only or (dependent_devices and set(dependent_devices) <= set(only)):
        return ""
    return "%s is only for the %s" % (dependency["id"], " and ".join(DEVICES.get(d, d) for d in only))


def device_dependency_problems(entries):
    """(file, problem) for each registry dependency on an entry limited to devices the dependent isn't limited to."""
    by, out = {e["id"]: e for e in entries}, []
    for e in entries:
        for spec in e.get("depends") or []:
            try:
                did = deps.parse(spec)[0]
            except ValueError:
                continue   # check_entry reports it
            gap = device_gap(e.get("devices"), by[did]) if did in by else ""
            if gap:
                out.append(("%s.json" % e["id"], "depends on %s, but %s: limit this entry to those devices too (\"devices\")" % (did, gap)))
    return out


def apply_dependencies(plugins, problems):
    """Keep only what can be installed whole: a version is listed for a device generation (armv7, aarch64) only when every one of its
    dependencies has a listed, unyanked version in the catalog that meets its rules and has a build for that generation (a stable
    version needs a stable one). A version left with no generation is hidden; one that loses its Gen2 or Gen1 build keeps the other.
    Each dependency gets "pick": {arch: version}, the newest that fits, which the installers fetch when the device has none that fits.
    Repeated until nothing changes, since hiding one version can break another. Each hidden version or build is a problem (superseded
    when a newer version of the same plugin stays listed). -> True when anything was hidden."""
    by = {p["id"]: p for p in plugins}
    why = {}   # (plugin id, version) -> {arch: reason}
    absent = {}   # (plugin id, version) -> dependency ids not in the catalog at all
    changed, any_change = True, False
    while changed:
        changed = False
        for p in plugins:
            for v in list(p["versions"]):
                if v.get("yanked") or not v.get("depends") or "assets" not in v:
                    continue
                lost = {}
                for arch in [a for a in ARCHES if a in v["assets"]]:
                    for d in v["depends"]:
                        t = by.get(d["id"])
                        gap = device_gap(p.get("devices"), t) if t else ""
                        if gap:   # needs something only some devices can have, on devices that can't: not installable here
                            d.get("pick", {}).pop(arch, None)
                            lost[arch] = "needs %s, but %s" % (d["id"], gap)
                            break
                        fits = [w for w in (t["versions"] if t and t.get("distribution") == "release" else [])
                                if not w.get("yanked") and arch in (w.get("assets") or {}) and deps.satisfies(w["version"], d["rules"])
                                and (v["channel"] == "beta" or w["channel"] == "stable")]
                        if fits:
                            d.setdefault("pick", {})[arch] = max(fits, key=lambda w: deps.key(w["version"]))["version"]
                        else:
                            d.get("pick", {}).pop(arch, None)
                            if not t:
                                absent.setdefault((p["id"], v["version"]), set()).add(d["id"])
                            has = ", ".join(w["version"] for w in (t or {}).get("versions", []) if not w.get("yanked")) or "none"
                            lost[arch] = "needs %s%s, which the catalog doesn't list%s (listed: %s)" % (
                                d["id"], deps.text(d["rules"]), "" if arch == "armv7" else " for Gen2", has if t else "not in the catalog")
                            break
                if not lost:
                    continue
                changed = any_change = True
                why[(p["id"], v["version"])] = dict(why.get((p["id"], v["version"]), {}), **lost)
                left = [a for a in ARCHES if a in v["assets"] and a not in lost]
                if not left:
                    p["versions"].remove(v)
                elif "aarch64" in lost:
                    del v["assets"]["aarch64"]
                    v["gen2"] = False
                else:   # only the Gen2 build is installable: it becomes the version's one zip (as a Gen2-only release)
                    del v["assets"]["armv7"]
                    v.update({k: v["assets"]["aarch64"][k] for k in ("url", "sha256", "size") if k in v["assets"]["aarch64"]})
                    v["gen2"] = v["gen2_only"] = True
                v["_lost"] = sorted(set(v.get("_lost", [])) | set(lost))
                p.setdefault("_hidden", {})[v["version"]] = (v, left)
    for p in plugins:
        for ver, (v, left) in sorted(p.pop("_hidden", {}).items()):
            reasons = why[(p["id"], ver)]
            newer = any(not w.get("yanked") and deps.key(w["version"]) > deps.key(ver) for w in p["versions"])
            what = "hidden" if not left else "%s build hidden" % ("Gen2" if "aarch64" in reasons else "Gen1")
            problems.append({"id": p["id"], "tag": v.get("_tag") or "v" + ver, "superseded": newer,
                             "error": "%s: %s" % (what, "; ".join(sorted(set(reasons.values())))),
                             "absent": sorted(absent.get((p["id"], ver), ()))})
            v.pop("_lost", None)
    return any_change


def drop_clashes(closed_catalog, open_catalog, entries, problems, added=None):
    """Hide a closed-source version whose plugin folder or uid is one an open plugin (or an earlier closed one) already uses: the
    installer would put it over that plugin, and no source review stands behind it."""
    folders, uids = {}, {}

    def keys(v):
        m = v.get("manifest") or {}
        return str(m.get("skin") or "").lower(), str(m.get("uid") or "").lower()

    for p in open_catalog["plugins"]:
        for v in p["versions"]:
            folder, uid = keys(v)
            if folder:
                folders.setdefault(folder, p["id"])
            if uid:
                uids.setdefault(uid, p["id"])
    by_id = {e["id"]: e for e in entries}
    for p in closed_catalog["plugins"]:
        keep = []
        for v in p["versions"]:
            folder, uid = keys(v)
            other = folders.get(folder) or uids.get(uid)
            if other and other != p["id"]:
                what = "plugin folder %r" % v["manifest"]["skin"] if folders.get(folder) == other else "uid %s" % uid
                problems.append({"id": p["id"], "tag": "v" + v["version"], "superseded": False,
                                 "error": "hidden: its %s is the one %s uses" % (what, other)})
                continue
            keep.append(v)
            folders.setdefault(folder, p["id"])
            uids.setdefault(uid, p["id"])
        if len(keep) != len(p["versions"]):
            p["versions"] = keep
            derive(p, by_id[p["id"]], added)


def feed_previous(where, feed):
    """The published feed (catalog-closed.json, catalog-devices.json) next to the published catalog.json (--previous), or None."""
    return re.sub(r"catalog\.json$", feed, where) if where and where.endswith("catalog.json") else None


def vst2_folder(zpath):
    """MPC OS 3.10.1 readiness of one release zip: the portable folder's name if it has a plugin.json naming a .so that is in the
    folder (Akai's plugin folder format, docs/CATALOG.md "MPC OS 3.10.1"), else None."""
    try:
        with zipfile.ZipFile(zpath) as z:
            names = set(z.namelist())
            pjs = [n for n in names if n.count("/") == 3 and n.split("/")[1] == "portable" and n.endswith("/plugin.json")]
            if len(pjs) != 1:
                return None
            pre = pjs[0][: -len("plugin.json")]
            pj = json.loads(z.read(pjs[0]))
            files = [pj[k] for k in ("file32", "file64", "file") if isinstance(pj.get(k), str)]
            if not files or any(f.startswith("/") or ".." in f.split("/") or pre + f not in names for f in files):
                return None
            return pre.split("/")[2]
    except (zipfile.BadZipFile, ValueError, KeyError, OSError):
        return None


def sdk_check(zpath, folder):
    """Errors in an SDK-format zip (tools/sdk_zip.py) that should hold one folder named folder, with binaries for its builds."""
    try:
        with zipfile.ZipFile(zpath) as z:
            names = set(z.namelist())
            tops = {n.split("/")[0] for n in names}
            if tops != {folder}:
                return ["the SDK zip should hold only %r, it holds %s" % (folder, sorted(tops)[:3])]
            pj = json.loads(z.read(folder + "/plugin.json"))
            bins = [pj[k] for k in ("file32", "file64") if isinstance(pj.get(k), str)]
            if not bins or any(folder + "/" + b not in names for b in bins):
                return ["the SDK zip's plugin.json names binaries that are not in it"]
            if folder + "/version.xml" in names:
                problem = catalog_check.uiversion_problem(z.read(folder + "/version.xml"))
                if problem:
                    return ["the SDK zip: " + problem]
    except (zipfile.BadZipFile, ValueError, KeyError, OSError) as ex:
        return ["the SDK zip can't be read: %s" % ex]
    return []


def tag_prefix(tag):
    """The part of a tag before its version: "desktop-" for "desktop-v0.5.2", "" for "v1.0.0". A literal "v" starts the version, so
    "8x8-vst-v1.0.0" gives "8x8-vst-" and not "" (a name that starts with a digit is not a version). Without a "v", the first number."""
    tag = tag or ""
    m = re.search(r"v\d+(\.\d+)*.*$", tag)
    return tag[:m.start()] if m else re.sub(r"\d+(\.\d+)*.*$", "", tag)




def asset_hint(e, rel):
    """For "found 0": what the release does carry, a pattern that would match its armv7 zip, and the repo's current name when the
    API answered under another one (a renamed repo). Makes the nightly issue say how to fix the entry (#1319: a plugin renamed
    from PROPHETIC 6 to PROBLEM 6 failed every release with only "found 0")."""
    zips = sorted(a["name"] for a in rel.get("assets", []) if a.get("name", "").endswith(".zip"))
    out = []
    if zips:
        out.append("the release has %s" % ", ".join(zips[:6]) + (" and %d more" % (len(zips) - 6) if len(zips) > 6 else ""))
        arm = [z for z in zips if z.endswith("-mpc-armv7.zip")]
        ver = re.escape(str(rel.get("tag_name") or "").lstrip("v")) if rel.get("tag_name") else None
        if len(arm) == 1 and ver and re.search(ver, arm[0]):
            out.append('"asset_pattern": "%s" would match it' % re.sub(ver, "*", arm[0], count=1))
    else:
        out.append("the release has no .zip assets")
    m = re.search(r"/repos/([^/]+/[^/]+)/releases/", rel.get("url") or "")
    if m and m.group(1).lower() != rel.get("_repo", e["repo"]).lower():
        out.append('the repo now answers as %s: update "repo"' % m.group(1))
    return " (" + "; ".join(out) + ")"

def hook_overlaps_of(plugins):
    """[{ids, versions, symbols, unchained}] for each pair of addins whose newest versions (stable, else beta) define the same functions
    while at least one of them shows no sign of passing calls on (catalog_check.passes_calls_on): in LD_PRELOAD the first definition wins,
    so the other addin would never see those calls. Two addins that both pass calls on work together and are not listed. Each addin item
    gets shares_hooks [{id, name, symbols, unchained}] (docs/CATALOG.md, "Addins that hook the same calls")."""
    shown = []
    for p in plugins:
        if p["kind"] != "addin":
            continue
        p["shares_hooks"] = []
        v = next((v for want in (p.get("latest"), p.get("latest_beta")) for v in p["versions"] if want and v["version"] == want), None)
        if v and v.get("hooks"):
            shown.append((p, v))
    out = []
    for i, (a, va) in enumerate(shown):
        for b, vb in shown[i + 1:]:
            both = sorted(set(va["hooks"]) & set(vb["hooks"]))
            unchained = [p["id"] for p, v in ((a, va), (b, vb)) if not v.get("chains", True)]   # records before the field: no noise
            if both and unchained:
                a["shares_hooks"].append({"id": b["id"], "name": b["name"], "symbols": both, "unchained": unchained})
                b["shares_hooks"].append({"id": a["id"], "name": a["name"], "symbols": both, "unchained": unchained})
                out.append({"ids": [a["id"], b["id"]], "versions": [va["version"], vb["version"]], "symbols": both, "unchained": unchained})
    return out


def flagged_of(catalog, entries=()):
    """[{id, version, flags}] for each plugin whose newest stable version imports risky calls (catalog_check.RISKY_CALLS),
    less the categories its registry entry lists in flags_reviewed (a maintainer looked: e.g. a remote-control plugin's network)."""
    reviewed = {e["id"]: set(e.get("flags_reviewed", [])) for e in entries}
    out = []
    for p in catalog["plugins"]:
        v = next((v for v in p["versions"] if v["version"] == p.get("latest")), None)
        if not v or not v.get("flags"):
            continue
        flags = {f: {c: n for c, n in r.items() if c not in reviewed.get(p["id"], ())} for f, r in v["flags"].items()}
        flags = {f: r for f, r in flags.items() if r}
        if flags:
            out.append({"id": p["id"], "version": v["version"], "flags": flags})
    return out


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--registry", default="catalog/plugins")
    ap.add_argument("--out", default="catalog/dist")
    ap.add_argument("--cache", default="catalog/.cache")
    ap.add_argument("--yanked", default="catalog/yanked.json")
    ap.add_argument("--added", default="catalog/added.json")
    ap.add_argument("--confirmed", default="catalog/confirmed.json", help="{\"<id>@<version>\": \"why\"}: breakage a catalog maintainer reproduced")
    ap.add_argument("--closed", default=None, help="closed-source entries (default: closed/ next to --registry); written to catalog-closed.json, never to catalog.json")
    ap.add_argument("--devices", default=None, help="devices addin entries (default: devices/ next to --registry); written to catalog-devices.json, never to catalog.json")
    ap.add_argument("--collections", default=None, help="collection files (default: collections/ next to --registry)")
    ap.add_argument("--listings", default=None, help="Other sources listings (default: listings/ next to --registry); written to listings.json, never to catalog.json")
    ap.add_argument("--keep", type=int, default=10)
    ap.add_argument("--previous", default=None, metavar="PATH_OR_URL",
                    help="the published catalog.json: a tested.json that can't be read (server error) keeps its results from it")
    ap.add_argument("--check-registry", action="store_true")
    ap.add_argument("--require-portable", metavar="ID", nargs="+",
                    help="validate only these entries' releases and fail when a newest release is of the old layout (PR check for new listings)")
    a = ap.parse_args()
    entries, reg_problems = load_registry(a.registry)
    closed_dir = a.closed or os.path.join(os.path.dirname(os.path.normpath(a.registry)), "closed")
    closed, closed_problems = load_closed(closed_dir, entries)
    reg_problems += closed_problems
    cat_dir = os.path.dirname(os.path.normpath(a.registry))
    devices, devices_problems = load_devices(a.devices or os.path.join(cat_dir, "devices"), entries + closed, os.path.join(cat_dir, "controllers.json"))
    reg_problems += devices_problems
    all_ids = {e["id"] for e in entries + closed + devices}
    added, added_problems = load_added(a.added)
    coll_dir = a.collections or os.path.join(os.path.dirname(os.path.normpath(a.registry)), "collections")
    collections, coll_problems = load_collections(coll_dir, entries, a.registry)
    reg_problems += coll_problems
    listings, listing_problems = catalog_listings.load_listings(a.listings or os.path.join(os.path.dirname(os.path.normpath(a.registry)), "listings"),
                                                                all_ids)
    reg_problems += listing_problems
    if a.check_registry:
        reg_problems += stray_files(os.path.dirname(os.path.normpath(a.registry))) + added_problems
        reg_problems += [(a.added, "%r is not a registry entry" % k) for k in sorted(added) if k not in all_ids]
        reg_problems += device_dependency_problems(entries)
    for f, m in reg_problems:
        print("error: %s: %s" % (f, m), file=sys.stderr)
    if a.check_registry:
        print("%d entries, %d closed-source, %d devices addins, %d collections, %d listings, %d problems" % (
            len(entries), len(closed), len(devices), len(collections), len(listings), len(reg_problems)))
        sys.exit(1 if reg_problems else 0)
    yanked = set(json.load(open(a.yanked, encoding="utf-8"))) if os.path.exists(a.yanked) else set()
    if a.require_portable:
        # The plugins they depend on are built too (not judged), so a dependency isn't "missing" just because only these were built.
        by_id, ids = {e["id"]: e for e in entries}, set(a.require_portable)
        while True:
            sel = [e for e in entries if e["id"] in ids]
            catalog, problems = build(sel, GitHub(os.environ.get("GITHUB_TOKEN")), a.cache, yanked, a.keep, require_portable=set(a.require_portable), added=added, collections=collections,
                                 all_entries=entries)
            more = {d for p in problems for d in p.get("absent", ())} & set(by_id) - ids
            if not more:
                break
            ids |= more
        picked = [e for e in closed if e["id"] in a.require_portable]
        if picked:   # a new or changed closed-source entry: its release must convert and pass the same checks
            ccat, cproblems = build(picked, GitHub(os.environ.get("GITHUB_TOKEN")), a.cache, yanked, a.keep, added=added,
                                    all_entries=closed)   # a repo shared with closed entries not under review is judged as shared
            drop_clashes(ccat, catalog, picked, cproblems, added)
            cproblems += [{"id": p["id"], "tag": None, "error": "no release could be listed"} for p in ccat["plugins"] if not p["versions"]]
            problems += cproblems
        dpicked = [e for e in devices if e["id"] in a.require_portable]
        if dpicked:   # a new or changed devices addin: its release must pass the same checks
            dcat, dproblems = build(dpicked, GitHub(os.environ.get("GITHUB_TOKEN")), a.cache, yanked, a.keep, added=added, all_entries=devices)
            problems += dproblems + [{"id": p["id"], "tag": None, "error": "no release could be listed"} for p in dcat["plugins"] if not p["versions"]]
        bad = [p for p in problems if not p.get("superseded") and p["id"] in a.require_portable]
        for p in bad:
            print("error: %(id)s %(tag)s: %(error)s" % p, file=sys.stderr)
        print("%d entries checked for the portable layout (%d more built for their dependencies), %d problems"
              % (len(a.require_portable), len(sel) - len(a.require_portable) + len(picked) + len(dpicked), len(bad)))
        sys.exit(1 if bad or reg_problems else 0)
    confirmed = json.load(open(a.confirmed, encoding="utf-8")) if os.path.exists(a.confirmed) else {}
    previous = load_previous(a.previous)
    added = added_with_previous(added, previous, entries)
    catalog, problems = build(entries, GitHub(os.environ.get("GITHUB_TOKEN")), a.cache, yanked, a.keep, added=added, collections=collections,
                              confirmed=confirmed, previous=previous)
    breakage = list(catalog_breakage)
    # closed-source entries: a second build into their own feed, which only clients with the badge and the warning read
    cprevious = load_previous(feed_previous(a.previous, "catalog-closed.json")) if closed else {}
    closed_catalog, cproblems = build(closed, GitHub(os.environ.get("GITHUB_TOKEN")), a.cache, yanked, a.keep,
                                      added=added_with_previous(added, cprevious, closed), confirmed=confirmed, previous=cprevious)
    drop_clashes(closed_catalog, catalog, closed, cproblems, added)
    problems += cproblems
    breakage += catalog_breakage
    # devices addins: their own feed too, which only clients that can install the layout read
    dprevious = load_previous(feed_previous(a.previous, "catalog-devices.json")) if devices else {}
    devices_catalog, dproblems = build(devices, GitHub(os.environ.get("GITHUB_TOKEN")), a.cache, yanked, a.keep,
                                       added=added_with_previous(added, dprevious, devices), confirmed=confirmed, previous=dprevious)
    problems += dproblems
    breakage += catalog_breakage
    os.makedirs(a.out, exist_ok=True)
    json.dump(catalog, open(os.path.join(a.out, "catalog.json"), "w", encoding="utf-8"), indent=1)
    json.dump(closed_catalog, open(os.path.join(a.out, "catalog-closed.json"), "w", encoding="utf-8"), indent=1)
    json.dump(devices_catalog, open(os.path.join(a.out, "catalog-devices.json"), "w", encoding="utf-8"), indent=1)
    json.dump(problems, open(os.path.join(a.out, "problems.json"), "w", encoding="utf-8"), indent=1)
    catalog_listings.write_listings(listings, a.out)   # its own file: catalog.json never carries a listing
    # converted SDK zips to upload to <SDK_CONVERTED_REPO> release <SDK_CONVERTED_TAG> before the catalog is published (catalog.yml)
    open(os.path.join(a.out, "sdk-converted.txt"), "w", encoding="utf-8").write("".join(p + "\n" for p in SDK_PENDING))
    # repaired zips to upload to the same repo's release REPAIRED_TAG (catalog.yml)
    open(os.path.join(a.out, "repaired.txt"), "w", encoding="utf-8").write("".join(p + "\n" for p in REPAIRED_PENDING))
    flagged = flagged_of(catalog, entries) + flagged_of(devices_catalog, devices)
    json.dump(flagged, open(os.path.join(a.out, "flags.json"), "w", encoding="utf-8"), indent=1)
    overlaps = hook_overlaps_of(catalog["plugins"])
    json.dump(overlaps, open(os.path.join(a.out, "overlaps.json"), "w", encoding="utf-8"), indent=1)
    json.dump(breakage, open(os.path.join(a.out, "breakage.json"), "w", encoding="utf-8"), indent=1)
    for b in breakage:
        print("dry run, would drop to Listed: %s %s (%s%s; issues %s)" % (b["id"], b["version"], b["route"],
              ", %d people on %s MPC OS %s" % (b["people"], b["device"], b["os"]) if b["route"] == "reports" else "",
              ", ".join("#%d" % n for n in b["issues"]) or b.get("note", "")))
    for o in overlaps:
        print("addins hook the same calls, %s may not pass them on: %s %s and %s %s: %s" % (" and ".join(o["unchained"]), o["ids"][0], o["versions"][0],
              o["ids"][1], o["versions"][1], ", ".join(o["symbols"])))
    for fl in flagged:
        for f, r in fl["flags"].items():
            print("flagged for review: %s %s: %s calls %s" % (fl["id"], fl["version"], f,
                  "; ".join("%s (%s)" % (c, ", ".join(v)) for c, v in r.items())))
    for p in problems:
        print("problem: %(id)s %(tag)s: %(error)s" % p, file=sys.stderr)
    miss = {}
    for pl in catalog["plugins"]:
        for k in pl["bar_missing"]:
            miss[k] = miss.get(k, 0) + 1
    print("quality bar, plugins still missing: " + (", ".join("%s %d" % kv for kv in sorted(miss.items())) or "none"))
    print("%d plugins, %d collections, %d versions, %d problems" % (len(catalog["plugins"]), len(catalog.get("collections", [])),
          sum(len(p["versions"]) for p in catalog["plugins"]), len(problems)))
    print("%d closed-source plugins (catalog-closed.json)" % len(closed_catalog["plugins"]))
    print("%d devices addins (catalog-devices.json)" % len(devices_catalog["plugins"]))
    sys.exit(1 if reg_problems else 0)


if __name__ == "__main__":
    main()
