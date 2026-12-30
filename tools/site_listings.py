#!/usr/bin/env python3
"""The "Other sources" page: cards for closed-source or paid plugins and launcher apps that their developers host and sell themselves
(tools/catalog_listings.py). Advertisement only: every card links out; there is no Download, no Install and no checksum.
A section of the Catalog page (index.html), built only with tools/catalog_site.py --other-sources."""
from html import escape as html_escape

import catalog_listings

SLUG = "other-sources"
TITLE = "Other sources"
SUMMARY = "Closed-source and paid plugins and launcher apps, hosted and sold by their developers."
APP_NOTE = "Runs as root and can change more on the MPC than a plugin. OpenMPC has not checked it."
KIND_LABELS = {"app": "Launcher app"}
BANNER = ("These listings link to the developer's own site. OpenMPC does not host, sell, install or review these files, and "
          "Plugin Manager and the installer never offer them. Purchases and support are between you and the developer.")
SOURCE_LABELS = {"closed": "Closed source", "source-available": "Source available"}
DEVICE_NAMES = catalog_listings.DEVICES


def _e(x):
    return html_escape(str(x), quote=True)


def amount(price):
    """First number in a price string ("from $29" -> 29); free is 0; no number sorts last."""
    import re
    if catalog_listings.is_free(price):
        return 0
    m = re.search(r"\d+(?:[.,]\d+)?", price)
    return float(m.group(0).replace(",", ".")) if m else 1e9


def card(l, order=0):
    free = catalog_listings.is_free(l["price"])
    tags = ['<span class="tag">%s</span>' % _e(SOURCE_LABELS[l["source"]]),
            '<span class="tag">%s</span>' % _e(l["price"]),
            '<span class="tag">%s</span>' % _e(KIND_LABELS.get(l["kind"], l["kind"]))]
    tags += ['<span class="tag">%s</span>' % _e(t) for t in ([l["style"]] if l.get("style") else []) + l.get("tags", [])]
    rows = []
    if l["kind"] == "app":
        rows.append(("Launcher app", APP_NOTE))
    if l["kind"] == "app":
        pass   # devices is a plugin field
    elif l.get("devices"):
        rows.append(("Developer says it works on", _e(", ".join(DEVICE_NAMES[d] for d in l["devices"]))))
    else:
        rows.append(("Devices", "not stated"))
    sup = l.get("support")
    if sup:
        rows.append(("Support", '<a href="%s" rel="noopener noreferrer">contact</a>, answers within %d days' % (_e(sup["contact"]), sup["response_days"])))
    rows.append(("Versions and updates", "see the developer's site"))
    dl = "".join("<dt>%s</dt><dd>%s</dd>" % r for r in rows)
    shot = ('<a class="shot" href="%s" rel="noopener noreferrer"><img src="%s" alt="%s screenshot" loading="lazy" referrerpolicy="no-referrer"></a>'
            % (_e(l["shop_url"]), _e(l["screenshot"]), _e(l["name"]))) if l.get("screenshot") else ""
    # grey, not red: red stays for things the catalog installs
    btns = '<a class="btn-l" href="%s" rel="sponsored noopener noreferrer">Visit developer\'s site &#8599;</a>' % _e(l["shop_url"])
    if l.get("demo_url"):
        btns += '<a class="btn-l" href="%s" rel="noopener noreferrer">Demo (developer\'s site)</a>' % _e(l["demo_url"])
    text = " ".join([l["name"], l["author"], l["summary"], l.get("style", "")] + l.get("tags", [])).lower()
    return ('<article class="card" data-kind="%s" data-price="%s" data-devices="%s" data-text="%s" data-order="%d" data-name="%s" data-author="%s" data-style="%s" data-source="%s" data-tags="%s" data-amount="%s">%s<header><div><h2>%s</h2>'
            '<div class="by">by %s</div></div></header><div class="tags">%s</div><p>%s</p><dl class="meta">%s</dl>'
            '<div class="actions">%s</div></article>'
            % (_e(l["kind"]), "free" if free else "paid", _e(" ".join(l.get("devices", []))), _e(text),
               order, _e(l["name"].lower()), _e(l["author"]), _e(l.get("style", "")), _e(l["source"]), _e(" ".join(l.get("tags", []))),
               amount(l["price"]), shot, _e(l["name"]), _e(l["author"]),
               "".join(tags), _e(l["summary"]), dl, btns))


def tab_html():
    """The section tab, at the right end of the Catalog page's section row (only when the build has listings)."""
    return ('<button type="button" role="tab" id="tab-other" class="tab-ext" aria-controls="panel-other" aria-selected="false" '
            'data-tab="other" tabindex="-1">%s</button>' % TITLE)


def panel_html(doc):
    """The section panel: intro, kinds and the device switch (moved in by the page script), search, grid. No install controls."""
    cards = "".join(card(l, i) for i, l in enumerate(doc["listings"]))
    ls = doc["listings"]

    def opts(label, vals, names=None):
        return ('<option value="">%s</option>' % label) + "".join(
            '<option value="%s">%s</option>' % (_e(v), _e((names or {}).get(v, v))) for v in sorted(vals, key=str.lower))
    styles = {l["style"] for l in ls if l.get("style")}
    tags = {t for l in ls for t in l.get("tags", [])}
    sorts = (("", "As listed"), ("name", "Name"), ("developer", "Developer"), ("price", "Price"), ("kind", "Kind"), ("source", "Source"))
    sort_opts = "".join('<option value="%s">%s</option>' % sv for sv in sorts)
    more = "".join(filter(None, [
        '<label>Style<select id="o-style">%s</select></label>' % opts("All styles", styles) if styles else "",
        '<label>Tag<select id="o-tag">%s</select></label>' % opts("All tags", tags) if tags else "",
        '<label>Developer<select id="o-dev">%s</select></label>' % opts("All developers", {l["author"] for l in ls}),
        '<label>Source<select id="o-source">%s</select></label>' % opts("Any source", {l["source"] for l in ls}, SOURCE_LABELS)]))
    kinds = "".join('<button type="button" role="tab" aria-selected="%s" data-okind="%s">%s <span class="n" id="n-o-%s"></span></button>'
                    % ("true" if k == "" else "false", k, label, k or "all")
                    for k, label in (("", "All"), ("instrument", "Instruments"), ("effect", "Effects"), ("app", "Apps")))
    return ('<div role="tabpanel" id="panel-other" aria-labelledby="tab-other" hidden>'
            '<p class="tabintro"><strong>%s</strong> %s</p>'
            '<div class="secbar"><div class="kinds" role="tablist" aria-label="Kinds" id="o-kinds">%s</div></div>'
            '<div class="tools main"><label class="search">Search<input id="o-q" type="search" placeholder="Name, developer or description"></label>'
            '<label>Price<select id="o-price"><option value="">Free and paid</option><option value="free">Free</option><option value="paid">Paid</option></select></label>'
            '<label>Sort by<select id="o-sort">%s</select></label></div>'
            '<div class="tools morebox">%s</div>'
            '<div class="status"><span id="o-count" aria-live="polite"></span><span>'
            '<button class="dir" type="button" id="o-dir" aria-label="Reverse sort order"></button> '
            '<button class="linkbtn" type="button" id="o-clear">Clear filters</button></span></div>'
            '<div class="grid" id="others">%s</div><p class="empty" id="o-empty" hidden>No listings match.</p></div>'
            % (_e(SUMMARY), _e(BANNER), kinds, sort_opts, more, cards))


def data_json(doc):
    """What the Catalog page's script needs for the "N more matches in Other sources" line: no URLs, just what search and filters match."""
    import json
    rows = [{"id": l["id"], "kind": l["kind"], "style": l.get("style", ""), "tags": l.get("tags", []), "devices": l.get("devices", []),
             "text": " ".join([l["name"], l["author"], l["summary"], l.get("style", "")] + l.get("tags", [])).lower()} for l in doc["listings"]]
    return json.dumps(rows, separators=(",", ":")).replace("<", "\\u003c")
