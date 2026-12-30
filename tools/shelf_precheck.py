#!/usr/bin/env python3
"""The pre-check of the shelves that are not catalog/plugins/: Apps (catalog/device_apps.json), Controllers
(catalog/controllers.json), Companion apps (catalog/apps.json) and closed-source entries (catalog/closed/<id>.json).
Called by tools/catalog_precheck.py, which posts the rows in the same comment (docs/CATALOG_REVIEW.md, "Automated pre-check").

For each added or changed entry: the shelf's own validator, the screenshot (and its OCR), the pinned download's SHA-256, what the
archive holds (licence, ROM-like files, programs and what they ask the system for, set against what the entry declares) and,
on an update, what is new since the listed version. A closed entry's Akai SDK zip is repackaged with our own tools/sdk_release.py,
as the catalog build does, and the result goes through catalog_check.

Safe on a fork's PR: only a GitHub release asset is downloaded, archives are read member by member and never unpacked here
(sdk_release refuses unsafe paths before it unpacks), and nothing from a download is run or imported. Everything is tier 3:
a maintainer decides, and the PR is never labelled precheck-clean.
"""
import hashlib
import io
import json
import os
import re
import subprocess
import sys
import tarfile
import urllib.request
import zipfile

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import app_check  # noqa: E402
import catalog_build  # noqa: E402
import catalog_check  # noqa: E402
import catalog_precheck as pc  # noqa: E402
import controllers_check  # noqa: E402
import device_apps_check  # noqa: E402

# path: (key of the list, the name of the shelf, validator, the field that names an entry)
SHELVES = {
    "catalog/device_apps.json": ("systems", "Apps shelf", device_apps_check.check),
    "catalog/controllers.json": ("controllers", "Controllers shelf", controllers_check.check),
    "catalog/apps.json": ("apps", "Companion apps shelf", app_check.check),
}
MAINTAINER_FIELDS = ("flags_reviewed", "mpc_settings_reviewed")
ASSET_URL = re.compile(r"https://github\.com/([\w.-]+)/([\w.-]+)/releases/download/[^?#\s]+")
MAX_MEMBER = 64 << 20      # bytes of one archive member that are read
MAX_UNPACKED = 512 << 20   # bytes read from one archive in all
LICENCE_NAMES = ("license", "licence", "copying", "notice")
SCRIPT_EXT = (".sh", ".py", ".service", ".conf")
# what a script (or a program's strings) says it does: name -> pattern
HINTS = (
    ("writes to the USB gadget", re.compile(rb"/sys/kernel/config/usb_gadget|usb_gadget/")),
    ("loads kernel modules", re.compile(rb"\b(insmod|modprobe)\s")),
    ("remounts a filesystem writable", re.compile(rb"remount,rw|\brw,remount")),
    ("touches MPC.settings", re.compile(rb"MPC\.settings")),
    ("changes systemd services", re.compile(rb"systemctl\s+(--\S+\s+)*(enable|disable|mask|unmask|stop|restart)\b|/etc/systemd/")),
    ("downloads from the network", re.compile(rb"(^|[\s;|&(])(curl|wget)\s", re.M)),
)
LUA_RISK = re.compile(rb"package\.loadlib|\bos\.execute\b|\bio\.(popen|open)\b")


def code(text, limit=120):
    """An untrusted string as an inert code span: no line breaks, backticks or length that could shape the comment."""
    t = " ".join(str(text).split()).replace("`", "'")
    return "`%s`" % (t if len(t) <= limit else t[:limit - 3] + "...")


def codes(items, n=6):
    items = list(items)
    return ", ".join(code(i) for i in items[:n]) + (" and %d more" % (len(items) - n) if len(items) > n else "")


def http_download(url, dest, limit=None):
    """Save url to dest; ValueError when it is larger than limit."""
    limit = limit or pc.MAX_ZIP
    req = urllib.request.Request(url, headers={"User-Agent": "mpc-vst-catalog-precheck"})
    with urllib.request.urlopen(req, timeout=120) as r, open(dest, "wb") as f:
        size = 0
        while True:
            chunk = r.read(1 << 20)
            if not chunk:
                break
            size += len(chunk)
            if size > limit:
                raise ValueError("larger than %d MiB" % (limit >> 20))
            f.write(chunk)


def sha256_of(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def members(path):
    """[(name, size, bytes or None)] of a zip or tar archive, read without unpacking; None when it is neither. A member past
    the size limits, a link or a directory has no bytes."""
    out, total = [], 0

    def take(name, size, read):
        nonlocal total
        data = None
        if read is not None and size <= MAX_MEMBER and total + size <= MAX_UNPACKED:
            data = read()
            total += len(data)
        out.append((name, size, data))

    if zipfile.is_zipfile(path):
        with zipfile.ZipFile(path) as z:
            for i in z.infolist():
                if i.is_dir():
                    continue
                link = (i.external_attr >> 16) & 0o170000 == 0o120000
                take(i.filename, i.file_size, None if link else (lambda i=i: z.read(i)))
        return out
    try:
        with tarfile.open(path, "r:*") as t:
            for m in t:
                if not m.isdir():
                    take(m.name, m.size, (lambda m=m: t.extractfile(m).read()) if m.isfile() else None)
        return out
    except tarfile.TarError:
        return None


def scan(files, depth=0):
    """What an archive holds. Archives inside it are opened one level deep (an app that ships its programs in a tar)."""
    s = {"names": [], "tops": set(), "unsafe": [], "licences": {}, "suspicious": [], "elfs": [], "modules": [], "scripts": [],
         "calls": {}, "hints": {}, "lua": {}, "hashes": {}}
    for name, size, data in files:
        parts = name.split("/")
        if name.startswith("/") or ".." in parts or "\\" in name:
            s["unsafe"].append(name)
            continue
        s["names"].append(name)
        s["tops"].add(parts[0] if len(parts) > 1 else "")
        base = parts[-1].lower()
        if base.endswith(pc.SUSPECT):
            s["suspicious"].append(name)
        if base.endswith(".ko"):
            s["modules"].append(name)
        if data is None:
            continue
        s["hashes"][name] = hashlib.sha256(data).hexdigest()
        if base.startswith(LICENCE_NAMES) and len(data) < (1 << 20):
            s["licences"][name] = pc.license_families(data.decode("utf-8", "replace"))
        elf = data[:4] == b"\x7fELF"
        script = base.endswith(SCRIPT_EXT) or data[:2] == b"#!"
        if elf:
            s["elfs"].append(name)
            try:
                for cat in catalog_check.risky_calls(data):
                    s["calls"].setdefault(cat, []).append(name)
            except (IndexError, ValueError):
                s["hints"].setdefault("holds a program whose symbols could not be read", []).append(name)
        if script:
            s["scripts"].append(name)
        if elf or script:
            for label, pat in HINTS:
                if (script or label == "writes to the USB gadget") and pat.search(data):
                    s["hints"].setdefault(label, []).append(name)
        if base.endswith(".lua") and LUA_RISK.search(data):
            s["lua"][name] = sorted({m.group(0).decode() for m in LUA_RISK.finditer(data)})
        if depth == 0 and base.endswith((".tar", ".tar.gz", ".tgz", ".tar.xz", ".zip")):
            inner = members_of_bytes(data)
            if inner is not None:
                sub = scan(inner, depth + 1)
                for k in ("elfs", "modules", "scripts", "suspicious", "unsafe"):
                    s[k] += ["%s!%s" % (name, n) for n in sub[k]]
                for k in ("calls", "hints"):
                    for cat, ns in sub[k].items():
                        s[k].setdefault(cat, []).extend("%s!%s" % (name, n) for n in ns)
                s["licences"].update({"%s!%s" % (name, n): f for n, f in sub["licences"].items()})
    return s


def members_of_bytes(data):
    import tempfile
    with tempfile.NamedTemporaryFile(prefix="precheck-inner-") as f:
        f.write(data)
        f.flush()
        return members(f.name)


def declared_rows(e, s):
    """An Apps entry's flags and user_data against what the archive suggests."""
    flags = e.get("flags") or {}
    ud = e.get("user_data") or {}
    rows = []
    if "network" in s["calls"] and not flags.get("network"):
        rows.append((pc.CHECK, "programs make network calls (%s) but `flags.network` is empty: which ports does it use?" % codes(s["calls"]["network"], 3)))
    if "writes to the USB gadget" in s["hints"] and not flags.get("usb_gadget"):
        rows.append((pc.CHECK, "something writes to the USB gadget (%s) but `flags.usb_gadget` is false" % codes(s["hints"]["writes to the USB gadget"], 3)))
    if (s["modules"] or "loads kernel modules" in s["hints"]) and not flags.get("kernel_modules"):
        rows.append((pc.CHECK, "kernel modules are shipped or loaded (%s) but `flags.kernel_modules` is false"
                     % codes(s["modules"] or s["hints"]["loads kernel modules"], 3)))
    if "touches MPC.settings" in s["hints"] and ud.get("changes_stock_data") is False:
        rows.append((pc.CHECK, "%s mentions MPC.settings but `user_data.changes_stock_data` is false: does it write it?"
                     % codes(s["hints"]["touches MPC.settings"], 3)))
    return rows


def content_rows(path, e, s):
    """Rows for what one shelf's archive holds."""
    rows = []
    if s["unsafe"]:
        rows.append((pc.FAIL, "unsafe paths in the archive: %s" % codes(s["unsafe"], 3)))
    folder = (e.get("install") or {}).get("folder") if isinstance(e.get("install"), dict) else None
    if folder:
        if s["tops"] == {folder}:
            rows.append((pc.PASS, "the archive holds the one folder %s named by `install.folder`" % code(folder)))
        else:
            rows.append((pc.FAIL, "`install.folder` is %s but the archive's top level is %s" % (code(folder), codes(sorted(t or "(loose files)" for t in s["tops"]), 4))))
    lic = str(e.get("license", ""))
    have = set().union(*s["licences"].values()) if s["licences"] else set()
    if not s["licences"]:
        copyleft = bool(pc.spdx_families(lic) & {"GPL", "LGPL", "AGPL"})
        rows.append((pc.CHECK if copyleft else pc.NOTE, "the archive carries no licence text (%s)" % code(lic)))
    elif pc.spdx_families(lic) and not pc.spdx_families(lic) & have:
        rows.append((pc.CHECK, "`license` is %s but the licence text in the archive reads as %s" % (code(lic), "/".join(sorted(have)) or "unrecognised")))
    else:
        rows.append((pc.PASS, "licence text in the archive is consistent with `license` %s" % code(lic)))
    if s["suspicious"]:
        rows.append((pc.CHECK, "files that may be ROMs or samples: %s" % codes(s["suspicious"])))
    programs = len(s["elfs"])
    what = ["%s (%s)" % (cat, codes(ns, 3)) for cat, ns in sorted(s["calls"].items())]
    what += ["%s (%s)" % (cat, codes(ns, 3)) for cat, ns in sorted(s["hints"].items())]
    if what:
        rows.append((pc.CHECK, "%d program(s), %d script(s). For the source review: %s" % (programs, len(s["scripts"]), "; ".join(what))))
    else:
        rows.append((pc.PASS if not programs else pc.NOTE, "%d program(s), %d script(s); no risky calls or system changes spotted" % (programs, len(s["scripts"]))))
    if path == "catalog/device_apps.json":
        rows += declared_rows(e, s)
    if path == "catalog/controllers.json":
        if s["elfs"] or any(n.endswith(".sh") for n in s["scripts"]):
            rows.append((pc.CHECK, "a controller script carries no programs or shell scripts, but this holds %s (a native library belongs in catalog/devices/)"
                         % codes(s["elfs"] + [n for n in s["scripts"] if n.endswith(".sh")], 4)))
        if s["lua"]:
            rows.append((pc.CHECK, "Lua that reaches outside the sandbox: %s" % "; ".join("%s uses %s" % (code(n), codes(v, 3)) for n, v in list(s["lua"].items())[:4])))
        inst = e.get("install") if isinstance(e.get("install"), dict) else {}
        lua = "%s/%s.lua" % (inst.get("folder"), inst.get("script"))
        if lua not in s["names"]:
            rows.append((pc.FAIL, "the archive has no %s named by `install.script`" % code(lua)))
        if e.get("kind", "controller") == "controller" and not any(n.endswith(".ini") for n in s["names"]):
            rows.append((pc.CHECK, "no `.ini` file: MPC needs one to offer the controller"))
    return rows


def change_rows(old, new_scan, old_scan):
    """What the new archive has that the listed one did not."""
    strip = lambda s: {re.sub(r"\d+\.\d+(\.\d+)*", "N", n): h for n, h in s["hashes"].items()}   # version numbers in folder names
    a, b = strip(old_scan), strip(new_scan)
    added, gone, changed = sorted(set(b) - set(a)), sorted(set(a) - set(b)), sorted(n for n in set(a) & set(b) if a[n] != b[n])
    newly = sorted((set(new_scan["calls"]) | set(new_scan["hints"])) - (set(old_scan["calls"]) | set(old_scan["hints"])))
    text = "since version %s: %d file(s) added, %d removed, %d changed" % (code(old.get("version", "?")), len(added), len(gone), len(changed))
    if added:
        text += "; added %s" % codes(added, 4)
    if newly:
        return [(pc.CHECK, text + ". **New behaviour: %s**" % ", ".join(newly))]
    return [(pc.NOTE, text + "; no new risky calls or system changes")]


def fetch_archive(url, repo, ctx, label):
    """(path, sha256, rows). path is None when it was not downloaded."""
    m = ASSET_URL.fullmatch(str(url))
    if not m:
        return None, None, [(pc.CHECK, "%s %s is not a GitHub release asset: not downloaded, check it by hand" % (label, code(url)))]
    rows = []
    if ("%s/%s" % m.group(1, 2)).lower() != str(repo).lower():
        rows.append((pc.CHECK, "%s is from %s, not the entry's repo %s" % (label, code("%s/%s" % m.group(1, 2)), code(repo))))
    dest = os.path.join(ctx["work"], "%d-%s" % (next(ctx["counter"]), re.sub(r"[^\w.-]", "_", url.rsplit("/", 1)[1])[-80:]))
    try:
        ctx["download"](url, dest)
    except ValueError as ex:   # over the size limit
        return None, None, rows + [(pc.CHECK, "%s %s not downloaded here (%s): check it by hand" % (label, code(url), code(ex)))]
    except Exception as ex:
        return None, None, rows + [(pc.FAIL, "%s %s could not be downloaded (%s)" % (label, code(url), type(ex).__name__))]
    return dest, sha256_of(dest), rows


def release_block(path, e, old, ctx):
    """The pinned download of an Apps or Controllers entry."""
    dl = e.get("download") or {}
    if old and (old.get("download") or {}) == dl and old.get("install") == e.get("install"):
        return [(pc.NOTE, "the download is unchanged: not re-checked")]
    archive, sha, rows = fetch_archive(dl.get("url"), e.get("repo"), ctx, "download")
    if archive is None:
        return rows
    if sha != dl.get("sha256"):
        return rows + [(pc.FAIL, "SHA-256 of the download is `%s`, the entry says %s" % (sha, code(dl.get("sha256"))))]
    rows.append((pc.PASS, "download matches its SHA-256 `%s`" % sha))
    files = members(archive)
    if files is None:
        return rows + [(pc.FAIL, "the download is neither a zip nor a tar archive")]
    s = scan(files)
    rows += content_rows(path, e, s)
    old_url = ((old or {}).get("download") or {}).get("url")
    if old_url and old_url != dl.get("url"):
        before, _, _ = fetch_archive(old_url, (old or {}).get("repo"), ctx, "the listed download")
        files = members(before) if before else None
        rows += change_rows(old, s, scan(files)) if files is not None else [(pc.NOTE, "the listed version could not be read: no comparison")]
    return rows


def companion_rows(e, old, ctx):
    """Desktop and phone apps: the pinned downloads and the asset rules. Their insides are not MPC code and are not scanned."""
    rows = []
    seen = {(d.get("url"), d.get("sha256")) for d in (old or {}).get("downloads") or []}
    for d in (e.get("downloads") or [])[:6]:
        if (d.get("url"), d.get("sha256")) in seen:
            continue
        label = code(d.get("label", "download"), 40)
        archive, sha, more = fetch_archive(d.get("url"), e.get("repo"), ctx, label)
        rows += more
        if archive:
            rows.append((pc.PASS, "%s matches its SHA-256 `%s`" % (label, sha)) if sha == d.get("sha256")
                        else (pc.FAIL, "%s: SHA-256 is `%s`, the entry says %s" % (label, sha, code(d.get("sha256")))))
    if e.get("assets") and e.get("repo"):
        try:
            rels = [r for r in ctx["gh"].list_releases(e["repo"]) if not r.get("draft") and not r.get("prerelease")]
            names = [a.get("name", "") for a in (rels[0].get("assets", []) if rels else [])]
            for rule in e["assets"]:
                pat = str(rule.get("pattern", ""))
                hit = [n for n in names if pc.fnmatch.fnmatch(n, pat)]
                rows.append((pc.PASS, "asset rule %s matches %s" % (code(pat), codes(hit, 2))) if hit
                            else (pc.CHECK, "asset rule %s matches nothing in the newest stable release" % code(pat)))
        except Exception as ex:
            rows.append((pc.CHECK, "could not list the releases of %s (%s): asset rules not checked" % (code(e["repo"]), type(ex).__name__)))
    rows.append((pc.NOTE, "desktop or phone programs are not opened here: they never run on the MPC from this catalog"))
    return rows


def closed_release_rows(e, ctx):
    """A closed entry's Akai SDK zip: repackaged with our installer, then checked like any release."""
    pattern = catalog_build.sdk_pattern(e)
    wanted = dict(e, asset_pattern=pattern)
    listed = True
    try:
        rel, _ = pc.newest_release(ctx["gh"], wanted)
        if rel:
            problem = catalog_build.closed_release_problem(rel, pattern)
            if problem:
                return [(pc.FAIL, problem)]
    except Exception:
        listed = False
        try:
            rel, assets = pc.fallback_release(wanted)
            rel = rel and dict(rel, assets=assets)
        except Exception as ex:
            return [(pc.CHECK, "could not list the releases of %s (%s)" % (code(e.get("repo")), type(ex).__name__))]
    sdk = [a for a in (rel or {}).get("assets", []) if pc.fnmatch.fnmatch(a["name"], pattern)]
    if len(sdk) != 1:
        if not listed:   # only guessed from the public page: not evidence that the release is wrong
            return [(pc.CHECK, "could not read the release list of %s: check the SDK zip by hand" % code(e.get("repo")))]
        return [(pc.FAIL, "no release has exactly one Akai SDK zip matching %s" % code(pattern))]
    rows = [(pc.PASS, "release %s, SDK zip %s" % (code(rel.get("tag_name")), code(sdk[0]["name"])))]
    dest = os.path.join(ctx["work"], "%d-sdk.zip" % next(ctx["counter"]))
    ctx["gh"].download(sdk[0], dest)
    sha = sha256_of(dest)
    body = ctx.get("body_hashes")
    rows.append((pc.NOTE, "SHA-256 `%s`%s" % (sha, "" if body is None else " (matches the PR text)" if sha in body else " (not in the PR text)")))
    with zipfile.ZipFile(dest) as z:
        scripts = [n for n in z.namelist() if n.rstrip("/").rsplit("/", 1)[-1].lower() in ("install.sh", "uninstall.sh")]
        if scripts:
            return rows + [(pc.FAIL, "a closed-source SDK zip must not hold its own installer: %s" % codes(scripts))]
        pj = [n for n in z.namelist() if n.count("/") == 1 and n.endswith("/plugin.json")]
        if len(pj) != 1 or z.getinfo(pj[0]).file_size > (1 << 20):
            return rows + [(pc.FAIL, "the SDK zip should hold one `<maker> - VST - <name>/plugin.json`")]
        version = str(json.loads(z.read(pj[0])).get("version") or re.sub(r"^[^0-9]*", "", rel.get("tag_name") or ""))
    if not re.fullmatch(r"[0-9][0-9A-Za-z.+-]*", version):
        return rows + [(pc.FAIL, "no usable version in plugin.json or the tag")]
    out = os.path.join(ctx["work"], "sdk-%d" % next(ctx["counter"]))
    r = subprocess.run([sys.executable, os.path.join(HERE, "sdk_release.py"), dest, "--version", version, "--id", e["id"],
                        "--repo", e["repo"], "--license", e["license"], "-o", out, "--closed-source"],
                       capture_output=True, text=True, timeout=600)
    zips = sorted(n for n in os.listdir(out) if n.endswith(".zip")) if os.path.isdir(out) else []
    if r.returncode or not zips:
        last = (r.stderr or r.stdout).strip().splitlines()
        return rows + [(pc.FAIL, "the SDK zip does not convert: %s" % code(last[-1] if last else "exit %d" % r.returncode, 300))]
    for n in zips:
        errors, warnings, record = catalog_check.check(os.path.join(out, n), True, e["id"], e["repo"])
        if errors:
            rows.append((pc.FAIL, "%s: `catalog_check.py --catalog` errors: %s" % (code(n), code("; ".join(errors[:4]), 400))))
        elif warnings:
            rows.append((pc.CHECK, "%s converts; %d warning(s): %s" % (code(n), len(warnings), code("; ".join(warnings[:3]), 400))))
        else:
            rows.append((pc.PASS, "%s converts and passes `catalog_check.py --catalog`" % code(n)))
        if record and record.get("flags"):
            rows += pc.flag_rows(e, code(n), record["flags"])
    return rows


def shot_rows(e, ctx):
    """(rows, thumbnail) for the screenshot, as for a plugin."""
    tags = None
    m = pc.RAW.fullmatch(str(e.get("screenshot", "")))
    if m:
        try:
            tags = {t["name"] for t in ctx["gh"].list_tags("%s/%s" % m.group(1, 2))}
        except Exception:
            tags = None
    rows = pc.screenshot_rows(e, tags, ctx["probe"], {str(e.get("repo", "")).lower()})
    rows = [(l, t.replace("the plugin's MPC page", "the thing itself")) for l, t in rows]
    thumb = ""
    if any(l == pc.PASS and t.startswith("screenshot loads") for l, t in rows):
        thumb = pc.thumbnail_md(e["screenshot"])
        if ctx.get("fetch") and ctx.get("ocr"):
            rows += pc.ocr_rows(ctx["fetch"](e["screenshot"]), ctx["ocr"])
    return rows, thumb


def result(e, shelf, rows, thumb, old):
    name = e.get("name") or e.get("title") or e.get("id")
    plain = lambda t: " ".join(re.sub(r"[`<>\[\]@#|]", " ", str(t)).split())[:60]
    return {"id": plain(e.get("id")), "name": plain(name), "tier": 3, "why": "%s, %s: a maintainer decides" % (shelf, "a new entry" if old is None else "a change"),
            "rows": rows, "thumb": thumb, "license": str(e.get("license", "")), "author": str(e.get("author", "")),
            "ask": "is %s free of another company's or author's name, does the screenshot show the thing itself, and has the source "
                   "been read for what the rows above list?" % code(name)}


def guarded(rows, f):
    """Run a check; a crash in it is a row for a person, never a lost report."""
    try:
        rows += f()
    except (Exception, SystemExit) as ex:
        rows.append((pc.CHECK, "a check could not run (%s): look at this by hand" % type(ex).__name__))


def removed_rows(old, new):
    gone = [k for k in MAINTAINER_FIELDS if old and k in old and k not in new]
    return [(pc.FAIL, "removes %s, which a maintainer set" % codes(gone))] if gone else []


def shelf_file(path, old_text, new_text, ctx):
    """([results], note or "") for one shelf file the PR changes."""
    key, shelf, validate = SHELVES[path]
    try:
        doc = json.loads(new_text or "")
        entries = [e for e in doc[key] if isinstance(e, dict)]
    except (ValueError, KeyError, TypeError):
        return [], "%s does not parse as the %s: the `build` check fails" % (code(path), shelf)
    try:
        before = {e.get("id"): e for e in json.loads(old_text or "{}").get(key, []) if isinstance(e, dict)}
    except (ValueError, AttributeError):
        before = {}
    try:
        errors = validate(doc)[0]
    except Exception:
        errors = ["%s: the validator stopped" % path]
    results = []
    for i, e in enumerate(doc[key]):
        if not isinstance(e, dict) or before.get(e.get("id")) == e:
            continue
        old = before.get(e.get("id"))
        rows = removed_rows(old, e)
        mine = [m for m in errors if re.match(r"%s\[%d\]\b" % (key, i), m)]
        for m in mine:
            text = m.split(": ", 1)[-1]
            if text.startswith(MAINTAINER_FIELDS):   # expected on a contributor's PR: the maintainer adds it
                rows.append((pc.CHECK, "for the maintainer, before merging: %s" % code(text, 400)))
            else:
                rows.append((pc.FAIL, "entry: %s" % code(text, 300)))
        if not mine:
            rows.append((pc.PASS, "entry fields valid"))
        more, thumb = [], ""
        try:
            more, thumb = shot_rows(e, ctx)
        except Exception as ex:
            more = [(pc.CHECK, "the screenshot could not be checked (%s)" % type(ex).__name__)]
        rows += more
        if ctx["budget"] <= 0:
            rows.append((pc.CHECK, "download not checked here (limit of %d entries per run): check it by hand" % pc.MAX_RELEASE_CHECKS))
        else:
            ctx["budget"] -= 1
            if path == "catalog/apps.json":
                guarded(rows, lambda: companion_rows(e, old, ctx))
            else:
                guarded(rows, lambda: release_block(path, e, old, ctx))
        results.append(result(e, shelf, rows, thumb, old))
    gone = sorted(str(i) for i in set(before) - {e.get("id") for e in entries})
    return results, "removes %s from the %s" % (codes(gone), shelf) if gone else ""


def closed_entry(e, old, ctx):
    """The result for one catalog/closed/<id>.json."""
    rows = pc.removed_trust_rows(old, e)
    problems = catalog_build.check_closed_entry(e)
    rows += [(pc.FAIL, "entry: %s" % code(p, 300)) for p in problems]
    if not problems:
        rows.append((pc.PASS, "entry fields valid"))
    thumb = ""
    try:
        more, thumb = shot_rows(e, ctx)
        rows += more
    except Exception as ex:
        rows.append((pc.CHECK, "the screenshot could not be checked (%s)" % type(ex).__name__))
    if problems:
        rows.append((pc.NOTE, "release not checked until the entry is valid"))
    elif ctx["budget"] <= 0:
        rows.append((pc.CHECK, "release not checked here (limit of %d entries per run): check it by hand" % pc.MAX_RELEASE_CHECKS))
    else:
        ctx["budget"] -= 1
        guarded(rows, lambda: closed_release_rows(e, ctx))
    return result(e, "closed-source", rows, thumb, old)
