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
puts = []
state = {"regok": 1, "disk": "12.0 GB free", "tsel": 0, "targets": [{"name": "Internal", "path": "/a"}, {"name": "SD card", "path": "/b"}], "thumbs": {"offer": 1, "new": 3, "queued": 0},
         "locations": [{"name": "Internal", "info": "/media/internal", "state": "Listed by MPC", "path": "/a", "usable": 1, "default": 1, "k": 0, "candidate": 0, "queued": 0},
                       {"name": "SD card", "info": "/media/sd", "state": "Not in MPC's list", "path": "/b", "usable": 1, "default": 0, "k": 1, "candidate": 1, "queued": 0}],
         "patches": [{"id": "pad16", "title": "16-pad drum layout", "summary": "Sixteen pads.", "state": "unchecked", "reason": "", "also": "", "archok": 1, "pending": 0, "offer": 0, "restarts": 1}],
         "queued": 0, "ready": 0, "problem": "", "status_kind": 0, "version": "2.5.4", "device_api": 1, "arch": "aarch64", "model": "mpc-live-iii", "busy": 0, "apply": "", "downloading": 0, "status": "", "plugins": [
    {"id": ids[0], "name": "Alpha", "author": "x", "installed": "1.0.0", "latest": "1.0.0", "state": "installed", "files": 1},
    {"id": ids[1], "name": "Beta", "author": "x", "installed": "1.0.0", "latest": "1.2.0", "state": "update"},
    {"id": ids[2], "name": "Gamma", "author": "x", "installed": "", "latest": "1.0.0", "state": "install"}]}


class H(http.server.BaseHTTPRequestHandler):
    def log_message(self, *a): pass
    def do_GET(self):
        p = self.path.split("?")[0]
        if p == "/api/manifest": body, ct = json.dumps({"user_files": [{"path": "roms", "label": "ROMs", "rules": [{"ext": [".bin"], "label": "Test ROM", "size": 4}]}]}), "application/json"
        elif p == "/api/ls": body, ct = json.dumps([{"name": "old.bin", "size": 4}]), "application/json"
        else: body, ct = None, None
        if body is None: body, ct = {"/next": (shell, "text/html"), "/api/state": (json.dumps(state), "application/json"), "/classic": ("<h1>Plugin Manager</h1>built-in page", "text/html")}.get(p, (None, None))
        self.send_response(200 if body is not None else 404); self.send_header("Content-Type", ct or "text/plain"); self.end_headers()
        self.wfile.write((body or "").encode())


posts = []
def do_POST(self):
    p = self.path
    posts.append((p, self.headers.get("X-PM")))
    q = {k: v for k, v in (x.split("=", 1) for x in p.split("?", 1)[1].split("&"))} if "?" in p else {}
    pl = {x["id"]: x for x in state["plugins"]}
    if p.startswith("/api/queue") and self.headers.get("X-PM") == "1":
        x = pl[q["id"]]; d = q["do"]
        if d == "install": x["state"] = "q_install" if x["state"] == "install" else "q_update"
        elif d == "remove": x["state"] = "q_remove"
        elif d == "cancel": x["state"] = "install" if not x["installed"] else "installed"
        state["queued"] = sum(1 for y in state["plugins"] if y["state"].startswith("q_"))
        code = 200
    elif p.startswith(("/api/default", "/api/register", "/api/patch", "/api/target", "/api/thumbs", "/api/refresh", "/api/delfile")) and self.headers.get("X-PM") == "1": code = 200
    elif p.startswith("/api/apply") and self.headers.get("X-PM") == "1":
        if state.get("ready"): state.update(ready=0, apply="1\t2\tinstall\t%s\t1.0.0" % ids[2], busy=3)
        else: state["ready"] = 1
        code = 200
    else: code = 403
    self.send_response(code); self.send_header("Content-Type", "text/plain"); self.end_headers(); self.wfile.write(b"ok\n")
def do_PUT(self):
    n = int(self.headers.get("Content-Length", 0)); body = self.rfile.read(n)
    puts.append((self.path, self.headers.get("X-PM"), len(body)))
    self.send_response(200); self.send_header("Content-Type", "text/plain"); self.end_headers(); self.wfile.write(b"ok\n")
H.do_POST = do_POST; H.do_PUT = do_PUT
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
    check("sidebar: Manage group with Updates first", "manage" in pg.inner_text("#nav").lower() and pg.locator("#nav a:has-text('Installed') .n").first.inner_text() == "2" and pg.locator("#nav a:has-text('Updates') .n").inner_text() == "1", pg.inner_text("#nav")[:400])
    check("devices set from the CPU (Gen2 only)", pg.eval_on_selector_all("[data-devt]", "l=>l.filter(b=>b.getAttribute('aria-pressed')=='true').map(b=>b.dataset.devt).join()") == "gen2")
    check("no sign-in or bookmarks on the device's address", not pg.is_visible("#acct") and pg.locator(".bmk:visible").count() == 0)
    pg.goto(URL + "next#p-" + ids[1]); pg.wait_for_timeout(1500)
    pg.goto("about:blank"); pg.goto(URL + "next#p-" + ids[1]); pg.wait_for_selector(".pmact", timeout=15000)
    t = pg.inner_text("#view")
    check("plugin page: update mark with Update and Remove", "Update 1.2.0" in t and pg.locator("[data-pmd=install]").inner_text() == "Update" and pg.locator("[data-pmd=remove]").count() == 1 and "Send to my MPC" not in t)
    check("plugin page: no Follow or Bookmark button", pg.locator("[data-pfollow]:visible,[data-bm]:visible").count() == 0)
    pg.goto("about:blank"); pg.goto(URL + "next#all"); pg.wait_for_selector(".card", timeout=15000)
    marks = []
    for e in ents[:2]:
        pg.fill("#q", e["n"]); pg.wait_for_timeout(700); marks += pg.locator(".card .pmmark").all_inner_texts()
    check("cards: Installed and Update marks", any(m.startswith("Installed") for m in marks) and any(m.startswith("Update") for m in marks), marks)
    # Install, the bar, Apply twice (prepare, then the restart prompt), the step shown while MPC is stopped
    pg.goto("about:blank"); pg.goto(URL + "next#p-" + ids[2]); pg.wait_for_selector("[data-pmd=install]", timeout=15000)
    pg.click("[data-pmd=install]"); pg.wait_for_selector("#pmbar:has-text('1 change queued')", timeout=8000)
    check("Install posts with X-PM and the bar offers Apply", posts[-1] == ("/api/queue?id=%s&do=install" % ids[2], "1") and pg.is_visible("[data-pmd=apply]"), posts)
    check("the plugin page shows Queued: cancel", pg.wait_for_selector("[data-pmd=cancel]", timeout=8000) is not None)
    pg.click("[data-pmd=cancel]"); pg.wait_for_selector("[data-pmd=install]", timeout=8000); pg.wait_for_timeout(300)
    check("Cancel empties the queue and the bar", not pg.is_visible("#pmbar"))
    pg.click("[data-pmd=install]"); pg.wait_for_selector("[data-pmd=apply]", timeout=8000)
    pg.click("[data-pmd=apply]"); pg.wait_for_selector("#pmbar:has-text('Restart MPC and apply')", timeout=8000)
    pg.once("dialog", lambda d: d.accept()); pg.click("[data-pmd=apply]")
    pg.wait_for_selector("#pmbar:has-text('step 1 of 2')", timeout=8000)
    check("the apply step shows while MPC is stopped", "Installing" in pg.inner_text("#pmbar") and "Don't switch the MPC off" in pg.inner_text("#pmbar"), pg.inner_text("#pmbar"))
    state.update(apply="", busy=0, queued=0, ready=0); state["plugins"][2].update(installed="1.0.0", state="installed")
    pg.wait_for_selector("#pmbar", state="hidden", timeout=8000)
    # phase 3: the pages of this MPC
    def page(h, sel):
        pg.goto("about:blank"); pg.goto(URL + "next#" + h); pg.wait_for_selector(sel, timeout=15000)
    page("mpc-installed", "#view h1:has-text('Installed')")
    check("Installed lists the installed plugins with Remove", "Alpha" in pg.inner_text("#view") and "Beta" in pg.inner_text("#view") and pg.locator("[data-pmd=remove]").count() >= 2)
    check("Installed has kind filters", pg.locator(".pmfilter a").count() >= 2)
    pg.goto("about:blank"); pg.goto(URL + "next#mpc-installed:effect"); pg.wait_for_selector(".pmfilter", timeout=15000)
    check("an Effects filter keeps the effects", pg.locator("[data-pmd=remove]").count() >= 2)
    pg.goto("about:blank"); pg.goto(URL + "next"); pg.wait_for_selector(".pmhome", timeout=15000)
    check("Overview says what waits; sidebar has Manage then Discover", "1 update waiting" in pg.inner_text(".pmhome") and pg.inner_text("#nav").lower().index("manage") < pg.inner_text("#nav").lower().index("discover"))
    page("mpc-updates", "#view h1:has-text('Updates')")
    n = len(posts); pg.click("[data-pmx=updateall]"); pg.wait_for_timeout(600)
    check("Update all queues the update", any(p[0] == "/api/queue?id=%s&do=install" % ids[1] for p in posts[n:]), posts[n:])
    state["plugins"][1].update(state="update")
    page("mpc-locations", "#view h1:has-text('Locations')")
    check("Locations: default and register", "Default" in pg.inner_text("#view") and pg.locator("[data-pmx=register]").count() == 1)
    n = len(posts); pg.click("[data-pmx=register]"); pg.wait_for_timeout(500)
    check("Register posts the path", posts[n][0].startswith("/api/register?path=%2Fb") if len(posts) > n else False, posts[n:])
    page("mpc-patches", "#view h1:has-text('Patches')")
    n = len(posts); pg.click("[data-pmx=patch]"); pg.wait_for_timeout(500)
    check("Patches: Check posts and the restart warning shows", posts[n][0] == "/api/patch?id=pad16&do=check" and "Restarts MPC" in pg.inner_text("#view"), posts[n:])
    page("mpc-settings", "#view h1:has-text('Settings')")
    pg.select_option("select[data-pmx=target]", "1"); pg.wait_for_timeout(400)
    check("Settings: drive pick and thumbnails", posts[-1][0] == "/api/target?k=1" and pg.locator("[data-pmx=thumbs]").count() == 1, posts[-1])
    # the plugin's own files (ROMs): checked here, then copied
    page("p-" + ids[0], "#pmfiles:has-text('Your files')")
    wl = pg.locator("a:has-text('Works for me')").first.get_attribute("href") or ""
    check("Works for me links to the site, prefilled; no sign-in button", wl == SITE + "#p=%s&report=1.0.0&rdev=MPC%%20Live%%20III" % ids[0] and pg.locator("[data-report]").count() == 0 and not pg.locator(".signnote").first.is_visible(), wl)
    check("Your files lists what is there", "old.bin" in pg.inner_text("#pmfiles") and "ROMs" in pg.inner_text("#pmfiles"))
    good, bad = os.path.join(SITE_DIR, "..", "good.bin"), os.path.join(SITE_DIR, "..", "bad.bin")
    open(good, "wb").write(b"1234"); open(bad, "wb").write(b"12345")
    pg.set_input_files("input[data-pmf=add]", bad); pg.wait_for_selector("#pmfiles :text('the size is 5')", timeout=8000)
    check("a wrong file is refused here, nothing is sent", not puts, puts)
    pg.set_input_files("input[data-pmf=add]", good); pg.wait_for_selector("#pmfiles :text('copied')", timeout=8000)
    check("a right file is copied with X-PM", puts and puts[-1][0].startswith("/api/file?id=%s&path=roms&name=good.bin" % ids[0]) and puts[-1][1:] == ("1", 4), puts)
    state["queued"] = 0
    # closed source: the warning first; declined queues nothing; accepted adds accept=closed
    state["plugins"][2].update(installed="", state="install", closed=1)
    pg.goto("about:blank"); pg.goto(URL + "next#p-" + ids[2]); pg.wait_for_selector("[data-pmd=install]", timeout=15000)
    n = len(posts); pg.once("dialog", lambda d: d.dismiss()); pg.click("[data-pmd=install]"); pg.wait_for_timeout(500)
    check("closed source: declining the warning queues nothing", len(posts) == n)
    pg.once("dialog", lambda d: d.accept()); pg.click("[data-pmd=install]"); pg.wait_for_selector("[data-pmd=cancel]", timeout=8000)
    check("closed source: accepting sends accept=closed", posts[-1][0].endswith("&accept=closed"), posts[-1])
    state["plugins"][2].update(closed=0, state="installed", installed="1.0.0"); state["queued"] = 0
    check("no page errors", not errs, errs)
    for label, kw in (("the site is unreachable", {"gone": True}), ("the site speaks another api number", {"api": 2})):
        q = b.new_page(); site_route(q, **kw); q.goto(URL + "next"); q.wait_for_url(URL + "classic", timeout=15000)
        check("falls back to the built-in page when " + label, "built-in page" in q.inner_text("body"))
        q.close()
    q = b.new_page(); q.route(SITE + "**", lambda r: r.abort()); q.goto(URL + "next"); q.wait_for_url(URL + "classic", timeout=15000)
    check("falls back to the built-in page with no internet", "built-in page" in q.inner_text("body"))
    if os.environ.get("SHOTS"):
        for h in ("mpc-installed", "mpc-locations", "mpc-settings", "p-" + ids[0]):
            page(h, "#view h1, #view h2"); pg.wait_for_timeout(700); pg.screenshot(path=os.path.join(os.environ["SHOTS"], h[:12] + ".png"))
    b.close()
print("ALL PASS" if not fails else "FAILED: " + ", ".join(fails)); sys.exit(1 if fails else 0)
