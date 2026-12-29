"""The quality bar's mechanical part (catalog/pages/workflow.md, "Quality bar" and "How many at once"), for tools/catalog_precheck.py.

Pure functions: the caller reads main's entries and history. None of this decides whether a plugin "does something of its own";
it puts the likely cases in front of the reviewer. Standard library only.
"""
import re
import subprocess

WEEKLY_FLOOR = 10          # merged in 7 days from which the pre-check notes it; the review queue's weekly aim
SIMILAR = 0.3                    # share of summary words (4+ letters) two entries of one style have in common
NEAREST = 3
HELPER = re.compile(r"\b(companion (to|for)|only (useful|works?|usable) with|works only with|sidecar|does nothing (on its own|by itself))\b", re.I)
COMMON = set("with from that this into your them they each have then than when what over under also only more some mpc plugin "
             "plugins instrument effect stereo".split())


def key(s):
    return re.sub(r"[^a-z0-9]", "", str(s).lower())


def words(s):
    return set(re.findall(r"[a-z]{4,}", str(s).lower())) - COMMON


def style_of(e):
    return ("midi" if e.get("role") == "midi" else e.get("kind"), e.get("style"))


def owner_of(e):
    return str(e.get("repo", "")).split("/")[0].lower()


def duplicates(e, others):
    """Entries on main that are plainly the same plugin under another id: the same name, or the same screenshot."""
    out = []
    for o in others:
        if o.get("id") == e.get("id"):
            continue
        if key(o.get("name")) == key(e.get("name")):
            out.append((o, "name"))
        elif e.get("screenshot") and o.get("screenshot") == e.get("screenshot"):
            out.append((o, "screenshot"))
    return out


def lookalikes(e, others):
    """[(entry, why)] of the nearest few entries that may make this one a variant."""
    found, mine, name = [], words(e.get("summary", "")), str(e.get("name", "")).lower()
    for o in others:
        if o.get("id") == e.get("id"):
            continue
        theirs = str(o.get("name", "")).lower()
        short, long_ = sorted((name, theirs), key=len)
        if short and owner_of(o) == owner_of(e) and long_.startswith(short + " "):
            found.append((2.0, o, "one name extends the other, same developer"))
            continue
        if style_of(o) != style_of(e):
            continue
        them = words(o.get("summary", ""))
        share = len(mine & them) / max(1, len(mine | them))
        if share > SIMILAR:
            found.append((share, o, "same style, %d%% of the summary words shared" % round(share * 100)))
    found.sort(key=lambda x: (-x[0], str(x[1].get("id"))))
    return [(o, why) for _, o, why in found[:NEAREST]]


def is_helper(e):
    return bool(HELPER.search(e.get("summary", "")))


def pace_count(author, recent):
    """How many of the recently added entries are this developer's."""
    return sum(1 for e in recent if key(e.get("author")) == key(author))


# ---------------------------------------------------------------- reading main
ENTRY = re.compile(r"catalog/(plugins|closed|devices)/[^/]+\.json")


def _git(*args):
    return subprocess.run(["git", *args], capture_output=True, text=True, check=True).stdout


def recently_added(ref, days=7, git=_git):
    """Paths of entries that are new on ref's first-parent line in the last days, so a pull request counts on the day it was merged.
    A rename is not new, and nor is an entry that moved from a listing or between the open and closed folders."""
    since = "--since=%d days ago" % days
    log = git("log", "--first-parent", "--diff-merges=first-parent", "-M", "--name-status", "--format=", since, ref,
              "--", "catalog/plugins", "catalog/closed", "catalog/devices", "catalog/listings")
    added, gone = [], set()
    for line in log.splitlines():
        parts = line.split("\t")
        if len(parts) < 2:
            continue
        status, path = parts[0][0], parts[-1]
        if status == "A" and ENTRY.fullmatch(path) and path not in added:
            added.append(path)
        elif status in "DR":
            gone.add(parts[1].rsplit("/", 1)[-1])
    return [p for p in added if p.rsplit("/", 1)[-1] not in gone]
