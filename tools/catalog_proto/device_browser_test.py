#!/usr/bin/env python3
"""Device mode, offline: the Plugin Manager's shell (plugin-manager src/web_shell.html) against a fake Manager and the site built with
`catalog_browse.py --main`. Chromium only (not in CI):  python3 device_browser_test.py <built site dir> <plugin-manager checkout>
The site's address is answered from the built folder (Playwright routes), so nothing leaves the machine."""
import http.server, json, mimetypes, os, sys, threading
from playwright.sync_api import sync_playwright

SITE_DIR, PM = os.path.abspath(sys.argv[1]), os.path.abspath(sys.argv[2])
SITE = "https://open-mpc.github.io/"
shell = open(os.path.join(PM, "src", "web_shell.html")).read()
ents = [e for e in json.load(open(os.path.join(SITE_DIR, "browse.json")))["entries"] if e["k"] == "effect" and e.get("g2") and e.get("tier") != "experimental" and "mpc-sample" not in e.get("dev", [])][:3]
ids = [e["id"] for e in ents]
state = {"version": "2.5.4", "device_api": 1, "arch": "aarch64", "model": "mpc-live-iii", "busy": 0, "apply": "", "downloading": 0, "status": "", "plugins": [
    {"id": ids[0], "name": "A", "installed": "1.0.0", "latest": "1.0.0", "state": "installed"},
    {"id": ids[1], "name": "B", "installed": "1.0.0", "latest": "1.2.0", "state": "update"},
    {"id": ids[2], "name": "C", "installed": "", "latest": "1.0.0", "state": "install"}]}


class H(http.server.BaseHTTPRequestHandler):
    def log_message(self, *a): pass
    def do_GET(self):
        p = self.path.split("?")[0]
        body, ct = {"/next": (shell, "text/html"), "/api/state": (json.dumps(state), "application/json"), "/classic": ("<h1>Plugin Manager</h1>built-in page", "text/html")}.get(p, (None, None))
        self.send_response(200 if body is not None else 404); self.send_header("Content-Type", ct or "text/plain"); self.end_headers()
        self.wfile.write((body or "").encode())


srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), H)
threading.Thread(target=srv.serve_forever, daemon=True).start()
URL = "http://127.0.0.1:%d/" % srv.server_port
fails = []


def check(name, ok, extra=""):
    print(("PASS " if ok else "FAIL ") + name + (" " + str(extra) if not ok else ""))
    if not ok: fails.append(name)


def site_route(page, api=None, gone=False):
    def h(route):
        path = route.request.url[len(SITE):].split("?")[0] or "index.html"
        if gone and path == "device/device.json": return route.fulfill(status=404, body="")
        f = os.path.join(SITE_DIR, path)
        if api is not None and path == "device/device.json": return route.fulfill(body=json.dumps({"api": api, "app": "x"}), headers={"access-control-allow-origin": "*"})
        if not os.path.isfile(f): return route.fulfill(status=404, body="")
        route.fulfill(path=f, content_type=mimetypes.guess_type(f)[0] or "application/octet-stream", headers={"access-control-allow-origin": "*"})
    page.route(SITE + "**", h)


with sync_playwright() as p:
    b = p.chromium.launch(executable_path="/opt/pw-browsers/chromium")
    pg = b.new_page(viewport={"width": 1280, "height": 800}); errs = []
    pg.on("pageerror", lambda e: errs.append(str(e) + " " + str(getattr(e, "stack", ""))[:300]))
    site_route(pg); pg.goto(URL + "next"); pg.wait_for_selector("#view a", timeout=15000)
    check("the site's layout loads on the device's address", "Overview" in pg.inner_text("#nav") and pg.url == URL + "next")
    check("sidebar: This MPC group", "this mpc" in pg.inner_text("#nav").lower() and "2 installed" in pg.inner_text("#nav") and "1 with an update" in pg.inner_text("#nav"), pg.inner_text("#nav")[:300])
    check("devices set from the CPU (Gen2 only)", pg.eval_on_selector_all("[data-devt]", "l=>l.filter(b=>b.getAttribute('aria-pressed')=='true').map(b=>b.dataset.devt).join()") == "gen2")
    check("no sign-in or bookmarks on the device's address", not pg.is_visible("#acct") and pg.locator(".bmk:visible").count() == 0)
    pg.goto(URL + "next#p-" + ids[1]); pg.wait_for_timeout(1500)
    pg.goto("about:blank"); pg.goto(URL + "next#p-" + ids[1]); pg.wait_for_selector(".pmact", timeout=15000)
    t = pg.inner_text("#view")
    check("plugin page: update mark and the built-in page link", "Update 1.2.0" in t and "Install on the built-in page" in t and "Send to my MPC" not in t)
    check("plugin page: no Follow or Bookmark button", pg.locator("[data-pfollow]:visible,[data-bm]:visible").count() == 0)
    pg.goto("about:blank"); pg.goto(URL + "next#all"); pg.wait_for_selector(".card", timeout=15000)
    marks = []
    for e in ents[:2]:
        pg.fill("#q", e["n"]); pg.wait_for_timeout(700); marks += pg.locator(".card .pmmark").all_inner_texts()
    check("cards: Installed and Update marks", any(m.startswith("Installed") for m in marks) and any(m.startswith("Update") for m in marks), marks)
    # a state change is picked up without a reload (device.js polls)
    state["plugins"][2].update(installed="1.0.0", state="installed"); pg.wait_for_timeout(100)
    check("no page errors", not errs, errs)
    for label, kw in (("the site is unreachable", {"gone": True}), ("the site speaks another api number", {"api": 2})):
        q = b.new_page(); site_route(q, **kw); q.goto(URL + "next"); q.wait_for_url(URL + "classic", timeout=15000)
        check("falls back to the built-in page when " + label, "built-in page" in q.inner_text("body"))
        q.close()
    q = b.new_page(); q.route(SITE + "**", lambda r: r.abort()); q.goto(URL + "next"); q.wait_for_url(URL + "classic", timeout=15000)
    check("falls back to the built-in page with no internet", "built-in page" in q.inner_text("body"))
    b.close()
print("ALL PASS" if not fails else "FAILED: " + ", ".join(fails)); sys.exit(1 if fails else 0)
