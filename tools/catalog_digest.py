#!/usr/bin/env python3
"""The daily review digest (.github/workflows/catalog-digest.yml, docs/CATALOG_REVIEW.md "The daily digest").

  python3 tools/catalog_digest.py [--repo owner/name] [--cache DIR] [--no-overlap] [--dry-run]

Writes one issue, labelled `review-digest`, in the private repo DIGEST_REPO (token DIGEST_TOKEN), that lists the open catalog pull requests by what they need next: a thumbnail of
each new plugin's screenshot, how much source it shares with another plugin, and a suggested verdict. It is a queue, not a
review: the verdict is mechanical (CI, labels, reviews, shared code) and nothing here approves or merges.

Pull requests are read as git objects and JSON, plugin repos are cloned and read as text. Nothing from either is executed, and
their text is stripped of markup, mentions and references before it reaches the issue. The digest is private: it is written only
to a private repo and never to this repo's logs or run summary. Needs `gh` and `git`. Standard library only.
"""
import argparse
import collections
import concurrent.futures
import hashlib
import json
import os
import re
import subprocess
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import catalog_pr_bot as bot  # noqa: E402

LABEL = "review-digest"
BODY_MAX = 60000                 # GitHub refuses a body over 65536 characters
OVERLAP_SHOW = 0.25              # share of a repo's source also found in one other repo
WINDOW, COMMON, MIN_WINDOWS = 6, 6, 50
SOURCE = (".c", ".cc", ".cpp", ".h", ".hpp", ".inc")
REPO = re.compile(r"[A-Za-z0-9][A-Za-z0-9-]*/(?!\.\.?$)[A-Za-z0-9_.-]+")
SHOT = re.compile(r"https://raw\.githubusercontent\.com/[A-Za-z0-9_./%-]+\.(png|jpe?g|gif|webp)")
ENTRY_FILE = re.compile(r"catalog/(plugins|closed|listings|devices|collections)/[^/]+\.json")
GROUPS = (("ready", "Looks ready"), ("look", "Look first"), ("maintainer", "Maintainer call"), ("notready", "Not ready"),
          ("waiting", "Waiting on the author"), ("held", "Over the submission cap"))


# ---------------------------------------------------------------- overlap
def windows(lines):
    """Hashes of every WINDOW consecutive meaningful source lines, spaces ignored."""
    kept = [x for x in (re.sub(r"\s+", "", line) for line in lines)
            if len(x) > 25 and not x.startswith(("#include", "//", "/*", "*"))]
    return {int.from_bytes(hashlib.blake2b("\n".join(kept[i:i + WINDOW]).encode("utf-8", "replace"), digest_size=8).digest(), "big")
            for i in range(len(kept) - WINDOW + 1)}


def fingerprint(root):
    """The windows of the C/C++ files under root/src; symlinks and files over 1 MB are not read."""
    out = set()
    for base, dirs, files in os.walk(os.path.join(root, "src")):
        dirs[:] = [d for d in dirs if not os.path.islink(os.path.join(base, d))]
        for f in sorted(files):
            path = os.path.join(base, f)
            if f.endswith(SOURCE) and os.path.isfile(path) and not os.path.islink(path) and os.path.getsize(path) <= 1 << 20:
                with open(path, encoding="utf-8", errors="ignore") as fh:
                    out |= windows(fh)
    return out


def overlaps(prints, wanted):
    """{repo: (other repo, share)} for the wanted repos. Windows found in more than COMMON repos are the shared wrapper and
    boilerplate, and count for nothing."""
    seen = collections.Counter(h for s in prints.values() for h in s)
    own = {r: {h for h in s if seen[h] <= COMMON} for r, s in prints.items()}
    out = {}
    for r in wanted:
        a = own.get(r) or set()
        if len(a) < MIN_WINDOWS:
            continue
        share, other = max(((len(a & b) / len(a), o) for o, b in own.items() if o != r), default=(0, None))
        if share >= OVERLAP_SHOW:
            out[r] = (other, share)
    return out


def git_env():
    return dict(os.environ, GIT_TERMINAL_PROMPT="0", GIT_LFS_SKIP_SMUDGE="1")


def repo_print(repo, cache):
    """The fingerprint of a plugin repo's default branch, kept in `cache` until the branch moves. Empty on any failure."""
    url = "https://github.com/%s.git" % repo
    path = os.path.join(cache, repo.replace("/", "__") + ".json")
    try:
        head = subprocess.run(["git", "ls-remote", url, "HEAD"], capture_output=True, text=True, check=True, timeout=60,
                              env=git_env()).stdout.split()[0]
        if os.path.exists(path):
            with open(path, encoding="utf-8") as f:
                old = json.load(f)
            if old.get("head") == head:
                return set(old["windows"])
        with tempfile.TemporaryDirectory() as tmp:
            subprocess.run(["git", "-c", "core.symlinks=false", "clone", "-q", "--depth", "1", url, tmp + "/r"],
                           capture_output=True, check=True, timeout=120, env=git_env())
            got = fingerprint(tmp + "/r")
        with open(path, "w", encoding="utf-8") as f:
            json.dump({"head": head, "windows": sorted(got)}, f)
        return got
    except (OSError, ValueError, KeyError, IndexError, subprocess.SubprocessError):
        print("no fingerprint: %s" % repo, file=sys.stderr)
        return set()


# ---------------------------------------------------------------- the queue
def clean(text, limit=80):
    """Contributor text as inert table text: no markup, no mention that notifies, no reference, no link."""
    text = " ".join(str(text).split())
    text = re.sub(r"[|<>\[\]`*_\\]", "", text).replace("@", "(at)").replace("#", "no.").replace("://", ": ")
    return text[:limit]


def verdict(pr, shared):
    """(group, reason) for one open catalog PR. shared: [(entry name, other repo, share)]."""
    labels = set(pr["labels"])
    if bot.CAP_LABEL in labels:
        return "held", "over the cap"
    if "waiting-on-author" in labels or pr["changes_requested"]:
        return "waiting", "changes were asked"
    if "needs-maintainer" in labels or "do-not-merge" in labels:
        return "maintainer", "labelled " + ", ".join(sorted(labels & {"needs-maintainer", "do-not-merge"}))
    if pr["outside"]:
        return "maintainer", "changes files other than entries"
    if pr["draft"]:
        return "notready", "draft"
    if pr["build"] != "success":
        return "notready", "build is %s" % (pr["build"] or "missing")
    if shared:
        return "look", "; ".join("%s shares %d%% of its code with %s" % (clean(n, 40), round(s * 100), o) for n, o, s in shared)
    if "precheck-clean" not in labels:
        return "look", "read the pre-check comment"
    return "ready", "CI green, pre-check clean"


def render(rows, repo, total=None):
    """rows: [{number, title, author, group, why, shots}] -> the issue body, cut at BODY_MAX."""
    head = ("The open catalog pull requests by what they need next. Mechanical suggestions, not a review: open the pre-check and "
            "the screenshot before merging. Updated daily by `tools/catalog_digest.py`.\n\n"
            + " · ".join("%s: %d" % (name, sum(r["group"] == key for r in rows)) for key, name in GROUPS) + "\n")
    out, size, left = [head], len(head), 0
    for key, name in GROUPS:
        if key == "held":            # counted above; not for review yet
            continue
        group = sorted((r for r in rows if r["group"] == key), key=lambda r: r["number"])
        if not group:
            continue
        title = "\n## %s (%d)\n\n| Screenshot | Pull request | Note |\n|---|---|---|\n" % (name, len(group))
        for i, r in enumerate(group):
            # redirect.github.com: a daily list must not add a "mentioned this" line to every pull request
            line = "| %s | [%d](https://redirect.github.com/%s/pull/%d) %s<br>by %s | %s |\n" % (
                " ".join('<img src="%s" width="160">' % u for u in r["shots"][:3] if SHOT.fullmatch(u)) or "–",
                r["number"], repo, r["number"], clean(r["title"]), clean(r["author"], 40), r["why"])
            extra = (title if i == 0 else "") + line
            if size + len(extra) > BODY_MAX:
                left += len(group) - i
                break
            out.append(extra)
            size += len(extra)
    if left:
        out.append("\n%d more do not fit here; they show up as the ones above are handled.\n" % left)
    return "".join(out)


# ---------------------------------------------------------------- reading GitHub and main
def git(*args):
    return subprocess.run(["git", *args], capture_output=True, text=True, check=True, env=git_env()).stdout


def entry_json(ref, path):
    try:
        got = json.loads(git("show", "%s:%s" % (ref, path)))
        return got if isinstance(got, dict) else {}
    except (subprocess.CalledProcessError, ValueError):
        return {}


def open_prs(repo):
    pulls = bot.paged("repos/%s/pulls?state=open" % repo)
    for i in range(0, len(pulls), 50):
        git("fetch", "-q", "--no-tags", "origin", *("+refs/pull/%d/head:refs/digest/%d" % (p["number"], p["number"])
                                                    for p in pulls[i:i + 50]))
    out = []
    for p in pulls:
        n, ref = p["number"], "refs/digest/%d" % p["number"]
        try:
            changed = [line.split("\t") for line in git("diff", "--name-status", "--no-renames", "origin/main...%s" % ref).splitlines()]
        except subprocess.CalledProcessError:
            changed = []
        if not any(path.startswith("catalog/") for _, path in changed):
            continue
        entries = [entry_json(ref, path) for status, path in changed if status == "A" and bot.NEW_ENTRY.fullmatch(path)]
        runs = bot.api("repos/%s/commits/%s/check-runs?per_page=100" % (repo, p["head"]["sha"]))["check_runs"]
        latest = {}
        for r in bot.paged("repos/%s/pulls/%d/reviews" % (repo, n)):
            if r["state"] in ("APPROVED", "CHANGES_REQUESTED", "DISMISSED"):
                latest[r["user"]["login"]] = r["state"]
        out.append({"number": n, "title": p["title"], "author": p["user"]["login"], "draft": p.get("draft", False),
                    "labels": [l["name"] for l in p["labels"]], "entries": entries,
                    "outside": any(not ENTRY_FILE.fullmatch(path) for _, path in changed),
                    "build": next((r["conclusion"] or r["status"] for r in runs if r["name"] == "build"), None),
                    "changes_requested": "CHANGES_REQUESTED" in latest.values()})
    return out


def listed_repos():
    paths = git("ls-tree", "-r", "--name-only", "origin/main", "--", "catalog/plugins").splitlines()
    return {entry_json("origin/main", p).get("repo") for p in paths}


def valid_repo(r):
    return isinstance(r, str) and REPO.fullmatch(r) is not None


def build_rows(prs, shared_by_repo):
    rows = []
    for pr in prs:
        shared = [(e.get("name", "?"),) + shared_by_repo[e["repo"]] for e in pr["entries"]
                  if valid_repo(e.get("repo")) and e["repo"] in shared_by_repo]
        group, why = verdict(pr, shared)
        rows.append({"number": pr["number"], "title": pr["title"], "author": pr["author"], "group": group, "why": why,
                     "shots": [str(e.get("screenshot", "")) for e in pr["entries"]]})
    return rows


def publish(repo, token, body):
    """Writes the issue in `repo`, which must be private."""
    if bot.api("repos/%s" % repo, token=token).get("private") is not True:
        raise SystemExit("DIGEST_REPO is not private: nothing written")
    found = bot.api("repos/%s/issues?state=open&labels=%s" % (repo, LABEL), token=token)
    with tempfile.TemporaryDirectory() as tmp:
        path = os.path.join(tmp, "body.md")
        with open(path, "w", encoding="utf-8") as f:
            f.write(body)
        if found:
            bot.gh("api", "-X", "PATCH", "repos/%s/issues/%d" % (repo, found[0]["number"]), "-F", "body=@" + path, token=token)
        else:
            bot.gh("api", "-X", "POST", "repos/%s/issues" % repo, "-f", "title=Catalog review queue", "-f", "labels[]=" + LABEL,
                   "-F", "body=@" + path, token=token)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--repo", default=os.environ.get("GITHUB_REPOSITORY"))
    ap.add_argument("--cache", default="catalog/.cache/overlap")
    ap.add_argument("--no-overlap", action="store_true")
    ap.add_argument("--dry-run", action="store_true", help="print the issue body instead of writing it (local use: CI logs are public)")
    a = ap.parse_args()
    if not a.repo:
        print("--repo owner/name is needed (or GITHUB_REPOSITORY)", file=sys.stderr)
        return 2
    target, token = os.environ.get("DIGEST_REPO"), os.environ.get("DIGEST_TOKEN")
    if not a.dry_run and not (target and token):
        print("DIGEST_REPO and DIGEST_TOKEN are not both set: nothing to write to")
        return 0
    prs = open_prs(a.repo)
    shared = {}
    if not a.no_overlap:
        wanted = {e.get("repo") for pr in prs for e in pr["entries"]}
        wanted = {r for r in wanted if valid_repo(r)}
        every = sorted(wanted | {r for r in listed_repos() if valid_repo(r)})
        os.makedirs(a.cache, exist_ok=True)
        with concurrent.futures.ThreadPoolExecutor(8) as pool:
            prints = dict(zip(every, pool.map(lambda r: repo_print(r, a.cache), every)))
        shared = overlaps(prints, wanted)
    body = render(build_rows(prs, shared), a.repo)
    if a.dry_run:
        print(body)
    else:
        publish(target, token, body)
        print("digest written: %d pull requests" % len(prs))
    return 0


if __name__ == "__main__":
    sys.exit(main())
