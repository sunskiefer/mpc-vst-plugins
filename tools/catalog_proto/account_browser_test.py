"""Browser test of the v2 site's community account (sign-in, likes, Works for me, a Plugin Manager prefill). The service is MOCKED (no network, no real
account); nothing here talks to the real one. Not run in CI (needs Chromium); run by hand after changing the account code in app.js:

  python3 tools/catalog_browse.py --catalog <catalog.json> --out /tmp/v2 --cache /tmp/shots --no-fetch
  python3 tools/catalog_proto/account_browser_test.py /tmp/v2 <a plugin id in that catalog>
"""
import http.server, json, os, socketserver, sys, threading
from playwright.sync_api import sync_playwright

SITE, PID = sys.argv[1], sys.argv[2]
SIG = "https://openmpc-signals.open-mpc.workers.dev"
CORS = {"access-control-allow-origin": "*", "access-control-allow-headers": "*", "access-control-allow-methods": "*", "access-control-expose-headers": "set-auth-token"}
fails, log = [], []


def check(name, cond, extra=""):
    print(("PASS " if cond else "FAIL ") + name + (" " + str(extra) if extra and not cond else ""))
    if not cond:
        fails.append(name)


def handler(route):
    req = route.request
    path = req.url[len(SIG):]
    if req.method == "OPTIONS":
        return route.fulfill(status=204, headers=CORS)
    log.append((req.method, path, req.post_data, req.headers.get("authorization")))
    j = {**CORS, "content-type": "application/json"}
    if path.startswith("/api/auth/one-time-token/verify"):
        return route.fulfill(status=200, headers={**j, "set-auth-token": "tok123"}, body="{}")
    if path == "/api/me":
        return route.fulfill(status=200, headers=j, body=json.dumps({"user": {"name": "Fan"}, "likes": [PID], "reports": [], "feedUrl": None}))
    return route.fulfill(status=200, headers=j, body='{"created":true}')


class Quiet(http.server.SimpleHTTPRequestHandler):
    def __init__(self, *a, **k):
        super().__init__(*a, directory=SITE, **k)

    def log_message(self, *a):
        pass


srv = socketserver.TCPServer(("127.0.0.1", 0), Quiet)
threading.Thread(target=srv.serve_forever, daemon=True).start()
BASE = "http://127.0.0.1:%d/index.html" % srv.server_address[1]
dlg = "document.getElementById('sigdlg') && document.getElementById('sigdlg').open"
with sync_playwright() as p:
    b = p.chromium.launch(executable_path=os.environ.get("CHROMIUM", "/opt/pw-browsers/chromium"))
    pg = b.new_page(viewport={"width": 1280, "height": 900})
    errs = []
    pg.on("pageerror", lambda e: errs.append(str(e)))
    pg.route(SIG + "/**", handler)
    pg.goto(BASE + "#p-" + PID); pg.wait_for_timeout(900)
    pg.click("button.like"); pg.wait_for_timeout(300)
    check("signed out: a like asks for sign-in", pg.evaluate(dlg) and pg.locator("#sigdlg [data-sigprov]").count() == 3)
    check("signed out: nothing was sent to the service", not [l for l in log if l[1].startswith("/api/like")])
    pg.evaluate("localStorage.clear()")
    pg.goto("about:blank"); pg.goto(BASE + "#p=%s&report=0.0.1&rdev=MPC%%20One" % PID); pg.wait_for_timeout(900)
    check("a Plugin Manager prefill opens sign-in when signed out and is kept", pg.evaluate(dlg) and '"version":"0.0.1"' in (pg.evaluate("localStorage.getItem('openmpc-signals-pending')") or ""))
    pg.goto("about:blank"); pg.goto(BASE + "#ott=abc123"); pg.wait_for_timeout(1200)
    check("the one-time token is verified and the token kept", pg.evaluate("localStorage.getItem('openmpc-signals-token')") == "tok123" and [l[2] for l in log if "verify" in l[1]] == ['{"token":"abc123"}'])
    check("the page lands on the plugin from the prefill, signed in", pg.evaluate("location.hash") == "#p-" + PID and pg.locator("#acct").inner_text().strip() == "Fan")
    check("the prefilled report dialog opens with the device", pg.evaluate(dlg) and pg.evaluate("document.querySelector('#sigform select[name=device]').value") == "MPC One")
    pg.fill("#sigform input[name=os]", "3.10.1"); pg.click("#sigform [type=submit]"); pg.wait_for_timeout(600)
    rep = [l for l in log if l[1] == "/api/working"]
    check("the report is sent with the bearer token", len(rep) == 1 and rep[0][3] == "Bearer tok123" and json.loads(rep[0][2])["os"] == "3.10.1")
    check("the button then says Reported", "Reported" in pg.locator("[data-report]").inner_text())
    n0 = int(pg.locator("button.like span").inner_text())
    pg.click("button.like"); pg.wait_for_timeout(500)
    check("an unlike is sent and the count drops (never below 0)", [l[0] for l in log if l[1] == "/api/like"] == ["DELETE"] and int(pg.locator("button.like span").inner_text()) == max(0, n0 - 1))
    pg.click("#acct summary"); pg.click("[data-sigout]"); pg.wait_for_timeout(400)
    check("sign out forgets the token", pg.locator("#acct").inner_text().strip() == "Sign in" and pg.evaluate("localStorage.getItem('openmpc-signals-token')") is None)
    check("no page errors", not errs, errs)
    b.close()
srv.shutdown()
print("FAILED: %s" % fails if fails else "ALL PASS")
sys.exit(1 if fails else 0)
