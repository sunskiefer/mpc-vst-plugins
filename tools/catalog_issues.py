#!/usr/bin/env python3
"""Keep this catalog repo's issues in step with problems.json (from tools/catalog_build.py).

  tools/catalog_issues.py [--problems catalog/dist/problems.json] [--repo owner/name] [--dry-run]

A failing version is already left out of catalog.json, so the previous good version stays the latest. This only makes
the failure visible:
- one issue per plugin for its failing releases ("Catalog: <id> release failed validation", mentioning the plugin repo's owner
  when it opens), updated in place with a comment when another release fails; a hidden marker lists the tags it covers, so a closed
  one is not reopened for those tags (a tag can't be rebuilt) and a new failing tag opens a new one. Open legacy per-tag issues
  ("Catalog: <id> <tag> failed validation") are closed, pointing to it. An unreadable plugin keeps one issue per title;
- none for a problem marked "transient" (a server error or timeout that outlasted catalog_build.py's retries: the next build
  will most likely read it), and an open issue with its title is left open, since this build could not tell if it is fixed;
- none for a release marked "superseded" (a newer release of the same plugin passes: an old tag can't be rebuilt, so
  it is history, not something to fix);
- none for a per-tag title that has a closed issue: closing it is the answer, it is not opened again (a tag can't
  be rebuilt). A tagless "cannot be read" title is different: its repo can go from unreadable to readable and back,
  so it reopens if only closed issues exist for it;
- an open issue whose problem is gone or superseded is closed with a comment, unless its plugin could not be read in
  this build (then nothing is known about its releases); a second open issue with the same title is closed as a
  duplicate.
Risky-call flags (flags.json, also from catalog_build.py: the newest stable version of each plugin) get one issue per plugin
and set of call categories, "Catalog: <id> flagged for review (network, runs programs)". Closing it is the review: it is never
reopened, and a later version with the same categories opens nothing; new categories open a new issue. Open issues in the old
per-version form ("Catalog: <id> <version> flagged for review") are closed.
Addins that hook the same calls (overlaps.json: two addins' newest versions define the same function and one of them shows no sign of
passing calls on) get one issue per pair and set of functions, "Catalog: <a> and <b> hook the same calls (snd_pcm_writei, ...)"; closing it is the review, as for flags.
Needs the `gh` CLI (GITHUB_TOKEN with issues: write in Actions). Standard library only.
"""
import argparse
import glob
import json
import os
import re
import subprocess
import sys

TITLE_RE = re.compile(r"^Catalog: (\S+) (?:(\S+) failed validation|cannot be read)$")


def title(p):
    return "Catalog: %s %s failed validation" % (p["id"], p["tag"]) if p.get("tag") else "Catalog: %s cannot be read" % p["id"]


def unread(p):
    """The plugin's repo or releases could not be read: its other issues can't be judged in this build."""
    return p.get("unreadable", False)


def reopenable(t):
    """A tagless title ("... cannot be read") names no fixed release: the repo can go from unreadable to
    readable and back, so the problem can return after its issue is closed. Only an open issue with that
    title then counts as known. A per-tag title is different: a tag can't be rebuilt, so a closed issue
    is the final word and must never reopen."""
    return t.endswith(" cannot be read")


def body(t, errs):
    """A per-tag title: that release was left out. A tagless one ("cannot be read") names no release, and its plugin may still be
    listed (a tested.json that can't be read only costs the test results), so it says what could not be read, not what was excluded."""
    lines = "\n".join("- " + e for e in errs)
    if reopenable(t):
        return ("The nightly catalog build could not read part of this plugin's data.\n\n" + lines +
                "\n\nFix the repo (or the registry entry). This issue is closed automatically once a build reads it.")
    return ("The nightly catalog build excluded this release.\n\n" + lines +
            "\n\nFix the release (or the registry entry). This issue is closed automatically once the release "
            "passes or a newer release of this plugin passes.")


PLUGIN_RE = re.compile(r"^Catalog: (\S+) release failed validation$")
TAGS_RE = re.compile(r"<!-- catalog-tags: (.*?) -->")


def plugin_title(pid):
    return "Catalog: %s release failed validation" % pid


def tags_of(issue):
    """The failing tags an issue's body says it covers (the marker plugin_body writes), or the one tag of a legacy per-tag title."""
    m = TAGS_RE.search(issue.get("body") or "")
    if m:
        return set(t for t in m.group(1).split() if t)
    m = TITLE_RE.match(issue.get("title", ""))
    return {m.group(2)} if m and m.group(2) else set()


def plugin_body(pid, tags, owner=None):
    """One issue per plugin for its failing releases, newest first in the problems order. The marker records which tags it covers, so
    a new failing tag updates the open issue (and a closed one is not reopened for tags it already covered)."""
    lines = "\n".join("- **%s**: %s" % (t, "; ".join(errs)) for t, errs in tags.items())
    return ("The nightly catalog build excluded %s of this plugin:\n\n%s\n\n"
            "Fix the release or the registry entry (`catalog/plugins/%s.json`, or `catalog/closed/` for a closed-source plugin, `catalog/devices/` for a devices addin): the line above says what was found. This one issue "
            "follows the plugin: a newer failing release updates it, and it closes automatically once the newest release passes.%s"
            "\n\n<!-- catalog-tags: %s -->"
            % ("this release" if len(tags) == 1 else "these releases", lines, pid,
               "\n\ncc @%s (the plugin's repo owner)" % owner if owner else "", " ".join(tags)))


def plan(problems, issues, owners=None):
    """problems: problems.json; issues: [{number, title, state, body?}] of this repo (open and closed); owners: {id: GitHub login} to
    mention on a new issue. -> (to_open [(title, body)], to_close [(number, comment)], to_update [(number, body, comment)]).
    Failing releases: one issue per plugin (plugin_title), updated in place when another release fails, closed when none fails. A
    closed one is not reopened for tags it (or a legacy per-tag issue) already covered: closing is the answer for those tags.
    Tagless problems ("cannot be read") keep their own title and rules (reopenable)."""
    owners = owners or {}
    fails, tagless = {}, {}
    for p in problems:
        if p.get("superseded") or p.get("transient"):
            continue
        if p.get("tag"):
            fails.setdefault(p["id"], {}).setdefault(p["tag"], []).append(p["error"])
        else:
            tagless.setdefault(title(p), []).append(p["error"])
    skip_ids = {p["id"] for p in problems if unread(p)}
    held = {title(p) for p in problems if p.get("transient")}
    held_ids = {p["id"] for p in problems if p.get("transient") and p.get("tag")}
    superseded_ids = {p["id"] for p in problems if p.get("superseded")}
    is_open = lambda i: i["state"].upper() == "OPEN"
    to_open, to_close, to_update, handled = [], [], [], set()
    for pid, tags in fails.items():
        t = plugin_title(pid)
        opens = sorted((i for i in issues if i["title"] == t and is_open(i)), key=lambda i: i["number"])
        if opens:
            cur = opens[0]
            handled.add(cur["number"])
            if tags_of(cur) != set(tags):
                new = sorted(set(tags) - tags_of(cur))
                to_update.append((cur["number"], plugin_body(pid, tags), "Now failing: %s." % ", ".join(new) if new else
                                  "Updated: the releases that still fail are %s." % ", ".join(tags)))
            to_close += [(i["number"], "Duplicate of #%d." % cur["number"]) for i in opens[1:]]
            handled |= {i["number"] for i in opens[1:]}
            continue
        covered = set()
        for i in issues:
            if not is_open(i) and (i["title"] == t or (TITLE_RE.match(i["title"]) and TITLE_RE.match(i["title"]).group(1) == pid)):
                covered |= tags_of(i)
        if set(tags) - covered:
            to_open.append((t, plugin_body(pid, tags, owners.get(pid))))
    known_open = {i["title"] for i in issues if is_open(i)}
    known_closed = {i["title"] for i in issues} - known_open
    to_open += [(t, body(t, errs)) for t, errs in tagless.items() if t not in known_open and not (t in known_closed and not reopenable(t))]
    seen = set()
    for i in sorted((i for i in issues if is_open(i) and i["number"] not in handled), key=lambda i: i["number"]):
        pm, lm = PLUGIN_RE.match(i["title"]), TITLE_RE.match(i["title"])
        if not (pm or lm):
            continue
        pid = (pm or lm).group(1)
        if i["title"] in seen:
            to_close.append((i["number"], "Duplicate of an older open issue with the same title."))
            continue
        seen.add(i["title"])
        if pid in skip_ids or i["title"] in held or i["title"] in tagless:
            continue
        if pm or (lm and lm.group(2)):   # a plugin issue, or a legacy per-tag one
            if pid in held_ids:
                continue
            if pid in fails:
                to_close.append((i["number"], "Failing releases are now reported in one issue per plugin: see \"%s\"." % plugin_title(pid)))
            else:
                to_close.append((i["number"], "A newer release of this plugin passes the catalog build, so this one is history."
                                 if pid in superseded_ids else "The catalog build no longer reports this problem."))
        else:
            to_close.append((i["number"], "The catalog build no longer reports this problem."))
    return to_open, to_close, to_update


OLD_FLAG_RE = re.compile(r"^Catalog: \S+ \S+ flagged for review$")


def flag_title(f):
    cats = sorted({c for r in f["flags"].values() for c in r})
    return "Catalog: %s flagged for review (%s)" % (f["id"], ", ".join(cats))


def close_old_flags(issues):
    """-> [(number, comment)] for open issues in the old per-version form."""
    return [(i["number"], "Flag issues are now one per plugin and set of calls, for its newest stable version; see the new issue if any.")
            for i in issues if i["state"].upper() == "OPEN" and OLD_FLAG_RE.match(i["title"])]


def plan_flags(flagged, issues):
    """flagged: flags.json; issues as in plan(). -> to_open [(title, body)] for flag sets with no issue in any state."""
    known = {i["title"] for i in issues}
    out = {}
    for f in flagged:
        t = flag_title(f)
        if t in known or t in out:
            continue
        lines = ["- `%s`: %s" % (name, "; ".join("%s (%s)" % (c, ", ".join(v)) for c, v in r.items())) for name, r in f["flags"].items()]
        out[t] = ("The catalog's release check found calls a synth or effect normally has no reason to make "
                  "(network, running programs, loading code at runtime, changing the system):\n\n" + "\n".join(lines) +
                  "\n\nThis is a flag, not a rejection: the release stays listed. Look at the source, or ask the author why "
                  "it needs these, then close this issue (or list the categories in the entry's `flags_reviewed`). "
                  "A closed issue is not reopened; a later version with the same calls opens nothing.\n\nVersion checked: " + f["version"])
    return list(out.items())


def overlap_title(o):
    syms = o["symbols"] if len(", ".join(o["symbols"])) <= 120 else o["symbols"][:4] + ["%d more" % (len(o["symbols"]) - 4)]
    return "Catalog: %s and %s hook the same calls (%s)" % (o["ids"][0], o["ids"][1], ", ".join(syms))


def plan_overlaps(overlaps, issues):
    """overlaps: overlaps.json; issues as in plan(). -> to_open [(title, body)] for pairs and call sets with no issue in any state."""
    known = {i["title"] for i in issues}
    out = {}
    for o in overlaps:
        t = overlap_title(o)
        if t in known or t in out:
            continue
        out[t] = ("The newest releases of the addins `%s` (%s) and `%s` (%s) both define these functions, so both replace them in MPC:\n\n%s\n\n"
                  "In `LD_PRELOAD` the first library that defines a name wins, and the other sees the call only if the first passes it on. "
                  "%s shows no sign of doing that: its library imports neither `dlsym` nor `dlvsym`, or opens libasound itself "
                  "(`catalog_check.passes_calls_on`, a heuristic from the imports). Check the source, or test the pair on a device, then "
                  "close this issue. A closed issue is not reopened; a later version with the same calls opens nothing."
                  % (o["ids"][0], o["versions"][0], o["ids"][1], o["versions"][1], "\n".join("- `%s`" % x for x in o["symbols"]),
                     " and ".join("`%s`" % x for x in o.get("unchained", []))))
    return list(out.items())


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--problems", default="catalog/dist/problems.json")
    ap.add_argument("--flags", default="catalog/dist/flags.json")
    ap.add_argument("--overlaps", default="catalog/dist/overlaps.json")
    ap.add_argument("--registry", default="catalog/plugins", help="registry entries, for the plugin repo owner to mention")
    ap.add_argument("--repo", help="owner/name (default: the current repo)")
    ap.add_argument("--dry-run", action="store_true")
    a = ap.parse_args()
    try:
        with open(a.problems, encoding="utf-8") as f:
            problems = json.load(f)
    except (OSError, json.JSONDecodeError) as e:
        print(f"Cannot read {a.problems}: {e}", file=sys.stderr)
        return 1
    repo = ["--repo", a.repo] if a.repo else []
    owners = {}
    beside = os.path.dirname(os.path.normpath(a.registry))
    for f in glob.glob(os.path.join(a.registry, "*.json")) + [f for d in ("closed", "devices") for f in glob.glob(os.path.join(beside, d, "*.json"))]:
        try:
            with open(f, encoding="utf-8") as fh:
                e = json.load(fh)
            owners[e["id"]] = e["repo"].split("/")[0]
        except (OSError, ValueError, KeyError, AttributeError):
            pass

    def gh(*args):
        return subprocess.run(["gh", *args], capture_output=True, text=True, check=True).stdout

    try:
        listing = json.loads(gh("issue", "list", *repo, "--state", "all", "--search", "Catalog: in:title",
                                "--json", "number,title,state,body", "--limit", "1000"))
        to_open, to_close, to_update = plan(problems, listing, owners)
        try:
            with open(a.flags, encoding="utf-8") as f:
                to_open += plan_flags(json.load(f), listing)
            to_close += close_old_flags(listing)
        except (OSError, json.JSONDecodeError) as e:
            print(f"No flags read from {a.flags}: {e}", file=sys.stderr)
        try:
            with open(a.overlaps, encoding="utf-8") as f:
                to_open += plan_overlaps(json.load(f), listing)
        except (OSError, json.JSONDecodeError) as e:
            print(f"No overlaps read from {a.overlaps}: {e}", file=sys.stderr)
        for t, body in to_open:
            print("open:", t)
            if not a.dry_run:
                gh("issue", "create", *repo, "--title", t, "--body", body)
        for n, new_body, comment in to_update:
            print("update: #%d (%s)" % (n, comment))
            if not a.dry_run:
                gh("issue", "edit", *repo, str(n), "--body", new_body)
                gh("issue", "comment", *repo, str(n), "--body", comment)
        for n, comment in to_close:
            print("close: #%d (%s)" % (n, comment))
            if not a.dry_run:
                gh("issue", "close", *repo, str(n), "--comment", comment)
    except FileNotFoundError:
        print("Error: the gh CLI is not installed or not on PATH", file=sys.stderr)
        return 1
    except subprocess.CalledProcessError as e:
        print(f"Error running {' '.join(map(str, e.cmd[:3]))}: {e}", file=sys.stderr)
        print(f"stderr: {e.stderr}", file=sys.stderr)
        return 1
    except json.JSONDecodeError as e:
        print(f"Failed to parse gh output: {e}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
