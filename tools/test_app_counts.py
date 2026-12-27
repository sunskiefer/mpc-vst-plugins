#!/usr/bin/env python3
"""Offline tests for app_counts.py and for where its figures go (the published lists and the v2 cards' data)."""
import json
import os
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import app_counts
import catalog_browse
import catalog_site

URL = "https://github.com/a/b/releases/download/v3.0.1/"


def rel(*assets):
    return {"assets": [{"name": n, "download_count": c} for n, c in assets]}


class Gh:
    def __init__(self, releases):
        self.releases, self.asked = releases, []

    def list_releases(self, repo):
        self.asked.append(repo)
        if repo not in self.releases:
            raise RuntimeError("404")
        return self.releases[repo]


class Counts(unittest.TestCase):
    def test_all_releases_of_that_file_and_no_other(self):
        gh = Gh({"a/b": [rel(("App-Launcher-3.0.1-mpc.zip", 5), ("App-Addin-3.0.1-mpc-aarch64.zip", 100)),
                         rel(("App-Launcher-3.0.0-mpc.zip", 7), ("App-Launcher-3.0.0-mpc.zip.sha256", 50))]})
        self.assertEqual(app_counts.count(gh, [URL + "App-Launcher-3.0.1-mpc.zip"]), 12)

    def test_numbers_that_are_not_versions_stay(self):
        self.assertEqual(app_counts.patterns([URL + "Script-XL3-1.1.0-aarch64.zip"]), {"a/b": {"Script-XL3-*-aarch64.zip"}})

    def test_an_entrys_own_patterns_and_escaped_names(self):
        gh = Gh({"a/b": [rel(("Tool-9-mac.zip", 2), ("Tool-9-win.exe", 3), ("notes.txt", 90))]})
        rules = [{"pattern": "*-mac.zip"}, {"pattern": "*-win.exe"}]
        self.assertEqual(app_counts.count(gh, [], rules, "a/b"), 5)   # no fixed links at all, as apps.json has them
        self.assertEqual(app_counts.patterns([URL + "Live%20Remote-1.0.0.zip"]), {"a/b": {"Live Remote-*.zip"}})

    def test_nothing_to_count(self):
        self.assertIsNone(app_counts.count(Gh({}), ["https://example.test/x.zip", None]))

    def test_a_repo_that_cannot_be_read_leaves_that_entry_out(self):
        with tempfile.TemporaryDirectory() as d:
            for name, key, repo in (("device_apps.json", "systems", "a/b"), ("controllers.json", "controllers", "gone/x")):
                url = "https://github.com/%s/releases/download/v1.0/f.zip" % repo
                json.dump({key: [{"id": key, "download": {"url": url}}]}, open(os.path.join(d, name), "w"))
            out, problems = app_counts.counts(d, Gh({"a/b": [rel(("f.zip", 4))]}))
            self.assertEqual(out, {"systems": 4})
            self.assertEqual(len(problems), 1)


class Published(unittest.TestCase):
    def test_the_managers_lists_get_downloads(self):
        with tempfile.TemporaryDirectory() as d:
            src, dst = os.path.join(d, "in.json"), os.path.join(d, "out.json")
            doc = {"format": 1, "systems": [{"id": "one"}, {"id": "two"}]}
            json.dump(doc, open(src, "w"))
            catalog_site.publish_with_counts(src, doc, "systems", {"one": 3}, dst)
            self.assertEqual(json.load(open(dst)), {"format": 1, "systems": [{"id": "one", "downloads": 3}, {"id": "two"}]})
            catalog_site.publish_with_counts(src, doc, "systems", {}, dst)
            self.assertEqual(open(dst).read(), open(src).read())

    def test_cards_data(self):
        with tempfile.TemporaryDirectory() as d:
            json.dump({"one": 3}, open(os.path.join(d, "app_counts.json"), "w"))
            out = catalog_browse.with_signals([{"id": "one"}, {"id": "two"}], os.path.join(d, "catalog.json"),
                                              {"one": {"likes": 2, "working": 1}})
            self.assertEqual(out, [{"id": "one", "lk": 2, "wf": 1, "dl": 3}, {"id": "two", "lk": 0, "wf": 0}])


if __name__ == "__main__":
    unittest.main()
