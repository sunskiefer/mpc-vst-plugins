#!/usr/bin/env python3
"""Port the ARM32 drum-layout patch (Gen1: MPC Live/One/X/Key, and Force) to a new MPC build: print its entry for make_patch_gen1.py.

    port_build.py <known stock MPC (Gen1 3.10.0)> <new stock MPC>

Addresses are found, not copied: the helper (`ldr r1,[pc,#4]; add r1,pc,r1; b String::operator==; .word string-pc`) that loads "DrumSynth:Multi",
the colour loop (its own 20 bytes) and resume point, and the six `movne r1,#8` pad counts, matched by the 29 instructions around each in the known
build with pc-relative fields masked (a site is accepted only if every instruction matches and the six keep their spacing). The code cave is the
zero tail of the executable segment's last page. Reads two files; writes nothing. Control: porting a build to itself prints its own entry.
Read the printed entry against the disassembly, then run make_patch_gen1.py (its assertions re-check everything) and test_gen1_emu.py.
"""
import hashlib, struct, sys

MOVNE8 = 0x13a01008
HELPER = bytes.fromhex("04109fe501108fe0")
COLOUR = bytes.fromhex("0c4086e26c6086e20c1014e5042014e50c4084e2")
RESUME = bytes.fromhex("0010a0e3280080e2")
KNOWN = dict(helper=0x28584e0, colour=0x2858740, resume=0x285876c, sites=[0x1193600, 0x1194100, 0x11942c0, 0x11954bc, 0x1195550, 0x11958a8])


def u32(b, o): return struct.unpack_from("<I", b, o)[0]


def segs(b):
    phoff = struct.unpack_from("<I", b, 0x1c)[0]; ent, num = struct.unpack_from("<HH", b, 0x2a)
    out = []
    for i in range(num):
        t, off, va, pa, fsz, msz, fl, al = struct.unpack_from("<IIIIIIII", b, phoff + i * ent)
        if t == 1: out.append((off, va, fsz, msz, fl))
    return out


def mask_of(w):
    if (w & 0x0e000000) == 0x0a000000: return 0xff000000                     # b / bl / blx (imm24)
    if (w & 0x0f7f0000) == 0x051f0000: return 0xfffff000                      # ldr rX,[pc,#imm]
    if (w & 0x0fff0000) in (0x028f0000, 0x024f0000): return 0xfffff000        # add/sub rX,pc,#imm (adr)
    return 0xffffffff


def find_all(b, pat, lo, hi):
    out, pos = [], lo
    while (i := b.find(pat, pos, hi)) >= 0: out.append(i); pos = i + 1
    return out


def anchors(b):
    ex = [s for s in segs(b) if s[4] & 1]
    assert len(ex) == 1, "expected one executable segment"
    off, va, fsz, msz, fl = ex[0]
    assert off == va, "file offset != address in the executable segment"
    lo, hi = off, off + fsz
    strs = find_all(b, b"DrumSynth:Multi\0", 0, len(b))
    helpers = [p for p in find_all(b, HELPER, lo, hi) if ((p + 12 + u32(b, p + 12)) & 0xffffffff) in strs and (u32(b, p + 8) & 0x0f000000) == 0x0a000000]
    cols = [p - 8 for p in find_all(b, COLOUR, lo, hi)]
    if len(helpers) != 1 or len(cols) != 1: sys.exit("helper candidates %s, colour candidates %s: not unique, port by hand" % ([hex(x) for x in helpers], [hex(x) for x in cols]))
    h, c = helpers[0], cols[0]
    assert b[c + 0x2c:c + 0x34] == RESUME, "resume point not where expected"
    return h, (h + 12 + u32(b, h + 12)) & 0xffffffff, c, c + 0x2c, hi


def relocate(old, new, sites, shift, k=14, span=0x500000):
    out = []
    for s in sites:
        ref = [u32(old, s + 4 * i) for i in range(-k, k + 1)]; rm = [mask_of(w) for w in ref]
        cands = []
        for at in range(max(0x1000, s + shift - span) & ~3, min(len(new) - 4 * k - 4, s + shift + span), 4):
            if u32(new, at) != MOVNE8: continue
            sc = sum((u32(new, at + 4 * (i - k)) & m) == (w & m) for i, (w, m) in enumerate(zip(ref, rm)))
            if sc >= len(ref) - 2: cands.append((sc, at))
        cands.sort(reverse=True)
        if not cands or cands[0][0] != len(ref) or (len(cands) > 1 and cands[1][0] == cands[0][0]):
            sys.exit("site %#x: no single perfect match (best %s): port by hand" % (s, [(hex(a), sc) for sc, a in cands[:3]]))
        out.append(cands[0][1])
    return out


def main():
    if len(sys.argv) != 3: sys.exit(__doc__)
    old, new = open(sys.argv[1], "rb").read(), open(sys.argv[2], "rb").read()
    assert hashlib.md5(old).hexdigest() == "b6cc8e7a398bdf6c3fd8f7176eecd3ee", "the first file must be the stock Gen1 3.10.0 MPC"
    h, s, c, r, seg_end = anchors(new)
    sites = relocate(old, new, KNOWN["sites"], h - KNOWN["helper"])
    offs = [y - x for x, y in zip(sites, sites[1:])]; oo = [y - x for x, y in zip(KNOWN["sites"], KNOWN["sites"][1:])]
    assert offs == oo, "the sites do not keep their spacing: %s vs %s" % (offs, oo)
    nxt = [s[0] for s in segs(new) if s[0] >= seg_end and not s[4] & 1]            # the next segment's file bytes share this page: do not run into them
    cave = (seg_end + 15) & ~15; limit = min([(seg_end + 0xfff) & ~0xfff] + nxt)
    assert not any(new[seg_end:limit]), "the tail of the executable segment's last page is not zero"
    print("    md5=%r," % hashlib.md5(new).hexdigest())
    print("    helper=%#x, string=%#x," % (h, s))
    print("    colour=%#x, resume=%#x," % (c, r))
    print("    sites=[%s]," % ", ".join("%#x" % x for x in sites))
    print("    code=%#x, limit=%#x)      # the executable segment ends at %#x" % (cave, limit, seg_end))
    print("# sites matched perfectly, shifted by %s from Gen1 3.10.0" % sorted({hex(y - x) for x, y in zip(KNOWN["sites"], sites)}))


main()
