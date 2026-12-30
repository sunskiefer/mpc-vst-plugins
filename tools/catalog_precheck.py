#!/usr/bin/env python3
"""Mechanical pre-check of a catalog PR, as one Markdown comment (docs/CATALOG_REVIEW.md, "Automated pre-check").

  python3 tools/catalog_precheck.py --base BASE --head HEAD [--out report.md] [--body pr-body.txt] [--registry-check]

BASE and HEAD are git refs of the checkout it runs in (HEAD fetched, never checked out). The report covers what a reviewer
used to do by hand for each added or changed entry in catalog/plugins/ (the Apps, Controllers, Companion apps and closed-source
shelves are tools/shelf_precheck.py, reported in the same comment):
  - the tier (docs/CATALOG_REVIEW.md, "Who decides what") and any trust field or non-catalog file the PR touches;
  - the entry's own rules (catalog_build.check_entry), plain-ASCII summary;
  - the screenshot: a raw.githubusercontent.com URL pinned to a tag or commit, in the plugin's own repo, that loads as an image;
  - the newest release's zips: SHA-256, `catalog_check.py --catalog` (errors and warnings, run with these tools), files that
    look like ROMs or samples, the licence text in the zip against `license`;
    a newest release with no asset matching the pattern is a FAIL (the build judges it), and the repo's new name after a rename a CHECK;
  - a thumbnail of the screenshot (the pinned raw URL as an <img>, GitHub's image proxy fetches it) and an OCR pass over it
    (tesseract when installed, else skipped with a note): manufacturer names in the image text are a CHECK row. Logos drawn as
    pictures are not read by OCR, so the "open it" point for a person stays;
  - a "Tested on" claim in the summary against the plugin repo's tested.json (a record with the entry's id).
--registry-check also runs `catalog_build.py --check-registry` (these tools) on the PR's catalog/ files, copied out of git blobs
into a temp directory. What it leaves to a person is listed at the end: names and branding, licence doubt, GPL source, trust fields.

Safe to run on a fork's PR: it reads the PR's files only through `git show` (a symlink or a non-regular file is skipped), parses
them as JSON, and never executes anything from the PR or from a downloaded zip (zips are read with zipfile and catalog_check).
It always exits 0 once the report is written: it informs, it does not gate. Standard library only.
"""
import argparse
import fnmatch
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import urllib.error
import urllib.request
import zipfile

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import catalog_build  # noqa: E402
import catalog_check  # noqa: E402
import catalog_quality as quality  # noqa: E402
import tag_map  # noqa: E402

MARK = "<!-- catalog-precheck -->"
LIGHT = {"style", "tags", "summary", "screenshot", "tip"}   # fields a tier 1 update may change
TRUST = ("featured", "tier", "depends", "conflicts", "devices", "retire", "flags_reviewed", "previous_repos")   # tier 3
TRUST_FILES = {"downloads.json", "yanked.json", "confirmed.json", "added.json", "patches.json"}   # maintainers only
BRANCHES = {"main", "master", "head", "develop", "dev", "trunk"}
SUSPECT = (".rom", ".bin", ".eprom", ".mid", ".midi", ".sf2", ".syx", ".wav", ".aif", ".aiff", ".flac")
MAX_ZIP = 120 << 20        # bytes: a larger release zip is listed, not downloaded
MAX_RELEASE_CHECKS = 8     # entries whose release is downloaded per run; the rest say so
TESTED_CLAIM = re.compile(r"\b(tested|verified)\s+(on|with)\b", re.I)
RAW = re.compile(r"https://raw\.githubusercontent\.com/([^/]+)/([^/]+)/([^/]+)/(.+)")
HEX = re.compile(r"[0-9a-f]{7,40}")
SHA = re.compile(r"\b[0-9a-f]{64}\b")
IMG_MAGIC = (b"\x89PNG\r\n\x1a\n", b"\xff\xd8\xff", b"GIF8", b"RIFF")   # PNG, JPEG, GIF, WebP
MAX_IMAGE = 20 << 20
THUMB_URL = re.compile(r"https://raw\.githubusercontent\.com/[A-Za-z0-9._-]+/[A-Za-z0-9._-]+/[A-Za-z0-9._/-]+")   # safe to put in markup
# Manufacturer names (and a few model marks that name one) a plugin's screenshot should not show (docs/CATALOG_REVIEW.md items 4, 10)
BRANDS = ("Roland", "Korg", "Akai", "Moog", "Novation", "Boss", "Yamaha", "Casio", "Arturia", "Behringer", "Sequential",
          "Oberheim", "Elektron", "Native Instruments", "Waldorf", "Nord", "Clavia", "Fender", "Steinberg", "Ensoniq",
          "Kurzweil", "Alesis", "Teenage Engineering", "Dave Smith", "Fairlight", "Mellotron", "Hammond", "Linn",
          "Minimoog", "Prophet", "Juno", "Jupiter", "TR-808", "TR-909", "TB-303", "SH-101", "DX7", "Fairlight", "Ableton", "Pioneer")
BRAND_RE = re.compile(r"(?<![a-z0-9])(" + "|".join(re.escape(b.lower()) for b in sorted(set(BRANDS), key=len, reverse=True)) + r")(?![a-z0-9])")
PASS, NOTE, CHECK, FAIL = "pass", "note", "CHECK", "FAIL"
ICON = {PASS: "✅", NOTE: "ℹ️", CHECK: "⚠️", FAIL: "❌"}


# ---------------------------------------------------------------- git (the PR is data: read through blobs only)
def git(*args):
    r = subprocess.run(["git"] + list(args), capture_output=True, text=True)
    return r.stdout if r.returncode == 0 else None


def read_blob(ref, path):
    """The text of a regular file at ref:path, or None: missing, a symlink, a submodule or not UTF-8."""
    ls = git("ls-tree", ref, "--", path)
    if not ls:
        return None
    mode = ls.split()[0]
    if mode not in ("100644", "100755"):
        return None
    out = subprocess.run(["git", "cat-file", "blob", ref + ":" + path], capture_output=True)
    if out.returncode != 0:
        return None
    try:
        return out.stdout.decode("utf-8")
    except UnicodeDecodeError:
        return None


def diff_files(base, head):
    """[(status, path)] this PR changes (three-dot: the PR's own changes, not what main gained since)."""
    out = git("diff", "--name-status", "--no-renames", base + "..." + head)
    if out is None:
        out = git("diff", "--name-status", "--no-renames", base, head) or ""
    rows = []
    for line in out.splitlines():
        parts = line.split("\t")
        if len(parts) == 2:
            rows.append((parts[0][0], parts[1]))
    return rows


def registry_check(head):
    """The output of `catalog_build.py --check-registry` on head's catalog/ (regular files only), run with these tools."""
    root = tempfile.mkdtemp(prefix="precheck-catalog-")
    names = git("ls-tree", "-r", "--name-only", head, "--", "catalog") or ""
    for path in names.splitlines():
        if ".." in path.split("/") or not path.startswith("catalog/"):
            continue
        text = read_blob(head, path)
        if text is None:
            continue
        dest = os.path.join(root, path)
        os.makedirs(os.path.dirname(dest), exist_ok=True)
        with open(dest, "w", encoding="utf-8") as f:
            f.write(text)
    c = os.path.join(root, "catalog")
    r = subprocess.run([sys.executable, os.path.join(HERE, "catalog_build.py"), "--check-registry",
                        "--registry", os.path.join(c, "plugins"), "--collections", os.path.join(c, "collections"),
                        "--listings", os.path.join(c, "listings"), "--yanked", os.path.join(c, "yanked.json"),
                        "--added", os.path.join(c, "added.json"), "--confirmed", os.path.join(c, "confirmed.json")],
                       capture_output=True, text=True, cwd=root)
    return ((r.stderr + r.stdout).replace(root, "<PR>").strip() or "no output") + ("" if r.returncode == 0 else "\n(exit %d)" % r.returncode)


def repo_entry_count(head, repo):
    """How many registry entries at head name this repo (a repo with several needs "id" in its tested.json)."""
    out = git("grep", "-l", "-i", "-E", r'"repo"[[:space:]]*:[[:space:]]*"%s"' % re.escape(repo), head, "--", "catalog/plugins")
    return len([l for l in (out or "").splitlines() if l.strip()]) or 1


# ---------------------------------------------------------------- pure checks
def tier_of_change(old, new):
    """(tier, why) for one entry: 2 new entry, 1 only light fields changed, 3 a trust field or the owner changed, 2 other."""
    if old is None:
        return 2, "new entry"
    keys = sorted(k for k in set(old) | set(new) if old.get(k) != new.get(k))
    if not keys:
        return 1, "no change"
    trust = [k for k in keys if k in TRUST or k in ("repo", "author") or (k == "collection")]
    if trust:
        return 3, "changes " + ", ".join(trust) + ": a maintainer decides"
    if set(keys) <= LIGHT:
        return 1, "entry update (" + ", ".join(keys) + ")"
    return 2, "changes " + ", ".join(k for k in keys if k not in LIGHT) + " (release re-checked)"


def screenshot_rows(e, tag_names, probe, own_repos):
    """Rows for the entry's screenshot. tag_names: set of tags of the URL's repo, or None when they could not be read."""
    url = e.get("screenshot")
    if not url:
        return [(NOTE, "no `screenshot` (optional; the card and the Plugin Manager show it)")]
    m = RAW.fullmatch(url)
    rows = []
    if not m:
        rows.append((CHECK, "screenshot is not a `raw.githubusercontent.com` URL pinned to a tag or commit"))
    else:
        owner, repo, ref, _path = m.groups()
        if ref == "refs" and _path.startswith(("heads/", "tags/")):
            ref = _path.split("/")[1]
            kind_branch = _path.startswith("heads/")
        else:
            kind_branch = False
        if kind_branch or ref.lower() in BRANCHES:
            rows.append((FAIL, "screenshot is pinned to the branch `%s`: the image can change under the card; pin it to a tag or commit" % ref))
        elif HEX.fullmatch(ref):
            rows.append((PASS if len(ref) == 40 else NOTE,
                         "screenshot pinned to commit `%s`" % ref[:12] + ("" if len(ref) == 40 else " (a short SHA: the full 40 characters cannot become ambiguous)")))
        elif tag_names is not None and ref in tag_names:
            rows.append((PASS, "screenshot pinned to tag `%s`" % ref))
        elif tag_names is None:
            rows.append((CHECK, "screenshot ref `%s`: could not list the repo's tags to confirm it is a tag" % ref))
        else:
            rows.append((CHECK, "screenshot ref `%s` is not a tag of `%s/%s`: pin it to a tag or a commit" % (ref, owner, repo)))
        if ("%s/%s" % (owner, repo)).lower() not in own_repos:
            rows.append((CHECK, "screenshot is from `%s/%s`, not this entry's repo: check it is the author's own image" % (owner, repo)))
    status, ctype, size, dims = probe(url)
    if status != 200:
        rows.append((FAIL, "screenshot does not load (HTTP %s)" % status))
    elif not (ctype or "").startswith("image/"):
        rows.append((FAIL, "screenshot is `%s`, not an image" % ctype))
    else:
        rows.append((PASS, "screenshot loads (%s%s, %d KiB): **open it** and check it shows the plugin's MPC page and no manufacturer logo"
                     % (ctype, ", %dx%d" % dims if dims else "", size // 1024)))
    return rows


def license_families(text):
    """The licence families a licence text is: GPL, LGPL, AGPL, MIT, Apache, BSD, MPL (a set)."""
    t = " ".join(text.split())
    fam = set()
    # The GNU licences name each other in their bodies (GPL v3 section 13 is "Use with the GNU Affero General Public License";
    # the LGPL and AGPL refer to the GPL), so the title that comes first in the file decides, not any mention.
    gnu = [(m.start(), name) for name, pat in (("AGPL", r"GNU AFFERO GENERAL PUBLIC LICENSE"),
                                              ("LGPL", r"GNU (?:LESSER|LIBRARY) GENERAL PUBLIC LICENSE"),
                                              ("GPL", r"GNU GENERAL PUBLIC LICENSE"))
           for m in [re.search(pat, t, re.I)] if m]
    if gnu:
        fam.add(min(gnu)[1])
    if "Permission is hereby granted, free of charge" in t:
        fam.add("MIT")
    if re.search(r"Apache License", t):
        fam.add("Apache")
    if "Redistribution and use in source and binary forms" in t:
        fam.add("BSD")
    if "Mozilla Public License" in t:
        fam.add("MPL")
    return fam


def spdx_families(lic):
    """The families named by an SPDX expression ("MIT AND GPL-3.0-only" -> {MIT, GPL})."""
    out = set()
    for tok in re.split(r"[\s()]+", lic):
        if tok in ("", "AND", "OR", "WITH"):
            continue
        for name in ("AGPL", "LGPL", "GPL", "MIT", "Apache", "BSD", "MPL"):
            if tok.startswith(name):
                out.add(name)
                break
    return out


def zip_scan(zpath):
    """{licences: {name: families}, suspicious: [names], skins: n} of a release zip, read without extracting."""
    lic, sus, skins = {}, [], 0
    with zipfile.ZipFile(zpath) as zf:
        for info in zf.infolist():
            if info.is_dir():
                continue
            name, base = info.filename, os.path.basename(info.filename)
            low = base.lower()
            if low.startswith(("license", "licence", "copying", "notice")) and info.file_size < (1 << 20):
                lic[name] = license_families(zf.read(name).decode("utf-8", "replace"))
            if low.endswith(SUSPECT):
                sus.append(name)
            if "/Plugin Skins/" in "/" + name and low.endswith(".json"):
                skins += 1
    return {"licences": lic, "suspicious": sus, "skins": skins}


def licence_rows(e, scan):
    rows = []
    want = spdx_families(e["license"])
    have = set()
    for fams in scan["licences"].values():
        have |= fams
    names = ", ".join(sorted(os.path.basename(n) for n in scan["licences"])) or "none"
    copyleft = bool(want & {"GPL", "LGPL", "AGPL"})
    if not scan["licences"]:
        rows.append((CHECK if copyleft else NOTE, "the zip carries no licence text (%s): the licence should travel with the binary%s"
                     % (e["license"], "; it is required for a GPL or LGPL plugin" if copyleft else "")))
    elif want and not (want & have):
        rows.append((CHECK, "`license` is %s but the licence text in the zip reads as %s (files: %s)"
                     % (e["license"], "/".join(sorted(have)) or "unrecognised", names)))
    else:
        rows.append((PASS, "licence text in the zip (%s) is consistent with `license` %s" % (names, e["license"])))
    return rows


def tested_rows(e, records, repo_entries):
    claim = bool(TESTED_CLAIM.search(e.get("summary", "")))
    mine = [r for r in records if isinstance(r, dict) and (r.get("id") == e["id"] or ("id" not in r and repo_entries == 1))]
    rows = []
    if claim and not mine:
        rows.append((CHECK, "the summary claims testing, but `tested.json` has no record for `%s`%s"
                     % (e["id"], " (this repo has %d entries, so each record needs an `\"id\"`)" % repo_entries if repo_entries > 1 else "")))
    elif claim:
        rows.append((PASS, "summary's testing claim has a `tested.json` record (%s)"
                     % "; ".join("%s %s" % (r.get("device", "?"), r.get("version", "?")) for r in mine[:3])))
    elif mine:
        rows.append((NOTE, "`tested.json` has %d record(s) for this entry (it lists as Verified once the newest release is covered)" % len(mine)))
    if repo_entries > 1 and any(isinstance(r, dict) and "id" not in r for r in records):
        rows.append((NOTE, "some `tested.json` records have no `\"id\"`: in a repo with several entries they count for none of them"))
    return rows


# ---------------------------------------------------------------- thumbnail and OCR (the fetch and the OCR are injected in tests)
def thumbnail_md(url):
    """An <img> of the screenshot for the comment, or "" unless the URL is a plain raw.githubusercontent.com one (no quote,
    space, bracket or parenthesis can reach the markup)."""
    if not isinstance(url, str) or not THUMB_URL.fullmatch(url) or not RAW.fullmatch(url):
        return ""
    return '<a href="%s"><img src="%s" width="320" alt="screenshot"></a>' % (url, url)


def brand_hits(text):
    """Sorted manufacturer names (as in BRANDS) found as whole words in OCR text, case-insensitive."""
    found = {m.group(1) for m in BRAND_RE.finditer((text or "").lower())}
    return sorted(b for b in set(BRANDS) if b.lower() in found)


def ocr_rows(data, ocr):
    """Rows for the OCR pass over image bytes. ocr(bytes) -> text, or None when OCR is unavailable (skipped, not an error)."""
    if data is None:
        return [(NOTE, "screenshot OCR skipped: the image could not be downloaded here")]
    try:
        text = ocr(data)
    except Exception:
        text = None
    if text is None:
        return [(NOTE, "screenshot OCR skipped (tesseract not available here): read the image for manufacturer names and logos yourself")]
    hits = brand_hits(text)
    if hits:
        return [(CHECK, "screenshot text mentions %s (OCR): is it another company's product or branding? (items 4, 10)" % ", ".join("`%s`" % h for h in hits))]
    return [(PASS, "no manufacturer name found in the screenshot text (OCR, %d characters read); a logo drawn as a picture is not caught: still look" % len(text.strip()))]


def http_fetch(url):
    """The bytes of an image URL (at most MAX_IMAGE), or None unless it is a 200 whose bytes start like a PNG, JPEG, GIF or WebP."""
    try:
        req = urllib.request.Request(url, headers={"User-Agent": "mpc-vst-catalog-precheck"})
        with urllib.request.urlopen(req, timeout=60) as r:
            body = r.read(MAX_IMAGE + 1)
    except Exception:
        return None
    return body if len(body) <= MAX_IMAGE and body.startswith(IMG_MAGIC) else None


def tesseract_ocr(data):
    """The text tesseract reads from image bytes, or None when it is not installed or fails. The bytes go to a file this
    process names in a fresh temp directory; nothing from the PR is part of the command line."""
    exe = shutil.which("tesseract")
    if not exe:
        return None
    with tempfile.TemporaryDirectory(prefix="precheck-ocr-") as d:
        img = os.path.join(d, "shot")
        with open(img, "wb") as f:
            f.write(data)
        try:
            r = subprocess.run([exe, img, "stdout", "--psm", "11"], capture_output=True, text=True, timeout=90)
        except Exception:
            return None
    return r.stdout if r.returncode == 0 else None


# ---------------------------------------------------------------- network (injected in tests)
def http_probe(url):
    """(status, content-type, bytes, (w, h) or None) of a URL; the body is read up to 20 MB."""
    try:
        req = urllib.request.Request(url, headers={"User-Agent": "mpc-vst-catalog-precheck"})
        with urllib.request.urlopen(req, timeout=60) as r:
            body = r.read(20 << 20)
            ctype = r.headers.get("Content-Type", "")
            dims = None
            if body[:8] == b"\x89PNG\r\n\x1a\n" and len(body) >= 24:
                dims = (int.from_bytes(body[16:20], "big"), int.from_bytes(body[20:24], "big"))
            return r.status, ctype.split(";")[0].strip(), len(body), dims
    except urllib.error.HTTPError as ex:
        return ex.code, "", 0, None
    except Exception:
        return 0, "", 0, None


HW_HINTS = re.compile(r"\b(eprom|firmware|rom[- ]import|user[- ]?roms?|sysex[- ]import|os images?)\b", re.I)
ORIGINAL_SAMPLES = re.compile(r"synthesi[sz]ed|made from code|generated (by|from)|our own|my own|original (samples|recordings|audio)|"
                              r"no (recordings|third-party)|royalty[- ]free|public domain|cc0", re.I)


def judgement_rows(e):
    """What used to need a person's eye on the entry itself: a licence outside the open list, and hardware-emulation or
    ROM-import wording (docs/CATALOG_REVIEW.md item 12 and "Hand it to a maintainer")."""
    rows = []
    lic = e.get("license", "")
    if lic and not catalog_build.is_open_license(lic):
        if e.get("source_available"):
            rows.append((CHECK, "licence `%s` is not on the open list; the entry is `source_available` (Restricted use badge): a maintainer "
                         "confirms (docs/POLICY.md)" % lic))
        else:
            rows.append((CHECK, "licence `%s` is not on the open list and the entry is not `source_available`: a maintainer decides" % lic))
    text = " ".join([e.get("summary", ""), " ".join(t for t in e.get("tags", []) if isinstance(t, str))])
    m = HW_HINTS.search(text)
    if m:
        rows.append((CHECK, "the summary or tags mention `%s`: a plugin that imports a manufacturer's ROM or firmware data emulates "
                     "someone else's product, which goes to a maintainer (principle 7)" % m.group(0)))
    return rows


def readme_sample_note(repo):
    """' (README: ...)' when the repo's README says the bundled audio is original, else a prompt to ask. Never raises."""
    try:
        req = urllib.request.Request("https://raw.githubusercontent.com/%s/HEAD/README.md" % repo, headers={"User-Agent": "mpc-vst-catalog-precheck"})
        with urllib.request.urlopen(req, timeout=30) as r:
            text = r.read(1 << 20).decode("utf-8", "replace")
    except Exception:
        return " (README not readable: ask the author where the audio comes from)"
    for line in text.splitlines():
        if ORIGINAL_SAMPLES.search(line):
            return " (README: \"%s\")" % line.strip().lstrip("-* ")[:140].replace("|", "/")
    return " (the README says nothing about their origin: ask the author to state it, item 13)"


def fallback_release(e):
    """(release, assets) from git and the public release page, for when the REST API is not readable (rate limit, an unattached
    repo in a sandbox). Looks at the newest five tags only."""
    pat = e.get("asset_pattern", catalog_build.ZIP_PATTERN)
    other = pat.replace("armv7", "aarch64") if "armv7" in pat else pat.replace("aarch64", "armv7")
    out = subprocess.run(["git", "ls-remote", "--tags", "--refs", "https://github.com/%s" % e["repo"]],
                         capture_output=True, text=True, timeout=60, check=True).stdout
    tags = [l.split("refs/tags/", 1)[1] for l in out.splitlines() if "refs/tags/" in l]
    tags.sort(key=lambda t: [int(x) for x in re.findall(r"\d+", t)] or [0])
    for tag in reversed(tags[-5:]):
        url = "https://github.com/%s/releases/expanded_assets/%s" % (e["repo"], tag)
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "mpc-vst-catalog-precheck"}), timeout=60) as r:
                html = r.read(2 << 20).decode("utf-8", "replace")
            names = sorted(set(re.findall(r'/releases/download/[^"/]+/([^"?]+\.zip)', html)))
        except Exception:
            names = []
        if not names:   # the page is not readable either: guess the names from the pattern and the tag, and probe the download URLs
            ver = re.search(r"\d+(?:\.\d+)*", tag)
            for pt in (pat, other):
                if ver and pt.count("*") == 1 and "[" not in pt or ver and "[0-9]*" in pt:
                    stems = [pt.replace("[0-9]*", ver.group(0)).replace("*", ver.group(0))]
                    if pt.startswith("*"):   # no name before the star: try the entry's name and the repo's
                        for nm in (e.get("name", ""), e["repo"].split("/")[1]):
                            stems.append(pt.replace("*", nm.replace(" ", "-") + "-" + ver.group(0), 1))
                    for guess in stems:
                        dl = "https://github.com/%s/releases/download/%s/%s" % (e["repo"], tag, guess)
                        try:
                            urllib.request.urlopen(urllib.request.Request(dl, method="HEAD", headers={"User-Agent": "mpc-vst-catalog-precheck"}), timeout=60)
                            names.append(guess)
                            break
                        except Exception:
                            pass
        hit = [n for n in names if fnmatch.fnmatch(n, pat)]
        if hit:
            hit += [n for n in names if other != pat and fnmatch.fnmatch(n, other)]
            return {"tag_name": tag}, [{"name": n, "size": 0, "browser_download_url":
                                        "https://github.com/%s/releases/download/%s/%s" % (e["repo"], tag, n)} for n in hit]
    return None, []


def newest_release(gh, e):
    """(release, [assets]) for the newest published release with an asset matching the entry's asset_pattern."""
    pat = e.get("asset_pattern", catalog_build.ZIP_PATTERN)
    other = pat.replace("armv7", "aarch64") if "armv7" in pat else pat.replace("aarch64", "armv7")
    for rel in gh.list_releases(e["repo"]):
        if rel.get("draft"):
            continue
        assets = rel.get("assets", [])
        hit = [a for a in assets if fnmatch.fnmatch(a["name"], pat)]
        if hit:
            hit += [a for a in assets if other != pat and fnmatch.fnmatch(a["name"], other)]
            return rel, hit
    return None, []


def unmatched_newest(e, releases, rel, shared=False):
    """The newest published release when `catalog_build.py --require-portable` fails on it for having no asset that matches the
    entry's pattern, else None. `rel` is the release newest_release() picked: an older one, when the newest has no such asset.
    The same rule as catalog_build.build(): a repo with several entries, and a tag with another prefix than the releases that do
    carry the asset ("desktop-v0.5.2" next to "v1.0.0"), are another product's release and not a failure (#1577: FAKE5 passed
    here on v1.8.0 while the build failed on v1.10.5, which had only desktop zips)."""
    pat = e.get("asset_pattern", catalog_build.ZIP_PATTERN)
    live = [r for r in releases if not r.get("draft")]
    newest = max(live, key=lambda r: r.get("published_at") or "", default=None)
    if newest is None or rel is None or newest is rel or newest.get("tag_name") == rel.get("tag_name"):
        return None
    names = [a.get("name", "") for a in newest.get("assets", [])]
    if any(fnmatch.fnmatch(n, pat) for n in names):
        return None
    if "asset_pattern" not in e:
        return None if any(n.endswith("-mpc-sdk.zip") for n in names) else newest   # an SDK zip is converted by the catalog
    own = {catalog_build.tag_prefix(r.get("tag_name")) for r in live
           if any(fnmatch.fnmatch(a.get("name", ""), pat) for a in r.get("assets", []))}
    return None if shared or catalog_build.tag_prefix(newest.get("tag_name")) not in own else newest


def renamed_repo(e, rel):
    """The name the API answered under when it is not the entry's "repo" (a renamed repo is redirected), else None."""
    m = re.search(r"/repos/([^/]+/[^/]+)/releases/", (rel or {}).get("url") or "")
    return m.group(1) if m and m.group(1).lower() != e["repo"].lower() else None


def release_rows(e, gh, work, body_hashes, shared=False):
    rows = []
    if e.get("distribution", "release") != "release":
        return [(NOTE, "distribution `%s`: no release zip to download (build steps are checked by a person)" % e["distribution"])]
    via_page = False
    try:
        rel, assets = newest_release(gh, e)
        skipped = unmatched_newest(e, gh.list_releases(e["repo"]), rel, shared)
        if skipped:
            rows.append((FAIL, "the newest release `%s` has no asset matching `%s`%s: the catalog build judges the newest release, so "
                               "`build` fails until it carries the MPC zips. `%s` below is the newest release that has them"
                         % (skipped.get("tag_name"), e.get("asset_pattern", catalog_build.ZIP_PATTERN),
                            catalog_build.asset_hint(e, skipped), rel.get("tag_name"))))
        elif renamed_repo(e, rel):
            rows.append((CHECK, 'the repo now answers as `%s`: update "repo" (a release built there names it as `source_repo`)' % renamed_repo(e, rel)))
    except Exception as ex:
        try:
            rel, assets = fallback_release(e)
            via_page = True
        except Exception:
            return [(CHECK, "could not list the releases of `%s` (%s)" % (e["repo"], ex))]
    if via_page:
        rows.append((NOTE, "the releases API was not readable (rate limit or access): the newest tags and the public release page were used instead"))
    if not rel:
        if via_page:
            return rows + [(CHECK, "no release page of the newest tags has an asset matching `%s`: check by hand" % e.get("asset_pattern", catalog_build.ZIP_PATTERN))]
        sdk = [a for r in gh.list_releases(e["repo"]) for a in r.get("assets", []) if a["name"].endswith("-mpc-sdk.zip")]
        if sdk:
            return [(NOTE, "no per-build zip, but an Akai SDK zip (`%s`): the catalog converts it itself (docs/CATALOG.md)" % sdk[0]["name"])]
        return [(FAIL, "no release has an asset matching `%s`" % e.get("asset_pattern", catalog_build.ZIP_PATTERN))]
    rows.append((NOTE if rel.get("prerelease") else PASS,
                 "release `%s`%s, %d matching zip(s)" % (rel.get("tag_name"), " (a pre-release: the entry starts on the beta channel)" if rel.get("prerelease") else "", len(assets))))
    for a in assets:
        label = "`%s`" % a["name"]
        if a.get("size", 0) > MAX_ZIP:
            rows.append((CHECK, "%s is %d MiB: not downloaded here" % (label, a["size"] >> 20)))
            continue
        dest = os.path.join(work, a["name"])
        try:
            gh.download(a, dest)
        except Exception as ex:
            rows.append((FAIL, "%s could not be downloaded (%s)" % (label, ex)))
            continue
        with open(dest, "rb") as f:
            sha = hashlib.sha256(f.read()).hexdigest()
        text = "SHA-256 `%s`" % sha
        if body_hashes is not None:
            text += " (matches the PR text)" if sha in body_hashes else " (not in the PR text%s)" % ("" if body_hashes else ": it names no SHA-256")
        try:
            errors, warnings, record = catalog_check.check(dest, True, e["id"], e["repo"])
            scan = zip_scan(dest)
        except zipfile.BadZipFile:
            rows.append((FAIL, "%s is not a valid zip" % label))
            continue
        if errors:
            rows.append((FAIL, "%s %s: `catalog_check.py --catalog` errors: %s" % (label, text, "; ".join(errors[:4]))))
            continue
        if warnings:
            rows.append((CHECK, "%s %s: `catalog_check.py --catalog` OK with %d warning(s): %s%s" % (
                label, text, len(warnings), "; ".join(warnings[:3]),
                " (an install template older than this repo's means a rebuild: docs/CATALOG_REVIEW.md item 9)" if any("template" in w for w in warnings) else "")))
        else:
            rows.append((PASS, "%s %s: `catalog_check.py --catalog` OK, 0 warnings" % (label, text)))
        if scan["suspicious"]:
            rows.append((CHECK, "%s holds files that may be ROMs or samples: %s%s" % (label, ", ".join("`%s`" % os.path.basename(n) for n in scan["suspicious"][:6]),
                                                                      readme_sample_note(e["repo"]))))
        if record and record.get("flags"):
            rows += flag_rows(e, label, record["flags"])
        if a is assets[0]:
            rows += licence_rows(e, scan)
    return rows



def flag_rows(e, label, flags):
    """Risky calls (catalog_check: {file: {category: [calls]}}) against the entry's flags_reviewed. A category not listed there
    makes the nightly build open a flag issue after merge, so it is named here with the exact field to add once a maintainer has
    looked (TrackBoy and CTRL Manager merged without it, 2026-12-02)."""
    cats = sorted({c for r in flags.values() for c in (r if isinstance(r, dict) else [])}) if isinstance(flags, dict) else []
    files = ", ".join(sorted(flags)) if isinstance(flags, dict) else str(flags)
    missing = [c for c in cats if c not in set(e.get("flags_reviewed") or [])]
    if not cats:
        return [(CHECK, "%s uses risky calls %s: a maintainer sets `flags_reviewed`" % (label, files))]
    if not missing:
        return [(PASS, "%s uses risky calls (%s), all listed in the entry's `flags_reviewed`" % (label, ", ".join(cats)))]
    want = sorted(set(e.get("flags_reviewed") or []) | set(missing))
    line = '"flags_reviewed": [%s]' % ", ".join('"%s"' % c for c in want)
    return [(CHECK, "%s uses risky calls (%s) in %s, not in `flags_reviewed`: a maintainer reviews them and adds this line to "
             "the entry before merging, or the nightly build opens a flag issue: `%s`"
             % (label, ", ".join(missing), files, line))]


def removed_trust_rows(old, new):
    """A maintainer-only field the entry had and the PR drops. Usually not meant: the author edited a copy from before a
    maintainer set it (#1328 dropped ctrl-manager's flags_reviewed while moving its screenshot to v1.6.0)."""
    if not old:
        return []
    gone = [k for k in TRUST if k in old and k not in new]
    return [(FAIL, "removes `%s` (%s), which a maintainer set: the PR was probably edited from an older copy of the entry. "
             "Put it back unless removing it is the point" % (k, json.dumps(old[k]))) for k in gone]

# ---------------------------------------------------------------- one entry, one PR
_TAG_COUNTS = {}


def tag_rows(e):
    """A hint, never a failure: tags from catalog/tags.json that the name or summary mentions and the entry does not carry, and the
    group each of its own tags is in, so the author and the reviewer can see at a glance whether the tags describe the plugin."""
    vocab = tag_map.load_vocab()
    if not vocab.get("groups"):
        return []
    if not _TAG_COUNTS:
        _TAG_COUNTS.update(tag_map.counts_of(vocab))
    label = {t: g["label"] for g in vocab["groups"] for t in g["tags"]}
    rows = []
    have = [t for t in e.get("tags", []) if isinstance(t, str)]
    if have:
        rows.append((NOTE, "tags: %s" % ", ".join("`%s` (%s)" % (t, label.get(t, "not in catalog/tags.json")) for t in have)))
    sug = tag_map.suggest(e, vocab, _TAG_COUNTS, limit=catalog_build.MAX_TAGS)
    if sug:
        rows.append((NOTE, "the summary mentions tags it does not carry, worth adding if they describe it: %s" % ", ".join("`%s`" % t for t in sug[:6])))
    return rows


def vocab_change(old_text, new_text):
    """What a PR changes in the tag vocabulary, for the reviewer: new tags with their group, removed tags, new aliases."""
    def load(t):
        try:
            d = json.loads(t or "{}")
            return {x: g.get("label", g.get("id")) for g in d.get("groups", []) for x in g.get("tags", [])}, d.get("aliases", {})
        except (ValueError, AttributeError):
            return None, None
    (ot, oa), (nt, na) = load(old_text), load(new_text)
    if nt is None:
        return "not valid JSON"
    ot, oa = ot or {}, oa or {}
    bits = []
    add = sorted(set(nt) - set(ot))
    if add:
        bits.append("adds %s" % ", ".join("`%s` (%s)" % (t, nt[t]) for t in add))
    gone = sorted(set(ot) - set(nt))
    if gone:
        bits.append("removes %s" % ", ".join("`%s`" % t for t in gone))
    moved = sorted(t for t in set(ot) & set(nt) if ot[t] != nt[t])
    if moved:
        bits.append("moves %s" % ", ".join("`%s` to %s" % (t, nt[t]) for t in moved))
    al = sorted(k for k in na if oa.get(k) != na[k])
    if al:
        bits.append("aliases %s" % ", ".join("`%s` -> `%s`" % (k, na[k]) for k in al))
    return ("; ".join(bits) or "no tag change") + " (check a new tag isn't a spelling of one already there)"


def quality_rows(e, others, recent):
    """A new entry against the quality bar. others: main's entries; recent: those added in the last 7 days.
    -> (rows, thumbnails of the look-alikes)."""
    rows, thumbs = [], []
    if not e.get("screenshot") and e.get("kind") != "addin":
        rows.append((FAIL, "a new entry needs a pinned `screenshot` (Quality bar)"))
    dup = quality.duplicates(e, others)
    for o, what in dup:
        rows.append((FAIL, "the same %s as `%s` (%s), which is already listed" % (what, o.get("id"), o.get("author", "?"))))
    seen = {o.get("id") for o, _ in dup}
    for o, why in quality.lookalikes(e, others):
        if o.get("id") in seen:
            continue
        rows.append((CHECK, "may be a variant of `%s` (%s): %s. Does it do something of its own? Compare the screenshots"
                     % (o.get("id"), o.get("author", "?"), why)))
        md = thumbnail_md(o.get("screenshot"))
        if md:
            thumbs.append("`%s`, already listed:\n\n%s" % (o.get("id"), md))
    if quality.is_helper(e):
        rows.append((CHECK, "the summary reads as a helper for another plugin: can it go in that plugin's entry, or a collection?"))
    n = quality.pace_count(e.get("author"), recent)
    if n >= quality.WEEKLY_FLOOR:
        rows.append((NOTE, "%d new plugins by %s were merged in the last 7 days. The aim is %d a week, so this one can wait" % (n, e.get("author", "?"), quality.WEEKLY_FLOOR)))
    return rows, thumbs


def precheck_entry(e, old, gh, work, probe, head, body_hashes=None, release_checks=True, fetch=None, ocr=None,
                   others=(), recent=()):
    """{id, name, tier, why, rows} for one added or changed registry entry."""
    tier, why = tier_of_change(old, e)
    rows = removed_trust_rows(old, e)
    for p in catalog_build.check_entry(e):
        rows.append((FAIL, "entry: " + p))
    if not rows:
        rows.append((PASS, "entry fields valid; summary %d of %d characters" % (len(e["summary"]), catalog_build.MAX_SUMMARY)))
    if any(ord(c) > 127 for c in e.get("summary", "")):
        rows.append((CHECK, "summary has non-ASCII punctuation (plain ASCII only)"))
    rows += judgement_rows(e)
    rows += tag_rows(e)
    own = {e["repo"].lower()} | {r.lower() for r in e.get("previous_repos", []) if isinstance(r, str)}
    tags = None
    m = RAW.fullmatch(e.get("screenshot", "") or "")
    if m:
        try:
            tags = {t["name"] for t in gh.list_tags("%s/%s" % m.group(1, 2))}
        except Exception:
            tags = None
    shot_rows = screenshot_rows(e, tags, probe, own)
    if old is None:
        q_rows, q_thumbs = quality_rows(e, others, recent)
        rows += q_rows
        if any(l == FAIL and t.startswith("a new entry needs") for l, t in q_rows):
            shot_rows = []
    else:
        q_thumbs = []
    rows += shot_rows
    thumb = ""
    if any(l == PASS and t.startswith("screenshot loads") for l, t in shot_rows):
        thumb = thumbnail_md(e.get("screenshot"))
        if fetch is not None and ocr is not None:
            rows += ocr_rows(fetch(e["screenshot"]), ocr)
    if old is not None and tier == 1:
        rows.append((NOTE, "tier 1 update: the release is not re-checked"))
    elif release_checks:
        try:
            shared = repo_entry_count(head, e["repo"]) > 1
        except Exception:
            shared = False
        rows += release_rows(e, gh, work, body_hashes, shared)
    else:
        rows.append((CHECK, "release not downloaded here (limit of %d entries per run): check it by hand" % MAX_RELEASE_CHECKS))
    try:
        records = gh.tested(e["repo"])
    except Exception:
        records = []
    t_rows = tested_rows(e, records, repo_entry_count(head, e["repo"]))
    mine = [r for r in records if isinstance(r, dict) and r.get("id", e["id"]) == e["id"]]
    if old is None and not mine and not any(l == CHECK for l, _ in t_rows):
        t_rows.append((CHECK, "no `tested.json` record: which device and MPC OS was it tried on? It lists as untested without one"))
    elif old is None and mine:
        t_rows.append((NOTE, "test record(s): %s" % "; ".join(
            "%s, MPC OS %s, %s" % (str(r.get("device", "?"))[:40], str(r.get("firmware", "?"))[:20], str(r.get("date", "?"))[:10]) for r in mine[:3])))
    rows += t_rows
    return {"id": e["id"], "name": e.get("name", e["id"]), "tier": tier, "why": why, "rows": rows, "thumb": "\n\n".join([t for t in [thumb] + q_thumbs if t]),
            "license": e.get("license", ""), "author": e.get("author", "")}


# ---------------------------------------------------------------- the PR
def load_entry(ref, path):
    raw = read_blob(ref, path)
    if raw is None:
        return None
    try:
        v = json.loads(raw)
    except ValueError:
        return None
    return v if isinstance(v, dict) else None


def main_entries(ref, paths=None):
    """The entries under catalog/plugins, catalog/closed and catalog/devices at ref (or just those in paths that still exist there)."""
    if paths is None:
        paths = (git("ls-tree", "-r", "--name-only", ref, "--", "catalog/plugins", "catalog/closed", "catalog/devices") or "").splitlines()
    out = []
    for path in paths:
        if quality.ENTRY.fullmatch(path):
            e = load_entry(ref, path)
            if e is not None:
                out.append(e)
    return out


def render(results, registry_log, nonplugin):
    levels = [l for r in results for l, _ in r["rows"]]
    worst = 2 if FAIL in levels else 1 if CHECK in levels else 0
    head = ["❌ **has failures**", "⚠️ **has points to look at**", "✅ **no automated findings**"][0 if worst == 2 else 1 if worst == 1 else 2]
    out = [MARK, "## Catalog pre-check", "",
           "Automated, mechanical checks (`tools/catalog_precheck.py`): %s. This is not a review and not an approval; a person "
           "still decides the items at the end." % head, ""]
    for r in results:
        out += ["### `%s` (%s): tier %d, %s" % (r["id"], r["name"], r["tier"], r["why"]), "", "| | Check |", "|---|---|"]
        out += ["| %s | %s |" % (ICON[l], t.replace("|", "\\|")) for l, t in r["rows"]]
        out.append("")
        if r.get("thumb"):
            out += [r["thumb"], ""]
    if registry_log:
        out += ["### Registry check", "", "```", registry_log.strip()[-1500:], "```", ""]
    out += ["### For a person", ""]
    if nonplugin:
        out += ["- Files this PR touches beyond plugin entries: " + "; ".join(nonplugin) + "."]
    for r in results:
        if r.get("ask"):   # a shelf entry (tools/shelf_precheck.py)
            out.append("- `%s`: %s" % (r["id"], r["ask"]))
        else:
            out.append("- `%s`: is the name `%s` free of another author's or company's name (docs/CATALOG_REVIEW.md items 4, 10)? Does the "
                       "screenshot show the plugin's own MPC page?" % (r["id"], r["name"]))
        if spdx_families(r["license"]) & {"GPL", "LGPL", "AGPL"}:
            out.append("- `%s` is %s: is the complete source of the released binary published (item 12)?" % (r["id"], r["license"]))
        if r["tier"] == 3:
            out.append("- `%s`: %s." % (r["id"], r["why"]))
    out += ["- Any licence doubt, someone else's product, or ownership doubt goes to a maintainer (\"Hand it to a maintainer\").", "",
            "<sub>Releases can change after this ran: a maintainer re-checks the head SHA and the release's SHA-256 before merging.</sub>"]
    return "\n".join(out) + "\n"


MAX_COMMENT = 60000   # characters; GitHub refuses a comment over 65536 (HTTP 422), which a bulk edit of every entry reached (#1436)


def fit_comment(report, limit=MAX_COMMENT):
    """The report cut at a line to fit one PR comment, with a note saying so; unchanged when it fits."""
    if len(report) <= limit:
        return report
    note = ("\n\n**The report is cut here: it is %d characters and a comment holds %d.** The whole report is in the precheck run's "
            "job summary (Checks tab, precheck, Summary).\n" % (len(report), limit))
    cut = report.rfind("\n", 0, limit - len(note))
    return report[:cut if cut > 0 else limit - len(note)] + note


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--base", required=True)
    ap.add_argument("--head", required=True)
    ap.add_argument("--out", default="-")
    ap.add_argument("--full", default=None, help="also write the whole, uncut report here (the comment in --out is cut to fit)")
    ap.add_argument("--main", default=None, help="the ref new entries are compared with and the weekly limit counted on (default: BASE)")
    ap.add_argument("--body", help="the PR description (SHA-256s in it are compared with the zips)")
    ap.add_argument("--registry-check", action="store_true", help="also run catalog_build.py --check-registry on the PR's catalog/ files")
    a = ap.parse_args()
    gh = catalog_build.GitHub(os.environ.get("GITHUB_TOKEN"))
    body_hashes = None
    if a.body and os.path.exists(a.body):
        with open(a.body, encoding="utf-8", errors="replace") as f:
            body_hashes = set(SHA.findall(f.read().lower()))
    results, nonplugin, work = [], [], tempfile.mkdtemp(prefix="precheck-")
    checks = 0
    import itertools
    import shelf_precheck as shelf   # the Apps, Controllers, Companion apps and closed-source shelves
    ctx = {"gh": gh, "work": work, "probe": http_probe, "fetch": http_fetch, "ocr": tesseract_ocr, "body_hashes": body_hashes,
           "download": shelf.http_download, "budget": MAX_RELEASE_CHECKS, "counter": itertools.count()}
    now = a.main or a.base
    others = main_entries(now)
    try:
        recent = main_entries(now, quality.recently_added(now))
    except (OSError, subprocess.CalledProcessError) as ex:
        recent = []
        nonplugin.append("the developer's merges this week were not counted (%s)" % type(ex).__name__)
    for status, path in diff_files(a.base, a.head):
        if status == "D":
            nonplugin.append("deletes `%s`" % path)
            continue
        if re.fullmatch(r"catalog/plugins/[^/]+\.json", path):
            e = load_entry(a.head, path)
            if e is None or not isinstance(e.get("id"), str):
                nonplugin.append("`%s` is not a valid entry file" % path)
                continue
            old = load_entry(a.base, path) if status == "M" else None
            needs = old is None or tier_of_change(old, e)[0] != 1
            allowed = needs and checks < MAX_RELEASE_CHECKS
            checks += 1 if needs else 0
            results.append(precheck_entry(e, old, gh, work, http_probe, a.head, body_hashes, release_checks=allowed,
                                             fetch=http_fetch, ocr=tesseract_ocr,
                                             others=others, recent=recent))
        elif path.startswith("catalog/closed/"):
            nonplugin.append("`%s`: a closed-source entry. A maintainer checks its branding and that it qualifies (docs/CATALOG_REVIEW.md)" % path)
            e = load_entry(a.head, path)
            if e is not None and isinstance(e.get("id"), str):
                old = load_entry(a.base, path) if status == "M" else None
                results.append(shelf.closed_entry(e, old, ctx))
        elif path.startswith("catalog/devices/"):
            nonplugin.append("`%s`: a devices addin, whose programs MPC runs as root. A maintainer reads its source, its flags and its device report "
                             "(docs/CATALOG_REVIEW.md)" % path)
        elif path.startswith("catalog/collections/"):
            nonplugin.append("collection `%s` (a new or changed collection is a maintainer decision)" % os.path.basename(path))
        elif path.startswith("catalog/listings/"):
            nonplugin.append("`%s` (Other sources entries always go to a maintainer)" % path)
        elif path in shelf.SHELVES:
            nonplugin.append("`%s` (Apps, Controllers and Companion apps entries always go to a maintainer)" % path)
            more, note = shelf.shelf_file(path, read_blob(a.base, path), read_blob(a.head, path), ctx)
            results += more
            if note:
                nonplugin.append(note)
        elif path == "catalog/tags.json":
            nonplugin.append("`catalog/tags.json`: %s" % vocab_change(read_blob(a.base, path), read_blob(a.head, path)))
        elif os.path.basename(path) in TRUST_FILES and path.startswith("catalog/"):
            nonplugin.append("trust file `%s` (maintainers only)" % path)
        elif path.startswith("catalog/"):
            nonplugin.append("`%s`" % path)
        else:
            nonplugin.append("`%s` (outside catalog/: tier 4, a code reviewer)" % path)
    log = registry_check(a.head) if a.registry_check else ""
    report = render(results, log, nonplugin)
    if a.full:   # the whole report, for the run's job summary (a comment has a size limit)
        with open(a.full, "w", encoding="utf-8") as f:
            f.write(report)
    report = fit_comment(report)
    if a.out == "-":
        sys.stdout.write(report)
    else:
        with open(a.out, "w", encoding="utf-8") as f:
            f.write(report)


if __name__ == "__main__":
    main()
