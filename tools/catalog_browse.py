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
import build as browse_build  # noqa: E402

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
        browse_build.main(data, a.cache, a.out)
        for f in STATIC:
            shutil.copy(os.path.join(HERE, "catalog_proto", f), a.out)
    finally:
        shutil.rmtree(data, ignore_errors=True)


if __name__ == "__main__":
    main()
