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


def gh(route):
    u = route.request.url
    j = {**CORS, "content-type": "application/json"}
    if "/issues" in u:
        return route.fulfill(status=200, headers=j, body=json.dumps([
            {"number": 7, "title": "Crash on load", "html_url": "https://github.com/x/y/issues/7", "comments": 2, "created_at": "2026-12-02T00:00:00Z", "state": "open", "body": "v9.9.9 not a real one"},
            {"number": 6, "title": "Old thing", "html_url": "https://github.com/x/y/issues/6", "comments": 0, "created_at": "2020-01-01T00:00:00Z", "state": "closed", "closed_at": "2020-01-02T00:00:00Z"},
            {"number": 5, "title": "A pull request", "html_url": "https://github.com/x/y/pull/5", "pull_request": {}, "created_at": "2026-12-03T00:00:00Z", "state": "open"}]))
    return route.fulfill(status=200, headers=j, body=json.dumps({"has_issues": True, "has_discussions": False}))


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
        return route.fulfill(status=200, headers=j, body=json.dumps({"user": {"name": "Fan"}, "likes": [PID], "reports": [], "follows": [], "feedUrl": None}))
    if path.startswith("/api/plugin?id="):
        return route.fulfill(status=200, headers=j, body=json.dumps({"id": PID, "working": 5, "likes": 2, "versions": {}, "devices": [{"device": "MPC Live II", "os": "3.9.1", "n": 3}],
                                                                    "recent": [{"date": "2026-12-01", "version": "1.0.0", "device": "Force", "os": "3.9.1"}]}))
    if path == "/api/follow":
        return route.fulfill(status=200, headers=j, body='{"feedUrl":"https://feed.test/feed/secret1.xml"}')
    if path == "/api/feed/rotate":
        return route.fulfill(status=200, headers=j, body='{"feedUrl":"https://feed.test/feed/secret2.xml"}')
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
    pg.route("https://api.github.com/**", gh)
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
    check("Community: devices, latest reports and the person's own report with Withdraw", "MPC Live II" in pg.locator("#community").inner_text() and "5" in pg.locator("#community").inner_text() and pg.locator("[data-wd]").count() == 1, pg.locator("#community").inner_text())
    check("GitHub issues are placed under versions (pull requests left out; unknown version falls to the date)", "issue" in pg.locator("#ghsum").inner_text() and pg.locator("#vtable [data-vi]").count() >= 1 and "#5" not in pg.locator("#view").inner_text(), pg.locator("#ghsum").inner_text())
    pg.locator("#vtable [data-vi]").first.click()
    check("a version's issues expand", pg.locator("#vtable tr.vi:not([hidden])").count() == 1)
    check("the button then says Reported", "Reported" in pg.locator("[data-report]").inner_text())
    pg.click("[data-wd]"); pg.wait_for_timeout(600)
    check("Withdraw is sent and the report goes", [l[0] for l in log if l[1] == "/api/working"] == ["POST", "DELETE"] and pg.locator("[data-wd]").count() == 0)
    n0 = int(pg.locator("button.like span").inner_text())
    pg.click("button.like"); pg.wait_for_timeout(500)
    check("an unlike is sent and the count drops (never below 0)", [l[0] for l in log if l[1] == "/api/like"] == ["DELETE"] and int(pg.locator("button.like span").inner_text()) == max(0, n0 - 1))
    # following: a plugin, the feed address, unfollow
    pg.click("[data-pfollow]"); pg.wait_for_timeout(500)
    check("Follow is sent and the button says Following", [l[0] for l in log if l[1] == "/api/follow"] == ["POST"] and "Following" in pg.locator("[data-pfollow]").inner_text())
    pg.goto(BASE + "#following"); pg.wait_for_timeout(600)
    check("the Following page shows the feed address and the followed plugin", pg.locator("#feedaddr").input_value().endswith("secret1.xml") and pg.locator(".mine li").count() == 1)
    pg.click("[data-rotatefeed]"); pg.wait_for_timeout(500)
    check("Regenerate shows the new address", pg.locator("#feedaddr").input_value().endswith("secret2.xml") and "no longer works" in pg.locator("#feednote").inner_text())
    pg.click(".mine [data-pfollow]"); pg.wait_for_timeout(500)
    check("Unfollow is sent and the list empties", [l[0] for l in log if l[1] == "/api/follow"] == ["POST", "DELETE"] and pg.locator(".mine li").count() == 0)
    pg.click("#acct summary"); pg.click("[data-sigout]"); pg.wait_for_timeout(400)
    check("sign out forgets the token", pg.locator("#acct").inner_text().strip() == "Sign in" and pg.evaluate("localStorage.getItem('openmpc-signals-token')") is None)
    check("no page errors", not errs, errs)
    b.close()
srv.shutdown()
print("FAILED: %s" % fails if fails else "ALL PASS")
sys.exit(1 if fails else 0)
