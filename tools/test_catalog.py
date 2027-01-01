#!/usr/bin/env python3
"""Offline test of the release manifest and validator: builds a fake package with tools/release.py and checks that
tools/catalog_check.py accepts it and rejects tampered copies. No device, no toolchain: python3 tools/test_catalog.py"""
import datetime
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
import zipfile

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import app_check  # noqa: E402
import controllers_check  # noqa: E402
import package_controller  # noqa: E402
import device_apps_check  # noqa: E402
import catalog_check  # noqa: E402
import deps  # noqa: E402

ENTRY = ('<PLUGIN name="Test Synth" format="VST" category="Synth" manufacturer="Acme" version="1.0" '
         'file="/sdcard/vst/test_synth.so" uid="1a2b3c4d" isInstrument="1" fileTime="0" infoUpdateTime="0" '
         'numInputs="0" numOutputs="2" isShell="0" hasARAExtension="0" uniqueId="0"/>')


def fake_so(path, machine=40, glibc=b"GLIBC_2.30", elf_class=1, imports=(), exports=()):
    """A 32-bit little-endian ELF with just a string table and a version-needs section naming glibc (one need of
    libc.so.6 with one version), the shape the release tools read the glibc requirement from."""
    strtab = b"\0libc.so.6\0" + glibc + b"\0"
    verneed = (1).to_bytes(2, "little") + (1).to_bytes(2, "little") + (1).to_bytes(4, "little") \
        + (16).to_bytes(4, "little") + (0).to_bytes(4, "little")                                  # Elf32_Verneed
    verneed += (0).to_bytes(4, "little") + (0).to_bytes(2, "little") + (2).to_bytes(2, "little") \
        + (11).to_bytes(4, "little") + (0).to_bytes(4, "little")                                  # Elf32_Vernaux
    ehdr = bytearray(52)
    ehdr[:4] = b"\x7fELF"
    ehdr[4], ehdr[5], ehdr[6] = elf_class, 1, 1              # 32-bit (unless a test says otherwise), little-endian, version 1
    ehdr[16:18] = (3).to_bytes(2, "little")                  # ET_DYN
    ehdr[18:20] = machine.to_bytes(2, "little")
    body = bytes(ehdr) + strtab + verneed
    shoff = len(body)
    ehdr[32:36] = shoff.to_bytes(4, "little")
    ehdr[46:48] = (40).to_bytes(2, "little")
    ehdr[48:50] = (3).to_bytes(2, "little")

    def shdr(sh_type, off, size, link):
        return (0).to_bytes(4, "little") + sh_type.to_bytes(4, "little") + (0).to_bytes(8, "little") \
            + off.to_bytes(4, "little") + size.to_bytes(4, "little") + link.to_bytes(4, "little") + bytes(12)
    # imported functions: a dynamic symbol table (null symbol, then one undefined symbol per name) and its string table
    dynstr, dynsym = b"\0", bytes(16)
    for name in imports:
        dynsym += len(dynstr).to_bytes(4, "little") + bytes(8) + bytes([0x12, 0]) + (0).to_bytes(2, "little")
        dynstr += name.encode() + b"\0"
    for name in exports:   # defined here (section index 1): what a preloaded library replaces
        dynsym += len(dynstr).to_bytes(4, "little") + bytes(8) + bytes([0x12, 0]) + (1).to_bytes(2, "little")
        dynstr += name.encode() + b"\0"
    p0 = len(body)
    shdrs = shdr(0, 0, 0, 0) + shdr(3, 52, len(strtab), 0) + shdr(0x6FFFFFFE, 52 + len(strtab), len(verneed), 1) \
        + shdr(3, p0, len(dynstr), 0) + shdr(11, p0 + len(dynstr), len(dynsym), 3)
    shoff = p0 + len(dynstr) + len(dynsym)
    ehdr[32:36] = shoff.to_bytes(4, "little")
    ehdr[48:50] = (5).to_bytes(2, "little")
    open(path, "wb").write(bytes(ehdr) + strtab + verneed + dynstr + dynsym + shdrs)


def fake_so64(path, imports=("socket",), glibc=b"GLIBC_2.34", machine=183):
    """fake_so() with 64-bit tables, for what reads the symbols of an aarch64 file."""
    le = lambda v, n: v.to_bytes(n, "little")
    strtab = b"\0libc.so.6\0" + glibc + b"\0"
    verneed = le(1, 2) + le(1, 2) + le(1, 4) + le(16, 4) + le(0, 4) + le(0, 4) + le(0, 2) + le(2, 2) + le(11, 4) + le(0, 4)
    dynstr, dynsym = b"\0", bytes(24)
    for name in imports:
        dynsym += le(len(dynstr), 4) + bytes([0x12, 0]) + le(0, 2) + bytes(16)
        dynstr += name.encode() + b"\0"
    body, shdrs = b"", bytes(64)
    for sh_type, data, link in ((3, strtab, 0), (0x6FFFFFFE, verneed, 1), (3, dynstr, 0), (11, dynsym, 3)):
        shdrs += le(0, 4) + le(sh_type, 4) + bytes(16) + le(64 + len(body), 8) + le(len(data), 8) + le(link, 4) + bytes(20)
        body += data
    ehdr = bytearray(64)
    ehdr[:7] = b"\x7fELF\x02\x01\x01"
    ehdr[16:18], ehdr[18:20], ehdr[40:48], ehdr[58:60], ehdr[60:62] = le(3, 2), le(machine, 2), le(64 + len(body), 8), le(64, 2), le(5, 2)
    open(path, "wb").write(bytes(ehdr) + body + shdrs)


class Base(unittest.TestCase):
    MANUFACTURER = "Acme"   # the entry's manufacturer, so the skin folder is "<MANUFACTURER> - VST - Test Synth"

    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.tmp)

    def resum(self, zpath, suffix, fn):
        """Modify one member and fix SHA256SUMS, so only the check under test can object."""
        import hashlib
        out = zpath + ".r.zip"
        with zipfile.ZipFile(zpath) as zin:
            data = {i.filename: zin.read(i.filename) for i in zin.infolist()}
            infos = list(zin.infolist())
        for n in data:
            if n.endswith(suffix):
                data[n] = fn(data[n])
        top = infos[0].filename.split("/")[0]
        sums = "\n".join("%s  %s" % (hashlib.sha256(d).hexdigest(), n[len(top) + 1:]) for n, d in sorted(data.items())
                         if not n.endswith("/") and not n.endswith("SHA256SUMS")) + "\n"
        data[top + "/SHA256SUMS"] = sums.encode()
        with zipfile.ZipFile(out, "w") as zout:
            for i in infos:
                zout.writestr(i, data[i.filename])
        return out

    def build(self, version="1.2.0", machine=40, glibc=b"GLIBC_2.30", extra=(), elf_class=1, tui="{}", imports=()):
        t = self.tmp
        fake_so(os.path.join(t, "test_synth.so"), machine, glibc, elf_class, imports)
        skin = os.path.join(t, "%s - VST - Test Synth" % self.MANUFACTURER)
        os.makedirs(os.path.join(skin, "Plugin Skins"), exist_ok=True)
        open(os.path.join(skin, "version.xml"), "w").write("<v/>")
        open(os.path.join(skin, "Plugin Skins", "TUI.json"), "w").write(tui)
        import html
        open(os.path.join(t, "entry.xml"), "w").write(ENTRY.replace('manufacturer="Acme"', 'manufacturer="%s"' % html.escape(self.MANUFACTURER)))
        out = os.path.join(t, "dist")
        subprocess.check_call([sys.executable, os.path.join(HERE, "release.py"), "--so", os.path.join(t, "test_synth.so"),
                               "--skin", skin, "--entry", os.path.join(t, "entry.xml"), "--version", version,
                               "--repo", "acme/test-synth", "--license", "MIT", "-o", out, *extra],
                              stdout=subprocess.DEVNULL)
        return os.path.join(out, "Test-Synth-%s-mpc-%s.zip" % (version, "aarch64" if machine == 183 else "armv7"))

    def tamper(self, zpath, member_suffix, fn):
        out = zpath + ".t.zip"
        with zipfile.ZipFile(zpath) as zin, zipfile.ZipFile(out, "w") as zout:
            for i in zin.infolist():
                data = zin.read(i.filename)
                if i.filename.endswith(member_suffix):
                    data = fn(data)
                zout.writestr(i, data)
        return out


class DeviceTextTest(Base):
    """The shell scripts and the awk program run on the device, whose sh and awk stop at a CR ("Unexpected token")."""
    def test_shipped_scripts_and_awk_are_lf(self):
        z = self.build()
        with zipfile.ZipFile(z) as zf:
            want = ("/install.sh", "/uninstall.sh", "/plugin_list.awk", "/SHA256SUMS", "/MODES")
            names = [n for n in zf.namelist() if n.endswith(want)]
            self.assertEqual(len(names), len(want), names)
            for n in names:
                data = zf.read(n)
                self.assertEqual(data.count(b"\r"), 0, "%s ships CR line endings" % n)
                self.assertTrue(data == b"" or data.endswith(b"\n"), n)   # MODES is empty when nothing is executable

    def test_crlf_in_a_shipped_script_is_an_error(self):
        z = self.build()
        bad = self.resum(z, "install.sh", lambda d: d.replace(b"\n", b"\r\n"))
        e, _, _ = catalog_check.check(bad)
        self.assertTrue(any("CR (Windows) line endings" in x for x in e), e)

    def test_a_bom_in_a_shipped_script_is_an_error(self):
        z = self.build()
        bad = self.resum(z, "plugin_list.awk", lambda d: b"\xef\xbb\xbf" + d)
        e, _, _ = catalog_check.check(bad)
        self.assertTrue(any("UTF-8 BOM" in x for x in e), e)

    def test_a_payload_script_is_shipped_with_lf(self):
        eng = os.path.join(self.tmp, "engine")
        os.makedirs(eng)
        open(os.path.join(eng, "run.sh"), "wb").write(b"#!/bin/sh\r\necho hi\r\n")
        open(os.path.join(eng, "banks.bin"), "wb").write(b"a\r\nb")
        z = self.build(extra=("--extra", eng + ":engine"))
        with zipfile.ZipFile(z) as zf:
            top = zf.namelist()[0].split("/")[0]
            base = "%s/portable/Acme - VST - Test Synth/engine/" % top
            self.assertEqual(zf.read(base + "run.sh"), b"#!/bin/sh\necho hi\n")
            self.assertEqual(zf.read(base + "banks.bin"), b"a\r\nb")   # not a script: byte for byte

    def test_a_payload_script_with_crlf_is_flagged(self):
        eng = os.path.join(self.tmp, "engine")
        os.makedirs(eng)
        open(os.path.join(eng, "run.sh"), "w").write("#!/bin/sh\necho hi\n")
        z = self.build(extra=("--extra", eng + ":engine"))
        bad = self.resum(z, "engine/run.sh", lambda d: d.replace(b"\n", b"\r\n"))
        e, w, _ = catalog_check.check(bad, catalog=True)
        self.assertEqual(e, [])
        self.assertTrue(any("engine/run.sh" in x and "CR (Windows)" in x for x in w), w)

    def test_extra_without_a_dest_says_so(self):
        self.build()   # makes the .so, the skin and entry.xml
        r = subprocess.run([sys.executable, os.path.join(HERE, "release.py"), "--so", os.path.join(self.tmp, "test_synth.so"),
                            "--skin", os.path.join(self.tmp, "Acme - VST - Test Synth"), "--entry", os.path.join(self.tmp, "entry.xml"),
                            "--version", "1.0.0", "--extra", os.path.join(self.tmp, "engine"), "-o", os.path.join(self.tmp, "dist2")],
                           capture_output=True, text=True)
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("--extra needs SRC:DEST", r.stderr)


class RiskyCallsTest(Base):
    def test_risky_imports_are_flagged_not_rejected(self):
        z = self.build(imports=("memcpy", "sinf", "socket", "connect", "system", "dlopen"))
        errors, warnings, rec = catalog_check.check(z, catalog=True, expect_id="test-synth", expect_repo="acme/test-synth")
        self.assertEqual(errors, [])
        self.assertTrue(any("network (connect, socket)" in w and "runs programs (system)" in w for w in warnings), warnings)
        self.assertEqual(rec["flags"]["portable/Acme - VST - Test Synth/test_synth.so"], {"network": ["connect", "socket"], "runs programs": ["system"],
                                                         "loads code at runtime": ["dlopen"]})

    def test_dlopen_alone_is_not_flagged(self):
        z = self.build(imports=("memcpy", "dlopen", "dlsym"))
        errors, warnings, rec = catalog_check.check(z, catalog=True, expect_id="test-synth", expect_repo="acme/test-synth")
        self.assertEqual(errors, [])
        self.assertNotIn("flags", rec)

    def test_an_ordinary_plugin_has_no_flags(self):
        z = self.build(imports=("memcpy", "sinf", "malloc", "fopen"))
        errors, warnings, rec = catalog_check.check(z, catalog=True, expect_id="test-synth", expect_repo="acme/test-synth")
        self.assertEqual(errors, [])
        self.assertNotIn("flags", rec)
        self.assertFalse(any("manual review" in w for w in warnings))


class OsCompatTest(Base):
    """Which MPC OS generations a version works on, worked out from its skin and library (docs/OS2_SKINS.md)."""

    def check(self, z):
        return catalog_check.check(z, catalog=True, expect_id="test-synth", expect_repo="acme/test-synth")

    def test_a_skin_the_checker_cannot_read_is_3x_only(self):
        z = self.build()                                   # the fake skin is "{}"
        errors, warnings, rec = self.check(z)
        self.assertEqual(errors, [])
        self.assertEqual(rec["os_compat"], ["3.x"])
        self.assertEqual(rec["os_compat_why"], ["TUI.json has no pageData"])
        self.assertEqual(rec["manifest"]["os_compat"], ["3.x"])

    def test_a_2x_shaped_skin_is_2x_and_3x(self):
        import json
        from test_skin_compat import tui_2x
        z = self.build(tui=json.dumps(tui_2x()))
        errors, warnings, rec = self.check(z)
        self.assertEqual(errors, [])
        self.assertEqual(rec["os_compat"], ["2.x", "3.x"])
        self.assertNotIn("os_compat_why", rec)
        self.assertEqual(rec["manifest"]["os_compat"], ["2.x", "3.x"])

    def test_a_release_made_before_the_field_is_still_classified(self):
        import json
        from test_skin_compat import tui_2x

        def drop(d):
            m = json.loads(d)
            m.pop("os_compat")
            return (json.dumps(m, indent=2) + "\n").encode()
        z = self.resum(self.build(tui=json.dumps(tui_2x())), "mpc-plugin.json", drop)
        errors, warnings, rec = self.check(z)
        self.assertEqual(errors, [])
        self.assertEqual(rec["os_compat"], ["2.x", "3.x"])

    def claim(self, value):
        import json

        def setv(d):
            m = json.loads(d)
            m["os_compat"] = value
            return (json.dumps(m, indent=2) + "\n").encode()
        return setv

    def test_claiming_2x_for_a_skin_that_is_not_is_an_error(self):
        z = self.resum(self.build(), "mpc-plugin.json", self.claim(["2.x", "3.x"]))
        errors, warnings, rec = self.check(z)
        self.assertTrue([e for e in errors if "claims 2.x" in e], errors)

    def test_a_developer_can_narrow_a_2x_skin_to_3x(self):
        import json
        from test_skin_compat import tui_2x
        z = self.resum(self.build(tui=json.dumps(tui_2x())), "mpc-plugin.json", self.claim(["3.x"]))
        errors, warnings, rec = self.check(z)
        self.assertEqual(errors, [])
        self.assertEqual(rec["os_compat"], ["3.x"])

    def test_a_bad_claim_is_an_error(self):
        for bad in (["2.x"], ["4.x"], "2.x", []):
            z = self.resum(self.build(), "mpc-plugin.json", self.claim(bad))
            errors, warnings, rec = self.check(z)
            self.assertTrue([e for e in errors if "os_compat must be" in e], (bad, errors))


class Vst2Test(Base):
    """MPC OS 3.10.1+ lists plugins from "VST2 Plugins/<Manufacturer> - VST - <Name>/plugin.json": every release carries one."""
    PJ = "VST - Test Synth/plugin.json"   # the plugin folder's, not mpc-plugin.json

    def pj(self, z):
        with zipfile.ZipFile(z) as zf:
            return json.loads(next(zf.read(n) for n in zf.namelist() if n.endswith(self.PJ)))

    def test_release_writes_plugin_json(self):
        z = self.build()
        pj = self.pj(z)
        self.assertEqual((pj["name"], pj["manufacturer"], pj["file32"], pj["kind"]), ("Test Synth", "Acme", "test_synth.so", "instrument"))
        self.assertEqual(pj["format"], "vst2")   # Akai's plugin.json schema requires it
        self.assertEqual(int(pj["uid"], 16), int(json.loads(zipfile.ZipFile(z).read("Test-Synth-1.2.0/mpc-plugin.json"))["uid"], 16))
        self.assertNotIn("file64", pj)
        e, w, _ = catalog_check.check(z)
        self.assertEqual(e, [])
        self.assertTrue(json.loads(zipfile.ZipFile(z).read("Test-Synth-1.2.0/mpc-plugin.json"))["vst2"])

    def test_knob_fx_goes_into_an_effects_plugin_json(self):
        """gen_vst.py's build/knob-fx.json, next to the entry, becomes plugin.json's knobs (the MPC Sample's Knob FX, 1.4+)."""
        kfx = {"knobs": [{"parameter": 2, "label": "Ref"}, {}, {"parameter": 0, "label": "Mix"}], "shiftKnobs": [{"parameter": 1, "label": "Mute"}],
               "shortName": "Tst", "other": 1}
        json.dump(kfx, open(os.path.join(self.tmp, "knob-fx.json"), "w"))
        global ENTRY
        old, ENTRY = ENTRY, ENTRY.replace('isInstrument="1"', 'isInstrument="0"').replace('numInputs="0"', 'numInputs="2"')
        try:
            pj = self.pj(self.build())
        finally:
            ENTRY = old
        self.assertEqual(pj["kind"], "effect")
        self.assertEqual((pj["knobs"], pj["shiftKnobs"], pj["shortName"]), (kfx["knobs"], kfx["shiftKnobs"], "Tst"))
        self.assertNotIn("other", pj)
        self.assertNotIn("knobs", self.pj(self.build()))   # an instrument has no Knob FX

    def test_aarch64_uses_file64(self):
        z = self.build(machine=183, glibc=b"GLIBC_2.34")
        pj = self.pj(z)
        self.assertEqual(pj.get("file64"), "test_synth.so")
        self.assertNotIn("file32", pj)

    def test_bad_plugin_json_is_an_error(self):
        z = self.build()
        for change, want in ((lambda j: j.update(uid="0x00000001"), "uid"), (lambda j: j.update(file32="VST/x-arm32.so"), "file32 must be"),
                             (lambda j: j.update(numOutputs=0), "numOutputs"), (lambda j: j.update(name="Other"), "folder name"),
                             (lambda j: j.update(kind="drum"), "kind")):
            def fn(d, change=change):
                j = json.loads(d)
                change(j)
                return json.dumps(j).encode()
            e, _, _ = catalog_check.check(self.resum(z, self.PJ, fn))
            self.assertTrue(any("plugin.json" in x and want in x for x in e), (want, e))
        e, _, _ = catalog_check.check(self.resum(z, self.PJ, lambda d: b"{not json"))
        self.assertTrue(any("not valid JSON" in x for x in e), e)

    def test_a_four_character_uid_is_accepted(self):
        z = self.build()
        uid = int(self.pj(z)["uid"], 16).to_bytes(4, "big")
        if all(32 <= c < 127 for c in uid):
            e, _, _ = catalog_check.check(self.resum(z, self.PJ, lambda d: json.dumps(dict(json.loads(d), uid=uid.decode())).encode()))
            self.assertEqual(e, [])

    def test_missing_plugin_json_warns_on_an_older_release(self):
        """A release made before plugin.json (no "vst2" in its manifest) still validates, with a warning; one that says vst2 must have it."""
        z = self.build()
        def strip(zpath, unflag):
            out = zpath + (".u.zip" if unflag else ".f.zip")
            with zipfile.ZipFile(zpath) as zin, zipfile.ZipFile(out, "w") as zout:
                for i in zin.infolist():
                    if i.filename.endswith(self.PJ):
                        continue
                    d = zin.read(i.filename)
                    if unflag and i.filename.endswith("mpc-plugin.json"):
                        m = json.loads(d)
                        m.pop("vst2", None)
                        d = json.dumps(m).encode()
                    zout.writestr(i, d)
            return self.resum(out, "SHA256SUMS", lambda d: d)   # sums for what is left
        e, w, _ = catalog_check.check(strip(z, True))
        self.assertEqual(e, [], e)
        self.assertTrue(any("no plugin.json" in x for x in w), w)
        e, _, _ = catalog_check.check(strip(z, False))
        self.assertTrue(any("no plugin.json" in x for x in e), e)


class CatalogTest(Base):
    def test_good_package(self):
        z = self.build()
        errors, warnings, rec = catalog_check.check(z, catalog=True, expect_id="test-synth", expect_repo="acme/test-synth")
        self.assertEqual(errors, [])
        self.assertEqual(warnings, [])
        m = rec["manifest"]
        self.assertEqual((m["id"], m["arch"], m["max_glibc"], m["param_compat"]), ("test-synth", "armv7", "2.30", 1))
        self.assertEqual(len(rec["sha256"]), 64)
        self.assertIs(rec["defer"], True)   # the current installer understands -n

    def test_an_installer_without_defer_is_flagged(self):
        z = self.resum(self.build(), "install.sh", lambda d: d.replace(b"DEFER=", b"OLD="))
        errors, warnings, rec = catalog_check.check(z, catalog=True)
        self.assertEqual(errors, [])
        self.assertIs(rec["defer"], False)
        self.assertTrue([w for w in warnings if "install.sh differs" in w])

    def test_plugin_folder_layout(self):
        eng = os.path.join(self.tmp, "engine")
        os.makedirs(eng)
        open(os.path.join(eng, "banks.bin"), "wb").write(b"data")
        z = self.build(extra=("--extra", eng + ":engine"))
        errors, warnings, rec = catalog_check.check(z, catalog=True)
        self.assertEqual((errors, warnings), ([], []))
        skin = "Acme - VST - Test Synth"
        m = rec["manifest"]
        self.assertEqual((m["layout"], m["folder"], m["extras"]), ("portable", "portable/" + skin, ["engine"]))
        self.assertNotIn("so_dir", m)
        with zipfile.ZipFile(z) as zf:
            names = zf.namelist()
            top = names[0].split("/")[0]
            meta = zf.read("%s/portable/%s/plugin-meta.xml" % (top, skin)).decode()
            self.assertIn('file="%%payload-path%%/%s/test_synth.so"' % skin, meta)
            self.assertNotIn("/sdcard", meta)
            for need in ("version.xml", "Plugin Skins/TUI.json", "test_synth.so", "engine/banks.bin"):
                self.assertIn("%s/portable/%s/%s" % (top, skin, need), names)
            self.assertFalse([n for n in names if "/payload/" in n or n.endswith("/plugin.xml")])   # one copy, one layout
            self.assertFalse([n for n in names if "install-portable" in n])

    def test_old_vst_prefix_of_extra_is_accepted(self):
        eng = os.path.join(self.tmp, "engine")
        os.makedirs(eng)
        open(os.path.join(eng, "a"), "w").write("x")
        z = self.build(extra=("--extra", eng + ":vst/engine"))
        self.assertEqual(catalog_check.check(z, catalog=True)[2]["manifest"]["extras"], ["engine"])

    def test_folder_name_with_an_apostrophe_is_written_plain(self):
        """L'Cronx - VST - X: plugin-meta.xml's file= keeps the apostrophe as it is (install.sh greps MPC.settings for the plain
        path; release.py wrote L&#x27;Cronx before #1816, and those installs rolled back). An escaped one is now caught."""
        self.MANUFACTURER = "L'Acme"
        z = self.build()
        with zipfile.ZipFile(z) as zf:
            meta = zf.read([n for n in zf.namelist() if n.endswith("plugin-meta.xml")][0]).decode()
        self.assertIn('file="%payload-path%/L\'Acme - VST - Test Synth/test_synth.so"', meta)
        self.assertIn('manufacturer="L&#x27;Acme"', meta)   # other attributes stay escaped: MPC unescapes them, nothing greps them
        self.assertEqual(catalog_check.check(z, catalog=True)[0], [])
        bad = self.resum(z, "plugin-meta.xml", lambda d: d.replace(b"/L'Acme", b"/L&#x27;Acme"))
        e = catalog_check.check(bad, catalog=True)[0]
        self.assertTrue(any("written XML-escaped" in x for x in e), e)

    def test_folder_name_with_an_ampersand(self):
        """Found & Lost: & is written &amp; (XML needs it), the check accepts that for an installer that matches it (FILE_X), and
        refuses it for an older install.sh, which can't: those installs roll back and the zip can't be repaired."""
        self.MANUFACTURER = "A&B"
        z = self.build()
        with zipfile.ZipFile(z) as zf:
            meta = zf.read([n for n in zf.namelist() if n.endswith("plugin-meta.xml")][0]).decode()
        self.assertIn('file="%payload-path%/A&amp;B - VST - Test Synth/test_synth.so"', meta)
        self.assertEqual(catalog_check.check(z, catalog=True)[0], [])
        old = self.resum(z, "install.sh", lambda d: d.replace(b"FILE_X", b"FILE_Y"))
        e = catalog_check.check(old, catalog=True)[0]
        self.assertTrue(any("can't match" in x for x in e), e)
        self.assertNotIn(catalog_check.ESCAPED_META, " ".join(e))   # not repairable: no repair is attempted
        self.assertFalse(catalog_check.repair_escaped_meta(old, os.path.join(self.tmp, "x.zip")))

    def test_tampering_is_caught(self):
        z = self.build()
        bad = self.resum(z, "plugin-meta.xml", lambda d: d.replace(b"%payload-path%", b"/sdcard/vst"))
        e, _, _ = catalog_check.check(bad)
        self.assertTrue(any("plugin-meta.xml file=" in x for x in e), e)
        bad = self.resum(z, "test_synth.so", lambda d: b"not elf")
        e, _, _ = catalog_check.check(bad)
        self.assertTrue(any("not an ELF" in x for x in e), e)
        bad = self.resum(z, "plugin-meta.xml", lambda d: d.replace(b'name="Test Synth"', b'name="Other"'))
        e, _, _ = catalog_check.check(bad)
        self.assertTrue(any("name doesn't match" in x for x in e), e)

    def legacy_zip(self):
        """A release of the old layout (payload/, plugin.xml, no "layout" field), as earlier tool versions made them."""
        import hashlib
        skin = "Acme - VST - Test Synth"
        m = {"schema": 1, "id": "test-synth", "name": "Test Synth", "version": "1.0.0", "kind": "instrument", "uid": "1a2b3c4d",
             "manufacturer": "Acme", "so": "test_synth.so", "so_dir": "/sdcard/vst", "skin": skin, "extras": [], "portable": None,
             "user_data": [], "arch": "armv7", "max_glibc": "2.30", "param_compat": 1, "about": "", "requires": "",
             "source_repo": "acme/test-synth", "license": "MIT", "cpu": None}
        fake_so(os.path.join(self.tmp, "l.so"))
        files = {"payload/vst/test_synth.so": open(os.path.join(self.tmp, "l.so"), "rb").read(),
                 "payload/Synths/%s/version.xml" % skin: b"<v/>", "payload/Synths/%s/Plugin Skins/TUI.json" % skin: b"{}",
                 "plugin.xml": ENTRY.encode(), "install.sh": b"#!/bin/sh\n", "uninstall.sh": b"#!/bin/sh\n",
                 "plugin_list.awk": b"", "INSTALL.md": b"x", "mpc-plugin.json": json.dumps(m).encode()}
        files["SHA256SUMS"] = "".join("%s  %s\n" % (hashlib.sha256(d).hexdigest(), n) for n, d in sorted(files.items())).encode()
        out = os.path.join(self.tmp, "legacy.zip")
        with zipfile.ZipFile(out, "w") as z:
            for n, d in files.items():
                z.writestr("Test-Synth-1.0.0/" + n, d)
        return out

    def test_old_layout_releases_still_validate(self):
        e, w, rec = catalog_check.check(self.legacy_zip(), catalog=True)
        self.assertEqual(e, [])
        self.assertNotIn("layout", rec["manifest"])

    def test_old_layout_warns_and_is_an_error_when_portable_is_required(self):
        z = self.legacy_zip()
        e, w, _ = catalog_check.check(z, catalog=True)
        self.assertEqual(e, [])
        self.assertTrue(any("old layout" in x for x in w), w)
        e, _, _ = catalog_check.check(z, catalog=True, require_portable=True)
        self.assertTrue(any("old layout" in x for x in e), e)
        e, w, _ = catalog_check.check(self.build(), catalog=True, require_portable=True)
        self.assertFalse(any("old layout" in x for x in e + w))

    def test_wrong_arch_and_glibc(self):
        e, _, _ = catalog_check.check(self.build(machine=62))
        self.assertTrue(any("armv7" in x for x in e))
        e, _, _ = catalog_check.check(self.build(elf_class=2))   # ARM, but not the 32-bit class
        self.assertTrue(any("armv7" in x for x in e) and any("not a 32-bit ARM library" in x for x in e), e)
        e, _, _ = catalog_check.check(self.build(glibc=b"GLIBC_2.38"))
        self.assertTrue(any("GLIBC" in x for x in e))

    def test_a_uiversion_newer_than_mpc_reads_is_an_error(self):
        z = self.build()
        def with_ui(v):
            xml = b"<plugincontent><version>1.2.0.0</version><uiversion>%s</uiversion></plugincontent>" % v
            return catalog_check.check(self.resum(z, "/version.xml", lambda _: xml))[0]
        self.assertEqual(with_ui(b"0.1.0.0"), [])
        self.assertEqual(with_ui(b"0.0.9.0"), [])
        for v in (b"0.1.0.1", b"0.2.0.0", b"1.0"):
            e = with_ui(v)
            self.assertTrue(len(e) == 1 and "uiversion %s is above 0.1.0.0" % v.decode() in e[0], e)

    def test_an_sdk_zip_with_a_newer_uiversion_is_an_error(self):
        def errors(v):
            path = os.path.join(self.tmp, "sdk.zip")
            with zipfile.ZipFile(path, "w") as z:
                z.writestr("F/plugin.json", '{"file64": "VST/x.so"}')
                z.writestr("F/VST/x.so", b"\x7fELF")
                z.writestr("F/version.xml", "<plugincontent><uiversion>%s</uiversion></plugincontent>" % v)
            return catalog_build.sdk_check(path, "F")
        self.assertEqual(errors("0.1.0.0"), [])
        self.assertIn("uiversion 0.1.0.1", errors("0.1.0.1")[0])

    def test_aarch64_build_is_a_gen2_package(self):
        z = self.build(machine=183, elf_class=2)
        self.assertTrue(z.endswith("-mpc-aarch64.zip"), z)
        e, _, rec = catalog_check.check(z)
        self.assertEqual(e, [])
        self.assertEqual(rec["manifest"]["arch"], "aarch64")
        self.assertEqual(rec["manifest"]["os_compat"], ["3.x"])

    def test_aarch64_may_use_glibc_up_to_2_39(self):
        e, _, _ = catalog_check.check(self.build(machine=183, elf_class=2, glibc=b"GLIBC_2.38"))
        self.assertFalse([x for x in e if "GLIBC" in x], e)

    def test_manifest_arch_must_match_the_library(self):
        # a 32-bit ARM library in a package that says aarch64 (and the reverse) is refused
        import json, shutil, tempfile, zipfile
        z = self.build()
        t = tempfile.mkdtemp()
        out = os.path.join(t, "x-mpc-aarch64.zip")
        with zipfile.ZipFile(z) as zi, zipfile.ZipFile(out, "w") as zo:
            for n in zi.namelist():
                d = zi.read(n)
                zo.writestr(n, json.dumps(dict(json.loads(d), arch="aarch64")) if n.endswith("/mpc-plugin.json") else d)
        e, _, _ = catalog_check.check(out)
        self.assertTrue(any("not a 64-bit ARM library" in x for x in e), e)
        shutil.rmtree(t)

    def test_glibc_above_2_32_is_listed_as_3x_only_up_to_2_36(self):
        import json
        from test_skin_compat import tui_2x
        skin = json.dumps(tui_2x())
        for glibc, errors, gens in ((b"GLIBC_2.30", False, ["2.x", "3.x"]), (b"GLIBC_2.32", False, ["2.x", "3.x"]),
                                    (b"GLIBC_2.33", False, ["3.x"]), (b"GLIBC_2.34", False, ["3.x"]), (b"GLIBC_2.36", False, ["3.x"]),
                                    (b"GLIBC_2.37", True, None)):
            e, w, rec = catalog_check.check(self.build(glibc=glibc, tui=skin), catalog=True)
            self.assertEqual(bool(e), errors, (glibc, e))
            if errors:
                self.assertTrue(any("limit is 2.36" in x for x in e), e)
                continue
            self.assertEqual(rec["os_compat"], gens, glibc)
            self.assertEqual(any("listed as MPC OS 3.x only" in x for x in w), gens == ["3.x"], (glibc, w))
            if gens == ["3.x"]:
                self.assertTrue(any("needs glibc" in x for x in rec["os_compat_why"]), rec["os_compat_why"])

    def test_tampered_file_fails_checksum(self):
        z = self.tamper(self.build(), "portable/Acme - VST - Test Synth/test_synth.so", lambda d: d + b"x")
        e, _, _ = catalog_check.check(z)
        self.assertTrue(any("checksum mismatch" in x for x in e))

    def test_modified_installer_warns(self):
        z = self.build()
        # rebuild SHA256SUMS consistently so only the installer-template check can object
        import hashlib
        def mod(d): return d + b"\n# evil\n"
        z = self.tamper(z, "/install.sh", mod)
        z = self.tamper(z, "/SHA256SUMS", lambda d: "\n".join(
            l if "install.sh" not in l or "uninstall" in l else
            "%s  install.sh" % hashlib.sha256(self._install(zipfile.ZipFile(z))).hexdigest()
            for l in d.decode().splitlines()).encode() + b"\n")
        e, w, _ = catalog_check.check(z)
        self.assertEqual(e, [])
        self.assertTrue(any("install.sh differs" in x for x in w))

    def zip_with_installer_suffix(self, z, script, suffix):
        """A copy of release zip z whose install.sh/uninstall.sh ends with suffix, SHA256SUMS kept consistent."""
        import hashlib
        z = self.tamper(z, "/" + script, lambda d: d + suffix)
        with zipfile.ZipFile(z) as zf:
            digest = hashlib.sha256([zf.read(n) for n in zf.namelist() if n.endswith("/" + script)][0]).hexdigest()
        def fix(d):
            return "\n".join(("%s  %s" % (digest, script)) if l.endswith("  " + script) else l for l in d.decode().splitlines()).encode() + b"\n"
        return self.tamper(z, "/SHA256SUMS", fix)

    def test_an_installer_matching_a_previous_template_is_accepted(self):
        """tools/release/previous/<date>/: templates a maintainer retained when a template changed, so a release built before the change
        needs no rebuild. Other drift still warns, and a previous set that lacks a script does not excuse that script."""
        old = b"\n# an older template\n"
        z = self.zip_with_installer_suffix(self.build(), "install.sh", old)
        saved = catalog_check.PREVIOUS_TEMPLATES
        try:
            e, w, _ = catalog_check.check(z)
            self.assertTrue(any("install.sh differs" in x for x in w), "no previous template yet: it warns")
            prev = os.path.join(self.tmp, "previous")
            os.makedirs(os.path.join(prev, "2026-01-01"))
            with open(os.path.join(HERE, "release", "install.sh"), "rb") as f:
                with open(os.path.join(prev, "2026-01-01", "install.sh"), "wb") as g:
                    g.write(f.read() + old)
            catalog_check.PREVIOUS_TEMPLATES = prev
            e, w, _ = catalog_check.check(z)
            self.assertEqual(e, [])
            self.assertFalse(any("install.sh differs" in x for x in w), w)
            z2 = self.zip_with_installer_suffix(z, "uninstall.sh", old)   # no previous uninstall.sh: still warns
            e, w, _ = catalog_check.check(z2)
            self.assertTrue(any("uninstall.sh differs" in x for x in w), w)
            self.assertFalse(any("install.sh differs" in x for x in w if "uninstall" not in x), w)
        finally:
            catalog_check.PREVIOUS_TEMPLATES = saved

    def test_installer_names_with_an_apostrophe(self):
        """A plugin or folder name with an apostrophe ("L'Cronx - VST - MAKINA") is shell-escaped on the assignment line only, the
        result is a script the shell reads back as the same name, and release.py and the check agree on it (no false "differs")."""
        import subprocess
        skin = "L'Cronx - VST - MAKINA"
        sub = {"@NAME@": "MAKINA", "@SO_NAME@": "makina.so", "@SKIN@": skin, "@EXTRAS@": "", "@VERSION@": "1.0.0",
               "@UID@": "416e4d6b", "@LEGACY_SO@": "/sdcard/vst/makina.so", "@USER_DATA@": "", "@RETIRE@": "", "@ID@": "makina", "@MIN_OS@": ""}
        for script in ("install.sh", "uninstall.sh"):
            with open(os.path.join(catalog_check.HERE, "release", script)) as f:
                text = catalog_check.render_installer(f.read(), sub)
            self.assertNotIn("@SKIN@", text)
            line = next(l for l in text.split("\n") if l.startswith("NAME='"))
            self.assertIn("SKIN='L'\\''Cronx - VST - MAKINA'", line)
            self.assertIn("portable/" + skin if script == "install.sh" else "MAKINA", text)   # comments keep the plain name
            out = subprocess.run(["sh", "-c", line + '; printf %s "$SKIN"'], capture_output=True, text=True, check=True).stdout
            self.assertEqual(out, skin)

    def test_shipped_previous_templates_are_templates(self):
        """Every file under tools/release/previous/ is a placeholder template with LF line endings, like the current ones."""
        root = catalog_check.PREVIOUS_TEMPLATES
        found = 0
        for d in sorted(os.listdir(root)):
            for script in ("install.sh", "uninstall.sh"):
                path = os.path.join(root, d, script)
                if os.path.exists(path):
                    found += 1
                    with open(path, "rb") as f:
                        data = f.read()
                    self.assertIn(b"@SKIN@", data, path)
                    self.assertEqual(data.count(b"\r"), 0, path)
        self.assertGreaterEqual(found, 2)

    @staticmethod
    def _install(zf):
        return [zf.read(n) for n in zf.namelist() if n.endswith("/install.sh")][0]

    def test_catalog_needs_repo_and_license(self):
        t = self.tmp
        z = self.build()
        z2 = self.tamper(z, "mpc-plugin.json", lambda d: json.dumps({**json.loads(d), "license": None}).encode())
        e, _, _ = catalog_check.check(z2, catalog=True)
        self.assertTrue(any("license" in x for x in e))

    def test_symlinks_inside_package_ok_outside_rejected(self):
        z = self.build()
        def add(target):
            out = z + "." + str(abs(hash(target))) + ".zip"
            with zipfile.ZipFile(z) as zin, zipfile.ZipFile(out, "w") as zout:
                for i in zin.infolist():
                    zout.writestr(i, zin.read(i.filename))
                top = zin.namelist()[0].split("/")[0]
                i = zipfile.ZipInfo(top + "/portable/Acme - VST - Test Synth/d1/l"); i.external_attr = 0o120777 << 16
                zout.writestr(i, target)
            return out
        e, _, _ = catalog_check.check(add("../d2/x"), catalog=True)
        self.assertFalse(any("symlink" in x for x in e))
        e, _, _ = catalog_check.check(add("../../../../etc/passwd"), catalog=True)
        self.assertTrue(any("symlink" in x for x in e))

    def test_id_mismatch_with_registry(self):
        e, _, _ = catalog_check.check(self.build(), expect_id="other")
        self.assertTrue(any("registry id" in x for x in e))



import catalog_build  # noqa: E402
import catalog_listings  # noqa: E402


class TilePresetTest(Base):
    """tools/xpl.py: the Instruments-browser tile and the Default preset ship inside the skin folder."""

    def test_tile_and_preset_ship_in_the_folder(self):
        import xpl
        import zlib
        skin = os.path.join(self.tmp, "Acme - VST - Test Synth")
        os.makedirs(skin)
        png = os.path.join(self.tmp, "tile.png")
        open(png, "wb").write(fake_png(270, 110))
        xpl.write_tile(png, skin)
        xpl.write_default_preset(skin, "Test Synth", "Acme", "TsSy", "test_synth.so")
        z = self.build()
        errors, warnings, rec = catalog_check.check(z, catalog=True)
        self.assertEqual((errors, warnings), ([], []))
        with zipfile.ZipFile(z) as zf:
            top = zf.namelist()[0].split("/")[0]
            base = "%s/portable/Acme - VST - Test Synth/" % top
            self.assertIn(base + "Plugin Skins/browser_images/soundsmode.png", zf.namelist())
            preset = zf.read(base + "Presets/0000-Default.xpl").decode()
            inst = zf.read(top + "/install.sh").decode()
        self.assertIn('file="%payload-path%/Acme - VST - Test Synth/test_synth.so"', preset)
        self.assertIn('uid="54735379"', preset)   # 'TsSy'
        self.assertIn("<preset>Default</preset>", preset)
        self.assertIn('Presets/*.xpl', inst)   # the installer fills in the placeholder
        state = preset.split("<state>")[1].split("</state>")[0]
        b = xpl.b64dec(state)
        self.assertEqual(b[:4] + b[8:12], b"CcnKFBCh")
        self.assertEqual(b[16:20], b"TsSy")
        self.assertEqual(b[-5:], b"\0\0\0\1\0")   # a 1-byte chunk: the empty state
        self.assertEqual(xpl.b64enc(b), state)
        self.assertEqual(xpl.b64dec(xpl.b64enc(bytes(range(256)))), bytes(range(256)))
        self.assertEqual(xpl.b64enc(b"\x01"), "1.A.")   # six-bit groups, least-significant bits first, as JUCE writes them
        open(png, "wb").write(fake_png(64, 64))
        with self.assertRaises(SystemExit):
            xpl.write_tile(png, skin)

    def test_browser_images_folder_ships_tile_and_icon(self):
        import xpl
        skin = os.path.join(self.tmp, "Acme - VST - Icon Synth")
        src = os.path.join(self.tmp, "browser_images")
        os.makedirs(skin)
        os.makedirs(src)
        open(os.path.join(src, "soundsmode.png"), "wb").write(fake_png(270, 110))
        open(os.path.join(src, "trackedit.png"), "wb").write(fake_png(64, 64))
        out = xpl.write_browser_images(src, skin)
        self.assertEqual(sorted(os.path.relpath(p, skin) for p in out),
                         [os.path.join("Plugin Skins", "browser_images", f) for f in ("soundsmode.png", "trackedit.png")])
        self.assertFalse(xpl.has_presets(skin))
        xpl.write_default_preset(skin, "Icon Synth", "Acme", "IcSy", "icon_synth.so")
        self.assertTrue(xpl.has_presets(skin))
        open(os.path.join(src, "trackedit.png"), "wb").write(fake_png(48, 48))
        with self.assertRaises(SystemExit):
            xpl.write_browser_images(src, skin)
        os.remove(os.path.join(src, "trackedit.png"))
        os.remove(os.path.join(src, "soundsmode.png"))
        with self.assertRaises(SystemExit):
            xpl.write_browser_images(src, skin)


def fake_png(w, h):
    import struct
    import zlib
    def chunk(t, d):
        return struct.pack(">I", len(d)) + t + d + struct.pack(">I", zlib.crc32(t + d) & 0xffffffff)
    raw = b"".join(b"\0" + bytes(w * 3) for _ in range(h))
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(raw)) + chunk(b"IEND", b""))


class LayoutWarningTest(unittest.TestCase):
    def test_hardcoded_data_path(self):
        import gen_vst
        old = {"name": "X", "defines": {"MODULE_DIR": '"/sdcard/vst/x"'}}
        self.assertEqual(len(gen_vst.layout_warnings(old)), 1)
        self.assertEqual(gen_vst.layout_warnings({"name": "X", "defines": {"MODULE_SUBDIR": '"x"', "MODULE_DIR": '"/sdcard/vst/x"'}}), [])
        self.assertEqual(gen_vst.layout_warnings({"name": "X", "defines": {"HAS_LFO_BPM": 1}}), [])
        self.assertEqual(gen_vst.layout_warnings({"name": "X"}), [])


class AddinTest(Base):
    """tools/release_addin.py packages an addin (a library MPC preloads) and catalog_check.py validates it."""
    MANIFEST = ('# a test addin\nADDIN_ID=test-addin\nADDIN_NAME="Test addin"   # shown\nADDIN_SO=libtest.so\n'
                'ADDIN_CONF=test.conf\nADDIN_FILES="helper"\nADDIN_DONE="Open it."\n')

    def build_addin(self, manifest=None, machine=40, version="1.2.0", repo="acme/mpc-addin-test", elf_class=1, glibc=b"GLIBC_2.30", exports=(), helper=b"data\n", imports=()):
        d = os.path.join(self.tmp, "pkg")
        os.makedirs(d, exist_ok=True)
        open(os.path.join(d, "addin.manifest"), "w").write(manifest or self.MANIFEST)
        fake_so(os.path.join(d, "libtest.so"), machine, glibc=glibc, elf_class=elf_class, exports=exports, imports=imports)
        open(os.path.join(d, "test.conf"), "w").write("x=1\n")
        open(os.path.join(d, "helper"), "wb").write(helper)
        out = os.path.join(self.tmp, "dist")
        r = subprocess.run([sys.executable, os.path.join(HERE, "release_addin.py"), "--dir", d, "--version", version,
                            "--repo", repo, "--license", "MIT", "-o", out], capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stderr)
        arch = "aarch64" if machine == 183 else "armv7"
        return os.path.join(out, "Test-addin-%s-mpc-%s.zip" % (version, arch))

    def rezip(self, zpath, fn):
        """Rewrite the package through fn({relative name: bytes}) and fix SHA256SUMS."""
        import hashlib
        with zipfile.ZipFile(zpath) as z:
            top = z.infolist()[0].filename.split("/")[0]
            data = {i.filename[len(top) + 1:]: z.read(i) for i in z.infolist()}
        fn(data)
        data["SHA256SUMS"] = "".join("%s  %s\n" % (hashlib.sha256(v).hexdigest(), k) for k, v in sorted(data.items())
                                     if k != "SHA256SUMS").encode()
        out = zpath + ".r.zip"
        with zipfile.ZipFile(out, "w") as z:
            for k, v in data.items():
                z.writestr(top + "/" + k, v)
        return out

    def errors(self, zpath):
        return catalog_check.check(zpath, catalog=True, expect_id="test-addin", expect_repo="acme/mpc-addin-test")[0]

    def test_good_addin(self):
        z = self.build_addin()
        errors, warnings, rec = catalog_check.check(z, catalog=True, expect_id="test-addin", expect_repo="acme/mpc-addin-test")
        self.assertEqual((errors, warnings), ([], []))
        m = rec["manifest"]
        self.assertEqual((m["kind"], m["layout"], m["so"], m["conf"], m["files"], m["user_data"]),
                         ("addin", "addin", "libtest.so", "test.conf", ["helper"], ["test.conf"]))
        self.assertTrue(rec["defer"])
        with zipfile.ZipFile(z) as zf:
            am = zf.read("Test-addin-1.2.0/addin.manifest").decode()
            for f in catalog_check.ADDIN_SCRIPTS:
                self.assertEqual(zf.read("Test-addin-1.2.0/" + f), open(os.path.join(HERE, "release", "addin", f), "rb").read())
                self.assertEqual(zf.getinfo("Test-addin-1.2.0/" + f).external_attr >> 16 & 0o777, 0o755)
        self.assertTrue(am.endswith("ADDIN_VERSION=1.2.0\n"), am)

    def test_a_64_bit_class_arm_library_is_refused(self):
        z = self.rezip(self.build_addin(), lambda f: f.update({"libtest.so": f["libtest.so"][:4] + b"\x02" + f["libtest.so"][5:]}))
        self.assertIn("libtest.so is not a 32-bit ARM library (manifest arch armv7)", self.errors(z))

    def test_an_aarch64_addin_is_accepted(self):
        """Gen2 (aarch64) addins are allowed, same as plugins (2026-10-23: addins were armv7-only before)."""
        z = self.build_addin(machine=183, elf_class=2)
        self.assertTrue(z.endswith("-mpc-aarch64.zip"), z)
        errors, _, rec = catalog_check.check(z, catalog=True, expect_id="test-addin", expect_repo="acme/mpc-addin-test")
        self.assertEqual(errors, [])
        self.assertEqual(rec["manifest"]["arch"], "aarch64")

    def test_catalog_build_attaches_an_aarch64_sibling_to_an_addin(self):
        """catalog_build.py's aarch64-sibling check compared manifest["uid"] unconditionally, which only a VST
        plugin's manifest has -- an addin's aarch64 sibling always failed with 'download/validate failed: uid'
        (found 2026-10-23, mpc-addin-commander's real release, catalog issue #515)."""
        z32 = self.build_addin(exports=("snd_pcm_writei",), imports=("dlsym",))
        z64 = self.build_addin(machine=183, elf_class=2)   # fake_so's tables are 32-bit-shaped: this one reads as importing no dlsym
        entry = {"id": "test-addin", "name": "Test addin", "author": "A", "repo": "acme/mpc-addin-test",
                  "kind": "addin", "license": "MIT", "summary": "s"}
        rel = {"tag_name": "v1.2.3", "prerelease": False, "draft": False, "published_at": "2026-10-23T00:00:00Z", "body": "",
               "assets": [{"id": 1, "name": os.path.basename(z32), "browser_download_url": "https://x/" + os.path.basename(z32), "download_count": 1},
                          {"id": 2, "name": os.path.basename(z64), "browser_download_url": "https://x/" + os.path.basename(z64), "download_count": 1}]}
        gh = FakeGitHub({"acme/mpc-addin-test": [rel]}, {1: z32, 2: z64})
        cat, problems = catalog_build.build([entry], gh, os.path.join(self.tmp, "cache"), set())
        self.assertEqual(problems, [])
        v = cat["plugins"][0]["versions"][0]
        self.assertTrue(v["gen2"])
        self.assertEqual(set(v["assets"]), {"armv7", "aarch64"})
        self.assertEqual(v["hooks"], ["snd_pcm_writei"])
        self.assertFalse(v["chains"])   # the armv7 build passes calls on, the Gen2 one doesn't: both must

    def test_hooks_are_what_the_preloaded_library_defines(self):
        """An addin's version record lists the functions its ADDIN_SO defines (what it replaces in MPC); a helper program in the zip
        does not count (the remote addin's helper exports stderr, 2026-10-26), and a plugin has no hooks."""
        helper = os.path.join(self.tmp, "helper.elf")
        fake_so(helper, exports=("stderr", "snd_pcm_open"))
        z = self.build_addin(exports=("snd_pcm_writei", "snd_pcm_hw_params", "_init"), helper=open(helper, "rb").read())
        errors, _, rec = catalog_check.check(z, catalog=True, expect_id="test-addin", expect_repo="acme/mpc-addin-test")
        self.assertEqual(errors, [])
        self.assertEqual(rec["hooks"], ["snd_pcm_hw_params", "snd_pcm_writei"])
        self.assertEqual(rec["requires"], "")
        self.assertFalse(rec["chains"])   # no dlsym or dlvsym: it can't be looking up the next definition

    def test_a_bundled_cxx_runtime_is_not_counted_as_hooks(self):
        so = os.path.join(self.tmp, "x.so")
        fake_so(so, exports=("snd_pcm_writei", "_ZNSt6vectorIiSaIiEE9push_backEv", "__cxa_throw", "_Unwind_Resume", "__aeabi_idiv",
                             "_ZN4juce12AudioBufferIfE5clearEv"))
        self.assertEqual(catalog_check.exported_functions(open(so, "rb").read()), {"snd_pcm_writei", "_ZN4juce12AudioBufferIfE5clearEv"})

    def test_passing_calls_on_is_read_from_the_imports(self):
        so = os.path.join(self.tmp, "x.so")
        for imports, extra, want in ((("dlsym",), b"", True), (("dlvsym", "dlsym"), b"", True), ((), b"", False),
                                     (("dlsym", "dlopen"), b"libasound.so.2\0", False),   # opens the real library itself
                                     (("dlsym", "dlopen"), b"", True), (("dlsym",), b"libasound.so.2\0", True)):
            fake_so(so, imports=imports)
            self.assertEqual(catalog_check.passes_calls_on(open(so, "rb").read() + extra), want, (imports, extra))

    def test_addins_that_define_the_same_functions_are_paired_only_when_one_may_not_pass_them_on(self):
        import catalog_build
        add = lambda i, hooks, chains=True, ch="stable": {"id": i, "name": i.title(), "kind": "addin", "latest": "1.0.0" if ch == "stable" else None,
                                                          "latest_beta": "1.0.0" if ch == "beta" else None,
                                                          "versions": [{"version": "1.0.0", "channel": ch, "hooks": hooks, "chains": chains}]}
        plugins = [add("usb", ["snd_pcm_open", "snd_pcm_writei", "usbg_enable_gadget"]), add("skip", ["snd_pcm_writei", "snd_rawmidi_read"]),
                   add("link", ["snd_pcm_writei"], chains=False, ch="beta"), add("files", ["files_start"], chains=False),
                   {"id": "synth", "name": "Synth", "kind": "instrument", "latest": "1.0.0", "versions": [{"version": "1.0.0", "channel": "stable"}]}]
        got = catalog_build.hook_overlaps_of(plugins)
        # usb and skip share snd_pcm_writei but both pass it on: not listed; files shares nothing
        self.assertEqual(got, [{"ids": ["usb", "link"], "versions": ["1.0.0", "1.0.0"], "symbols": ["snd_pcm_writei"], "unchained": ["link"]},
                               {"ids": ["skip", "link"], "versions": ["1.0.0", "1.0.0"], "symbols": ["snd_pcm_writei"], "unchained": ["link"]}])
        by = {p["id"]: p for p in plugins}
        self.assertEqual([o["id"] for o in by["usb"]["shares_hooks"]], ["link"])
        self.assertEqual([o["id"] for o in by["link"]["shares_hooks"]], ["usb", "skip"])
        self.assertEqual(by["files"]["shares_hooks"], [])
        self.assertNotIn("shares_hooks", by["synth"])   # a plugin is loaded by MPC's plugin host, not preloaded
        self.assertEqual(catalog_build.hook_overlaps_of(plugins), got)   # idempotent: build() and main() both call it
        del plugins[2]["versions"][0]["chains"]   # a record from before the field counts as passing calls on
        self.assertEqual(catalog_build.hook_overlaps_of(plugins), [])
        # the stable version is compared, not a newer beta: the installers install stable
        two = add("two", ["snd_pcm_writei"])
        two["versions"].insert(0, {"version": "1.1.0", "channel": "beta", "hooks": ["snd_pcm_writei"], "chains": False})
        two["latest_beta"] = "1.1.0"
        self.assertEqual(catalog_build.hook_overlaps_of([add("usb", ["snd_pcm_writei"]), two]), [])

    def test_release_refuses_bad_input(self):
        for bad in ("ADDIN_ID=Test_Addin\nADDIN_SO=libtest.so\n", "ADDIN_ID=t\nADDIN_SO=libtest.so\nADDIN_FILES=missing\n",
                    "ADDIN_ID=t\nADDIN_SO=$(reboot)\n", "ADDIN_ID=t\nADDIN_SO=libtest.so\nADDIN_CONF=install.sh\n"):
            shutil.rmtree(os.path.join(self.tmp, "pkg"), ignore_errors=True)
            d = os.path.join(self.tmp, "pkg"); os.makedirs(d)
            open(os.path.join(d, "addin.manifest"), "w").write(bad)
            fake_so(os.path.join(d, "libtest.so"))
            open(os.path.join(d, "install.sh"), "w").write("")
            r = subprocess.run([sys.executable, os.path.join(HERE, "release_addin.py"), "--dir", d, "--version", "1.0.0",
                                "-o", os.path.join(self.tmp, "o")], capture_output=True, text=True)
            self.assertNotEqual(r.returncode, 0, bad)

    def test_web_page_keys(self):
        # a declared web page (docs/ADDINS.md, "Declaring a web page") packages and checks clean; bad values are refused by
        # both release_addin.py and the checker
        good = self.MANIFEST + "ADDIN_LOGIN=1\nADDIN_WEB_PORT=6760\nADDIN_WEB_PORT_SETTING=port\nADDIN_WEB_PATH=/files/\n"
        errors, _, _ = catalog_check.check(self.build_addin(manifest=good), catalog=True)
        self.assertEqual(errors, [])
        for bad, expect in (("ADDIN_WEB_PORT=99999\n", "port number"), ("ADDIN_WEB_PORT=6760\nADDIN_WEB_PATH=/x/../y/\n", "ADDIN_WEB_PATH"),
                            ("ADDIN_WEB_PORT=6760\nADDIN_WEB_PATH=/files\n", "ADDIN_WEB_PATH"),
                            ("ADDIN_WEB_PATH=/files/\n", "need ADDIN_WEB_PORT"), ("ADDIN_LOGIN=yes\n", "ADDIN_LOGIN"),
                            ("ADDIN_WEB_PORT=6760\nADDIN_WEB_PORT_SETTING=a;b\n", "ADDIN_WEB_PORT_SETTING")):
            open(os.path.join(self.tmp, "pkg", "addin.manifest"), "w").write(self.MANIFEST + bad)
            r = subprocess.run([sys.executable, os.path.join(HERE, "release_addin.py"), "--dir", os.path.join(self.tmp, "pkg"),
                                "--version", "1.2.0", "-o", os.path.join(self.tmp, "o")], capture_output=True, text=True)
            self.assertNotEqual(r.returncode, 0, bad)
            self.assertIn(expect, r.stderr, bad)
            z = self.rezip(self.build_addin(), lambda d: d.__setitem__("addin.manifest", d["addin.manifest"] + bad.encode()))
            self.assertTrue(any(expect in e for e in self.errors(z)), "%s: %s" % (bad, self.errors(z)))

    def test_tampering_is_caught(self):
        z = self.build_addin()
        cases = [
            ("a manifest that runs code", lambda d: d.__setitem__("addin.manifest", d["addin.manifest"] + b"ADDIN_DONE=$(reboot)\n"),
             "not a plain assignment"),
            ("an unknown key", lambda d: d.__setitem__("addin.manifest", d["addin.manifest"] + b"LD_PRELOAD=/x.so\n"), "known key"),
            ("a manifest that disagrees", lambda d: d.__setitem__("addin.manifest", d["addin.manifest"].replace(b"libtest.so", b"other.so")),
             "ADDIN_SO"),
            ("an extra file", lambda d: d.__setitem__("payload.sh", b"x"), "unexpected file payload.sh"),
            ("a missing data file", lambda d: d.pop("helper"), "missing helper"),
            ("a library that is not ELF", lambda d: d.__setitem__("libtest.so", b"#!/bin/sh"), "not an ELF"),
            ("an x86 library", lambda d: d.__setitem__("libtest.so", d["libtest.so"][:18] + (62).to_bytes(2, "little") + d["libtest.so"][20:]),
             "32-bit ARM"),
            ("a plugin kind", lambda d: d.__setitem__("mpc-plugin.json", d["mpc-plugin.json"].replace(b'"kind": "addin"', b'"kind": "effect"')),
             "kind must be addin"),
            ("no installer library", lambda d: d.pop("addin-lib.sh"), "missing addin-lib.sh"),
        ]
        for what, fn, expect in cases:
            errors = self.errors(self.rezip(z, fn))
            self.assertTrue(any(expect in e for e in errors), "%s: %s" % (what, errors))

    def test_modified_installer_warns(self):
        z = self.rezip(self.build_addin(), lambda d: d.__setitem__("install.sh", d["install.sh"] + b"\n# changed\n"))
        errors, warnings, _ = catalog_check.check(z, catalog=True)
        self.assertEqual(errors, [])
        self.assertTrue(any("install.sh differs" in w for w in warnings), warnings)

    def test_registry_build_and_tsv(self):
        import catalog_build, catalog_site
        entry = {"id": "test-addin", "name": "Test addin", "author": "A", "repo": "acme/mpc-addin-test", "kind": "addin",
                 "license": "MIT", "summary": "s", "style": "control", "tags": ["remote", "network"]}
        self.assertEqual(catalog_build.check_entry(entry), [])
        self.assertTrue(catalog_build.check_entry(dict(entry, distribution="build-yourself")))
        rel = lambda tag, aid: {"tag_name": tag, "prerelease": False, "draft": False, "published_at": "2026-10-02T00:00:00Z",
                                "body": "", "assets": [{"id": aid, "name": "x-mpc-armv7.zip", "browser_download_url": "https://x/a.zip"}]}
        gh = FakeGitHub({"acme/mpc-addin-test": [rel("v1.2.0", 1)]}, {1: self.build_addin()})
        cat, problems = catalog_build.build([entry], gh, os.path.join(self.tmp, "cache"), set())
        self.assertEqual(problems, [])
        self.assertEqual(cat["plugins"][0]["latest"], "1.2.0")
        row = catalog_site.tsv(cat, []).splitlines()[1].split("\t")
        self.assertEqual(row[:8], ["plugin", "test-addin", "1.2.0", "1", "addin", "Test addin", "-", "-"])
        self.assertEqual((row[12], row[13]), ("test.conf", "1"))
        self.assertEqual(row[14:16], ["-", row[15]])   # an addin has no skin, so no os_compat; max_glibc is whatever its library needs
        self.assertEqual(row[19:21], ["-", "-"])        # no extra requirements, no other addin replaces the same functions
        # an addin release listed under an instrument entry (or the reverse) is refused
        cat, problems = catalog_build.build([dict(entry, kind="instrument")], gh, os.path.join(self.tmp, "cache"), set())
        self.assertEqual(cat["plugins"][0]["versions"], [])
        self.assertIn("is an addin", problems[0]["error"])

    def test_installer_shell_tests(self):
        """tools/test_addin.sh: the LD_PRELOAD installer against scratch systemd trees."""
        # It fakes a read-only root with file permissions, which root ignores: as root, run it as an unprivileged user (as CI does).
        drop = []
        if hasattr(os, "geteuid") and os.geteuid() == 0 and shutil.which("setpriv"):
            import pwd
            try:
                pwd.getpwnam("nobody"); drop = ["setpriv", "--reuid=nobody", "--regid=nogroup", "--clear-groups"]
            except KeyError:
                pass
        r = subprocess.run(drop + ["bash", os.path.join(HERE, "test_addin.sh")], capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stdout[-3000:] + r.stderr[-2000:])


class FakeGitHub:
    def __init__(self, releases, zips):
        self.releases, self.zips = releases, zips

    def list_releases(self, repo):
        if repo not in self.releases:
            raise RuntimeError("404")
        return self.releases[repo]

    def download(self, asset, dest):
        shutil.copy(self.zips[asset["id"]], dest)


class BuildTest(Base):
    ENTRY = {"id": "test-synth", "name": "Test Synth", "author": "A", "repo": "acme/test-synth", "kind": "instrument",
             "license": "MIT", "summary": "s", "style": "polysynth", "tags": ["analog", "pads"]}

    def rel(self, tag, aid, pre=False, name="x-mpc-armv7.zip", at="2026-09-29T00:00:00Z"):
        return {"tag_name": tag, "prerelease": pre, "draft": False, "published_at": at, "body": "notes",
                "assets": [{"id": aid, "name": name, "browser_download_url": "https://x/" + name, "download_count": 3}]}

    def test_previous_repos_keep_old_releases_and_downloads(self):
        """A plugin that moved repo: previous_repos brings its older releases (checked against the repo they name) and their downloads."""
        z1, z2 = self.build("1.0.0"), self.build("1.1.0")
        moved = dict(self.ENTRY, repo="acme/new-home", previous_repos=["acme/test-synth"])
        old = [self.rel("v1.0.0", 1, at="2026-09-01T00:00:00Z")]
        new = [self.rel("v1.1.0", 2, at="2026-10-01T00:00:00Z")]
        z2b = os.path.join(self.tmp, "moved.zip")   # the new release names the new repo (manifests + SHA256SUMS rewritten)
        import hashlib
        with zipfile.ZipFile(z2) as zin, zipfile.ZipFile(z2b, "w") as zout:
            data = {i.filename: zin.read(i) for i in zin.infolist()}
            for n in list(data):
                if n.endswith("mpc-plugin.json"):
                    data[n] = (json.dumps(dict(json.loads(data[n]), source_repo="acme/new-home"), indent=2) + "\n").encode()
            top = next(iter(data)).split("/")[0]
            data[top + "/SHA256SUMS"] = "".join("%s  %s\n" % (hashlib.sha256(d).hexdigest(), n.split("/", 1)[1]) for n, d in sorted(data.items())
                                               if not n.endswith("/SHA256SUMS")).encode()
            for i in zin.infolist():
                zout.writestr(i, data[i.filename])
        cat, problems = catalog_build.build([moved], FakeGitHub({"acme/new-home": new, "acme/test-synth": old}, {1: z1, 2: z2b}),
                                            os.path.join(self.tmp, "cache"), set())
        p = cat["plugins"][0]
        self.assertEqual([v["version"] for v in p["versions"]], ["1.1.0", "1.0.0"], problems)
        self.assertEqual(p["downloads"], 6)
        self.assertEqual(catalog_build.check_entry(dict(moved, previous_repos=["acme/new-home"])) != [], True)   # not its own repo

    def test_a_checked_release_is_not_downloaded_again(self):
        """A later build takes a release's check from <cache>/results: the same catalog, nothing downloaded. A replaced asset (a new id),
        changed checking code and CATALOG_FULL each check the zip again."""
        z1, z2 = self.build("1.0.0"), self.build("1.1.0")
        cache, got = os.path.join(self.tmp, "cache"), []

        class Counting(FakeGitHub):
            def download(self, asset, dest):
                got.append(asset["id"])
                super().download(asset, dest)

        def run(releases):
            del got[:]
            for n in os.listdir(cache) if os.path.isdir(cache) else []:
                if n.endswith(".zip"):
                    os.remove(os.path.join(cache, n))   # a new runner holds no zips, only the results
            return catalog_build.build([self.ENTRY], Counting({"acme/test-synth": releases}, {1: z1, 2: z2, 3: z2}), cache, set())

        both = [self.rel("v1.0.0", 1), self.rel("v1.1.0", 2)]
        first = run(both)
        self.assertEqual(sorted(got), [1, 2])
        self.assertEqual([v["version"] for v in first[0]["plugins"][0]["versions"]], ["1.1.0", "1.0.0"], first[1])
        again = run(both)
        self.assertEqual(got, [])
        self.assertEqual((again[0]["plugins"], again[1]), (first[0]["plugins"], first[1]))
        run([self.rel("v1.0.0", 1), self.rel("v1.1.0", 3)])   # the newer release's zip was replaced
        self.assertEqual(got, [3])
        kept = catalog_build._TOOLS_HASH[:]
        try:
            catalog_build._TOOLS_HASH[:] = ["other checking code"]
            run(both)
            self.assertEqual(sorted(got), [1, 2])
        finally:
            catalog_build._TOOLS_HASH[:] = kept
        os.environ["CATALOG_FULL"] = "1"
        try:
            run(both)
            self.assertEqual(sorted(got), [1, 2])
        finally:
            del os.environ["CATALOG_FULL"]

    def test_the_tools_hash_follows_the_checking_code_only(self):
        d = os.path.join(self.tmp, "t")
        os.makedirs(os.path.join(d, "release", "__pycache__"))
        os.makedirs(os.path.join(d, "catalog_site"))
        open(os.path.join(d, "catalog_check.py"), "w").write("x = 1\n")
        first = catalog_build.tools_hash(d)
        for other in ("catalog_site.py", os.path.join("catalog_site", "guide.js"), os.path.join("release", "__pycache__", "a.pyc")):
            open(os.path.join(d, other), "w").write("site text")
            self.assertEqual(catalog_build.tools_hash(d), first, other)
        open(os.path.join(d, "release", "install.sh"), "w").write("#!/bin/sh\n")
        second = catalog_build.tools_hash(d)
        self.assertNotEqual(second, first)
        open(os.path.join(d, "catalog_check.py"), "w").write("x = 2\n")
        self.assertNotEqual(catalog_build.tools_hash(d), second)

    def test_the_tools_hash_covers_what_the_check_imports(self):
        import ast
        top = os.path.dirname(os.path.abspath(catalog_build.__file__))
        todo, seen = ["catalog_check.py"], set()
        while todo:
            name = todo.pop()
            seen.add(name)
            for n in ast.walk(ast.parse(open(os.path.join(top, name), encoding="utf-8").read())):
                mods = [a.name for a in n.names] if isinstance(n, ast.Import) else [n.module] if isinstance(n, ast.ImportFrom) else []
                todo += [m + ".py" for m in mods if m and m + ".py" not in seen and os.path.isfile(os.path.join(top, m + ".py"))]
        self.assertEqual(seen - set(catalog_build.CHECK_FILES), set())
        for name in catalog_build.CHECK_FILES:
            self.assertTrue(os.path.exists(os.path.join(top, name)), name)

    def escaped(self, version="1.0.0"):
        """A release zip as release.py wrote it before #1816: the folder's apostrophe XML-escaped in plugin-meta.xml's file=."""
        self.MANUFACTURER = "L'Acme"
        return self.resum(self.build(version), "plugin-meta.xml", lambda d: d.replace(b"/L'Acme", b"/L&#x27;Acme"))

    def test_escaped_meta_is_listed_as_a_repaired_copy(self):
        """#1816: a release whose file= is XML-escaped can't install, and its zip can't be changed: the catalog lists a copy with that
        one attribute fixed (hosted once, in release repaired-zips) and says so. A zip with anything else wrong is not repaired."""
        z = self.escaped()
        rel = self.rel("v1.0.0", 7, name="Test-Synth-1.0.0-mpc-armv7.zip")
        cache = os.path.join(self.tmp, "cache")
        self.assertTrue(catalog_check.check(z, catalog=True)[0])   # fails as published
        cat, problems = catalog_build.build([self.ENTRY], FakeGitHub({"acme/test-synth": [rel]}, {7: z}), cache, set())
        self.assertEqual(problems, [])
        v = cat["plugins"][0]["versions"][0]
        name = "repaired-7-Test-Synth-1.0.0-mpc-armv7.zip"
        self.assertEqual(v["url"], "https://github.com/%s/releases/download/%s/%s" % (
            catalog_build.SDK_CONVERTED_REPO, catalog_build.REPAIRED_TAG, name))
        self.assertEqual(v["repaired"]["url"], "https://x/Test-Synth-1.0.0-mpc-armv7.zip")
        self.assertTrue([w for w in v["warnings"] if "repaired by the catalog" in w])
        local = os.path.join(cache, "repaired", name)
        self.assertEqual(catalog_build.REPAIRED_PENDING[-1], local)
        self.assertEqual(catalog_check.check(local, catalog=True)[0], [])   # now passes, and v["sha256"] is the copy's
        self.assertEqual(v["sha256"], __import__("hashlib").sha256(open(local, "rb").read()).hexdigest())
        with zipfile.ZipFile(z) as a, zipfile.ZipFile(local) as b:   # nothing but the meta file and the checksum list differs
            self.assertEqual([i.filename for i in a.infolist()], [i.filename for i in b.infolist()])
            diff = sorted(n.rsplit("/", 1)[-1] for n in a.namelist() if a.read(n) != b.read(n))
            self.assertEqual(diff, ["SHA256SUMS", "plugin-meta.xml"])
        # the next build finds the hosted copy and makes no new one; the download count adds up
        catalog_build.REPAIRED_PENDING.clear()
        hosted = {"tag_name": catalog_build.REPAIRED_TAG, "assets": [{"id": 99, "name": name, "download_count": 4,
                  "browser_download_url": v["url"]}]}
        cat2, problems = catalog_build.build([self.ENTRY], FakeGitHub({"acme/test-synth": [rel], catalog_build.SDK_CONVERTED_REPO: [hosted]},
                                                                      {7: z, 99: local}), os.path.join(self.tmp, "cache2"), set())
        self.assertEqual(problems, [])
        self.assertEqual(catalog_build.REPAIRED_PENDING, [])
        v2 = cat2["plugins"][0]["versions"][0]
        self.assertEqual((v2["url"], v2["sha256"], v2["downloads"]), (v["url"], v["sha256"], 7))
        # more wrong than the escape: reported as it is
        bad = self.resum(z, "test_synth.so", lambda d: b"not elf")
        cat3, problems = catalog_build.build([self.ENTRY], FakeGitHub({"acme/test-synth": [rel]}, {7: bad}), os.path.join(self.tmp, "cache3"), set())
        self.assertEqual(cat3["plugins"][0]["versions"], [])
        self.assertEqual(catalog_build.REPAIRED_PENDING, [])

    def test_310_folder_and_sdk_zip(self):
        """A release whose builds are Akai plugin folders gets vst2.folder; its -mpc-sdk.zip is listed under assets.sdk after a check
        (docs/CATALOG_SPEC.md "MPC OS 3.10.1"). There is no tested_310 field: tested.json and Works for me reports already say the OS."""
        import sdk_zip
        z7 = self.build("1.0.0")
        z64 = self.build("1.0.0", machine=183, elf_class=2)
        sdk = os.path.join(self.tmp, "Test-Synth-1.0.0-mpc-sdk.zip")
        sdk_zip.sdk_zip(sdk, [z7, z64])
        rel = self.rel("v1.0.0", 1, name="Test-Synth-1.0.0-mpc-armv7.zip")
        rel["assets"] += [{"id": 2, "name": "Test-Synth-1.0.0-mpc-aarch64.zip", "browser_download_url": "https://x/a64.zip"},
                          {"id": 3, "name": "Test-Synth-1.0.0-mpc-sdk.zip", "browser_download_url": "https://x/sdk.zip"}]

        class GH(FakeGitHub):
            def tested(self, repo):
                return [{"version": "1.0.0", "device": "MPC Live III (Gen2)", "firmware": "3.10.1", "date": "2026-11-05"}]
        cat, problems = catalog_build.build([self.ENTRY], GH({"acme/test-synth": [rel]}, {1: z7, 2: z64, 3: sdk}),
                                            os.path.join(self.tmp, "cache"), set())
        v = cat["plugins"][0]["versions"][0]
        self.assertEqual(v["vst2"], {"folder": "Acme - VST - Test Synth"})
        self.assertEqual(v["assets"]["sdk"]["url"], "https://x/sdk.zip")
        self.assertEqual(len(v["assets"]["sdk"]["sha256"]), 64)
        self.assertNotIn("tested_310", v)
        self.assertEqual(set(v["assets"]), {"armv7", "aarch64", "sdk"})
        # an SDK zip that holds the wrong folder is not listed, and says why
        bad = os.path.join(self.tmp, "bad-mpc-sdk.zip")
        with zipfile.ZipFile(bad, "w") as zb:
            zb.writestr("Other - VST - X/plugin.json", "{}")
        cat, _ = catalog_build.build([self.ENTRY], FakeGitHub({"acme/test-synth": [rel]}, {1: z7, 2: z64, 3: bad}),
                                     os.path.join(self.tmp, "cache2"), set())
        v = cat["plugins"][0]["versions"][0]
        self.assertNotIn("sdk", v["assets"])
        self.assertTrue(any("SDK zip not listed" in w for w in v["warnings"]), v["warnings"])

    def test_tested_json_server_error_keeps_the_published_results(self):
        """raw.githubusercontent.com answered 503 for 29 plugins (2026-11-23) and every one of them lost its badges and got an issue.
        A server error keeps the results of the published catalog (--previous) and is marked transient; a bad file is still ignored."""
        import urllib.error
        z = self.build("1.0.0")
        rel = self.rel("v1.0.0", 1)
        live = {"device": "MPC Live II", "firmware": "3.10.1", "date": "2026-11-15"}
        previous = {"plugins": [{"id": "test-synth", "versions": [{"version": "1.0.0", "tested": [live]}]}]}

        class Busy(FakeGitHub):
            def tested(self, repo):
                raise urllib.error.HTTPError("https://raw/x", 503, "Backend.max_conn reached", {}, None)

        class Bad(FakeGitHub):
            def tested(self, repo):
                raise ValueError("Expecting value: line 1 column 1")
        for gh, kept in ((Busy, [live]), (Bad, [])):
            cat, problems = catalog_build.build([self.ENTRY], gh({"acme/test-synth": [rel]}, {1: z}),
                                                os.path.join(self.tmp, "cache-" + gh.__name__), set(), previous=previous)
            self.assertEqual(cat["plugins"][0]["versions"][0]["tested"], kept, gh.__name__)
            p = [p for p in problems if "tested.json" in p["error"]]
            self.assertEqual(len(p), 1, problems)
            self.assertEqual(p[0].get("transient", False), gh is Busy, p)
        self.assertEqual(catalog_build.previous_tested(None), {})

    def test_github_reads_retry_server_errors_only(self):
        import io
        import urllib.error
        calls = []

        def fake(codes):
            def urlopen(req, timeout=None):
                calls.append(req.full_url)
                c = codes.pop(0)
                if c != 200:
                    raise urllib.error.HTTPError(req.full_url, c, "x", {}, None)
                return io.BytesIO(b'[{"version": "1.0.0", "device": "MPC One"}]')
            return urlopen
        old, delays = catalog_build.urllib.request.urlopen, catalog_build.RETRY_DELAYS
        catalog_build.RETRY_DELAYS = (0, 0, 0)
        try:
            catalog_build.urllib.request.urlopen = fake([503, 429, 200])
            self.assertEqual(catalog_build.GitHub().tested("acme/x")[0]["device"], "MPC One")
            self.assertEqual(len(calls), 3)
            calls.clear(); catalog_build.urllib.request.urlopen = fake([404])
            self.assertEqual(catalog_build.GitHub().tested("acme/x"), [])   # no tested.json: not retried
            self.assertEqual(len(calls), 1)
            calls.clear(); catalog_build.urllib.request.urlopen = fake([502, 502, 502, 502])
            with self.assertRaises(urllib.error.HTTPError) as cm:
                catalog_build.GitHub()._get("https://api.github.com/x")
            self.assertTrue(catalog_build.transient(cm.exception))
            self.assertEqual(len(calls), 4)
            self.assertFalse(catalog_build.transient(urllib.error.HTTPError("u", 403, "x", {}, None)))
        finally:
            catalog_build.urllib.request.urlopen, catalog_build.RETRY_DELAYS = old, delays

    def test_failing_tested_json_reads_stop_retrying(self):
        import urllib.error
        calls, waits = [], []

        def urlopen(req, timeout=None):
            calls.append(req.full_url)
            raise urllib.error.HTTPError(req.full_url, 503, "x", {}, None)
        old = catalog_build.urllib.request.urlopen, catalog_build.time.sleep
        catalog_build.urllib.request.urlopen, catalog_build.time.sleep = urlopen, waits.append
        try:
            src = catalog_build.GitHub()
            tries = []
            for n in range(10):   # the last of the patience still covers a few short waits
                calls.clear()
                with self.assertRaises(urllib.error.HTTPError):
                    src.tested("acme/x%d" % n)
                tries.append(len(calls))
            self.assertEqual(tries[:3], [4, 4, 4])   # 85 s of waits each
            self.assertEqual(tries[-2:], [1, 1])
            self.assertLessEqual(sum(waits), catalog_build.TESTED_PATIENCE)
            calls.clear()
            with self.assertRaises(urllib.error.HTTPError):
                src._get("https://api.github.com/x")   # the API's reads have no fallback: still retried
            self.assertEqual(len(calls), 4)
        finally:
            catalog_build.urllib.request.urlopen, catalog_build.time.sleep = old

    def sdk_only_zip(self, version="1.0.0"):
        """An Akai SDK-format zip as Akai's tools make it: one folder, binaries in VST/, no per-build zips."""
        f = "Acme - VST - Test Synth"
        d = os.path.join(self.tmp, "sdkfolder-" + version, f)
        os.makedirs(os.path.join(d, "VST")); os.makedirs(os.path.join(d, "Plugin Skins"))
        fake_so(os.path.join(d, "VST", "test-synth-arm32.so"))
        fake_so(os.path.join(d, "VST", "test-synth-arm64.so"), machine=183, elf_class=2)
        open(os.path.join(d, "Plugin Skins", "TUI.json"), "w").write("{}")
        open(os.path.join(d, "version.xml"), "w").write("<v/>")
        json.dump({"name": "Test Synth", "manufacturer": "Acme", "version": version, "format": "vst2", "kind": "instrument", "uid": "TeSy",
                   "numInputs": 0, "numOutputs": 2, "file32": "VST/test-synth-arm32.so", "file64": "VST/test-synth-arm64.so"},
                  open(os.path.join(d, "plugin.json"), "w"))
        z = os.path.join(self.tmp, "Test-Synth-%s-mpc-sdk.zip" % version)
        with zipfile.ZipFile(z, "w") as zo:
            for root, _, files in os.walk(d):
                for n in files:
                    p = os.path.join(root, n)
                    zo.write(p, os.path.relpath(p, os.path.dirname(d)))
        return z

    def test_sdk_only_release_is_converted_once_and_reused(self):
        """A release with only an Akai SDK zip is converted into the per-build zips every client installs (3.9.1 included); the
        converted zips are queued for upload once, and a later build reuses the hosted copies (same URL, same checksum)."""
        sdk = self.sdk_only_zip()
        rel = self.rel("v1.0.0", 7, name="Test-Synth-1.0.0-mpc-sdk.zip")
        catalog_build.SDK_PENDING.clear()
        cat, problems = catalog_build.build([self.ENTRY], FakeGitHub({"acme/test-synth": [rel]}, {7: sdk}), os.path.join(self.tmp, "cache"), set())
        self.assertEqual(problems, [])
        v = cat["plugins"][0]["versions"][0]
        self.assertEqual((v["version"], set(v["assets"])), ("1.0.0", {"armv7", "aarch64", "sdk"}))
        base = "https://github.com/%s/releases/download/sdk-converted/" % catalog_build.SDK_CONVERTED_REPO
        self.assertEqual(v["assets"]["armv7"]["url"], base + "test-synth-1.0.0-7-mpc-armv7.zip")
        self.assertEqual(v["assets"]["sdk"]["url"], "https://x/Test-Synth-1.0.0-mpc-sdk.zip")
        self.assertEqual(v["manifest"]["so"], "VST/test-synth-arm32.so")
        pending = list(catalog_build.SDK_PENDING)
        self.assertEqual(sorted(os.path.basename(p) for p in pending), ["test-synth-1.0.0-7-mpc-aarch64.zip", "test-synth-1.0.0-7-mpc-armv7.zip"])
        # hosted now: the next build downloads those copies, queues nothing and lists the same checksum
        hosted = {"tag_name": "sdk-converted", "draft": False, "assets": [
            {"id": 100 + i, "name": os.path.basename(p), "browser_download_url": base + os.path.basename(p), "download_count": 5} for i, p in enumerate(pending)]}
        zips = {7: sdk, **{100 + i: p for i, p in enumerate(pending)}}
        catalog_build.SDK_PENDING.clear()
        cat2, problems2 = catalog_build.build([self.ENTRY], FakeGitHub({"acme/test-synth": [rel], catalog_build.SDK_CONVERTED_REPO: [hosted]}, zips),
                                              os.path.join(self.tmp, "cache2"), set())
        self.assertEqual(problems2, [])
        self.assertEqual(catalog_build.SDK_PENDING, [])
        self.assertEqual(cat2["plugins"][0]["versions"][0]["assets"]["armv7"]["sha256"], v["assets"]["armv7"]["sha256"])

    def test_sdk_only_release_that_cannot_be_converted_says_why(self):
        bad = os.path.join(self.tmp, "x-mpc-sdk.zip")
        with zipfile.ZipFile(bad, "w") as zb:
            zb.writestr("Acme - VST - Test Synth/plugin.json", json.dumps({"name": "Test Synth", "manufacturer": "Acme", "uid": "TeSy"}))
        rel = self.rel("v1.0.0", 8, name="Test-Synth-1.0.0-mpc-sdk.zip")
        catalog_build.SDK_PENDING.clear()
        cat, problems = catalog_build.build([self.ENTRY], FakeGitHub({"acme/test-synth": [rel]}, {8: bad}), os.path.join(self.tmp, "cache"), set())
        self.assertEqual(cat["plugins"][0]["versions"], [])
        self.assertIn("SDK zip could not be converted", problems[0]["error"])

    def test_min_os_opt_out(self):
        """An author who supports only MPC OS 3.10.1+ sets min_os: checked, copied to the catalog and the TSV (clients hide it on older OS)."""
        import catalog_site
        self.assertEqual(catalog_build.check_entry(dict(self.ENTRY, min_os="3.10.1")), [])
        self.assertTrue(catalog_build.check_entry(dict(self.ENTRY, min_os="3.9")))
        gh = FakeGitHub({"acme/test-synth": [self.rel("v1.0.0", 1)]}, {1: self.build("1.0.0")})
        cat, problems = catalog_build.build([dict(self.ENTRY, min_os="3.10.1")], gh, os.path.join(self.tmp, "cache"), set())
        self.assertEqual(cat["plugins"][0]["min_os"], "3.10.1")
        cat["plugins"][0]["distribution"] = "release"
        self.assertEqual(catalog_site.tsv(cat, []).splitlines()[1].split("\t")[-1], "3.10.1")
        cat2, _ = catalog_build.build([self.ENTRY], gh, os.path.join(self.tmp, "cache"), set())
        self.assertNotIn("min_os", cat2["plugins"][0])

    def test_min_os_sample_firmware(self):
        """A Sample-only entry's min_os is the Sample firmware ("1.3"/"1.4"); anything else keeps the MPC OS value."""
        import catalog_site
        sample = dict(self.ENTRY, devices=["mpc-sample"])
        self.assertEqual(catalog_build.check_entry(dict(sample, min_os="1.4")), [])
        self.assertEqual(catalog_build.check_entry(dict(sample, min_os="1.3")), [])
        self.assertTrue(catalog_build.check_entry(dict(sample, min_os="1.5")))
        self.assertTrue(catalog_build.check_entry(dict(sample, min_os="3.10.1")))
        self.assertTrue(catalog_build.check_entry(dict(self.ENTRY, min_os="1.4")))   # not Sample-only: MPC OS values only
        gh = FakeGitHub({"acme/test-synth": [self.rel("v1.0.0", 1)]}, {1: self.build("1.0.0")})
        cat, _ = catalog_build.build([dict(sample, min_os="1.4")], gh, os.path.join(self.tmp, "cache"), set())
        self.assertEqual(cat["plugins"][0]["min_os"], "1.4")
        cat["plugins"][0]["distribution"] = "release"
        self.assertEqual(catalog_site.tsv(cat, []).splitlines()[1].split("\t")[-1], "1.4")

    def test_build_keeps_good_versions_and_reports_bad(self):
        good, newer = self.build("1.0.0"), self.build("1.1.0")
        bad = self.tamper(self.build("1.2.0"), "portable/Acme - VST - Test Synth/test_synth.so", lambda d: d + b"x")
        gh = FakeGitHub({"acme/test-synth": [self.rel("v1.2.0", 3), self.rel("v1.1.0", 2), self.rel("v1.0.0", 1),
                                              self.rel("v1.3.0-b", 4, pre=True, name="nope.txt")]},
                        {1: good, 2: newer, 3: bad})
        cat, problems = catalog_build.build([self.ENTRY], gh, os.path.join(self.tmp, "cache"), {"test-synth@1.0.0"})
        p = cat["plugins"][0]
        self.assertEqual([v["version"] for v in p["versions"]], ["1.1.0", "1.0.0"])
        self.assertEqual(p["latest"], "1.1.0")
        self.assertTrue(p["versions"][1]["yanked"])
        self.assertEqual(p["downloads"], 9)   # all time: every published zip, including the yanked 1.0.0 and the invalid 1.2.0
        self.assertEqual(sorted((x["tag"] for x in problems)), ["v1.2.0", "v1.3.0-b"])

    def test_added_date_comes_from_added_json_else_the_oldest_release(self):
        old, new = self.build("1.0.0"), self.build("1.1.0")
        rels = [self.rel("v1.1.0", 2, at="2026-10-05T00:00:00Z"), self.rel("v1.0.0", 1, at="2026-09-29T00:00:00Z")]
        for added, want in (({"test-synth": "2026-10-20"}, "2026-10-20"), ({}, "2026-09-29"), (None, "2026-09-29")):
            gh = FakeGitHub({"acme/test-synth": rels}, {1: old, 2: new})
            cat, _ = catalog_build.build([self.ENTRY], gh, os.path.join(self.tmp, "cache"), set(), added=added)
            self.assertEqual(cat["plugins"][0]["added"], want)
            self.assertEqual(cat["plugins"][0]["updated"], "2026-10-05")

    def test_added_json_is_checked(self):
        path = os.path.join(self.tmp, "added.json")
        self.assertEqual(catalog_build.load_added(path), ({}, []))   # optional
        open(path, "w").write('{"a": "2026-10-01", "b": "yesterday", "c": 5}')
        added, problems = catalog_build.load_added(path)
        self.assertEqual(added, {"a": "2026-10-01", "b": "yesterday"})
        self.assertEqual(len(problems), 2)
        open(path, "w").write("[1]")
        self.assertEqual(len(catalog_build.load_added(path)[1]), 1)

    def test_flagged_versions_are_listed_and_kept(self):
        old, new = self.build("1.0.0", imports=("socket",)), self.build("1.1.0", imports=("socket", "system"))
        gh = FakeGitHub({"acme/test-synth": [self.rel("v1.1.0", 2), self.rel("v1.0.0", 1)]}, {1: old, 2: new})
        cat, problems = catalog_build.build([self.ENTRY], gh, os.path.join(self.tmp, "cache"), set())
        self.assertEqual(problems, [])
        self.assertEqual(cat["plugins"][0]["latest"], "1.1.0")   # flagged, still listed
        so = "portable/Acme - VST - Test Synth/test_synth.so"
        self.assertEqual(catalog_build.flagged_of(cat), [{"id": "test-synth", "version": "1.1.0", "flags": {   # the newest stable only
            so: {"network": ["socket"], "runs programs": ["system"]}}}])
        self.assertEqual(catalog_build.flagged_of(cat, [dict(self.ENTRY, flags_reviewed=["network"])]),
                         [{"id": "test-synth", "version": "1.1.0", "flags": {so: {"runs programs": ["system"]}}}])
        self.assertEqual(catalog_build.flagged_of(cat, [dict(self.ENTRY, flags_reviewed=["network", "runs programs"])]), [])

    def test_a_non_plugin_release_in_the_repo_is_not_a_problem(self):
        z = self.build("1.0.0")
        e = dict(self.ENTRY, asset_pattern="Test-*-mpc-armv7.zip")
        app = {"tag_name": "desktop-v0.5.2", "prerelease": False, "draft": False, "published_at": "2026-10-11T00:00:00Z", "body": "",
               "assets": [{"id": 9, "name": "mpc-installer-linux.tar.gz", "browser_download_url": "https://x/a", "download_count": 1}]}
        gh = FakeGitHub({"acme/test-synth": [app, self.rel("v1.0.0", 1, name="Test-1.0.0-mpc-armv7.zip")]}, {1: z})
        cat, problems = catalog_build.build([e], gh, os.path.join(self.tmp, "cache"), set())
        self.assertEqual(problems, [])
        self.assertEqual(cat["plugins"][0]["latest"], "1.0.0")

    def gen2_release(self, tag, a32, a64):
        r = self.rel(tag, a32)
        r["assets"].append({"id": a64, "name": "x-mpc-aarch64.zip", "browser_download_url": "https://x/x-mpc-aarch64.zip", "download_count": 1})
        return r

    def test_an_aarch64_asset_is_attached_to_the_same_version(self):
        z32, z64 = self.build("1.0.0"), self.build("1.0.0", machine=183, elf_class=2)
        gh = FakeGitHub({"acme/test-synth": [self.gen2_release("v1.0.0", 1, 2)]}, {1: z32, 2: z64})
        cat, problems = catalog_build.build([self.ENTRY], gh, os.path.join(self.tmp, "cache"), set())
        self.assertEqual(problems, [])
        v = cat["plugins"][0]["versions"][0]
        self.assertTrue(v["gen2"])
        self.assertEqual(set(v["assets"]), {"armv7", "aarch64"})
        self.assertEqual(v["url"], v["assets"]["armv7"]["url"])   # schema-1 readers still get the armv7 zip
        self.assertEqual(v["assets"]["aarch64"]["url"], "https://x/x-mpc-aarch64.zip")
        self.assertNotEqual(v["assets"]["aarch64"]["sha256"], v["assets"]["armv7"]["sha256"])
        row = catalog_site.tsv(cat, []).splitlines()[1].split("\t")
        self.assertEqual(row[16:19], [str(v["assets"]["aarch64"]["size"]), v["assets"]["aarch64"]["sha256"], "https://x/x-mpc-aarch64.zip"])

    def test_downloads_count_both_builds_and_releases_from_before_the_gen1_build(self):
        z32, z64 = self.build("1.1.0"), self.build("1.1.0", machine=183, elf_class=2)
        gen2_only = self.rel("v1.0.0", 3, name="x-mpc-aarch64.zip", at="2026-09-01T00:00:00Z")   # 3 downloads
        gh = FakeGitHub({"acme/test-synth": [self.gen2_release("v1.1.0", 1, 2), gen2_only]}, {1: z32, 2: z64})   # 3 and 1
        cat, _ = catalog_build.build([dict(self.ENTRY, asset_pattern="x-mpc-armv7.zip")], gh, os.path.join(self.tmp, "cache"), set())
        p = cat["plugins"][0]
        self.assertEqual([(v["version"], v["downloads"]) for v in p["versions"]], [("1.1.0", 4)])
        self.assertEqual(p["downloads"], 7)

    def test_a_gen2_only_plugin_is_listed_with_its_aarch64_zip(self):
        """asset_pattern for the Gen2 build alone (a plugin whose engine has no 32-bit ARM backend): the one zip is the Gen2 build,
        url/sha256 stay it for schema-1 readers, gen2_only says no Gen1 build exists, and catalog.tsv blanks the armv7 columns."""
        z64 = self.build("1.0.0", machine=183, elf_class=2)
        rel = self.rel("v1.0.0", 7, name="x-mpc-aarch64.zip")
        entry = dict(self.ENTRY, asset_pattern="*-mpc-aarch64.zip")
        gh = FakeGitHub({"acme/test-synth": [rel]}, {7: z64})
        cat, problems = catalog_build.build([entry], gh, os.path.join(self.tmp, "cache"), set())
        self.assertEqual(problems, [])
        v = cat["plugins"][0]["versions"][0]
        self.assertTrue(v["gen2"] and v["gen2_only"])
        self.assertEqual(list(v["assets"]), ["aarch64"])
        self.assertEqual(v["url"], v["assets"]["aarch64"]["url"])
        row = catalog_site.tsv(cat, []).splitlines()[1].split("\t")
        self.assertEqual(row[9:12], ["-", "-", "-"])
        self.assertEqual(row[16:19], [str(v["assets"]["aarch64"]["size"]), v["assets"]["aarch64"]["sha256"], v["url"]])

    def test_a_gen2_only_pattern_refuses_an_armv7_zip(self):
        entry = dict(self.ENTRY, asset_pattern="*-mpc-aarch64.zip")
        gh = FakeGitHub({"acme/test-synth": [self.rel("v1.0.0", 7, name="x-mpc-aarch64.zip")]}, {7: self.build("1.0.0")})
        cat, problems = catalog_build.build([entry], gh, os.path.join(self.tmp, "cache"), set())
        self.assertTrue(any("Gen2 build" in p["error"] for p in problems), problems)

    def test_a_version_without_an_aarch64_asset_has_no_gen2(self):
        gh = FakeGitHub({"acme/test-synth": [self.rel("v1.0.0", 1)]}, {1: self.build("1.0.0")})
        cat, problems = catalog_build.build([self.ENTRY], gh, os.path.join(self.tmp, "cache"), set())
        v = cat["plugins"][0]["versions"][0]
        self.assertFalse(v.get("gen2"))
        self.assertEqual(list(v["assets"]), ["armv7"])
        self.assertEqual(catalog_site.tsv(cat, []).splitlines()[1].split("\t")[16:19], ["-", "-", "-"])

    def test_a_pattern_without_armv7_has_no_aarch64_sibling(self):
        entry = dict(self.ENTRY, asset_pattern="x-*.zip")
        gh = FakeGitHub({"acme/test-synth": [self.rel("v1.0.0", 1)]}, {1: self.build("1.0.0")})
        cat, problems = catalog_build.build([entry], gh, os.path.join(self.tmp, "cache"), set())
        self.assertEqual(problems, [])
        self.assertFalse(cat["plugins"][0]["versions"][0].get("gen2"))

    def test_a_bad_aarch64_asset_is_reported_and_does_not_hide_the_gen1_release(self):
        z32 = self.build("1.0.0")
        wrong = self.build("1.1.0", machine=183, elf_class=2)   # a different version than the armv7 zip
        gh = FakeGitHub({"acme/test-synth": [self.gen2_release("v1.0.0", 1, 2)]}, {1: z32, 2: wrong})
        cat, problems = catalog_build.build([self.ENTRY], gh, os.path.join(self.tmp, "cache"), set())
        v = cat["plugins"][0]["versions"][0]
        self.assertEqual(v["version"], "1.0.0")
        self.assertFalse(v.get("gen2"))
        self.assertEqual([x["tag"] for x in problems], ["v1.0.0"])
        self.assertIn("aarch64 asset", problems[0]["error"])

    def test_a_newest_release_without_the_pattern_asset_is_reported_unless_the_repo_is_shared(self):
        good = self.build("1.0.0")
        entry = dict(self.ENTRY, asset_pattern="Synth-*-mpc-armv7.zip")
        renamed = self.rel("v1.1.0", 2, name="synth-fixed.zip", at="2026-09-30T00:00:00Z")   # the author swapped the asset
        old = self.rel("v1.0.0", 1, name="Synth-1.0.0-mpc-armv7.zip")
        gh = FakeGitHub({"acme/test-synth": [renamed, old]}, {1: good})
        cat, problems = catalog_build.build([entry], gh, os.path.join(self.tmp, "c"), set())
        self.assertEqual([(x["tag"], x["error"]) for x in problems],
                         [("v1.1.0", "expected one asset matching Synth-*-mpc-armv7.zip, found 0 (the release has synth-fixed.zip)")])
        # an older release from before the pattern existed stays silent
        gh = FakeGitHub({"acme/test-synth": [self.rel("v1.1.0", 1, name="Synth-1.1.0-mpc-armv7.zip", at="2026-09-30T00:00:00Z"),
                                              self.rel("v1.0.0", 2, name="legacy.zip")]}, {1: self.build("1.1.0")})
        self.assertEqual(catalog_build.build([entry], gh, os.path.join(self.tmp, "c2"), set())[1], [])
        # a repo shared by several entries: another plugin's release is not this one's problem
        other = dict(self.ENTRY, id="other-synth", asset_pattern="Other-*-mpc-armv7.zip")
        gh = FakeGitHub({"acme/test-synth": [renamed, old]}, {1: good})
        self.assertEqual(catalog_build.build([entry, other], gh, os.path.join(self.tmp, "c3"), set())[1], [])

    def test_an_old_layout_newest_release_is_a_problem_and_fails_the_portable_check(self):
        old = CatalogTest.legacy_zip(self)   # 1.0.0, no "layout" field
        gh = FakeGitHub({"acme/test-synth": [self.rel("v1.0.0", 1)]}, {1: old})
        cat, problems = catalog_build.build([self.ENTRY], gh, os.path.join(self.tmp, "c"), set())
        self.assertEqual(len(cat["plugins"][0]["versions"]), 1, problems)   # still listed
        self.assertEqual([p["tag"] for p in problems], ["v1.0.0"])
        self.assertIn("old /sdcard/vst layout", problems[0]["error"])
        # required: the release is invalid, so nothing is listed and the problem says why
        cat, problems = catalog_build.build([self.ENTRY], gh, os.path.join(self.tmp, "c2"), set(), require_portable={"test-synth"})
        self.assertEqual(cat["plugins"][0]["versions"], [])
        self.assertTrue(any("old layout" in p["error"] for p in problems), problems)
        # a portable release raises nothing
        gh = FakeGitHub({"acme/test-synth": [self.rel("v1.0.0", 1)]}, {1: self.build("1.0.0")})
        self.assertEqual(catalog_build.build([self.ENTRY], gh, os.path.join(self.tmp, "c3"), set(), require_portable={"test-synth"})[1], [])

    def test_each_version_carries_its_os_compat(self):
        import json
        from test_skin_compat import tui_2x
        old, new = self.build("1.0.0"), self.build("1.1.0", tui=json.dumps(tui_2x()))
        gh = FakeGitHub({"acme/test-synth": [self.rel("v1.1.0", 2), self.rel("v1.0.0", 1)]}, {1: old, 2: new})
        cat, problems = catalog_build.build([self.ENTRY], gh, os.path.join(self.tmp, "c"), set())
        self.assertEqual(problems, [])
        by = {v["version"]: v for v in cat["plugins"][0]["versions"]}
        self.assertEqual(by["1.0.0"]["os_compat"], ["3.x"])
        self.assertEqual(by["1.0.0"]["os_compat_why"], ["TUI.json has no pageData"])
        self.assertEqual(by["1.1.0"]["os_compat"], ["2.x", "3.x"])
        self.assertNotIn("os_compat_why", by["1.1.0"])

    def test_a_failure_with_a_newer_passing_release_is_superseded(self):
        bad = lambda v: self.tamper(self.build(v), "portable/Acme - VST - Test Synth/test_synth.so", lambda d: d + b"x")
        gh = FakeGitHub({"acme/test-synth": [self.rel("v1.3.0", 4, at="2026-10-03T00:00:00Z"),
                                              self.rel("v1.2.0", 3, at="2026-10-02T12:00:00Z"),
                                              self.rel("v1.1.0", 2, at="2026-10-02T09:00:00Z"),
                                              self.rel("v1.0.0", 1, at="2026-10-01T00:00:00Z")]},
                        {1: bad("1.0.0"), 2: bad("1.1.0"), 3: self.build("1.2.0"), 4: bad("1.3.0")})
        _, problems = catalog_build.build([self.ENTRY], gh, os.path.join(self.tmp, "c"), set())
        self.assertEqual({x["tag"]: x["superseded"] for x in problems}, {"v1.0.0": True, "v1.1.0": True, "v1.3.0": False})
        # the passing release is yanked: nothing it would supersede counts as fixed
        _, problems = catalog_build.build([self.ENTRY], gh, os.path.join(self.tmp, "c"), {"test-synth@1.2.0"})
        self.assertFalse(any(x["superseded"] for x in problems))

    def test_tested_json_attaches_to_matching_version(self):
        gh = FakeGitHub({"acme/test-synth": [self.rel("v1.0.0", 1)]}, {1: self.build("1.0.0")})
        gh.tested = lambda repo: [{"version": "v1.0.0", "device": "MPC Live II", "firmware": "3.6", "date": "2026-09-01"},
                                  {"version": "9.9.9", "device": "Force"}]
        cat, _ = catalog_build.build([self.ENTRY], gh, os.path.join(self.tmp, "c"), set())
        self.assertEqual(cat["plugins"][0]["versions"][0]["tested"],
                         [{"device": "MPC Live II", "firmware": "3.6", "date": "2026-09-01"}])

    def shared_test_catalog(self, tested):
        first = os.path.join(self.tmp, "first.zip")
        shutil.copy(self.build("1.0.0"), first)
        second = self.build("1.0.0", extra=("--id", "other-synth"))
        entries = [dict(self.ENTRY, asset_pattern="First-*-mpc-armv7.zip"),
                   dict(self.ENTRY, id="other-synth", asset_pattern="Second-*-mpc-armv7.zip")]
        gh = FakeGitHub({"acme/test-synth": [self.rel("first-v1.0.0", 1, name="First-1.0.0-mpc-armv7.zip"),
                                            self.rel("second-v1.0.0", 2, name="Second-1.0.0-mpc-armv7.zip")]},
                        {1: first, 2: second})
        gh.tested = lambda repo: tested
        cat, problems = catalog_build.build(entries, gh, os.path.join(self.tmp, "shared"), set())
        self.assertEqual(problems, [])
        return {p["id"]: p for p in cat["plugins"]}

    def test_shared_repo_scopes_same_version_test_records(self):
        records = [{"id": "test-synth", "version": "v1.0.0", "device": "MPC Live II", "firmware": "3.9.1", "date": "2026-10-13"},
                   {"id": "other-synth", "version": "1.0.0", "device": "Force", "firmware": "3.9.1.2", "date": "2026-10-14"}]
        plugins = self.shared_test_catalog(records)
        for row in records:
            p = plugins[row["id"]]
            self.assertEqual(p["versions"][0]["tested"], [{k: row[k] for k in ("device", "firmware", "date")}])
            self.assertEqual((p["tier"], p["verified_on"]), ("verified", ["gen1"]))

    def test_shared_repo_untested_sibling_stays_listed(self):
        plugins = self.shared_test_catalog([{"id": "test-synth", "version": "1.0.0", "device": "MPC Live II"}])
        self.assertEqual(plugins["test-synth"]["tier"], "verified")
        sibling = plugins["other-synth"]
        self.assertEqual((sibling["latest"], sibling["tier"], sibling["verified_on"]), ("1.0.0", "listed", []))
        self.assertEqual(sibling["versions"][0]["tested"], [])
        self.assertIn("tested", sibling["bar_missing"])

    def test_shared_repo_ignores_unscoped_test_records(self):
        plugins = self.shared_test_catalog([{"version": "1.0.0", "device": "MPC Live II"}])
        for p in plugins.values():
            self.assertEqual((p["tier"], p["verified_on"]), ("listed", []))
            self.assertEqual(p["versions"][0]["tested"], [])

    def test_tag_prefix_keeps_a_digit_leading_product_name(self):
        """"8x8-vst-v1.0.0" and "9x9-vst-v1.0.0" are different products; both used to collapse to "" (#1041)."""
        for tag, want in (("v1.0.0", ""), ("desktop-v0.5.2", "desktop-"), ("8x8-vst-v1.0.0", "8x8-vst-"), ("9x9-vst-v1.0.0", "9x9-vst-"),
                          ("cw78-vst-v1.3.1", "cw78-vst-"), ("1.0.0", ""), ("tr-mpc-1.2", "tr-mpc-"), (None, "")):
            with self.subTest(tag=tag):
                self.assertEqual(catalog_build.tag_prefix(tag), want)

    def pr_check_setup(self):
        """Two entries of one repo with digit-leading tags; the sibling's release is the newest one."""
        first = os.path.join(self.tmp, "first.zip")
        shutil.copy(self.build("1.0.0"), first)
        second = self.build("1.0.0", extra=("--id", "other-synth"))
        entries = [dict(self.ENTRY, asset_pattern="First-*-mpc-armv7.zip"),
                   dict(self.ENTRY, id="other-synth", asset_pattern="Second-*-mpc-armv7.zip")]
        gh = FakeGitHub({"acme/test-synth": [
            self.rel("9x9-vst-v1.0.0", 2, name="Second-1.0.0-mpc-armv7.zip", at="2026-09-29T00:00:03Z"),
            self.rel("8x8-vst-v1.0.0", 1, name="First-1.0.0-mpc-armv7.zip", at="2026-09-29T00:00:00Z")]}, {1: first, 2: second})
        return entries, gh

    def test_a_pr_check_of_one_entry_skips_its_siblings_newer_release(self):
        """--require-portable builds only the entry under review. A sibling's newer release in the same repo is not a failing
        release of this entry: "expected one asset matching First-*, found 0" (#1041)."""
        entries, gh = self.pr_check_setup()
        cat, problems = catalog_build.build(entries[:1], gh, os.path.join(self.tmp, "pr"), set(),
                                            require_portable={"test-synth"}, all_entries=entries)
        self.assertEqual(problems, [])
        self.assertEqual(cat["plugins"][0]["latest"], "1.0.0")

    def test_a_pr_check_scopes_test_records_like_the_full_build(self):
        """The shared-repo rule (a test record needs its "id") counts the whole registry, not just the entries being checked."""
        entries, gh = self.pr_check_setup()
        gh.tested = lambda repo: [{"version": "1.0.0", "device": "MPC Live II"}]
        cat, problems = catalog_build.build(entries[:1], gh, os.path.join(self.tmp, "pr"), set(), all_entries=entries)
        self.assertEqual(problems, [])
        self.assertEqual((cat["plugins"][0]["tier"], cat["plugins"][0]["versions"][0]["tested"]), ("listed", []))

    def test_explicit_test_ids_do_not_fall_back_to_legacy_matching(self):
        gh = FakeGitHub({"acme/test-synth": [self.rel("v1.0.0", 1)]}, {1: self.build("1.0.0")})
        for ident in ("test-synth", "other-synth", "TEST-SYNTH", "", None, 7, [], {}):
            with self.subTest(id=ident):
                gh.tested = lambda repo: [{"id": ident, "version": "1.0.0", "device": "Force"}]
                cat, problems = catalog_build.build([self.ENTRY], gh, os.path.join(self.tmp, "single"), set())
                p = cat["plugins"][0]
                self.assertEqual(problems, [])
                self.assertEqual(p["tier"], "verified" if ident == "test-synth" else "listed")
                self.assertEqual(len(p["versions"][0]["tested"]), int(ident == "test-synth"))

    def test_tiers(self):
        def tier(entry, tested):
            gh = FakeGitHub({"acme/test-synth": [self.rel("v1.0.0", 1)]}, {1: self.build("1.0.0")})
            gh.tested = lambda repo: tested
            return catalog_build.build([entry], gh, os.path.join(self.tmp, "c%d" % len(os.listdir(self.tmp))), set())[0]["plugins"][0]
        t = [{"version": "1.0.0", "device": "Force", "firmware": "3.6", "date": "2026-10-01"}]
        self.assertEqual(tier(self.ENTRY, [])["tier"], "listed")
        self.assertEqual(tier(self.ENTRY, t)["tier"], "verified")
        capped = tier({**self.ENTRY, "tier": "experimental", "featured": True}, t)
        self.assertEqual((capped["tier"], capped["featured"]), ("experimental", False))
        self.assertTrue(tier({**self.ENTRY, "featured": True}, t)["featured"])
        # a test of an older version does not verify the newest one
        self.assertEqual(tier(self.ENTRY, [{**t[0], "version": "0.9.0"}])["tier"], "listed")
        # nothing valid yet, or a beta alone: experimental
        none = catalog_build.build([self.ENTRY], FakeGitHub({"acme/test-synth": []}, {}), os.path.join(self.tmp, "n"), set())[0]
        self.assertEqual(none["plugins"][0]["tier"], "experimental")
        gh = FakeGitHub({"acme/test-synth": [self.rel("v1.0.0", 1, pre=True)]}, {1: self.build("1.0.0")})
        self.assertEqual(catalog_build.build([self.ENTRY], gh, os.path.join(self.tmp, "b"), set())[0]["plugins"][0]["tier"], "experimental")

    def test_youtube_line_is_carried_into_catalog_json(self):
        gh = FakeGitHub({"acme/test-synth": [self.rel("v1.0.0", 1)]}, {1: self.build("1.0.0")})
        item = catalog_build.build([dict(self.ENTRY, youtube="https://youtu.be/abc123")], gh, os.path.join(self.tmp, "yt"), set())[0]["plugins"][0]
        self.assertEqual(item["youtube"], "https://youtu.be/abc123")
        gh = FakeGitHub({"acme/test-synth": [self.rel("v1.0.0", 1)]}, {1: self.build("1.0.0")})
        self.assertNotIn("youtube", catalog_build.build([self.ENTRY], gh, os.path.join(self.tmp, "yt2"), set())[0]["plugins"][0])

    def test_verified_is_split_by_generation(self):
        def plugin(tested, gen2=True):
            z32 = self.build("1.0.0")
            rel = self.gen2_release("v1.0.0", 1, 2) if gen2 else self.rel("v1.0.0", 1)
            gh = FakeGitHub({"acme/test-synth": [rel]}, {1: z32, 2: self.build("1.0.0", machine=183, elf_class=2)})
            gh.tested = lambda repo: tested
            return catalog_build.build([self.ENTRY], gh, os.path.join(self.tmp, "g%d" % len(os.listdir(self.tmp))), set())[0]["plugins"][0]
        g1 = {"version": "1.0.0", "device": "Force", "firmware": "3.9.1"}
        g2 = {"version": "1.0.0", "device": "MPC Live III (Gen2)", "firmware": "5.0.18"}
        p = plugin([g1])
        self.assertEqual((p["tier"], p["verified_on"]), ("verified", ["gen1"]))
        self.assertIn("tested-gen2", p["bar_missing"])
        self.assertNotIn("tested", p["bar_missing"])
        p = plugin([g2])
        self.assertEqual((p["tier"], p["verified_on"]), ("verified", ["gen2"]))
        self.assertIn("tested", p["bar_missing"])
        self.assertNotIn("tested-gen2", p["bar_missing"])
        p = plugin([g1, g2])
        self.assertEqual(p["verified_on"], ["gen1", "gen2"])
        self.assertFalse({"tested", "tested-gen2"} & set(p["bar_missing"]))
        # a Gen2 test of a version with no Gen2 build verifies nothing; no Gen2 build, no Gen2 bar item
        p = plugin([g2], gen2=False)
        self.assertEqual((p["tier"], p["verified_on"]), ("listed", []))
        self.assertNotIn("tested-gen2", plugin([g1], gen2=False)["bar_missing"])
        self.assertEqual(plugin([])["verified_on"], [])

    def test_an_mpc_sample_test_is_its_own_verification(self):
        def plugin(tested, entry=None, gen2=True):
            rel = self.gen2_release("v1.0.0", 1, 2) if gen2 else self.rel("v1.0.0", 1)
            gh = FakeGitHub({"acme/test-synth": [rel]}, {1: self.build("1.0.0"), 2: self.build("1.0.0", machine=183, elf_class=2)})
            gh.tested = lambda repo: tested
            return catalog_build.build([entry or self.ENTRY], gh, os.path.join(self.tmp, "s%d" % len(os.listdir(self.tmp))), set())[0]["plugins"][0]
        smp = {"version": "1.0.0", "device": "MPC Sample", "firmware": "1.3.0"}
        g1 = {"version": "1.0.0", "device": "MPC Key 37", "firmware": "3.9.1"}
        p = plugin([smp])   # not Gen1 (it was counted as Gen1 before the Sample had its own badge), not Gen2
        self.assertEqual((p["tier"], p["verified_on"]), ("verified", ["sample"]))
        self.assertIn("tested", p["bar_missing"])
        self.assertIn("tested-gen2", p["bar_missing"])
        self.assertEqual(plugin([smp, g1])["verified_on"], ["gen1", "sample"])
        self.assertEqual(plugin([smp], gen2=False)["verified_on"], [])   # the Sample runs the aarch64 build: none, nothing verified
        # an entry for the Sample only: devices carried to the catalog, and the bar asks for a Sample test, not Gen1/Gen2 ones
        only = {**self.ENTRY, "devices": ["mpc-sample"]}
        p = plugin([], only)
        self.assertEqual(p["devices"], ["mpc-sample"])
        self.assertIn("tested-sample", p["bar_missing"])
        self.assertFalse({"tested", "tested-gen2"} & set(p["bar_missing"]))
        self.assertNotIn("tested-sample", plugin([smp], only)["bar_missing"])
        self.assertNotIn("devices", plugin([g1]))

    def test_a_dependency_limited_to_some_devices_is_only_for_dependents_limited_to_them(self):
        base = {**self.ENTRY, "id": "draw", "devices": ["mpc-sample"]}
        rack = {**self.ENTRY, "id": "rack", "devices": ["mpc-sample"], "depends": ["draw>=0.3.0"]}
        tool = {**self.ENTRY, "id": "tool", "depends": ["draw"]}   # offered on every MPC, but its dependency isn't
        self.assertEqual(catalog_build.device_dependency_problems([base, rack]), [])
        probs = catalog_build.device_dependency_problems([base, rack, tool])
        self.assertEqual([f for f, _ in probs], ["tool.json"])
        self.assertIn("only for the MPC Sample", probs[0][1])
        # built versions: the unlimited dependent loses its builds (nothing it is offered on can have the dependency), the other keeps them
        def built(pid, devices=None, depends=()):
            v = {"version": "1.0.0", "channel": "stable", "yanked": False, "assets": {"aarch64": {"url": "u"}}, "gen2": True,
                 "depends": [{"id": d, "rules": []} for d in depends]}
            return {"id": pid, "distribution": "release", "versions": [v], **({"devices": devices} if devices else {})}
        plugins = [built("draw", ["mpc-sample"]), built("rack", ["mpc-sample"], ["draw"]), built("tool", None, ["draw"])]
        problems = []
        self.assertTrue(catalog_build.apply_dependencies(plugins, problems))
        by = {p["id"]: p for p in plugins}
        self.assertEqual(by["rack"]["versions"][0]["depends"][0]["pick"], {"aarch64": "1.0.0"})
        self.assertEqual(by["tool"]["versions"], [])
        self.assertTrue(any("only for the MPC Sample" in str(x) for x in problems), problems)

    def test_attribution_is_published_everywhere(self):
        """2026-11-23 draft: the credit line is in catalog.json, every feed and both page footers, and they say the same thing."""
        import catalog_site
        self.assertEqual(catalog_build.ATTRIBUTION["text"], catalog_site.RIGHTS)
        self.assertEqual(catalog_build.ATTRIBUTION["license"], "CC-BY-SA-4.0")
        gh = FakeGitHub({"acme/test-synth": [self.rel("v1.0.0", 1)]}, {1: self.build("1.0.0")})
        cat, _ = catalog_build.build([self.ENTRY], gh, os.path.join(self.tmp, "attr"), set())
        self.assertEqual(cat["attribution"], catalog_build.ATTRIBUTION)
        self.assertIn("open-mpc.github.io", cat["attribution"]["text"])
        self.assertIn("<rights>%s</rights>" % catalog_site.RIGHTS, catalog_site.atom(cat))
        here = os.path.join(os.path.dirname(__file__), "catalog_site")
        for name in ("index.template.html", "page.template.html"):
            html = open(os.path.join(here, name), encoding="utf-8").read()
            self.assertIn("CC BY-SA 4.0", html, name)
            self.assertIn("reusing-the-catalog-terms", html, name)

    def test_quality_bar(self):
        gh = FakeGitHub({"acme/test-synth": [self.rel("v1.0.0", 1)]}, {1: self.build("1.0.0")})
        cat, _ = catalog_build.build([self.ENTRY], gh, os.path.join(self.tmp, "bar"), set())
        p = cat["plugins"][0]
        self.assertIn("screenshot", p["bar_missing"])
        self.assertIn("tested", p["bar_missing"])
        self.assertTrue(set(p["bar_missing"]) <= set(cat["bar"]))
        gh.tested = lambda repo: [{"version": "1.0.0", "device": "Force"}]
        cat, _ = catalog_build.build([{**self.ENTRY, "screenshot": "https://x/s.png"}], gh, os.path.join(self.tmp, "bar2"), set())
        self.assertNotIn("screenshot", cat["plugins"][0]["bar_missing"])
        self.assertNotIn("tested", cat["plugins"][0]["bar_missing"])
        # nothing valid released yet
        cat, _ = catalog_build.build([self.ENTRY], FakeGitHub({"acme/test-synth": []}, {}), os.path.join(self.tmp, "bar3"), set())
        self.assertEqual(cat["plugins"][0]["bar_missing"][0], "stable-release")
        self.assertNotIn("tested", cat["plugins"][0]["bar_missing"])

    def test_maintenance_record_and_bar(self):
        now = datetime.datetime(2026, 11, 9, tzinfo=datetime.timezone.utc)
        gh = FakeGitHub({"acme/test-synth": [self.rel("v1.0.0", 1)]}, {1: self.build("1.0.0")})
        gh.maintenance = lambda repo: {"archived": False, "open_issues": 3, "unanswered": ["2026-11-01", "2026-08-01", "2026-06-15"]}
        cat, _ = catalog_build.build([self.ENTRY], gh, os.path.join(self.tmp, "m1"), set(), now=now)
        p = cat["plugins"][0]
        self.assertEqual(p["maintenance"], {"archived": False, "open_issues": 3, "unanswered": 2, "oldest_unanswered": "2026-06-15"})
        self.assertIn("issues-unanswered", p["bar_missing"])
        self.assertNotIn("archived", p["bar_missing"])
        self.assertEqual(p["tier"], "listed")   # informational: the tier is unchanged
        gh.maintenance = lambda repo: {"archived": True, "open_issues": 0, "unanswered": ["2026-11-01"]}
        p = catalog_build.build([self.ENTRY], gh, os.path.join(self.tmp, "m1"), set(), now=now)[0]["plugins"][0]
        self.assertEqual(p["maintenance"], {"archived": True, "open_issues": 0, "unanswered": 0})
        self.assertEqual([k for k in p["bar_missing"] if k in ("issues-unanswered", "archived")], ["archived"])
        def boom(repo):
            raise RuntimeError("403")
        gh.maintenance = boom   # a failed read leaves the field out and the build goes on
        p = catalog_build.build([self.ENTRY], gh, os.path.join(self.tmp, "m1"), set(), now=now)[0]["plugins"][0]
        self.assertNotIn("maintenance", p)
        self.assertNotIn("issues-unanswered", p["bar_missing"])

    def test_github_maintenance_reads_issues_once_per_repo(self):
        calls = []
        def get(url):
            calls.append(url)
            if url.endswith("/repos/acme/x"):
                return {"archived": False, "has_issues": True, "owner": {"login": "Acme"}}
            return [{"created_at": "2026-01-02T00:00:00Z", "comments": 0, "user": {"login": "bob"}},
                    {"created_at": "2026-01-03T00:00:00Z", "comments": 2, "user": {"login": "bob"}},
                    {"created_at": "2026-01-04T00:00:00Z", "comments": 0, "user": {"login": "acme"}},
                    {"created_at": "2026-01-05T00:00:00Z", "comments": 0, "user": {"login": "bob"}, "pull_request": {}}]
        g = catalog_build.GitHub()
        g._get = get
        m = g.maintenance("acme/x")
        self.assertEqual({k: m[k] for k in ("archived", "open_issues", "unanswered")}, {"archived": False, "open_issues": 3, "unanswered": ["2026-01-02"]})
        self.assertEqual([(i["number"], i["team"]) for i in m["issues"]], [(None, False), (None, False), (None, True)])
        g.maintenance("Acme/X")
        self.assertEqual(len(calls), 2)

    def issue(self, n, user, version="1.0.0", device="MPC Live III", os_="3.9.1", broken=True, created="2026-09-01", labels=(),
              comments=0, team=False):
        body = "Plugin: Test Synth %s\nDevice: %s\nMPC OS: %s\n\n- [%s] It does not work (it does not load, crashes or makes no sound)\n" % (
            version, device, os_, "x" if broken else " ")
        return {"number": n, "created": created, "user": user, "team": team, "labels": list(labels), "comments": comments, "body": body}

    def test_breakage_routes(self):
        now = datetime.datetime(2026, 11, 9, tzinfo=datetime.timezone.utc)
        e, B = self.ENTRY, catalog_build.breakage_of
        three = [self.issue(1, "a"), self.issue(2, "b", device="MPC One G2"), self.issue(3, "c", os_="3.9")]
        b = B(e, "1.0.0", {"issues": three}, {}, now)
        self.assertEqual((b["route"], b["device"], b["os"], b["people"], b["issues"]), ("reports", "gen2", "3.9", 3, [1, 2, 3]))
        # one person three times, or two people, is not enough
        self.assertIsNone(B(e, "1.0.0", {"issues": [self.issue(n, "a") for n in (1, 2, 3)]}, {}, now))
        self.assertIsNone(B(e, "1.0.0", {"issues": three[:2]}, {}, now))
        # an older version, another device class or MPC OS, an unticked box: not the same breakage
        self.assertIsNone(B(e, "1.1.0", {"issues": three}, {}, now))
        self.assertIsNone(B(e, "1.0.0", {"issues": three[:2] + [self.issue(3, "c", device="MPC Live II")]}, {}, now))
        self.assertIsNone(B(e, "1.0.0", {"issues": three[:2] + [self.issue(3, "c", os_="3.10")]}, {}, now))
        self.assertIsNone(B(e, "1.0.0", {"issues": three[:2] + [self.issue(3, "c", broken=False)]}, {}, now))
        # too recent: the author gets BREAKAGE_SILENCE_DAYS to answer
        self.assertIsNone(B(e, "1.0.0", {"issues": [dict(i, created="2026-11-01") for i in three]}, {}, now))
        # the author labelled one as user error: it no longer counts
        self.assertIsNone(B(e, "1.0.0", {"issues": three[:2] + [self.issue(3, "c", labels=["user-error"])]}, {}, now))
        # the author replied on one: not silent
        replied = three[:2] + [self.issue(3, "c", comments=1)]
        self.assertIsNone(B(e, "1.0.0", {"issues": replied}, {}, now, team_replied=lambda n: n == 3))
        self.assertEqual(B(e, "1.0.0", {"issues": replied}, {}, now, team_replied=lambda n: False)["route"], "reports")
        # the author confirmed a single report: enough, at once
        b = B(e, "1.0.0", {"issues": [self.issue(7, "a", created="2026-11-08", labels=["confirmed"])]}, {}, now)
        self.assertEqual((b["route"], b["issues"]), ("author", [7]))
        # a catalog maintainer reproduced it
        self.assertEqual(B(e, "1.0.0", None, {"test-synth@1.0.0": "reproduced on a Live II"}, now)["route"], "maintainer")
        self.assertIsNone(B(e, None, {"issues": three}, {}, now))

    def test_breakage_dry_run_never_changes_the_tier(self):
        now = datetime.datetime(2026, 11, 9, tzinfo=datetime.timezone.utc)
        gh = FakeGitHub({"acme/test-synth": [self.rel("v1.0.0", 1)]}, {1: self.build("1.0.0")})
        gh.tested = lambda repo: [{"version": "1.0.0", "device": "MPC Live III (Gen2)"}, {"version": "1.0.0", "device": "Force"}]
        iss = [self.issue(n, u) for n, u in ((1, "a"), (2, "b"), (3, "c"))]
        gh.maintenance = lambda repo: {"archived": False, "open_issues": 3, "unanswered": [], "issues": iss}
        cat, _ = catalog_build.build([self.ENTRY], gh, os.path.join(self.tmp, "bk"), set(), now=now)
        self.assertEqual(cat["plugins"][0]["tier"], "verified")
        self.assertNotIn("_issues", cat["plugins"][0])
        self.assertEqual([(b["id"], b["route"]) for b in catalog_build.catalog_breakage], [("test-synth", "reports")])

    def test_report_fields(self):
        f = catalog_build.report_fields("Plugin: Test Synth 1.2.0\r\nDevice: MPC Key 61\r\nMPC OS: 3.10.1 beta\r\n\r\n* [X] It does not work")
        self.assertEqual(f, {"version": "1.2.0", "device": "MPC Key 61", "os": "3.10", "broken": True})
        self.assertFalse(catalog_build.report_fields("- [ ] It does not work")["broken"])
        self.assertEqual([catalog_build.report_class(d) for d in ("MPC Live III", "Key 37 G2", "MPC XL", "Live II", "MPC Sample", "Force")],
                         ["gen2", "gen2", "gen2", "gen1", "sample", "gen1"])

    def test_unreadable_repo_is_reported_not_fatal(self):
        cat, problems = catalog_build.build([self.ENTRY], FakeGitHub({}, {}), os.path.join(self.tmp, "c"), set())
        self.assertEqual(cat["plugins"][0]["versions"], [])
        self.assertIsNone(cat["plugins"][0]["latest"])
        self.assertIn("cannot list", problems[0]["error"])
        self.assertTrue(problems[0]["unreadable"])

    def test_registry_length_limits(self):
        e = dict(self.ENTRY)
        self.assertEqual(catalog_build.check_entry(dict(e, summary="x" * 350, tags=sorted(catalog_build.TAG_VOCAB)[:8]), "x/test-synth.json"), [])
        self.assertTrue(any("summary" in m for m in catalog_build.check_entry(dict(e, summary="x" * 351), "x/test-synth.json")))
        self.assertTrue(any("tags" in m for m in catalog_build.check_entry(dict(e, tags=["t%d" % i for i in range(9)]), "x/test-synth.json")))

    def test_registry_rules(self):
        self.assertEqual(catalog_build.check_entry(self.ENTRY, "x/test-synth.json"), [])
        self.assertTrue(catalog_build.check_entry({**self.ENTRY, "license": "Proprietary"}))
        self.assertTrue(catalog_build.check_entry(self.ENTRY, "x/other.json"))
        self.assertTrue(catalog_build.check_entry({**self.ENTRY, "repo": "nope"}))
        self.assertEqual(catalog_build.check_entry({**self.ENTRY, "tier": "experimental", "featured": True}, "x/test-synth.json"), [])
        self.assertTrue(catalog_build.check_entry({**self.ENTRY, "tier": "verified"}))
        self.assertTrue(catalog_build.check_entry({**self.ENTRY, "featured": "yes"}))
        self.assertEqual(catalog_build.check_entry({**self.ENTRY, "devices": ["mpc-sample"]}, "x/test-synth.json"), [])
        for bad in ([], ["live3"], "mpc-sample", ["mpc-sample", "mpc-sample"]):
            self.assertTrue(catalog_build.check_entry({**self.ENTRY, "devices": bad}, "x/test-synth.json"), bad)

    def test_dependencies_come_from_the_manifest_else_the_registry_and_unmet_ones_hide_the_version(self):
        dep = self.build("2.0.0", extra=("--id", "other-plugin"))
        old = self.build("1.0.0")                                                    # no depends in its manifest: the registry's apply
        new = self.build("1.1.0", extra=("--depends", "other-plugin>=2.0.0", "--conflicts", "foo"))
        rel = lambda tag, aid, n: self.rel(tag, aid, name=n)
        synth = dict(self.ENTRY, asset_pattern="a-*-mpc-armv7.zip", depends=["other-plugin>=3.0.0"])
        other = dict(self.ENTRY, id="other-plugin", name="Other", asset_pattern="b-*-mpc-armv7.zip")
        gh = FakeGitHub({"acme/test-synth": [rel("v1.1.0", 2, "a-1.1.0-mpc-armv7.zip"), rel("v1.0.0", 1, "a-1.0.0-mpc-armv7.zip"),
                                              rel("v2.0.0", 3, "b-2.0.0-mpc-armv7.zip")]}, {1: old, 2: new, 3: dep})
        cat, problems = catalog_build.build([synth, other], gh, os.path.join(self.tmp, "cache"), set())
        p = next(x for x in cat["plugins"] if x["id"] == "test-synth")
        self.assertEqual([v["version"] for v in p["versions"]], ["1.1.0"])
        v = json.loads(json.dumps(p["versions"][0]))
        self.assertEqual(v["depends"], [{"id": "other-plugin", "rules": [[">=", "2.0.0"]], "pick": {"armv7": "2.0.0"}}])
        self.assertEqual(v["conflicts"], ["foo"])
        self.assertEqual([(x["tag"], x["superseded"]) for x in problems], [("v1.0.0", True)])
        self.assertIn("hidden: needs other-plugin>=3.0.0, which the catalog doesn't list (listed: 2.0.0)", problems[0]["error"])
        row = [l.split("\t") for l in catalog_site.tsv(cat, []).splitlines()[1:] if l.split("\t")[1] == "test-synth"][0]
        self.assertEqual(row[21:23], ["other-plugin:>=2.0.0:2.0.0:-", "foo"])

    def test_apply_dependencies_drops_a_generation_cascades_and_keeps_stable_to_stable(self):
        v = lambda ver, arches=("armv7",), ch="stable", dep=None: {"version": ver, "channel": ch, "yanked": False, "url": "u32", "sha256": "s32", "size": 1,
                                                                  "assets": {a: {"url": "u-" + a, "sha256": "s-" + a, "size": 2} for a in arches},
                                                                  "depends": [dict(zip(("id", "rules"), deps.resolve(dep, ver)))] if dep else []}
        P = lambda i, *vs: {"id": i, "name": i, "distribution": "release", "versions": list(vs)}
        plugins = [P("base", v("1.0.0"), v("1.1.0", ch="beta")),
                   P("tap", v("1.0.0", ("armv7", "aarch64"), dep="base=same"), v("1.1.0", dep="base=same"), v("1.1.1", ch="beta", dep="base>=1.1.0")),
                   P("tap-tap", v("1.0.0", dep="tap>=1.1.0"))]
        problems = []
        self.assertTrue(catalog_build.apply_dependencies(plugins, problems))
        tap = plugins[1]["versions"]
        self.assertEqual([x["version"] for x in tap], ["1.0.0", "1.1.1"])        # 1.1.0 (stable) needs base 1.1.0, which is a beta: hidden
        self.assertEqual(set(tap[0]["assets"]), {"armv7"})                       # base has no Gen2 build: the tap loses its own
        self.assertFalse(tap[0]["gen2"])
        self.assertEqual(tap[1]["depends"][0]["pick"], {"armv7": "1.1.0"})        # a beta may take a beta
        self.assertEqual(plugins[2]["versions"], [])                             # needed tap 1.1.0 (stable): cascades
        self.assertEqual(sorted((x["id"], x["error"].split(":")[0]) for x in problems),
                         [("tap", "Gen2 build hidden"), ("tap", "hidden"), ("tap-tap", "hidden")])
        plugins = [P("base", v("1.0.0", ("aarch64",))), P("tap", v("1.0.0", ("armv7", "aarch64"), dep="base"))]
        catalog_build.apply_dependencies(plugins, [])
        t = plugins[1]["versions"][0]                                             # only Gen2 can be met: it becomes a Gen2-only version
        self.assertEqual((set(t["assets"]), t["gen2_only"], t["url"]), ({"aarch64"}, True, "u-aarch64"))

    def test_registry_and_manifest_dependency_checks(self):
        self.assertEqual(catalog_build.check_entry(dict(self.ENTRY, depends=["tr-mpc=same", "p>=2.0.0,<3.0.0"], conflicts=["x"])), [])
        for bad in ({"depends": "tr-mpc"}, {"depends": ["Bad"]}, {"depends": ["a", "a>=1.0.0"]}, {"conflicts": ["test-synth"]},
                    {"depends": ["a"], "conflicts": ["a"]}, {"depends": ["a>=same"]}):
            self.assertTrue(catalog_build.check_entry(dict(self.ENTRY, **bad)), bad)
        r = subprocess.run([sys.executable, os.path.join(HERE, "release.py"), "--so", "x", "--skin", "x", "--entry", "x", "--version", "1.0.0",
                            "--depends", "Bad"], capture_output=True, text=True)
        self.assertNotEqual(r.returncode, 0)
        z = self.build("1.0.0")
        bad = self.resum(z, "mpc-plugin.json", lambda d: d.replace(b'"requires": ""', b'"requires": "", "depends": ["x>=1"]'))
        self.assertTrue(any("bad dependency" in e for e in catalog_check.check(bad, catalog=True)[0]))

    def test_stray_json_beside_the_registry(self):
        os.makedirs(os.path.join(self.tmp, "plugins"))
        for n in ("added.json", "apps.json", "patches.json", "yanked.json", "plugins/test-synth.json", "test-synth.json", "README.md"):
            open(os.path.join(self.tmp, n), "w").write("{}")
        self.assertEqual([os.path.basename(f) for f, _ in catalog_build.stray_files(self.tmp)], ["test-synth.json"])


class ClosedSourceTest(Base):
    """catalog/closed/ (docs/CLOSED_SOURCE.md): free closed-source plugins, from an Akai SDK zip only, in their own feed."""
    OPEN = BuildTest.ENTRY
    CLOSED = {"id": "shut-synth", "name": "Shut Synth", "author": "B", "repo": "bee/shut-synth", "kind": "instrument",
              "license": "LicenseRef-Freeware", "source": "closed", "min_os": "3.10.1", "summary": "s", "style": "polysynth",
              "tags": ["analog", "pads"]}
    rel = BuildTest.rel

    def sdk_zip_of(self, name="Shut Synth", uid="ShSy", version="1.0.0", imports=(), extra=(), builds=("file32", "file64")):
        folder = "Bee - VST - " + name
        d = os.path.join(self.tmp, "sdk-%s-%s" % (uid, version), folder)
        os.makedirs(os.path.join(d, "VST")); os.makedirs(os.path.join(d, "Plugin Skins"))
        if "file32" in builds:
            fake_so(os.path.join(d, "VST", "p-arm32.so"), imports=imports)
        if "file64" in builds:
            fake_so(os.path.join(d, "VST", "p-arm64.so"), machine=183, elf_class=2)
        open(os.path.join(d, "Plugin Skins", "TUI.json"), "w").write("{}")
        open(os.path.join(d, "version.xml"), "w").write("<v/>")
        for n in extra:
            open(os.path.join(d, n), "w").write("#!/bin/sh\n")
        json.dump({"name": name, "manufacturer": "Bee", "version": version, "format": "vst2", "kind": "instrument", "uid": uid,
                   "numInputs": 0, "numOutputs": 2,
                   **{k: v for k, v in (("file32", "VST/p-arm32.so"), ("file64", "VST/p-arm64.so")) if k in builds}},
                  open(os.path.join(d, "plugin.json"), "w"))
        z = os.path.join(self.tmp, "%s-%s-mpc-sdk.zip" % (uid, version))
        with zipfile.ZipFile(z, "w") as zo:
            for root, _, files in os.walk(d):
                for n in files:
                    zo.write(os.path.join(root, n), os.path.relpath(os.path.join(root, n), os.path.dirname(d)))
        return z

    def sdk_rel(self, tag="v1.0.0", aid=20, **kw):
        return self.rel(tag, aid, name="x-mpc-sdk.zip", **kw)

    def one(self, zpath, rel=None, entry=None, yanked=(), cache="cache"):
        catalog_build.SDK_PENDING.clear()
        e = entry or self.CLOSED
        return catalog_build.build([e], FakeGitHub({e["repo"]: [rel or self.sdk_rel()]}, {20: zpath}), os.path.join(self.tmp, cache), set(yanked))

    def test_entry_rules(self):
        self.assertEqual(catalog_build.check_closed_entry(self.CLOSED), [])
        self.assertEqual(catalog_build.check_closed_entry(dict(self.CLOSED, license="LicenseRef-Bee-EULA")), [])
        bad = [{"kind": "addin"}, {"license": "MIT"}, {"source": "open"}, {"min_os": "3.9"}, {"asset_pattern": "*.zip"},
               {"source_available": True}, {"flags_reviewed": ["network"]}, {"depends": ["x"]}, {"collection": "c"},
               {"devices": ["mpc-sample"]}, {"distribution": "build-yourself"}]
        for change in bad:
            self.assertTrue(catalog_build.check_closed_entry(dict(self.CLOSED, **change)), change)
        for missing in ("min_os", "source"):
            self.assertTrue(catalog_build.check_closed_entry({k: v for k, v in self.CLOSED.items() if k != missing}), missing)
        # asset_pattern names the entry's SDK zip (several closed plugins in one release repo), never a per-build zip
        self.assertEqual(catalog_build.check_closed_entry(dict(self.CLOSED, asset_pattern="shut-*-mpc-sdk.zip")), [])
        for pat in ("*-mpc-armv7.zip", "shut-*.zip", "x/*-mpc-sdk.zip", ["*-mpc-sdk.zip"]):
            self.assertTrue(catalog_build.check_closed_entry(dict(self.CLOSED, asset_pattern=pat)), pat)
        # an entry of catalog/plugins can't be, or become, a closed one
        self.assertTrue(catalog_build.check_entry(dict(self.OPEN, source="closed")))
        self.assertTrue(catalog_build.check_entry(self.CLOSED))

    def write(self, entries, closed):
        for d, es in (("plugins", entries), ("closed", closed)):
            os.makedirs(os.path.join(self.tmp, "catalog", d), exist_ok=True)
            for e in es:
                json.dump(e, open(os.path.join(self.tmp, "catalog", d, e["id"] + ".json"), "w"))
        return os.path.join(self.tmp, "catalog")

    def main(self, cat, *args, releases=None, zips=None):
        """catalog_build.main() with a fake GitHub; -> its exit code."""
        import contextlib
        import io
        from unittest import mock
        argv = ["catalog_build.py", "--registry", os.path.join(cat, "plugins"), "--out", os.path.join(self.tmp, "dist-main"),
                "--cache", os.path.join(self.tmp, "cache-main"), "--yanked", os.path.join(cat, "yanked.json"),
                "--added", os.path.join(cat, "added.json"), "--confirmed", os.path.join(cat, "confirmed.json")] + list(args)
        with mock.patch.object(sys, "argv", argv), mock.patch.object(catalog_build, "GitHub", lambda *a: FakeGitHub(releases or {}, zips or {})), \
                contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
            try:
                catalog_build.main()
            except SystemExit as ex:
                return ex.code

    def out(self, name):
        return json.load(open(os.path.join(self.tmp, "dist-main", name)))

    def test_builds_into_catalog_closed_json_and_never_into_catalog_json(self):
        cat = self.write([self.OPEN], [self.CLOSED])
        releases = {"acme/test-synth": [self.rel("v1.0.0", 1)], "bee/shut-synth": [self.sdk_rel()]}
        zips = {1: self.build("1.0.0"), 20: self.sdk_zip_of(imports=("memcpy", "socket", "system"))}
        catalog_build.SDK_PENDING.clear()
        self.assertEqual(self.main(cat, releases=releases, zips=zips), 0)
        opened, closed = self.out("catalog.json"), self.out("catalog-closed.json")
        self.assertEqual([p["id"] for p in opened["plugins"]], ["test-synth"])
        for trace in ("shut-synth", "Shut Synth", "LicenseRef", '"source": "closed"'):
            self.assertNotIn(trace, json.dumps(opened))
        self.assertEqual(sorted(closed), ["attribution", "bar", "generated", "plugins", "schema"])   # the shape of catalog.json
        p, = closed["plugins"]
        self.assertEqual((p["id"], p["source"], p["min_os"], p["latest"]), ("shut-synth", "closed", "3.10.1", "1.0.0"), self.out("problems.json"))
        v, = p["versions"]
        self.assertEqual(v["flags"], ["network", "runs programs"])
        self.assertEqual((v["manifest"]["source"], v["vst2"]["folder"]), ("closed", "Bee - VST - Shut Synth"))
        self.assertTrue(v["assets"]["armv7"]["url"].endswith("/sdk-converted/shut-synth-1.0.0-20-mpc-armv7.zip"))
        self.assertEqual(len(v["sha256"]), 64)
        # the zip clients install is ours: our install.sh, and it says it is closed
        conv, = [x for x in catalog_build.SDK_PENDING if x.endswith("armv7.zip")]
        with zipfile.ZipFile(conv) as z:
            top = z.namelist()[0].split("/")[0]
            self.assertIn(top + "/install.sh", z.namelist())
            self.assertEqual(json.loads(z.read(top + "/portable/Bee - VST - Shut Synth/mpc-plugin.json"))["source"], "closed")
        self.assertEqual(self.out("flags.json"), [])   # shown on the card, not reviewed: no review issue
        self.assertNotIn("source", opened["plugins"][0]["versions"][0]["manifest"])
        self.assertEqual(self.main(cat, "--check-registry"), 0)

    def test_either_cpu_build_is_enough(self):
        cat, problems = self.one(self.sdk_zip_of(builds=("file64",)), cache="c64")
        v, = cat["plugins"][0]["versions"] or [None]
        self.assertIsNotNone(v, problems)
        self.assertEqual((sorted(v["assets"]), v["gen2"], v["gen2_only"], v["manifest"]["arch"]), (["aarch64", "sdk"], True, True, "aarch64"))
        self.assertTrue(v["url"].endswith("-mpc-aarch64.zip"), v["url"])
        self.assertEqual(v["vst2"]["folder"], "Bee - VST - Shut Synth")
        cat, problems = self.one(self.sdk_zip_of(version="1.0.1", builds=("file32",)), cache="c32")
        v, = cat["plugins"][0]["versions"] or [None]
        self.assertIsNotNone(v, problems)
        self.assertEqual((sorted(v["assets"]), v.get("gen2_only", False)), (["armv7", "sdk"], False))
        cat, problems = self.one(self.sdk_zip_of(version="1.0.2", builds=()), cache="c0")
        self.assertEqual(cat["plugins"][0]["versions"], [])
        self.assertIn("names no file32 or file64", problems[0]["error"])

    def test_the_feed_is_written_when_there_is_no_closed_entry(self):
        cat = self.write([self.OPEN], [])
        self.assertEqual(self.main(cat, releases={"acme/test-synth": [self.rel("v1.0.0", 1)]}, zips={1: self.build("1.0.0")}), 0)
        self.assertEqual(self.out("catalog-closed.json")["plugins"], [])

    def test_releases_that_are_refused(self):
        good = self.sdk_zip_of()
        per_build = self.rel("v1.0.0", 20, name="x-mpc-armv7.zip")          # their own installer is in it
        both = self.sdk_rel()
        both["assets"] += per_build["assets"]
        script = self.sdk_rel()
        script["assets"].append({"id": 21, "name": "install.sh", "browser_download_url": "https://x/install.sh"})
        for i, rel in enumerate((per_build, both, script, self.rel("v1.0.0", 20, name="notes.txt"))):
            cat, problems = self.one(good, rel, cache="c%d" % i)
            self.assertEqual(cat["plugins"][0]["versions"], [], rel["assets"])
            self.assertTrue(problems and "closed-source release" in problems[0]["error"], problems)
        cat, problems = self.one(self.sdk_zip_of(version="2.0.0", extra=("install.sh",)), cache="c9")
        self.assertEqual(cat["plugins"][0]["versions"], [])
        self.assertIn("must not hold its own installer", problems[0]["error"])

    def test_yanking_and_checksums_work_as_for_any_entry(self):
        cat, problems = self.one(self.sdk_zip_of(), yanked=["shut-synth@1.0.0"])
        p = cat["plugins"][0]
        self.assertEqual((p["versions"][0]["yanked"], p["latest"], p["versions"][0]["flags"]), (True, None, []), problems)

    def test_a_closed_plugin_cannot_take_an_open_plugins_folder_or_uid(self):
        cat = self.write([self.OPEN], [self.CLOSED])
        zips = {1: self.build("1.0.0")}
        for n, kw in enumerate(({"uid": "0x1a2b3c4d"}, {"uid": "0x01020304", "name": "Test Synth"})):
            z = self.sdk_zip_of(version="1.0.%d" % n, **kw)
            if "name" in kw:   # the same folder as the open plugin's, not only the same plugin name
                z = self.rename_maker(z, "Bee", "Acme")
            rel = self.sdk_rel("v1.0.%d" % n, 30 + n)
            self.assertEqual(self.main(cat, releases={"acme/test-synth": [self.rel("v1.0.0", 1)], "bee/shut-synth": [rel]},
                                       zips=dict(zips, **{}) | {30 + n: z}), 0)
            self.assertEqual(self.out("catalog-closed.json")["plugins"][0]["versions"], [], kw)
            self.assertTrue(any(p["id"] == "shut-synth" and "test-synth uses" in p["error"] for p in self.out("problems.json")))
            self.assertEqual(len(self.out("catalog.json")["plugins"][0]["versions"]), 1)

    def rename_maker(self, z, old, new):
        out = z + ".renamed-mpc-sdk.zip"
        with zipfile.ZipFile(z) as zin, zipfile.ZipFile(out, "w") as zout:
            for i in zin.infolist():
                data = zin.read(i)
                if i.filename.endswith("plugin.json"):
                    data = json.dumps(dict(json.loads(data), manufacturer=new)).encode()
                zout.writestr(i.filename.replace(old + " - VST", new + " - VST"), data)
        return out

    def test_the_site_shows_closed_plugins_but_no_installer_file_lists_them(self):
        import contextlib
        import io
        from unittest import mock
        import catalog_site
        cat = self.write([self.OPEN], [self.CLOSED])
        catalog_build.SDK_PENDING.clear()
        self.assertEqual(self.main(cat, releases={"acme/test-synth": [self.rel("v1.0.0", 1)], "bee/shut-synth": [self.sdk_rel()]},
                                   zips={1: self.build("1.0.0"), 20: self.sdk_zip_of()}), 0)
        dist = os.path.join(self.tmp, "dist-main")
        site = os.path.join(self.tmp, "site")
        argv = ["catalog_site.py", "--catalog", os.path.join(dist, "catalog.json"), "--out", site]
        with mock.patch.object(sys, "argv", argv), contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
            catalog_site.main()
        read = lambda *n: open(os.path.join(site, *n), encoding="utf-8").read()
        for name in ("catalog.json", "catalog.tsv", "feed.xml"):
            self.assertNotIn("shut-synth", read(name), name)
        self.assertIn("test-synth", read("catalog.tsv"))
        self.assertIn('"id":"shut-synth"', read("index.html"))
        self.assertIn("Closed source. ", read("p", "shut-synth.html"))
        self.assertIn("shut-synth", read("catalog-closed.json"))
        mirrored = os.path.join(self.tmp, "mirror")
        import catalog_mirror
        catalog_mirror.mirror(site, mirrored, "https://example.invalid/")
        self.assertTrue(os.path.isfile(os.path.join(mirrored, "catalog-closed.json")))

    def test_an_id_or_repo_of_an_open_entry_is_refused(self):
        cat = self.write([self.OPEN], [dict(self.CLOSED, id="test-synth")])
        self.assertEqual(self.main(cat, "--check-registry"), 1)
        shutil.rmtree(cat)
        cat = self.write([self.OPEN], [dict(self.CLOSED, repo="Acme/Test-Synth")])
        self.assertEqual(self.main(cat, "--check-registry"), 1)

    def test_pr_check_builds_a_new_closed_entry(self):
        cat = self.write([self.OPEN], [self.CLOSED])
        args = ("--require-portable", "shut-synth")
        self.assertEqual(self.main(cat, *args, releases={"bee/shut-synth": [self.sdk_rel()]}, zips={20: self.sdk_zip_of()}), 0)
        shutil.rmtree(os.path.join(self.tmp, "cache-main"))
        self.assertEqual(self.main(cat, *args, releases={"bee/shut-synth": [self.rel("v1.0.0", 20)]}, zips={20: self.sdk_zip_of(version="1.0.1")}), 1)


    # Two closed plugins from one release repo (Vintage Vocoder FX and Sender): each entry's asset_pattern picks its own SDK zip.
    PAIR = [dict(CLOSED, id="shut-fx", name="Shut FX", kind="effect", style="delay", repo="bee/shut", asset_pattern="shut-fx-*-mpc-sdk.zip"),
            dict(CLOSED, id="shut-send", name="Shut Send", kind="effect", style="delay", repo="bee/shut", asset_pattern="shut-send-*-mpc-sdk.zip")]

    def pair_rel(self, tag, *assets, at="2026-09-29T00:00:00Z"):
        return {"tag_name": tag, "prerelease": False, "draft": False, "published_at": at, "body": "notes",
                "assets": [{"id": aid, "name": n, "browser_download_url": "https://x/" + n, "download_count": 3} for n, aid in assets]}

    def pair_zips(self, version="1.0.0"):
        return self.sdk_zip_of(name="Shut FX", uid="ShFx", version=version), self.sdk_zip_of(name="Shut Send", uid="ShSn", version=version)

    def test_a_shared_repo_needs_a_pattern_on_every_closed_entry(self):
        fx, send = self.PAIR
        cat = self.write([], [fx, send])
        self.assertEqual(self.main(cat, "--check-registry"), 0)
        for pair in ([fx, {k: v for k, v in send.items() if k != "asset_pattern"}],      # the one without would take both zips
                     [fx, dict(send, asset_pattern=fx["asset_pattern"])]):              # the same pattern twice
            shutil.rmtree(cat)
            cat = self.write([], pair)
            self.assertEqual(self.main(cat, "--check-registry"), 1, pair)
        closed, problems = catalog_build.load_closed(os.path.join(cat, "closed"), [])
        self.assertEqual(([e["id"] for e in closed], len(problems)), (["shut-fx"], 1))
        # a single closed entry needs no pattern, as before, and still can't share a repo with an open one
        shutil.rmtree(cat)
        cat = self.write([dict(self.OPEN, repo="bee/shut", asset_pattern="o-*-mpc-armv7.zip")], [fx])
        self.assertEqual(self.main(cat, "--check-registry"), 1)

    def test_two_closed_plugins_from_one_release(self):
        zfx, zsend = self.pair_zips()
        rel = self.pair_rel("v1.0.0", ("shut-fx-1.0.0-mpc-sdk.zip", 40), ("shut-send-1.0.0-mpc-sdk.zip", 41))
        cat = self.write([self.OPEN], self.PAIR)
        catalog_build.SDK_PENDING.clear()
        self.assertEqual(self.main(cat, releases={"acme/test-synth": [self.rel("v1.0.0", 1)], "bee/shut": [rel]},
                                   zips={1: self.build("1.0.0"), 40: zfx, 41: zsend}), 0)
        self.assertEqual([p for p in self.out("problems.json") if p["id"].startswith("shut")], [])
        got = {p["id"]: p["versions"][0] for p in self.out("catalog-closed.json")["plugins"]}
        self.assertEqual(sorted(got), ["shut-fx", "shut-send"])
        self.assertEqual(got["shut-fx"]["vst2"]["folder"], "Bee - VST - Shut FX")
        self.assertEqual(got["shut-send"]["vst2"]["folder"], "Bee - VST - Shut Send")
        self.assertTrue(got["shut-fx"]["assets"]["armv7"]["url"].endswith("/sdk-converted/shut-fx-1.0.0-40-mpc-armv7.zip"))
        self.assertTrue(got["shut-send"]["assets"]["armv7"]["url"].endswith("/sdk-converted/shut-send-1.0.0-41-mpc-armv7.zip"))
        # each version lists its own SDK zip, not the other plugin's
        self.assertEqual((got["shut-fx"]["assets"]["sdk"]["url"], got["shut-send"]["assets"]["sdk"]["url"]),
                         ("https://x/shut-fx-1.0.0-mpc-sdk.zip", "https://x/shut-send-1.0.0-mpc-sdk.zip"))
        self.assertEqual(self.out("catalog.json")["plugins"][0]["id"], "test-synth")

    def test_two_closed_plugins_with_releases_of_their_own(self):
        zfx, zsend = self.pair_zips()
        zfx2 = self.sdk_zip_of(name="Shut FX", uid="ShFx", version="1.1.0")
        releases = {"bee/shut": [self.pair_rel("fx-v1.0.0", ("shut-fx-1.0.0-mpc-sdk.zip", 40), at="2026-09-01T00:00:00Z"),
                                 self.pair_rel("send-v1.0.0", ("shut-send-1.0.0-mpc-sdk.zip", 41), at="2026-09-02T00:00:00Z"),
                                 self.pair_rel("fx-v1.1.0", ("shut-fx-1.1.0-mpc-sdk.zip", 42), at="2026-09-03T00:00:00Z")]}
        catalog_build.SDK_PENDING.clear()
        cat, problems = catalog_build.build(self.PAIR, FakeGitHub(releases, {40: zfx, 41: zsend, 42: zfx2}), os.path.join(self.tmp, "own"), set())
        self.assertEqual(problems, [])   # the other plugin's releases are skipped, not failed
        got = {p["id"]: [v["version"] for v in p["versions"]] for p in cat["plugins"]}
        self.assertEqual(got, {"shut-fx": ["1.1.0", "1.0.0"], "shut-send": ["1.0.0"]})

    def test_a_shared_closed_release_is_refused_when_patterns_overlap_or_miss(self):
        zfx, zsend = self.pair_zips()
        fx, send = self.PAIR
        both = dict(send, asset_pattern="shut-*-mpc-sdk.zip")   # matches the FX zip too
        rel = self.pair_rel("v1.0.0", ("shut-fx-1.0.0-mpc-sdk.zip", 40), ("shut-send-1.0.0-mpc-sdk.zip", 41))
        catalog_build.SDK_PENDING.clear()
        cat, problems = catalog_build.build([fx, both], FakeGitHub({"bee/shut": [rel]}, {40: zfx, 41: zsend}), os.path.join(self.tmp, "ov"), set())
        self.assertEqual([p["versions"] for p in cat["plugins"]], [[], []])
        self.assertTrue(any("matches the asset_pattern of shut-send" in p["error"] for p in problems), problems)
        self.assertTrue(any(p["id"] == "shut-send" and "found 2" in p["error"] for p in problems), problems)
        # a pattern that matches nothing lists nothing, and the PR check says so
        cat = self.write([], [fx])
        self.assertEqual(self.main(cat, "--require-portable", "shut-fx", releases={"bee/shut": [self.pair_rel("v1.0.0", ("other-1.0.0-mpc-sdk.zip", 40))]},
                                   zips={40: zfx}), 1)
        # a per-build zip or an installer next to the SDK zips still refuses the release for every plugin in the repo
        bad = self.pair_rel("v1.0.0", ("shut-fx-1.0.0-mpc-sdk.zip", 40), ("shut-send-1.0.0-mpc-sdk.zip", 41), ("install.sh", 43))
        cat, problems = catalog_build.build(self.PAIR, FakeGitHub({"bee/shut": [bad]}, {40: zfx, 41: zsend}), os.path.join(self.tmp, "bad"), set())
        self.assertEqual(sorted(p["id"] for p in problems if "own installer" in p["error"]), ["shut-fx", "shut-send"])

    def test_pr_check_of_one_closed_plugin_in_a_shared_repo(self):
        zfx, zsend = self.pair_zips()
        releases = {"bee/shut": [self.pair_rel("send-v1.0.0", ("shut-send-1.0.0-mpc-sdk.zip", 41), at="2026-09-02T00:00:00Z"),
                                 self.pair_rel("fx-v1.0.0", ("shut-fx-1.0.0-mpc-sdk.zip", 40), at="2026-09-01T00:00:00Z")]}
        cat = self.write([], self.PAIR)
        # only shut-fx is under review: the newest release is the Sender's, which is not a failure of the FX
        self.assertEqual(self.main(cat, "--require-portable", "shut-fx", releases=releases, zips={40: zfx, 41: zsend}), 0)


class DevicesTest(Base):
    """Devices addins (docs/ADDINS.md, "Controller scripts with a program"): tools/release_devices.py, the checker's rules, catalog/devices/ and
    catalog-devices.json. The installer itself: tools/test_devices.sh."""
    OPEN = BuildTest.ENTRY
    ENTRY = {"id": "pad-one", "name": "Pad One", "author": "C", "repo": "cee/pad-one", "kind": "addin", "layout": "devices", "license": "MIT",
             "min_os": "3.11", "folder": "Pad-One", "scripts": ["padOne"], "summary": "s", "style": "control", "tags": ["remote", "network"],
             "flags_reviewed": ["network", "runs programs"]}
    rel, main, out = BuildTest.rel, ClosedSourceTest.main, ClosedSourceTest.out
    rezip = AddinTest.rezip
    FLAGS = {"Pad-One/padhelper": {"network": ["socket"], "runs programs": ["fork"]}}
    INI = b"[info]\ndevice=Pad One\nscript=padOne.lua\nscriptVersion=1.0\n"

    def pack(self, version="1.0.0", files=None, folder="Pad-One", ok=True, arm64=False, **opts):
        """tools/release_devices.py on a small addin; files: {name: bytes, or None to leave it out}. -> the zip, or its error text."""
        d = os.path.join(self.tmp, "src", folder)
        shutil.rmtree(d, ignore_errors=True)
        os.makedirs(d)
        if arm64:
            fake_so64(os.path.join(d, "padhelper"), imports=("fork", "socket"))
        else:
            fake_so(os.path.join(d, "padhelper"), glibc=b"GLIBC_2.34", imports=("fork", "socket"))
        for n, data in {"padOne.lua": b"-- a script\n", "padOne.ini": self.INI, "LICENSE": b"MIT\n", **(files or {})}.items():
            if data is not None:
                open(os.path.join(d, n), "wb").write(data)
        o = {"id": "pad-one", "name": "Pad One", "repo": "cee/pad-one", "license": "MIT", **opts}
        r = subprocess.run([sys.executable, os.path.join(HERE, "release_devices.py"), "--dir", d, "--version", version, "-o", os.path.join(self.tmp, "dist")]
                           + [x for k, v in o.items() for x in ("--" + k.replace("_", "-"), v)], capture_output=True, text=True)
        self.assertEqual(r.returncode == 0, ok, r.stderr)
        return os.path.join(self.tmp, "dist", "%s-%s-mpc-%s.zip" % (folder, version, "aarch64" if arm64 else "armv7")) if ok else r.stderr

    def check(self, z):
        return catalog_check.check(z, catalog=True, expect_id="pad-one", expect_repo="cee/pad-one")

    def test_a_package(self):
        z = self.pack(about="A pad.")
        errors, warnings, rec = self.check(z)
        self.assertEqual(errors, [])
        self.assertEqual(rec["flags"], self.FLAGS)
        self.assertTrue(all("flagged for manual review" in w for w in warnings), warnings)
        self.assertTrue(rec["defer"])
        m = rec["manifest"]
        self.assertEqual({k: m[k] for k in ("kind", "layout", "folder", "scripts", "native", "files", "arch", "max_glibc", "min_os")},
                         {"kind": "addin", "layout": "devices", "folder": "Pad-One", "scripts": ["padOne"], "native": ["padhelper"],
                          "files": ["LICENSE", "padOne.ini", "padOne.lua", "padhelper"], "arch": "armv7", "max_glibc": "2.34", "min_os": "3.11"})
        for k in ("so", "conf", "uid", "skin"):
            self.assertNotIn(k, m)
        with zipfile.ZipFile(z) as zf:
            self.assertEqual({n.split("/")[0] for n in zf.namelist()}, {"Pad-One-1.0.0"})
            for f in catalog_check.DEVICES_SCRIPTS:
                self.assertEqual(zf.read("Pad-One-1.0.0/" + f), open(os.path.join(HERE, "release", "devices", f), "rb").read())
            self.assertEqual(zf.getinfo("Pad-One-1.0.0/Pad-One/padhelper").external_attr >> 16 & 0o777, 0o755)
            self.assertIn(b"runs as root, as MPC does: `padhelper`", zf.read("Pad-One-1.0.0/INSTALL.md"))
        before = open(z, "rb").read()
        self.pack(about="A pad.")
        self.assertEqual(open(z, "rb").read(), before)   # the same files give the same zip

    def test_a_script_program_is_flagged(self):
        z = self.pack(files={"start": b"#!/bin/sh\nreboot\n"})
        errors, warnings, rec = self.check(z)
        self.assertEqual((errors, rec["flags"]["Pad-One/start"]), ([], {"runs programs": ["#! script"]}))
        self.assertTrue(any("Pad-One/start" in w for w in warnings), warnings)
        loader = os.path.join(self.tmp, "loader")
        fake_so(loader, imports=("dlopen", "dlsym"))   # what it loads runs as root, so loading code is enough here
        errors, _, rec = self.check(self.pack(files={"loader": open(loader, "rb").read()}))
        self.assertEqual((errors, list(rec["flags"]["Pad-One/loader"])), ([], ["loads code at runtime"]))

    def test_an_aarch64_package(self):
        errors, _, rec = self.check(self.pack(arm64=True))
        self.assertEqual((errors, rec["manifest"]["arch"], rec["flags"]), ([], "aarch64", self.FLAGS))

    def test_the_packager_refuses(self):
        x86, static = os.path.join(self.tmp, "x86"), os.path.join(self.tmp, "static")
        fake_so(x86, machine=62, imports=("fork",))
        fake_so(static)
        read = lambda p: open(p, "rb").read()
        for files, expect in (({"padhelper": None}, "package_controller.py"), ({"padOne.ini": None}, "each .lua needs one .ini"),
                              ({"two.lua": b"x"}, "each .lua needs one .ini"), ({"padOne.ini": self.INI + b"checksum=1\n"}, "remove the checksum"),
                              ({"padOne.ini": self.INI.replace(b"padOne.lua", b"other.lua")}, "not in the folder"),
                              ({"padOne.lua": b"\x1bLua\0"}, "Lua source"), ({"old": read(x86)}, "old is not a 32-bit ARM file"),
                              ({"old": read(static)}, "old is statically linked"), ({"a b.txt": b"x"}, "bad file name"),
                              ({"install.sh": b"x"}, "bad file name"), ({"x.new": b"x"}, "bad file name"), ({"x.": b"x"}, "bad file name"), ({"pad.lua.edited-1.0.0": b"x"}, "bad file name"),
                              ({"Uninstall.sh": b"x"}, "bad file name"), ({"core.luac": b"\x1bLuaS"}, "compiled Lua"),
                              ({"extra.INI": b"x"}, "extension in lower case"), ({"padOne.ini": self.INI + b"script=padOne.lua\n"}, "cannot be read as an .ini")):
            files = dict(files)
            if files.get("padhelper", 1) is None:
                files["padhelper"] = b"#!/bin/sh\n"
            self.assertIn(expect, self.pack(files=files, ok=False), files)
        self.assertIn("folder", self.pack(folder="Pad One", ok=False))   # letters, digits, - _ +
        self.assertIn("cannot read name", self.pack(name='Pad "One"', ok=False))
        self.assertIn("X.Y.Z", self.pack(version="1.0", ok=False))

    def test_tampering_is_caught(self):
        z = self.pack()
        man = lambda **kw: (lambda d: d.__setitem__("mpc-plugin.json", (json.dumps({**json.loads(d["mpc-plugin.json"]), **kw}, indent=2) + "\n").encode()))
        for what, fn, expect in (
                ("a program native leaves out", man(native=["LICENSE"]), "native must list every ELF file"),
                ("a script not listed", man(scripts=["other"]), "scripts must be the names"),
                ("a file not listed", man(files=["padOne.lua"]), "files does not list"),
                ("another folder", man(folder="Other"), "unexpected file"),
                ("a folder that leaves Devices", man(folder="../x"), "folder"),
                ("an older MPC OS", man(min_os="3.10.1"), "min_os must be 3.11"),
                ("a lower glibc", man(max_glibc="2.30"), "max_glibc is '2.30'"),
                ("a preloaded library", man(so="padhelper"), "so does not apply"),
                ("another addin it needs", man(depends=["x"]), "depends does not apply"),
                ("a plugin's kind", man(kind="effect"), "kind must be addin"),
                ("a manifest on one line", lambda d: d.__setitem__("mpc-plugin.json", json.dumps(json.loads(d["mpc-plugin.json"])).encode()), "the installer cannot read"),
                ("a second id further down", lambda d: d.__setitem__("mpc-plugin.json", d["mpc-plugin.json"].replace(b'  "id"', b'  "id": "x",\n  "id"')), "the installer cannot read id"),
                ("Windows line endings", lambda d: d.__setitem__("mpc-plugin.json", d["mpc-plugin.json"].replace(b"\n", b"\r\n")), "mpc-plugin.json"),
                ("a file beside the folder", lambda d: d.__setitem__("payload.sh", b"x"), "unexpected file payload.sh"),
                ("a sub-folder", lambda d: d.__setitem__("Pad-One/x/y.lua", b"x"), "bad file name"),
                ("an empty sub-folder", lambda d: d.__setitem__("Pad-One/sub/", b""), "no sub-folders"),
                ("names that differ in case", lambda d: d.__setitem__("Pad-One/license", b"x"), "only in upper and lower case"),
                ("no installer library", lambda d: d.pop("devices-lib.sh"), "missing devices-lib.sh")):
            errors = self.check(self.rezip(z, fn))[0]
            self.assertTrue(any(expect in e for e in errors), "%s: %s" % (what, errors))
        errors, warnings, _ = self.check(self.rezip(z, lambda d: d.__setitem__("install.sh", d["install.sh"] + b"# changed\n")))
        self.assertEqual(errors, [])
        self.assertTrue(any("install.sh differs" in w for w in warnings), warnings)

    def test_entry_rules(self):
        check = catalog_build.check_devices_entry
        self.assertEqual(check(self.ENTRY), [])
        self.assertEqual(check(dict(self.ENTRY, builds=["armv7", "aarch64"], asset_pattern="Pad-One-*-mpc-armv7.zip")), [])
        for change in ({"kind": "effect"}, {"layout": "addin"}, {"min_os": "3.10.1"}, {"min_os": "3.9"}, {"folder": "Pad One"}, {"folder": "../x"}, {"folder": "Pad-One\n"}, {"folder": 1},
                       {"scripts": []}, {"scripts": ["a/b"]}, {"scripts": "padOne"}, {"scripts": ["a", "A"]}, {"builds": ["aarch64"]}, {"builds": "armv7"},
                       {"license": "LicenseRef-Freeware"}, {"source": "closed"}, {"depends": ["x"]}, {"conflicts": ["x"]}, {"collection": "c"},
                       {"devices": ["mpc-sample"]}, {"distribution": "build-yourself"},
                       {"asset_pattern": "*-mpc-aarch64.zip"}, {"asset_pattern": "Pad-One-*.zip"}):
            self.assertTrue(check(dict(self.ENTRY, **change)), change)
        for missing in ("layout", "min_os", "folder", "scripts"):
            self.assertTrue(check({k: v for k, v in self.ENTRY.items() if k != missing}), missing)
        self.assertTrue(catalog_build.check_entry(self.ENTRY))   # not in catalog/plugins

    CONTROLLERS = {"schema": 1, "controllers": [{"id": "nano", "install": {"folder": "Nano", "script": "nanoKontrol"}}]}

    def write(self, entries, devices, closed=()):
        cat = os.path.join(self.tmp, "catalog")
        shutil.rmtree(cat, ignore_errors=True)
        for d, es in (("plugins", entries), ("devices", devices), ("closed", closed)):
            os.makedirs(os.path.join(cat, d))
            for e in es:
                json.dump(e, open(os.path.join(cat, d, e["id"] + ".json"), "w"))
        json.dump(self.CONTROLLERS, open(os.path.join(cat, "controllers.json"), "w"))
        return cat

    def test_what_another_entry_uses_is_refused(self):
        two = dict(self.ENTRY, id="pad-two", name="Pad Two", repo="cee/pad-two", folder="Pad-Two", scripts=["padTwo"])
        load = lambda: catalog_build.load_devices(os.path.join(self.tmp, "catalog", "devices"), [self.OPEN], os.path.join(self.tmp, "catalog", "controllers.json"))
        self.write([self.OPEN], [self.ENTRY, two])
        self.assertEqual((len(load()[0]), load()[1]), (2, []))
        for change, expect in (({"scripts": ["padTwo", "padone"]}, "script 'padone' is also in pad-one"), ({"folder": "PAD-ONE"}, "is also the one of pad-one"),
                               ({"scripts": ["NanoKontrol"]}, "nano in controllers.json"), ({"folder": "nano"}, "nano in controllers.json"),
                               ({"repo": "Acme/Test-Synth"}, "repo already listed"), ({"id": "test-synth"}, "id is already used"), ({"id": "nano"}, "id is already used")):
            cat = self.write([self.OPEN], [self.ENTRY, dict(two, **change)])
            self.assertEqual(self.main(cat, "--check-registry"), 1, change)
            self.assertTrue(any(expect in m for _, m in load()[1]), (change, load()[1]))
        # and a controller script added later that takes a listed addin's name
        cat = self.write([self.OPEN], [self.ENTRY])
        self.assertEqual(self.main(cat, "--check-registry"), 0)
        c = {"schema": 1, "controllers": [{"id": "new", "install": {"folder": "New", "script": "padOne"}}]}
        json.dump(c, open(os.path.join(cat, "controllers.json"), "w"))
        self.assertEqual(self.main(cat, "--check-registry"), 1)

    def both(self, *args, entry=None, zips=None, assets=(("Pad-One-1.0.0-mpc-armv7.zip", 50),), write=True):
        """catalog_build.main() over the open plugin and one devices addin."""
        cat = self.write([self.OPEN], [entry or self.ENTRY]) if write else os.path.join(self.tmp, "catalog")
        rel = {"tag_name": "v1.0.0", "prerelease": False, "draft": False, "published_at": "2026-12-26T00:00:00Z", "body": "notes",
               "assets": [{"id": i, "name": n, "browser_download_url": "https://x/" + n, "download_count": 1} for n, i in assets]}
        shutil.rmtree(os.path.join(self.tmp, "cache-main"), ignore_errors=True)
        return self.main(cat, *args, releases={"acme/test-synth": [self.rel("v1.0.0", 1)], "cee/pad-one": [rel]},
                         zips={1: self.build("1.0.0"), **(zips or {})})

    def feed(self):
        return self.out("catalog-devices.json")["plugins"][0]

    def test_builds_into_catalog_devices_json_and_never_into_catalog_json(self):
        self.assertEqual(self.both(zips={50: self.pack()}), 0)
        opened, devices = self.out("catalog.json"), self.out("catalog-devices.json")
        self.assertEqual([p["id"] for p in opened["plugins"]], ["test-synth"])
        for trace in ("pad-one", "padOne", "devices-lib"):
            self.assertNotIn(trace, json.dumps(opened))
        self.assertEqual(sorted(devices), sorted(self.out("catalog-closed.json")))   # the shape of the other feeds
        p = self.feed()
        self.assertEqual({k: p[k] for k in ("id", "kind", "layout", "folder", "scripts", "min_os", "latest")},
                         {"id": "pad-one", "kind": "addin", "layout": "devices", "folder": "Pad-One", "scripts": ["padOne"], "min_os": "3.11", "latest": "1.0.0"})
        v, = p["versions"]
        self.assertEqual((v["flags"], len(v["sha256"]), v["yanked"], sorted(v["assets"])), (self.FLAGS, 64, False, ["armv7"]))
        self.assertEqual([f for f in self.out("flags.json") if f["id"] == "pad-one"], [])   # flags_reviewed names them
        self.assertEqual(self.both(entry={k: v for k, v in self.ENTRY.items() if k != "flags_reviewed"}, zips={50: self.pack()}), 0)
        self.assertEqual([f["id"] for f in self.out("flags.json")], ["pad-one"])

    def cards(self):
        import catalog_browse
        return [c for c in catalog_browse.controller_scripts(os.path.join(self.tmp, "dist-main", "catalog.json")) if c.get("native")]

    def test_the_controllers_page_lists_it_with_a_label(self):
        import catalog_browse
        zips = {50: self.pack(), 51: self.pack(arm64=True)}
        assets = (("Pad-One-1.0.0-mpc-armv7.zip", 50), ("Pad-One-1.0.0-mpc-aarch64.zip", 51))
        self.assertEqual(self.both(zips=zips, assets=assets, entry=dict(self.ENTRY, builds=["armv7", "aarch64"])), 0)
        c, = self.cards()
        self.assertEqual((c["id"], c["native"], c["flags"], sorted(c["builds"])), ("pad-one", "program", ["network", "runs programs"], ["aarch64", "armv7"]))
        self.assertEqual(c["install"], {"folder": "Pad-One", "min_os": "3.11"})
        v = self.feed()["versions"][0]
        self.assertEqual(c["builds"]["armv7"]["sha256"], v["sha256"])
        self.assertNotEqual(c["builds"]["armv7"]["sha256"], c["builds"]["aarch64"]["sha256"])
        # beside the Lua-only ones, which carry no label data
        every = catalog_browse.controller_scripts(os.path.join(self.tmp, "dist-main", "catalog.json"))
        self.assertEqual(len(every), len(catalog_browse.controller_scripts()) + 1)
        js = open(os.path.join(HERE, "catalog_proto", "app.js"), encoding="utf-8").read()
        for label in ("Lua only", "includes a native library", "runs a program as root"):
            self.assertIn(label, js)

    def test_a_library_is_not_called_a_program_and_an_unreleased_entry_is_not_shown(self):
        import catalog_browse
        d = os.path.join(self.tmp, "dist-main")
        os.makedirs(d, exist_ok=True)

        def card(native, flags, latest="1.0.0"):
            v = {"version": "1.0.0", "flags": flags, "manifest": {"native": native}, "assets": {"armv7": {"url": "https://x/a.zip", "size": 1, "sha256": "0" * 64}}}
            p = {k: self.ENTRY[k] for k in ("id", "name", "author", "repo", "license", "summary", "folder", "min_os")}
            json.dump({"schema": 1, "plugins": [dict(p, latest=latest, versions=[v])]}, open(os.path.join(d, "catalog-devices.json"), "w"))
            return [c["native"] for c in self.cards()]
        self.assertEqual(card(["libpad.so"], {}), ["library"])
        self.assertEqual(card(["libpad.so"], {"libpad.so": {"runs programs": ["fork"]}}), ["program"])   # a library can start one
        self.assertEqual(card(["padhelper"], {}), ["program"])
        self.assertEqual(card(["libpad.so"], {}, latest=None), [])
        os.remove(os.path.join(d, "catalog-devices.json"))
        self.assertEqual(self.cards(), [])

    def test_one_that_is_no_controller_mapping_is_a_script_card(self):
        self.assertEqual(catalog_build.check_devices_entry(dict(self.ENTRY, controller=False)), [])
        self.assertTrue(catalog_build.check_devices_entry(dict(self.ENTRY, controller="no")))
        self.assertTrue(catalog_build.check_entry({**self.OPEN, "controller": False}))
        for entry, kind in ((dict(self.ENTRY, controller=False), "script"), (self.ENTRY, None)):
            self.assertEqual(self.both(entry=entry, zips={50: self.pack()}), 0)
            self.assertEqual(self.feed().get("controller"), entry.get("controller"))
            import catalog_browse
            card, = [c for c in catalog_browse.controller_scripts(os.path.join(self.tmp, "dist-main", "catalog.json")) if c["id"] == "pad-one"]
            self.assertEqual(card.get("kind"), kind)

    def test_yanking(self):
        cat = self.write([self.OPEN], [self.ENTRY])
        json.dump(["pad-one@1.0.0"], open(os.path.join(cat, "yanked.json"), "w"))
        self.assertEqual(self.main(cat, "--check-registry"), 0)
        self.assertEqual(self.both(zips={50: self.pack()}, write=False), 0)
        self.assertEqual((self.feed()["versions"][0]["yanked"], self.feed()["latest"]), (True, None))

    def test_the_gen2_build_is_listed_only_when_the_entry_says_so(self):
        zips = {50: self.pack(), 51: self.pack(arm64=True)}
        assets = (("Pad-One-1.0.0-mpc-armv7.zip", 50), ("Pad-One-1.0.0-mpc-aarch64.zip", 51))
        self.assertEqual(self.both(zips=zips, assets=assets), 0)
        v = self.feed()["versions"][0]
        self.assertEqual((sorted(v["assets"]), bool(v.get("gen2"))), (["armv7"], False))
        self.assertEqual(self.both(zips=zips, assets=assets, entry=dict(self.ENTRY, builds=["armv7", "aarch64"])), 0)
        v = self.feed()["versions"][0]
        self.assertEqual((sorted(v["assets"]), v["gen2"]), (["aarch64", "armv7"], True))
        # a Gen2 build on its own is not enough, nor is one under the armv7 zip's name
        for a in (assets[1:], (("Pad-One-1.0.0-mpc-armv7.zip", 51),)):
            self.both(zips=zips, assets=a)
            self.assertEqual(self.feed()["versions"], [], a)

    def test_a_release_that_does_not_fit_its_entry_is_refused(self):
        for change, expect in (({"folder": "Pad-Uno"}, "installs the folder 'Pad-One'"), ({"scripts": ["padUno"]}, "doesn't list the script padOne")):
            self.both(entry=dict(self.ENTRY, **change), zips={50: self.pack()})
            self.assertEqual(self.feed()["versions"], [])
            self.assertTrue(any(expect in p["error"] for p in self.out("problems.json")), self.out("problems.json"))
        # and an entry of catalog/plugins never lists one: clients that read catalog.json would install it as a preloaded library
        plain = {k: v for k, v in self.ENTRY.items() if k not in ("layout", "folder", "scripts", "min_os")}
        self.assertEqual(catalog_build.check_entry(plain), [])
        gh = FakeGitHub({"cee/pad-one": [self.rel("v1.0.0", 50)]}, {50: self.pack()})
        cat, problems = catalog_build.build([plain], gh, os.path.join(self.tmp, "c1"), set())
        self.assertEqual(cat["plugins"][0]["versions"], [])
        self.assertIn("belongs in catalog/devices/", problems[0]["error"])

    def test_pr_check_builds_a_new_devices_entry(self):
        args = ("--require-portable", "pad-one")
        self.assertEqual(self.both(*args, zips={50: self.pack()}), 0)
        self.assertEqual(self.both(*args, entry=dict(self.ENTRY, folder="Pad-Uno"), zips={50: self.pack()}), 1)
        self.assertEqual(self.both(*args, assets=()), 1)

    def test_the_site_and_the_mirror_publish_the_feed_only(self):
        import contextlib
        import io
        from unittest import mock
        import catalog_mirror
        import catalog_site
        self.assertEqual(self.both(zips={50: self.pack()}), 0)
        dist, site, mirrored = (os.path.join(self.tmp, n) for n in ("dist-main", "site", "mirror"))
        argv = ["catalog_site.py", "--catalog", os.path.join(dist, "catalog.json"), "--out", site]

        def run():
            with mock.patch.object(sys, "argv", argv), contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
                catalog_site.main()
        run()
        read = lambda f: open(os.path.join(site, f), encoding="utf-8").read()
        for f in ("catalog.json", "catalog.tsv", "feed.xml", "index.html"):
            self.assertNotIn("pad-one", read(f), f)
        self.assertIn("pad-one", read("catalog-devices.json"))
        catalog_mirror.mirror(site, mirrored, "https://example.invalid/")
        self.assertTrue(os.path.isfile(os.path.join(mirrored, "catalog-devices.json")))
        # an entry of another layout must not get there
        f = os.path.join(dist, "catalog-devices.json")
        doc = json.load(open(f))
        doc["plugins"][0]["layout"] = "addin"
        json.dump(doc, open(f, "w"))
        self.assertRaises(SystemExit, run)

    def test_installer_shell_tests(self):
        """tools/test_devices.sh: the installer against scratch content drives."""
        r = subprocess.run(["bash", os.path.join(HERE, "test_devices.sh")], capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stdout[-3000:] + r.stderr[-2000:])


class CollectionTest(Base):
    """Collections (catalog/collections/<id>.json): several entries from one repo shown as one card (docs/CATALOG.md)."""
    COL = {"id": "acme-pack", "title": "Acme Pack", "author": "A", "repo": "acme/pack", "summary": "Everything from Acme."}

    def entry(self, i, **kw):
        return dict(BuildTest.ENTRY, id="pack-%d" % i, name="Pack %d" % i, repo="acme/pack", asset_pattern="P%d-*-mpc-armv7.zip" % i, **kw)

    def write(self, entries, cols):
        reg, cdir = os.path.join(self.tmp, "plugins"), os.path.join(self.tmp, "collections")
        for d in (reg, cdir):
            shutil.rmtree(d, ignore_errors=True)
            os.makedirs(d)
        for e in entries:
            json.dump(e, open(os.path.join(reg, e["id"] + ".json"), "w"))
        for c in cols:
            json.dump(c, open(os.path.join(cdir, c["id"] + ".json"), "w"))
        entries, problems = catalog_build.load_registry(reg)
        self.assertEqual(problems, [])
        return catalog_build.load_collections(cdir, entries, reg)

    def test_collection_file_rules(self):
        self.assertEqual(catalog_build.check_collection(self.COL, "x/acme-pack.json"), [])
        self.assertEqual(catalog_build.check_collection(dict(self.COL, screenshot="https://x/y.png")), [])
        bad = [{k: v for k, v in self.COL.items() if k != "title"}, dict(self.COL, id="Acme Pack"), dict(self.COL, repo="acme"),
               dict(self.COL, summary="x" * (catalog_build.MAX_SUMMARY + 1)), dict(self.COL, screenshot="http://x/y.png"),
               dict(self.COL, members=["a"]), [1]]
        for c in bad:
            self.assertTrue(catalog_build.check_collection(c), c)
        self.assertTrue(catalog_build.check_collection(self.COL, "x/other.json"))   # file name must be <id>.json
        self.assertTrue(catalog_build.check_entry(dict(BuildTest.ENTRY, collection="Not A Slug")))
        self.assertEqual(catalog_build.check_entry(dict(BuildTest.ENTRY, collection="acme-pack")), [])

    def test_members_must_match_an_existing_collection_of_their_repo(self):
        cols, problems = self.write([self.entry(i, collection="acme-pack") for i in range(3)], [self.COL])
        self.assertEqual((sorted(cols), problems), (["acme-pack"], []))
        _, problems = self.write([self.entry(0, collection="nope"), self.entry(1)], [])
        self.assertEqual(len(problems), 1)
        self.assertIn("has no file catalog/collections/nope.json", problems[0][1])
        other = dict(self.entry(2, collection="acme-pack"), repo="acme/other")
        cols, problems = self.write([self.entry(0, collection="acme-pack"), self.entry(1, collection="acme-pack"), other], [self.COL])
        self.assertEqual(len(problems), 1, problems)
        self.assertTrue(problems[0][0].endswith("pack-2.json") and "one repo's entries" in problems[0][1], problems)
        self.assertIn("acme-pack", cols)   # still two good members

    def test_a_suite_spans_one_authors_repos(self):
        """A collection with "repos": one author's plugins kept in several repos (a suite), each member with its own repo."""
        suite = dict(self.COL, repos=["acme/one", "acme/two"])
        self.assertEqual(catalog_build.check_collection(suite, "x/acme-pack.json"), [])
        for bad in (dict(self.COL, repos=[]), dict(self.COL, repos="acme/one"), dict(self.COL, repos=["acme"]),
                    dict(self.COL, repos=["acme/one", "ACME/one"]), dict(self.COL, repos=["acme/pack"])):
            self.assertTrue(catalog_build.check_collection(bad), bad)
        one, two = dict(self.entry(0, collection="acme-pack"), repo="acme/one"), dict(self.entry(1, collection="acme-pack"), repo="acme/two")
        home = self.entry(2, collection="acme-pack")
        cols, problems = self.write([one, two, home], [suite])
        self.assertEqual((sorted(cols), problems), (["acme-pack"], []))
        # another author's plugin can't join a suite through "repos"
        stranger = dict(self.entry(3, collection="acme-pack"), repo="acme/two", author="B")
        cols, problems = self.write([one, two, stranger], [suite])
        self.assertEqual(len(problems), 1, problems)
        self.assertIn("one author's repos", problems[0][1])
        # a repo not in the list is still refused
        cols, problems = self.write([one, two, dict(self.entry(4, collection="acme-pack"), repo="acme/three")], [suite])
        self.assertEqual(len(problems), 1, problems)
        self.assertIn("one repo's entries", problems[0][1])
        # the built catalog keeps the members' link and lists the suite's repos
        plugins = [dict(id=e["id"], name=e["name"], kind="instrument", tier="listed", collection="acme-pack") for e in (one, two)]
        out = catalog_build.collections_of(plugins, {"acme-pack": suite})
        self.assertEqual((out[0]["members"], out[0]["repos"]), (["pack-0", "pack-1"], ["acme/one", "acme/two"]))

    def test_a_collection_needs_two_members(self):
        for n in (0, 1):
            cols, problems = self.write([self.entry(i, collection="acme-pack") for i in range(n)], [self.COL])
            self.assertEqual(cols, {})
            self.assertEqual(len(problems), 1)
            self.assertIn("at least 2 member entries", problems[0][1])
            self.assertTrue(problems[0][0].endswith("acme-pack.json"))

    def test_more_than_five_entries_from_one_repo_need_a_collection(self):
        n = catalog_build.MAX_UNCOLLECTED
        _, problems = self.write([self.entry(i) for i in range(n)], [])
        self.assertEqual(problems, [])
        _, problems = self.write([self.entry(i) for i in range(n + 1)], [])
        self.assertEqual(len(problems), 1)
        self.assertIn("%d entries from acme/pack by A have no collection" % (n + 1), problems[0][1])
        # counted per author: a repo hosting ports credited to different authors (TR-MPC) needs none
        _, problems = self.write([self.entry(i) for i in range(n)] + [self.entry(n + i, author="B") for i in range(n)], [])
        self.assertEqual(problems, [])
        _, problems = self.write([self.entry(i) for i in range(n)] + [self.entry(n + i, author=" a ") for i in range(1)], [])
        self.assertEqual(len(problems), 1)   # the same author, however it is spaced or capitalised
        # in a collection they are fine, and up to five may stay outside it
        _, problems = self.write([self.entry(i, collection="acme-pack") for i in range(20)] + [self.entry(20 + i) for i in range(n)], [self.COL])
        self.assertEqual(problems, [])

    def test_check_registry_fails_on_the_rule(self):
        reg = os.path.join(self.tmp, "catalog", "plugins")
        os.makedirs(reg)
        for i in range(6):
            json.dump(self.entry(i), open(os.path.join(reg, "pack-%d.json" % i), "w"))
        run = lambda: subprocess.run([sys.executable, os.path.join(HERE, "catalog_build.py"), "--check-registry", "--registry", reg,
                                      "--added", os.path.join(self.tmp, "none.json")], capture_output=True, text=True)
        r = run()
        self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
        self.assertIn("have no collection", r.stderr)
        os.makedirs(os.path.join(self.tmp, "catalog", "collections"))
        json.dump(self.COL, open(os.path.join(self.tmp, "catalog", "collections", "acme-pack.json"), "w"))
        for i in range(6):
            json.dump(self.entry(i, collection="acme-pack"), open(os.path.join(reg, "pack-%d.json" % i), "w"))
        r = run()
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("1 collections", r.stdout)

    def test_the_live_registry_follows_the_rules(self):
        root = os.path.dirname(HERE)
        entries, problems = catalog_build.load_registry(os.path.join(root, "catalog", "plugins"))
        cols, cproblems = catalog_build.load_collections(os.path.join(root, "catalog", "collections"), entries)
        self.assertEqual(problems + cproblems, [])
        self.assertIn("mpc-airwindows", cols)

    def test_build_emits_collections(self):
        entries = [self.entry(0, collection="acme-pack"), self.entry(1, collection="acme-pack", kind="effect"),
                   self.entry(2, collection="acme-pack"), self.entry(3), dict(self.entry(4, collection="ghost"))]
        cols = {"acme-pack": dict(self.COL, screenshot="https://x/s.png")}
        cat, _ = catalog_build.build(entries, FakeGitHub({}, {}), os.path.join(self.tmp, "cache"), set(), collections=cols)
        by = {p["id"]: p for p in cat["plugins"]}
        self.assertEqual([by["pack-%d" % i].get("collection") for i in range(5)], ["acme-pack"] * 3 + [None, None])
        self.assertEqual(len(cat["collections"]), 1)
        c = cat["collections"][0]
        self.assertEqual({k: c[k] for k in ("id", "title", "author", "repo", "summary", "screenshot")}, cols["acme-pack"])
        self.assertEqual((c["members"], c["kinds"], c["tier"], c["downloads"]), (["pack-0", "pack-1", "pack-2"], {"instrument": 2, "effect": 1}, "experimental", 0))
        # a catalog built without collections has no collections[] and no member links (older clients see no change)
        cat, _ = catalog_build.build(entries, FakeGitHub({}, {}), os.path.join(self.tmp, "cache"), set())
        self.assertNotIn("collections", cat)
        self.assertFalse(any("collection" in p for p in cat["plugins"]))

    def test_best_tier_and_totals(self):
        mk = lambda i, tier, dl, upd, gens=(): {"id": "m%d" % i, "kind": "instrument" if i % 2 else "effect", "tier": tier, "downloads": dl,
                                               "updated": upd, "added": "2026-10-0%d" % (i + 1), "collection": "c", "verified_on": list(gens)}
        plugins = [mk(0, "experimental", 5, "2026-10-01"), mk(1, "verified", 7, "2026-10-09", ["gen2"]), mk(2, "listed", 1, "2026-10-03"),
                   mk(3, "verified", 0, "", ["gen1"]), dict(mk(4, "verified", 100, "2026-11-01"), collection=None)]
        c = catalog_build.collections_of(plugins, {"c": dict(self.COL, id="c")})[0]
        self.assertEqual((c["tier"], c["verified_on"], c["downloads"], c["updated"], c["added"]), ("verified", ["gen1", "gen2"], 13, "2026-10-09", "2026-10-01"))
        self.assertEqual(c["kinds"], {"effect": 2, "instrument": 2})
        plugins = [mk(0, "listed", 1, ""), mk(1, "experimental", 1, "")]
        self.assertEqual(catalog_build.collections_of(plugins, {"c": dict(self.COL, id="c")})[0]["tier"], "listed")


import catalog_issues  # noqa: E402


class ListingsTest(unittest.TestCase):
    """Other sources (tools/catalog_listings.py): closed or paid plugins the developer hosts; advertisement only."""
    L = {"id": "pro-synth", "name": "Pro Synth", "author": "Acme", "kind": "instrument", "source": "closed",
         "price": "from $29", "shop_url": "https://acme.example/pro-synth", "summary": "A synth.",
         "support": {"contact": "https://acme.example/help", "response_days": 7}}

    def test_a_launcher_app_is_a_listing_without_devices(self):
        app = dict(self.L, id="rack-app", kind="app")
        self.assertEqual(catalog_listings.check_listing(app), [])
        self.assertTrue(catalog_listings.check_listing(dict(app, devices=["mpc-sample"])))
        self.assertTrue(catalog_listings.check_listing(dict(app, kind="addin")))
        import site_listings
        card = site_listings.card(app)
        self.assertIn("Launcher app", card)
        self.assertIn(site_listings.APP_NOTE, card)
        self.assertNotIn(site_listings.APP_NOTE, site_listings.card(self.L))

    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.tmp)

    def write(self, *entries):
        d = os.path.join(self.tmp, "catalog", "listings")
        os.makedirs(d, exist_ok=True)
        for e in entries:
            json.dump(e, open(os.path.join(d, e["id"] + ".json"), "w"))
        return d

    def test_a_valid_listing_passes_and_extra_fields_are_refused(self):
        self.assertEqual(catalog_listings.check_listing(self.L), [])
        full = dict(self.L, demo_url="https://acme.example/demo", homepage="https://acme.example", style="synth",
                    tags=["wavetable"], devices=["mpc-sample"], screenshot="https://acme.example/s.png")
        self.assertEqual(catalog_listings.check_listing(full), [])
        for extra in ({"repo": "acme/pro-synth"}, {"distribution": "release"}, {"sha256": "0" * 64}, {"license": "MIT"}):
            self.assertTrue(catalog_listings.check_listing(dict(self.L, **extra)), extra)

    def test_open_source_belongs_in_the_catalog_not_here(self):
        errs = catalog_listings.check_listing(dict(self.L, source="open"))
        self.assertTrue(any("catalog proper" in x for x in errs), errs)
        self.assertTrue(catalog_listings.check_listing(dict(self.L, source="free")))
        self.assertEqual(catalog_listings.check_listing(dict(self.L, source="source-available")), [])

    def test_links_must_be_https_with_no_spaces(self):
        for k in ("shop_url", "demo_url", "homepage", "screenshot"):
            for bad in ("http://acme.example/x", "javascript:alert(1)", "https://acme.example/a b", "acme.example", "https://"):
                self.assertTrue(catalog_listings.check_listing(dict(self.L, **{k: bad})), (k, bad))
        self.assertTrue(catalog_listings.check_listing(dict(self.L, shop_url="https://acme.example/" + "x" * 300)))

    def test_paid_needs_support_within_14_days_and_free_does_not(self):
        no_support = {k: v for k, v in self.L.items() if k != "support"}
        self.assertTrue(catalog_listings.check_listing(no_support))
        self.assertEqual(catalog_listings.check_listing(dict(no_support, price="Free")), [])
        self.assertEqual(catalog_listings.check_listing(dict(no_support, price=" free ")), [])
        for days in (0, 15, "7", True, 7.5):
            sup = {"contact": "https://acme.example/help", "response_days": days}
            self.assertTrue(catalog_listings.check_listing(dict(self.L, support=sup)), days)
        self.assertTrue(catalog_listings.check_listing(dict(self.L, support={"contact": "mailto:a@b.c", "response_days": 3})))
        self.assertTrue(catalog_listings.check_listing(dict(self.L, support={"contact": "https://a.example/h", "response_days": 3, "x": 1})))

    def test_devices_tags_and_limits_follow_the_registry_vocabulary(self):
        self.assertTrue(catalog_listings.check_listing(dict(self.L, devices=["mpc-live"])))
        self.assertTrue(catalog_listings.check_listing(dict(self.L, devices=[])))
        self.assertTrue(catalog_listings.check_listing(dict(self.L, tags=["Bad Tag"])))
        self.assertTrue(catalog_listings.check_listing(dict(self.L, tags=["t%d" % i for i in range(9)])))
        self.assertTrue(catalog_listings.check_listing(dict(self.L, summary="x" * 351)))
        self.assertTrue(catalog_listings.check_listing(dict(self.L, price="x" * 41)))
        self.assertTrue(catalog_listings.check_listing(dict(self.L, kind="addin")))
        self.assertTrue(catalog_listings.check_listing(dict(self.L, id="Bad_Id")))

    def test_load_catches_duplicates_a_plugin_id_and_a_wrong_file_name(self):
        d = self.write(self.L, dict(self.L, id="other"))
        listings, problems = catalog_listings.load_listings(d)
        self.assertEqual((len(listings), problems), (2, []))
        _, problems = catalog_listings.load_listings(d, plugin_ids={"pro-synth"})
        self.assertTrue(any("already a plugin" in m for _, m in problems), problems)
        json.dump(self.L, open(os.path.join(d, "renamed.json"), "w"))
        _, problems = catalog_listings.load_listings(d)
        self.assertTrue(any("<id>.json" in m for _, m in problems), problems)
        open(os.path.join(d, "broken.json"), "w").write("{")
        _, problems = catalog_listings.load_listings(d)
        self.assertTrue(any("invalid JSON" in m for _, m in problems), problems)

    def test_listings_json_is_written_only_when_there_is_something_to_list(self):
        out = os.path.join(self.tmp, "dist")
        self.assertIsNone(catalog_listings.write_listings([], out))
        self.assertFalse(os.path.exists(os.path.join(out, "listings.json")))
        dest = catalog_listings.write_listings([dict(self.L, id="zeta"), self.L], out)
        doc = json.load(open(dest))
        self.assertEqual(doc["listings_version"], 1)
        self.assertEqual([x["id"] for x in doc["listings"]], ["pro-synth", "zeta"])

    def test_check_registry_covers_listings_and_the_plugin_files_never_carry_one(self):
        reg = os.path.join(self.tmp, "catalog", "plugins")
        os.makedirs(reg)
        self.write(self.L)
        run = lambda: subprocess.run([sys.executable, os.path.join(HERE, "catalog_build.py"), "--check-registry", "--registry", reg,
                                      "--added", os.path.join(self.tmp, "none.json")], capture_output=True, text=True)
        r = run()
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("1 listings", r.stdout)
        self.assertEqual(os.listdir(reg), [])   # the listing is not in the plugin registry
        self.write(dict(self.L, shop_url="http://acme.example/x"))
        r = run()
        self.assertEqual(r.returncode, 1)
        self.assertIn("shop_url", r.stderr)

    def test_the_site_page_is_off_by_default_and_listings_never_reach_installer_files(self):
        dist = os.path.join(self.tmp, "dist")
        os.makedirs(dist)
        shutil.copy(os.path.join(HERE, "catalog_site", "fixture-catalog.json"), os.path.join(dist, "catalog.json"))
        catalog_listings.write_listings([self.L], dist)
        site = lambda *extra: subprocess.run([sys.executable, os.path.join(HERE, "catalog_site.py"), "--catalog", os.path.join(dist, "catalog.json"),
                                              "--out", os.path.join(self.tmp, "site"), "--patches", os.path.join(self.tmp, "none"),
                                              "--apps", os.path.join(self.tmp, "none"), *extra], capture_output=True, text=True)
        out = os.path.join(self.tmp, "site")
        r = site()
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertFalse(os.path.exists(os.path.join(out, "listings.json")))
        self.assertNotIn('id="tab-other"', open(os.path.join(out, "index.html"), encoding="utf-8").read())
        shutil.rmtree(out)
        r = site("--other-sources")
        self.assertEqual(r.returncode, 0, r.stderr)
        page = open(os.path.join(out, "index.html"), encoding="utf-8").read()   # a section of the Catalog page, not a page of its own
        self.assertIn('id="tab-other"', page)
        self.assertIn("Pro Synth", page)
        self.assertIn("Visit developer", page)
        self.assertFalse(os.path.exists(os.path.join(out, "other-sources.html")))
        for f in ("catalog.json", "catalog.tsv"):
            self.assertNotIn("pro-synth", open(os.path.join(out, f), encoding="utf-8").read(), f)
        json.dump({"listings_version": 1, "listings": [dict(self.L, shop_url="javascript:alert(1)")]}, open(os.path.join(dist, "listings.json"), "w"))
        r = site("--other-sources")
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("listings.json is not valid", r.stderr)

    def test_the_build_writes_listings_beside_catalog_json_and_leaves_catalog_json_alone(self):
        """Offline stand-in for tools/compat/run.sh (needs Docker): catalog.json is byte-identical with and without listings, so the
        released Plugin Managers and installers, which read only it and catalog.tsv, see the same catalog."""
        reg = os.path.join(self.tmp, "catalog", "plugins")
        os.makedirs(reg)
        build = lambda out: subprocess.run([sys.executable, os.path.join(HERE, "catalog_build.py"), "--registry", reg, "--out", out,
                                            "--cache", os.path.join(self.tmp, "cache"), "--added", os.path.join(self.tmp, "none.json")],
                                           capture_output=True, text=True)
        a, b = os.path.join(self.tmp, "a"), os.path.join(self.tmp, "b")
        r = build(a)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.write(self.L)
        r = build(b)
        self.assertEqual(r.returncode, 0, r.stderr)
        # "generated" is the build time to the second: two builds can straddle a second boundary, so leave it out of the comparison
        load = lambda d: {k: v for k, v in json.load(open(os.path.join(d, "catalog.json"))).items() if k != "generated"}
        self.assertEqual(load(a), load(b))
        self.assertFalse(os.path.exists(os.path.join(a, "listings.json")))
        self.assertEqual(json.load(open(os.path.join(b, "listings.json")))["listings"][0]["id"], "pro-synth")

    def test_the_old_address_mirror_redirects_the_page_and_does_not_copy_listings_json(self):
        import catalog_mirror
        site, out = os.path.join(self.tmp, "site"), os.path.join(self.tmp, "mirror")
        os.makedirs(site)
        for f, body in (("catalog.json", "{}"), ("catalog.tsv", ""), ("listings.json", "{}"), ("other-sources.html", "<html></html>"), ("index.html", "<html></html>")):
            open(os.path.join(site, f), "w").write(body)
        copied, redirected = catalog_mirror.mirror(site, out, "https://open-mpc.github.io/")
        self.assertNotIn("listings.json", copied)
        self.assertFalse(os.path.exists(os.path.join(out, "listings.json")))
        self.assertIn("other-sources.html", redirected)
        self.assertIn("https://open-mpc.github.io/other-sources.html", open(os.path.join(out, "other-sources.html")).read())



class ChangedEntriesTest(unittest.TestCase):
    """tools/changed_entries.py: which entries the PR check re-checks for the portable layout."""

    def test_needs_check(self):
        import changed_entries as ce
        e = {"id": "x", "repo": "a/b", "kind": "effect", "style": "reverb", "tags": ["a"], "summary": "s", "license": "MIT"}
        self.assertTrue(ce.needs_check(None, e))                                         # new entry
        self.assertFalse(ce.needs_check(e, dict(e, style="delay", tags=["b"], summary="t")))   # site-only edits
        self.assertTrue(ce.needs_check(e, dict(e, repo="a/c")))                          # what releases are read from
        self.assertTrue(ce.needs_check(e, dict(e, asset_pattern="*-x.zip")))             # a field added
        self.assertTrue(ce.needs_check(e, {k: v for k, v in e.items() if k != "license"}))   # a field removed
        self.assertTrue(ce.needs_check(e, None))                                         # not valid JSON

    def test_against_git(self):
        import changed_entries as ce
        with tempfile.TemporaryDirectory() as t:
            g = lambda *a: subprocess.run(["git", "-C", t] + list(a), check=True, capture_output=True)
            g("init", "-q"); g("config", "user.email", "t@t"); g("config", "user.name", "t")
            os.makedirs(os.path.join(t, "catalog", "plugins"))
            w = lambda n, e: json.dump(e, open(os.path.join(t, "catalog", "plugins", n + ".json"), "w"))
            base = {"id": "a", "repo": "o/a", "kind": "effect", "style": "eq"}
            w("a", base); w("b", dict(base, id="b", repo="o/b"))
            g("add", "-A"); g("commit", "-qm", "base")
            w("a", dict(base, style="filter-eq")); w("b", dict(base, id="b", repo="o/b2")); w("c", dict(base, id="c", repo="o/c"))
            g("add", "-A"); g("commit", "-qm", "head")
            cwd = os.getcwd(); os.chdir(t)
            try:
                self.assertEqual(sorted(ce.changed("HEAD^1", "HEAD")), ["b", "c"])   # a: style only, skipped
            finally:
                os.chdir(cwd)


class StyleMapTest(unittest.TestCase):
    """tools/style_map.py and catalog/styles.json: the fixed styles per kind."""

    def test_styles_file_is_well_formed(self):
        import style_map
        styles = json.load(open(os.path.join(os.path.dirname(HERE), "catalog", "styles.json")))["styles"]
        self.assertEqual(sorted(styles), ["addin", "effect", "instrument", "midi"])
        for kind, items in styles.items():
            ids = [x["id"] for x in items]
            self.assertEqual(len(ids), len(set(ids)), kind)
            froms = [f for x in items for f in x["from"]]
            self.assertEqual(len(froms), len(set(froms)), kind)   # an old style maps to one new style
        for k, v in style_map.OVERRIDES.items():
            self.assertTrue(any(v in {x["id"] for x in items} for items in styles.values()), (k, v))

    def test_propose(self):
        import style_map
        styles = json.load(open(os.path.join(os.path.dirname(HERE), "catalog", "styles.json")))["styles"]
        p = lambda **e: style_map.propose(dict({"id": "x", "kind": "instrument", "tags": []}, **e), styles)[0]
        self.assertEqual(p(style="electric-piano"), "keys-organ")                 # from an old style
        self.assertEqual(p(style="synth", tags=["wavetable", "polyphonic"]), "wavetable")   # tags, first rule wins
        self.assertEqual(p(style="synth", tags=["acid"]), "mono-bass")
        self.assertEqual(p(style="synth"), None)                                  # needs a decision
        self.assertEqual(p(kind="effect", style="saturation"), "distortion")
        self.assertEqual(p(kind="instrument", role="midi", style="sequencer", tags=["euclidean"]), "generative")
        self.assertEqual(p(id="roads", style="synth", tags=["polyphonic"]), "keys-organ")   # a reviewed override wins

    def test_every_live_entry_is_on_the_list(self):
        import style_map
        entries, problems = catalog_build.load_registry(os.path.join(os.path.dirname(HERE), "catalog", "plugins"))
        self.assertEqual([m for _, m in problems if "styles.json" in m], [])

    def test_site_shows_labels(self):
        import catalog_site
        labels = json.loads(catalog_site.style_labels())
        self.assertEqual(labels["mono-bass"], "Mono & bass")
        self.assertNotIn("utility", labels)   # different labels per kind: left to the slug ("Utility")


class PrBotLimitTest(unittest.TestCase):
    def setUp(self):
        import catalog_pr_bot
        self.b = catalog_pr_bot

    def pr(self, n, **kw):
        d = {"number": n, "author": "alice", "assoc": "CONTRIBUTOR", "labels": [],
             "created": "2027-01-09T00:%02d:00Z" % n, "entries": 1}
        d.update(kw)
        return d

    def test_ten_in_the_queue_oldest_first(self):
        prs = [self.pr(n) for n in range(1, 14)]
        self.assertEqual(self.b.QUEUE, 10)
        self.assertEqual(self.b.over_cap(prs), [11, 12, 13])
        self.assertEqual(self.b.over_cap(prs[1:]), [12, 13])                                    # one closed: the next moves up
        self.assertEqual(self.b.over_cap([self.pr(n, entries=0) for n in range(1, 14)]), [])    # updates never count

    def test_exemptions(self):
        full = [self.pr(n) for n in range(1, 11)]
        for kw in ({"assoc": "OWNER"}, {"labels": ["cap-exempt"]}, {"labels": ["waiting-on-author"]}, {"author": "bob"}):
            self.assertEqual(self.b.over_cap(full + [self.pr(11, **kw)]), [], kw)
        self.assertEqual(self.b.over_cap(full + [self.pr(11, author="Alice")]), [11])
        asked = [self.pr(1, labels=["waiting-on-author"])] + full[1:] + [self.pr(11)]
        self.assertEqual(self.b.over_cap(asked), [])                                            # it takes no place

    def test_new_entries_ignores_moves_and_other_files(self):
        f = lambda name, status="added": {"filename": name, "status": status}
        self.assertEqual(self.b.new_entries([f("catalog/plugins/a.json"), f("catalog/closed/b.json"), f("catalog/listings/c.json")]), 3)
        self.assertEqual(self.b.new_entries([f("catalog/plugins/a.json", "modified"), f("catalog/apps.json"), f("docs/x.md")]), 0)
        self.assertEqual(self.b.new_entries([f("catalog/plugins/a.json"), f("catalog/listings/a.json", "removed")]), 0)


class DigestTest(unittest.TestCase):
    def setUp(self):
        import catalog_digest
        self.d = catalog_digest

    def pr(self, **kw):
        d = {"number": 7, "title": "Add X", "author": "alice", "labels": ["precheck-clean"], "draft": False, "outside": False,
             "build": "success", "changes_requested": False, "entries": []}
        d.update(kw)
        return d

    def test_verdicts(self):
        v = lambda shared=(), **kw: self.d.verdict(self.pr(**kw), list(shared))[0]
        self.assertEqual(v(), "ready")
        self.assertEqual(v(labels=[]), "look")
        self.assertEqual(v([("X", "a/b", 0.4)]), "look")
        self.assertEqual(v(build="failure"), "notready")
        self.assertEqual(v(outside=True), "maintainer")
        self.assertEqual(v(changes_requested=True), "waiting")
        self.assertEqual(v(labels=["over-limit"]), "held")

    def test_contributor_text_is_inert_and_only_raw_images_are_shown(self):
        row = {"number": 7, "title": "@sd88me closes #1 <img src=x> | [a](https://e.x)", "author": "alice", "group": "ready",
               "why": "ok", "shots": ["https://e.x/a.png", 'https://raw.githubusercontent.com/a/b/v1/s.png" onerror="x',
                                      "https://raw.githubusercontent.com/a/b/v1/s.png"]}
        body = self.d.render([row], "o/r")
        for bad in ("@sd88me", "#1", "<img src=x", "https://e.x", "onerror"):
            self.assertNotIn(bad, body)
        self.assertEqual(body.count("<img "), 1)
        self.assertIn("redirect.github.com/o/r/pull/7", body)

    def test_a_long_queue_is_cut_to_the_issue_limit(self):
        rows = [{"number": n, "title": "t" * 80, "author": "a", "group": "ready", "why": "w" * 200, "shots": []} for n in range(400)]
        body = self.d.render(rows, "o/r")
        self.assertLess(len(body), 65536)
        self.assertIn("more do not fit", body)

    def test_shared_code_ignores_what_everyone_has(self):
        lines = lambda tag, n: ["float %s_value_number_%d = compute_something(%d);" % (tag, i, i) for i in range(n)]
        wrapper = self.d.windows(lines("wrapper", 100))
        a = self.d.windows(lines("alpha", 100))
        prints = {"o/new": wrapper | a, "o/copy": wrapper | a, "o/other": wrapper | self.d.windows(lines("beta", 100))}
        prints.update({"o/p%d" % i: set(wrapper) for i in range(8)})
        self.assertEqual(self.d.overlaps(prints, ["o/new", "o/other"]), {"o/new": ("o/copy", 1.0)})


class PrBotTest(unittest.TestCase):
    def setUp(self):
        import catalog_pr_bot
        self.b = catalog_pr_bot
        self.now = datetime.datetime(2026, 12, 31, tzinfo=datetime.timezone.utc)

    def pr(self, **kw):
        d = {"number": 1, "author": "alice", "labels": [], "catalog": True, "warned_at": None,
             "reviews": [{"user": "rev", "state": "CHANGES_REQUESTED", "at": "2026-11-30T00:00:00Z"}], "author_activity": ["2026-11-29T00:00:00Z"]}
        d.update(kw)
        return d

    def test_stale_warns_then_closes_and_respects_replies_and_holds(self):
        self.assertEqual(self.b.stale_action(self.pr(), self.now)[0], "close")   # 31 days
        warn = self.b.stale_action(self.pr(), datetime.datetime(2026, 12, 24, 12, tzinfo=datetime.timezone.utc))
        self.assertEqual(warn[0], "warn"); self.assertIn(self.b.WARN_MARK, warn[1])
        self.assertIsNone(self.b.stale_action(self.pr(warned_at="2026-12-24T00:00:00Z"),
                                              datetime.datetime(2026, 12, 25, tzinfo=datetime.timezone.utc)))   # warned once
        self.assertIsNone(self.b.stale_action(self.pr(author_activity=["2026-12-01T00:00:00Z"]), self.now))   # answered: the reviewer's turn
        self.assertIsNone(self.b.stale_action(self.pr(labels=["needs-maintainer"]), self.now))
        self.assertIsNone(self.b.stale_action(self.pr(catalog=False), self.now))
        self.assertIsNone(self.b.stale_action(self.pr(reviews=[]), self.now))   # nothing asked
        self.assertEqual(self.b.stale_action(self.pr(reviews=[], labels=["waiting-on-author"]), self.now)[0], "close")

    def test_waiting_on_author_label_follows_whose_turn_it_is(self):
        la = self.b.label_action
        W = ["waiting-on-author"]
        cr = {"user": "rev", "state": "CHANGES_REQUESTED", "at": "2026-12-10T00:00:00Z"}
        ok = {"user": "rev", "state": "APPROVED", "at": "2026-12-12T00:00:00Z"}
        pr = lambda **kw: dict({"labels": [], "catalog": True, "author": "alice", "label_at": None, "reviews": [cr],
                                "author_activity": ["2026-12-09T00:00:00Z"]}, **kw)
        self.assertEqual(la(pr()), "add")                                                    # changes requested, no reply yet
        self.assertIsNone(la(pr(author_activity=["2026-12-11T00:00:00Z"])))                  # the author already answered: not added
        self.assertEqual(la(pr(labels=W, author_activity=["2026-12-11T00:00:00Z"])), "remove")   # answered after the ask
        self.assertIsNone(la(pr(labels=W)))                                                  # still waiting: unchanged
        self.assertEqual(la(pr(labels=W, reviews=[cr, ok])), "remove")                       # a later approval
        self.assertIsNone(la(pr(labels=W, reviews=[ok], label_at="2026-12-13T00:00:00Z")))  # /reply after the approval: asked again
        self.assertEqual(la(pr(labels=W, reviews=[], label_at="2026-12-10T00:00:00Z",
                               author_activity=["2026-12-11T00:00:00Z"])), "remove")         # a /reply label, then the author answered
        self.assertIsNone(la(pr(labels=W, reviews=[], label_at="2026-12-10T00:00:00Z")))
        self.assertIsNone(la(pr(labels=W, reviews=[], label_at=None)))                       # a label with no known time: left alone
        self.assertIsNone(la(pr(reviews=[dict(cr, user="alice")])))                          # the author's own review is not an ask
        self.assertIsNone(la(pr(reviews=[])))
        for hold in ("needs-maintainer", "do-not-merge"):
            self.assertIsNone(la(pr(labels=[hold])))
            self.assertIsNone(la(pr(labels=W + [hold], author_activity=["2026-12-11T00:00:00Z"])))
        self.assertIsNone(la(pr(catalog=False)))

    def mr(self, **kw):
        old = {"id": "x", "name": "X", "repo": "alice/x", "kind": "effect", "license": "MIT", "summary": "A."}
        d = {"author": "alice", "draft": False, "labels": [], "mergeable": True, "head": "h1",
             "files": [{"filename": "catalog/plugins/x.json", "status": "modified"}],
             "old": old, "new": dict(old, screenshot="https://raw.githubusercontent.com/alice/x/v1/s.png"),
             "checks": {"build": "success", "precheck": "success"},
             "reviews": [{"user": "rev", "state": "APPROVED", "commit": "h1"}]}
        d.update(kw)
        return d

    def test_eligible_separates_never_from_waiting(self):
        m = self.mr()
        self.assertIsNone(self.b.eligible(m))
        self.assertEqual(self.b.eligible(self.mr(files=[{"filename": "catalog/plugins/x.json", "status": "added"}])), "new entry (tier 2)")
        self.assertEqual(self.b.eligible(self.mr(files=m["files"] * 2)), "2 files")
        self.assertTrue(self.b.eligible(self.mr(new=dict(m["old"], repo="alice/y"))).startswith("tier 3"))
        self.assertIn("merge conflict", "; ".join(self.b.automerge_reasons(self.mr(mergeable=False))))
        self.assertIn("not worked out", "; ".join(self.b.automerge_reasons(self.mr(mergeable=None))))

    def test_automerge_only_a_tier1_update_by_the_owner_approved_on_head_with_green_ci(self):
        self.assertEqual(self.b.automerge_reasons(self.mr()), [])
        m = self.mr()
        cases = [dict(author="mallory"), dict(new=dict(m["old"], repo="alice/y")), dict(new=dict(m["old"], summary="B.", license="GPL-3.0-only")),
                 dict(new=dict(m["old"])), dict(checks={"build": "failure", "precheck": "success"}), dict(checks={"precheck": "success"}),
                 dict(reviews=[{"user": "rev", "state": "APPROVED", "commit": "h0"}]),   # approved an older commit
                 dict(reviews=[{"user": "alice", "state": "APPROVED", "commit": "h1"}]),   # self-approval
                 dict(reviews=m["reviews"] + [{"user": "rev2", "state": "CHANGES_REQUESTED", "commit": "h1"}]),
                 dict(mergeable=None), dict(draft=True), dict(labels=["needs-maintainer"]),
                 dict(files=m["files"] + [{"filename": "tools/x.py", "status": "modified"}]),
                 dict(files=[{"filename": "catalog/plugins/x.json", "status": "added"}])]
        for c in cases:
            self.assertNotEqual(self.b.automerge_reasons(self.mr(**c)), [], c)


class IssuesTest(unittest.TestCase):
    T = "Catalog: a %s failed validation"

    def test_flags_open_one_issue_per_plugin_and_call_set_and_never_reopen(self):
        fl = [{"id": "a", "version": "1.1.0", "flags": {"a.so": {"network": ["socket"]}}},
              {"id": "b", "version": "2.0.0", "flags": {"b.so": {"runs programs": ["system"]}}},
              {"id": "c", "version": "3.0.0", "flags": {"c.so": {"network": ["send"], "runs programs": ["fork"]}}}]
        issues = [{"number": 1, "title": "Catalog: a flagged for review (network)", "state": "CLOSED"},   # reviewed: a later version opens nothing
                  {"number": 2, "title": "Catalog: b flagged for review (runs programs)", "state": "OPEN"},
                  {"number": 3, "title": "Catalog: c flagged for review (network)", "state": "CLOSED"},   # c now also runs programs: new issue
                  {"number": 4, "title": "Catalog: d 1.0.0 flagged for review", "state": "OPEN"}]        # old per-version form
        got = catalog_issues.plan_flags(fl, issues)
        self.assertEqual([t for t, _ in got], ["Catalog: c flagged for review (network, runs programs)"])
        self.assertIn("network (send)", got[0][1])
        self.assertEqual([n for n, _ in catalog_issues.close_old_flags(issues)], [4])
        self.assertEqual(catalog_issues.plan([], issues), ([], [], []))   # flag issues are never closed by the problems plan

    def test_overlaps_open_one_issue_per_pair_and_call_set_and_never_reopen(self):
        ov = [{"ids": ["skip", "usb"], "versions": ["0.6.0", "1.1.0"], "symbols": ["snd_pcm_writei"], "unchained": ["skip"]},
              {"ids": ["link", "usb"], "versions": ["1.1.0", "1.1.0"], "symbols": ["snd_pcm_hw_params", "snd_pcm_writei"], "unchained": ["link"]},
              {"ids": ["a", "b"], "versions": ["1", "1"], "symbols": ["snd_pcm_%s_with_a_long_name" % n for n in range(8)], "unchained": ["a", "b"]}]
        issues = [{"number": 1, "title": "Catalog: skip and usb hook the same calls (snd_pcm_writei)", "state": "CLOSED"}]   # reviewed
        got = catalog_issues.plan_overlaps(ov, issues)
        self.assertEqual([t for t, _ in got][:1], ["Catalog: link and usb hook the same calls (snd_pcm_hw_params, snd_pcm_writei)"])
        self.assertTrue(got[1][0].endswith("snd_pcm_3_with_a_long_name, 4 more)"), got[1][0])
        self.assertIn("- `snd_pcm_hw_params`", got[0][1])
        self.assertIn("`link` shows no sign of doing that", got[0][1])
        self.assertEqual(catalog_issues.plan([], [{"number": 2, "title": got[0][0], "state": "OPEN"}]), ([], [], []))   # not closed by the problems plan

    P = "Catalog: a release failed validation"

    def test_one_issue_per_plugin_for_its_failing_releases(self):
        pr = [{"id": "a", "tag": "v1", "error": "x"}, {"id": "a", "tag": "v1", "error": "y"}, {"id": "a", "tag": "v2", "error": "z"},
              {"id": "b", "tag": None, "error": "404"}]
        got, close, upd = catalog_issues.plan(pr, [], {"a": "alice"})
        self.assertEqual([t for t, _ in got], [self.P, "Catalog: b cannot be read"])
        self.assertIn("- **v1**: x; y", got[0][1]); self.assertIn("- **v2**: z", got[0][1])
        self.assertIn("cc @alice", got[0][1]); self.assertIn("<!-- catalog-tags: v1 v2 -->", got[0][1])
        self.assertEqual((close, upd), ([], []))

    def test_a_new_failing_release_updates_the_open_issue(self):
        issues = [{"number": 5, "title": self.P, "state": "OPEN", "body": "<!-- catalog-tags: v1 -->"},
                  {"number": 6, "title": self.P, "state": "OPEN", "body": ""}]
        got, close, upd = catalog_issues.plan([{"id": "a", "tag": "v2", "error": "found 0"}], issues)
        self.assertEqual(got, [])
        self.assertEqual([(n, c) for n, _, c in upd], [(5, "Now failing: v2.")])
        self.assertIn("<!-- catalog-tags: v2 -->", upd[0][1]); self.assertNotIn("cc @", upd[0][1])
        self.assertEqual(close, [(6, "Duplicate of #5.")])
        same = catalog_issues.plan([{"id": "a", "tag": "v1", "error": "x"}], issues[:1])   # nothing new: no edit
        self.assertEqual(same, ([], [], []))

    def test_a_closed_issue_is_final_for_the_tags_it_covered(self):
        issues = [{"number": 1, "title": self.P, "state": "CLOSED", "body": "<!-- catalog-tags: v1 -->"},
                  {"number": 2, "title": self.T % "v2", "state": "CLOSED"}]   # legacy per-tag issue, closed
        self.assertEqual(catalog_issues.plan([{"id": "a", "tag": "v1", "error": "x"}, {"id": "a", "tag": "v2", "error": "y"}], issues),
                         ([], [], []))
        got, _, _ = catalog_issues.plan([{"id": "a", "tag": "v3", "error": "z"}], issues)   # a new tag: a new issue
        self.assertEqual([t for t, _ in got], [self.P])

    def test_superseded_fixed_legacy_and_unreadable(self):
        pr = [{"id": "a", "tag": "v1", "error": "x", "superseded": True},
              {"id": "d", "tag": "v4", "error": "y"},
              {"id": "c", "tag": None, "error": "cannot list releases: 502", "unreadable": True}]
        issues = [{"number": n, "title": t, "state": "OPEN"} for n, t in [
            (10, self.P),                                  # a: only a superseded failure left: closed as history
            (11, "Catalog: e release failed validation"),  # e: nothing reported: closed
            (12, "Catalog: d v3 failed validation"),       # legacy per-tag issue of a still-failing plugin: replaced
            (14, "Catalog: c release failed validation"),  # c could not be read: left alone
            (15, "Catalog: add a plugin please")]]         # not one of ours
        got, close, upd = catalog_issues.plan(pr, issues)
        self.assertEqual([t for t, _ in got], ["Catalog: d release failed validation", "Catalog: c cannot be read"])
        self.assertEqual([n for n, _ in close], [10, 11, 12])
        self.assertIn("newer release", close[0][1]); self.assertIn("one issue per plugin", close[2][1])
        self.assertEqual(upd, [])

    def test_transient_problem_opens_nothing_and_keeps_its_open_issue(self):
        pr = [{"id": "a", "tag": None, "transient": True, "error": "tested.json not read (HTTP Error 503): kept 2 published test results"},
              {"id": "b", "tag": None, "transient": True, "unreadable": True, "error": "cannot list releases: HTTP Error 502"},
              {"id": "c", "tag": None, "error": "tested.json ignored: Expecting value"}]
        issues = [{"number": 1, "title": "Catalog: a cannot be read", "state": "OPEN"},
                  {"number": 2, "title": "Catalog: b release failed validation", "state": "OPEN"}]
        got, close, upd = catalog_issues.plan(pr, issues)
        self.assertEqual([t for t, _ in got], ["Catalog: c cannot be read"])
        self.assertEqual((close, upd), ([], []))
        self.assertIn("could not read part of this plugin's data", got[0][1])

    def test_cannot_be_read_reopens(self):
        pr = [{"id": "b", "tag": None, "error": "cannot list releases: 502", "unreadable": True}]
        got, close, _ = catalog_issues.plan(pr, [{"number": 2, "title": "Catalog: b cannot be read", "state": "CLOSED"}])
        self.assertEqual([t for t, _ in got], ["Catalog: b cannot be read"])
        self.assertEqual(close, [])

    def test_asset_hint_names_the_assets_a_pattern_and_a_renamed_repo(self):
        rel = {"tag_name": "v1.7.0", "url": "https://api.github.com/repos/o/NEW-NAME/releases/1",
               "assets": [{"name": n} for n in ("NEW-1.7.0-mpc-armv7.zip", "NEW-1.7.0-mpc-aarch64.zip", "notes.txt")]}
        h = catalog_build.asset_hint({"repo": "o/old-name"}, rel)
        self.assertIn("the release has NEW-1.7.0-mpc-aarch64.zip, NEW-1.7.0-mpc-armv7.zip", h)
        self.assertIn('"asset_pattern": "NEW-*-mpc-armv7.zip" would match it', h)
        self.assertIn('the repo now answers as o/NEW-NAME: update "repo"', h)
        self.assertEqual(catalog_build.asset_hint({"repo": "o/r"}, {"tag_name": "v1", "url": "https://api.github.com/repos/o/r/releases/1"}),
                         " (the release has no .zip assets)")



import catalog_site  # noqa: E402


class SiteTest(unittest.TestCase):
    def test_render_embeds_catalog_safely(self):
        cat = {"schema": 1, "generated": "x", "plugins": [{"id": "a", "name": "A </script><b>", "versions": []}]}
        html = catalog_site.render(cat)
        self.assertNotIn("/*CATALOG_JSON*/", html)
        data = html.split('<script id="data" type="application/json">')[1].split("</script>")[0]
        self.assertEqual(json.loads(data), cat)   # round-trips, and the embedded "</script>" can't end the block

    def test_atom_feed_skips_yanked_and_escapes(self):
        v = lambda ver, y: {"version": ver, "date": "2026-09-2%s" % ver[0], "url": "https://x/a?b=1&c=2", "yanked": y, "channel": "stable"}
        cat = {"schema": 1, "generated": "g", "plugins": [{"id": "a", "name": "A <&>", "author": "Z", "summary": "s",
                                                         "versions": [v("2.0", False), v("1.0", True)]}]}
        import xml.dom.minidom
        doc = xml.dom.minidom.parseString(catalog_site.atom(cat, "https://e.io/x/"))
        self.assertEqual(len(doc.getElementsByTagName("entry")), 1)
        self.assertIn("A <&>", doc.getElementsByTagName("title")[1].firstChild.data)

    def test_plugin_feed(self):
        """feed/<id>.xml: one plugin's releases, newest first, no yanked ones, a beta marked, text escaped, ids shared with feed.xml."""
        import xml.dom.minidom
        v = lambda ver, date, y=False, ch="stable", notes="": {"version": ver, "date": date, "url": "https://x/%s?a=1&b=2" % ver, "yanked": y, "channel": ch, "notes": notes}
        p = {"id": "a", "name": "A <&>", "author": "Z", "summary": "s", "versions": [v("1.0.0", "2026-10-01"), v("1.2.0", "2026-10-20", notes="Fixes  the\nclick <b>noise</b>"),
                                                                                       v("1.1.0", "2026-10-10", y=True), v("1.3.0-b", "2026-10-25", ch="beta")]}
        doc = xml.dom.minidom.parseString(catalog_site.plugin_atom(p, "https://e.io/x/"))
        entries = doc.getElementsByTagName("entry")
        titles = [e.getElementsByTagName("title")[0].firstChild.data for e in entries]
        self.assertEqual(titles, ["A <&> 1.3.0-b (beta)", "A <&> 1.2.0", "A <&> 1.0.0"])          # newest first, the yanked 1.1.0 is gone
        ids = [e.getElementsByTagName("id")[0].firstChild.data for e in entries]
        self.assertEqual(ids[1], "tag:mpc-vst-catalog,2026:a@1.2.0")
        cat = {"schema": 1, "generated": "g", "plugins": [p]}
        main = xml.dom.minidom.parseString(catalog_site.atom(cat, "https://e.io/x/"))
        self.assertEqual({e.getElementsByTagName("id")[0].firstChild.data for e in main.getElementsByTagName("entry")}, set(ids))   # same ids as feed.xml
        self.assertEqual(entries[1].getElementsByTagName("summary")[0].firstChild.data, "Fixes the click <b>noise</b>")        # notes: one line, escaped text
        self.assertIn('rel="self" href="https://e.io/x/feed/a.xml"', catalog_site.plugin_atom(p, "https://e.io/x/"))
        self.assertEqual(xml.dom.minidom.parseString(catalog_site.plugin_atom(dict(p, versions=[]))).getElementsByTagName("entry").length, 0)   # no release yet: an empty feed
        many = dict(p, versions=[v("1.%d.0" % i, "2026-09-%02d" % (i % 28 + 1)) for i in range(40)])
        self.assertEqual(len(xml.dom.minidom.parseString(catalog_site.plugin_atom(many)).getElementsByTagName("entry")), 30)

    def test_collection_feed(self):
        import xml.dom.minidom
        cat = self.collection_catalog()
        c = cat["collections"][0]; members = [p for p in cat["plugins"] if p.get("collection") == "pack"]
        doc = xml.dom.minidom.parseString(catalog_site.collection_atom(c, members, "https://e.io/x/"))
        titles = [e.getElementsByTagName("title")[0].firstChild.data for e in doc.getElementsByTagName("entry")]
        self.assertTrue(all(t.startswith("Pack <&>") or t.startswith("Member 3") for t in titles), titles)   # only this collection's releases, none of Solo's
        self.assertNotIn("Solo 1.0.0", " ".join(titles))
        self.assertTrue(any("2 plugins updated" in t for t in titles), titles)                              # same-day releases are one entry, as in feed.xml
        self.assertIn('rel="self" href="https://e.io/x/feed/c/pack.xml"', catalog_site.collection_atom(c, members, "https://e.io/x/"))
        self.assertEqual(doc.getElementsByTagName("title")[0].firstChild.data, "Pack <&>: releases")

    def test_share_page_advertises_its_feed(self):
        html = catalog_site.share_page({"id": "a-b", "name": "A <b>", "author": "Z", "summary": "s"})
        self.assertIn('<link rel="alternate" type="application/atom+xml" title="A &lt;b&gt;: releases" href="../feed/a-b.xml">', html)

    def collection_catalog(self):
        v = lambda ver, date, ch="stable": {"version": ver, "date": date, "url": "https://x/%s.zip" % ver, "yanked": False, "channel": ch}
        m = lambda i, vers, col="pack": {"id": "m%d" % i, "name": "Member %d" % i, "author": "Z", "summary": "s%d" % i, "kind": "effect",
                                        "collection": col, "versions": vers}
        return {"schema": 1, "generated": "g", "plugins": [
            m(1, [v("2.0.0", "2026-10-30"), v("1.0.0", "2026-10-01")]), m(2, [v("2.0.0", "2026-10-30"), v("1.0.0", "2026-10-01")]),
            m(3, [v("1.1.0", "2026-10-30"), v("1.2.0-b", "2026-10-30", "beta"), v("1.0.0", "2026-10-02")]),
            {"id": "solo", "name": "Solo", "author": "Y", "summary": "s", "versions": [v("1.0.0", "2026-10-30")]}],
            "collections": [{"id": "pack", "title": "Pack <&>", "author": "Z", "repo": "z/pack", "summary": "p", "members": ["m1", "m2", "m3"]}]}

    def test_atom_feed_one_entry_per_collection_release(self):
        import xml.dom.minidom
        doc = xml.dom.minidom.parseString(catalog_site.atom(self.collection_catalog(), "https://e.io/x/"))
        entries = {e.getElementsByTagName("id")[0].firstChild.data: e for e in doc.getElementsByTagName("entry")}
        self.assertEqual(sorted(entries), sorted(["tag:mpc-vst-catalog,2026:c/pack@2026-10-30", "tag:mpc-vst-catalog,2026:m3@1.2.0-b",
                                                  "tag:mpc-vst-catalog,2026:c/pack@2026-10-01", "tag:mpc-vst-catalog,2026:m3@1.0.0",
                                                  "tag:mpc-vst-catalog,2026:solo@1.0.0"]))
        e = entries["tag:mpc-vst-catalog,2026:c/pack@2026-10-30"]
        title = e.getElementsByTagName("title")[0].firstChild.data
        self.assertEqual(title, "Pack <&>: 3 plugins updated")   # mixed versions: no version in the title
        self.assertEqual(e.getElementsByTagName("summary")[0].firstChild.data, "Member 1 2.0.0, Member 2 2.0.0, Member 3 1.1.0")
        self.assertEqual(e.getElementsByTagName("link")[0].getAttribute("href"), "https://e.io/x/p/c/pack.html")
        same = entries["tag:mpc-vst-catalog,2026:c/pack@2026-10-01"].getElementsByTagName("title")[0].firstChild.data
        self.assertEqual(same, "Pack <&> 1.0.0: 2 plugins updated")
        # a one-member "collection release" is that member's own entry (m3's beta and its 1.0.0 above)
        self.assertEqual(entries["tag:mpc-vst-catalog,2026:m3@1.2.0-b"].getElementsByTagName("title")[0].firstChild.data, "Member 3 1.2.0-b (beta)")
        # without a base URL the link is the repo's releases page; without collections[] every member is its own entry
        doc = xml.dom.minidom.parseString(catalog_site.atom(self.collection_catalog()))
        self.assertIn("https://github.com/z/pack/releases", [l.getAttribute("href") for l in doc.getElementsByTagName("link")])
        cat = self.collection_catalog()
        del cat["collections"]
        self.assertEqual(len(xml.dom.minidom.parseString(catalog_site.atom(cat)).getElementsByTagName("entry")), 8)

    def test_collection_share_pages(self):
        cat = self.collection_catalog()
        col = cat["collections"][0]
        page = catalog_site.share_page(cat["plugins"][0], col)
        self.assertIn('Part of <a href="c/pack.html">Pack &lt;&amp;&gt;</a>', page)
        self.assertNotIn("Part of", catalog_site.share_page(cat["plugins"][3]))
        page = catalog_site.collection_page(col, cat["plugins"][:3])
        self.assertIn('location.replace("../../index.html#c=pack")', page)
        self.assertIn('<h2>Effects (3)</h2>', page)
        self.assertIn('<a href="../m2.html">Member 2</a>', page)
        self.assertIn('content="Pack &lt;&amp;&gt; by Z"', page)

    def test_registry_style_and_source_available(self):
        e = dict(BuildTest.ENTRY, license="MAME license")
        self.assertTrue(catalog_build.check_entry(e))
        self.assertEqual(catalog_build.check_entry(dict(e, source_available=True, style="sampler-rompler", tags=["rompler", "vintage"])), [])
        self.assertTrue(any("catalog/styles.json" in x for x in catalog_build.check_entry(dict(BuildTest.ENTRY, style="rompler"))))   # not on the fixed list
        self.assertEqual(catalog_build.check_entry(dict(BuildTest.ENTRY, kind="effect", style="reverb")), [])
        self.assertTrue(catalog_build.check_entry(dict(BuildTest.ENTRY, kind="effect", style="polysynth")))   # an instrument style on an effect
        self.assertTrue(catalog_build.check_entry(dict(BuildTest.ENTRY, style="Bad Style")))

    def test_registry_license_expression(self):
        for lic in ("MIT AND Apache-2.0", "(MIT OR Apache-2.0) AND GPL-3.0-only"):
            self.assertEqual(catalog_build.check_entry(dict(BuildTest.ENTRY, license=lic)), [], lic)
        for lic in ("MIT AND MAME license", "MIT AND", "AND MIT", "MIT WITH Apache-2.0", "MIT Apache-2.0"):
            self.assertTrue(catalog_build.check_entry(dict(BuildTest.ENTRY, license=lic)), lic)

    def test_registry_tip_line(self):
        """The optional "tip" line: a known tip-jar https link, validated, and carried into catalog.json."""
        for good in ("https://ko-fi.com/someone", "https://www.buymeacoffee.com/someone", "https://github.com/sponsors/someone", "https://liberapay.com/someone"):
            self.assertEqual(catalog_build.check_entry(dict(BuildTest.ENTRY, tip=good)), [], good)
        for bad in ("http://ko-fi.com/x", "https://ko-fi.com.evil.example/x", "https://evil.example/ko-fi.com/x", "https://ko-fi.com/a b", "javascript:alert(1)", "", 7):
            self.assertTrue(catalog_build.check_entry(dict(BuildTest.ENTRY, tip=bad)), repr(bad))

    def test_registry_youtube_line(self):
        """The optional "youtube" line: a youtube.com or youtu.be https link, validated, and carried into catalog.json."""
        for good in ("https://www.youtube.com/watch?v=abc123", "https://youtu.be/abc123", "https://youtube.com/playlist?list=PL1", "https://m.youtube.com/watch?v=x1"):
            self.assertEqual(catalog_build.check_entry(dict(BuildTest.ENTRY, youtube=good)), [], good)
        for bad in ("http://youtu.be/abc123", "https://evil.example/youtube.com/x", "https://youtube.com.evil.example/x", "https://youtu.be/ a b",
                    "javascript:alert(1)", "https://www.youtube.com/watch?v=" + "a" * 300, "", 7, None):
            self.assertTrue(catalog_build.check_entry(dict(BuildTest.ENTRY, youtube=bad)), repr(bad))

    def test_registry_role_midi_only_on_an_instrument(self):
        ok = dict(BuildTest.ENTRY, kind="instrument", role="midi", style="generative")
        self.assertEqual(catalog_build.check_entry(ok), [])
        self.assertTrue(catalog_build.check_entry(dict(ok, role="synth")))
        self.assertTrue(catalog_build.check_entry(dict(ok, kind="effect")))


import catalog_md  # noqa: E402


class PagesTest(unittest.TestCase):
    def test_markdown_subset_and_escaping(self):
        html = catalog_md.render("# T <b>\n\ntext with `a<b` and **bold** [x](https://e.io/a?b=1&c=2) [bad](javascript:alert(1))\n\n"
                                 "- one\n  wrapped\n- two\n\n1. a\n2. b\n\n```\n<x> & y\n```\n\n> note\n\n| h1 | h2 |\n|---|---|\n| a | b |\n")
        self.assertIn('<h1 id="t">T &lt;b&gt;</h1>', html)
        self.assertIn("<code>a&lt;b</code>", html)
        self.assertIn("<strong>bold</strong>", html)
        self.assertIn('<a href="https://e.io/a?b=1&amp;c=2">x</a>', html)
        self.assertNotIn('href="javascript', html)
        self.assertIn("<li>one wrapped</li>", html)
        self.assertIn("<ol><li>a</li><li>b</li></ol>", html)
        self.assertIn("<pre><code>&lt;x&gt; &amp; y</code></pre>", html)
        self.assertIn("<blockquote>", html)
        self.assertIn("<th>h1</th>", html)
        self.assertNotIn("<b>", html)

    def test_install_page_is_for_installing_and_the_build_page_for_building(self):
        pages = catalog_site.load_pages(os.path.join(HERE, "..", "catalog", "pages"))
        by = {p["slug"]: p for p in pages}
        inst = catalog_site.render_page(by["install"], pages)
        build = catalog_site.render_page(by["build"], pages)
        # building (Docker, git, WSL, the build-yourself steps) lives on the Build page only
        self.assertIn('id="plugins-you-build-yourself"', build)
        self.assertIn("on <strong>your computer</strong>", build)
        for needle in ("Install Docker", "Install git and Python 3", "docker run --rm hello-world"):
            self.assertIn(needle, build)
            self.assertNotIn(needle, inst)
        self.assertNotIn('id="plugins-you-build-yourself"', inst)
        self.assertIn('href="build.html#plugins-you-build-yourself"', inst)   # a pointer, not the steps
        self.assertIn('id="with-termius-click-instead-of-type"', inst)
        self.assertIn('id="mpc-os-3-11-or-later"', inst)
        self.assertIn('id="mpc-os-3-10-1"', inst)
        self.assertIn('id="mpc-os-3-9-1-or-earlier"', inst)
        self.assertIn('id="the-desktop-installer-app"', inst)
        self.assertNotIn("setup.html", inst + build)
        idx = catalog_site.render({"schema": 1, "generated": "x", "plugins": []}, pages)
        self.assertIn("Run this on your computer (needs Docker), not on the device.", idx)
        self.assertIn('build.html#plugins-you-build-yourself', idx)
        self.assertNotIn("setup.html", idx)

    def test_old_page_addresses_redirect(self):
        self.assertEqual(catalog_site.MOVED_PAGES["setup.html"], "build.html")
        html = catalog_site.redirect_page("build.html")
        self.assertIn('http-equiv="refresh" content="0; url=build.html"', html)
        self.assertIn('<a href="build.html">build.html</a>', html)

    def test_install_panel_gets_only_valid_hashes_and_ids_are_not_markup(self):
        good = "a" * 64
        html = catalog_site.render({"schema": 1, "generated": "x", "plugins": []}, (), {"mpc-store.sh": good, "sync.sh": "</script><b>", "x": 5})
        self.assertIn('{"mpc-store.sh": "%s"}' % good, html)
        self.assertNotIn("</script><b>", html)
        self.assertIn('id="inst"', html)
        self.assertEqual(html.count("/*STORE_JSON*/"), 0)

    def test_collapsible_sections(self):
        html = catalog_md.render("Intro\n\n::: details By hand <b>x</b>\nStep **one** `a<b`\n\n```\nssh root@x\n```\n:::\n\nAfter")
        self.assertIn('<details class="fold" id="by-hand-x"><summary>By hand &lt;b&gt;x&lt;/b&gt;</summary>', html)
        self.assertIn("<strong>one</strong>", html)
        self.assertIn("<pre><code>ssh root@x</code></pre>", html)
        self.assertNotIn("<b>", html)
        self.assertTrue(html.index("</details>") < html.index("After"))
        self.assertEqual(html.count("<details"), 1)

    def test_images(self):
        html = catalog_md.render('![A "shot" <x>](img/a-1.png)\n\n![b](https://e.io/b.webp)\n\n![c](javascript:alert(1))\n\n![d](../secret.png)\n\nx ![e](img/e.png) inline')
        self.assertIn('<figure class="shot"><img src="img/a-1.png" alt="A &quot;shot&quot; &lt;x&gt;" loading="lazy"></figure>', html)
        self.assertIn('<img src="https://e.io/b.webp"', html)
        self.assertNotIn('="javascript', html)
        self.assertEqual(html.count("<img"), 2)

    def test_folds(self):
        html = catalog_md.render("intro\n\n::: folds\n\n## A b\n\nx\n\n## C\n\ny")
        self.assertIn('<p>intro</p>', html)
        self.assertIn('<details class="fold sec" id="a-b"><summary><h2>A b</h2></summary>', html)
        self.assertEqual(html.count("<details"), 2)
        self.assertNotIn("<details", catalog_md.render("## A\n\nx"))

    def test_install_guide(self):
        self.assertIn('<div id="guide" class="guide" hidden></div>', catalog_md.render("x\n\n::: guide\n\ny"))
        pages = catalog_site.load_pages(os.path.join(HERE, "..", "catalog", "pages"))
        html = catalog_site.render_page(next(p for p in pages if p["slug"] == "install"), pages)
        self.assertEqual(html.count('id="guide"'), 1)
        self.assertNotIn("/*GUIDE_JS*/", html)
        js = open(os.path.join(HERE, "catalog_site", "guide.js")).read()
        self.assertNotIn("innerHTML", js)
        ids = set(re.findall(r'id="([^"]+)"', html))
        for a in re.findall(r'"#([a-z0-9-]+)"', js):  # every link the guide gives lands on the page
            self.assertIn(a, ids)

    def test_repo_pages_render_with_nav(self):
        pages = catalog_site.load_pages(os.path.join(HERE, "..", "catalog", "pages"))
        self.assertGreaterEqual(len(pages), 3)
        self.assertEqual([p["slug"] for p in pages], ["plugin-manager", "install", "faq", "build", "workflow", "support", "privacy"])
        for p in pages:
            html = catalog_site.render_page(p, pages)
            if not p.get("hidden"): self.assertIn('aria-current="page"', html)   # a hidden page (Privacy) has no menu entry, only a footer link
            for marker in ("/*NAV*/", "/*TITLE*/", "/*DESC*/", "/*BODY*/", "/*SITE_CSS*/"):
                self.assertNotIn(marker, html)
        idx = catalog_site.render({"schema": 1, "generated": "x", "plugins": []}, pages)
        for p in pages:
            self.assertIn('href="%s.html"' % p["slug"], idx)
        tiles = re.findall(r'<a href="([a-z-]+)\.html"><b>', idx.split('class="pagelist"')[1].split("</div>")[0])
        self.assertNotIn("workflow", tiles)   # tile: false keeps the menu entry only
        self.assertNotIn("support", tiles)
        self.assertIn("plugin-manager", tiles)
        self.assertNotIn("/*NAV*/", idx)

class SupportGoalTest(unittest.TestCase):
    def test_lede_false_drops_the_summary_line_only(self):
        page = {"slug": "x", "title": "T", "nav": "T", "summary": "Card text", "body": "Hello", "hidden": False, "lede": False}
        html = catalog_site.render_page(page, [page])
        self.assertNotIn('class="lede"', html)
        self.assertIn("Card text", html)   # the summary still feeds the meta description
        page["lede"] = True
        self.assertIn('class="lede"', catalog_site.render_page(page, [page]))

    def _goal(self, data, today):
        import tempfile
        f = os.path.join(tempfile.mkdtemp(), "support.json")
        json.dump(dict({"currency": "AU$", "goal": 40, "url": "https://ko-fi.com/x"}, **data), open(f, "w"))
        return catalog_site.support_goal(f, today=datetime.date(*today))

    def test_goal_percent_chip_and_card(self):
        g = self._goal({"months": {"2027-05": 10}}, (2027, 5, 20))
        self.assertEqual((g["month"], g["pct"], g["left"]), ("May 2027", 25, 30))
        card = catalog_site.goal_card_html(g)
        self.assertIn("AU$10</b> of AU$40", card)
        self.assertIn("AU$30 still needed", card)
        self.assertIn('href="https://ko-fi.com/x"', card)
        g = self._goal({"months": {"2027-05": 90}}, (2027, 5, 20))
        self.assertEqual((g["pct"], g["left"]), (225, 0))
        self.assertIn('style="width:100%"', catalog_site.goal_card_html(g))   # over the goal: the bar stops at full
        import tempfile
        self.assertIsNone(catalog_site.support_goal(os.path.join(tempfile.mkdtemp(), "none.json")))

    def test_rolls_over_with_the_date_and_warns_without_an_entry(self):
        import contextlib, io
        data = {"yearly_goal": 480, "months": {"2026-12": 50, "2027-01": 40, "2027-02": 10}}
        g = self._goal(data, (2026, 12, 31))
        self.assertEqual((g["month"], g["raised"], g["yearly"]["raised"], g["yearly"]["span"]), ("December 2026", 50, 50, "Dec 2026 \u2013 Nov 2027"))
        g = self._goal(data, (2027, 2, 1))   # the 12-month span runs on from the first month logged: January adds to it
        self.assertEqual((g["month"], g["raised"], g["yearly"]["raised"], g["yearly"]["show"]), ("February 2027", 10, 100, False))
        g = self._goal(data, (2027, 12, 1))   # the span after: restarts at 0
        self.assertEqual((g["yearly"]["raised"], g["yearly"]["span"]), (0, "Dec 2027 \u2013 Nov 2028"))
        err = io.StringIO()
        with contextlib.redirect_stderr(err):
            g = self._goal(data, (2027, 3, 1))
        self.assertEqual(g["raised"], 0)
        self.assertIn("no entry for 2027-03", err.getvalue())
        with self.assertRaises(SystemExit):
            self._goal({"months": {"2027-5": 1}}, (2027, 5, 1))

    def test_yearly_bar_only_once_monthly_goal_is_met(self):
        data = {"yearly_goal": 480, "months": {"2026-12": 50, "2027-01": 10}}
        self.assertNotIn("sc-year", catalog_site.goal_card_html(self._goal(data, (2027, 1, 10))))
        g = self._goal(data, (2026, 12, 31))
        self.assertEqual((g["yearly"]["pct"], g["yearly"]["left"]), (10, 430))
        card = catalog_site.goal_card_html(g)
        self.assertIn("AU$50</b> of AU$480 yearly goal", card)
        self.assertIn("Dec 2026 \u2013 Nov 2027 &middot; AU$430 still needed", card)
        self.assertIn("Monthly goal reached</small>", card)
        self.assertNotIn("for 2026", card)
        import unittest.mock as m
        def nav(goal):
            with m.patch.object(catalog_site, "support_goal", return_value=goal):
                return catalog_site.nav_html([{"slug": "support", "nav": "Support"}], "index")
        self.assertIn("&#10003; Month &middot; Year 10%", nav(g))
        self.assertIn("Month 20%", nav(self._goal({"yearly_goal": 480, "months": {"2027-01": 8}}, (2027, 1, 10))))

class FakeTags:
    """GitHub stand-in for build-yourself entries: tags, files per tag, releases, dates."""
    def __init__(self, tags=None, files=(), releases=None, tested=None):
        self.tags, self.files, self.releases, self._tested = tags or {}, set(files), releases or {}, tested or {}

    def list_tags(self, repo):
        if repo not in self.tags:
            raise RuntimeError("404 Not Found")
        return [{"name": n, "sha": "sha-" + n} for n in self.tags[repo]]

    def list_releases(self, repo):
        return self.releases.get(repo, [])

    def file_exists(self, repo, path, ref):
        return (repo, ref, path) in self.files

    def tag_date(self, repo, sha):
        return "2026-09-2" + str(len(sha) % 10)

    def tested(self, repo):
        return self._tested.get(repo, [])


BY_ENTRY = {
    "id": "fw-synth", "name": "Firmware Synth", "author": "A", "repo": "acme/fw-synth", "kind": "instrument", "license": "AGPL-3.0-only",
    "summary": "s", "style": "polysynth", "tags": ["emulation", "user-roms"], "distribution": "build-yourself",
    "requires_user_files": [{"name": "OS.syx", "description": "Your own OS file."}],
    "build": {"command": "release/build.sh <OS.syx> [-d <ip>]", "script": "release/build.sh", "docs_url": "https://github.com/acme/fw-synth/blob/{tag}/README.md", "needs": ["Docker"]},
    "components": [{"id": "fw-one", "name": "FW One", "kind": "instrument", "uid": "FwOn"}, {"id": "fw-fx", "name": "FW FX", "kind": "effect", "uid": "FwFx"}],
}


class BuildYourselfTest(Base):
    def entry(self, **kw):
        e = json.loads(json.dumps(BY_ENTRY))
        e.update(kw)
        return e

    def test_registry_accepts_a_valid_entry(self):
        self.assertEqual(catalog_build.check_entry(self.entry(), "x/fw-synth.json"), [])

    def test_registry_guardrails(self):
        bad = {
            "no user files": self.entry(requires_user_files=[]),
            "user file without description": self.entry(requires_user_files=[{"name": "x"}]),
            "no build": {k: v for k, v in self.entry().items() if k != "build"},
            "script outside the repo": self.entry(build=dict(BY_ENTRY["build"], script="../x.sh", command="../x.sh")),
            "absolute script": self.entry(build=dict(BY_ENTRY["build"], script="/x.sh", command="/x.sh")),
            "command does not run the script": self.entry(build=dict(BY_ENTRY["build"], command="make")),
            "http docs url": self.entry(build=dict(BY_ENTRY["build"], docs_url="http://x.io")),
            "not an open license": self.entry(license="MAME license"),
            "source_available is not enough": self.entry(license="MAME license", source_available=True),
            "asset_pattern makes no sense": self.entry(asset_pattern="*.zip"),
            "bad component": self.entry(components=[{"id": "Bad Id", "name": "x", "kind": "instrument"}]),
            "bad component uid": self.entry(components=[{"id": "a", "name": "x", "kind": "instrument", "uid": "toolong"}]),
            "duplicate component": self.entry(components=[{"id": "a", "name": "x", "kind": "instrument"}, {"id": "a", "name": "y", "kind": "effect"}]),
            "unknown distribution": self.entry(distribution="download"),
            "builds not a list": self.entry(build=dict(BY_ENTRY["build"], builds="aarch64")),
            "builds empty": self.entry(build=dict(BY_ENTRY["build"], builds=[])),
            "builds unknown arch": self.entry(build=dict(BY_ENTRY["build"], builds=["armv7", "x86"])),
            "builds repeated": self.entry(build=dict(BY_ENTRY["build"], builds=["armv7", "armv7"])),
        }
        for why, e in bad.items():
            self.assertTrue(catalog_build.check_entry(e, "x/fw-synth.json"), why)

    def test_builds_decide_whether_a_gen2_test_counts(self):
        gh = FakeTags(tags={"acme/fw-synth": ["v1.0.0"]},
                      files={("acme/fw-synth", "v1.0.0", "release/build.sh"), ("acme/fw-synth", "v1.0.0", "LICENSE")},
                      tested={"acme/fw-synth": [{"version": "1.0.0", "device": "MPC Live III (Gen2)", "firmware": "3.10.1", "date": "2026-11-22"}]})
        def run(**build):
            e = self.entry(build=dict(BY_ENTRY["build"], **build))
            self.assertEqual(catalog_build.check_entry(e, "x/fw-synth.json"), [])
            cat, _ = catalog_build.build([e], gh, os.path.join(self.tmp, "c"), set())
            return cat["plugins"][0]
        p = run()   # no builds: Gen1 only, as before; the Gen2 test does not count
        self.assertNotIn("gen2", p["versions"][0])
        self.assertEqual((p["tier"], p["verified_on"]), ("listed", []))
        self.assertIn("tested", p["bar_missing"])
        p = run(builds=["armv7", "aarch64"])
        self.assertTrue(p["versions"][0]["gen2"])
        self.assertNotIn("gen2_only", p["versions"][0])
        self.assertEqual((p["tier"], p["verified_on"]), ("verified", ["gen2"]))
        self.assertNotIn("tested-gen2", p["bar_missing"])
        self.assertIn("tested", p["bar_missing"])   # the bar still asks for the generation not yet tested
        p = run(builds=["aarch64"])
        self.assertTrue(p["versions"][0]["gen2"] and p["versions"][0]["gen2_only"])
        self.assertEqual(p["verified_on"], ["gen2"])

    def test_release_entries_cannot_carry_build_fields(self):
        e = dict(BuildTest.ENTRY, requires_user_files=BY_ENTRY["requires_user_files"])
        self.assertTrue(catalog_build.check_entry(e, "x/test-synth.json"))
        self.assertEqual(catalog_build.check_entry(dict(BuildTest.ENTRY, distribution="release"), "x/test-synth.json"), [])
        self.assertEqual(catalog_build.check_entry(BuildTest.ENTRY, "x/test-synth.json"), [])   # default distribution

    def test_component_ids_are_unique_across_the_registry(self):
        d = os.path.join(self.tmp, "reg")
        os.makedirs(d)
        a, b = self.entry(), self.entry(id="other", repo="acme/other")
        for e in (a, b):
            json.dump(e, open(os.path.join(d, e["id"] + ".json"), "w"))
        entries, problems = catalog_build.load_registry(d)
        self.assertEqual([e["id"] for e in entries], ["fw-synth"])
        self.assertTrue(any("component id" in m for _, m in problems))

    def test_versions_come_from_tags_and_need_the_script(self):
        e = self.entry()
        before = json.dumps(e, sort_keys=True)
        gh = FakeTags(tags={"acme/fw-synth": ["v0.9.0", "v0.9.1", "v1.0.0-rc1", "nightly"]},
                      files={("acme/fw-synth", "v0.9.1", "release/build.sh"), ("acme/fw-synth", "v0.9.1", "LICENSE"),
                             ("acme/fw-synth", "v0.9.0", "LICENSE")},
                      tested={"acme/fw-synth": [{"version": "0.9.1", "device": "Akai Force", "firmware": "3.9.1", "date": "2026-09-29"}]})
        cat, problems = catalog_build.build([e], gh, os.path.join(self.tmp, "c"), set())
        p = cat["plugins"][0]
        self.assertEqual([v["version"] for v in p["versions"]], ["0.9.1"])   # v0.9.0 has no script; rc and nightly are ignored
        self.assertEqual(p["latest"], "0.9.1")
        self.assertEqual(p["distribution"], "build-yourself")
        v = p["versions"][0]
        self.assertEqual((v["tag"], v["source_url"], v["tested"]), ("v0.9.1", "https://github.com/acme/fw-synth/tree/v0.9.1", [{"device": "Akai Force", "firmware": "3.9.1", "date": "2026-09-29"}]))
        for k in ("url", "sha256", "size", "param_compat", "manifest"):
            self.assertNotIn(k, v)   # nothing is published: no download, checksum or zip manifest
        self.assertEqual(v["warnings"], [])   # this tag has a LICENSE file
        self.assertEqual([c["id"] for c in p["components"]], ["fw-one", "fw-fx"])
        self.assertEqual(problems, [])   # the old tag v0.9.0 without the script is skipped quietly, not reported
        self.assertEqual(json.dumps(e, sort_keys=True), before)   # the registry entry is not mutated

    def test_shared_repo_scopes_build_yourself_and_release_tests(self):
        good = self.build("1.0.0", extra=("--repo", "acme/fw-synth"))

        class Mixed(FakeTags):
            def download(self, asset, dest):
                shutil.copy(good, dest)

        rel = BuildTest.rel(self, "v1.0.0", 1)
        records = [{"id": "fw-synth", "version": "1.0.0", "device": "Force", "firmware": "3.9.1.2", "date": "2026-10-14"},
                   {"id": "test-synth", "version": "1.0.0", "device": "MPC Live II", "firmware": "3.9.1", "date": "2026-10-13"},
                   {"version": "1.0.0", "device": "MPC One"}]
        gh = Mixed(tags={"acme/fw-synth": ["v1.0.0"]},
                   files={("acme/fw-synth", "v1.0.0", "release/build.sh"), ("acme/fw-synth", "v1.0.0", "LICENSE")},
                   releases={"acme/fw-synth": [rel]}, tested={"acme/fw-synth": records})
        entries = [self.entry(), dict(BuildTest.ENTRY, repo="acme/fw-synth", asset_pattern="x-mpc-armv7.zip")]
        cat, problems = catalog_build.build(entries, gh, os.path.join(self.tmp, "shared"), set())
        self.assertTrue(all("LICENCE RISK" in p["error"] for p in problems), problems)
        plugins = {p["id"]: p for p in cat["plugins"]}
        for row in records[:2]:
            p = plugins[row["id"]]
            self.assertEqual(p["versions"][0]["tested"], [{k: row[k] for k in ("device", "firmware", "date")}])
            self.assertEqual(p["tier"], "verified")
        gh._tested["acme/fw-synth"] = [records[-1]]
        cat, _ = catalog_build.build(entries, gh, os.path.join(self.tmp, "unscoped"), set())
        for p in cat["plugins"]:
            self.assertEqual(p["tier"], "listed")
            self.assertEqual(p["versions"][0]["tested"], [])

    def test_explicit_build_yourself_test_ids_do_not_fall_back_to_legacy_matching(self):
        gh = FakeTags(tags={"acme/fw-synth": ["v1.0.0"]},
                      files={("acme/fw-synth", "v1.0.0", "release/build.sh"), ("acme/fw-synth", "v1.0.0", "LICENSE")})
        for ident in ("fw-synth", "other-synth", "", None):
            with self.subTest(id=ident):
                gh._tested["acme/fw-synth"] = [{"id": ident, "version": "1.0.0", "device": "Force"}]
                cat, problems = catalog_build.build([self.entry()], gh, os.path.join(self.tmp, "single"), set())
                p = cat["plugins"][0]
                self.assertEqual(problems, [])
                self.assertEqual(p["tier"], "verified" if ident == "fw-synth" else "listed")
                self.assertEqual(len(p["versions"][0]["tested"]), int(ident == "fw-synth"))

    def test_only_the_newest_tag_missing_the_script_is_reported(self):
        files = {("acme/fw-synth", "v0.9.0", "release/build.sh"), ("acme/fw-synth", "v0.9.0", "LICENSE")}
        gh = FakeTags(tags={"acme/fw-synth": ["v0.9.0", "v0.9.1"]}, files=files)   # the newest tag lacks the script
        cat, problems = catalog_build.build([self.entry()], gh, os.path.join(self.tmp, "c"), set())
        self.assertEqual([v["version"] for v in cat["plugins"][0]["versions"]], ["0.9.0"])
        self.assertEqual([(x["tag"], "does not exist at this tag" in x["error"]) for x in problems], [("v0.9.1", True)])

    def test_license_file_missing_is_a_warning_on_the_version(self):
        gh = FakeTags(tags={"acme/fw-synth": ["v0.1.0"]}, files={("acme/fw-synth", "v0.1.0", "release/build.sh")})
        cat, problems = catalog_build.build([self.entry()], gh, os.path.join(self.tmp, "c"), set())
        self.assertEqual(cat["plugins"][0]["versions"][0]["warnings"], ["no LICENSE file at the root of this tag"])
        self.assertEqual(problems, [])

    def test_published_zip_is_reported_loudly_but_entry_stays(self):
        rel = {"tag_name": "v0.1.0", "draft": False, "assets": [{"id": 1, "name": "FW-0.1.0-mpc-armv7.zip", "browser_download_url": "https://x/z"}]}
        gh = FakeTags(tags={"acme/fw-synth": ["v0.1.0"]}, files={("acme/fw-synth", "v0.1.0", "release/build.sh")}, releases={"acme/fw-synth": [rel]})
        cat, problems = catalog_build.build([self.entry()], gh, os.path.join(self.tmp, "c"), set())
        self.assertEqual(cat["plugins"][0]["latest"], "0.1.0")
        self.assertEqual(len(problems), 1)
        self.assertIn("LICENCE RISK", problems[0]["error"])
        self.assertEqual(problems[0]["tag"], "v0.1.0")
        gh.releases["acme/fw-synth"][0]["draft"] = True   # a draft is not public
        self.assertEqual(catalog_build.build([self.entry()], gh, os.path.join(self.tmp, "c"), set())[1], [])

    def test_missing_repo_and_no_tags_are_reported(self):
        cat, problems = catalog_build.build([self.entry()], FakeTags(), os.path.join(self.tmp, "c"), set())
        self.assertEqual(cat["plugins"][0]["versions"], [])
        self.assertIsNone(cat["plugins"][0]["latest"])
        self.assertIn("cannot read the repo", problems[0]["error"])
        cat, problems = catalog_build.build([self.entry()], FakeTags(tags={"acme/fw-synth": ["nightly"]}), os.path.join(self.tmp, "c"), set())
        self.assertIn("no vX.Y.Z tag", problems[0]["error"])

    def test_yanked_tag_is_never_latest(self):
        gh = FakeTags(tags={"acme/fw-synth": ["v0.2.0", "v0.1.0"]},
                      files={("acme/fw-synth", t, "release/build.sh") for t in ("v0.2.0", "v0.1.0")} | {("acme/fw-synth", t, "LICENSE") for t in ("v0.2.0", "v0.1.0")})
        cat, _ = catalog_build.build([self.entry()], gh, os.path.join(self.tmp, "c"), {"fw-synth@0.2.0"})
        self.assertEqual(cat["plugins"][0]["latest"], "0.1.0")

    def test_release_entries_are_untouched_in_a_mixed_catalog(self):
        class Mixed(FakeTags):
            def download(self, asset, dest):
                shutil.copy(good, dest)
        good = self.build("1.0.0")
        rel = {"tag_name": "v1.0.0", "prerelease": False, "draft": False, "published_at": "2026-09-29T00:00:00Z", "body": "",
               "assets": [{"id": 1, "name": "x-mpc-armv7.zip", "browser_download_url": "https://x/x", "download_count": 3}]}
        gh = Mixed(tags={"acme/fw-synth": ["v0.1.0"]}, files={("acme/fw-synth", "v0.1.0", "release/build.sh")}, releases={"acme/test-synth": [rel]})
        cat, problems = catalog_build.build([BuildTest.ENTRY, self.entry()], gh, os.path.join(self.tmp, "c"), set())
        r = [p for p in cat["plugins"] if p["id"] == "test-synth"][0]
        self.assertEqual((r["distribution"], r["latest"], r["downloads"]), ("release", "1.0.0", 3))
        self.assertIn("sha256", r["versions"][0])
        self.assertIn("url", r["versions"][0])
        self.assertFalse([x for x in problems if x["id"] == "test-synth"])

    def test_site_shows_build_instructions_not_downloads(self):
        html = catalog_site.render({"schema": 1, "generated": "x", "plugins": []})
        self.assertIn("The result contains firmware-derived data: build it yourself, install it on your own devices only, never share it.", html)
        self.assertIn("How to build", html)
        cat = {"schema": 1, "generated": "x", "plugins": [{"id": "fw-synth", "name": "FW", "author": "A", "summary": "s", "versions": [
            {"version": "0.1.0", "tag": "v0.1.0", "date": "2026-09-29", "channel": "stable", "yanked": False, "source_url": "https://github.com/a/b/tree/v0.1.0"}]}]}
        self.assertIn("<link href=\"https://github.com/a/b/tree/v0.1.0\"/>", catalog_site.atom(cat))


SETTINGS_XML = """<?xml version="1.0" encoding="UTF-8"?>
<PROPERTIES>
  <VALUE name="SynthContentLocations" val="/sdcard/Synths"/>
  <VALUE name="pluginList-arm">
    <KNOWNPLUGINS>
      <PLUGIN name="Other" format="VST" manufacturer="x" version="1.0" file="/sdcard/vst/other.so" uid="6f746872" isInstrument="1"/>
      <PLUGIN name="Test Synth" format="VST" manufacturer="Acme" version="1.0" file="/sdcard/vst/test_synth.so" uid="1a2b3c4d" isInstrument="1"/>
    </KNOWNPLUGINS>
  </VALUE>
</PROPERTIES>
"""


class InstallerTest(Base):
    """Runs the generated install.sh / uninstall.sh against a copy of MPC.settings (device checks skipped)."""
    SKIN = "Acme - VST - Test Synth"

    def setUp(self):
        super().setUp()
        import xml.etree.ElementTree  # noqa: F401  (used by settings())
        packaged = os.path.join(self.tmp, "packaged_banks")   # data the package ships (an extra) and the user adds to (user data)
        os.makedirs(packaged)
        open(os.path.join(packaged, "shipped.syx"), "w").write("shipped")
        engine = os.path.join(self.tmp, "engine_bin")          # data the package ships that is not the user's
        os.makedirs(engine)
        open(os.path.join(engine, "tool"), "w").write("tool")
        z = self.build(extra=("--user-data", "roms", "--user-data", "banks", "--extra", packaged + ":banks", "--extra", engine + ":engine/bin"))
        self.pkg = os.path.join(self.tmp, "pkg")
        with zipfile.ZipFile(z) as zf:
            zf.extractall(self.pkg)
        self.top = os.path.join(self.pkg, os.listdir(self.pkg)[0])
        self.synths = os.path.join(self.tmp, "device", "Synths")
        self.legacy_root = os.path.join(self.tmp, "device", "root")
        self.settings_path = os.path.join(self.tmp, "MPC.settings")
        open(self.settings_path, "w").write(SETTINGS_XML)
        os.makedirs(os.path.join(self.legacy_root, "sdcard", "vst"))
        open(os.path.join(self.legacy_root, "sdcard", "vst", "test_synth.so"), "wb").write(b"old")

    def run_script(self, script, *args):
        self.ctl_log = os.path.join(self.tmp, "mpc_ctl.log")
        env = dict(os.environ, MPC_INSTALL_TEST="1", MPC_SETTINGS=self.settings_path, MPC_LEGACY_ROOT=self.legacy_root,
                   MPC_TEST_LOG=self.ctl_log)
        if os.environ.get("INSTALLER_TEST_PATH"):   # e.g. a folder of BusyBox applets, to imitate the device's userland
            env["PATH"] = os.environ["INSTALLER_TEST_PATH"]
        return subprocess.run(["sh", os.path.join(self.top, script), "-y", "-t", self.synths, *args], cwd=self.top, env=env,
                              capture_output=True, text=True)

    def entries(self):
        import xml.etree.ElementTree as ET
        root = ET.parse(self.settings_path).getroot()
        return {e.get("name"): e.get("file") for e in root.iter("PLUGIN")}

    def test_folder_name_with_an_apostrophe(self):
        """A vendor with an apostrophe (L'Cronx): install, update and uninstall all find the MPC.settings entry (#1816)."""
        self.MANUFACTURER, self.SKIN = "L'Acme", "L'Acme - VST - Test Synth"
        self.setUp()   # rebuild the package and the fake device with that folder name
        for _ in range(2):   # a fresh install, then an update over it
            r = self.run_script("install.sh")
            self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
            e = self.entries()
            self.assertEqual(e["Test Synth"], os.path.join(self.synths, self.SKIN, "test_synth.so"))
            self.assertEqual(len(e), 2)
        r = self.run_script("uninstall.sh")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertNotIn("Test Synth", self.entries())

    def test_folder_name_with_an_ampersand(self):
        """Found & Lost: the entry is stored as &amp;, and install, update and uninstall still find it (#1816)."""
        self.MANUFACTURER, self.SKIN = "A&B", "A&B - VST - Test Synth"
        self.setUp()
        for _ in range(2):
            r = self.run_script("install.sh")
            self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
            self.assertEqual(self.entries()["Test Synth"], os.path.join(self.synths, self.SKIN, "test_synth.so"))
            self.assertEqual(len(self.entries()), 2)
        self.assertIn("A&amp;B - VST", open(self.settings_path).read())
        r = self.run_script("uninstall.sh")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertNotIn("Test Synth", self.entries())

    def test_fresh_and_legacy_upgrade(self):
        r = self.run_script("install.sh")
        self.assertEqual(r.returncode, 0, r.stderr)
        folder = os.path.join(self.synths, self.SKIN)
        for f in ("test_synth.so", "plugin-meta.xml", "version.xml", os.path.join("Plugin Skins", "TUI.json")):
            self.assertTrue(os.path.exists(os.path.join(folder, f)), f)
        e = self.entries()
        self.assertEqual(e["Test Synth"], os.path.join(folder, "test_synth.so"))   # %payload-path% became the Synths folder
        self.assertEqual(e["Other"], "/sdcard/vst/other.so")                        # a neighbour is untouched
        self.assertEqual(len(e), 2)                                                 # replaced, not duplicated
        self.assertFalse(os.path.exists(os.path.join(self.legacy_root, "sdcard", "vst", "test_synth.so")))
        self.assertTrue([n for n in os.listdir(self.tmp) if n.startswith("MPC.settings.bak-")])

    def stubbed(self, name, body, *args):
        """install.sh with the command `name` replaced by a shell stub."""
        d = os.path.join(self.tmp, "stub-" + name); os.makedirs(d, exist_ok=True)
        with open(os.path.join(d, name), "w", newline="\n") as f:
            f.write("#!/bin/sh\n" + body + "\n")
        os.chmod(os.path.join(d, name), 0o755)
        saved = os.environ["PATH"]; os.environ["PATH"] = d + os.pathsep + saved
        try:
            return self.run_script("install.sh", *args)
        finally:
            os.environ["PATH"] = saved

    def leftovers(self):
        return [n for n in os.listdir(self.synths) if n.endswith((".new", ".old"))]

    def test_a_drive_without_room_is_refused_before_anything_changes(self):
        self.assertEqual(self.run_script("install.sh").returncode, 0)
        so = os.path.join(self.synths, self.SKIN, "test_synth.so"); open(so, "wb").write(b"the installed one")
        before = open(self.settings_path, "rb").read()
        r = self.stubbed("df", "echo 'Filesystem 1024-blocks Used Available Capacity Mounted'; echo 'x 100 99 1 99% /'")
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("not enough free space", r.stderr)
        self.assertEqual(open(so, "rb").read(), b"the installed one")
        self.assertEqual(open(self.settings_path, "rb").read(), before)
        self.assertEqual(self.leftovers(), [])
        self.assertEqual(open(self.ctl_log).read().split()[-2:], ["stop", "start"])   # MPC is started again

    def test_a_copy_that_fails_leaves_no_staged_folder(self):
        self.assertEqual(self.run_script("install.sh").returncode, 0)
        so = os.path.join(self.synths, self.SKIN, "test_synth.so"); open(so, "wb").write(b"the installed one")
        for args in ((), ("-n",)):   # on its own, and as a batch caller (the Plugin Manager) runs it
            r = self.stubbed("cp", 'for last; do :; done; mkdir -p "$last"; echo partial > "$last/partial"; echo "cp: No space left on device" >&2; exit 1', *args)
            self.assertNotEqual(r.returncode, 0, args)
            self.assertEqual(self.leftovers(), [], args)
            self.assertEqual(open(so, "rb").read(), b"the installed one")

    def with_locations(self, *locs):
        """MPC.settings with a real SynthContentLocations block, CRLF like the device's."""
        block = "".join("      <Location>%s</Location>\n" % loc for loc in locs)
        xml = SETTINGS_XML.replace('  <VALUE name="SynthContentLocations" val="/sdcard/Synths"/>\n',
                                   "  <VALUE name=\"SynthContentLocations\">\n    <SynthContentLocations>\n" + block +
                                   "    </SynthContentLocations>\n  </VALUE>\n")
        with open(self.settings_path, "w", newline="") as f:
            f.write(xml.replace("\n", "\r\n"))

    def test_warns_loudly_when_the_target_is_not_a_content_location(self):
        warn = "is not one of MPC's content locations"
        for locs, listed in ((["/usr/share/Akai/Content/Synths"], False),
                             ([self.synths + "-old"], False),    # a longer name that merely starts with the target
                             ([self.synths], True),
                             ([self.synths + "/"], True)):       # MPC accepts a trailing slash
            self.with_locations(*locs)
            r = self.run_script("install.sh")
            self.assertEqual(r.returncode, 0, r.stderr)            # warns, does not refuse: the plugin loads either way
            self.assertEqual(warn in r.stderr, not listed, (locs, r.stderr))

    def test_no_content_location_warning_for_a_vst2_plugins_folder(self):
        """MPC OS 3.10.1 loads plugins and their skins from <drive>/VST2 Plugins, which is never a content location."""
        self.with_locations("/usr/share/Akai/Content/Synths")
        vst2 = os.path.join(os.path.dirname(self.synths), "VST2 Plugins")
        r = self.run_script("install.sh", "-t", vst2)   # the last -t wins
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertNotIn("is not one of MPC's content locations", r.stderr)

    def legacy(self, *parts):
        return os.path.join(self.legacy_root, "sdcard", "vst", *parts)

    def test_legacy_user_files_are_moved_and_packaged_data_removed(self):
        os.makedirs(self.legacy("roms")); open(self.legacy("roms", "mine.rom"), "w").write("my rom")      # user data, only there
        os.makedirs(self.legacy("banks")); open(self.legacy("banks", "mine.syx"), "w").write("my bank")   # user data next to shipped data
        open(self.legacy("banks", "shipped.syx"), "w").write("old shipped")
        os.makedirs(self.legacy("engine", "bin")); open(self.legacy("engine", "bin", "tool"), "w").write("old tool")   # packaged data
        os.makedirs(self.legacy("unrelated")); open(self.legacy("unrelated", "x"), "w").write("keep")
        r = self.run_script("install.sh")
        self.assertEqual(r.returncode, 0, r.stderr)
        folder = os.path.join(self.synths, self.SKIN)
        self.assertEqual(open(os.path.join(folder, "roms", "mine.rom")).read(), "my rom")      # moved, not lost
        self.assertEqual(open(os.path.join(folder, "banks", "mine.syx")).read(), "my bank")    # merged over the shipped folder
        self.assertEqual(open(os.path.join(folder, "banks", "shipped.syx")).read(), "old shipped")
        self.assertEqual(open(os.path.join(folder, "engine", "bin", "tool")).read(), "tool")   # packaged data comes from the package
        self.assertFalse(os.path.exists(self.legacy("roms")))
        self.assertFalse(os.path.exists(self.legacy("banks")))
        self.assertFalse(os.path.exists(self.legacy("engine", "bin")))
        self.assertEqual(open(self.legacy("unrelated", "x")).read(), "keep")                   # anything else in /sdcard/vst stays
        self.assertFalse(os.path.exists(self.legacy("test_synth.so")))
        self.assertIn("moved your files", r.stdout)

    def test_legacy_data_is_left_alone_when_the_edit_fails(self):
        os.makedirs(self.legacy("roms")); open(self.legacy("roms", "mine.rom"), "w").write("my rom")
        open(self.settings_path, "w").write(SETTINGS_XML.replace("</PROPERTIES>", ""))
        self.assertNotEqual(self.run_script("install.sh").returncode, 0)
        self.assertEqual(open(self.legacy("roms", "mine.rom")).read(), "my rom")
        self.assertTrue(os.path.exists(self.legacy("test_synth.so")))

    def test_files_next_to_no_legacy_install_are_not_touched(self):
        os.remove(self.legacy("test_synth.so"))       # no old install of this plugin: /sdcard/vst/roms is not ours to move
        os.makedirs(self.legacy("roms")); open(self.legacy("roms", "x"), "w").write("other")
        self.assertEqual(self.run_script("install.sh").returncode, 0)
        self.assertEqual(open(self.legacy("roms", "x")).read(), "other")
        self.assertFalse(os.path.exists(os.path.join(self.synths, self.SKIN, "roms")))

    def test_second_run_keeps_what_the_first_moved(self):
        os.makedirs(self.legacy("roms")); open(self.legacy("roms", "mine.rom"), "w").write("my rom")
        self.assertEqual(self.run_script("install.sh").returncode, 0)
        self.assertEqual(self.run_script("install.sh").returncode, 0)
        self.assertEqual(open(os.path.join(self.synths, self.SKIN, "roms", "mine.rom")).read(), "my rom")

    def test_lost_exec_bits_and_symlinks_are_restored(self):
        eng = os.path.join(self.tmp, "eng2")
        os.makedirs(os.path.join(eng, "py", "bin"))
        for f in ("yt-dlp", os.path.join("py", "bin", "python3.11")):
            open(os.path.join(eng, f), "w").write("#!/bin/sh\n"); os.chmod(os.path.join(eng, f), 0o755)
        os.symlink("python3.11", os.path.join(eng, "py", "bin", "python3"))
        open(os.path.join(eng, "data.txt"), "w").write("plain")
        z = self.build(version="1.2.1", extra=("--extra", eng + ":engine/bin"))
        pkg = os.path.join(self.tmp, "pkg2")
        with zipfile.ZipFile(z) as zf:
            zf.extractall(pkg)   # like a Windows unzip: no exec bits, the symlink becomes a text file
        top = os.path.join(pkg, os.listdir(pkg)[0])
        eb = os.path.join(top, "portable", self.SKIN, "engine", "bin")
        self.assertFalse(os.path.islink(os.path.join(eb, "py", "bin", "python3")))
        self.assertFalse(os.access(os.path.join(eb, "yt-dlp"), os.X_OK))
        self.top = top
        r = self.run_script("install.sh")
        self.assertEqual(r.returncode, 0, r.stderr)
        ib = os.path.join(self.synths, self.SKIN, "engine", "bin")
        self.assertTrue(os.access(os.path.join(ib, "yt-dlp"), os.X_OK))
        self.assertTrue(os.access(os.path.join(ib, "py", "bin", "python3.11"), os.X_OK))
        self.assertEqual(os.readlink(os.path.join(ib, "py", "bin", "python3")), "python3.11")
        self.assertFalse(os.access(os.path.join(ib, "data.txt"), os.X_OK))

    def mpc_calls(self):
        return open(self.ctl_log).read().split() if os.path.exists(self.ctl_log) else []

    def test_install_and_uninstall_stop_and_start_mpc_once(self):
        self.assertEqual(self.run_script("install.sh").returncode, 0)
        self.assertEqual(self.mpc_calls(), ["stop", "start"])
        os.remove(self.ctl_log)
        self.assertEqual(self.run_script("uninstall.sh").returncode, 0)
        self.assertEqual(self.mpc_calls(), ["stop", "start"])

    def test_defer_flag_leaves_mpc_alone_for_a_batch(self):
        r = self.run_script("install.sh", "-n")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(self.mpc_calls(), [])                                   # the caller owns stop/start
        self.assertIn("Test Synth", self.entries())                              # but the install itself happened
        r = self.run_script("uninstall.sh", "-n")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(self.mpc_calls(), [])
        self.assertNotIn("Test Synth", self.entries())

    def test_a_failed_settings_edit_still_restarts_mpc_unless_deferred(self):
        open(self.settings_path, "w").write("not xml at all\n")                  # the edit finds nowhere to put the entry
        r = self.run_script("install.sh")
        self.assertNotEqual(r.returncode, 0)
        self.assertEqual(self.mpc_calls(), ["stop", "start"])                    # MPC is never left stopped
        os.remove(self.ctl_log)
        r = self.run_script("install.sh", "-n")
        self.assertNotEqual(r.returncode, 0)
        self.assertEqual(self.mpc_calls(), [])                                   # the batch caller decides what to do

    def test_reinstall_is_idempotent_and_keeps_user_files(self):
        self.assertEqual(self.run_script("install.sh").returncode, 0)
        rom = os.path.join(self.synths, self.SKIN, "roms", "mine.rom")
        os.makedirs(os.path.dirname(rom))
        open(rom, "w").write("user data")
        open(os.path.join(self.synths, self.SKIN, "stale.txt"), "w").write("not shipped")
        r = self.run_script("install.sh")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(open(rom).read(), "user data")                              # the user's files survive an upgrade
        self.assertFalse(os.path.exists(os.path.join(self.synths, self.SKIN, "stale.txt")))
        self.assertEqual(sorted(os.listdir(self.synths)), [self.SKIN])              # no .new/.old leftovers
        self.assertEqual(len(self.entries()), 2)

    def test_a_renamed_plugin_retires_its_old_folder_and_moves_the_user_data(self):
        """release.py --retire: the old folder of a renamed plugin (same uid) is removed, only if it is this plugin's, and its user data moves."""
        old, decoy = "Acme - VST - Old Name", "Acme - VST - Decoy"
        z = self.build(extra=("--user-data", "roms", "--retire", old, "--retire", decoy, "--retire", "Acme - VST - Absent"))
        pkg = os.path.join(self.tmp, "pkg2")
        with zipfile.ZipFile(z) as zf:
            zf.extractall(pkg)
        self.top = os.path.join(pkg, os.listdir(pkg)[0])
        for folder, pid in ((old, "test-synth"), (decoy, "someone-else")):
            d = os.path.join(self.synths, folder)
            os.makedirs(os.path.join(d, "roms"))
            open(os.path.join(d, "old.so"), "w").write("old")
            open(os.path.join(d, "roms", "mine.rom"), "w").write("my rom from " + folder)
            open(os.path.join(d, "mpc-plugin.json"), "w").write('{"id": "%s", "name": "x"}' % pid)
        r = self.run_script("install.sh")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertFalse(os.path.exists(os.path.join(self.synths, old)))                         # the old folder is gone
        self.assertEqual(open(os.path.join(self.synths, self.SKIN, "roms", "mine.rom")).read(), "my rom from " + old)   # its data moved
        self.assertTrue(os.path.exists(os.path.join(self.synths, decoy, "old.so")))             # another plugin's folder is left alone
        self.assertIn("left", r.stdout)
        self.assertEqual(self.run_script("install.sh").returncode, 0)                           # and a second run is fine
        self.assertEqual(len(self.entries()), 2)

    def test_case_only_retire_name_never_removes_the_new_folder(self):
        """A case-insensitive device volume can resolve the retired name to NEW."""
        old = "Acme - VST - test synth"
        z = self.build(extra=("--retire", old))
        pkg = os.path.join(self.tmp, "pkg-case-only")
        with zipfile.ZipFile(z) as zf:
            zf.extractall(pkg)
        self.top = os.path.join(pkg, os.listdir(pkg)[0])
        os.makedirs(self.synths)
        retired = os.path.join(self.synths, old)
        os.makedirs(retired)
        open(os.path.join(retired, "mpc-plugin.json"), "w").write('{"id": "test-synth"}')

        # GitHub's Linux runner is case-sensitive, so emulate the device's
        # case-insensitive volume by making stat report the same identity for
        # the retired and new paths.  The installer must then keep the retired
        # path instead of deleting the new install it resolves to on the device.
        fake_bin = os.path.join(self.tmp, "fake-bin")
        os.makedirs(fake_bin)
        fake_stat = os.path.join(fake_bin, "stat")
        open(fake_stat, "w").write("#!/bin/sh\nprintf '123:456\\n'\n")
        os.chmod(fake_stat, 0o755)
        old_test_path = os.environ.get("INSTALLER_TEST_PATH")
        os.environ["INSTALLER_TEST_PATH"] = fake_bin + os.pathsep + os.environ.get("PATH", "")
        try:
            r = self.run_script("install.sh")
        finally:
            if old_test_path is None:
                os.environ.pop("INSTALLER_TEST_PATH", None)
            else:
                os.environ["INSTALLER_TEST_PATH"] = old_test_path
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertTrue(os.path.exists(os.path.join(self.synths, self.SKIN)))
        self.assertTrue(os.path.isdir(retired))
        self.assertIn("resolves to the new plugin folder", r.stdout)

    def test_case_only_retire_name_is_safe_when_stat_is_unavailable(self):
        """The case-only protection still works on a device without stat."""
        old = "Acme - VST - test synth"
        z = self.build(extra=("--retire", old))
        pkg = os.path.join(self.tmp, "pkg-case-only-no-stat")
        with zipfile.ZipFile(z) as zf:
            zf.extractall(pkg)
        self.top = os.path.join(pkg, os.listdir(pkg)[0])
        os.makedirs(self.synths)
        retired = os.path.join(self.synths, old)
        os.makedirs(retired)
        open(os.path.join(retired, "mpc-plugin.json"), "w").write('{"id": "test-synth"}')

        # GitHub's Linux runner is case-sensitive.  Make stat unavailable to
        # exercise the conservative fallback used on a minimal device shell.
        fake_bin = os.path.join(self.tmp, "fake-bin")
        os.makedirs(fake_bin)
        fake_stat = os.path.join(fake_bin, "stat")
        open(fake_stat, "w").write("#!/bin/sh\nexit 127\n")
        os.chmod(fake_stat, 0o755)
        old_test_path = os.environ.get("INSTALLER_TEST_PATH")
        os.environ["INSTALLER_TEST_PATH"] = fake_bin + os.pathsep + os.environ.get("PATH", "")
        try:
            r = self.run_script("install.sh")
        finally:
            if old_test_path is None:
                os.environ.pop("INSTALLER_TEST_PATH", None)
            else:
                os.environ["INSTALLER_TEST_PATH"] = old_test_path
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertTrue(os.path.exists(os.path.join(self.synths, self.SKIN)))
        self.assertTrue(os.path.isdir(retired))
        self.assertIn("resolves to the new plugin folder", r.stdout)

    def test_asset_name_keeps_the_zip_names_after_a_rename(self):
        """release.py --asset-name: the zips keep their old file-name stem (the folder and plugin name are the new ones)."""
        self.build(extra=("--asset-name", "Old-Name"))   # build() returns the default name; the zip is under the given stem
        z = os.path.join(self.tmp, "dist", "Old-Name-1.2.0-mpc-armv7.zip")
        self.assertTrue(os.path.isfile(z), os.listdir(os.path.join(self.tmp, "dist")))
        names = zipfile.ZipFile(z).namelist()
        self.assertTrue(all(n.startswith("Old-Name-1.2.0/") for n in names), names[:3])
        self.assertIn("Old-Name-1.2.0/portable/Acme - VST - Test Synth/mpc-plugin.json", names)
        for bad in ("Old Name", "-x", "a--b", "a/b"):
            with self.assertRaises(Exception):
                self.build(extra=("--asset-name", bad))

    def test_retire_refuses_a_bad_folder_name(self):
        for bad in ("../x", "Acme - VST - A:B", "NoVst", "Acme - VST - $(x)"):
            with self.assertRaises(Exception):
                self.build(extra=("--retire", bad))

    def test_uninstall_removes_entry_and_folder_but_keeps_user_files(self):
        self.assertEqual(self.run_script("install.sh").returncode, 0)
        rom = os.path.join(self.synths, self.SKIN, "roms", "mine.rom")
        os.makedirs(os.path.dirname(rom))
        open(rom, "w").write("user data")
        r = self.run_script("uninstall.sh")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(list(self.entries()), ["Other"])
        self.assertEqual(open(rom).read(), "user data")
        self.assertFalse(os.path.exists(os.path.join(self.synths, self.SKIN, "test_synth.so")))

    def test_uninstall_leaves_only_the_user_data_folders(self):
        self.assertEqual(self.run_script("install.sh").returncode, 0)
        self.assertEqual(self.run_script("uninstall.sh").returncode, 0)
        # "banks" is user data that the package also ships (kept whole); nothing else of the plugin stays
        self.assertEqual(os.listdir(self.synths), [self.SKIN])
        self.assertEqual(os.listdir(os.path.join(self.synths, self.SKIN)), ["banks"])

    def run_uninstall_without_t(self, drives):
        """uninstall.sh as INSTALL.md gives it (no -t), with the drives it searches named by the test."""
        env = dict(os.environ, MPC_INSTALL_TEST="1", MPC_SETTINGS=self.settings_path, MPC_LEGACY_ROOT=self.legacy_root,
                   MPC_TEST_LOG=os.path.join(self.tmp, "mpc_ctl.log"), MPC_TEST_DRIVES=" ".join(drives))
        if os.environ.get("INSTALLER_TEST_PATH"):
            env["PATH"] = os.environ["INSTALLER_TEST_PATH"]
        return subprocess.run(["sh", os.path.join(self.top, "uninstall.sh"), "-y"], cwd=self.top, env=env, capture_output=True, text=True)

    def test_uninstall_without_t_finds_the_vst2_plugins_folder(self):
        """MPC OS 3.10.1+: install.sh picks <drive>/VST2 Plugins by itself, so uninstall.sh has to look there too (issue #1037)."""
        drive = os.path.join(self.tmp, "device", "storage")
        vst2 = os.path.join(drive, "VST2 Plugins")
        self.assertEqual(self.run_script("install.sh", "-t", vst2).returncode, 0)   # the last -t wins
        rom = os.path.join(vst2, self.SKIN, "roms", "mine.rom")
        os.makedirs(os.path.dirname(rom))
        open(rom, "w").write("user data")
        r = self.run_uninstall_without_t([os.path.join(self.tmp, "device", "nvme"), drive])   # the first drive does not exist
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("using " + vst2, r.stdout)
        self.assertEqual(list(self.entries()), ["Other"])
        self.assertEqual(open(rom).read(), "user data")
        self.assertEqual(sorted(os.listdir(os.path.join(vst2, self.SKIN))), ["banks", "roms"])   # only the user data folders stay

    def external_drive(self, name="SSD", opts="rw,nosuid,nodev,noexec,relatime", vst2_internal=False, skin_on_external=False):
        """A device whose internal drives (MPC_TEST_DRIVES) and mounted /media drives (MPC_TEST_MEDIA, MPC_MOUNTS) are folders
        under tmp. Returns (env for the scripts, the external drive's VST2 Plugins folder, the internal one)."""
        dev = os.path.join(self.tmp, "device")
        internal = [os.path.join(dev, "nvme"), os.path.join(dev, "sdcard")]   # nvme does not exist, as on a Gen1
        os.makedirs(internal[1], exist_ok=True)
        media = os.path.join(self.tmp, "media")
        ext = os.path.join(media, name)
        akai = os.path.join(media, "az01-internal-sd")                         # Akai's own mount: never a candidate
        for d in (os.path.join(ext, "VST2 Plugins"), os.path.join(akai, "VST2 Plugins")):
            os.makedirs(d, exist_ok=True)
        if vst2_internal:
            os.makedirs(os.path.join(internal[1], "VST2 Plugins"), exist_ok=True)
        if skin_on_external:
            os.makedirs(os.path.join(ext, "VST2 Plugins", self.SKIN), exist_ok=True)
        mounts = os.path.join(self.tmp, "mounts")
        with open(mounts, "w") as f:
            f.write("/dev/root / ext4 rw 0 0\n")
            f.write("/dev/mmcblk0p7 %s ext4 rw 0 0\n" % akai.replace(" ", "\\040"))
            f.write("/dev/sda2 %s exfat %s 0 0\n" % (ext.replace(" ", "\\040"), opts))
        env = dict(MPC_TEST_DRIVES=" ".join(internal), MPC_TEST_MEDIA=media, MPC_MOUNTS=mounts, MPC_TEST_OSV="3.10.1.12")
        return env, os.path.join(ext, "VST2 Plugins"), os.path.join(internal[1], "VST2 Plugins")

    def run_without_t(self, script, env_extra, path=None):
        env = dict(os.environ, MPC_INSTALL_TEST="1", MPC_SETTINGS=self.settings_path, MPC_LEGACY_ROOT=self.legacy_root,
                   MPC_TEST_LOG=os.path.join(self.tmp, "mpc_ctl.log"), **env_extra)
        if path or os.environ.get("INSTALLER_TEST_PATH"):
            env["PATH"] = path or os.environ["INSTALLER_TEST_PATH"]
        return subprocess.run(["sh", os.path.join(self.top, script), "-y"], cwd=self.top, env=env, capture_output=True, text=True)

    def test_install_finds_vst2_plugins_on_an_external_drive(self):
        """MPC OS 3.10.1, VST2 Plugins only on an external SSD (an MPC Key 61, 2026-11-26): before, the installer looked only on the
        internal drives and fell back to /sdcard/Synths, a registration 3.10.1's browser does not list."""
        env, ext_vst2, _ = self.external_drive()
        r = self.run_without_t("install.sh", env)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("using " + ext_vst2, r.stdout)
        self.assertTrue(os.path.isfile(os.path.join(ext_vst2, self.SKIN, "test_synth.so")))
        self.assertFalse(os.path.exists(os.path.join(self.tmp, "media", "az01-internal-sd", "VST2 Plugins", self.SKIN)))
        self.assertNotIn("noexec", r.stdout + r.stderr)   # MPC OS 3.10.1 remounts the drive exec for VST2 Plugins

    def test_install_handles_an_external_drive_name_with_spaces(self):
        env, ext_vst2, _ = self.external_drive(name="SSD - Force")   # /proc/mounts writes the spaces as \040
        r = self.run_without_t("install.sh", env)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertTrue(os.path.isfile(os.path.join(ext_vst2, self.SKIN, "test_synth.so")), r.stdout)

    def test_an_empty_vst2_plugins_does_not_win_over_one_with_plugins(self):
        """mpc-vst-plugins #1640: a Gen1 (MPC Live II) had an empty "VST2 Plugins" on /media/az01-internal, listed before /sdcard, which
        held the device's plugins: the installer chose the empty one and MPC did not load the plugin from there."""
        dev = os.path.join(self.tmp, "device")
        first, second = os.path.join(dev, "az01-internal"), os.path.join(dev, "sdcard")
        os.makedirs(os.path.join(first, "VST2 Plugins"))
        os.makedirs(os.path.join(second, "VST2 Plugins", "acme - VST - Other"))
        mounts = os.path.join(self.tmp, "mounts")
        with open(mounts, "w") as f:
            f.write("/dev/root / ext4 rw 0 0\n")
        env = dict(MPC_TEST_DRIVES=first + " " + second, MPC_TEST_MEDIA=os.path.join(self.tmp, "media"),
                   MPC_MOUNTS=mounts, MPC_TEST_OSV="3.10.1.12")
        r = self.run_without_t("install.sh", env)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("using " + os.path.join(second, "VST2 Plugins"), r.stdout)
        self.assertTrue(os.path.isfile(os.path.join(second, "VST2 Plugins", self.SKIN, "test_synth.so")))
        self.assertEqual(os.listdir(os.path.join(first, "VST2 Plugins")), [])

    def test_internal_vst2_plugins_comes_before_an_external_one(self):
        env, ext_vst2, int_vst2 = self.external_drive(vst2_internal=True)
        r = self.run_without_t("install.sh", env)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("using " + int_vst2, r.stdout)
        self.assertFalse(os.path.exists(os.path.join(ext_vst2, self.SKIN)))

    def test_an_installed_copy_on_an_external_drive_is_updated_there(self):
        env, ext_vst2, int_vst2 = self.external_drive(vst2_internal=True, skin_on_external=True)
        r = self.run_without_t("install.sh", env)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("using " + ext_vst2, r.stdout)                          # not a second copy on the internal drive
        self.assertFalse(os.path.exists(os.path.join(int_vst2, self.SKIN)))

    def test_noexec_warning_still_shown_for_a_synths_folder(self):
        mounts = os.path.join(self.tmp, "mounts")
        os.makedirs(self.synths, exist_ok=True)
        with open(mounts, "w") as f:
            f.write("/dev/sda1 %s exfat rw,noexec 0 0\n" % os.path.dirname(self.synths))
        env = dict(os.environ, MPC_INSTALL_TEST="1", MPC_SETTINGS=self.settings_path, MPC_LEGACY_ROOT=self.legacy_root,
                   MPC_TEST_LOG=os.path.join(self.tmp, "mpc_ctl.log"), MPC_MOUNTS=mounts)
        r = subprocess.run(["sh", os.path.join(self.top, "install.sh"), "-y", "-t", self.synths], cwd=self.top, env=env,
                           capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("noexec mount", r.stdout)
        vst2 = os.path.join(os.path.dirname(self.synths), "VST2 Plugins")    # the same drive, the VST2 Plugins folder: no warning
        r = subprocess.run(["sh", os.path.join(self.top, "install.sh"), "-y", "-t", vst2], cwd=self.top, env=env,
                           capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertNotIn("noexec", r.stdout)

    def fake_cp(self, line, rc):
        """A cp that copies, then (for cp -a) complains with `line` and exits `rc` (an exFAT drive's ownership noise, or a real error)."""
        d = os.path.join(self.tmp, "fakebin")
        os.makedirs(d, exist_ok=True)
        real = shutil.which("cp")
        with open(os.path.join(d, "cp"), "w") as f:
            # only cp -a preserves ownership: a plain cp (the MPC.settings backup) copies quietly, as on the device
            f.write("#!/bin/sh\n%s \"$@\" || exit $?\n[ \"$1\" = -a ] || exit 0\necho \"%s\" >&2\nexit %d\n" % (real, line, rc))
        os.chmod(os.path.join(d, "cp"), 0o755)
        return d + os.pathsep + (os.environ.get("INSTALLER_TEST_PATH") or os.environ["PATH"])

    def test_copy_hides_exfat_ownership_noise_but_not_real_errors(self):
        env, ext_vst2, _ = self.external_drive()
        for rc in (0, 1):   # BusyBox carries on (0); GNU cp exits 1 for the same complaint
            path = self.fake_cp("cp: can't preserve ownership of 'x': Operation not permitted", rc)
            r = self.run_without_t("install.sh", env, path=path)
            self.assertEqual(r.returncode, 0, r.stderr)
            self.assertNotIn("preserve ownership", r.stderr)
            self.assertTrue(os.path.isfile(os.path.join(ext_vst2, self.SKIN, "test_synth.so")))
        path = self.fake_cp("cp: write error: No space left on device", 1)
        r = self.run_without_t("install.sh", env, path=path)
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("No space left on device", r.stderr)

    def test_a_cp_that_fails_without_a_message_stops_the_install_and_keeps_user_files(self):
        """A cp killed part-way (137, or a failure with nothing printed) is a failed copy: it must not count as the exFAT noise, or
        the half-filled folder replaces the install and the user's own files go with the old one."""
        env, ext_vst2, _ = self.external_drive()
        self.assertEqual(self.run_without_t("install.sh", env).returncode, 0)
        rom = os.path.join(ext_vst2, self.SKIN, "roms", "mine.bin")
        os.makedirs(os.path.dirname(rom), exist_ok=True)
        open(rom, "w").write("user data")
        d = os.path.join(self.tmp, "killbin")
        os.makedirs(d, exist_ok=True)
        real = shutil.which("cp")
        for line, rc in (("", 137), ("", 1), ("cp: can't preserve ownership of 'x': Operation not permitted", 137)):
            with open(os.path.join(d, "cp"), "w") as f:   # only the copy of the user's roms/ folder fails
                f.write('#!/bin/sh\ncase "$1:$2" in -a:*/roms) %sexit %d ;; esac\nexec %s "$@"\n'
                        % ('echo "%s" >&2; ' % line if line else "", rc, real))
            os.chmod(os.path.join(d, "cp"), 0o755)
            r = self.run_without_t("install.sh", env, path=d + os.pathsep + (os.environ.get("INSTALLER_TEST_PATH") or os.environ["PATH"]))
            self.assertNotEqual(r.returncode, 0, (line, rc, r.stdout))
            self.assertNotIn("Done.", r.stdout)
            self.assertEqual(open(rom).read(), "user data", (line, rc))

    def test_uninstall_finds_a_copy_on_an_external_drive(self):
        env, ext_vst2, _ = self.external_drive()
        self.assertEqual(self.run_without_t("install.sh", env).returncode, 0)
        open(self.settings_path, "w").write(SETTINGS_XML)   # no plugin-list entry left to point at the folder
        r = self.run_without_t("uninstall.sh", env)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("using " + ext_vst2, r.stdout)
        self.assertFalse(os.path.exists(os.path.join(ext_vst2, self.SKIN, "test_synth.so")))

    def test_uninstall_says_so_when_it_finds_no_folder(self):
        vst2 = os.path.join(self.tmp, "device", "storage", "VST2 Plugins")
        self.assertEqual(self.run_script("install.sh", "-t", vst2).returncode, 0)
        r = self.run_script("uninstall.sh")   # -t names the Synths folder, where this plugin is not
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(list(self.entries()), ["Other"])
        self.assertIn("no plugin folder at " + os.path.join(self.synths, self.SKIN), r.stdout)
        self.assertTrue(os.path.isdir(os.path.join(vst2, self.SKIN)))
        r = self.run_uninstall_without_t([os.path.join(self.tmp, "device", "storage")])   # found: no note
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertNotIn("no plugin folder", r.stdout)

    def sample_device(self, locations=(), mounts=()):
        """MPC.settings as an MPC Sample names it ("MPC Sample.settings"), and a mounts file for the scripts (MPC_MOUNTS)."""
        d = os.path.join(self.tmp, "Settings", "MPC Sample")
        os.makedirs(d, exist_ok=True)
        self.settings_path = os.path.join(d, "MPC Sample.settings")
        self.with_locations(*locations)
        self.mounts = os.path.join(self.tmp, "mounts")
        open(self.mounts, "w").write("".join("/dev/x %s exfat rw,noexec 0 0\n" % m.replace(" ", "\\040") for m in ("/", "/data") + tuple(mounts)))

    def run_default(self, script, *args):
        """The script with no -t, on the device sample_device() made."""
        env = dict(os.environ, MPC_INSTALL_TEST="1", MPC_SETTINGS=self.settings_path, MPC_LEGACY_ROOT=self.legacy_root,
                   MPC_TEST_LOG=os.path.join(self.tmp, "mpc_ctl.log"), MPC_MOUNTS=self.mounts)
        return subprocess.run(["sh", os.path.join(self.top, script), "-y", *args], cwd=self.top, env=env, capture_output=True, text=True)

    @unittest.skipIf(hasattr(os, "geteuid") and os.geteuid() == 0, "as root the install really writes into /media/<card>/Synths on this "
                     "machine (card paths must be under /media); CI runs as a normal user, where the copy is refused after the folder is chosen")
    def test_on_an_mpc_sample_no_t_means_the_sd_card(self):
        """The MPC Sample has a read-only root: without -t the installer takes its card's Synths folder (the one MPC lists, on a card
        that is mounted), never /sdcard/Synths, and says when no card is in."""
        self.sample_device(["/usr/share/x/Synths", "/media/OLD CARD/Synths", "/media/MY CARD/Synths"], ["/media/MY CARD", "/media/az01-internal"])
        r = self.run_default("install.sh")
        self.assertIn("using /media/MY CARD/Synths (the MPC Sample's SD card)", r.stdout)
        self.assertNotIn("/sdcard/Synths", r.stdout + r.stderr)   # never the internal Synths folder (removing an old /sdcard/vst copy is fine)
        self.sample_device([], ["/media/SD2"])           # MPC has not listed it yet: the mounted card
        self.assertIn("using /media/SD2/Synths", self.run_default("install.sh").stdout)
        self.sample_device(["/media/MPCSD/Synths"], [])  # no card in
        r = self.run_default("install.sh")
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("no SD card found", r.stderr)

    def test_on_an_mpc_sample_the_messages_are_for_the_sample(self):
        self.assertIn("from the plugin browser", self.run_script("install.sh").stdout)   # any other MPC: as it was
        self.sample_device([self.synths])
        r = self.run_script("install.sh")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("with the RACK addin", r.stdout)
        self.assertNotIn("from the plugin browser", r.stdout)

    def test_uninstall_without_t_removes_the_folder_where_the_plugin_is(self):
        """uninstall.sh with no -t finds the folder its plugin-list entry names (by uid), not only /sdcard/Synths."""
        for sample in (False, True):
            if sample: self.sample_device([self.synths])
            self.assertEqual(self.run_script("install.sh").returncode, 0)
            folder = os.path.join(self.synths, self.SKIN)
            self.assertTrue(os.path.isdir(folder))
            r = self.run_default("uninstall.sh") if sample else subprocess.run(
                ["sh", os.path.join(self.top, "uninstall.sh"), "-y"], cwd=self.top, capture_output=True, text=True,
                env=dict(os.environ, MPC_INSTALL_TEST="1", MPC_SETTINGS=self.settings_path, MPC_LEGACY_ROOT=self.legacy_root))
            self.assertEqual(r.returncode, 0, r.stderr)
            self.assertIn("using %s (where Test Synth is installed)" % self.synths, r.stdout)
            self.assertFalse(os.path.exists(os.path.join(folder, "test_synth.so")), sample)
            self.assertNotIn("Test Synth", self.entries())

    def test_refuses_unsafe_target_and_missing_settings(self):
        r = self.run_script("install.sh", "-t", "/tmp/a&b")
        self.assertNotEqual(r.returncode, 0)
        os.remove(self.settings_path)
        self.assertNotEqual(self.run_script("install.sh").returncode, 0)

    def test_settings_untouched_when_the_edit_would_break_it(self):
        broken = SETTINGS_XML.replace("</PROPERTIES>", "")   # not valid XML to begin with: the check must refuse to replace it
        open(self.settings_path, "w").write(broken)
        r = self.run_script("install.sh")
        self.assertNotEqual(r.returncode, 0)
        self.assertEqual(open(self.settings_path).read(), broken)




class SyncTest(Base):
    """tools/release/sync.sh: the plugin list follows the plugin folders (device checks skipped, MPC.settings is a copy)."""
    SKIN = "Acme - VST - Test Synth"
    ONLY_OTHER = SETTINGS_XML.replace(
        '      <PLUGIN name="Test Synth" format="VST" manufacturer="Acme" version="1.0" file="/sdcard/vst/test_synth.so" uid="1a2b3c4d" isInstrument="1"/>\n', "")

    def setUp(self):
        super().setUp()
        z = self.build()
        pkg = os.path.join(self.tmp, "pkg")
        with zipfile.ZipFile(z) as zf:
            zf.extractall(pkg)
        self.top = os.path.join(pkg, os.listdir(pkg)[0])
        self.synths = os.path.join(self.tmp, "device", "Synths")
        os.makedirs(self.synths)
        shutil.copytree(os.path.join(self.top, "portable", self.SKIN), os.path.join(self.synths, self.SKIN))
        self.settings_path = os.path.join(self.tmp, "MPC.settings")
        self.log = os.path.join(self.tmp, "mpc_ctl.log")
        self.settings(self.ONLY_OTHER)

    def settings(self, text):
        open(self.settings_path, "w").write(text)

    def sync(self, *args, roots=None):
        env = dict(os.environ, MPC_INSTALL_TEST="1", MPC_SETTINGS=self.settings_path, MPC_TEST_LOG=self.log)
        if os.environ.get("INSTALLER_TEST_PATH"):
            env["PATH"] = os.environ["INSTALLER_TEST_PATH"]
        cmd = ["sh", os.path.join(HERE, "release", "sync.sh"), "-y", *args]
        for r in (roots or [self.synths]):
            cmd += ["-t", r]
        return subprocess.run(cmd, env=env, capture_output=True, text=True)

    def entries(self):
        import xml.etree.ElementTree as ET
        return {e.get("name"): e.get("file") for e in ET.parse(self.settings_path).getroot().iter("PLUGIN")}

    def calls(self):
        return open(self.log).read().split() if os.path.exists(self.log) else []

    def test_registers_an_unregistered_folder_and_touches_nothing_else(self):
        r = self.sync()
        self.assertEqual(r.returncode, 0, r.stderr)
        e = self.entries()
        self.assertEqual(e["Test Synth"], os.path.join(self.synths, self.SKIN, "test_synth.so"))
        self.assertEqual(e["Other"], "/sdcard/vst/other.so")                     # not in a Synths folder: left alone
        self.assertEqual(self.calls(), ["stop", "start"])
        self.assertTrue([n for n in os.listdir(self.tmp) if n.startswith("MPC.settings.bak-sync-")])

    def test_second_run_does_nothing_and_does_not_restart_mpc(self):
        self.assertEqual(self.sync().returncode, 0)
        before = open(self.settings_path).read()
        os.remove(self.log)
        r = self.sync()
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("Nothing to do", r.stdout)
        self.assertEqual(open(self.settings_path).read(), before)
        self.assertEqual(self.calls(), [])

    def test_removes_an_entry_whose_file_in_a_synths_folder_is_gone(self):
        gone = os.path.join(self.synths, "Gone - VST - X", "x.so")
        self.settings(self.ONLY_OTHER.replace("    </KNOWNPLUGINS>",
            '      <PLUGIN name="Gone" format="VST" manufacturer="x" version="1.0" file="%s" uid="deadbeef" isInstrument="1"/>\n    </KNOWNPLUGINS>' % gone))
        self.assertIn("Gone", self.entries())
        self.assertEqual(self.sync().returncode, 0)
        e = self.entries()
        self.assertNotIn("Gone", e)
        self.assertIn("Other", e)                                                # missing file, but not in a Synths folder: kept
        self.assertIn("Test Synth", e)

    def test_removes_an_entry_whose_file_in_a_vst2_plugins_folder_is_gone(self):
        vst2 = os.path.join(self.tmp, "device", "VST2 Plugins")
        os.makedirs(vst2)
        shutil.move(os.path.join(self.synths, self.SKIN), os.path.join(vst2, self.SKIN))
        self.assertEqual(self.sync(roots=[vst2]).returncode, 0)
        self.assertEqual(self.entries()["Test Synth"], os.path.join(vst2, self.SKIN, "test_synth.so"))
        shutil.rmtree(os.path.join(vst2, self.SKIN))
        r = self.sync(roots=[vst2])
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertNotIn("Test Synth", self.entries())

    def test_a_folder_without_its_so_is_not_registered_and_its_old_entry_goes(self):
        self.assertEqual(self.sync().returncode, 0)
        self.assertIn("Test Synth", self.entries())
        os.remove(os.path.join(self.synths, self.SKIN, "test_synth.so"))         # meta.xml stays, the plugin file is gone
        self.assertEqual(self.sync().returncode, 0)
        self.assertNotIn("Test Synth", self.entries())

    def test_an_old_layout_entry_with_the_same_uid_is_replaced(self):
        self.settings(SETTINGS_XML)                                              # Test Synth at /sdcard/vst/test_synth.so (not there)
        self.assertEqual(self.sync().returncode, 0)
        self.assertEqual(self.entries()["Test Synth"], os.path.join(self.synths, self.SKIN, "test_synth.so"))
        self.assertEqual(len(self.entries()), 2)

    def test_dry_run_and_deferred_mode(self):
        before = open(self.settings_path).read()
        r = self.sync("--dry-run")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("add", r.stdout)
        self.assertEqual(open(self.settings_path).read(), before)
        self.assertEqual(self.calls(), [])
        self.assertEqual(self.sync("-n").returncode, 0)                          # -n: the caller stops and starts MPC
        self.assertEqual(self.calls(), [])
        self.assertIn("Test Synth", self.entries())

    def test_the_same_folder_through_two_roots_is_registered_once(self):
        alias = os.path.join(self.tmp, "device", "SynthsAlias")
        os.symlink(self.synths, alias)
        self.assertEqual(self.sync(roots=[self.synths, alias]).returncode, 0)
        self.assertEqual(len([n for n in self.entries() if n == "Test Synth"]), 1)
        self.assertEqual(self.entries()["Test Synth"], os.path.join(self.synths, self.SKIN, "test_synth.so"))   # first root wins

    def test_a_broken_settings_file_is_left_unchanged_and_mpc_is_restarted(self):
        self.settings("not xml at all\n")
        r = self.sync()
        self.assertNotEqual(r.returncode, 0)
        self.assertEqual(open(self.settings_path).read(), "not xml at all\n")
        self.assertEqual(self.calls(), ["stop", "start"])

class StoreTest(Base):
    """tools/mpc-store.sh against a local fake catalog (catalog.tsv from catalog_site.tsv) and zips served over HTTP."""
    SKIN = "Acme - VST - Test Synth"

    def setUp(self):
        super().setUp()
        if not (os.environ.get("INSTALLER_TEST_PATH") or shutil.which("unzip")):
            self.skipTest("needs unzip (the device has it in BusyBox); or set INSTALLER_TEST_PATH to a folder of BusyBox applets")
        import http.server
        import threading
        import hashlib
        import catalog_site
        self.web = os.path.join(self.tmp, "web")
        os.makedirs(self.web)
        self.hashlib, self.catalog_site = hashlib, catalog_site
        self.versions = []
        for v in ("1.2.0", "1.3.0", "2.0.0"):
            z = self.build(version=v, extra=("--user-data", "roms"))
            shutil.copy(z, self.web)
            self.versions.append((v, os.path.join(self.web, os.path.basename(z))))
        for name, path in (("sync.sh", os.path.join(HERE, "release", "sync.sh")), ("plugin_list.awk", os.path.join(HERE, "release", "plugin_list.awk"))):
            shutil.copy(path, os.path.join(self.web, name))
        import functools

        class Quiet(http.server.SimpleHTTPRequestHandler):
            def log_message(self, *a):
                pass
        self.httpd = http.server.ThreadingHTTPServer(("127.0.0.1", 0), functools.partial(Quiet, directory=self.web))
        self.port = self.httpd.server_address[1]
        threading.Thread(target=self.httpd.serve_forever, daemon=True).start()
        self.addCleanup(self.httpd.shutdown)
        self.write_catalog(["1.2.0"])
        self.synths = os.path.join(self.tmp, "device", "Synths")
        self.settings_path = os.path.join(self.tmp, "MPC.settings")
        open(self.settings_path, "w").write(SyncTest.ONLY_OTHER)
        self.log = os.path.join(self.tmp, "mpc_ctl.log")

    def write_catalog(self, published, addins=(), gen2=None, gen2_only=False, requires="", shares_hooks=(), depends=None, conflicts=(), devices=()):
        """depends: {synth version: [{id, rules, pick}]} as catalog_build.py resolves them; conflicts: the synth's, on every version."""
        vs = []
        for v, path in self.versions:
            if v not in published:
                continue
            rec = catalog_check.check(path, catalog=True)[2]
            m = rec["manifest"]
            vs.append({"version": v, "size": os.path.getsize(path), "sha256": self.hashlib.sha256(open(path, "rb").read()).hexdigest(),
                       "param_compat": int(v.split(".")[0]), "manifest": m, "channel": "stable", "yanked": False,
                       "os_compat": rec.get("os_compat"), "max_glibc": rec.get("max_glibc"),
                       "url": "http://127.0.0.1:%d/%s" % (self.port, os.path.basename(path))})
            if gen2 and v == "1.2.0":   # the aarch64 zip of the same version: assets{} as catalog_build.py writes them
                vs[-1]["assets"] = {"aarch64": {"size": os.path.getsize(gen2), "sha256": self.hashlib.sha256(open(gen2, "rb").read()).hexdigest(),
                                                "url": "http://127.0.0.1:%d/%s" % (self.port, os.path.basename(gen2))}}
                if gen2_only:   # no Gen1 zip: the clients must not offer this version to an armv7 device
                    vs[-1].update(gen2=True, gen2_only=True)
        vs.sort(key=lambda x: [int(n) for n in x["version"].split(".")], reverse=True)
        cat = {"schema": 1, "plugins": [{"id": "test-synth", "name": "Test Synth", "kind": "instrument", "distribution": "release",
                                          "latest": vs[0]["version"], "versions": vs, **({"devices": list(devices)} if devices else {})},
                                         {"id": "byo", "name": "Build Yourself", "kind": "instrument", "distribution": "build-yourself", "versions": []}]}
        avs = []
        for v in addins:   # (version, zip) of the test addin
            path = os.path.join(self.web, os.path.basename(v[1]))
            shutil.copy(v[1], path)
            avs.insert(0, {"version": v[0], "size": os.path.getsize(path), "sha256": self.hashlib.sha256(open(path, "rb").read()).hexdigest(),
                           "param_compat": int(v[0].split(".")[0]), "manifest": catalog_check.check(path, catalog=True)[2]["manifest"],
                           "channel": "stable", "yanked": False, "defer": True, "url": "http://127.0.0.1:%d/%s" % (self.port, os.path.basename(path))})
        if avs:
            cat["plugins"].append({"id": "test-addin", "name": "Test addin", "kind": "addin", "distribution": "release",
                                   "latest": avs[0]["version"], "versions": avs, "shares_hooks": list(shares_hooks)})
        for v in vs:
            v["requires"] = requires
            v["depends"] = (depends or {}).get(v["version"], [])
            v["conflicts"] = list(conflicts)
        helpers = [(n, os.path.join(self.web, n)) for n in ("sync.sh", "plugin_list.awk")]
        open(os.path.join(self.web, "catalog.tsv"), "w").write(self.catalog_site.tsv(cat, helpers))

    def store(self, *args, stdin="", env_extra=None, url=None):
        env = dict(os.environ, **(env_extra or {}), MPC_INSTALL_TEST="1", MPC_SETTINGS=self.settings_path, MPC_TEST_LOG=self.log, MPC_STORE_TMP=self.tmp,
                   MPC_LEGACY_ROOT=os.path.join(self.tmp, "nolegacy"),
                   ADDIN_INSTALL_TEST="1", SYSTEMD_ROOT=os.path.join(self.tmp, "root"), ADDIN_TEST_LOG=os.path.join(self.tmp, "addin.log"),
                   MPC_ADDINS=os.path.join(self.tmp, "addins"))
        if os.environ.get("INSTALLER_TEST_PATH"):
            env["PATH"] = os.environ["INSTALLER_TEST_PATH"]
        cmd = ["sh", os.path.join(HERE, "mpc-store.sh"), "-y", "-t", self.synths, "--url", url or "http://127.0.0.1:%d/catalog.tsv" % self.port, *args]
        return subprocess.run(cmd, env=env, capture_output=True, text=True, input=stdin)

    def calls(self):
        return open(self.log).read().split() if os.path.exists(self.log) else []

    def entries(self):
        import xml.etree.ElementTree as ET
        return {e.get("name"): e.get("file") for e in ET.parse(self.settings_path).getroot().iter("PLUGIN")}

    def state(self):
        p = os.path.join(self.synths, ".mpc-store")
        return [l.split("\t") for l in open(p).read().splitlines()] if os.path.exists(p) else []

    def test_list_shows_downloadable_plugins_only(self):
        r = self.store("list")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("test-synth", r.stdout)
        self.assertNotIn("byo", r.stdout)
        os.makedirs(os.path.join(self.synths, self.SKIN))                        # a folder somebody copied there by hand
        self.assertIn("manual", self.store("list").stdout)

    def fake_libc(self, text=None, name="libc.so.6"):
        """A stand-in for the device's libc: an executable that prints what glibc prints when run, or (text=None) a plain file."""
        path = os.path.join(self.tmp, name)
        open(path, "w").write("#!/bin/sh\necho '%s'\n" % text if text else "x")
        os.chmod(path, 0o755 if text else 0o644)
        return {"MPC_STORE_LIBC": path}

    OLD_LIB = "GNU C Library (Buildroot 2021.02.12) stable release version 2.33."

    def test_a_3x_only_plugin_on_a_device_that_looks_like_2x_gets_a_note_and_still_installs(self):
        r = self.store("install", "test-synth", env_extra=self.fake_libc(self.OLD_LIB))   # the fake package's skin is "{}": 3.x only
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("NOTE: Test Synth 1.2.0 is made for MPC OS 3.x", r.stdout)
        self.assertIn("glibc 2.33", r.stdout)
        self.assertEqual(self.calls(), ["stop", "start"])

    def test_no_note_on_a_3x_device_or_when_the_libc_cannot_be_found(self):
        for env in (self.fake_libc("GNU C Library (GNU libc) stable release version 2.39."),
                    {"MPC_STORE_LIBC": os.path.join(self.tmp, "nothing-here")}):
            r = self.store("install", "test-synth", env_extra=env)
            self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
            self.assertNotIn("NOTE:", r.stdout)
            self.assertNotIn("WARNING:", r.stdout)
            shutil.rmtree(os.path.join(self.synths, self.SKIN), ignore_errors=True)

    def test_a_plugin_that_needs_a_newer_glibc_than_the_device_has_gets_a_warning(self):
        r = self.store("install", "test-synth", env_extra=self.fake_libc("GNU C Library stable release version 2.28."))
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("WARNING: Test Synth 1.2.0 needs glibc 2.30 but this device has 2.28", r.stdout)
        self.assertNotIn("NOTE:", r.stdout)

    def test_older_glibc_is_read_from_the_library_file_name(self):
        r = self.store("install", "test-synth", env_extra=self.fake_libc(None, name="libc-2.32.so"))
        self.assertIn("NOTE: Test Synth 1.2.0 is made for MPC OS 3.x", r.stdout)
        self.assertIn("glibc 2.32", r.stdout)

    def test_list_marks_3x_only_plugins(self):
        self.assertIn("[MPC OS 3.x only]", self.store("list").stdout)

    def test_a_missing_first_catalog_address_falls_back_to_the_next(self):
        """The org address does not exist until the repo moves: the old address, tried second, must carry the run, helpers included."""
        base = "http://127.0.0.1:%d" % self.port
        r = self.store("install", "test-synth", url="%s/not-there-yet/catalog.tsv %s/catalog.tsv" % (base, base))
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("not-there-yet/catalog.tsv", r.stdout)
        self.assertEqual(self.calls(), ["stop", "start"])
        self.assertTrue(os.path.exists(os.path.join(self.synths, self.SKIN, "test_synth.so")))

    def test_an_address_that_answers_with_something_else_is_skipped_and_all_failing_is_one_clear_error(self):
        base = "http://127.0.0.1:%d" % self.port
        open(os.path.join(self.web, "page.html"), "w").write("<html>a Pages 200 page</html>")
        r = self.store("list", url="%s/page.html %s/catalog.tsv" % (base, base))
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        r = self.store("list", url="%s/page.html" % base)
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("that is not a catalog this script understands", r.stderr)
        r = self.store("list", url="%s/gone.tsv" % base)
        self.assertIn("cannot download the catalog", r.stderr)

    def test_install_verifies_installs_and_restarts_mpc_once(self):
        r = self.store("install", "test-synth")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertTrue(os.path.exists(os.path.join(self.synths, self.SKIN, "test_synth.so")))
        self.assertEqual(self.entries()["Test Synth"], os.path.join(self.synths, self.SKIN, "test_synth.so"))
        self.assertIn("Other", self.entries())
        self.assertEqual(self.calls(), ["stop", "start"])
        self.assertEqual(self.state(), [["test-synth", "1.2.0", self.SKIN, "1"]])

    def with_gen2(self):
        """Rewrite the catalog so 1.2.0 also has an aarch64 zip (the Gen2 build of the same version)."""
        z64 = self.build(version="1.2.0", machine=183, elf_class=2)
        shutil.copy(z64, self.web)
        self.write_catalog(["1.2.0"], gen2=os.path.join(self.web, os.path.basename(z64)))

    def test_a_gen2_only_version_installs_on_gen2_and_is_refused_on_gen1(self):
        z64 = self.build(version="1.2.0", machine=183, elf_class=2)
        shutil.copy(z64, self.web)
        self.write_catalog(["1.2.0"], gen2=os.path.join(self.web, os.path.basename(z64)), gen2_only=True)
        r = self.store("install", "test-synth", env_extra={"MPC_STORE_ARCH": "armv7l"})
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)   # skipped, not an error (#548)
        self.assertIn("skipping test-synth", r.stdout + r.stderr)
        self.assertIn("Gen2 only", r.stdout + r.stderr)
        self.assertFalse(os.path.exists(os.path.join(self.synths, self.SKIN)))
        self.assertIn("[Gen2 only]", self.store("list", env_extra={"MPC_STORE_ARCH": "armv7l"}).stdout)
        r = self.store("install", "test-synth", env_extra={"MPC_STORE_ARCH": "aarch64"})
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)

    def test_a_plugin_for_the_mpc_sample_installs_only_there(self):
        z64 = self.build(version="1.2.0", machine=183, elf_class=2)
        shutil.copy(z64, self.web)
        self.write_catalog(["1.2.0"], gen2=os.path.join(self.web, os.path.basename(z64)), devices=["mpc-sample"])
        self.assertIn("mpc-sample", open(os.path.join(self.web, "catalog.tsv")).read().splitlines()[-1].split("\t")[23])
        g2 = {"MPC_STORE_ARCH": "aarch64", "MPC_STORE_DEVICE": ""}
        r = self.store("install", "test-synth", env_extra=g2)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)   # skipped, not an error, like a missing build
        self.assertIn("only for mpc-sample", r.stdout + r.stderr)
        self.assertFalse(os.path.exists(os.path.join(self.synths, self.SKIN)))
        self.assertIn("[only for: mpc-sample]", self.store("list", env_extra=g2).stdout)
        r = self.store("install", "test-synth", env_extra={"MPC_STORE_ARCH": "aarch64", "MPC_STORE_DEVICE": "mpc-sample"})
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertTrue(os.path.exists(os.path.join(self.synths, self.SKIN, "test_synth.so")))

    def test_on_an_mpc_sample_no_t_means_the_sd_card(self):
        mounts = os.path.join(self.tmp, "mounts")
        env = dict(os.environ, MPC_INSTALL_TEST="1", MPC_SETTINGS=self.settings_path, MPC_STORE_TMP=self.tmp, MPC_STORE_DEVICE="mpc-sample",
                   MPC_STORE_ARCH="aarch64", MPC_MOUNTS=mounts, MPC_ADDINS=os.path.join(self.tmp, "addins"))
        url = "http://127.0.0.1:%d/catalog.tsv" % self.port
        run = lambda *a: subprocess.run(["sh", os.path.join(HERE, "mpc-store.sh"), "-y", "--url", url, *a], env=env, capture_output=True, text=True)
        open(mounts, "w").write("/dev/x / ext4 ro 0 0\n")                # no card in: list still works, a change says why it cannot
        self.assertEqual(run("list").returncode, 0)
        r = run("install", "test-synth")
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("no SD card found", r.stderr)
        open(mounts, "a").write("/dev/y /media/MY\\040CARD exfat rw,noexec 0 0\n")
        r = run("prune")
        self.assertNotIn("no SD card found", r.stderr)

    def test_no_t_on_3_10_1_finds_vst2_plugins_on_a_mounted_drive(self):
        """MPC OS 3.10.1, VST2 Plugins only on a /media drive (an MPC One+ SSD, 2026-12-07): before, mpc-store looked only on the
        internal drives and fell back to a Synths folder, which 3.10.1's browser does not list. Akai's own mounts are never used."""
        dev, media = os.path.join(self.tmp, "device"), os.path.join(self.tmp, "media")
        internal = os.path.join(dev, "storage")
        ssd, akai = os.path.join(media, "MY SSD"), os.path.join(media, "acvs-content")
        for d in (os.path.join(internal, "Synths"), os.path.join(ssd, "VST2 Plugins"), os.path.join(akai, "VST2 Plugins")):
            os.makedirs(d)
        mounts = os.path.join(self.tmp, "mounts")
        open(mounts, "w").write("/dev/root / ext4 rw 0 0\noverlay %s overlay rw 0 0\n/dev/sda2 %s exfat rw,noexec 0 0\n"
                                % (akai, ssd.replace(" ", "\\040")))
        env = dict(os.environ, MPC_INSTALL_TEST="1", MPC_SETTINGS=self.settings_path, MPC_TEST_LOG=self.log, MPC_STORE_TMP=self.tmp,
                   MPC_LEGACY_ROOT=os.path.join(self.tmp, "nolegacy"), MPC_ADDINS=os.path.join(self.tmp, "addins"),
                   MPC_TEST_OSV="3.10.1.12", MPC_TEST_DRIVES=internal, MPC_TEST_MEDIA=media, MPC_MOUNTS=mounts)
        if os.environ.get("INSTALLER_TEST_PATH"):
            env["PATH"] = os.environ["INSTALLER_TEST_PATH"]
        run = lambda *a: subprocess.run(["sh", os.path.join(HERE, "mpc-store.sh"), "-y", "--url", "http://127.0.0.1:%d/catalog.tsv" % self.port, *a],
                                        env=env, capture_output=True, text=True)
        r = run("install", "test-synth")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertTrue(os.path.isfile(os.path.join(ssd, "VST2 Plugins", self.SKIN, "test_synth.so")))
        self.assertTrue(os.path.isfile(os.path.join(ssd, "VST2 Plugins", ".mpc-store")))
        self.assertFalse(os.path.exists(os.path.join(akai, "VST2 Plugins", self.SKIN)))
        self.assertEqual(os.listdir(os.path.join(internal, "Synths")), [])
        os.makedirs(os.path.join(internal, "VST2 Plugins"))                     # an EMPTY internal one does not win over a folder with plugins (#1640)
        r = run("install", "test-synth")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertEqual(os.listdir(os.path.join(internal, "VST2 Plugins")), [])
        os.makedirs(os.path.join(internal, "VST2 Plugins", "acme - VST - Other"))   # one with plugins in it comes first
        r = run("install", "test-synth")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertTrue(os.path.isfile(os.path.join(internal, "VST2 Plugins", self.SKIN, "test_synth.so")))
        self.assertNotIn("warning", r.stderr)
        for d in (os.path.join(internal, "VST2 Plugins"), os.path.join(ssd, "VST2 Plugins")):
            shutil.rmtree(d)
        r = run("list")                                                         # no VST2 Plugins anywhere: say so
        self.assertIn("no drive has that folder", r.stderr)

    def test_a_gen2_device_installs_the_aarch64_zip(self):
        self.with_gen2()
        r = self.store("install", "test-synth", env_extra={"MPC_STORE_ARCH": "aarch64"})
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        so = open(os.path.join(self.synths, self.SKIN, "test_synth.so"), "rb").read(20)
        self.assertEqual(int.from_bytes(so[18:20], "little"), 183, "installed the armv7 library on a Gen2 device")

    def test_a_gen1_device_still_installs_the_armv7_zip(self):
        self.with_gen2()
        r = self.store("install", "test-synth", env_extra={"MPC_STORE_ARCH": "armv7l"})
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        so = open(os.path.join(self.synths, self.SKIN, "test_synth.so"), "rb").read(20)
        self.assertEqual(int.from_bytes(so[18:20], "little"), 40)

    def test_a_gen2_device_refuses_a_plugin_with_no_gen2_build(self):
        r = self.store("install", "test-synth", env_extra={"MPC_STORE_ARCH": "aarch64"})
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)   # skipped, not an error (#548: the rest of a batch still goes ahead)
        self.assertIn("skipping test-synth", r.stdout + r.stderr)
        self.assertIn("no Gen2", r.stdout + r.stderr)
        self.assertFalse(os.path.exists(os.path.join(self.synths, self.SKIN)))

    def test_list_on_a_gen2_device_marks_plugins_without_a_gen2_build(self):
        r = self.store("list", env_extra={"MPC_STORE_ARCH": "aarch64"})
        self.assertIn("[no Gen2 build]", r.stdout)
        self.with_gen2()
        self.assertNotIn("[no Gen2 build]", self.store("list", env_extra={"MPC_STORE_ARCH": "aarch64"}).stdout)

    def test_an_old_installer_is_not_given_n_and_restarts_mpc_by_itself(self):
        import re
        v, path = self.versions[0]

        def old(data):   # what Dexed 1.0.1 and the other early releases look like: no -n option, no DEFER
            data = re.sub(rb"\n\s*-n\) DEFER=1;[^\n]*", b"", data)
            return data.replace(b"DEFER", b"XFER")
        new = self.resum(path, "install.sh", old)
        shutil.copy(new, path)
        self.write_catalog([v])
        r = self.store("install", "test-synth")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("restarts MPC by itself", r.stdout)
        self.assertEqual(self.entries()["Test Synth"], os.path.join(self.synths, self.SKIN, "test_synth.so"))
        self.assertEqual(self.calls(), ["stop", "start"])    # its own stop and start; the store adds none
        self.assertEqual(self.state()[0][:2], ["test-synth", v])

    MANIFEST = AddinTest.MANIFEST

    def addin_unit(self):
        d = os.path.join(self.tmp, "root", "usr", "lib", "systemd", "system")
        os.makedirs(d, exist_ok=True)
        self.unit = os.path.join(d, "acvs.service")
        open(self.unit, "w").write("[Service]\nEnvironment=LD_PRELOAD=/usr/lib/x.so\n")
        return os.path.join(self.tmp, "addins", "test-addin")

    def test_addins_install_with_plugins_in_one_restart_update_and_remove(self):
        folder = self.addin_unit()
        a1 = AddinTest.build_addin(self, version="1.2.0")
        self.write_catalog(["1.2.0"], addins=[("1.2.0", a1)])
        r = self.store("list")
        self.assertIn("Test addin (addin)", r.stdout)
        r = self.store("install", "test-synth", "test-addin")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertEqual(self.calls(), ["stop", "start"])                        # one restart for the plugin and the addin
        self.assertNotIn("restart", open(os.path.join(self.tmp, "addin.log")).read())
        self.assertIn("LD_PRELOAD=/usr/lib/x.so:%s/libtest.so" % folder, open(self.unit).read())
        for f in ("libtest.so", "test.conf", "helper", "uninstall.sh", "addin-lib.sh", "addin.manifest"):
            self.assertTrue(os.path.exists(os.path.join(folder, f)), f)
        self.assertEqual([x[0] for x in self.state()], ["test-synth"])          # the addin's folder records its version
        self.assertRegex(self.store("list").stdout, r"test-addin\s+1\.2\.0\s+1\.2\.0")
        open(os.path.join(folder, "test.conf"), "w").write("mine\n")
        a2 = AddinTest.build_addin(self, version="1.3.0")
        self.write_catalog(["1.2.0"], addins=[("1.2.0", a1), ("1.3.0", a2)])
        r = self.store("update")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("test-addin: 1.2.0 -> 1.3.0", r.stdout)
        self.assertIn("ADDIN_VERSION=1.3.0", open(os.path.join(folder, "addin.manifest")).read())
        self.assertEqual(open(os.path.join(folder, "test.conf")).read(), "mine\n")   # the settings survive an update
        settings = open(self.settings_path).read()
        r = self.store("remove", "test-addin")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertFalse(os.path.exists(folder))
        self.assertEqual(open(self.unit).read(), "[Service]\nEnvironment=LD_PRELOAD=/usr/lib/x.so\n")
        self.assertEqual(open(self.settings_path).read(), settings)                  # MPC.settings is not touched for an addin
        self.assertFalse([n for n in os.listdir(self.tmp) if ".bak-store" in n])
        self.assertEqual(self.calls()[-2:], ["stop", "start"])
        self.assertNotEqual(self.store("remove", "test-addin").returncode, 0)         # not installed any more

    def test_install_shows_requirements_and_addins_that_hook_the_same_calls(self):
        self.addin_unit()
        a = AddinTest.build_addin(self)
        self.write_catalog(["1.2.0"], addins=[("1.2.0", a)], requires="Your own ROMs in the plugin folder",
                           shares_hooks=[{"id": "other-addin", "name": "Other", "symbols": ["snd_pcm_writei"], "unchained": ["other-addin"]}])
        r = self.store("--dry-run", "install", "test-synth", "test-addin")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("NEEDS: Test Synth 1.2.0: Your own ROMs in the plugin folder", r.stdout)
        self.assertNotIn("same MPC functions", r.stdout)                              # the other addin is not on the device
        os.makedirs(os.path.join(self.tmp, "addins", "other-addin"))
        r = self.store("--dry-run", "install", "test-addin")
        self.assertIn("NOTE: Test addin and other-addin replace some of the same MPC functions, and one of them may not pass the calls on", r.stdout)

    DEP = staticmethod(lambda rules, pick="1.2.0": [{"id": "test-addin", "rules": rules, "pick": {"armv7": pick} if pick else {}}])

    def test_install_brings_a_dependency_and_remove_keeps_it(self):
        folder = self.addin_unit()
        self.write_catalog(["1.2.0"], addins=[("1.2.0", AddinTest.build_addin(self))], depends={"1.2.0": self.DEP([[">=", "1.2.0"]])})
        r = self.store("install", "test-synth")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("test-addin 1.2.0: needed by Test Synth", r.stdout)
        self.assertTrue(os.path.exists(os.path.join(folder, "libtest.so")))
        self.assertEqual(self.calls(), ["stop", "start"])                         # one restart for both
        r = self.store("remove", "test-addin")
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("test-synth is installed and needs test-addin", r.stderr)
        self.assertTrue(os.path.exists(folder))
        r = self.store("--force", "remove", "test-addin")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("WARNING (--force)", r.stdout)
        self.assertFalse(os.path.exists(folder))
        r = self.store("install", "test-synth@1.2.0")                               # reinstalling it brings the addin back
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertTrue(os.path.exists(folder))

    def test_an_installed_dependency_that_fits_is_left_alone(self):
        self.addin_unit()
        self.write_catalog(["1.2.0"], addins=[("1.2.0", AddinTest.build_addin(self))])
        self.assertEqual(self.store("install", "test-addin").returncode, 0)
        self.write_catalog(["1.2.0"], addins=[("1.2.0", AddinTest.build_addin(self))], depends={"1.2.0": self.DEP([])})
        r = self.store("--dry-run", "install", "test-synth")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertNotIn("needed by", r.stdout)

    def test_unmet_dependencies_and_downgrades_are_refused(self):
        self.addin_unit()
        a = AddinTest.build_addin(self)
        self.write_catalog(["1.2.0"], addins=[("1.2.0", a)], depends={"1.2.0": self.DEP([[">=", "1.2.0"]], pick=None)})
        r = self.store("install", "test-synth")
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("needs test-addin (>=1.2.0), and the catalog has no build of it for this device", r.stderr)
        self.assertEqual(self.calls(), [])                                          # nothing touched
        self.assertEqual(self.store("install", "test-addin").returncode, 0)        # 1.2.0 installed
        self.write_catalog(["1.2.0"], addins=[("1.2.0", a)], depends={"1.2.0": self.DEP([["<", "1.2.0"]], pick="1.1.0")})
        r = self.store("install", "test-synth")
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("that would take test-addin back from 1.2.0 to 1.1.0", r.stderr)

    def test_conflicts_are_refused_unless_forced(self):
        self.addin_unit()
        self.write_catalog(["1.2.0"], addins=[("1.2.0", AddinTest.build_addin(self))], conflicts=["test-addin"])
        self.assertEqual(self.store("install", "test-addin").returncode, 0)
        r = self.store("install", "test-synth")
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("Test Synth conflicts with test-addin", r.stderr)
        self.assertEqual(self.state(), [])
        r = self.store("--force", "install", "test-synth")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertEqual([x[0] for x in self.state()], ["test-synth"])

    def test_updating_a_dependency_updates_what_needs_the_old_one(self):
        self.addin_unit()
        a1, a2 = AddinTest.build_addin(self, version="1.2.0"), AddinTest.build_addin(self, version="1.3.0")
        same = {"1.2.0": self.DEP([["=", "1.2.0"]]), "1.3.0": self.DEP([["=", "1.3.0"]], pick="1.3.0")}
        self.write_catalog(["1.2.0"], addins=[("1.2.0", a1)], depends=same)
        self.assertEqual(self.store("install", "test-synth").returncode, 0)
        self.write_catalog(["1.2.0", "1.3.0"], addins=[("1.2.0", a1), ("1.3.0", a2)], depends=same)
        r = self.store("install", "test-addin")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("test-synth 1.3.0: updated, because Test Synth 1.2.0 needs test-addin =1.2.0", r.stdout)
        self.assertEqual([x[:2] for x in self.state()], [["test-synth", "1.3.0"]])
        # no version of the dependent fits: refused
        self.write_catalog(["1.2.0"], addins=[("1.2.0", a1), ("1.3.0", a2)], depends={"1.2.0": self.DEP([["=", "1.2.0"]])})
        self.assertEqual(self.store("--force", "install", "test-synth@1.2.0", "test-addin@1.2.0").returncode, 0)
        r = self.store("install", "test-addin@1.3.0")
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("Test Synth 1.2.0 is installed and needs test-addin =1.2.0, but this batch installs test-addin 1.3.0", r.stderr)

    def test_a_gen2_only_plugin_with_a_dependency_is_skipped_on_gen1_and_the_rest_installs(self):
        folder = self.addin_unit()
        z64 = self.build(version="1.2.0", machine=183, elf_class=2)
        shutil.copy(z64, self.web)
        dep = [{"id": "test-addin", "rules": [[">=", "1.2.0"]], "pick": {"aarch64": "1.2.0"}}]   # no Gen1 pick, as for a Gen2-only version
        self.write_catalog(["1.2.0"], addins=[("1.2.0", AddinTest.build_addin(self))], gen2=os.path.join(self.web, os.path.basename(z64)),
                           gen2_only=True, depends={"1.2.0": dep})
        r = self.store("install", "test-synth", "test-addin", env_extra={"MPC_STORE_ARCH": "armv7l"})
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("skipping test-synth", r.stdout)
        self.assertTrue(os.path.exists(os.path.join(folder, "libtest.so")))

    def test_a_dependency_that_needs_a_major_update_is_held_back_without_major(self):
        self.addin_unit()
        a1, a2 = AddinTest.build_addin(self, version="1.2.0"), AddinTest.build_addin(self, version="1.3.0")
        same = {"1.2.0": self.DEP([["=", "1.2.0"]]), "2.0.0": self.DEP([["=", "1.3.0"]], pick="1.3.0")}
        self.write_catalog(["1.2.0"], addins=[("1.2.0", a1)], depends=same)
        self.assertEqual(self.store("install", "test-synth").returncode, 0)
        self.write_catalog(["1.2.0", "2.0.0"], addins=[("1.2.0", a1), ("1.3.0", a2)], depends=same)
        r = self.store("install", "test-addin")
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("would update test-synth to 2.0.0, a major change", r.stderr)
        self.assertEqual([x[:2] for x in self.state()], [["test-synth", "1.2.0"]])
        r = self.store("--major", "install", "test-addin")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertEqual([x[:2] for x in self.state()], [["test-synth", "2.0.0"]])

    def test_an_addin_folder_without_a_version_is_manual(self):
        folder = self.addin_unit()
        self.write_catalog(["1.2.0"], addins=[("1.2.0", AddinTest.build_addin(self))])
        os.makedirs(folder)
        open(os.path.join(folder, "addin.manifest"), "w").write("ADDIN_ID=test-addin\nADDIN_SO=libtest.so\n")
        self.assertRegex(self.store("list").stdout, r"test-addin\s+1\.2\.0\s+manual")
        self.assertIn("Nothing installed", self.store("update").stdout)

    def test_a_quoted_addin_version_is_read_without_its_quotes(self):
        folder = self.addin_unit()
        self.write_catalog(["1.2.0"], addins=[("1.2.0", AddinTest.build_addin(self))])
        os.makedirs(folder)
        open(os.path.join(folder, "addin.manifest"), "w").write('ADDIN_ID=test-addin\nADDIN_SO=libtest.so\nADDIN_VERSION="1.2.0"   # a note\n')
        self.assertRegex(self.store("list").stdout, r"test-addin\s+1\.2\.0\s+1\.2\.0")

    def test_prune_keeps_the_newest_backups_and_touches_nothing_else(self):
        base = self.settings_path
        for i in range(12):   # bak-...-01 is the oldest, -12 the newest
            f = "%s.bak-acid-20260101-%06d" % (base, i)
            open(f, "w").write("backup %d" % i)
            os.utime(f, (1_700_000_000 + i * 100, 1_700_000_000 + i * 100))
        other = base + ".keep-me"
        open(other, "w").write("not a backup")
        before = open(base).read()
        left = lambda: sorted(n for n in os.listdir(self.tmp) if ".bak-" in n)
        self.assertEqual(self.store("prune", "--keep", "0").returncode, 1)               # the newest is never deleted
        self.assertEqual(self.store("prune", "--keep", "x").returncode, 1)
        self.assertEqual(len(left()), 12)
        r = self.store("--dry-run", "prune", "--keep", "5")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("deleting the 7 older ones", r.stdout)
        self.assertEqual(len(left()), 12)                                                  # a dry run deletes nothing
        r = self.store("prune", "--keep", "5")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertEqual(left(), ["MPC.settings.bak-acid-20260101-%06d" % i for i in range(7, 12)])   # the five newest
        self.assertEqual(open(other).read(), "not a backup")
        self.assertEqual(open(base).read(), before)
        self.assertEqual(self.calls(), [])                                                 # MPC is never touched
        self.assertIn("nothing to delete", self.store("prune", "--keep", "5").stdout)

    def test_a_download_that_does_not_match_the_catalog_installs_nothing(self):
        path = self.versions[0][1]
        data = open(path, "rb").read()
        open(path, "wb").write(data[:-1] + bytes([data[-1] ^ 1]))
        r = self.store("install", "test-synth")
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("sha256", r.stderr)
        self.assertFalse(os.path.exists(self.synths))
        self.assertEqual(self.calls(), [])                                       # MPC was never touched

    def test_unknown_and_build_yourself_ids_are_refused(self):
        for bad in ("nope", "byo"):
            r = self.store("install", bad)
            self.assertNotEqual(r.returncode, 0)
            self.assertEqual(self.calls(), [])

    def test_update_takes_a_newer_version_and_holds_back_a_major_change(self):
        self.assertEqual(self.store("install", "test-synth").returncode, 0)
        os.remove(self.log)
        self.write_catalog(["1.2.0", "1.3.0"])
        r = self.store("update")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertEqual(self.state()[0][1], "1.3.0")
        os.remove(self.log)
        self.write_catalog(["1.2.0", "1.3.0", "2.0.0"])
        r = self.store("update")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("major", r.stdout)
        self.assertEqual(self.state()[0][1], "1.3.0")                            # held back
        self.assertEqual(self.calls(), [])
        self.assertEqual(self.store("--major", "update").returncode, 0)
        self.assertEqual(self.state()[0][1], "2.0.0")

    def test_remove_deletes_the_folder_and_entry_but_keeps_user_files(self):
        self.assertEqual(self.store("install", "test-synth").returncode, 0)
        rom = os.path.join(self.synths, self.SKIN, "roms", "mine.rom")
        os.makedirs(os.path.dirname(rom))
        open(rom, "w").write("mine")
        os.remove(self.log)
        r = self.store("remove", "test-synth")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertFalse(os.path.exists(os.path.join(self.synths, self.SKIN, "test_synth.so")))
        self.assertEqual(open(rom).read(), "mine")
        self.assertNotIn("Test Synth", self.entries())
        self.assertIn("Other", self.entries())
        self.assertEqual(self.state(), [])
        self.assertFalse(os.path.exists(os.path.join(self.synths, ".mpc-store")))      # the last one gone: no empty state file left
        self.assertEqual(self.calls(), ["stop", "start"])

    def test_remove_keeps_only_the_newest_ten_settings_backups(self):
        base = self.settings_path
        for i in range(14):
            f = "%s.bak-acid-20260101-%06d" % (base, i)
            open(f, "w").write("backup %d" % i)
            os.utime(f, (1_700_000_000 + i * 100, 1_700_000_000 + i * 100))
        self.assertEqual(self.store("install", "test-synth").returncode, 0)
        r = self.store("remove", "test-synth")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        left = sorted(n for n in os.listdir(os.path.dirname(base)) if ".bak-" in n)
        self.assertEqual(len(left), 10, left)
        self.assertNotIn(os.path.basename(base) + ".bak-acid-20260101-000000", left)    # the oldest went

    def test_sync_command_uses_hash_checked_helpers(self):
        shutil.copytree(os.path.join(self.tmp, "web"), os.path.join(self.tmp, "keep"))
        self.assertEqual(self.store("install", "test-synth").returncode, 0)
        os.remove(self.log)
        gone = os.path.join(self.synths, self.SKIN, "test_synth.so")
        os.remove(gone)                                                          # the entry now points at a missing file
        r = self.store("sync")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertNotIn("Test Synth", self.entries())
        open(os.path.join(self.web, "sync.sh"), "a").write("\n# tampered\n")
        r = self.store("sync")
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("hash", r.stderr)


class AppResolveTest(unittest.TestCase):
    """tools/app_resolve.py: companion app downloads from the newest stable release; pinned ones are the fallback."""
    SHA = "ab" * 32

    def doc(self):
        return {"schema": 1, "apps": [{"id": "x-app", "title": "X", "summary": "s", "author": "a", "license": "MIT", "repo": "o/x",
                "platforms": ["macos", "windows"], "release": "https://example.com/old",
                "assets": [{"platform": "macos", "label": "macOS", "pattern": "X-*-mac.zip"},
                           {"platform": "windows", "label": "Windows", "pattern": "X-*-win.exe"}],
                "downloads": [{"platform": "macos", "label": "pinned", "url": "https://example.com/p", "sha256": "cd" * 32}]}]}

    class GH:
        def __init__(self, rels): self.rels = rels
        def list_releases(self, repo):
            if isinstance(self.rels, Exception): raise self.rels
            return self.rels

    def rel(self, tag, assets, **kw):
        r = {"tag_name": tag, "html_url": "https://github.com/o/x/releases/tag/" + tag, "draft": False, "prerelease": False,
             "assets": [{"name": n, "browser_download_url": "https://dl/%s/%s" % (tag, n), **extra} for n, extra in assets]}
        r.update(kw)
        return r

    def test_digest_and_sha256sums_and_skips_prereleases(self):
        import app_resolve
        rels = [self.rel("v2.0.0-beta", [("X-2.0.0-mac.zip", {"digest": "sha256:" + "ff" * 32})], prerelease=True),
                self.rel("v1.2.0", [("X-1.2.0-mac.zip", {"digest": "sha256:" + self.SHA.upper()}), ("X-1.2.0-win.exe", {}), ("SHA256SUMS", {})])]
        sums = "%s  X-1.2.0-win.exe\n%s *X-1.2.0-mac.zip\n" % ("ef" * 32, "00" * 32)
        out, problems = app_resolve.resolve(self.doc(), self.GH(rels), fetch=lambda url: sums)
        a = out["apps"][0]
        self.assertEqual((a["version"], a["release"]), ("1.2.0", "https://github.com/o/x/releases/tag/v1.2.0"))
        self.assertEqual([(d["platform"], d["sha256"]) for d in a["downloads"]], [("macos", self.SHA), ("windows", "ef" * 32)])
        self.assertEqual(problems, [])
        self.assertEqual(app_check.check(out)[0], [])

    def test_asset_without_a_checksum_is_left_out(self):
        import app_resolve
        rels = [self.rel("v1.0.0", [("X-1.0.0-mac.zip", {"digest": "sha256:" + self.SHA}), ("X-1.0.0-win.exe", {})])]
        out, problems = app_resolve.resolve(self.doc(), self.GH(rels), fetch=lambda url: "")
        self.assertEqual([d["platform"] for d in out["apps"][0]["downloads"]], ["macos"])
        self.assertIn("no sha256 for X-1.0.0-win.exe", problems[0]["error"])

    def test_api_failure_or_no_match_keeps_pinned_downloads(self):
        import app_resolve
        for gh in (self.GH(OSError("rate limited")), self.GH([]), self.GH([self.rel("v1", [("other.zip", {})])])):
            out, problems = app_resolve.resolve(self.doc(), gh, fetch=lambda url: "")
            self.assertEqual(out["apps"][0]["downloads"][0]["label"], "pinned")
            self.assertIn("kept pinned downloads", problems[0]["error"])

    def test_site_prefers_the_resolved_file_next_to_its_output(self):
        root = os.path.dirname(HERE)
        with tempfile.TemporaryDirectory() as t:
            resolved = self.doc(); resolved["apps"][0]["downloads"] = [{"platform": "macos", "label": "Resolved label", "url": "https://dl/x", "sha256": self.SHA}]
            json.dump(resolved, open(os.path.join(t, "apps.json"), "w"))
            subprocess.run([sys.executable, os.path.join(HERE, "catalog_site.py"), "--catalog", os.path.join(HERE, "catalog_site", "fixture-catalog.json"),
                            "--out", os.path.join(t, "site")], cwd=root, check=True, capture_output=True)
            html = open(os.path.join(t, "site", "index.html"), encoding="utf-8").read()
        self.assertIn("Resolved label", html)
        self.assertNotIn("MPC-Link-0.4.0-macOS", html.replace("Resolved label", ""))

    def test_screenshot_is_an_https_url_shown_on_the_card(self):
        import catalog_site
        doc = self.doc(); doc["apps"][0]["screenshot"] = "https://x/shot.png"
        self.assertEqual(app_check.check(doc)[0], [])
        self.assertIn('<a class="shot" href="https://x/shot.png"><img src="https://x/shot.png"', catalog_site.app_cards(doc))
        self.assertNotIn('class="shot"', catalog_site.app_cards(self.doc()))
        doc["apps"][0]["screenshot"] = "http://x/shot.png"
        self.assertIn("screenshot must be an https URL", app_check.check(doc)[0][0])

    def test_phone_platforms_and_every_platform_is_named_and_filterable(self):
        import catalog_site
        template = open(os.path.join(HERE, "catalog_site", "index.template.html"), encoding="utf-8").read()
        self.assertEqual(set(catalog_site.PLATFORM_NAMES), app_check.PLATFORMS)
        for p in app_check.PLATFORMS:
            self.assertIn('<option value="%s">%s</option>' % (p, catalog_site.PLATFORM_NAMES[p]), template)
        for p, name in (("android", "Android"), ("ios", "iOS")):
            doc = self.doc(); doc["apps"][0]["platforms"] = [p]
            doc["apps"][0]["assets"] = [{"platform": p, "label": name, "pattern": "X-*"}]
            doc["apps"][0].pop("downloads", None)
            self.assertEqual(app_check.check(doc)[0], [])
            self.assertIn('<span class="tag">%s</span>' % name, catalog_site.app_cards(doc))

    def test_check_rules(self):
        bad = self.doc(); bad["apps"][0]["assets"][0]["platform"] = "amiga"; del bad["apps"][0]["release"]
        self.assertEqual(len(app_check.check(bad)[0]), 1)
        no_source = self.doc(); del no_source["apps"][0]["release"]; del no_source["apps"][0]["assets"]
        self.assertIn("needs 'release'", app_check.check(no_source)[0][0])


class ControllersTest(unittest.TestCase):
    """tools/controllers_check.py: controller scripts (catalog/controllers.json) that the Plugin Manager installs into Devices/."""

    SHA = "ab" * 32

    def entry(self, i="fx-pad", script="fxpad"):
        return {"id": i, "title": "FX Pad", "summary": "Clip launching on the FX Pad.", "author": "Someone", "license": "MIT", "repo": "o/fx-pad",
                "release": "https://github.com/o/fx-pad/releases/tag/v1.0.0", "version": "1.0.0", "works_with": ["FX Pad"],
                "download": {"url": "https://github.com/o/fx-pad/releases/download/v1.0.0/fx-pad.zip", "sha256": self.SHA},
                "install": {"type": "controller", "folder": "FXPad", "script": script, "min_os": "3.11"},
                "tested": [{"by": "tester", "date": "2026-12-20", "version": "1.0.0", "firmware": "3.11.0.12", "device": "MPC Live III",
                            "controller": "FX Pad (firmware 1.2)", "covered": ["install", "normal-use", "uninstall"]}],
                "content": {"source_complete": True, "no_manufacturer_branding": True}}

    def doc(self, *e):
        return {"schema": 1, "controllers": list(e) or [self.entry()]}

    def errs(self, doc):
        return controllers_check.check(doc)[0]

    def test_repo_file_and_valid_entry(self):
        root = os.path.dirname(HERE)
        self.assertEqual(controllers_check.check(json.load(open(os.path.join(root, "catalog", "controllers.json"))))[0], [])
        self.assertEqual(self.errs(self.doc()), [])

    def test_the_site_publishes_it(self):
        """The Plugin Manager fetches <site>/controllers.json: without it the Controllers list is empty."""
        root = os.path.dirname(HERE)
        with tempfile.TemporaryDirectory() as t:
            json.dump(self.doc(), open(os.path.join(t, "c.json"), "w"))
            subprocess.run([sys.executable, os.path.join(HERE, "catalog_site.py"), "--catalog", os.path.join(HERE, "catalog_site", "fixture-catalog.json"),
                            "--controllers", os.path.join(t, "c.json"), "--out", os.path.join(t, "site")], cwd=root, check=True, capture_output=True)
            self.assertEqual(json.load(open(os.path.join(t, "site", "controllers.json"))), self.doc())

    def test_the_file_must_be_the_right_shape(self):
        for bad in ({}, {"schema": 2, "controllers": []}, {"schema": 1}, []):
            self.assertTrue(self.errs(bad), bad)

    def test_required_pinned_and_https(self):
        for k in ("title", "summary", "author", "license", "repo", "release", "version"):
            e = self.entry(); del e[k]
            self.assertTrue(any("missing '%s'" % k in x for x in self.errs(self.doc(e))), k)
        e = self.entry(); del e["works_with"]
        self.assertTrue(any("missing 'works_with'" in x for x in self.errs(self.doc(e))))
        e = self.entry(); e["download"]["url"] = "http://x/y.zip"
        self.assertTrue(any("download" in x for x in self.errs(self.doc(e))))
        e = self.entry(); e["download"]["sha256"] = "AB" * 32
        self.assertTrue(any("download" in x for x in self.errs(self.doc(e))))
        e = self.entry(); e["works_with"] = []
        self.assertTrue(any("works_with" in x for x in self.errs(self.doc(e))))

    def test_kind_script_is_a_lua_script_without_a_controller(self):
        """kind script: a Lua-only device script that is not a MIDI controller mapping: no works_with, no controller in the device report."""
        e = self.entry(); e["kind"] = "script"; del e["works_with"]; del e["tested"][0]["controller"]
        self.assertEqual(self.errs(self.doc(e)), [])
        e = self.entry(); e["kind"] = "script"; del e["works_with"]; del e["tested"][0]["controller"]; e["works_with"] = ["MPC"]
        self.assertEqual(self.errs(self.doc(e)), [])          # optional, when it names the .ini device line
        e = self.entry(); e["kind"] = "script"; del e["works_with"]; del e["tested"][0]["controller"]; e["works_with"] = []
        self.assertTrue(any("works_with" in x for x in self.errs(self.doc(e))))
        e = self.entry(); e["kind"] = "addin"
        self.assertTrue(any("kind must be one of" in x for x in self.errs(self.doc(e))))
        e = self.entry(); del e["works_with"]
        self.assertTrue(any("missing 'works_with'" in x for x in self.errs(self.doc(e))))   # default kind is controller

    def test_install_block_names_plain_folder_and_script(self):
        for bad in ({"type": "launcher"}, {"folder": "a b"}, {"folder": "../x"}, {"script": "x'y"}, {"min_os": "three"}, {"folder": ""}):
            e = self.entry(); e["install"].update(bad)
            self.assertTrue(any("install must be" in x for x in self.errs(self.doc(e))), bad)
        e = self.entry(); del e["install"]
        self.assertTrue(any("install must be" in x for x in self.errs(self.doc(e))))

    def test_a_script_name_is_used_once_and_so_is_an_id_and_a_folder(self):
        a, b = self.entry("fx-one", "same"), self.entry("fx-two", "same")
        self.assertTrue(any("loads only one script" in x for x in self.errs(self.doc(a, b))))
        c = self.entry("fx-one", "one"); d = self.entry("fx-two", "two")
        self.assertTrue(any("folder 'FXPad'" in x for x in self.errs(self.doc(c, d))))
        d["install"]["folder"] = "Other"
        self.assertEqual(self.errs(self.doc(c, d)), [])
        self.assertTrue(any("duplicate id" in x for x in self.errs(self.doc(c, self.entry("fx-one", "three")))))

    def test_a_real_device_report_for_this_version_is_needed(self):
        e = self.entry(); e["tested"] = []
        self.assertTrue(any("tested needs" in x for x in self.errs(self.doc(e))))
        e = self.entry(); e["tested"][0]["version"] = "0.9.0"
        self.assertTrue(any("no complete device report" in x for x in self.errs(self.doc(e))))
        e = self.entry(); e["tested"][0]["covered"] = ["install"]
        self.assertTrue(any("covered is missing" in x for x in self.errs(self.doc(e))))
        for k, v in (("firmware", "latest"), ("device", "A Toaster"), ("controller", "")):
            e = self.entry(); e["tested"][0][k] = v
            self.assertTrue(any("tested[0]" in x for x in self.errs(self.doc(e))), k)

    def test_content_claims(self):
        for k in ("source_complete", "no_manufacturer_branding"):
            e = self.entry(); e["content"][k] = False
            self.assertTrue(any("content.%s" % k in x for x in self.errs(self.doc(e))), k)
        e = self.entry(); e["install"]["checksum"] = "ab" * 32
        self.assertTrue(any("checksum" in x for x in self.errs(self.doc(e))))

    def test_models_when_given_are_standalone_models(self):
        e = self.entry(); e["models"] = ["MPC Live III", "Force"]
        self.assertEqual(self.errs(self.doc(e)), [])
        e["models"] = ["MPC Software"]
        self.assertTrue(any("models" in x for x in self.errs(self.doc(e))))

    def test_the_details_are_on_the_workflow_page_and_each_shelf_points_to_them(self):
        root = os.path.dirname(HERE)
        js = open(os.path.join(HERE, "catalog_proto", "app.js"), encoding="utf-8").read()
        for anchor in ("a-controller-script", "a-launcher-app", "an-alternative-os", "a-desktop-tool-not-a-plugin"):
            self.assertIn("workflow.html#" + anchor, js, anchor)
        wf = open(os.path.join(root, "catalog", "pages", "workflow.md"), encoding="utf-8").read()
        for need in ("### A controller script", "### A launcher app", "### An alternative OS", "### A desktop tool, not a plugin?", "package_controller.py", "controllers_check.py",
                     "device_apps_check.py", "catalog-add-entry", "With an AI agent (recommended)", "UNVERIFIED CONTROLLER SCRIPTS"):
            self.assertIn(need, wf, need)

    def test_it_is_published_prechecked_and_in_the_browse_index(self):
        import catalog_build, catalog_browse
        self.assertIn("controllers.json", catalog_build.CATALOG_FILES)
        listed = json.load(open(os.path.join(os.path.dirname(HERE), "catalog", "controllers.json"), encoding="utf-8"))["controllers"]
        self.assertEqual([s["id"] for s in catalog_browse.controller_scripts()], [s["id"] for s in listed])
        wf = open(os.path.join(os.path.dirname(HERE), ".github", "workflows", "catalog.yml"), encoding="utf-8").read()
        self.assertIn("controllers_check.py", wf)


class PackageControllerTest(unittest.TestCase):
    """tools/package_controller.py: a script folder in, a reproducible zip and a catalog entry out, with the rules the Plugin Manager enforces."""

    def folder(self, ini="[info]\ndevice=Pad One\nmanufacturer=Acme\nscript=pad.lua\nscriptVersion=1.0\n", lua="pad = {}\n", extra=()):
        d = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, d, True)
        open(os.path.join(d, "pad.ini"), "w").write(ini)
        if lua is not None:
            open(os.path.join(d, "pad.lua"), "w").write(lua)
        for n in extra:
            open(os.path.join(d, n), "w").write("x")
        return d

    def test_a_script_with_a_helper_is_sent_to_the_other_packager(self):
        import package_controller
        for name, data in (("libpad.so", b"\x7fELF\x01"), ("extra.lua", b'package.loadlib("x", "*")\n')):
            d = self.folder()
            self.assertEqual(package_controller.inspect(d)[0], [])
            open(os.path.join(d, name), "wb").write(data)
            self.assertTrue(any("release_devices.py" in e for e in package_controller.inspect(d)[0]), name)

    def test_a_good_folder_packages_and_its_entry_passes_the_checker_once_filled_in(self):
        d, out = self.folder(), tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, out, True)
        errs, (path, sha, entry) = package_controller.build(d, "PadOne", "1.0.0", out)
        self.assertEqual(errs, [])
        with zipfile.ZipFile(path) as z:
            self.assertEqual(sorted(z.namelist()), ["PadOne/pad.ini", "PadOne/pad.lua"])
        self.assertEqual(entry["install"], {"type": "controller", "folder": "PadOne", "script": "pad", "min_os": "3.11"})
        self.assertEqual(entry["works_with"], ["Pad One"])
        entry.update(title="Pad One", summary="Pads.", author="a", license="MIT", repo="o/p", release="https://github.com/o/p/releases/tag/v1.0.0")
        entry["tested"][0].update(by="t", date="2026-12-22", device="MPC Live III")
        self.assertEqual(controllers_check.check({"schema": 1, "controllers": [entry]})[0], [])
        errs2, (path2, sha2, _) = package_controller.build(d, "PadOne", "1.0.0", out)
        self.assertEqual(sha, sha2)   # reproducible

    def test_a_script_kind_entry_has_no_controller_to_name(self):
        """--kind script: a Lua-only device script that is not a MIDI controller mapping (e.g. a track workflow macro)."""
        d, out = self.folder(), tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, out, True)
        errs, (path, sha, entry) = package_controller.build(d, "DupeTrack", "1.0.0", out, kind="script")
        self.assertEqual(errs, [])
        self.assertEqual(entry["kind"], "script")
        self.assertNotIn("works_with", entry)
        self.assertNotIn("controller", entry["tested"][0])
        self.assertEqual(entry["install"], {"type": "controller", "folder": "DupeTrack", "script": "pad", "min_os": "3.11"})
        entry.update(title="DupeTrack", summary="Duplicate a track with its MIDI.", author="a", license="MIT", repo="o/p",
                     release="https://github.com/o/p/releases/tag/v1.0.0")
        entry["tested"][0].update(by="t", date="2026-12-27", device="MPC One+")
        self.assertEqual(controllers_check.check({"schema": 1, "controllers": [entry]})[0], [])
        self.assertTrue(package_controller.build(d, "PadOne", "1.0.0", out, kind="tool")[0])

    def test_what_is_refused(self):
        bad = {
            "a checksum line": self.folder(ini="[info]\ndevice=X\nscript=pad.lua\nscriptVersion=1.0\nchecksum=" + "ab" * 32 + "\n"),
            "no script key": self.folder(ini="[info]\ndevice=X\nscriptVersion=1.0\n"),
            "the lua missing": self.folder(lua=None),
            "a script in another folder": self.folder(ini="[info]\ndevice=X\nscript=sub/pad.lua\nscriptVersion=1.0\n"),
            "an upper-case extension": self.folder(ini="[info]\ndevice=X\nscript=pad.LUA\nscriptVersion=1.0\n"),
            "binary Lua": self.folder(lua="a\0b"),
            "a space in the script name": None,
        }
        for why, d in bad.items():
            if d:
                self.assertTrue(package_controller.inspect(d)[0], why)
        d = self.folder(ini="[info]\ndevice=X\nscript=my pad.lua\nscriptVersion=1.0\n", lua=None)
        open(os.path.join(d, "my pad.lua"), "w").write("x = 1")
        self.assertTrue(any("letters, digits" in e for e in package_controller.inspect(d)[0]))
        d2 = self.folder()
        os.mkdir(os.path.join(d2, "sub"))
        self.assertTrue(any("sub-folders" in e for e in package_controller.inspect(d2)[0]))
        self.assertTrue(package_controller.build(self.folder(), "Bad Name", "1.0.0", tempfile.mkdtemp())[0])
        self.assertTrue(package_controller.build(self.folder(), "PadOne", "1.0", tempfile.mkdtemp())[0])


class AltOsTest(unittest.TestCase):
    """tools/device_apps_check.py and the Apps tab (MPC Sample OS / Apps): entry requirements agreed in issue #958."""

    SHA = "ab" * 32

    def doc(self):
        return {"schema": 1, "systems": [{
            "id": "test-os", "title": "Test OS", "device": "mpc-sample", "summary": "A groovebox OS.", "author": "Someone", "license": "AGPL-3.0-only",
            "repo": "o/test-os", "release": "https://github.com/o/test-os/releases/tag/v1.0.0", "version": "1.0.0",
            "download": {"url": "https://github.com/o/test-os/releases/download/v1.0.0/test-os-sd.zip", "sha256": self.SHA},
            "stock_firmware": [{"version": "1.3.0.12", "binary_hash": "cd" * 16}],
            "tested": [{"by": "tester", "date": "2026-11-20", "version": "1.0.0", "firmware": "1.3.0.12",
                        "covered": ["first-boot", "normal-use", "return-to-stock", "uninstall"]}],
            "footprint": {"rootfs_writes": False, "without_media": "stock", "uninstall": "Delete the TestOS folder from the card."},
            "boot_skip": "Answer No at the stock autorun prompt.",
            "user_data": {"changes_stock_data": False, "writes_outside": []},
            "content": {"source_complete": True, "third_party_cleared": True, "no_manufacturer_branding": True},
            "flags": {"root": True, "kernel_modules": False, "usb_gadget": False,
                      "network": [{"port": 80, "auth": False, "purpose": "web upload over USB"}]},
            "flags_reviewed": {"by": "a-maintainer", "date": "2026-11-21", "flags": ["root", "network"]}}]}

    def errs(self, doc):
        return device_apps_check.check(doc)[0]

    def test_repo_file_and_valid_entry(self):
        root = os.path.dirname(HERE)
        self.assertEqual(device_apps_check.check(json.load(open(os.path.join(root, "catalog", "device_apps.json"))))[0], [])
        self.assertEqual(self.errs(self.doc()), [])

    def test_device_report_must_cover_everything_for_the_listed_version(self):
        d = self.doc(); d["systems"][0]["tested"][0]["covered"].remove("return-to-stock")
        self.assertTrue(any("missing return-to-stock" in x for x in self.errs(d)))
        d = self.doc(); d["systems"][0]["tested"][0]["version"] = "0.9.0"
        self.assertTrue(any("no complete device report" in x for x in self.errs(d)))
        d = self.doc(); d["systems"][0]["tested"] = []
        self.assertTrue(any("at least one device report" in x for x in self.errs(d)))
        d = self.doc(); d["systems"][0]["tested"][0]["firmware"] = "2.0"
        self.assertTrue(any("stock_firmware's versions" in x for x in self.errs(d)))

    def test_system_and_user_data_left_alone_and_content_cleared(self):
        for path, val, msg in ((("footprint", "rootfs_writes"), True, "rootfs_writes"), (("footprint", "without_media"), "custom", "without_media"),
                               (("user_data", "changes_stock_data"), True, "changes_stock_data"), (("content", "third_party_cleared"), False, "third_party_cleared"),
                               (("content", "no_manufacturer_branding"), None, "no_manufacturer_branding")):
            d = self.doc(); d["systems"][0][path[0]][path[1]] = val
            self.assertTrue(any(msg in x for x in self.errs(d)), msg)
        d = self.doc(); d["systems"][0]["download"]["sha256"] = "x"
        self.assertTrue(any("download needs" in x for x in self.errs(d)))
        d = self.doc(); del d["systems"][0]["boot_skip"]
        self.assertIn("systems[0]: missing 'boot_skip'", self.errs(d))

    def test_flags_need_a_matching_maintainer_review(self):
        d = self.doc(); d["systems"][0]["flags"]["kernel_modules"] = True
        self.assertTrue(any("flags_reviewed" in x and "kernel_modules" in x for x in self.errs(d)))
        d = self.doc(); del d["systems"][0]["flags_reviewed"]
        self.assertTrue(any("flags_reviewed" in x for x in self.errs(d)))
        d = self.doc(); s = d["systems"][0]; s["flags"] = {"root": False, "kernel_modules": False, "usb_gadget": False, "network": []}; del s["flags_reviewed"]
        self.assertEqual(self.errs(d), [])
        d = self.doc(); del d["systems"][0]["flags"]["usb_gadget"]
        self.assertTrue(any("flags must say" in x for x in self.errs(d)))

    def tool(self):
        """A launcher tool (the Plugin Manager's own entry has this shape): beside the stock app, installed by the Plugin Manager."""
        return {"schema": 1, "systems": [{
            "kind": "tool", "id": "test-tool", "title": "Test Tool", "device": "mpc", "models": ["MPC Live III", "Force"], "summary": "A tool.",
            "author": "Someone", "license": "MIT", "repo": "o/test-tool", "release": "https://github.com/o/test-tool/releases/tag/v1.0.0", "version": "1.0.0",
            "download": {"url": "https://github.com/o/test-tool/releases/download/v1.0.0/test-tool.zip", "sha256": self.SHA},
            "install": {"type": "launcher", "folder": "test-tool", "min_os": "3.11"},
            "uninstall": "Delete the test-tool folder from Launchers.",
            "tested": [{"by": "tester", "date": "2026-12-22", "version": "1.0.0", "firmware": "3.11.0.12", "device": "MPC Live III",
                        "covered": ["first-run", "normal-use", "uninstall"]}],
            "user_data": {"changes_stock_data": False, "writes_outside": ["/data/mpc-addins/test-tool"]},
            "content": {"source_complete": True, "third_party_cleared": True, "no_manufacturer_branding": True},
            "flags": {"root": False, "kernel_modules": False, "usb_gadget": False, "network": []}}]}

    def test_a_tool_replaces_nothing_and_is_installed_by_the_manager(self):
        self.assertEqual(self.errs(self.tool()), [])
        d = self.tool(); del d["systems"][0]["install"]
        self.assertTrue(any("install must be" in x for x in self.errs(d)))
        for bad in ({"type": "launcher", "folder": "Bad Folder", "min_os": "3.11"}, {"type": "launcher", "folder": "t", "min_os": "newest"}, {"type": "script", "folder": "t", "min_os": "3.11"}):
            d = self.tool(); d["systems"][0]["install"] = bad
            self.assertTrue(any("install must be" in x for x in self.errs(d)), bad)
        d = self.tool(); d["systems"][0]["boot_skip"] = "x"
        self.assertTrue(any("for an alternative OS" in x for x in self.errs(d)))
        d = self.tool(); d["systems"][0]["tested"][0]["covered"].remove("first-run")
        self.assertTrue(any("missing first-run" in x for x in self.errs(d)))
        d = self.tool(); del d["systems"][0]["uninstall"]
        self.assertIn("systems[0]: missing 'uninstall'", self.errs(d))
        d = self.tool(); d["systems"][0]["kind"] = "plugin"
        self.assertTrue(any("kind must be" in x for x in self.errs(d)))
        d = self.tool(); d["systems"][0]["install"]["conflicts"] = ["pm-app"]
        self.assertEqual(self.errs(d), [])
        for bad in ("pm-app", ["Bad Id"], [3]):
            d = self.tool(); d["systems"][0]["install"]["conflicts"] = bad
            self.assertTrue(any("install.conflicts" in x for x in self.errs(d)), bad)
        # the content, user data and review rules are the same as for an alternative OS
        d = self.tool(); d["systems"][0]["content"]["source_complete"] = False
        self.assertTrue(any("source_complete" in x for x in self.errs(d)))
        d = self.tool(); d["systems"][0]["flags"]["root"] = True
        self.assertTrue(any("flags_reviewed" in x for x in self.errs(d)))

    BLACKOUT = [{"name": "TUI.Screensaver.Timeout", "purpose": "idle time before the screen turns off on wall power"},
                {"name": "TUI.Screensaver.BatteryTimeout", "purpose": "idle time before the screen turns off on battery"}]

    def changes_settings(self, kind="tool"):
        """An entry that changes two MPC settings (issue #2046, Blackout), listed and reviewed."""
        d = self.tool() if kind == "tool" else self.doc()
        s = d["systems"][0]
        s["user_data"].update(changes_stock_data=True, mpc_settings=[dict(m) for m in self.BLACKOUT])
        s["mpc_settings_reviewed"] = {"by": "a-maintainer", "date": "2026-12-26", "settings": ["TUI.Screensaver.BatteryTimeout", "TUI.Screensaver.Timeout"]}
        return d

    def test_listed_and_reviewed_mpc_settings_may_change(self):
        for kind in ("tool", "os"):
            self.assertEqual(self.errs(self.changes_settings(kind)), [], kind)
        # true without a list, or with an empty or malformed one
        for bad in (None, [], [{"name": "TUI.Screensaver.Timeout"}], [{"name": "bad name", "purpose": "x"}], [{"name": "A.b", "purpose": " "}],
                    [{"name": "A.b", "purpose": "x"}, {"name": "A.b", "purpose": "y"}], [{"name": "A.b", "purpose": "x", "value": 3}], ["A.b"], "A.b"):
            d = self.changes_settings(); ud = d["systems"][0]["user_data"]
            if bad is None:
                del ud["mpc_settings"]
            else:
                ud["mpc_settings"] = bad
            self.assertTrue(any("user_data.mpc_settings must list" in x for x in self.errs(d)), bad)
        # the review must name exactly the settings listed, with a maintainer's login and a date
        d = self.changes_settings(); del d["systems"][0]["mpc_settings_reviewed"]
        self.assertTrue(any("mpc_settings_reviewed needs" in x and "TUI.Screensaver.Timeout" in x for x in self.errs(d)))
        d = self.changes_settings(); d["systems"][0]["mpc_settings_reviewed"]["settings"].pop()
        self.assertTrue(any("mpc_settings_reviewed needs" in x for x in self.errs(d)))
        d = self.changes_settings(); d["systems"][0]["user_data"]["mpc_settings"].append({"name": "TUI.Brightness", "purpose": "x"})
        self.assertTrue(any("mpc_settings_reviewed needs" in x and "TUI.Brightness" in x for x in self.errs(d)), "a new setting needs a new review")
        for k, v in (("by", "not a login!"), ("date", "26/12/2026")):
            d = self.changes_settings(); d["systems"][0]["mpc_settings_reviewed"][k] = v
            self.assertTrue(any("mpc_settings_reviewed needs" in x for x in self.errs(d)), k)
        # false keeps no list or review, and anything but true or false is refused
        d = self.changes_settings(); d["systems"][0]["user_data"]["changes_stock_data"] = False
        e = self.errs(d)
        self.assertTrue(any("only for changes_stock_data true" in x for x in e) and any("mpc_settings_reviewed is only" in x for x in e))
        for v in (None, "yes", 1):
            d = self.tool(); d["systems"][0]["user_data"]["changes_stock_data"] = v
            self.assertTrue(any("changes_stock_data must be false" in x for x in self.errs(d)), v)

    def test_card_shows_the_mpc_settings_it_changes(self):
        import catalog_site
        html = catalog_site.device_apps_cards(self.changes_settings())
        for needle in ('<span class="tag warn">Changes MPC settings</span>', "<code>TUI.Screensaver.Timeout</code>: idle time before the screen turns off on wall power",
                       "<code>TUI.Screensaver.BatteryTimeout</code>", "<dt>Settings reviewed</dt><dd>a-maintainer, 2026-12-26</dd>"):
            self.assertIn(needle, html)
        html = catalog_site.device_apps_cards(self.tool())
        self.assertNotIn("Changes MPC settings", html)
        self.assertNotIn("Settings reviewed", html)

    def test_an_alternative_os_is_never_installed(self):
        d = self.doc(); d["systems"][0]["install"] = {"type": "launcher", "folder": "test-os", "min_os": "3.11"}
        self.assertTrue(any("never installed" in x for x in self.errs(d)))

    def test_bundled_plugins_are_pinned_catalog_entries(self):
        d = self.doc(); d["systems"][0]["bundled_plugins"] = [{"id": "no-such-plugin", "version": "1.0.0", "sha256": self.SHA}]
        self.assertEqual(self.errs(d), [])
        plugins = os.path.join(os.path.dirname(HERE), "catalog", "plugins")
        self.assertTrue(any("not a catalog plugin" in x for x in device_apps_check.check(d, plugins)[0]))
        d["systems"][0]["bundled_plugins"][0]["sha256"] = ""
        self.assertTrue(any("bundled_plugins[0]" in x for x in self.errs(d)))

    def test_device_and_models(self):
        d = self.doc(); d["systems"][0]["device"] = "force"
        self.assertTrue(any("device must be one of" in x for x in self.errs(d)))
        d = self.doc(); s = d["systems"][0]; s["device"] = "mpc"
        self.assertTrue(any("models must list" in x for x in self.errs(d)))
        s["models"] = ["MPC Live II", "MPC One"]
        self.assertTrue(any("device must be one of the entry's models" in x for x in self.errs(d)))
        s["tested"][0]["device"] = "MPC One"
        self.assertEqual(self.errs(d), [])
        s["models"].append("MPC Sample")
        self.assertTrue(any("models must list" in x for x in self.errs(d)))
        d = self.doc(); d["systems"][0]["models"] = ["MPC One"]
        self.assertTrue(any("only for device" in x for x in self.errs(d)))

    def test_card_shows_flags_report_and_download(self):
        import catalog_site
        html = catalog_site.device_apps_cards(self.doc())
        for needle in ("Runs as root", "port 80 (no auth)", "1.0.0 by tester on stock 1.3.0.12, 2026-11-20", "Answer No at the stock autorun prompt.",
                       "test-os-sd.zip", self.SHA, "a-maintainer, 2026-11-21"):
            self.assertIn(needle, html)
        self.assertIn('data-device="mpc-sample"', html)

    def test_site_tab(self):
        root = os.path.dirname(HERE)
        with tempfile.TemporaryDirectory() as t:
            json.dump(self.doc(), open(os.path.join(t, "os.json"), "w"))
            subprocess.run([sys.executable, os.path.join(HERE, "catalog_site.py"), "--catalog", os.path.join(HERE, "catalog_site", "fixture-catalog.json"),
                            "--device-apps", os.path.join(t, "os.json"), "--out", os.path.join(t, "site")], cwd=root, check=True, capture_output=True)
            html = open(os.path.join(t, "site", "index.html"), encoding="utf-8").read()
            self.assertTrue(os.path.isfile(os.path.join(t, "site", "device_apps.json")))
        self.assertIn('id="tab-devapps"', html)
        self.assertIn("<h2>Test OS</h2>", html)
        self.assertNotIn("/*DEVICE_APPS_HTML*/", html)


class MirrorTest(unittest.TestCase):
    """tools/catalog_mirror.py: the copy of the site that keeps the old catalog address alive after the repo moves."""

    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.site = os.path.join(self.tmp, "site")
        os.makedirs(os.path.join(self.site, "p"))
        for name, text in (("catalog.json", '{"schema":1}'), ("catalog.tsv", "#mpc-catalog-tsv 1\n"), ("patches.json", "{}"), ("sync.sh", "echo"),
                           ("mpc-store.sh", "echo"), ("feed.xml", "<feed/>"), ("index.html", "<h1>real page</h1>"), ("install.html", "<h1>install</h1>"),
                           ("p/acid.html", "<h1>acid</h1>"), ("secret.txt", "not a data file")):
            with open(os.path.join(self.site, name), "w") as f:
                f.write(text)
        self.out = os.path.join(self.tmp, "host", "mpc-vst-plugins")
        self.base = "https://open-mpc.github.io/mpc-vst-plugins/"

    def run_mirror(self, *extra, base=None):
        return subprocess.run([sys.executable, os.path.join(HERE, "catalog_mirror.py"), "--site", self.site, "--out", self.out,
                               "--new-base", base or self.base, *extra], capture_output=True, text=True)

    def test_data_files_are_copied_verbatim_and_pages_become_redirects(self):
        r = self.run_mirror()
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        for name in ("catalog.json", "catalog.tsv", "patches.json", "sync.sh", "mpc-store.sh", "feed.xml"):
            self.assertEqual(open(os.path.join(self.out, name)).read(), open(os.path.join(self.site, name)).read(), name)
        self.assertFalse(os.path.exists(os.path.join(self.out, "secret.txt")), "only the listed data files are copied")
        self.assertIn('url=https://open-mpc.github.io/mpc-vst-plugins/"', open(os.path.join(self.out, "index.html")).read())
        self.assertIn("https://open-mpc.github.io/mpc-vst-plugins/install.html", open(os.path.join(self.out, "install.html")).read())
        self.assertIn("https://open-mpc.github.io/mpc-vst-plugins/p/acid.html", open(os.path.join(self.out, "p", "acid.html")).read())
        self.assertNotIn("real page", open(os.path.join(self.out, "index.html")).read())

    def test_the_output_folder_is_replaced_so_removed_files_do_not_linger(self):
        os.makedirs(self.out)
        open(os.path.join(self.out, "old-plugin.html"), "w").write("stale")
        self.assertEqual(self.run_mirror().returncode, 0)
        self.assertFalse(os.path.exists(os.path.join(self.out, "old-plugin.html")))

    def test_refuses_a_bad_base_an_unbuilt_site_and_a_git_checkout(self):
        self.assertNotEqual(self.run_mirror(base="http://x.example/a/").returncode, 0)
        self.assertNotEqual(self.run_mirror(base="https://x.example/a").returncode, 0)
        os.remove(os.path.join(self.site, "catalog.tsv"))
        self.assertIn("not a built site", self.run_mirror().stderr)
        open(os.path.join(self.site, "catalog.tsv"), "w").write("x")
        os.makedirs(os.path.join(self.out, ".git"))
        r = self.run_mirror()
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("refusing", r.stderr)
        self.assertTrue(os.path.isdir(os.path.join(self.out, ".git")), "a git checkout is left untouched")


class AddedDateTest(unittest.TestCase):
    """catalog/added.json completed from the published catalog (2026-12-07): the join date needs no maintainer step."""

    def test_added_with_previous(self):
        import catalog_build
        prev = {"plugins": [{"id": "old", "added": "2026-10-01"}, {"id": "nodate", "added": ""}]}
        es = [{"id": "old"}, {"id": "nodate"}, {"id": "new"}, {"id": "listed"}]
        got = catalog_build.added_with_previous({"listed": "2026-09-01"}, prev, es, today="2026-12-07")
        self.assertEqual(got, {"listed": "2026-09-01", "old": "2026-10-01", "new": "2026-12-07"})
        self.assertEqual(catalog_build.added_with_previous({"a": "x"}, {}, es, today="t"), {"a": "x"})   # no previous: nothing invented
        self.assertEqual(catalog_build.added_with_previous({}, {"plugins": []}, es[:1], today="t"), {es[0]["id"]: "t"})   # an empty feed's first entry


class TagVocabularyTest(unittest.TestCase):
    """catalog/tags.json (2026-12-07): one vocabulary for registry entries and listings; check_entry refuses anything else."""

    def setUp(self):
        import catalog_build
        self.cb = catalog_build

    def test_the_vocabulary_file_is_consistent(self):
        doc = json.load(open(self.cb.TAGS_FILE))
        seen = {}
        for g in doc["groups"]:
            self.assertTrue(g["label"] and re.fullmatch(r"[a-z-]+", g["id"]), g)
            for t in g["tags"]:
                self.assertRegex(t, self.cb.ID.pattern)
                self.assertNotIn(t, seen, "%s is in groups %s and %s" % (t, seen.get(t), g["id"]))
                seen[t] = g["id"]
        for a, t in doc["aliases"].items():
            self.assertNotIn(a, seen, "alias %s is also a tag" % a)
            self.assertIn(t, seen, "alias %s points at %s, which is in no group" % (a, t))
        for t in doc["retired"]:
            self.assertNotIn(t, seen)

    def test_tag_rules(self):
        e = dict(BuildTest.ENTRY, kind="effect", style="reverb", tags=["ambient", "shimmer"])
        self.assertEqual(self.cb.check_entry(e), [])
        cases = {"lofi": "spelled 'lo-fi'", "gen2": "works out itself", "reverb": "repeats its style", "effect": "repeats its kind",
                 "shimer": "use 'shimmer'", "zzqx": "add it to the group"}
        for bad, why in cases.items():
            p = self.cb.check_entry(dict(e, tags=["ambient", bad]))
            self.assertTrue(any(why in x for x in p), (bad, p))
        self.assertTrue(any("at least 2" in x for x in self.cb.check_entry(dict(e, tags=["ambient"]))))
        self.assertTrue(any("missing tags" in x for x in self.cb.check_entry(dict(e, tags=[]))))
        self.assertTrue(any("missing style" in x for x in self.cb.check_entry({k: v for k, v in e.items() if k != "style"})))
        self.assertTrue(any("repeat" in x for x in self.cb.check_entry(dict(e, tags=["ambient", "ambient"]))))
        midi = dict(BuildTest.ENTRY, role="midi", style="generative", tags=["midi", "euclidean"])
        self.assertTrue(any("MIDI role" in x for x in self.cb.check_entry(midi)))

    def test_listings_use_the_same_vocabulary(self):
        import catalog_listings
        ok = self.cb.tag_problems({"kind": "effect", "tags": ["vocal", "pitch-correction"]})
        self.assertEqual(ok, [])
        self.assertTrue(self.cb.tag_problems({"kind": "effect", "tags": ["synths"]}))
        self.assertIs(catalog_listings.catalog_build, self.cb)

    def test_tag_map_and_suggest(self):
        import tag_map
        vocab = tag_map.load_vocab()
        e = {"kind": "effect", "style": "delay", "tags": ["lofi", "delay", "gen2", "tape", "echo"],
             "name": "Tape Thing", "summary": "A tape delay with wow and flutter, a spring reverb and a looper."}
        self.assertEqual(tag_map.map_tags(e, vocab), ["lo-fi", "tape"])
        sug = tag_map.suggest(e, vocab, counts={"spring": 5, "looper": 9, "reverb": 50, "flutter": 3})
        self.assertEqual(sug[:2], ["reverb", "looper"])
        self.assertNotIn("tape", sug)
        self.assertNotIn("delay", sug)   # its own style

    def test_precheck_shows_tag_groups_and_suggestions(self):
        import catalog_precheck
        e = {"id": "x", "kind": "effect", "style": "delay", "tags": ["tape", "lo-fi"], "name": "X",
             "summary": "A tape delay with a spring reverb."}
        rows = catalog_precheck.tag_rows(e)
        self.assertTrue(all(level == catalog_precheck.NOTE for level, _ in rows), rows)
        self.assertIn("`lo-fi` (Character)", rows[0][1])
        self.assertTrue(any("`reverb`" in t for _, t in rows[1:]), rows)

    def test_precheck_comment_fits_github(self):
        import catalog_precheck
        short = "a\nb\n"
        self.assertEqual(catalog_precheck.fit_comment(short), short)
        big = "".join("- row %d\n" % i for i in range(20000))
        cut = catalog_precheck.fit_comment(big)
        self.assertLessEqual(len(cut), catalog_precheck.MAX_COMMENT)
        self.assertIn("job summary", cut)
        self.assertTrue(cut.startswith("- row 0\n"))

    def test_precheck_describes_a_vocabulary_change(self):
        import catalog_precheck
        old = json.dumps({"groups": [{"id": "sound", "label": "Character", "tags": ["lo-fi"]}], "aliases": {}})
        new = json.dumps({"groups": [{"id": "sound", "label": "Character", "tags": ["lo-fi", "dusty"]}], "aliases": {"lofi": "lo-fi"}})
        t = catalog_precheck.vocab_change(old, new)
        self.assertIn("adds `dusty` (Character)", t)
        self.assertIn("`lofi` -> `lo-fi`", t)
        self.assertIn("not valid JSON", catalog_precheck.vocab_change(old, "{"))

    def test_the_page_gets_the_groups_and_aliases(self):
        import catalog_site
        doc = json.loads(catalog_site.tag_groups())
        self.assertEqual(doc["aliases"]["lofi"], "lo-fi")
        self.assertIn("Inspired by", [g["label"] for g in doc["groups"]])
        html = catalog_site.render({"schema": 1, "generated": "g", "plugins": []})
        self.assertNotIn("/*TAG_GROUPS*/", html)

    def test_registry_is_on_the_vocabulary(self):
        import tag_map
        vocab = tag_map.load_vocab()
        for f in tag_map.files():
            e = json.load(open(f))
            self.assertEqual(tag_map.map_tags(e, vocab), e.get("tags", []), "%s: run tools/tag_map.py --apply" % f)


class PrecheckTest(Base):
    """tools/catalog_precheck.py: the mechanical part of a catalog PR review, offline (a fake GitHub, no network)."""
    def setUp(self):
        super().setUp()
        import catalog_precheck
        self.pc = catalog_precheck

    def entry(self, **kw):
        e = {"id": "test-synth", "name": "Test Synth", "author": "Acme", "repo": "acme/test-synth", "kind": "instrument",
             "license": "MIT", "summary": "A test synth.", "style": "polysynth", "tags": ["analog", "pads"]}
        e.update(kw)
        return e

    def fake_gh(self, zpath, tested=(), tags=("v1.0.0",), prerelease=False):
        class GH:
            def list_releases(_, repo):
                return [{"tag_name": "v1.2.0", "prerelease": prerelease, "draft": False,
                         "assets": [{"name": os.path.basename(zpath), "size": os.path.getsize(zpath),
                                     "browser_download_url": "https://example.invalid/" + os.path.basename(zpath)}]}]

            def list_tags(_, repo):
                return [{"name": t, "sha": "0" * 40} for t in tags]

            def tested(_, repo):
                return list(tested)

            def download(_, asset, dest):
                shutil.copyfile(zpath, dest)
        return GH()

    @staticmethod
    def probe_ok(url):
        return 200, "image/png", 4096, (1280, 628)

    def levels(self, rows):
        return [l for l, _ in rows]

    def test_tier_of_change(self):
        t = self.pc.tier_of_change
        e = self.entry()
        self.assertEqual(t(None, e)[0], 2)
        self.assertEqual(t(e, dict(e, screenshot="https://x"))[0], 1)
        self.assertEqual(t(e, dict(e, summary="New text.", tags=["a"]))[0], 1)
        self.assertEqual(t(e, dict(e, asset_pattern="*-mpc-aarch64.zip"))[0], 2)
        self.assertEqual(t(e, dict(e, featured=True))[0], 3)
        self.assertEqual(t(e, dict(e, author="Someone"))[0], 3)
        self.assertEqual(t(e, dict(e, collection="c"))[0], 3)

    def test_screenshot_pinning(self):
        s = self.pc.screenshot_rows
        own = {"acme/test-synth"}
        raw = "https://raw.githubusercontent.com/acme/test-synth/%s/docs/a.png"
        lv = lambda url, tags=None: self.levels(s(self.entry(screenshot=url), tags, self.probe_ok, own))
        self.assertIn(self.pc.FAIL, lv(raw % "main"))
        self.assertIn(self.pc.FAIL, lv("https://raw.githubusercontent.com/acme/test-synth/refs/heads/main/a.png"))
        self.assertNotIn(self.pc.FAIL, lv(raw % ("a" * 40)))
        self.assertNotIn(self.pc.CHECK, lv(raw % ("a" * 40)))
        self.assertNotIn(self.pc.CHECK, lv(raw % "v1.0.0", {"v1.0.0"}))
        self.assertIn(self.pc.CHECK, lv(raw % "v9.9.9", {"v1.0.0"}))
        self.assertIn(self.pc.CHECK, lv("https://example.github.io/a.png"))
        self.assertIn(self.pc.CHECK, lv("https://raw.githubusercontent.com/other/repo/%s/a.png" % ("b" * 40)))
        self.assertEqual(self.levels(s(self.entry(), None, self.probe_ok, own)), [self.pc.NOTE])
        bad = lambda url: (404, "", 0, None)
        self.assertIn(self.pc.FAIL, self.levels(s(self.entry(screenshot=raw % ("a" * 40)), None, bad, own)))
        html = lambda url: (200, "text/html", 10, None)
        self.assertIn(self.pc.FAIL, self.levels(s(self.entry(screenshot=raw % ("a" * 40)), None, html, own)))

    @staticmethod
    def make_png(w=64, h=32, rgb=(30, 30, 30)):
        import struct
        import zlib
        raw = b"".join(b"\x00" + bytes(rgb) * w for _ in range(h))
        chunk = lambda t, d: struct.pack(">I", len(d)) + t + d + struct.pack(">I", zlib.crc32(t + d) & 0xffffffff)
        return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0))
                + chunk(b"IDAT", zlib.compress(raw)) + chunk(b"IEND", b""))

    def test_brand_hits(self):
        b = self.pc.brand_hits
        self.assertEqual(b("ROLAND JUNO-106 chorus\nKorg"), ["Juno", "Korg", "Roland"])
        self.assertEqual(b("Boss, Moog and Akai Pro"), ["Akai", "Boss", "Moog"])
        self.assertEqual(b("Native Instruments"), ["Native Instruments"])
        self.assertEqual(b("Cutoff Resonance Envelope bossa korgy"), [])   # whole words only
        self.assertEqual(b(""), [])
        self.assertEqual(b(None), [])

    def test_ocr_rows(self):
        png = self.make_png()
        lv = lambda data, ocr: self.levels(self.pc.ocr_rows(data, ocr))
        self.assertEqual(lv(png, lambda d: "Roland TR-808 Cutoff"), [self.pc.CHECK])
        text = self.pc.ocr_rows(png, lambda d: "Roland TR-808")[0][1]
        self.assertIn("`Roland`", text); self.assertIn("`TR-808`", text)
        self.assertEqual(lv(png, lambda d: "Cutoff Res Drive"), [self.pc.PASS])
        self.assertEqual(lv(png, lambda d: None), [self.pc.NOTE])        # no tesseract: skipped, never an error
        self.assertEqual(lv(None, lambda d: "Roland"), [self.pc.NOTE])   # image not downloadable
        def boom(d): raise RuntimeError("x")
        self.assertEqual(lv(png, boom), [self.pc.NOTE])

    def test_tesseract_missing_is_skipped(self):
        old = os.environ.get("PATH")
        os.environ["PATH"] = ""
        try:
            self.assertIsNone(self.pc.tesseract_ocr(self.make_png()))
        finally:
            os.environ["PATH"] = old

    def test_thumbnail_markup_is_safe(self):
        t = self.pc.thumbnail_md
        ok = "https://raw.githubusercontent.com/acme/test-synth/%s/docs/a.png" % ("a" * 40)
        self.assertIn('<img src="%s" width="320"' % ok, t(ok))
        for bad in ("https://example.com/a.png", ok + '"onerror="x', ok + ")![x](y", ok + " x", ok + "<script>", "", None):
            self.assertEqual(t(bad), "")

    def test_entry_gets_thumbnail_and_ocr_row(self):
        url = "https://raw.githubusercontent.com/acme/test-synth/%s/docs/a.png" % ("a" * 40)
        png = self.make_png()
        z = os.path.join(self.tmp if hasattr(self, "tmp") else tempfile.mkdtemp(), "x.zip")
        with zipfile.ZipFile(z, "w") as zf:
            zf.writestr("a/LICENSE", "MIT License\n\nPermission is hereby granted, free of charge")
        gh = self.fake_gh(z)
        run = lambda ocr, fetch=lambda u: png: self.pc.precheck_entry(
            self.entry(screenshot=url), None, gh, tempfile.mkdtemp(), self.probe_ok, "HEAD", release_checks=False, fetch=fetch, ocr=ocr)
        r = run(lambda d: "KORG Volca")
        self.assertIn("<img", r["thumb"])
        self.assertTrue(any(l == self.pc.CHECK and "`Korg`" in t for l, t in r["rows"]))
        self.assertIn(r["thumb"], self.pc.render([r], "", []))
        r = run(lambda d: "Cutoff")
        self.assertTrue(any(l == self.pc.PASS and "OCR" in t for l, t in r["rows"]))
        r = run(lambda d: None)
        self.assertTrue(any(l == self.pc.NOTE and "OCR skipped" in t for l, t in r["rows"]))
        r = self.pc.precheck_entry(self.entry(screenshot=url), None, gh, tempfile.mkdtemp(), self.probe_ok, "HEAD", release_checks=False)
        self.assertFalse(any("OCR" in t for _, t in r["rows"]))   # no fetch/ocr injected: no OCR row
        bad = lambda u: (404, "", 0, None)
        r = self.pc.precheck_entry(self.entry(screenshot=url), None, gh, tempfile.mkdtemp(), bad, "HEAD", release_checks=False,
                                   fetch=lambda u: png, ocr=lambda d: "Roland")
        self.assertEqual(r["thumb"], "")   # a screenshot that does not load gets no thumbnail and no OCR

    @unittest.skipUnless(shutil.which("tesseract"), "tesseract not installed")
    def test_real_tesseract_reads_a_brand(self):
        try:
            from PIL import Image, ImageDraw, ImageFont
        except ImportError:
            self.skipTest("Pillow not installed")
        import io
        im = Image.new("RGB", (600, 160), "white")
        try:
            font = ImageFont.load_default(size=72)
        except TypeError:
            self.skipTest("Pillow too old for a sized font")
        ImageDraw.Draw(im).text((20, 30), "ROLAND", fill="black", font=font)
        buf = io.BytesIO(); im.save(buf, "PNG")
        self.assertIn("Roland", self.pc.brand_hits(self.pc.tesseract_ocr(buf.getvalue())))

    def test_removing_a_trust_field_fails_loudly(self):
        (lvl, text), = self.pc.removed_trust_rows({"id": "x", "flags_reviewed": ["network"]}, {"id": "x"})
        self.assertEqual(lvl, self.pc.FAIL); self.assertIn("removes `flags_reviewed`", text)
        self.assertEqual(self.pc.removed_trust_rows(None, {"id": "x"}), [])
        self.assertEqual(self.pc.removed_trust_rows({"id": "x"}, {"id": "x", "flags_reviewed": ["network"]}), [])

    def test_flag_rows_name_the_missing_flags_reviewed(self):
        f = {"x.so": {"network": ["socket"], "loads code at runtime": ["dlopen"]}}
        (lvl, text), = self.pc.flag_rows({}, "Z.zip", f)
        self.assertEqual(lvl, self.pc.CHECK)
        self.assertIn('`"flags_reviewed": ["loads code at runtime", "network"]`', text)
        (lvl, text), = self.pc.flag_rows({"flags_reviewed": ["network"]}, "Z.zip", f)
        self.assertIn("(loads code at runtime) in x.so", text)
        (lvl, _), = self.pc.flag_rows({"flags_reviewed": ["network", "loads code at runtime"]}, "Z.zip", f)
        self.assertEqual(lvl, self.pc.PASS)

    def test_flag_row_categories_match_catalog_check_and_json_parses(self):
        import catalog_check
        f = {"x.so": {c: ["x"] for c in catalog_check.RISKY_CALLS}}
        (_, text), = self.pc.flag_rows({}, "Z.zip", f)
        line = text.split("`")[-2]
        self.assertEqual(sorted(json.loads("{%s}" % line)["flags_reviewed"]), sorted(catalog_check.RISKY_CALLS))
        self.assertEqual(sorted(catalog_check.RISKY_CALLS),
                         ["changes the system", "loads code at runtime", "network", "runs programs"])

    def test_licence_families_and_rows(self):
        f = self.pc.license_families
        self.assertEqual(f("GNU GENERAL PUBLIC LICENSE\nVersion 3, 29 June 2007"), {"GPL"})
        self.assertEqual(f("GNU LESSER GENERAL PUBLIC LICENSE"), {"LGPL"})
        # GPL v3 section 13 names the AGPL, and the AGPL and LGPL name the GPL: the first title decides (Griddler, SamplePanzer)
        self.assertEqual(f("GNU GENERAL PUBLIC LICENSE\nVersion 3\n13. Use with the GNU Affero General Public License."), {"GPL"})
        self.assertEqual(f("GNU AFFERO GENERAL PUBLIC LICENSE\nVersion 3\n13. ... the GNU General Public License."), {"AGPL"})
        self.assertEqual(f("GNU LESSER GENERAL PUBLIC LICENSE\nVersion 3\nversion 3 of the GNU General Public License"), {"LGPL"})
        self.assertEqual(f("MIT License\n\nPermission is hereby granted, free of charge, to any person"), {"MIT"})
        self.assertEqual(self.pc.spdx_families("MIT AND GPL-3.0-only"), {"MIT", "GPL"})
        mit = {"licences": {"x/LICENSE": {"MIT"}}, "suspicious": [], "skins": 1}
        gpl = {"licences": {"x/LICENSE": {"GPL"}}, "suspicious": [], "skins": 1}
        none = {"licences": {}, "suspicious": [], "skins": 1}
        self.assertEqual(self.levels(self.pc.licence_rows(self.entry(license="MIT"), mit)), [self.pc.PASS])
        self.assertEqual(self.levels(self.pc.licence_rows(self.entry(license="GPL-3.0-or-later"), gpl)), [self.pc.PASS])
        self.assertEqual(self.levels(self.pc.licence_rows(self.entry(license="GPL-3.0-only"), mit)), [self.pc.CHECK])
        self.assertEqual(self.levels(self.pc.licence_rows(self.entry(license="MIT"), none)), [self.pc.NOTE])
        self.assertEqual(self.levels(self.pc.licence_rows(self.entry(license="GPL-3.0-only"), none)), [self.pc.CHECK])

    def test_zip_scan_flags_roms_and_reads_licences_without_extracting(self):
        z = os.path.join(self.tmp, "x.zip")
        with zipfile.ZipFile(z, "w") as zf:
            zf.writestr("P-1/portable/A/LICENSES/LICENSE", "MIT License\n\nPermission is hereby granted, free of charge, to")
            zf.writestr("P-1/portable/A/roms/midiverb.rom", b"\0" * 16)
            zf.writestr("P-1/portable/A/Plugin Skins/TUI.json", "{}")
        scan = self.pc.zip_scan(z)
        self.assertEqual([os.path.basename(n) for n in scan["suspicious"]], ["midiverb.rom"])
        self.assertEqual(list(scan["licences"].values()), [{"MIT"}])
        self.assertEqual(scan["skins"], 1)

    def test_precheck_entry_new_entry_with_a_valid_release(self):
        z = self.build()
        e = self.entry(summary="A test synth. Tested on MPC Live II.", screenshot="https://raw.githubusercontent.com/acme/test-synth/v1.0.0/a.png")
        gh = self.fake_gh(z, tested=[{"id": "test-synth", "version": "1.2.0", "device": "MPC Live II", "firmware": "3.10.1", "date": "2026-11-26"}])
        with open(z, "rb") as f:
            sha = __import__("hashlib").sha256(f.read()).hexdigest()
        r = self.pc.precheck_entry(e, None, gh, self.tmp, self.probe_ok, "HEAD", {sha})
        text = "\n".join(t for _, t in r["rows"])
        self.assertEqual(r["tier"], 2)
        self.assertNotIn(self.pc.FAIL, self.levels(r["rows"]), text)
        self.assertIn("catalog_check.py --catalog` OK", text)
        self.assertIn(sha, text)
        self.assertIn("matches the PR text", text)
        self.assertIn("record (MPC Live II 1.2.0)", text)

    def test_a_newest_release_without_the_mpc_zips_fails_like_the_build(self):
        """#1577: the newest release had only desktop zips; the pre-check passed on an older one while `build` failed."""
        z = self.build()
        asset = {"name": os.path.basename(z), "size": os.path.getsize(z), "browser_download_url": "https://example.invalid/x"}
        old = {"tag_name": "v1.2.0", "draft": False, "published_at": "2026-12-01T00:00:00Z", "assets": [asset]}
        def new(tag="v1.3.0", names=("Test-1.3.0-Windows.zip",)):
            return {"tag_name": tag, "draft": False, "published_at": "2026-12-10T00:00:00Z",
                    "url": "https://api.github.com/repos/acme/renamed/releases/1", "assets": [{"name": n} for n in names]}
        e = self.entry(asset_pattern="*-mpc-armv7.zip")
        un = self.pc.unmatched_newest
        self.assertEqual(un(e, [new(), old], old)["tag_name"], "v1.3.0")
        self.assertIsNone(un(e, [new(), old], old, shared=True))                 # another entry's release in a shared repo
        self.assertIsNone(un(e, [new("desktop-v0.5.2"), old], old))             # another product: its tags have another prefix
        self.assertIsNone(un(e, [dict(new(), draft=True), old], old))
        self.assertIsNone(un(e, [old], old))
        self.assertIsNone(un(self.entry(), [new(names=("x-mpc-sdk.zip",)), old], old))   # no pattern: the catalog converts an SDK zip
        self.assertEqual(un(self.entry(), [new(), old], old)["tag_name"], "v1.3.0")
        self.assertEqual(self.pc.renamed_repo(e, new()), "acme/renamed")
        self.assertIsNone(self.pc.renamed_repo(e, old))

        class GH:
            def list_releases(_, repo):
                return [new(), old]

            def download(_, a, dest):
                shutil.copy(z, dest)
        rows = self.pc.release_rows(e, GH(), self.tmp, None)
        self.assertEqual(rows[0][0], self.pc.FAIL, rows)
        self.assertIn("newest release `v1.3.0` has no asset matching `*-mpc-armv7.zip`", rows[0][1])
        self.assertIn("Test-1.3.0-Windows.zip", rows[0][1])
        self.assertIn('the repo now answers as acme/renamed: update "repo"', rows[0][1])
        self.assertIn("release `v1.2.0`", rows[1][1])                            # the older zips are still checked

    def test_judgement_rows(self):
        txt = lambda e: "\n".join(t for _, t in self.pc.judgement_rows(e))
        self.assertEqual(self.pc.judgement_rows(self.entry(author="Acme")), [])
        self.assertEqual(self.pc.judgement_rows(self.entry(author="Stampman3000", repo="stampman3000-jpg/x")), [])
        # an author name that differs from the repo owner is normal and no longer flagged
        self.assertEqual(self.pc.judgement_rows(self.entry(author="Stephane Schmitz")), [])
        self.assertIn("not `source_available`", txt(self.entry(license="PolyForm-Noncommercial-1.0.0")))
        self.assertIn("Restricted use", txt(self.entry(license="PolyForm-Noncommercial-1.0.0", source_available=True)))
        self.assertIn("EPROM", txt(self.entry(summary="Needs your own EPROM images (none included).")))
        self.assertIn("user-roms", txt(self.entry(tags=["synth", "user-roms"])))

    def test_readme_sample_note_and_fallback_never_raise_offline(self):
        orig = self.pc.urllib.request.urlopen
        self.pc.urllib.request.urlopen = lambda *a, **k: (_ for _ in ()).throw(OSError("offline"))
        try:
            self.assertIn("not readable", self.pc.readme_sample_note("acme/x"))
        finally:
            self.pc.urllib.request.urlopen = orig
        self.assertTrue(self.pc.ORIGINAL_SAMPLES.search("The built-in samples are synthesised by a script"))
        self.assertFalse(self.pc.ORIGINAL_SAMPLES.search("Plays your WAV files"))

    def test_catalog_reply_renders_known_keys_and_rejects_unknown(self):
        import catalog_reply
        text = catalog_reply.render(["rebuild", "samples"])
        self.assertIn("1. **Rebuild the release.**", text)
        self.assertIn("2. **Bundled audio.**", text)
        self.assertTrue(text.rstrip().endswith("_Generated by [Claude Code](https://claude.ai/code)_"))
        self.assertEqual(catalog_reply.main(["no-such-key"]), 2)
        self.assertEqual(catalog_reply.main(["--list"]), 0)

    def test_precheck_entry_catches_a_testing_claim_without_a_record_and_a_bad_zip(self):
        z = self.build()
        e = self.entry(summary="A test synth. Tested on MPC Live II.")
        r = self.pc.precheck_entry(e, None, self.fake_gh(z, tested=[]), self.tmp, self.probe_ok, "HEAD")
        self.assertTrue(any("no record for `test-synth`" in t for _, t in r["rows"]), r["rows"])
        junk = os.path.join(self.tmp, "Junk-1.0.0-mpc-armv7.zip")
        with open(junk, "wb") as f:
            f.write(b"not a zip")
        r = self.pc.precheck_entry(self.entry(), None, self.fake_gh(junk), self.tmp, self.probe_ok, "HEAD")
        self.assertIn(self.pc.FAIL, self.levels(r["rows"]))

    def test_tier_one_update_does_not_download_the_release(self):
        class NoNet:
            def list_releases(_, repo):
                raise AssertionError("a tier 1 update must not touch the releases")

            def list_tags(_, repo):
                return []

            def tested(_, repo):
                return []
        old = self.entry()
        new = self.entry(summary="A better summary.")
        r = self.pc.precheck_entry(new, old, NoNet(), self.tmp, self.probe_ok, "HEAD")
        self.assertEqual(r["tier"], 1)
        self.assertTrue(any("not re-checked" in t for _, t in r["rows"]))

    def test_tested_records_in_a_repo_with_several_entries_need_an_id(self):
        rows = self.pc.tested_rows(self.entry(summary="Tested on MPC X."), [{"version": "1", "device": "MPC X"}], 3)
        self.assertTrue(any(l == self.pc.CHECK for l, _ in rows), rows)
        rows = self.pc.tested_rows(self.entry(summary="Tested on MPC X."), [{"version": "1", "device": "MPC X"}], 1)
        self.assertEqual(self.levels(rows), [self.pc.PASS])
        rows = self.pc.tested_rows(self.entry(summary="Works."), [], 1)
        self.assertEqual(rows, [])

    def git_repo(self, files_by_commit):
        d = os.path.join(self.tmp, "repo")
        os.makedirs(d, exist_ok=True)
        run = lambda *a: subprocess.run(["git", "-c", "user.email=t@t", "-c", "user.name=t", *a], cwd=d, check=True,
                                        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        run("init", "-q", "-b", "main")
        tags = []
        for i, files in enumerate(files_by_commit):
            for path, content in files.items():
                os.makedirs(os.path.dirname(os.path.join(d, path)), exist_ok=True)
                if os.path.lexists(os.path.join(d, path)):
                    os.remove(os.path.join(d, path))
                if content is None:
                    continue
                if isinstance(content, tuple):          # ("symlink", target)
                    os.symlink(content[1], os.path.join(d, path))
                else:
                    with open(os.path.join(d, path), "w") as f:
                        f.write(content)
            run("add", "-A")
            run("commit", "-q", "-m", "c%d" % i)
            run("tag", "c%d" % i)
            tags.append("c%d" % i)
        return d

    def test_reads_the_pr_through_git_blobs_and_skips_symlinks(self):
        d = self.git_repo([{"catalog/plugins/test-synth.json": json.dumps(self.entry())},
                           {"catalog/plugins/test-synth.json": json.dumps(self.entry(summary="Changed.")),
                            "catalog/plugins/link.json": ("symlink", "/etc/passwd"),
                            "tools/x.py": "print(1)\n"}])
        cwd = os.getcwd()
        os.chdir(d)
        try:
            files = self.pc.diff_files("c0", "c1")
            self.assertIn(("M", "catalog/plugins/test-synth.json"), files)
            self.assertIn(("A", "catalog/plugins/link.json"), files)
            self.assertEqual(self.pc.load_entry("c1", "catalog/plugins/test-synth.json")["summary"], "Changed.")
            self.assertIsNone(self.pc.read_blob("c1", "catalog/plugins/link.json"))   # never followed
            self.assertIsNone(self.pc.read_blob("c1", "catalog/plugins/missing.json"))
            self.assertEqual(self.pc.repo_entry_count("c1", "acme/test-synth"), 1)
        finally:
            os.chdir(cwd)

    def test_report_end_to_end_marks_tier_and_hands_the_rest_to_a_person(self):
        d = self.git_repo([{"catalog/plugins/test-synth.json": json.dumps(self.entry(license="GPL-3.0-only"))},
                           {"catalog/plugins/test-synth.json": json.dumps(self.entry(license="GPL-3.0-only", summary="New.")),
                            "catalog/collections/c.json": "{}", "tools/x.py": "x\n", "catalog/yanked.json": "{}"}])
        out = os.path.join(self.tmp, "report.md")
        script = os.path.join(HERE, "catalog_precheck.py")
        r = subprocess.run([sys.executable, script, "--base", "c0", "--head", "c1", "--out", out, "--registry-check"], cwd=d,
                           capture_output=True, text=True, env=dict(os.environ, GITHUB_TOKEN=""))
        self.assertEqual(r.returncode, 0, r.stderr)
        with open(out) as f:
            report = f.read()
        self.assertTrue(report.startswith("<!-- catalog-precheck -->"))
        self.assertIn("tier 1, entry update (summary)", report)
        self.assertIn("collection `c.json`", report)
        self.assertIn("trust file `catalog/yanked.json`", report)
        self.assertIn("outside catalog/: tier 4", report)
        self.assertIn("is the complete source of the released binary published", report)   # GPL: a person checks
        self.assertIn("### Registry check", report)

    def test_workflow_never_runs_the_pr(self):
        """catalog-precheck.yml is pull_request_target (a fork's PR gets it without approval): it must check out the base, only fetch
        the PR as git objects, and keep PR text out of shell commands. Editing it to do otherwise hands a fork's PR a write token."""
        path = os.path.join(HERE, "..", ".github", "workflows", "catalog-precheck.yml")
        with open(path) as f:
            lines = f.read().splitlines()
        text = "\n".join(lines)
        self.assertIn("pull_request_target:", text)
        self.assertIn("ref: ${{ github.event.pull_request.base.sha }}", text)
        for bad in ("pull_request.head.sha", "pull_request.head.ref", "github.head_ref", "github.event.pull_request.title",
                    "actions/github-script", "npm ", "pip install", "make ", "bash tools/", "sh tools/"):
            self.assertNotIn(bad, text.replace("# ", ""), "the pre-check workflow must not use " + bad)
        in_run, indent = False, 0
        for ln in lines:
            stripped = ln.lstrip()
            cur = len(ln) - len(stripped)
            if in_run and stripped and cur <= indent:
                in_run = False
            if in_run:
                self.assertNotIn("${{", ln, "an expression inside a run: block is shell injection: use env: " + ln.strip())
            if re.match(r"run:\s*[|>]", stripped):
                in_run, indent = True, cur
            elif stripped.startswith("run:") and not stripped.startswith("run: |"):
                self.assertNotIn("${{", ln)
        # only the PR's data is fetched, and only as a ref: nothing is checked out from it
        self.assertEqual(text.count("git fetch"), 1)
        self.assertIn("refs/pull/${PR}/head", text)
        self.assertNotIn("git checkout", text)
        self.assertNotIn("git merge", text)


class MinOsInstallerTest(unittest.TestCase):
    """release.py --min-os: the generated install.sh refuses older firmware before it touches anything (the Plugin Manager's own
    package, so an old Manager on MPC OS 3.9.1 rolls an update back)."""

    def run_installer(self, min_os, osv):
        sub = {"@NAME@": "Plugin Manager", "@SO_NAME@": "x.so", "@SKIN@": "S", "@EXTRAS@": "", "@VERSION@": "2.5.1", "@UID@": "u",
               "@LEGACY_SO@": "/sdcard/vst/x.so", "@USER_DATA@": "", "@RETIRE@": "", "@ID@": "pm", "@MIN_OS@": min_os}
        text = catalog_check.render_installer(open(os.path.join(os.path.dirname(__file__), "release", "install.sh")).read(), sub)
        with tempfile.TemporaryDirectory() as d:
            open(os.path.join(d, "install.sh"), "w", newline="\n").write(text)
            env = dict(os.environ, MPC_INSTALL_TEST="1", MPC_SETTINGS=os.path.join(d, "no-such-settings"), MPC_TEST_OSV=osv)
            r = subprocess.run(["sh", "install.sh", "-y"], cwd=d, env=env, capture_output=True, text=True)
        return r.returncode, r.stderr

    def test_older_firmware_is_refused_and_newer_is_not(self):
        rc, err = self.run_installer("3.10.0", "3.9.1")
        self.assertNotEqual(rc, 0)
        self.assertIn("needs MPC OS 3.10.0 or later; this is 3.9.1. Nothing was changed.", err)
        for osv in ("3.10.0", "3.10.1.12", "3.11.0.12"):
            rc, err = self.run_installer("3.10.0", osv)
            self.assertNotIn("needs MPC OS", err, osv)       # goes on to the next check (here: no MPC.settings)

    def test_no_min_os_means_no_check(self):
        rc, err = self.run_installer("", "3.9.1")
        self.assertNotIn("needs MPC OS", err)


class QualityBarTest(Base):
    """tools/catalog_quality.py and the pre-check's rows for a new entry."""
    def setUp(self):
        super().setUp()
        import catalog_precheck
        import catalog_quality
        self.pc, self.q = catalog_precheck, catalog_quality

    def entry(self, id="rotorz", **kw):
        e = {"id": id, "name": id.title(), "author": "Acme", "repo": "acme/" + id, "kind": "effect", "style": "modulation",
             "screenshot": "https://raw.githubusercontent.com/acme/%s/v1.0.0/a.png" % id,
             "summary": "A spinning horn and drum speaker cabinet with two microphones."}
        e.update(kw)
        return e

    def rows(self, e, others=(), recent=()):
        return self.pc.quality_rows(e, list(others), list(recent))

    def test_a_clean_new_entry_has_no_rows(self):
        other = self.entry("echo", summary="A tape delay with three heads.", style="delay")
        self.assertEqual(self.rows(self.entry(), [other]), ([], []))

    def test_no_screenshot_fails_except_for_an_addin(self):
        self.assertEqual(self.rows(self.entry(screenshot=""))[0][0][0], self.pc.FAIL)
        self.assertEqual(self.rows(self.entry(screenshot="", kind="addin"))[0], [])

    def test_the_same_name_or_screenshot_fails(self):
        for other in (self.entry("other", name="ROTORZ", summary="x"), self.entry("other", screenshot=self.entry()["screenshot"], summary="x")):
            rows, _ = self.rows(self.entry(), [other])
            self.assertEqual([l for l, _ in rows], [self.pc.FAIL], rows)

    def test_a_similar_entry_of_the_same_style_is_shown(self):
        other = self.entry("whirlz", summary="Spinning horn and drum speaker cabinet for any track.")
        rows, thumbs = self.rows(self.entry(), [other])
        self.assertEqual([l for l, _ in rows], [self.pc.CHECK])
        self.assertIn("`whirlz`", rows[0][1])
        self.assertIn("<img", thumbs[0])
        self.assertEqual(self.rows(self.entry(), [dict(other, style="reverb")])[0], [])

    def test_a_name_that_extends_the_same_developers_other(self):
        base = self.entry("strumz", summary="Pick a chord.", style="delay")
        self.assertIn("extends", self.rows(self.entry("strumz-sadboi", name="Strumz Sadboi"), [base])[0][0][1])
        self.assertEqual(self.rows(self.entry("strumz-sadboi", name="Strumz Sadboi", repo="other/x"), [base])[0], [])

    def test_a_helper_plugin(self):
        rows, _ = self.rows(self.entry(summary="Companion to the Velvetz string machine."))
        self.assertIn("helper", rows[0][1])

    def test_past_ten_a_week_is_a_note_not_a_failure(self):
        recent = [self.entry("p%d" % i, author=" acme ") for i in range(10)]
        self.assertEqual(self.rows(self.entry(), recent=recent[:9])[0], [])
        rows, _ = self.rows(self.entry(), recent=recent)
        self.assertEqual([l for l, _ in rows], [self.pc.NOTE])
        self.assertIn("aim is", rows[0][1])

    def test_the_precheck_run_passes_mains_entries_to_every_entry(self):
        with open(os.path.join(os.path.dirname(self.pc.__file__), "catalog_precheck.py")) as f:
            self.assertIn("others=others, recent=recent", f.read())

    def test_recently_added_skips_moves(self):
        log = ("A\tcatalog/plugins/new.json\nA\tcatalog/closed/moved.json\nD\tcatalog/listings/moved.json\n"
               "R090\tcatalog/plugins/old.json\tcatalog/plugins/renamed.json\nM\tcatalog/plugins/edited.json\nA\tcatalog/listings/link.json\n")
        self.assertEqual(self.q.recently_added("main", git=lambda *a: log), ["catalog/plugins/new.json"])


class ShelfPrecheckTest(Base):
    """tools/shelf_precheck.py: the pre-check of the Apps, Controllers, Companion apps and closed-source shelves, offline."""
    def setUp(self):
        super().setUp()
        import catalog_precheck
        import shelf_precheck
        self.pc, self.sh = catalog_precheck, shelf_precheck

    def zip_of(self, name, files):
        path = os.path.join(self.tmp, name)
        with zipfile.ZipFile(path, "w") as z:
            for n, data in files.items():
                z.writestr(n, data)
        return path

    def ctx(self, zips):
        import itertools
        def download(url, dest):
            shutil.copyfile(zips[url], dest)
        class GH:
            def list_tags(_, repo):
                return [{"name": "v1.0.0"}]

            def list_releases(_, repo):
                return [{"tag_name": "v1.0.0", "draft": False, "prerelease": False, "assets": [{"name": "App-1.0.0.dmg"}]}]
        return {"gh": GH(), "work": self.tmp, "probe": lambda u: (200, "image/png", 10, None), "fetch": None, "ocr": None,
                "body_hashes": None, "download": download, "budget": 8, "counter": itertools.count()}

    def controller(self, path, version="1.0.0", **kw):
        with open(path, "rb") as f:
            sha = hashlib.sha256(f.read()).hexdigest()
        url = "https://github.com/acme/pads/releases/download/v%s/%s" % (version, os.path.basename(path))
        e = {"id": "pads", "title": "Pads", "summary": "Pads.", "author": "Acme", "license": "MIT", "repo": "acme/pads",
             "release": "https://github.com/acme/pads/releases", "version": version, "download": {"url": url, "sha256": sha},
             "install": {"type": "controller", "folder": "Pads", "script": "Pads", "min_os": "3.11"}, "works_with": ["Pad Box"]}
        e.update(kw)
        return e, url

    def run_shelf(self, path, old, new, zips, key="controllers"):
        doc = lambda entries: json.dumps({"schema": 1, key: entries})
        return self.sh.shelf_file(path, doc(old), doc(new), self.ctx(zips))

    def text(self, r, level=None):
        return "\n".join(t for l, t in r["rows"] if level in (None, l))

    def test_a_clean_controller_and_one_that_reaches_out(self):
        good = self.zip_of("Pads-1.0.0.zip", {"Pads/Pads.lua": "return 1", "Pads/Pads.ini": "x", "Pads/LICENSE": "Permission is hereby granted, free of charge"})
        e, url = self.controller(good)
        r, note = self.run_shelf("catalog/controllers.json", [], [e], {url: good})
        self.assertEqual((len(r), note, r[0]["tier"]), (1, "", 3))
        self.assertIn("matches its SHA-256", self.text(r[0], self.pc.PASS))
        self.assertNotIn("sandbox", self.text(r[0]))
        bad = self.zip_of("Pads-1.1.0.zip", {"Pads/Pads.lua": "os.execute('x')", "Pads/run.sh": "#!/bin/sh\ncurl http://x\n", "Other/a": "1"})
        e2, url2 = self.controller(bad, "1.1.0")
        r, _ = self.run_shelf("catalog/controllers.json", [e], [e2], {url: good, url2: bad})
        t = self.text(r[0])
        self.assertIn("os.execute", t)
        self.assertIn("downloads from the network", t)
        self.assertIn("**New behaviour: downloads from the network**", t)
        self.assertIn("`install.folder` is `Pads` but", self.text(r[0], self.pc.FAIL))

    def test_a_wrong_hash_stops_there_and_other_hosts_are_not_fetched(self):
        z = self.zip_of("Pads-1.0.0.zip", {"Pads/Pads.lua": "return 1"})
        e, url = self.controller(z)
        e["download"]["sha256"] = "0" * 64
        r, _ = self.run_shelf("catalog/controllers.json", [], [e], {url: z})
        self.assertIn("the entry says", self.text(r[0], self.pc.FAIL))
        e["download"]["url"] = "https://example.invalid/Pads.zip"
        r, _ = self.run_shelf("catalog/controllers.json", [], [e], {})
        self.assertIn("not a GitHub release asset", self.text(r[0], self.pc.CHECK))

    def test_only_changed_entries_and_removals(self):
        z = self.zip_of("Pads-1.0.0.zip", {"Pads/Pads.lua": "return 1"})
        e, url = self.controller(z)
        self.assertEqual(self.run_shelf("catalog/controllers.json", [e], [e], {}), ([], ""))
        r, note = self.run_shelf("catalog/controllers.json", [e], [], {})
        self.assertEqual(r, [])
        self.assertIn("removes `pads`", note)
        r, _ = self.run_shelf("catalog/controllers.json", [e], [dict(e, summary="New.")], {})
        self.assertIn("unchanged: not re-checked", self.text(r[0]))

    def test_an_app_that_does_not_declare_what_it_does(self):
        z = self.zip_of("Tool-1.0.0.zip", {"Tool/run.sh": "#!/bin/sh\necho > /sys/kernel/config/usb_gadget/g/UDC\nsed -i x MPC.settings\n"})
        e = {"flags": {"usb_gadget": False, "network": []}, "user_data": {"changes_stock_data": False}}
        t = "\n".join(t for _, t in self.sh.declared_rows(e, self.sh.scan(self.sh.members(z))))
        self.assertIn("flags.usb_gadget", t)
        self.assertIn("changes_stock_data", t)

    def test_companion_download_and_asset_rule(self):
        z = self.zip_of("App.zip", {"a": "1"})
        with open(z, "rb") as f:
            sha = hashlib.sha256(f.read()).hexdigest()
        url = "https://github.com/acme/app/releases/download/v1.0.0/App.zip"
        e = {"id": "app", "title": "App", "repo": "acme/app", "downloads": [{"label": "macOS", "url": url, "sha256": sha}],
             "assets": [{"pattern": "*.dmg"}, {"pattern": "*.exe"}]}
        rows = self.sh.companion_rows(e, None, self.ctx({url: z}))
        self.assertEqual([l for l, _ in rows][:3], [self.pc.PASS, self.pc.PASS, self.pc.CHECK])

    def test_names_from_a_download_cannot_shape_the_comment(self):
        self.assertEqual(self.sh.code("a`b\n@someone"), "`a'b @someone`")
        r = self.sh.result({"id": "x", "title": "<img> @me #1"}, "Apps shelf", [], "", None)
        self.assertEqual(r["name"], "img me 1")

    def test_the_report_says_tier_3_and_asks_its_own_question(self):
        z = self.zip_of("Pads-1.0.0.zip", {"Pads/Pads.lua": "return 1"})
        e, url = self.controller(z)
        r, _ = self.run_shelf("catalog/controllers.json", [], [e], {url: z})
        out = self.pc.render(r, "", [])
        self.assertIn(": tier 3,", out)          # catalog-precheck.yml never labels such a PR precheck-clean
        self.assertIn("has the source been read", out)


if __name__ == "__main__":
    unittest.main()
