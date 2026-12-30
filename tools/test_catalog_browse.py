#!/usr/bin/env python3
"""tools/catalog_browse.py: the v2 site's browse index, offline (a fake fetch, no network)."""
import json
import os
import shutil
import sys
import tempfile
import unittest
import urllib.error

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import catalog_browse  # noqa: E402

FIX = os.path.join(HERE, "catalog_site", "fixture-catalog.json")


class BrowseTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.tmp)

    def test_screenshots_are_fetched_once_and_failures_only_warn(self):
        plugins = [{"id": "a", "screenshot": "https://x/a.png"}, {"id": "b", "screenshot": "https://x/b.png"},
                   {"id": "c"}, {"id": "d", "screenshot": "http://x/d.png"}]
        calls = []

        def get(url):
            calls.append(url)
            if url.endswith("b.png"):
                raise OSError("boom")
            return b"img"
        cache = os.path.join(self.tmp, "shots")
        self.assertEqual(catalog_browse.fetch_screenshots(plugins, cache, get), 1)
        self.assertEqual(sorted(os.listdir(cache)), ["a", "a.url"])   # no .part left, none for http or missing
        self.assertEqual(catalog_browse.fetch_screenshots(plugins, cache, get), 0)   # only b is tried again, and fails again
        self.assertEqual(calls.count("https://x/a.png"), 1)
        self.assertEqual(calls.count("https://x/b.png"), 2)

    def test_a_busy_server_is_retried_and_a_new_address_is_fetched_again(self):
        catalog_browse.SHOT_DELAYS, old = (0, 0, 0), catalog_browse.SHOT_DELAYS
        self.addCleanup(setattr, catalog_browse, "SHOT_DELAYS", old)
        answers = [urllib.error.URLError("503"), b"one"]

        def get(url):
            a = answers.pop(0)
            if isinstance(a, Exception):
                raise a
            return a
        cache = os.path.join(self.tmp, "shots")
        self.assertEqual(catalog_browse.fetch_screenshots([{"id": "a", "screenshot": "https://x/v1.png"}], cache, get), 1)
        answers = [urllib.error.URLError("down")] * 4   # the new address fails every try: the older picture stays
        self.assertEqual(catalog_browse.fetch_screenshots([{"id": "a", "screenshot": "https://x/v2.png"}], cache, get), 0)
        self.assertEqual((answers, open(os.path.join(cache, "a"), "rb").read()), ([], b"one"))
        answers = [b"two"]
        self.assertEqual(catalog_browse.fetch_screenshots([{"id": "a", "screenshot": "https://x/v2.png"}], cache, get), 1)

    def test_the_pictures_of_scripts_with_a_helper_are_fetched_too(self):
        cat = os.path.join(self.tmp, "catalog.json")
        shutil.copy(FIX, cat)
        asked = []
        for name, fake in (("scripts_with_helper", lambda c: [{"id": "helped", "title": "Helped", "screenshot": "https://x/h.png"}] if c == cat else []),
                           ("fetch_screenshots", lambda plugins, cache: asked.extend(p["id"] for p in plugins) or 0)):
            self.addCleanup(setattr, catalog_browse, name, getattr(catalog_browse, name))
            setattr(catalog_browse, name, fake)
        catalog_browse.main(["--catalog", cat, "--out", os.path.join(self.tmp, "v2"), "--cache", os.path.join(self.tmp, "c"), "--counts", ""])
        self.assertIn("helped", asked)

    def test_it_writes_the_index_the_page_and_the_sheets(self):
        out = os.path.join(self.tmp, "v2")
        catalog_browse.main(["--catalog", FIX, "--out", out, "--cache", os.path.join(self.tmp, "c"), "--no-fetch"])
        for f in ("index.html", "app.js", "app.css", "browse.json"):
            self.assertTrue(os.path.exists(os.path.join(out, f)), f)
        idx = json.load(open(os.path.join(out, "browse.json")))
        ids = {e["id"] for e in idx["entries"]}
        cat = json.load(open(FIX))
        self.assertTrue(ids >= {p["id"] for p in cat["plugins"] if p.get("versions")})
        self.assertEqual([x["slug"] for x in idx["pages"]][-1], "support")   # the Guides group, in menu order
        self.assertTrue(idx["support"]["url"].startswith("https://") and idx["support"]["goal"] > 0)   # the Support card
        self.assertTrue(idx["apps"] and all(a["platforms"] and a["release"].startswith("https://") for a in idx["apps"]))   # Companion Apps
        self.assertIn("android", idx["platformNames"])
        self.assertTrue(idx["systems"] and all(x["download"]["sha256"] and x["device"] in ("mpc", "mpc-sample") for x in idx["systems"]))   # the Apps shelf
        self.assertFalse(idx["counts"])                              # --no-fetch: no community counts
        self.assertTrue(all(e["t"] == -1 for e in idx["entries"]))   # and no thumbnails


    def test_other_sources_reach_the_index(self):
        shutil.copy(FIX, os.path.join(self.tmp, "catalog.json"))
        fix = json.load(open(os.path.join(HERE, "catalog_site", "fixture-listings.json")))
        with open(os.path.join(self.tmp, "listings.json"), "w") as f:
            json.dump(fix, f)
        self.assertEqual(catalog_browse.other_sources(os.path.join(self.tmp, "catalog.json")), fix["listings"])
        self.assertEqual(catalog_browse.other_sources(os.path.join(self.tmp, "none", "catalog.json")), [])
        fix["listings"][0]["shop_url"] = "javascript:alert(1)"
        with open(os.path.join(self.tmp, "listings.json"), "w") as f:
            json.dump(fix, f)
        with self.assertRaises(SystemExit):
            catalog_browse.other_sources(os.path.join(self.tmp, "catalog.json"))


class TileTest(unittest.TestCase):
    """The Plugin Manager's raw tiles (tools/catalog_proto/build.py write_tiles): a format the device draws with no image decoder."""

    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.tmp)
        sys.path.insert(0, os.path.join(HERE, "catalog_proto"))
        import build as b
        self.b = b
        from PIL import Image
        self.Image = Image

    def decode(self, data):
        self.assertEqual(data[:4], b"PMT1")
        w, h = int.from_bytes(data[4:6], "little"), int.from_bytes(data[6:8], "little")
        self.assertEqual(len(data), 8 + w * h * 2)
        return w, h, [int.from_bytes(data[8 + 2 * i:10 + 2 * i], "little") for i in range(w * h)]

    def test_a_tile_is_cropped_to_2_to_1_and_holds_the_colours(self):
        im = self.Image.new("RGB", (400, 400), (255, 0, 0))   # square: the middle 400 x 200 is kept
        im.paste((0, 0, 255), (0, 0, 400, 100))               # the top quarter is cut away
        w, h, px = self.decode(self.b.tile_bytes(im, (136, 68)))
        self.assertEqual((w, h), (136, 68))
        self.assertEqual(px[0], 0xF800)                       # red, 5 6 5
        self.assertEqual(px[-1], 0xF800)
        wide = self.Image.new("RGB", (800, 200), (0, 255, 0))
        w, h, px = self.decode(self.b.tile_bytes(wide, (224, 112)))
        self.assertEqual((w, h, px[100]), (224, 112, 0x07E0))  # green

    def test_apps_and_controller_scripts_get_tiles_but_no_sheet_cell(self):
        data, shots, out = (os.path.join(self.tmp, d) for d in ("data", "shots", "site"))
        os.makedirs(data)
        os.makedirs(shots)
        json.dump({"plugins": []}, open(os.path.join(data, "catalog.json"), "w"))
        json.dump({"plugins": []}, open(os.path.join(data, "catalog-closed.json"), "w"))
        self.b.Image.new("RGB", (640, 400), (200, 0, 0)).save(os.path.join(shots, "an-app"), "PNG")
        self.b.main(data, shots, out, {"systems": [{"id": "an-app"}], "controllers": [{"id": "no-picture"}]})
        self.assertEqual(list(json.load(open(os.path.join(out, "tiles", "index.json")))["tiles"]), ["an-app"])
        self.assertFalse(os.path.exists(os.path.join(out, "sheets", "s0.jpg")))

    def test_tiles_and_their_index_are_written_and_named_by_their_bytes(self):
        shots = os.path.join(self.tmp, "shots")
        os.makedirs(shots)
        self.Image.new("RGB", (640, 320), (10, 200, 90)).save(os.path.join(shots, "good"), "PNG")
        open(os.path.join(shots, "bad"), "wb").write(b"not an image")
        out = os.path.join(self.tmp, "out")
        idx = self.b.write_tiles(out, [os.path.join(shots, "good"), os.path.join(shots, "bad")])
        self.assertEqual(list(idx), ["good"])                  # the unreadable one is left out
        listing = json.load(open(os.path.join(out, "tiles", "index.json")))
        self.assertEqual(listing["tiles"], idx)
        self.assertEqual(listing["small"], [136, 68])
        hs, hl = idx["good"]
        self.assertEqual(sorted(os.listdir(os.path.join(out, "tiles"))), sorted(["index.json", "good.s.%s.pmt" % hs, "good.l.%s.pmt" % hl]))
        small = open(os.path.join(out, "tiles", "good.s.%s.pmt" % hs), "rb").read()
        self.assertEqual(self.decode(small)[:2], (136, 68))
        self.assertEqual(self.decode(open(os.path.join(out, "tiles", "good.l.%s.pmt" % hl), "rb").read())[:2], (224, 112))
        import hashlib
        self.assertEqual(hashlib.sha256(small).hexdigest()[:12], hs)
        again = self.b.write_tiles(os.path.join(self.tmp, "out2"), [os.path.join(shots, "good")])
        self.assertEqual(again, {"good": [hs, hl]})            # the same picture gives the same names


class MainSiteTest(unittest.TestCase):
    """--main: the v2 app takes over the site root and the previous layout moves to classic.html."""

    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.tmp, True)

    def classic(self, body="<head>\n<script>if(/[?&]v2=1\\b/.test(location.search))" + catalog_browse.CLASSIC_REDIRECT + "</script></head><body><p>hi</p></body>"):
        with open(os.path.join(self.tmp, "index.html"), "w") as f:
            f.write(body)

    def test_the_old_index_becomes_classic_html_with_a_way_back(self):
        self.classic()
        catalog_browse.make_main(self.tmp)
        self.assertFalse(os.path.exists(os.path.join(self.tmp, "index.html")))
        c = open(os.path.join(self.tmp, "classic.html")).read()
        self.assertIn('location.replace("index.html"+location.hash)', c)   # ?v2=1 now leads to the root
        self.assertNotIn('"v2/"', c)
        self.assertIn("Try the new layout", c)

    def test_it_stops_when_the_site_is_not_what_it_expects(self):
        with self.assertRaises(SystemExit):
            catalog_browse.make_main(self.tmp)                    # no index.html
        self.classic("<head></head><body></body>")
        with self.assertRaises(SystemExit):
            catalog_browse.make_main(self.tmp)                    # the ?v2=1 line was renamed: fail the build, not the site

    def test_a_full_main_build(self):
        self.classic()
        catalog_browse.main(["--main", "--catalog", FIX, "--out", self.tmp, "--cache", os.path.join(self.tmp, "c"), "--no-fetch"])
        for f in ("index.html", "classic.html", "app.js", "app.css", "browse.json", "v2/index.html", "guides/guide.js"):
            self.assertTrue(os.path.exists(os.path.join(self.tmp, f)), f)
        idx = open(os.path.join(self.tmp, "index.html")).read()
        self.assertIn("classic=1", idx)
        self.assertIn('id="gen"', idx)                            # app.js writes the catalog date there
        self.assertNotIn("(preview)", idx)
        self.assertIn("feed/", open(os.path.join(self.tmp, "app.js")).read())
        self.assertNotIn("'../feed/'", open(os.path.join(self.tmp, "app.js")).read())
        self.assertIn('location.replace("../"', open(os.path.join(self.tmp, "v2", "index.html")).read())
        for g in os.listdir(os.path.join(self.tmp, "guides")):    # guide fragments link to the site's own pages, not ../
            if g.endswith(".html"):
                self.assertNotIn('href="../', open(os.path.join(self.tmp, "guides", g)).read(), g)


    def test_device_files_carry_the_contract_and_absolute_addresses(self):
        self.classic()
        catalog_browse.main(["--main", "--catalog", FIX, "--out", self.tmp, "--cache", os.path.join(self.tmp, "c"), "--no-fetch"])
        d = os.path.join(self.tmp, "device")
        man = json.load(open(os.path.join(d, "device.json")))
        self.assertEqual(man["api"], catalog_browse.DEVICE_API)
        page = open(os.path.join(d, "page.html")).read()
        for f in ("app.css", "device.css", "device.js", "app.js"):
            self.assertIn(catalog_browse.SITE_URL + "device/" + f, page)
        self.assertLess(page.index("device/device.js"), page.index("device/app.js"))   # PMD exists before app.js reads it
        self.assertIn('id="gen"', page)
        self.assertEqual(open(os.path.join(d, "app.js")).read(), open(os.path.join(catalog_browse.HERE, "catalog_proto", "app.js")).read())   # one app, two homes (the root copy only differs in its feed address)


class GuideTest(unittest.TestCase):
    def test_guide_links_stay_inside_the_v2_page(self):
        slugs = {"install", "faq", "support"}
        f = lambda h: catalog_browse.guide_links(h, "faq", slugs)
        self.assertEqual(f('<a href="install.html">x</a>'), '<a href="#guide-install">x</a>')
        self.assertEqual(f('<a href="install.html#mpc-os-2-x">x</a>'), '<a href="#guide-install:mpc-os-2-x">x</a>')
        self.assertEqual(f('<a href="#the-web-page">x</a>'), '<a href="#guide-faq:the-web-page">x</a>')
        self.assertEqual(f('<a href="index.html">x</a>'), '<a href="#overview">x</a>')
        self.assertEqual(f('<a href="patches.html">x</a>'), '<a href="#patches">x</a>')   # the Device Patches page
        self.assertEqual(f('<a href="other.html">x</a>'), '<a href="../other.html">x</a>')   # a page v2 has no copy of: the current site's
        self.assertEqual(f('<a href="https://github.com/x">x</a>'), '<a href="https://github.com/x">x</a>')

    def test_the_guides_are_written_with_their_script_and_images(self):
        out = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, out)
        catalog_browse.build_guides(out, catalog_browse.catalog_site.support_goal())
        names = set(os.listdir(os.path.join(out, "guides")))
        self.assertTrue({"support.html", "install.html", "guide.js"} <= names)
        self.assertIn("supportcard", open(os.path.join(out, "guides", "support.html")).read())   # the goal card replaced {{support-goal}}
        self.assertNotIn("{{support-goal}}", open(os.path.join(out, "guides", "support.html")).read())
        js = open(os.path.join(out, "guides", "guide.js")).read()
        self.assertIn("DriveWrite", js)
        self.assertNotIn("/*EASY_PIN*/", js)   # the pinned stick was filled in
        self.assertTrue(os.path.isdir(os.path.join(out, "img")))
        pids = [x["id"] for x in catalog_browse.device_patches()]
        self.assertTrue(pids and all("patch-%s.html" % i in names for i in pids))   # one guide per device patch
        self.assertNotIn("patches.html", names)   # the overview is the v2 page, not a guide fragment

    def test_device_patches_carry_what_the_card_shows(self):
        for x in catalog_browse.device_patches():
            self.assertRegex(x["script"]["sha256"], r"^[0-9a-f]{64}$")
            self.assertTrue(x["modifies"] and x["backup"] and x["os"])
            self.assertNotIn("UNTESTED", x["summary"])


class ItemSharePagesTest(unittest.TestCase):
    def test_scripts_and_patches_get_a_share_page_and_controllers_do_not(self):
        out = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, out)
        os.makedirs(os.path.join(out, "p"))
        with open(os.path.join(out, "p", "taken.html"), "w") as f:
            f.write("a plugin's page")
        x = {"title": "A <b>", "author": "me", "summary": "Does it."}
        scripts = [dict(x, id="helper", kind="script"), dict(x, id="taken", kind="script"), dict(x, id="../up", kind="script"), dict(x, id="knobs")]
        self.assertEqual(catalog_browse.item_share_pages(out, scripts, [dict(x, id="pad")]), 2)
        self.assertEqual(sorted(os.listdir(os.path.join(out, "p"))), ["helper.html", "patch-pad.html", "taken.html"])
        self.assertEqual(open(os.path.join(out, "p", "taken.html")).read(), "a plugin's page")
        page = open(os.path.join(out, "p", "patch-pad.html")).read()
        self.assertIn('"../index.html#p=patch-pad"', page)
        self.assertIn('property="og:title" content="A &lt;b&gt; by me"', page)
        self.assertNotIn("../feed/", page)   # no release feed exists for these

    def test_a_plugins_share_page_keeps_its_feed(self):
        page = catalog_browse.catalog_site.share_page({"id": "syn", "name": "Syn", "author": "me", "summary": "s"})
        self.assertIn('href="../feed/syn.xml"', page)


class DownloadTest(unittest.TestCase):
    def test_the_download_menu_offers_what_the_current_site_does(self):
        import build
        v = {"channel": "stable", "yanked": False, "url": "https://x/g1.zip", "vst2": True, "gen2": True,
             "assets": {"sdk": {"url": "https://x/sdk.zip"}, "aarch64": {"url": "https://x/g2.zip"}}}
        mains = lambda p: [o["main"] for o in build.download_options(p)]
        self.assertEqual(mains({"versions": [v]}), ["MPC OS 3.10.1 or later", "Gen1, MPC OS 3.10 or earlier", "Gen2, MPC OS 3.10 or earlier"])
        self.assertEqual(mains({"versions": [dict(v, gen2_only=True)]}), ["MPC OS 3.10.1 or later", "Gen2, MPC OS 3.10 or earlier"])   # no Gen1 build
        self.assertEqual(mains({"versions": [dict(v, gen2=False, assets={})], "devices": []}), ["Gen1, MPC OS 3.10 or earlier"])
        self.assertEqual(mains({"versions": [v], "devices": ["mpc-sample"]}), ["MPC OS 3.10.1 or later", "MPC Sample, MPC OS 3.10 or earlier"])   # a Sample-only plugin has no Gen1 zip
        self.assertEqual(build.download_options({"versions": [dict(v, yanked=True)]}), [])
        # the newest stable release, not a beta
        beta = dict(v, channel="beta", url="https://x/beta.zip")
        self.assertEqual(build.download_options({"versions": [beta, dict(v, assets={})]})[0]["url"], "https://x/g1.zip")

    def test_a_closed_plugin_offers_only_the_3_10_1_zip(self):
        import build
        v = {"channel": "stable", "url": "https://x/g1.zip", "vst2": True, "gen2": True,
             "assets": {"sdk": {"url": "https://x/sdk.zip"}, "aarch64": {"url": "https://x/g2.zip"}}}
        self.assertEqual([o["url"] for o in build.download_options({"source": "closed", "versions": [v]})], ["https://x/sdk.zip"])
        self.assertEqual(build.download_options({"source": "closed", "versions": [dict(v, assets={})]}), [])


class ClosedTest(unittest.TestCase):
    def test_the_warning_reads_the_same_everywhere(self):
        def text(path):
            s = open(os.path.join(HERE, *path.split("/")), encoding="utf-8").read()
            s = s.replace("\\u2019", "'").replace("\\'", "'").replace("\n  > ", " ")
            i = s.index("The code of these plugins is private")
            end = "developers you trust."
            return s[i:s.index(end, i) + len(end)]
        doc = text("../docs/CLOSED_SOURCE.md")
        for f in ("catalog_proto/app.js", "catalog_proto/device.js", "catalog_site/index.template.html"):
            self.assertEqual(text(f), doc, f)

    def test_the_flags_reach_the_index(self):
        tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, tmp)
        shutil.copy(FIX, os.path.join(tmp, "catalog.json"))
        shutil.copy(os.path.join(HERE, "catalog_site", "fixture-closed.json"), os.path.join(tmp, "catalog-closed.json"))
        out = os.path.join(tmp, "v2")
        catalog_browse.main(["--catalog", os.path.join(tmp, "catalog.json"), "--out", out, "--cache", os.path.join(tmp, "c"), "--no-fetch"])
        e = next(x for x in json.load(open(os.path.join(out, "browse.json")))["entries"] if x["id"] == "shut-synth")
        self.assertEqual((e["src"], e["fl"]), ("closed", ["network", "runs programs"]))


class TipTest(unittest.TestCase):
    def test_only_the_accepted_tip_jars_reach_the_index(self):
        import build
        ok = lambda u: bool(build.TIP_RE.match(u))
        for u in ("https://ko-fi.com/sd88me", "https://github.com/sponsors/x", "https://www.patreon.com/x", "https://paypal.me/x"):
            self.assertTrue(ok(u), u)
        for u in ("http://ko-fi.com/x", "https://evil.example/ko-fi.com/x", "https://ko-fi.com/", "javascript:alert(1)", "https://ko-fi.com.evil.example/x"):
            self.assertFalse(ok(u), u)


if __name__ == "__main__":
    unittest.main()
