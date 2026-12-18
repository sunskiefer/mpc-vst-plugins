#!/usr/bin/env python3
"""Port the Gen2 drum-layout patch to a new MPC build: print its BUILDS entry for make_patch_gen2.py.

    port_build.py <known build: a key of make_patch_gen2.BUILDS> <that build's stock /usr/bin/MPC> <the new stock /usr/bin/MPC>

The new build's addresses are found, not copied:
  - the string "DrumSynth:Multi" and the helper that loads it (`bti c; adrp x1,STR; add x1,x1,#lo; b EQ`);
  - the colour loop (its own 16 bytes, `str x21,[sp,#0x20]; add x21,x19,#0x60; ldr w2,[x19,#8]; ldr w1,[x19],#0xc`) and the resume point after it;
  - the six `mov w1,#8` pad counts, by matching the 29 instructions around each in the known build, with the PC-relative immediates masked
    (a site is only accepted when every instruction matches, and the six keep their spacing);
  - the code cave: the zero tail of the code segment's last page.
It never writes an Akai file; it only reads the two you give it. Read the printed entry against the disassembly before you use it, then run
make_patch_gen2.py (its own assertions re-check the helper, the colour loop, the resume point and every site) and test_gen2_emu.py on the patched copy.
Control: porting a build to itself must print that build's own entry. Needs `pip install keystone-engine`.
"""
import hashlib, os, struct, sys
import keystone

HERE = os.path.dirname(os.path.abspath(__file__))
src = open(os.path.join(HERE, "make_patch_gen2.py")).read()
ns = {"__file__": __file__}
exec(src.split("def md5")[0].replace("import keystone", "keystone=None"), ns)     # BUILDS only
BUILDS = ns["BUILDS"]
MOV8 = 0x52800101


def u32(b, o): return struct.unpack_from("<I", b, o)[0]


def asm(s): return bytes(keystone.Ks(keystone.KS_ARCH_ARM64, keystone.KS_MODE_LITTLE_ENDIAN).asm(s, 0)[0])


def code_segment(b):
    phoff = struct.unpack_from("<Q", b, 0x20)[0]; ent, num = struct.unpack_from("<HH", b, 0x36)
    for i in range(num):
        t, fl, off, va, pa, fsz, msz, al = struct.unpack_from("<IIQQQQQQ", b, phoff + i * ent)
        if t == 1 and fl & 1:
            assert off == va, "file offset != address in the code segment"
            return off, fsz
    sys.exit("no code segment")


def adrp_target(w, pc):
    if w & 0x9f000000 != 0x90000000: return None
    imm = (((w >> 5) & 0x7ffff) << 2) | ((w >> 29) & 3)
    if imm & 0x100000: imm -= 0x200000
    return (pc & ~0xfff) + (imm << 12)


def add_imm(w):
    if w & 0xff800000 != 0x91000000: return None
    return ((w >> 10) & 0xfff) << (12 if (w >> 22) & 1 else 0)


def mask_of(w):
    if (w & 0x7c000000) == 0x14000000: return 0xfc000000                     # b / bl
    if (w & 0x9f000000) in (0x90000000, 0x10000000): return 0x9f00001f      # adrp / adr
    if (w & 0x3b000000) == 0x18000000: return 0xff00001f                     # ldr literal
    if (w & 0x7e000000) == 0x34000000: return 0xff00001f                     # cbz / cbnz
    if (w & 0x7e000000) == 0x36000000: return 0xfff8001f                     # tbz / tbnz
    if (w & 0xff000010) == 0x54000000: return 0xff00001f                     # b.cond
    if (w & 0xff800000) == 0x91000000: return 0xffc003ff                     # add xd, xn, #imm
    return 0xffffffff


def find_anchors(b):
    lo, size = code_segment(b); hi = lo + size
    needle, pos, strs = b"DrumSynth:Multi\0", 0, []
    while (i := b.find(needle, pos)) >= 0: strs.append(i); pos = i + 1
    helpers = []
    for p in range(lo, hi - 16, 4):
        if u32(b, p) != 0xd503245f: continue
        t, a = adrp_target(u32(b, p + 4), p + 4), add_imm(u32(b, p + 8))
        if t is not None and a is not None and (t + a) in strs and (u32(b, p + 12) & 0x7c000000) == 0x14000000: helpers.append((p, t + a))
    want, pos, colours = asm("str x21,[sp,#0x20]; add x21,x19,#0x60; ldr w2,[x19,#8]; ldr w1,[x19],#0xc"), lo, []
    while (i := b.find(want, pos, hi)) >= 0: colours.append(i - 8); pos = i + 1
    if len(helpers) != 1 or len(colours) != 1: sys.exit("helper candidates %s, colour loop candidates %s: not unique, port by hand" % ([hex(h[0]) for h in helpers], [hex(c) for c in colours]))
    (h, s), c = helpers[0], colours[0]
    resume = c + 0x28
    assert b[resume:resume + 4] == asm("add x0,x0,#0x50"), "the colour loop's resume point is not `add x0,x0,#0x50`"
    return h, s, c, resume, lo, hi


def relocate_sites(old, new, sites, shift, k=14, span=0x400000):
    out = []
    for s in sites:
        ref = [u32(old, s + 4 * i) for i in range(-k, k + 1)]; rm = [mask_of(w) for w in ref]
        cands = []
        for at in range(max(0x1000, s + shift - span) & ~3, s + shift + span, 4):
            if u32(new, at) != MOV8: continue
            sc = sum((u32(new, at + 4 * (i - k)) & m) == (w & m) for i, (w, m) in enumerate(zip(ref, rm)))
            if sc >= len(ref) - 2: cands.append((sc, at))
        cands.sort(reverse=True)
        if not cands or cands[0][0] != len(ref) or (len(cands) > 1 and cands[1][0] == cands[0][0]):
            sys.exit("site %#x: no single perfect match (best %s): port by hand" % (s, [(hex(a), sc) for sc, a in cands[:3]]))
        out.append(cands[0][1])
    return out


def main():
    if len(sys.argv) != 4: sys.exit(__doc__)
    known, oldp, newp = sys.argv[1:4]
    K = BUILDS[known]
    old, new = open(oldp, "rb").read(), open(newp, "rb").read()
    if hashlib.md5(old).hexdigest() != K["md5"]: sys.exit("%s is not the stock %s MPC" % (oldp, known))
    h, s, c, resume, lo, hi = find_anchors(new)
    shift = h - K["helper"]                                   # the sites move by about as much as the helper did, or less: search wide
    sites = relocate_sites(old, new, K["sites_fix"], shift if abs(shift) < 0x300000 else 0)
    offs = [b - a for a, b in zip(sites, sites[1:])]; oldoffs = [b - a for a, b in zip(K["sites_fix"], K["sites_fix"][1:])]
    assert offs == oldoffs, "the sites do not keep their spacing: %s vs %s" % (offs, oldoffs)
    seg_end = lo + code_segment(new)[1]
    cave = (seg_end + 0x10 + 15) & ~15; limit = (seg_end + 0xfff) & ~0xfff
    assert not any(new[seg_end:limit]), "the tail of the code segment's last page is not zero"
    print("    \"NEW\": dict(")
    print("        md5=%r," % hashlib.md5(new).hexdigest())
    print("        helper=%#x, string=%#x, eq=None," % (h, s))
    print("        colour=%#x, resume=%#x, setcol=None," % (c, resume))
    print("        sites_fix=[%s]," % ", ".join("%#x" % x for x in sites))
    print("        code=%#x, table=None, limit=%#x),   # the code segment ends at %#x" % (cave, limit, seg_end))
    print("# (all six sites matched perfectly, shifted by %s from %s)" % (sorted({hex(b - a) for a, b in zip(K["sites_fix"], sites)}), known))


if __name__ == "__main__":
    main()
