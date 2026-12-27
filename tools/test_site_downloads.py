#!/usr/bin/env python3
"""Tests for tools/site_downloads.py (no network: a stand-in fetch)."""
import hashlib, io, json, os, sys, tempfile, unittest, urllib.error
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import site_downloads as sd  # noqa: E402


class T(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.mkdtemp()
        self.data = b"PK zip bytes"
        self.lst = os.path.join(self.d, "l.json")
        self.entry = {"id": "pm-gen2", "file": "a.zip", "version": "1", "url": "https://github.com/o/r/releases/download/t/a.zip", "sha256": hashlib.sha256(self.data).hexdigest()}
        self.write([self.entry])

    def write(self, files):
        json.dump({"files": files}, open(self.lst, "w"))

    def test_publishes_checked_files(self):
        out = os.path.join(self.d, "site")
        pub = sd.build(self.lst, out, get=lambda u: self.data)
        self.assertEqual(open(os.path.join(out, "dl", "a.zip"), "rb").read(), self.data)
        self.assertEqual(pub["pm-gen2"]["path"], "dl/a.zip")
        self.assertEqual(json.load(open(os.path.join(out, "dl", "downloads.json")))["pm-gen2"]["sha256"], self.entry["sha256"])

    def test_mismatch_fails(self):
        with self.assertRaises(SystemExit):
            sd.build(self.lst, os.path.join(self.d, "s"), get=lambda u: b"other")

    def test_unreleased_is_skipped(self):
        def nf(u):
            raise urllib.error.HTTPError(u, 404, "nf", {}, io.BytesIO())
        self.assertEqual(sd.build(self.lst, os.path.join(self.d, "s"), get=nf), {})

    def test_bad_entries_refused(self):
        for bad in ({"url": "https://evil.example/a.zip"}, {"file": "../a.zip"}, {"sha256": "x"}):
            self.write([dict(self.entry, **bad)])
            with self.assertRaises(SystemExit):
                sd.build(self.lst, os.path.join(self.d, "s"), get=lambda u: self.data)

    def test_fetch_accepts_stick_sized_file(self):
        class R(io.BytesIO):
            def __enter__(self): return self
            def __exit__(self, *a): pass
        real = sd.urllib.request.urlopen
        sd.urllib.request.urlopen = lambda req, timeout=0: R(b"\0" * (73 << 20))  # the 2.0.0 stick is 72,916,787 bytes
        try:
            self.assertEqual(len(sd.fetch("https://github.com/o/r/a.zip")), 73 << 20)
        finally:
            sd.urllib.request.urlopen = real

    def test_too_large_to_host_is_left_to_the_release_link(self):
        data = b"\0" * 2048
        limit, sd.HOSTED_MAX = sd.HOSTED_MAX, 1024
        try:
            with tempfile.TemporaryDirectory() as d:
                lst = os.path.join(d, "l.json")
                json.dump({"files": [{"id": "big", "file": "a.zip", "version": "1", "url": "https://github.com/o/r/a.zip",
                                      "sha256": hashlib.sha256(data).hexdigest()}]}, open(lst, "w"))
                self.assertEqual(sd.build(lst, d, get=lambda url: data), {})
                self.assertFalse(os.path.exists(os.path.join(d, "dl", "a.zip")))
        finally:
            sd.HOSTED_MAX = limit

    def test_repo_list_and_stick_pin(self):
        es = {e["id"]: e for e in sd.entries(os.path.join(sd.ROOT, "catalog", "downloads.json"))}
        pin = json.load(open(os.path.join(sd.ROOT, "tools", "desktop", "g2stick-pin.json")))
        self.assertEqual(es["pm-stick"]["sha256"], pin["sha256"])
        self.assertEqual(set(es), {"pm-app", "pm-gen1", "pm-gen2", "pm-sdk", "pm-stick"})


if __name__ == "__main__":
    unittest.main()
