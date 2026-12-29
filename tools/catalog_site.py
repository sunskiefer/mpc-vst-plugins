#!/usr/bin/env python3
"""Generate the static catalog site from catalog.json (tools/catalog_build.py).

  tools/catalog_site.py [--catalog catalog/dist/catalog.json] [--out catalog/dist/site]

Writes feed.xml (Atom; a collection's same-day release is one entry), index.html (one self-contained page: the catalog is embedded, filtering and sorting run in the browser),
catalog.json (for installers and other tools), p/<id>.html and p/c/<collection>.html (share pages) and .nojekyll. Deploy the folder with GitHub Pages.
Guide pages: every catalog/pages/*.md becomes <name>.html (front matter: title, nav, order, summary, hidden; Markdown subset in
tools/catalog_md.py) and joins the menu. Standard library only. Templates and CSS: tools/catalog_site/. See docs/CATALOG.md.
"""
import argparse
import datetime
import glob
import hashlib
import json
import os
import re
import shutil
import sys
from html import escape as html_escape
from xml.sax.saxutils import escape

RIGHTS = "Plugin list data from OpenMPC (https://open-mpc.github.io), licensed CC BY-SA 4.0. Reuse terms: catalog/README.md"   # = catalog_build.ATTRIBUTION["text"]

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import app_counts  # noqa: E402
import catalog_listings  # noqa: E402
import catalog_md  # noqa: E402
import site_listings  # noqa: E402


SHARE_ID = re.compile(r"^[a-z0-9]+(-[a-z0-9]+)*$")


def read(name):
    return open(os.path.join(HERE, "catalog_site", name), encoding="utf-8").read()


def load_pages(pages_dir):
    """[{slug, title, nav, order, summary, body}] for catalog/pages/*.md, in menu order."""
    pages = []
    for f in sorted(glob.glob(os.path.join(pages_dir, "*.md"))):
        meta, src = catalog_md.front_matter(open(f, encoding="utf-8").read())
        name = os.path.splitext(os.path.basename(f))[0]
        pages.append({"slug": name, "title": meta.get("title", name), "nav": meta.get("nav", meta.get("title", name)),
                      "order": int(meta.get("order", 50)), "summary": meta.get("summary", ""), "body": src,
                      "hidden": str(meta.get("hidden", "")).lower() == "true",
                      "tile": str(meta.get("tile", "")).lower() != "false",   # tile: false keeps the menu entry but no card on the main page
                      "lede": str(meta.get("lede", "")).lower() != "false"})   # lede: false drops the summary line under the title (the summary still feeds the menu card and meta description)   # hidden: no menu entry and no card; linked from the footer; tile: false: menu entry but no card
    return sorted(pages, key=lambda p: (p["order"], p["slug"]))


def patch_pages(doc, root):
    """Pages for catalog/patches.json: an overview ('patches') and one guide per patch ('patch-<id>', out of the menu), so the site
    and the installer app describe the same patches from the same manifest. The guide is the patch's own README (its `docs`)."""
    ps = doc["patches"]
    e = lambda x: html_escape(str(x), quote=True)
    cards = []
    pages = []
    for p in ps:
        sup = p["supports"]
        tags = ['<span class="tag">device patch</span>', '<span class="tag">%s</span>' % e(p["license"]),
                '<span class="tag %s">%s</span>' % ("warn" if p["restarts_mpc"] else "ok", "MPC restarts" if p["restarts_mpc"] else "No MPC restart"),
                '<span class="tag ok">Undo built in</span>' if p["reversible"] else '<span class="tag warn">No undo</span>']
        if "UNTESTED" in p["summary"]:
            tags.insert(1, '<span class="tag warn" title="Not yet run on a device by this project">Untested</span>')
        summary = p["summary"].replace("UNTESTED on a device by this project (testers wanted, see issue #150). ", "")
        rows = [("Works on", sup.get("os", "see the guide") + (" (%s)" % sup["arch"] if sup.get("arch") else "")),
                ("Changes", "<br>".join("<code>%s</code>" % e(m) for m in p["modifies"]), True),
                ("Backup", "<code>%s</code>" % e(p["backup"]), True),
                ("Script", '<a href="%s">%s</a>, sha256 <code>%s</code>' % (e(p["script"]["url"]), e(os.path.basename(p["script"]["url"])), e(p["script"]["sha256"])), True)]
        dl = "".join("<dt>%s</dt><dd>%s</dd>" % (r[0], r[1] if len(r) == 3 else e(r[1])) for r in rows)
        fw = '<p class="fw" role="note"><strong>UNTESTED on a device by this project.</strong> Testers wanted (issue #150).</p>' if "UNTESTED" in p["summary"] else ""
        arch = sup.get("arch", "")
        pill = lambda on, l, t: '<span class="tag compat%s" title="%s">%s</span>' % (" on" if on else "", e(t), l)
        compat = ('<div class="metarow"><div class="compatrow">%s%s</div></div>' %
                  (pill("armv7l" in arch, "Gen1", "Patch for Gen1 MPCs and the Force (armv7l)."), pill("aarch64" in arch, "Gen2", "Patch for Gen2 MPCs (aarch64).")))
        cards.append('<article class="card"><header><div><h2>%s</h2><div class="by">by %s</div></div></header>%s<div class="tags">%s</div><p>%s</p>%s'
                     '<dl class="meta">%s</dl><div class="actions"><a class="btn-l primary" href="patch-%s.html">Read the guide</a></div></article>'
                     % (e(p["title"]), e(p["author"]), compat, "".join(tags), e(summary), fw, dl, e(p["id"])))
        guide = os.path.join(root, p["docs"])
        src = open(guide, encoding="utf-8").read() if os.path.isfile(guide) else "The guide is `%s` in the repository." % p["docs"]
        lines = src.splitlines()
        title = p["title"]
        if lines and lines[0].startswith("# "):
            title, lines = lines[0][2:].replace("`", "").strip(), lines[1:]
        pages.append({"slug": "patch-" + p["id"], "title": title, "nav": p["title"], "order": 99, "summary": p["summary"],
                      "body": "\n".join(lines) + "\n\n[All device patches](patches.html)\n", "hidden": True})
    note = ('<blockquote><p><strong>Not for most people.</strong> A device patch changes the device itself (for example Akai\'s own MPC program), it is not a plugin. '
            'Read the guide first, back up your projects, and use it at your own risk. The installer app only lists these; running one is done by hand over SSH '
            'with the script shown, whose checksum you can verify.</p></blockquote>')
    pages.append({"slug": "patches", "title": "Device patches", "nav": "Device patches", "order": 40,
                  "summary": "Advanced and optional: community patches that change the device itself, listed read-only in the installer app's step 7.",
                  "body": "", "hidden": True, "html": note + '<div class="grid">%s</div>' % "".join(cards)})
    return pages


PLATFORM_NAMES = {"macos": "macOS", "windows": "Windows", "linux": "Linux", "android": "Android", "ios": "iOS"}


def app_cards(doc):
    """Cards for catalog/apps.json (companion apps: desktop and phone apps, not plugins). Not installed from the device or the installer app."""
    e = lambda x: html_escape(str(x), quote=True)
    cards = []
    for a in doc["apps"]:
        tags = ['<span class="tag">companion app</span>', '<span class="tag">%s</span>' % e(a["license"])] + \
               ['<span class="tag">%s</span>' % e(PLATFORM_NAMES[p]) for p in a["platforms"]]
        rows = [("Version", e(a["version"])) if a.get("version") else None,
                ("Tested", e("%s, %s" % (a["tested"]["device"], a["tested"]["os"]))) if a.get("tested") else None,
                ("Needs", e(", ".join(a["needs"]))) if a.get("needs") else None,
                ("Source", '<a href="https://github.com/%s">%s</a>' % (e(a["repo"]), e(a["repo"])))]
        dl = "".join("<dt>%s</dt><dd>%s</dd>" % r for r in rows if r)
        files = a.get("downloads") or []
        btns = "".join('<a class="btn-l primary" href="%s">%s</a>' % (e(f["url"]), e(f["label"])) for f in files) or \
               '<a class="btn-l primary" href="%s">Download from GitHub</a>' % e(a["release"])
        sums = ('<details class="vers"><summary>Checksums (sha256)</summary><table>%s</table></details>' %
                "".join("<tr><td>%s</td><td><code>%s</code></td></tr>" % (e(f["label"]), e(f["sha256"])) for f in files)) if files else ""
        shot = ('<a class="shot" href="%s"><img src="%s" alt="%s screenshot" loading="lazy"></a>' % (e(a["screenshot"]), e(a["screenshot"]), e(a["title"]))
                if str(a.get("screenshot", "")).startswith("https://") else "")   # as on a plugin card
        cards.append('<article class="card" data-platforms="%s" data-text="%s">%s<header><div><h2>%s</h2><div class="by">by %s</div></div></header>'
                     '<div class="tags">%s</div><p>%s</p><dl class="meta">%s</dl><div class="actions">%s<a class="btn-l" href="%s">Release page</a></div>%s</article>'
                     % (e(" ".join(a["platforms"])), e(" ".join([a["title"], a["author"], a["summary"]]).lower()), shot, e(a["title"]), e(a["author"]),
                        "".join(tags), e(a["summary"]), dl, btns, e(a["release"]), sums))
    return "".join(cards)


FLAG_NAMES = {"root": "Runs as root", "kernel_modules": "Loads kernel modules", "usb_gadget": "Changes the USB gadget"}


def publish_with_counts(src, doc, key, downloads, dst):
    """The list as the Plugin Manager reads it: the file as it is, or with each entry's download count where there are counts."""
    if not downloads:
        shutil.copy(src, dst)
        return
    out = dict(doc, **{key: [dict(x, downloads=downloads[x["id"]]) if x.get("id") in downloads else x for x in doc.get(key, [])]})
    with open(dst, "w", encoding="utf-8") as f:
        json.dump(out, f, indent=2)


def device_apps_cards(doc):
    """Cards for catalog/device_apps.json (alternative OS for the MPC Sample or the standalone MPCs; data-device lets the page show the ones
    for the device switch). The site installs none of them (the Plugin Manager installs a launcher app, kind "tool"); each card
    shows the device report, the stock firmware it starts on, every maintainer-reviewed flag and any MPC settings it changes (also reviewed)
    before the download."""
    e = lambda x: html_escape(str(x), quote=True)
    cards = []
    for s in doc["systems"]:
        f = s["flags"]
        warn = [FLAG_NAMES[k] for k in ("root", "kernel_modules", "usb_gadget") if f.get(k)] + \
               ["Network service on port %d (%s): %s" % (n["port"], "with auth" if n["auth"] else "no auth", n["purpose"]) for n in f.get("network", [])]
        mset = s["user_data"].get("mpc_settings") or [] if s["user_data"].get("changes_stock_data") else []   # reviewed (device_apps_check)
        tags = ['<span class="tag">%s</span>' % ("MPC Sample OS" if s["device"] == "mpc-sample" else "Apps"), '<span class="tag">%s</span>' % e(s["license"])] + \
               ['<span class="tag warn">%s</span>' % e(w) for w in warn + (["Changes MPC settings"] if mset else [])]
        t = sorted(s["tested"], key=lambda r: r["date"])[-1]
        rows = [("Version", e(s["version"])),
                ("Runs on", e(", ".join(s["models"]))) if s.get("models") else None,
                ("Stock firmware", e(", ".join(x["version"] for x in s["stock_firmware"]))) if s.get("stock_firmware") else ("Needs", "MPC OS %s or later" % e(s["install"]["min_os"])) if s.get("install") else None,
                ("Tested", e("%s by %s on %s%s %s, %s" % (t["version"], t["by"], t["device"] + ", " if t.get("device") else "", "MPC OS" if s.get("kind") == "tool" else "stock", t["firmware"], t["date"]))),
                ("Skip at boot", e(s["boot_skip"])) if s.get("boot_skip") else None,
                ("Uninstall", e((s.get("footprint") or {}).get("uninstall") or s.get("uninstall", ""))),
                ("Writes outside its folder", e(", ".join(s["user_data"].get("writes_outside") or []) or "nothing")),
                ("Changes MPC settings", "<br>".join("<code>%s</code>: %s" % (e(m["name"]), e(m["purpose"])) for m in mset)) if mset else None,
                ("Settings reviewed", e("%s, %s" % (s["mpc_settings_reviewed"]["by"], s["mpc_settings_reviewed"]["date"]))) if mset else None,
                ("Bundled plugins", e(", ".join("%s %s" % (b["id"], b["version"]) for b in s.get("bundled_plugins") or []))) if s.get("bundled_plugins") else None,
                ("Flags reviewed", e("%s, %s" % (s["flags_reviewed"]["by"], s["flags_reviewed"]["date"]))) if warn else None,
                ("Source", '<a href="https://github.com/%s">%s</a>' % (e(s["repo"]), e(s["repo"])))]
        dl = "".join("<dt>%s</dt><dd>%s</dd>" % r for r in rows if r)
        shot = ('<a class="shot" href="%s"><img src="%s" alt="%s screenshot" loading="lazy"></a>' % (e(s["screenshot"]), e(s["screenshot"]), e(s["title"]))
                if str(s.get("screenshot", "")).startswith("https://") else "")
        docs = '<a class="btn-l" href="%s">Install guide</a>' % e(s["docs"]) if str(s.get("docs", "")).startswith("https://") else ""
        cards.append('<article class="card" data-device="%s" data-text="%s">%s<header><div><h2>%s</h2><div class="by">by %s</div></div></header>'
                     '<div class="tags">%s</div><p>%s</p><dl class="meta">%s</dl><div class="actions"><a class="btn-l primary" href="%s">Download</a>'
                     '%s<a class="btn-l" href="%s">Release page</a></div><details class="vers"><summary>Checksum (sha256)</summary><code>%s</code></details></article>'
                     % (e(s["device"]), e(" ".join([s["title"], s["author"], s["summary"]]).lower()), shot, e(s["title"]), e(s["author"]), "".join(tags), e(s["summary"]),
                        dl, e(s["download"]["url"]), docs, e(s["release"]), e(s["download"]["sha256"])))
    return "".join(cards)


def support_goal(path=os.path.join(os.path.dirname(HERE), "catalog", "pages", "support.json"), today=None):
    """The funding goal from catalog/pages/support.json (hand-edited): `months` maps "YYYY-MM" to what was raised that month. The current
    month, its percentage and what is still needed, and (with `yearly_goal`) the year's running total come from today's date, so the
    page rolls over by itself. None without the file. Warns on stderr when the current month has no entry yet."""
    if not os.path.isfile(path):
        return None
    d = json.load(open(path, encoding="utf-8"))
    goal = float(d["goal"])
    if goal <= 0 or not str(d.get("url", "")).startswith("https://"):
        raise SystemExit("catalog/pages/support.json needs a goal above 0 and an https url")
    months = {k: max(0.0, float(v)) for k, v in d.get("months", {}).items()}
    for k in months:
        if not re.fullmatch(r"\d{4}-(0[1-9]|1[0-2])", k):
            raise SystemExit("catalog/pages/support.json: months keys must look like 2026-12, not %r" % k)
    today = today or datetime.date.today()
    key = "%04d-%02d" % (today.year, today.month)
    if key not in months:
        print("warning: catalog/pages/support.json has no entry for %s; showing 0 raised. Add \"%s\": <amount> under months." % (key, key), file=sys.stderr)
    d["month"] = today.strftime("%B %Y")
    d["raised"] = months.get(key, 0.0)
    d["pct"] = int(round(100 * d["raised"] / goal))
    d["left"] = max(0.0, goal - d["raised"])
    if d.get("yearly_goal") and months:   # optional yearly goal, shown once the monthly one is met
        yg = float(d["yearly_goal"])
        start = d.get("yearly_start") or min(months)   # the 12-month span begins at the first month logged (or yearly_start), so a mid-year launch is not a part-year
        if not re.fullmatch(r"\d{4}-(0[1-9]|1[0-2])", start):
            raise SystemExit("catalog/pages/support.json: yearly_start must look like 2026-12, not %r" % start)
        idx = lambda k: int(k[:4]) * 12 + int(k[5:]) - 1
        n = max(0, (idx(key) - idx(start)) // 12)   # which 12-month span today falls in
        lo = idx(start) + 12 * n
        mon = lambda i: datetime.date(i // 12, i % 12 + 1, 1).strftime("%b %Y")
        y = {"span": "%s \u2013 %s" % (mon(lo), mon(lo + 11)), "end": mon(lo + 11), "goal": yg,
             "raised": sum(v for k, v in months.items() if lo <= idx(k) <= idx(key))}
        y["pct"] = int(round(100 * y["raised"] / yg))
        y["left"] = max(0.0, yg - y["raised"])
        y["show"] = d["pct"] >= 100
        d["yearly"] = y
    return d


def _money(d, v):
    return "%s%s" % (d["currency"], ("%d" % v) if float(v).is_integer() else ("%.2f" % v))


def goal_card_html(d):
    """The Support page's card: what the site costs, a progress bar for this month, and the Ko-fi button."""
    e = html_escape
    y = d.get("yearly")
    year = ""
    left = "%s still needed" % _money(d, d["left"])
    if d["pct"] >= 100:
        left = "&#10003; Monthly goal reached"
    if y and y.get("show"):
        yp = min(y["pct"], 100)
        year = ('<span class="sc-year"><b>%s</b> of %s yearly goal</span>'
                '<div class="sc-bar" role="progressbar" aria-valuemin="0" aria-valuemax="100" aria-valuenow="%d"><i class="sc-fill" style="width:%d%%"></i></div>'
                '<small>%s &middot; %s still needed</small>'
                % (e(_money(d, y["raised"])), e(_money(d, y["goal"])), yp, yp, e(y["span"]), e(_money(d, y["left"]))))
    return ('<div class="supportcard"><div class="sc-text"><h2>The site</h2><p>I run Open MPC in my free time, reviewing catalog additions, developing and keeping the catalog and installer working, and keeping things up to date with Akai updates. '
            'Tips cover hosting and the tooling used to review and maintain it, about <b>%s a month</b>. Thank you!</p></div>'
            '<div class="sc-goal"><span><b>%s</b> of %s running costs</span>'
            '<div class="sc-bar" role="progressbar" aria-valuemin="0" aria-valuemax="100" aria-valuenow="%d"><i class="sc-fill" style="width:%d%%"></i></div>'
            '<small>%s &middot; %s</small>%s</div>'
            '<a class="btn-l primary" href="%s" rel="noopener">Support on Ko-fi &#8599;</a></div>'
            % (e(_money(d, d["goal"])), e(_money(d, d["raised"])), e(_money(d, d["goal"])), min(d["pct"], 100), min(d["pct"], 100),
               e(d["month"]), left if d["pct"] >= 100 else e(left), year, e(d["url"], quote=True)))


def nav_html(pages, current):
    items = [("index.html", "Catalog", "index")] + [(p["slug"] + ".html", p["nav"], p["slug"]) for p in pages if not p.get("hidden")]
    goal = support_goal()
    def chip(k):
        if not goal or k != "support":
            return ""
        y = goal.get("yearly")
        if y and y.get("show"):   # monthly goal met: the pill says so and follows the yearly goal
            return (' <span class="goalchip" title="Monthly goal reached. Yearly goal (%s): %d%% of running costs">&#10003; Month &middot; Year %d%%</span>'
                    % (html_escape(y["span"]), y["pct"], y["pct"]))
        return ' <span class="goalchip" title="%s: %d%% of this month\'s running costs">Month %d%%</span>' % (html_escape(goal["month"]), goal["pct"], goal["pct"])
    return "".join('<li><a href="%s"%s>%s%s</a></li>' % (h, ' aria-current="page"' if k == current else "", html_escape(t), chip(k)) for h, t, k in items)


def easy_pin():
    """The 3.9.1 Plugin Manager stick the desktop installer writes (tools/desktop/g2stick-pin.json: our own autorun stick, one prompt
    installs and registers the Plugin Manager), for the page's guide."""
    pin = json.load(open(os.path.join(HERE, "desktop", "g2stick-pin.json")))
    return json.dumps({"url": pin["url"], "sha256": pin["sha256"], "version": pin["version"],
                       "need": ["autorun/autorun.json", "autorun/autorun.check", "autorun/open.sh", "autorun/runtime/run.sh", "autorun/runtime/payload.sha256", ".mpc-g2-stick"]})


def render_page(page, pages):
    """A guide page as full HTML."""
    body = '<h1>%s</h1>\n%s%s' % (html_escape(page["title"]), ('<p class="lede">%s</p>\n' % catalog_md.inline(page["summary"])) if page.get("lede", True) else "", page["html"] if "html" in page else catalog_md.render(page["body"]))
    goal = support_goal()
    body = body.replace("<p>{{support-goal}}</p>", goal_card_html(goal) if goal else "")   # the Support page's goal card (catalog/pages/support.json)
    tpl = read("page.template.html")
    for k, v in (("/*NAV*/", nav_html(pages, page["slug"])), ("/*TITLE*/", html_escape(page["title"])),
                 ("/*DESC*/", html_escape(page["summary"], quote=True)), ("/*SITE_CSS*/", read("site.css")), ("/*GUIDE_JS*/", read("drivewrite.js") + "\n" + read("guide.js").replace("/*EASY_PIN*/null", easy_pin())), ("/*BODY*/", body)):
        tpl = tpl.replace(k, v)
    return tpl


def style_labels(path=os.path.join(os.path.dirname(HERE), "catalog", "styles.json")):
    """{style id: label} from catalog/styles.json, as JSON for the page ("{}" without the file). One id has one label in every kind."""
    if not os.path.isfile(path):
        return "{}"
    labels = {s["id"]: s["label"] for kind in json.load(open(path, encoding="utf-8"))["styles"].values() for s in kind if s["id"] != "utility"}
    return json.dumps(labels, separators=(",", ":"), ensure_ascii=False).replace("<", "\\u003c")


def tag_groups(path=os.path.join(os.path.dirname(HERE), "catalog", "tags.json")):
    """The tag groups ({id, label, tags}) and aliases from catalog/tags.json, as JSON for the page ("{}" without the file)."""
    if not os.path.isfile(path):
        return "{}"
    doc = json.load(open(path, encoding="utf-8"))
    out = {"groups": [{"id": g["id"], "label": g["label"], "tags": g["tags"]} for g in doc.get("groups", [])], "aliases": doc.get("aliases", {})}
    return json.dumps(out, separators=(",", ":"), ensure_ascii=False).replace("<", "\\u003c")


def render(catalog, pages=(), helper_hashes=None, patches_html="", apps_html="", n_patches=0, n_apps=0, fw_html="", n_fw=0, listings_doc=None):
    """The catalog page HTML for a catalog dict. The JSON is embedded in a <script type=application/json>, so '<' is escaped."""
    data = json.dumps(catalog, separators=(",", ":"), ensure_ascii=False).replace("<", "\\u003c").replace("\u2028", "\\u2028").replace("\u2029", "\\u2029")
    store = json.dumps({k: v for k, v in (helper_hashes or {}).items() if isinstance(v, str) and len(v) == 64 and all(c in "0123456789abcdef" for c in v)})
    tpl = read("index.template.html").replace("/*STORE_JSON*/", store)
    marker = "/*CATALOG_JSON*/"
    if tpl.count(marker) != 1:
        raise SystemExit("template must contain the marker exactly once")
    guides = "".join('<a href="%s.html"><b>%s</b><span>%s</span></a>' % (p["slug"], html_escape(p["nav"]), html_escape(p["summary"])) for p in pages if not p.get("hidden") and p.get("tile", True))
    return tpl.replace("/*GUIDES*/", guides).replace("/*NAV*/", nav_html(list(pages), "index")).replace("/*SITE_CSS*/", read("site.css")) \
        .replace("/*PATCHES_HTML*/", patches_html).replace("/*APPS_HTML*/", apps_html) \
        .replace("/*N_PATCHES*/", str(n_patches)).replace("/*N_APPS*/", str(n_apps)) \
        .replace("/*DEVICE_APPS_HTML*/", fw_html) \
        .replace("<!--OTHER_TAB-->", site_listings.tab_html() if listings_doc else "") \
        .replace("<!--OTHER_PANEL-->", site_listings.panel_html(listings_doc) if listings_doc else "") \
        .replace("/*STYLE_LABELS*/", style_labels()).replace("/*TAG_GROUPS*/", tag_groups()) \
        .replace("/*LISTINGS_JSON*/", site_listings.data_json(listings_doc) if listings_doc else "[]").replace(marker, data)


def atom(catalog, base="", title="Open MPC - Plugin Catalog: new releases", ident="releases", path="feed.xml"):
    """Atom feed of the 50 newest non-yanked releases. `base` is the site URL (feed ids fall back to tag: URIs).
    Members of a collection (catalog.json collections[]) released on the same day and channel are one entry, not one per member."""
    cols = {c["id"]: c for c in catalog.get("collections", []) if SHARE_ID.match(c.get("id", ""))}
    groups, items = {}, []
    for p in catalog["plugins"]:
        for v in p["versions"]:
            if not v["yanked"] and v.get("date"):
                c = cols.get(p.get("collection"))
                if c:
                    key = (c["id"], v["date"], v["channel"])
                    if key not in groups:
                        groups[key] = (v["date"], c, [])
                        items.append(groups[key])
                    groups[key][2].append((p, v))
                else:
                    items.append((v["date"], p, v))
    # a "collection release" that touched one member is that member's own entry
    items = [(d, x[0][0], x[0][1]) if isinstance(x, list) and len(x) == 1 else (d, c, x) for d, c, x in items]
    name = lambda t: (t[1].get("title") if isinstance(t[2], list) else t[1]["name"]).lower()
    items.sort(key=lambda t: (t[0], name(t)), reverse=True)
    out = ['<?xml version="1.0" encoding="utf-8"?>', '<feed xmlns="http://www.w3.org/2005/Atom">',
           "<title>%s</title>" % escape(title), "<id>tag:mpc-vst-catalog,2026:%s</id>" % escape(ident),
           "<updated>%s</updated>" % (items[0][0] + "T00:00:00Z" if items else catalog.get("generated", "1970-01-01T00:00:00Z"))]
    out.append("<rights>%s</rights>" % escape(RIGHTS))
    if base:
        out.append('<link rel="self" href="%s"/>' % escape(base.rstrip("/") + "/" + path, {'"': "&quot;"}))
    q = {'"': "&quot;"}
    for date, p, v in items[:50]:
        if isinstance(v, list):   # one collection release: p is the collection, v its [(member, version)]
            beta = " (beta)" if v[0][1]["channel"] == "beta" else ""
            vers = {x["version"] for _, x in v}
            title = "%s%s: %d plugins updated%s" % (p["title"], " " + vers.pop() if len(vers) == 1 else "", len(v), beta)
            link = base.rstrip("/") + "/p/c/%s.html" % p["id"] if base else "https://github.com/%s/releases" % p["repo"]
            summary = ", ".join("%s %s" % (m["name"], x["version"]) for m, x in sorted(v, key=lambda t: t[0]["name"].lower()))
            out.append("<entry><title>%s</title><id>tag:mpc-vst-catalog,2026:c/%s@%s%s</id><updated>%sT00:00:00Z</updated>"
                       '<link href="%s"/><author><name>%s</name></author><summary>%s</summary></entry>' % (
                           escape(title), escape(p["id"]), date, "-beta" if beta else "", date, escape(link, q),
                           escape(p["author"]), escape(summary)))
            continue
        beta = " (beta)" if v["channel"] == "beta" else ""
        out.append("<entry><title>%s %s%s</title><id>tag:mpc-vst-catalog,2026:%s@%s</id><updated>%sT00:00:00Z</updated>"
                   '<link href="%s"/><author><name>%s</name></author><summary>%s</summary></entry>' % (
                       escape(p["name"]), escape(v["version"]), beta, escape(p["id"]), escape(v["version"]), date,
                       escape(v.get("url") or v.get("source_url", ""), q), escape(p["author"]), escape(p["summary"])))
    out.append("</feed>")
    return "\n".join(out) + "\n"


def collection_atom(c, members, base=""):
    """feed/c/<id>.xml: the releases of a collection's members, one entry per release day and channel ("<title>: N plugins updated"), as in feed.xml."""
    cat = {"generated": "1970-01-01T00:00:00Z", "plugins": members, "collections": [c]}
    return atom(cat, base, title="%s: releases" % c["title"], ident="feed/c/" + c["id"], path="feed/c/%s.xml" % c["id"])


def plugin_atom(p, base="", limit=30):
    """feed/<id>.xml: the releases of one plugin (not yanked, newest first, at most `limit`), so a feed reader can follow just that plugin.
    A beta is marked in its title. Entry ids match feed.xml's, so a reader that follows both shows each release once."""
    q = {'"': "&quot;"}
    rel = [v for v in p.get("versions", []) if not v.get("yanked") and v.get("date")]
    rel.sort(key=lambda v: (v["date"], v["version"]), reverse=True)
    rel = rel[:limit]
    out = ['<?xml version="1.0" encoding="utf-8"?>', '<feed xmlns="http://www.w3.org/2005/Atom">',
           "<title>%s: releases</title>" % escape(p["name"]), "<id>tag:mpc-vst-catalog,2026:feed/%s</id>" % escape(p["id"]),
           "<updated>%s</updated>" % (rel[0]["date"] + "T00:00:00Z" if rel else "1970-01-01T00:00:00Z")]
    out.append("<rights>%s</rights>" % escape(RIGHTS))
    if base:
        out.append('<link rel="self" href="%s"/>' % escape(base.rstrip("/") + "/feed/%s.xml" % p["id"], q))
        out.append('<link rel="alternate" href="%s"/>' % escape(base.rstrip("/") + "/p/%s.html" % p["id"], q))
    for v in rel:
        beta = " (beta)" if v.get("channel") == "beta" else ""
        note = " ".join(str(v.get("notes") or "").split())[:500] or p.get("summary", "")
        out.append("<entry><title>%s %s%s</title><id>tag:mpc-vst-catalog,2026:%s@%s</id><updated>%sT00:00:00Z</updated>"
                   '<link href="%s"/><author><name>%s</name></author><summary>%s</summary></entry>' % (
                       escape(p["name"]), escape(v["version"]), beta, escape(p["id"]), escape(v["version"]), v["date"],
                       escape(v.get("url") or v.get("source_url", ""), q), escape(p.get("author", "")), escape(note)))
    out.append("</feed>")
    return "\n".join(out) + "\n"


def _f(x):
    return str(x).replace("\t", " ").replace("\n", " ").replace("\r", " ")


def tsv(catalog, helpers):
    """catalog.tsv for shell clients (tools/mpc-store.sh, BusyBox sh has no JSON): a header, one '#file' line per helper file
    with its sha256, then one 'plugin' line per stable, non-yanked version of every downloadable (distribution 'release') plugin:
    plugin id version latest kind name skin uid param_compat size sha256 url user_data defer os_compat max_glibc size64 sha256_64 url64
    requires shares_hooks depends conflicts devices min_os
    (tab separated, '-' when
    empty; defer is 1 when the zip's installer understands -n, 0 when it restarts MPC by itself; os_compat is "2.x,3.x" or "3.x", the MPC OS
    generations the version works on, '-' when the catalog does not say; max_glibc is the newest glibc it needs; the last three are the
    Gen2 (aarch64) zip's size, sha256 and url, '-' when the version has none, and a Gen2 device picks them; a Gen2-only version has '-' in
    the size, sha256 and url columns above; requires is the author's one line of extra requirements; shares_hooks lists, comma separated, the
    addins whose newest versions replace some of the same MPC functions as this one where one of the two may not pass the calls on;
    depends is ';'-joined id:rules:pick:pick64 ("percolator:>=2.0.0:2.1.0:-": rules comma-joined, '*' for any version, pick the version
    to install when the device has none that fits, per arch, '-' when none; tools/deps.py), conflicts a comma list of ids, devices a comma
    list of the only devices the plugin is for ("mpc-sample"), '-' for every MPC; min_os the oldest MPC OS its author supports ("3.10.1"; for an entry whose
    devices is only "mpc-sample", the oldest MPC Sample firmware, "1.3" or "1.4"), '-' for any the build runs on). Clients that read fewer
    columns ignore the rest. An addin (kind 'addin') has no skin or uid ('-'): it installs to /data/mpc-addins/<id>."""
    out = ["#mpc-catalog-tsv 1"]
    for name, path in helpers:
        out.append("#file\t%s\t%s" % (name, hashlib.sha256(open(path, "rb").read()).hexdigest()))
    for p in catalog["plugins"]:
        if p.get("distribution") != "release":
            continue
        for v in p.get("versions", []):
            if v.get("yanked") or v.get("channel", "stable") != "stable" or not v.get("url"):
                continue
            m = v["manifest"]
            a64 = (v.get("assets") or {}).get("aarch64") or {}
            g2only = bool(v.get("gen2_only"))   # a Gen2-only version has no Gen1 zip: the armv7 columns are '-'
            row = ["plugin", p["id"], v["version"], "1" if v["version"] == p.get("latest") else "0", p["kind"], p["name"], m.get("skin") or "-",
                   m.get("uid") or "-", v.get("param_compat", 1), "-" if g2only else v["size"], "-" if g2only else v["sha256"],
                   "-" if g2only else v["url"], ",".join(m.get("user_data", [])) or "-",
                   "1" if v.get("defer") else "0", ",".join(v.get("os_compat") or []) or "-", v.get("max_glibc") or "-",
                   a64.get("size", "-"), a64.get("sha256", "-"), a64.get("url", "-"),
                   v.get("requires") or m.get("requires") or "-", ",".join(o["id"] for o in p.get("shares_hooks", [])) or "-",
                   ";".join("%s:%s:%s:%s" % (d["id"], ",".join(op + x for op, x in d["rules"]) or "*", (d.get("pick") or {}).get("armv7", "-"),
                                             (d.get("pick") or {}).get("aarch64", "-")) for d in v.get("depends", [])) or "-",
                   ",".join(v.get("conflicts", [])) or "-", ",".join(p.get("devices", [])) or "-", p.get("min_os") or "-"]
            out.append("\t".join(_f(x) for x in row))
    return "\n".join(out) + "\n"


# pages that no longer exist and where their content went (setup.html was merged into build.html on 2026-10-01)
MOVED_PAGES = {"setup.html": "build.html", "add.html": "workflow.html#list-it-in-the-catalog"}


def redirect_page(target):
    t = html_escape(target, quote=True)
    return ('<!doctype html>\n<html lang="en"><head><meta charset="utf-8"><title>Moved</title>'
            '<meta http-equiv="refresh" content="0; url=%s"><link rel="canonical" href="%s"></head>'
            '<body><p>This page moved to <a href="%s">%s</a>.</p></body></html>\n' % (t, t, t, t))


def load_closed(path, catalog):
    """The closed-source plugins (catalog-closed.json next to catalog.json, docs/CLOSED_SOURCE.md), or None without the file. They are
    shown on the pages only: catalog.json, catalog.tsv and feed.xml, which installers and other tools read, never carry them."""
    if not os.path.isfile(path):
        return None
    doc = json.load(open(path, encoding="utf-8"))
    ids = {p["id"] for p in catalog["plugins"]}
    bad = [p.get("id") for p in doc.get("plugins", []) if p.get("source") != "closed" or p.get("id") in ids]
    if doc.get("schema") != 1 or bad:
        raise SystemExit("catalog-closed.json is not valid: %s" % (bad or "schema %r" % doc.get("schema")))
    return doc


def load_devices(path, taken):
    """catalog-devices.json next to catalog.json (devices addins, docs/ADDINS.md), or None without the file. taken: ids in the other feeds.
    It is published as it is, for the clients that can install the layout; the pages don't show these addins yet."""
    if not os.path.isfile(path):
        return None
    doc = json.load(open(path, encoding="utf-8"))
    bad = [p.get("id") for p in doc.get("plugins", []) if p.get("layout") != "devices" or p.get("id") in taken]
    if doc.get("schema") != 1 or bad:
        raise SystemExit("catalog-devices.json is not valid: %s" % (bad or "schema %r" % doc.get("schema")))
    return doc


def with_closed(catalog, closed):
    """The catalog the pages are built from: both feeds, by name as each is."""
    if not closed or not closed["plugins"]:
        return catalog
    return dict(catalog, plugins=sorted(catalog["plugins"] + closed["plugins"], key=lambda p: p["name"].lower()))


def share_page(p, col=None, feed=True):
    """p/<id>.html: the plugin's link for sharing. Link previews (Telegram, Slack, X, Facebook) read only the HTML at a URL, never
    the #p=<id> hash and never JS, so this page carries the card's title, summary and screenshot as Open Graph tags; a browser is
    sent on to the popup by script. feed=False: no release feed exists for it (an MPC script or a device patch). Not a meta refresh: Facebook's crawler follows that and would read the catalog page instead."""
    e = lambda x: html_escape(str(x), quote=True)
    target = "../index.html#p=" + p["id"]
    title = "%s by %s" % (p["name"], p["author"])
    summary = ("Closed source. " if p.get("source") == "closed" else "") + p.get("summary", "")
    shot = p.get("screenshot", "") if str(p.get("screenshot", "")).startswith("https://") else ""
    meta = [("og:type", "website"), ("og:site_name", "Open MPC - Plugin Catalog"), ("og:title", title), ("og:description", summary)]
    meta += [("og:image", shot), ("og:image:alt", p["name"] + " screenshot")] if shot else []
    tw = [("twitter:card", "summary_large_image" if shot else "summary"), ("twitter:title", title), ("twitter:description", summary)]
    tw += [("twitter:image", shot)] if shot else []
    # a collection member says which collection it belongs to (the page a crawler or a browser without JS sees)
    crumb = ('<nav class="crumb" aria-label="Breadcrumb"><p>Part of <a href="c/%s.html">%s</a></p></nav>' % (e(col["id"]), e(col["title"]))
             if col and SHARE_ID.match(col.get("id", "")) else "")
    return ('<!doctype html>\n<html lang="en"><head><meta charset="utf-8"><title>%s - Open MPC Plugin Catalog</title>'
            '<meta name="description" content="%s">%s%s%s<script>location.replace(%s)</script></head>'
            '<body>%s<p><a href="%s">%s in the Open MPC Plugin Catalog</a></p></body></html>\n'
            % (e(title), e(summary), "".join('<meta property="%s" content="%s">' % (k, e(v)) for k, v in meta),
               "".join('<meta name="%s" content="%s">' % (k, e(v)) for k, v in tw),
               '<link rel="alternate" type="application/atom+xml" title="%s: releases" href="../feed/%s.xml">' % (e(p["name"]), e(p["id"])) if feed else "", json.dumps(target), crumb, e(target), e(p["name"])))


KIND_GROUPS = (("instrument", "Instruments"), ("midi", "MIDI"), ("effect", "Effects"), ("addin", "Addins"))


def tab_kind(p):
    """The site tab a plugin is listed under: an instrument with role "midi" is under MIDI."""
    return "midi" if p.get("kind") == "instrument" and p.get("role") == "midi" else p.get("kind")


def collection_page(c, members):
    """p/c/<id>.html: a collection's link for sharing, like share_page: Open Graph tags (the collection's screenshot, else its first
    member's) and a script that opens the collection view (index.html#c=<id>, members grouped by kind with checkboxes for the
    install list). The body lists the members grouped by kind, each linking to its own p/<id>.html, for crawlers and no-JS readers."""
    e = lambda x: html_escape(str(x), quote=True)
    target = "../../index.html#c=" + c["id"]
    title = "%s by %s" % (c["title"], c["author"])
    shots = [c.get("screenshot", "")] + [m.get("screenshot", "") for m in members]
    shot = next((str(x) for x in shots if str(x or "").startswith("https://")), "")
    desc = "%s (%d plugins)" % (c.get("summary", ""), len(members))
    meta = [("og:type", "website"), ("og:site_name", "Open MPC - Plugin Catalog"), ("og:title", title), ("og:description", desc)]
    meta += [("og:image", shot), ("og:image:alt", c["title"] + " screenshot")] if shot else []
    tw = [("twitter:card", "summary_large_image" if shot else "summary"), ("twitter:title", title), ("twitter:description", desc)]
    tw += [("twitter:image", shot)] if shot else []
    body = []
    for k, label in KIND_GROUPS:
        ms = [m for m in members if tab_kind(m) == k]
        if ms:
            body.append('<h2>%s (%d)</h2><ul>%s</ul>' % (label, len(ms), "".join(
                '<li><a href="../%s.html">%s</a>: %s</li>' % (e(m["id"]), e(m["name"]), e(m.get("summary", ""))) for m in ms if SHARE_ID.match(m.get("id", "")))))
    return ('<!doctype html>\n<html lang="en"><head><meta charset="utf-8"><title>%s - Open MPC Plugin Catalog</title>'
            '<meta name="description" content="%s">%s%s<script>location.replace(%s)</script></head>'
            '<body><h1>%s</h1><p>%s</p>%s<p><a href="%s">%s in the Open MPC Plugin Catalog</a> &middot; <a href="https://github.com/%s">Source</a></p></body></html>\n'
            % (e(title), e(desc), "".join('<meta property="%s" content="%s">' % (k, e(v)) for k, v in meta),
               "".join('<meta name="%s" content="%s">' % (k, e(v)) for k, v in tw), json.dumps(target), e(c["title"]), e(c.get("summary", "")),
               "".join(body), e(target), e(c["title"]), e(c.get("repo", ""))))


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--catalog", default="catalog/dist/catalog.json")
    ap.add_argument("--out", default="catalog/dist/site")
    ap.add_argument("--pages", default="catalog/pages", help="folder of guide pages (Markdown)")
    ap.add_argument("--apps", default="catalog/apps.json", help="companion apps (desktop and phone apps) for the catalog page's Companion apps tab; <out>/../apps.json (app_resolve.py output) is used instead when it exists")
    ap.add_argument("--device-apps", default="catalog/device_apps.json", help="alternative OS for the MPC Sample and the standalone MPCs, for the Apps tab; published as device_apps.json if it exists")
    ap.add_argument("--controllers", default="catalog/controllers.json", help="controller scripts the Plugin Manager installs; published as controllers.json if it exists")
    ap.add_argument("--patches", default="catalog/patches.json", help="device patches the installer app may offer (docs/PATCHES.md); published as patches.json if it exists")
    ap.add_argument("--other-sources", action="store_true", help="add the Other sources section to the Catalog page (closed-source and paid listings, from listings.json next to --catalog); off by default")
    ap.add_argument("--base-url", default="", help="public site URL, for the feed's self link")
    a = ap.parse_args()
    catalog = json.load(open(a.catalog, encoding="utf-8"))
    if catalog.get("schema") != 1:
        raise SystemExit("unsupported catalog schema %r" % catalog.get("schema"))
    cpath = os.path.join(os.path.dirname(os.path.abspath(a.catalog)), "catalog-closed.json")
    closed = load_closed(cpath, catalog)
    shown = with_closed(catalog, closed)
    dpath = os.path.join(os.path.dirname(cpath), "catalog-devices.json")
    devices = load_devices(dpath, {p["id"] for p in shown["plugins"]})
    os.makedirs(a.out, exist_ok=True)
    pages = load_pages(a.pages)
    img = os.path.join(a.pages, "img")
    if os.path.isdir(img):
        shutil.copytree(img, os.path.join(a.out, "img"), dirs_exist_ok=True)
    patches_doc = None
    if os.path.isfile(a.patches):   # the installer app reads it from next to catalog.json; a manifest that fails its checks is not published
        import patch_check
        patches_doc = json.load(open(a.patches, encoding="utf-8"))
        errors, _ = patch_check.check(patches_doc)
        if errors:
            raise SystemExit("catalog/patches.json is not valid:\n  " + "\n  ".join(errors))
        pages = sorted(pages + patch_pages(patches_doc, os.path.dirname(HERE)), key=lambda p: (p["order"], p["slug"]))
    apps_doc = None
    resolved = os.path.join(os.path.dirname(os.path.abspath(a.out)), "apps.json")   # catalog/dist/apps.json next to catalog/dist/site
    if a.apps == ap.get_default("apps") and os.path.isfile(resolved):
        a.apps = resolved
    if os.path.isfile(a.apps):
        import app_check
        apps_doc = json.load(open(a.apps, encoding="utf-8"))
        errors, _ = app_check.check(apps_doc)
        if errors:
            raise SystemExit("catalog/apps.json is not valid:\n  " + "\n  ".join(errors))
    fw_doc = None
    if os.path.isfile(a.device_apps):
        import device_apps_check
        fw_doc = json.load(open(a.device_apps, encoding="utf-8"))
        errors, _ = device_apps_check.check(fw_doc)
        if errors:
            raise SystemExit("catalog/device_apps.json is not valid:\n  " + "\n  ".join(errors))
    ctl_doc = None
    if os.path.isfile(a.controllers):   # the Plugin Manager reads it from next to catalog.json; a list that fails its checks is not published
        import controllers_check
        ctl_doc = json.load(open(a.controllers, encoding="utf-8"))
        errors, _ = controllers_check.check(ctl_doc)
        if errors:
            raise SystemExit("catalog/controllers.json is not valid:\n  " + "\n  ".join(errors))
    listings_doc = None
    lpath = os.path.join(os.path.dirname(os.path.abspath(a.catalog)), "listings.json")
    if a.other_sources and os.path.isfile(lpath):
        listings_doc = json.load(open(lpath, encoding="utf-8"))
        errors = [m for l in listings_doc["listings"] for m in catalog_listings.check_listing(l)]   # checked again: the file is only ever written by catalog_listings.py
        if errors:
            raise SystemExit("listings.json is not valid:\n  " + "\n  ".join(errors))
    patches_html = next((p["html"] for p in pages if p["slug"] == "patches"), "")
    helpers = [("mpc-store.sh", os.path.join(HERE, "mpc-store.sh")), ("sync.sh", os.path.join(HERE, "release", "sync.sh")),
               ("plugin_list.awk", os.path.join(HERE, "release", "plugin_list.awk"))]
    hashes = {name: hashlib.sha256(open(path, "rb").read()).hexdigest() for name, path in helpers}
    open(os.path.join(a.out, "index.html"), "w", encoding="utf-8").write(render(shown, pages, hashes, patches_html, app_cards(apps_doc) if apps_doc else "",
                                                                                    len(patches_doc["patches"]) if patches_doc else 0, len(apps_doc["apps"]) if apps_doc else 0,
                                                                                    device_apps_cards(fw_doc) if fw_doc else "", len(fw_doc["systems"]) if fw_doc else 0,
                                                                                    listings_doc))
    for pg in pages:
        open(os.path.join(a.out, pg["slug"] + ".html"), "w", encoding="utf-8").write(render_page(pg, pages))
    open(os.path.join(a.out, "feed.xml"), "w", encoding="utf-8").write(atom(catalog, a.base_url))
    shutil.copy(a.catalog, os.path.join(a.out, "catalog.json"))
    if closed is not None:
        shutil.copy(cpath, os.path.join(a.out, "catalog-closed.json"))
    if devices is not None:
        shutil.copy(dpath, os.path.join(a.out, "catalog-devices.json"))
    if apps_doc is not None:
        shutil.copy(a.apps, os.path.join(a.out, "apps.json"))
    downloads = app_counts.load(os.path.join(os.path.dirname(os.path.abspath(a.out)), "app_counts.json"))   # beside apps.json, when app_counts.py ran
    if fw_doc is not None:
        publish_with_counts(a.device_apps, fw_doc, "systems", downloads, os.path.join(a.out, "device_apps.json"))
    if ctl_doc is not None:
        publish_with_counts(a.controllers, ctl_doc, "controllers", downloads, os.path.join(a.out, "controllers.json"))
    if patches_doc is not None:
        shutil.copy(a.patches, os.path.join(a.out, "patches.json"))
    if listings_doc is not None:
        shutil.copy(lpath, os.path.join(a.out, "listings.json"))
    for name, path in helpers:   # the files a device downloads next to catalog.tsv, checked against the hashes listed in it
        shutil.copy(path, os.path.join(a.out, name))
    open(os.path.join(a.out, "catalog.tsv"), "w", encoding="utf-8", newline="\n").write(tsv(catalog, helpers))
    for old, new in MOVED_PAGES.items():   # links to pages that were merged into another still work
        open(os.path.join(a.out, old), "w", encoding="utf-8").write(redirect_page(new))
    os.makedirs(os.path.join(a.out, "p", "c"), exist_ok=True)
    cols = {c["id"]: c for c in catalog.get("collections", []) if SHARE_ID.match(c.get("id", ""))}
    os.makedirs(os.path.join(a.out, "feed"), exist_ok=True)
    for p in shown["plugins"]:
        if SHARE_ID.match(p.get("id", "")):
            open(os.path.join(a.out, "p", p["id"] + ".html"), "w", encoding="utf-8").write(share_page(p, cols.get(p.get("collection"))))
            open(os.path.join(a.out, "feed", p["id"] + ".xml"), "w", encoding="utf-8").write(plugin_atom(p, a.base_url))
    os.makedirs(os.path.join(a.out, "feed", "c"), exist_ok=True)
    for c in cols.values():   # p/c/<id>.html, the collection's share page (catalog.json collections[]), and feed/c/<id>.xml, its releases
        members = [p for p in catalog["plugins"] if p.get("collection") == c["id"]]
        open(os.path.join(a.out, "p", "c", c["id"] + ".html"), "w", encoding="utf-8").write(collection_page(c, members))
        open(os.path.join(a.out, "feed", "c", c["id"] + ".xml"), "w", encoding="utf-8").write(collection_atom(c, members, a.base_url))
    open(os.path.join(a.out, ".nojekyll"), "w").close()
    print("%s (%d plugins, %d collections, %d guide pages)" % (os.path.join(a.out, "index.html"), len(shown["plugins"]), len(cols),
                                                               len([p for p in pages if not p.get("hidden")])))


if __name__ == "__main__":
    main()
