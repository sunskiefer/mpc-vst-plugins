#!/usr/bin/env python3
"""Build the v2 catalog site (docs/CATALOG.md, "Catalog v2 site"): browse.json, thumbnail sheets and the page that reads them.

Usage: tools/catalog_browse.py [--catalog catalog/dist/catalog.json] [--out catalog/dist/site/v2]
                               [--cache catalog/dist/shots] [--counts URL] [--no-fetch]

Reads the built catalog (and catalog-closed.json beside it), downloads each plugin's screenshot into --cache (kept between
runs by file name, so a nightly run fetches only new ones), optionally reads the community counts (GET /api/counts: likes,
Works for me, recent reports and likes), and writes <out>/index.html, app.js, app.css, browse.json and sheets/s<N>.jpg
(tools/catalog_proto/build.py does the packing). Every network failure is a warning: a plugin without a screenshot shows its
art glyph, and without counts the cards show none. The current site links here from ?v2=1.
"""
import argparse
import concurrent.futures
import hashlib
import json
import os
import shutil
import sys
import tempfile
import time
import urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "catalog_proto"))
import re  # noqa: E402
import build as browse_build  # noqa: E402
import app_counts  # noqa: E402
import catalog_check  # noqa: E402
import catalog_listings  # noqa: E402
import catalog_build  # noqa: E402   (transient(): which errors are worth another try)
import catalog_md  # noqa: E402
import catalog_site  # noqa: E402   (support_goal and load_pages: the current site's own reading of catalog/pages)

COUNTS_URL = "https://openmpc-signals.open-mpc.workers.dev/api/counts"
STATIC = ("index.html", "app.js", "app.css", "news.json")
MAX_SHOT = 8 * 1024 * 1024
SHOT_DELAYS = (2, 10, 30)   # seconds between tries of one screenshot (tests set it to zeros)
UA = {"User-Agent": "open-mpc-catalog-build"}


def fetch(url, limit=MAX_SHOT, timeout=20):
    req = urllib.request.Request(url, headers=UA)
    with urllib.request.urlopen(req, timeout=timeout) as r:
        data = r.read(limit + 1)
    if len(data) > limit:
        raise ValueError("larger than %d bytes" % limit)
    return data


def fetch_screenshots(plugins, cache, get=fetch):
    """Download every https screenshot the cache does not hold (file name = plugin id; <id>.url names where it came from, so a new
    address is fetched again). A server error or timeout is retried (SHOT_DELAYS): raw.githubusercontent.com answers 503 when it is
    busy (#2163). A failed download warns and keeps the older picture. -> number fetched."""
    os.makedirs(cache, exist_ok=True)

    def held(pid, url):
        try:
            with open(os.path.join(cache, pid + ".url"), encoding="utf-8") as f:
                return f.read() == url and os.path.exists(os.path.join(cache, pid))
        except OSError:
            return False
    todo = [(p["id"], p["screenshot"]) for p in plugins
            if str(p.get("screenshot", "")).startswith("https://") and not held(p["id"], p["screenshot"])]

    def one(item):
        pid, url = item
        try:
            for delay in SHOT_DELAYS + (None,):
                try:
                    data = get(url)
                    break
                except Exception as ex:   # noqa: BLE001
                    if delay is None or not catalog_build.transient(ex):
                        raise
                    time.sleep(delay)
            tmp = os.path.join(cache, pid + ".part")
            with open(tmp, "wb") as f:
                f.write(data)
            os.replace(tmp, os.path.join(cache, pid))
            with open(os.path.join(cache, pid + ".url"), "w", encoding="utf-8") as f:
                f.write(url)
            return 1
        except Exception as ex:   # noqa: BLE001  one bad image never stops the build
            print("warning: screenshot of %s: %s" % (pid, ex), file=sys.stderr)
            return 0
    with concurrent.futures.ThreadPoolExecutor(4) as ex:
        return sum(ex.map(one, todo))


def with_signals(items, catalog, community=None):
    """Apps and controller scripts with what a plugin card also shows: downloads (app_counts.json beside the built catalog, when
    app_counts.py wrote it), and the community service's likes (lk) and Works for me (wf)."""
    downloads = app_counts.load(os.path.join(os.path.dirname(os.path.abspath(catalog)), "app_counts.json"))
    for x in items:
        c = (community or {}).get(x["id"]) or {}
        x["lk"], x["wf"] = c.get("likes", 0), c.get("working", 0)
        if x["id"] in downloads:
            x["dl"] = downloads[x["id"]]
    return items


def support_and_pages(catalog, community=None):
    """The v2 sidebar's Support card and Guides group: the funding goal from catalog/pages/support.json (None when the file is
    deleted, which hides the card) and the guide pages that have a menu entry, in menu order."""
    goal = catalog_site.support_goal()
    keep = ("currency", "goal", "raised", "pct", "left", "month", "url")
    sup = None
    if goal:
        sup = {k: goal[k] for k in keep}
        y = goal.get("yearly")
        if y:
            sup["yearly"] = {k: y[k] for k in ("span", "goal", "raised", "pct", "left", "show")}
    pages = [{"slug": p["slug"], "nav": p["nav"]} for p in catalog_site.load_pages(os.path.join(os.path.dirname(HERE), "catalog", "pages"))
             if not p.get("hidden")]
    return {"support": sup, "pages": pages, "apps": with_signals(companion_apps(catalog), catalog, community), "systems": with_signals(alternative_os(), catalog, community), "controllers": with_signals(controller_scripts(catalog), catalog, community), "patches": device_patches(), "platformNames": catalog_site.PLATFORM_NAMES, "listings": other_sources(catalog)}


def other_sources(catalog):
    """The Other sources listings (listings.json beside the built catalog, from catalog/listings/) for the v2 page; [] without the file.
    Checked again here, as catalog_site.py does: the page links to what the file says."""
    path = os.path.join(os.path.dirname(os.path.abspath(catalog)), "listings.json")
    if not os.path.isfile(path):
        return []
    listings = json.load(open(path, encoding="utf-8"))["listings"]
    errors = [m for x in listings for m in catalog_listings.check_listing(x)]
    if errors:
        raise SystemExit("listings.json is not valid:\n  " + "\n  ".join(errors))
    return listings


def companion_apps(catalog):
    """The companion apps (catalog/apps.json: desktop and phone apps used alongside a standalone MPC, not plugins) for the v2 page. The
    resolved copy app_resolve.py writes beside the built catalog is used when it exists, as on the current site."""
    resolved = os.path.join(os.path.dirname(os.path.abspath(catalog)), "apps.json")
    path = resolved if os.path.isfile(resolved) else os.path.join(os.path.dirname(HERE), "catalog", "apps.json")
    if not os.path.isfile(path):
        return []
    keep = ("id", "title", "author", "summary", "screenshot", "license", "repo", "release", "version", "platforms", "needs", "tested")
    out = []
    for a in json.load(open(path, encoding="utf-8")).get("apps", []):
        x = {k: a[k] for k in keep if a.get(k)}
        x["downloads"] = [{k: f[k] for k in ("platform", "label", "url", "sha256") if k in f} for f in a.get("downloads") or []]
        if not str(x.get("screenshot", "")).startswith("https://"):
            x.pop("screenshot", None)
        out.append(x)
    return out


def device_patches():
    """The device patches (catalog/patches.json: community patches that change the device itself, listed read-only) for the v2 Device Patches
    page: what the current site's card shows, with the script's checksum, and the guide each one links to (guides/patch-<id>.html)."""
    path = os.path.join(os.path.dirname(HERE), "catalog", "patches.json")
    if not os.path.isfile(path):
        return []
    out = []
    for p in json.load(open(path, encoding="utf-8")).get("patches", []):
        untested = "UNTESTED" in p["summary"]
        out.append({"id": p["id"], "title": p["title"], "author": p["author"], "license": p["license"], "untested": untested,
                    "summary": p["summary"].replace("UNTESTED on a device by this project (testers wanted, see issue #150). ", ""),
                    "os": p["supports"].get("os", ""), "arch": p["supports"].get("arch", ""), "modifies": p["modifies"], "backup": p["backup"],
                    "restarts": bool(p["restarts_mpc"]), "reversible": bool(p["reversible"]),
                    "script": {"url": p["script"]["url"], "sha256": p["script"]["sha256"]}})
    return out


def scripts_with_helper(catalog):
    """The controller scripts with a helper (catalog-devices.json beside the built catalog, docs/ADDINS.md) as cards. One with "controller": false
    is no controller mapping: it gets kind "script", which puts it on the Addins shelf. "native" says
    what the card must: "program" (it starts one, which runs as root) or "library" (it only loads one into MPC). An entry without a stable
    release is left out."""
    path = os.path.join(os.path.dirname(os.path.abspath(catalog)), "catalog-devices.json")
    if not os.path.isfile(path):
        return []
    out = []
    for p in json.load(open(path, encoding="utf-8")).get("plugins", []):
        v = next((v for v in p["versions"] if v["version"] == p.get("latest")), None)
        if not v:
            continue
        flags = sorted({c for r in (v.get("flags") or {}).values() for c in r}, key=list(catalog_check.RISKY_CALLS).index)
        program = "runs programs" in flags or any(not n.endswith(".so") for n in v["manifest"].get("native", []))
        x = {"id": p["id"], "title": p["name"], "summary": p["summary"], "author": p["author"], "license": p["license"], "repo": p["repo"],
             "version": v["version"], "release": "https://github.com/%s/releases" % p["repo"], "docs": p.get("homepage") or "https://github.com/%s#readme" % p["repo"],
             "install": {"folder": p["folder"], "min_os": p["min_os"]}, "native": "program" if program else "library", "flags": flags,
             "builds": {a: {"url": f["url"], "sha256": f["sha256"]} for a, f in sorted(v["assets"].items()) if a in ("armv7", "aarch64")},
             "tested": (sorted(v.get("tested") or [], key=lambda r: r.get("date", "")) or [None])[-1], "dl": p.get("downloads", 0)}
        if str(p.get("screenshot", "")).startswith("https://"):
            x["screenshot"] = p["screenshot"]
        if p.get("controller") is False:
            x["kind"] = "script"
        out.append(x)
    return out


def controller_scripts(catalog=None):
    """The controller scripts for the v2 Controllers shelf: the Lua-only ones (catalog/controllers.json; what the card shows, newest device
    report only) and, with the built catalog's path, the ones with a helper."""
    path = os.path.join(os.path.dirname(HERE), "catalog", "controllers.json")
    helpers = scripts_with_helper(catalog) if catalog else []
    if not os.path.isfile(path):
        return helpers
    keep = ("id", "title", "summary", "author", "license", "repo", "version", "release", "screenshot", "docs", "download", "install", "works_with", "models", "kind")
    out = []
    for s in json.load(open(path, encoding="utf-8")).get("controllers", []):
        x = {k: s[k] for k in keep if s.get(k)}
        t = sorted(s.get("tested") or [], key=lambda r: r.get("date", ""))
        x["tested"] = t[-1] if t else None
        if not str(x.get("screenshot", "")).startswith("https://"):
            x.pop("screenshot", None)
        out.append(x)
    return sorted(out + helpers, key=lambda x: x["title"].lower())


def alternative_os():
    """The alternative OS entries (catalog/device_apps.json: apps that run on the device's own system and take the MPC app's place) for the
    v2 Apps shelf: what the current site's card shows, so the reviewed flags, any MPC settings it changes and the checksum are in front of the
    person before the download."""
    path = os.path.join(os.path.dirname(HERE), "catalog", "device_apps.json")
    if not os.path.isfile(path):
        return []
    keep = ("id", "device", "models", "title", "summary", "author", "license", "repo", "version", "release", "screenshot", "docs", "download",
            "stock_firmware", "boot_skip", "flags", "flags_reviewed", "mpc_settings_reviewed", "bundled_plugins", "kind", "install")
    out = []
    for s in json.load(open(path, encoding="utf-8")).get("systems", []):
        x = {k: s[k] for k in keep if s.get(k)}
        t = sorted(s.get("tested") or [], key=lambda r: r.get("date", ""))
        x["tested"] = t[-1] if t else None
        x["uninstall"] = (s.get("footprint") or {}).get("uninstall", "") or s.get("uninstall", "")
        x["writes_outside"] = (s.get("user_data") or {}).get("writes_outside") or []
        if (s.get("user_data") or {}).get("changes_stock_data") and s["user_data"].get("mpc_settings"):   # the MPC settings it changes, reviewed
            x["mpc_settings"] = s["user_data"]["mpc_settings"]
        if not str(x.get("screenshot", "")).startswith("https://"):
            x.pop("screenshot", None)
        out.append(x)
    return out


def guide_links(html, slug, slugs, up="../"):
    """A guide page's links for the v2 single-page site: links to another guide become #guide-<slug> (with :anchor for a section), links
    to a section of this page become #guide-<slug>:anchor, index.html becomes the overview, and images are read from this site's img/."""
    def href(m):
        h = m.group(1)
        if h.startswith("#"):
            return 'href="#guide-%s:%s"' % (slug, h[1:])
        g = re.match(r"^([a-z0-9-]+)\.html(?:#(.+))?$", h)
        if g and g.group(1) in slugs:
            return 'href="#guide-%s%s"' % (g.group(1), (":" + g.group(2)) if g.group(2) else "")
        if h == "index.html":
            return 'href="#overview"'
        if h == "patches.html":
            return 'href="#patches"'
        if re.match(r"^[a-z0-9-]+\.html", h):   # a page the v2 site has no copy of: the current site's
            return 'href="%s%s"' % (up, h)
        return m.group(0)
    return re.sub(r'href="([^"]*)"', href, html)


def build_guides(out, goal, up="../"):
    """<out>/guides/<slug>.html (each guide page's body as the current site renders it, in the v2 layout's terms), guide.js (the drive writer and
    the Install page's guide, once) and img/ (the screenshots the pages use). The v2 page loads a fragment when its #guide-<slug> is opened."""
    pages_dir = os.path.join(os.path.dirname(HERE), "catalog", "pages")
    pages = catalog_site.load_pages(pages_dir)
    pj = os.path.join(os.path.dirname(HERE), "catalog", "patches.json")
    if os.path.isfile(pj):   # each device patch's own guide (its README), out of the menu, linked from the Device Patches page
        pages += [g for g in catalog_site.patch_pages(json.load(open(pj, encoding="utf-8")), os.path.dirname(HERE)) if g["slug"].startswith("patch-")]
    slugs = {p["slug"] for p in pages}
    os.makedirs(os.path.join(out, "guides"), exist_ok=True)
    for pg in pages:
        body = "<h1>%s</h1>\n%s%s" % (catalog_site.html_escape(pg["title"]), ("<p class=\"lede\">%s</p>\n" % catalog_md.inline(pg["summary"])) if pg.get("lede", True) else "",
                                      pg["html"] if "html" in pg else catalog_md.render(pg["body"]))
        body = body.replace("<p>{{support-goal}}</p>", catalog_site.goal_card_html(goal) if goal else "")
        with open(os.path.join(out, "guides", pg["slug"] + ".html"), "w", encoding="utf-8") as f:
            f.write(guide_links(body, pg["slug"], slugs, up))
    site = os.path.join(HERE, "catalog_site")
    js = open(os.path.join(site, "drivewrite.js"), encoding="utf-8").read() + "\n" + \
        open(os.path.join(site, "guide.js"), encoding="utf-8").read().replace("/*EASY_PIN*/null", catalog_site.easy_pin())
    with open(os.path.join(out, "guides", "guide.js"), "w", encoding="utf-8") as f:
        f.write(js)
    img = os.path.join(pages_dir, "img")
    if os.path.isdir(img):
        shutil.copytree(img, os.path.join(out, "img"), dirs_exist_ok=True)


CLASSIC_REDIRECT = 'location.replace("v2/"+location.hash)'   # the current site's ?v2=1 line (tools/catalog_site/index.template.html)
PROTO_BANNER = re.compile(r'<p class="proto">.*?</p>', re.S)


def make_main(out):
    """Make the v2 site the main one (docs/CATALOG.md, "Catalog v2 site"): <out> is a site built by catalog_site.py, whose index.html (the current layout) becomes
    classic.html next to it, so every relative link in it still works, and the v2 app is written to <out> in its place. Links the v2 files make to the site's
    other pages and feeds are the site's own (no ../). /v2/ stays as a redirect to the root, so addresses shared during the preview still open."""
    idx, classic = os.path.join(out, "index.html"), os.path.join(out, "classic.html")
    if not os.path.isfile(idx):
        raise SystemExit("%s has no index.html: build the site with catalog_site.py first" % out)
    src = open(idx, encoding="utf-8").read()
    if CLASSIC_REDIRECT not in src:
        raise SystemExit("the current site's ?v2=1 redirect was not found in %s: update CLASSIC_REDIRECT in catalog_browse.py" % idx)
    if "<body>" not in src:
        raise SystemExit("no <body> in %s" % idx)
    src = src.replace(CLASSIC_REDIRECT, 'location.replace("index.html"+location.hash)')
    src = src.replace("<body>", '<body><p style="margin:0;padding:6px 12px;background:#f1efe9;color:#333;font:14px/1.4 system-ui,sans-serif;text-align:center">'
                      'This is the classic layout. <a href="index.html">Try the new layout</a>.</p>', 1)
    with open(classic, "w", encoding="utf-8") as f:
        f.write(src)
    os.remove(idx)
    return classic



SITE_URL = "https://open-mpc.github.io/"   # where the Plugin Manager's web page (on an MPC) loads device/ from; docs/CATALOG.md, "Device mode"
DEVICE_API = 1   # the Manager's /api/state and POST verbs this build supports (plugin-manager DESIGN.md, "device mode"); bump only for an incompatible change


def device_files(out, site=SITE_URL):
    """<out>/device/: the v2 app for the Plugin Manager's web page on an MPC. device.json is the contract the Manager checks (api must equal its own number, else it
    keeps its built-in page); page.html is the app's page with absolute addresses, written into the Manager's page by its shell; app.js is the same file the site runs."""
    d = os.path.join(out, "device")
    os.makedirs(d, exist_ok=True)
    src = {n: open(os.path.join(HERE, "catalog_proto", n), encoding="utf-8").read() for n in ("index.html", "app.js", "app.css", "device.js", "device.css")}
    page, n = PROTO_BANNER.subn('<p class="proto"><span id="gen" hidden></span>This MPC\'s page in the catalog\'s layout. <a href="classic">Use the built-in page</a> if something does not work for you.</p>', src["index.html"], count=1)
    if n != 1:
        raise SystemExit("the preview banner was not found in catalog_proto/index.html")
    page = page.replace("<title>Open MPC catalog (preview)</title>", "<title>Plugin Manager</title>")
    page = page.replace('<link rel="stylesheet" href="app.css">', '<link rel="stylesheet" href="%sdevice/app.css"><link rel="stylesheet" href="%sdevice/device.css">' % (site, site))
    page = page.replace('<script src="app.js"></script>', '<script src="%sdevice/device.js"></script><script src="%sdevice/app.js"></script>' % (site, site))
    for tag in ("device/app.css", "device/device.js", "device/app.js"):
        if site + tag not in page:
            raise SystemExit("device page: %s was not wired (catalog_proto/index.html changed?)" % tag)
    files = {"page.html": page, "app.js": src["app.js"], "app.css": src["app.css"], "device.js": src["device.js"], "device.css": src["device.css"]}
    for name, text in files.items():
        with open(os.path.join(d, name), "w", encoding="utf-8") as f:
            f.write(text)
    build = hashlib.sha256("".join(files[k] for k in sorted(files)).encode()).hexdigest()[:12]
    with open(os.path.join(d, "device.json"), "w", encoding="utf-8") as f:
        json.dump({"api": DEVICE_API, "app": build}, f)
    return d


def item_share_pages(out, scripts, patches):
    """<out>/p/<id>.html for each MPC script and <out>/p/patch-<id>.html for each device patch: what Copy link on their cards points at, like a
    plugin's share page. An id that is not a safe file name, or that a plugin's page already has, is left out. -> number written"""
    os.makedirs(os.path.join(out, "p"), exist_ok=True)
    n = 0
    for pid, x in [(x["id"], x) for x in scripts if x.get("kind") == "script"] + [("patch-" + x["id"], x) for x in patches]:
        path = os.path.join(out, "p", pid + ".html")
        if not catalog_site.SHARE_ID.match(pid) or os.path.exists(path):
            continue
        with open(path, "w", encoding="utf-8") as f:
            f.write(catalog_site.share_page({"id": pid, "name": x["title"], "author": x["author"], "summary": x["summary"], "screenshot": x.get("screenshot", "")}, feed=False))
        n += 1
    return n


def main_files(out):
    """The v2 app's files for the main site: the preview's banner becomes a link to the classic layout, ?classic=1 opens it, and the links to the site's
    other pages stay in the same folder."""
    for name in STATIC:
        text = open(os.path.join(HERE, "catalog_proto", name), encoding="utf-8").read()
        if name == "index.html":
            text, n = PROTO_BANNER.subn('<p class="proto" hidden>Catalog of <span id="gen"></span>. <a id="classicl" href="classic.html">Use the classic layout</a></p>', text, count=1)
            if n != 1:
                raise SystemExit("the preview banner was not found in catalog_proto/index.html")
            text = text.replace("<title>Open MPC catalog (preview)</title>", "<title>Open MPC catalog</title>")
            text = text.replace("<head>", '<head>\n<script>if(/[?&]classic=1\\b/.test(location.search))location.replace("classic.html"+location.hash)</script>', 1)
        if name == "app.js":
            text = text.replace(": '../feed/'", ": 'feed/'")
        with open(os.path.join(out, name), "w", encoding="utf-8") as f:
            f.write(text)
    os.makedirs(os.path.join(out, "v2"), exist_ok=True)
    with open(os.path.join(out, "v2", "index.html"), "w", encoding="utf-8") as f:
        f.write('<!doctype html><meta charset="utf-8"><title>Open MPC catalog</title><script>location.replace("../"+location.hash)</script><a href="../">Open MPC catalog</a>\n')


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--catalog", default="catalog/dist/catalog.json")
    ap.add_argument("--out", default="catalog/dist/site/v2")
    ap.add_argument("--cache", default="catalog/dist/shots")
    ap.add_argument("--counts", default=COUNTS_URL, help="the community service's counts URL, '' to skip")
    ap.add_argument("--main", action="store_true", help="make this the main site: --out is a site built by catalog_site.py; its index.html becomes classic.html and the v2 app takes its place")
    ap.add_argument("--no-fetch", action="store_true", help="use only what is in --cache; fetch no screenshots or counts")
    a = ap.parse_args(argv)

    data = tempfile.mkdtemp(prefix="browse-")
    try:
        shutil.copy(a.catalog, os.path.join(data, "catalog.json"))
        closed = os.path.join(os.path.dirname(os.path.abspath(a.catalog)), "catalog-closed.json")
        if os.path.exists(closed):
            shutil.copy(closed, os.path.join(data, "catalog-closed.json"))
        else:
            json.dump({"plugins": []}, open(os.path.join(data, "catalog-closed.json"), "w"))
        if not a.no_fetch:
            plugins = json.load(open(a.catalog))["plugins"] + json.load(open(os.path.join(data, "catalog-closed.json")))["plugins"]
            print("%d screenshots fetched" % fetch_screenshots(plugins + alternative_os() + controller_scripts(a.catalog), a.cache))   # apps and scripts: the Manager's tiles
            if a.counts:
                try:
                    raw = fetch(a.counts, limit=8 * 1024 * 1024)
                    json.loads(raw)   # must parse before it is used
                    with open(os.path.join(data, "counts.json"), "wb") as f:
                        f.write(raw)
                except Exception as ex:   # noqa: BLE001
                    print("warning: no community counts: %s" % ex, file=sys.stderr)
        os.makedirs(a.cache, exist_ok=True)
        if a.main:
            make_main(a.out)   # first: it needs the site's own index.html, before the v2 app is written over it
        else:
            shutil.rmtree(a.out, ignore_errors=True)
            os.makedirs(a.out)
        counts_file = os.path.join(data, "counts.json")
        community = json.load(open(counts_file)).get("counts") if os.path.exists(counts_file) else None
        browse_build.main(data, a.cache, a.out, support_and_pages(a.catalog, community))
        if a.main:
            main_files(a.out)
            item_share_pages(a.out, controller_scripts(a.catalog), device_patches())
        else:
            for f in STATIC:
                shutil.copy(os.path.join(HERE, "catalog_proto", f), a.out)
        build_guides(a.out, catalog_site.support_goal(), "" if a.main else "../")
        if a.main:
            device_files(a.out)
    finally:
        shutil.rmtree(data, ignore_errors=True)


if __name__ == "__main__":
    main()
