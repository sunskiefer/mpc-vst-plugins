#!/usr/bin/env python3
"""Download counts for the apps (catalog/device_apps.json), companion apps (catalog/apps.json) and controller scripts
(catalog/controllers.json): GitHub's download_count of each listed file, added up over all the repo's releases (as a plugin's count is).
Writes <out>/app_counts.json {id: count}. catalog_site.py puts the figures into the published device_apps.json and controllers.json (the
Plugin Manager reads those) and catalog_browse.py shows them on the cards. An entry whose releases cannot be read, or whose file is not
a GitHub release asset, has no count.

  python3 tools/app_counts.py [--catalog catalog] [--out catalog/dist]      (GITHUB_TOKEN raises the API rate limit)"""
import argparse
import fnmatch
import json
import os
import re
import sys
import urllib.parse

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import catalog_build

ASSET_RE = re.compile(r"^https://github\.com/([\w.-]+/[\w.-]+)/releases/download/[^/]+/([^/?#]+)$")
VERSION_RE = re.compile(r"\d+(\.\d+)+")   # 1.2 or 3.0.1, not the 64 of aarch64 or the 3 of XL3


def patterns(urls, rules=(), repo=None):
    """{repo: set of file name patterns} for the listed files. `rules` (an apps.json entry's assets) with its `repo` are the entry's own
    patterns, used as they are; otherwise each file's name with its version numbers left open, so that earlier releases' files count too."""
    if rules and repo:
        return {repo: {r["pattern"] for r in rules}}
    out = {}
    for url in urls:
        m = ASSET_RE.match(str(url))
        if m:
            out.setdefault(m.group(1), set()).add(VERSION_RE.sub("*", urllib.parse.unquote(m.group(2))))
    return out


def count(gh, urls, rules=(), repo=None, seen=None):
    """The downloads of the listed files over all releases, or None when there is nothing to count or a repo cannot be read."""
    wanted = patterns(urls, rules, repo)
    if not wanted:
        return None
    seen = {} if seen is None else seen
    total = 0
    for repo, names in wanted.items():
        if repo not in seen:
            seen[repo] = gh.list_releases(repo)
        total += sum(a.get("download_count", 0) for rel in seen[repo] for a in rel.get("assets", [])
                     if any(fnmatch.fnmatchcase(a["name"], p) for p in names))
    return total


def entries(cat_dir):
    """(id, urls, rules, repo) of everything that gets a count."""
    def load(name, key):
        path = os.path.join(cat_dir, name)
        return json.load(open(path, encoding="utf-8")).get(key, []) if os.path.isfile(path) else []
    for s in load("device_apps.json", "systems"):
        yield s["id"], [(s.get("download") or {}).get("url")], (), None
    for s in load("controllers.json", "controllers"):
        yield s["id"], [(s.get("download") or {}).get("url")], (), None
    for a in load("apps.json", "apps"):
        yield a["id"], [d.get("url") for d in a.get("downloads") or []], a.get("assets") or (), a.get("repo")


def counts(cat_dir, gh):
    """({id: count}, problems)."""
    out, problems, seen = {}, [], {}
    for i, urls, rules, repo in entries(cat_dir):
        try:
            n = count(gh, urls, rules, repo, seen)
        except Exception as e:
            problems.append("%s: %s" % (i, e))
            continue
        if n is not None:
            out[i] = n
    return out, problems


def load(path):
    """The counts another step reads: {} without the file."""
    try:
        with open(path, encoding="utf-8") as f:
            return {k: v for k, v in json.load(f).items() if isinstance(v, int) and v >= 0}
    except (OSError, ValueError):
        return {}


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--catalog", default=os.path.join(os.path.dirname(HERE), "catalog"))
    ap.add_argument("--out", default="catalog/dist")
    a = ap.parse_args(argv)
    out, problems = counts(a.catalog, catalog_build.GitHub(os.environ.get("GITHUB_TOKEN")))
    os.makedirs(a.out, exist_ok=True)
    with open(os.path.join(a.out, "app_counts.json"), "w", encoding="utf-8") as f:
        json.dump(out, f, indent=1, sort_keys=True)
    for p in problems:
        print("problem: " + p, file=sys.stderr)
    print("%d download counts, %d problems" % (len(out), len(problems)))


if __name__ == "__main__":
    main()
