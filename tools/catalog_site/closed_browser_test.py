"""Browser test of the closed-source plugins on the catalog page: the badge and flags, the All / Open / Closed filter, the warning above
the install steps, and what closed plugins are left out of (docs/CLOSED_SOURCE.md). Offline, headless Chromium. Run like browser_test.py:

  mkdir -p /tmp/closed && cp tools/catalog_site/fixture-catalog.json /tmp/closed/catalog.json
  cp tools/catalog_site/fixture-closed.json /tmp/closed/catalog-closed.json
  python3 tools/catalog_site.py --catalog /tmp/closed/catalog.json --out /tmp/closed/site
  docker run --rm -v /tmp/closed:/w -v "$PWD/tools/catalog_site":/t -w /w mpc-vst-html-art python3 /t/closed_browser_test.py /w/site/index.html [SHOTS_DIR]"""
import json
import sys
from playwright.sync_api import sync_playwright
URL = "file://" + sys.argv[1]
SHOTS = sys.argv[2] if len(sys.argv) > 2 else ""
fails = []
def check(name, cond, extra=""):
    print(("PASS " if cond else "FAIL ") + name + (" " + str(extra) if extra and not cond else ""))
    if not cond: fails.append(name)
def names(pg): return pg.locator("#grid article.card h2").all_inner_texts()
def shot(pg, name):
    if SHOTS: pg.screenshot(path=SHOTS + "/" + name + ".png")

with sync_playwright() as p:
    b = p.chromium.launch(); ctx = b.new_context(viewport={"width": 1280, "height": 900}); pg = ctx.new_page(); errs = []
    def service(r):   # the community service: counts for every card, one plugin's detail for the popup
        one = {"working": 2, "likes": 1, "versions": {"1.0.0": 2}, "devices": [], "recent": []}
        r.fulfill(status=200, content_type="application/json", headers={"access-control-allow-origin": "*"},
                  body=json.dumps({"counts": {"shut-synth": one}} if "/api/counts" in r.request.url else one))
    pg.route("https://*.workers.dev/**", service)
    pg.route("https://api.github.com/**", lambda r: r.abort())
    pg.on("pageerror", lambda e: errs.append(str(e))); pg.route("https://shots.invalid/**", lambda r: r.fulfill(status=404))
    pg.goto(URL); pg.wait_for_timeout(400)
    card = pg.locator("#grid article.card", has=pg.locator("h2", has_text="Shut Synth"))
    check("the closed plugin is in the main grid beside the open ones", card.count() == 1 and len(names(pg)) > 1, names(pg))
    check("its card carries the Closed source badge", card.locator(".tag.closed").inner_text().upper() == "CLOSED SOURCE")
    check("only closed cards carry it", pg.locator("#grid article.card .tag.closed").count() == 1)
    text = card.inner_text().upper()
    check("the card shows the flags found in the binary", "USES THE NETWORK" in text and "RUNS PROGRAMS" in text, text)
    check("the card offers no download and no install-list tick", card.locator(".dlmenu, [data-pick]").count() == 0)
    check("the source filter is shown, on All", pg.locator("#srcs").is_visible() and pg.locator('[data-src=""]').get_attribute("aria-pressed") == "true")
    total = len(names(pg))
    shot(pg, "site-grid")
    pg.click('[data-src="closed"]'); pg.wait_for_timeout(150)
    check("Closed lists only closed plugins, and says so in the link", names(pg) == ["SHUT SYNTH"] and "src=closed" in pg.evaluate("location.hash"), names(pg))
    check("the filter shows no warning", pg.locator(".closedwarn").count() == 0)
    shot(pg, "site-closed")
    pg.click('[data-src="open"]'); pg.wait_for_timeout(150)
    check("Open leaves it out", "SHUT SYNTH" not in names(pg) and len(names(pg)) >= 1, names(pg))
    pg.click('[data-src=""]'); pg.wait_for_timeout(150)
    check("All lists both again", len(names(pg)) == total, (total, names(pg)))
    pg.goto(URL + "#src=closed"); pg.wait_for_timeout(300)
    check("a shared link keeps the filter", names(pg) == ["SHUT SYNTH"], names(pg))
    pg.click("#clear"); pg.wait_for_timeout(150)
    check("Clear filters returns to All", len(names(pg)) == total)
    card.locator("a", has_text="How to install").click(); pg.wait_for_timeout(300)
    body = pg.locator("#modal-body")
    warn = body.locator(".closedwarn")
    check("the popup warns", warn.is_visible() and "Only install plugins from developers you trust" in warn.inner_text())
    check("the warning sits above the install steps", warn.bounding_box()["y"] < body.locator(".actions").first.bounding_box()["y"])
    check("it says what installing needs", "External Plugin Support" in body.inner_text() and "3.10.1" in body.inner_text())
    links = [a.get_attribute("href") for a in body.locator(".dlpop a").all()]
    check("the only download is the 3.10.1 SDK zip", len(links) == 1 and links[0].endswith("-mpc-sdk.zip"), links)
    strip = body.locator('[data-sig="shut-synth"]')
    check("the community strip works as on any card", strip.count() == 1 and "2 working" in strip.inner_text() and body.locator("[data-sig-detail]").count() == 1)
    shot(pg, "site-popup")
    pg.keyboard.press("Escape"); pg.wait_for_timeout(200)
    pg.goto(URL + "#sel=shut-synth"); pg.wait_for_timeout(300)
    check("a link can't put it in the install command", pg.locator("#inst").is_hidden())
    pg.set_viewport_size({"width": 390, "height": 844}); pg.goto(URL + "#src=closed"); pg.wait_for_timeout(400)
    check("phone width: no sideways scroll", pg.evaluate("document.documentElement.scrollWidth <= window.innerWidth"), pg.evaluate("document.documentElement.scrollWidth"))
    shot(pg, "site-phone")
    check("no script errors", not errs, errs)
    b.close()
print("%d failed" % len(fails)); sys.exit(1 if fails else 0)
