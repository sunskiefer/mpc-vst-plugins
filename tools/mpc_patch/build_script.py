#!/usr/bin/env python3
"""Generate mpc-drum-pad-patch.sh from script.template.sh, mpc-3.9.1.2.patch, gen2/mpc-gen2-*.patch and the name table in matcher.S.

Run make_patch.py and gen2/make_patch_gen2.py first (they write the .patch files). Output: patch/mpc-drum-pad-patch.sh (LF line endings).
"""
import os
import re

HERE = os.path.dirname(os.path.abspath(__file__))
VERSION = "14"

patch = open(os.path.join(HERE, "mpc-3.9.1.2.patch")).read().splitlines()
patched_md5 = next(l.split()[1] for l in patch if l.startswith("patched_md5"))
body = [l for l in patch if l.strip() and not l.startswith("#") and not l.startswith("stock_md5") and not l.startswith("patched_md5")]
def gen2(build):
    lines = open(os.path.join(HERE, "gen2", "mpc-gen2-%s.patch" % build)).read().splitlines()
    g = {l.split()[0]: l.split()[1] for l in lines if l.startswith(("stock_md5", "patched_md5"))}
    data = [l for l in lines if l.strip() and not l.startswith(("#", "stock_md5", "patched_md5"))]
    return g["stock_md5"], g["patched_md5"], "\n".join(data)


def gen1(build):
    lines = open(os.path.join(HERE, "gen1", "mpc-gen1-%s.patch" % build)).read().splitlines()
    g = {l.split()[0]: l.split()[1] for l in lines if l.startswith(("stock_md5", "patched_md5"))}
    data = [l for l in lines if l.strip() and not l.startswith(("#", "stock_md5", "patched_md5"))]
    return g["stock_md5"], g["patched_md5"], "\n".join(data)


sg1, pg1, dg1 = gen1("3.10.0")


def arm32(name):
    lines = open(os.path.join(HERE, "gen1", "mpc-%s.patch" % name)).read().splitlines()
    g = {l.split()[0]: l.split()[1] for l in lines if l.startswith(("stock_md5", "patched_md5"))}
    return g["stock_md5"], g["patched_md5"], "\n".join(l for l in lines if l.strip() and not l.startswith(("#", "stock_md5", "patched_md5")))


sg1_311, pg1_311, dg1_311 = arm32("gen1-3.11")
sg1_3101, pg1_3101, dg1_3101 = arm32("gen1-3.10.1")
sf_3101, pf_3101, df_3101 = arm32("force-3.10.1")
sf_311, pf_311, df_311 = arm32("force-3.11")
s391, p391, d391 = gen2("3.9.1")
s310, p310, d310 = gen2("3.10.0")
s3101, p3101, d3101 = gen2("3.10.1")
s3101r, p3101r, d3101r = gen2("3.10.1r")
s311, p311, d311 = gen2("3.11")
names = re.findall(r'\.asciz\s+"([^"]+)"', open(os.path.join(HERE, "matcher.S")).read())
tpl = open(os.path.join(HERE, "script.template.sh")).read()
out = (tpl.replace("@@PATCH@@", "\n".join(body))
          .replace("@@PATCHED_MD5@@", patched_md5)
          .replace("@@STOCK_391@@", s391).replace("@@PATCHED_391@@", p391).replace("@@PATCH_391@@", d391)
          .replace("@@STOCK_310@@", s310).replace("@@PATCHED_310@@", p310).replace("@@PATCH_310@@", d310)
          .replace("@@STOCK_3101R@@", s3101r).replace("@@PATCHED_3101R@@", p3101r).replace("@@PATCH_3101R@@", d3101r)
          .replace("@@STOCK_311@@", s311).replace("@@PATCHED_311@@", p311).replace("@@PATCH_311@@", d311)
          .replace("@@STOCK_3101@@", s3101).replace("@@PATCHED_3101@@", p3101).replace("@@PATCH_3101@@", d3101)
          .replace("@@STOCK_G1_310@@", sg1).replace("@@PATCHED_G1_310@@", pg1).replace("@@PATCH_G1_310@@", dg1)
          .replace("@@STOCK_G1_311@@", sg1_311).replace("@@PATCHED_G1_311@@", pg1_311).replace("@@PATCH_G1_311@@", dg1_311)
          .replace("@@STOCK_F_311@@", sf_311).replace("@@PATCHED_F_311@@", pf_311).replace("@@PATCH_F_311@@", df_311)
          .replace("@@STOCK_G1_3101@@", sg1_3101).replace("@@PATCHED_G1_3101@@", pg1_3101).replace("@@PATCH_G1_3101@@", dg1_3101)
          .replace("@@STOCK_F_3101@@", sf_3101).replace("@@PATCHED_F_3101@@", pf_3101).replace("@@PATCH_F_3101@@", df_3101)
          .replace("@@NAMES@@", ", ".join(names))
          .replace("@@COUNT@@", str(len(names)))
          .replace("@@VERSION@@", VERSION))
assert "@@" not in out
open(os.path.join(HERE, "mpc-drum-pad-patch.sh"), "w", newline="\n").write(out)
print("wrote mpc-drum-pad-patch.sh:", len(names), "names,", len(body), "regions, patched md5", patched_md5)
