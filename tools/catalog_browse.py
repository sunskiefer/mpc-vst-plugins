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
import json
import os
import shutil
import sys
import tempfile
import urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "catalog_proto"))
import re  # noqa: E402
import build as browse_build  # noqa: E402
import catalog_md  # noqa: E402
import catalog_site  # noqa: E402   (support_goal and load_pages: the current site's own reading of catalog/pages)

COUNTS_URL = "https://openmpc-signals.open-mpc.workers.dev/api/counts"
STATIC = ("index.html", "app.js", "app.css")
MAX_SHOT = 8 * 1024 * 1024
UA = {"User-Agent": "open-mpc-catalog-build"}


def fetch(url, limit=MAX_SHOT, timeout=20):
    req = urllib.request.Request(url, headers=UA)
    with urllib.request.urlopen(req, timeout=timeout) as r:
        data = r.read(limit + 1)
    if len(data) > limit:
        raise ValueError("larger than %d bytes" % limit)
    return data


def fetch_screenshots(plugins, cache, get=fetch):
    """Download every https screenshot not already in cache (file name = plugin id). -> number fetched; failures warn."""
    os.makedirs(cache, exist_ok=True)
    todo = [(p["id"], p["screenshot"]) for p in plugins
            if str(p.get("screenshot", "")).startswith("https://") and not os.path.exists(os.path.join(cache, p["id"]))]

    def one(item):
        pid, url = item
        try:
            data = get(url)
            tmp = os.path.join(cache, pid + ".part")
            with open(tmp, "wb") as f:
                f.write(data)
            os.replace(tmp, os.path.join(cache, pid))
            return 1
        except Exception as ex:   # noqa: BLE001  one bad image never stops the build
            print("warning: screenshot of %s: %s" % (pid, ex), file=sys.stderr)
            return 0
    with concurrent.futures.ThreadPoolExecutor(8) as ex:
        return sum(ex.map(one, todo))


def support_and_pages(catalog):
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
    return {"support": sup, "pages": pages, "apps": companion_apps(catalog), "systems": alternative_os(), "patches": device_patches(), "platformNames": catalog_site.PLATFORM_NAMES}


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


def alternative_os():
    """The alternative OS entries (catalog/device_apps.json: apps that run on the device's own system and take the MPC app's place) for the
    v2 Apps shelf: what the current site's card shows, so the reviewed flags and the checksum are in front of the person before the download."""
    path = os.path.join(os.path.dirname(HERE), "catalog", "device_apps.json")
    if not os.path.isfile(path):
        return []
    keep = ("id", "device", "models", "title", "summary", "author", "license", "repo", "version", "release", "screenshot", "docs", "download",
            "stock_firmware", "boot_skip", "flags", "flags_reviewed", "bundled_plugins")
    out = []
    for s in json.load(open(path, encoding="utf-8")).get("systems", []):
        x = {k: s[k] for k in keep if s.get(k)}
        t = sorted(s.get("tested") or [], key=lambda r: r.get("date", ""))
        x["tested"] = t[-1] if t else None
        x["uninstall"] = (s.get("footprint") or {}).get("uninstall", "")
        x["writes_outside"] = (s.get("user_data") or {}).get("writes_outside") or []
        if not str(x.get("screenshot", "")).startswith("https://"):
            x.pop("screenshot", None)
        out.append(x)
    return out


def guide_links(html, slug, slugs):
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
            return 'href="../%s"' % h
        return m.group(0)
    return re.sub(r'href="([^"]*)"', href, html)


def build_guides(out, goal):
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
            f.write(guide_links(body, pg["slug"], slugs))
    site = os.path.join(HERE, "catalog_site")
    js = open(os.path.join(site, "drivewrite.js"), encoding="utf-8").read() + "\n" + \
        open(os.path.join(site, "guide.js"), encoding="utf-8").read().replace("/*EASY_PIN*/null", catalog_site.easy_pin())
    with open(os.path.join(out, "guides", "guide.js"), "w", encoding="utf-8") as f:
        f.write(js)
    img = os.path.join(pages_dir, "img")
    if os.path.isdir(img):
        shutil.copytree(img, os.path.join(out, "img"), dirs_exist_ok=True)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--catalog", default="catalog/dist/catalog.json")
    ap.add_argument("--out", default="catalog/dist/site/v2")
    ap.add_argument("--cache", default="catalog/dist/shots")
    ap.add_argument("--counts", default=COUNTS_URL, help="the community service's counts URL, '' to skip")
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
            print("%d screenshots fetched" % fetch_screenshots(plugins, a.cache))
            if a.counts:
                try:
                    raw = fetch(a.counts, limit=8 * 1024 * 1024)
                    json.loads(raw)   # must parse before it is used
                    with open(os.path.join(data, "counts.json"), "wb") as f:
                        f.write(raw)
                except Exception as ex:   # noqa: BLE001
                    print("warning: no community counts: %s" % ex, file=sys.stderr)
        os.makedirs(a.cache, exist_ok=True)
        shutil.rmtree(a.out, ignore_errors=True)
        os.makedirs(a.out)
        browse_build.main(data, a.cache, a.out, support_and_pages(a.catalog))
        for f in STATIC:
            shutil.copy(os.path.join(HERE, "catalog_proto", f), a.out)
        build_guides(a.out, catalog_site.support_goal())
    finally:
        shutil.rmtree(data, ignore_errors=True)


if __name__ == "__main__":
    main()
