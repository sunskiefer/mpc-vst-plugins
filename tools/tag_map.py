#!/usr/bin/env python3
"""Move registry entries and link-only listings onto the tag vocabulary (catalog/tags.json): spelling variants and synonyms become
one tag, and tags that repeat what the catalog already knows (the kind, the MIDI role, the style, the device generation, being in a
collection) are dropped. Used on 2026-12-07 to clean up the tags at 466 entries (docs/CATALOG.md, "Tag vocabulary"); kept for entries
that arrive with an alias.

  python3 tools/tag_map.py                 # markdown table of the entries whose tags would change
  python3 tools/tag_map.py --summary       # tag counts before and after
  python3 tools/tag_map.py --apply         # rewrite the tags in catalog/plugins/*.json and catalog/listings/*.json
  python3 tools/tag_map.py --write-vocab   # (re)write catalog/tags.json from the tags in use after mapping, keeping its groups

The mapping itself lives in catalog/tags.json (`aliases`, `retired`), so catalog_build.check_entry and this tool agree.
"""
import argparse
import glob
import json
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TAGS_FILE = os.path.join(ROOT, "catalog", "tags.json")
STYLES_FILE = os.path.join(ROOT, "catalog", "styles.json")

# Group seeds, used by --write-vocab only for a tag catalog/tags.json does not place yet. Anything not named here goes to "feature".
SEED = {
    "sound": "acid ambient analog bright chaos cinematic dark dense digital dirty drone dub glitch heavy lo-fi lush noise retro sci-fi "
             "sfx space texture vintage warm 1-bit 12-bit 16-levels 8-bit chiptune circuit-bent cosmic",
    "type": "additive allpass amp-sim analog-modeling arpeggiator bbd beat-repeat bitcrusher cab-ir channel-strip chorus circuit-modeling "
            "comb compressor convolution de-esser delay distortion drum-machine dynamic-eq dynamics ensemble envelope-follower eq "
            "euclidean exciter fdn feedback filter flanger fm formant freeze frequency-shifter fuzz gate granular groovebox harmonizer "
            "karplus-strong ladder-filter limiter looper low-pass-gate macro-oscillator maximizer modal modular modulation monophonic "
            "multi-fx multiband noise-reduction ott overdrive paraphonic parametric-eq phase-distortion phaser physical-modeling "
            "pitch-correction pitch-shifter plate polyphonic resonator reverb reverse ring-mod rompler rotary sampler saturation "
            "semi-modular sequencer shimmer slicer spectral spring step-sequencer stutter subtractive supersaw talkbox tape tape-echo "
            "tape-stop time-stretch tracker transient-shaper tremolo tube vector vibrato virtual-analog vocoder wavefolder waveguide "
            "wavetable west-coast wdf additive vinyl wow-flutter tuner analyzer metering loudness vu-meter spectrum oscilloscope "
            "drawbar tonewheel ladder vpm two-operator operators velvet-noise dattorro early-reflections bus-compressor opto fet "
            "variable-mu pultec soft-clipper true-peak upward ducker panner stereo-width ping-pong multi-tap pwm poly-mod sidechain",
    "sound-source": "bass bassline bells brass choir drums electric-piano guitar keys kick lead marimba organ pads percussion piano "
                    "pluck strings vibraphone vocal voice winds horns steel-pan speech",
    "genre": "afrobeat amapiano breakbeat dj hip-hop house kompa neo-soul reggae soca techno trance dancehall drum-and-bass trap",
    "inspired": "tb-303 tr-606 tr-808 tr-909 cr-78 dx7 juno jupiter minimoog ms-20 ob-x sh-101 sq-80 sq8l esq-1 cs-80 arp-2600 "
                "machinedrum monomachine elektron op1 lxr lxr-02 sid opl3 s900 s950 sp-1200 lexicon midiverb mininova microfreak "
                "deluge drumlogue logue matrix-12 evolver polivoks x-station ds-1 rat tube-screamer korg35 sem serge buchla "
                "ondes-martenot playstation adlib emu ensoniq roland korg moog novation waldorf dsi akai erica-synths bastl kastle "
                "maschine td-27 db-01 gaia tempest devil-fish sseries rmx",
    "based-on": "airwindows mutable-instruments plaits rings clouds braids elements marbles grids vcv-rack dragonfly surge vital tal "
                "guitarix soundpipe dexed nam tone3000 valley eurorack metamodule synthedit mixxx odin",
}
GROUP_LABELS = [("type", "Type & technique"), ("sound-source", "Sounds like"), ("sound", "Character"), ("feature", "Features"),
                ("inspired", "Inspired by"), ("based-on", "Built on"), ("genre", "Genre & scene")]


def load_vocab(path=TAGS_FILE):
    return json.load(open(path, encoding="utf-8")) if os.path.isfile(path) else {"aliases": {}, "retired": [], "groups": []}


def style_ids():
    return {s["id"] for v in json.load(open(STYLES_FILE))["styles"].values() for s in v}


def map_tags(e, vocab, styles=None):
    """The entry's tags on the vocabulary: aliases replaced, retired tags and repeats of its kind, role or style dropped, order kept."""
    alias, retired = vocab.get("aliases", {}), set(vocab.get("retired", []))
    own = {e.get("kind"), e.get("style"), "midi" if e.get("role") == "midi" else None, "addin" if e.get("kind") == "addin" else None}
    out = []
    for t in e.get("tags", []):
        t = alias.get(t, t)
        if t in retired or t in own or t in out:
            continue
        out.append(t)
    return out


# Tags never suggested from a summary: they match words that mean something else there ("Akai MPC", "MPC Live", "a port of").
NO_SUGGEST = {"akai", "live", "port", "text", "memory", "ram", "web", "https", "cat", "space", "pulse", "touch", "scale", "octave",
              "macro", "layers", "screen", "files", "notes", "player", "air", "chain", "rack", "buffer", "parallel", "sync", "touch",
              "presets", "stereo", "utility", "experimental", "hybrid", "controller", "network", "manager", "browser", "emulation",
              "performance", "digital", "voice", "lead", "keys", "kit", "kits", "transport", "envelope", "rhythm", "clips", "groove",
              "pads", "q-links", "console", "inserts", "routing", "mixer", "recording"}
SUGGEST_MIN_USES = 2   # only tags at least this many entries carry, so a suggestion is one people filter by


def _phrases(t):
    return {t, t.replace("-", " ")}


def suggest(e, vocab, counts=None, limit=8):
    """Tags from the vocabulary (or their aliases) that the entry's name or summary mentions and it does not carry yet, best first:
    a hint for authors and reviewers, never applied without a person reading it."""
    text = " %s " % re.sub(r"[^a-z0-9]+", " ", (e.get("name", "") + " " + e.get("summary", "")).lower().replace("lo-fi", "lofi"))
    have = set(map_tags(e, vocab))
    own = {e.get("kind"), e.get("style"), "midi" if e.get("role") == "midi" else None}
    words = {}
    for g in vocab.get("groups", []):
        for t in g["tags"]:
            words.setdefault(t, set()).update(_phrases(t))
    for a, t in vocab.get("aliases", {}).items():
        words.setdefault(t, set()).update(_phrases(a))
    out = []
    for t, ph in words.items():
        if t in have or t in own or t in NO_SUGGEST or (counts is not None and counts.get(t, 0) < SUGGEST_MIN_USES):
            continue
        if any(" %s " % p in text or (len(p) > 4 and " %ss " % p in text) for p in ph):
            out.append(t)
    out.sort(key=lambda t: -(counts or {}).get(t, 0))
    return out[:max(0, limit - len(have))]


def counts_of(vocab):
    n = {}
    for f in files():
        for t in map_tags(json.load(open(f, encoding="utf-8")), vocab):
            n[t] = n.get(t, 0) + 1
    return n


def files():
    return sorted(glob.glob(os.path.join(ROOT, "catalog", "plugins", "*.json")) + glob.glob(os.path.join(ROOT, "catalog", "listings", "*.json")))


def write_tags(f, new):
    raw = open(f, encoding="utf-8").read()
    rep = json.dumps(new, ensure_ascii=False)
    if re.search(r'"tags"\s*:', raw):
        raw = re.sub(r'("tags"\s*:\s*)\[[^\]]*\]', lambda m: m.group(1) + rep, raw, count=1)
    json.loads(raw)
    open(f, "w", encoding="utf-8").write(raw)


def write_vocab(vocab, used, path=TAGS_FILE):
    placed = {t: g["id"] for g in vocab.get("groups", []) for t in g["tags"]}
    seed = {t: g for g, s in SEED.items() for t in s.split()}
    by = {g: [] for g, _ in GROUP_LABELS}
    for t in sorted(used):
        by[placed.get(t) or seed.get(t) or "feature"].append(t)
    old = {g["id"]: g for g in vocab.get("groups", [])}
    vocab["groups"] = [{"id": g, "label": old.get(g, {}).get("label", lab), "tags": by[g]} for g, lab in GROUP_LABELS]
    body = ['{', ' "_comment": %s,' % json.dumps(vocab["_comment"]), ' "schema": 1,', ' "groups": [']
    for i, g in enumerate(vocab["groups"]):
        body.append('  {"id": %s, "label": %s, "tags": [' % (json.dumps(g["id"]), json.dumps(g["label"])))
        line, rows = [], []
        for t in g["tags"]:
            line.append(json.dumps(t))
            if len(", ".join(line)) > 120:
                rows.append(", ".join(line[:-1])); line = [line[-1]]
        rows.append(", ".join(line))
        body.append(",\n".join("   " + r for r in rows))
        body.append('  ]}' + ("," if i < len(vocab["groups"]) - 1 else ""))
    body.append(' ],')
    body.append(' "aliases": {')
    items = sorted(vocab["aliases"].items())
    body.append(",\n".join("  %s: %s" % (json.dumps(k), json.dumps(v)) for k, v in items))
    body.append(' },')
    body.append(' "retired": %s' % json.dumps(sorted(vocab["retired"])))
    body.append('}')
    text = "\n".join(body) + "\n"
    json.loads(text)
    open(path, "w", encoding="utf-8").write(text)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--summary", action="store_true")
    ap.add_argument("--apply", action="store_true")
    ap.add_argument("--write-vocab", action="store_true")
    a = ap.parse_args()
    vocab = load_vocab()
    before, after, rows = {}, {}, []
    for f in files():
        e = json.load(open(f, encoding="utf-8"))
        new = map_tags(e, vocab)
        for t in e.get("tags", []):
            before[t] = before.get(t, 0) + 1
        for t in new:
            after[t] = after.get(t, 0) + 1
        if new != e.get("tags", []) and "tags" in e:
            rows.append((os.path.relpath(f, ROOT), e.get("tags", []), new))
            if a.apply:
                write_tags(f, new)
    if a.write_vocab:
        write_vocab(vocab, after)
    if a.summary:
        print("before: %d tags, %d used once" % (len(before), sum(1 for v in before.values() if v == 1)))
        print("after:  %d tags, %d used once" % (len(after), sum(1 for v in after.values() if v == 1)))
    elif not a.apply and not a.write_vocab:
        print("| file | tags | mapped |\n|---|---|---|")
        for f, old, new in rows:
            print("| %s | %s | %s |" % (f, ", ".join(old), ", ".join(new)))
    print("%d files change" % len(rows), file=sys.stderr)


if __name__ == "__main__":
    main()
