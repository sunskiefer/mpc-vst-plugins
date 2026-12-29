#!/usr/bin/env python3
"""Scheduled helpers for catalog pull requests (.github/workflows/catalog-pr-bot.yml, docs/CATALOG_REVIEW.md "After the review").

  tools/catalog_pr_bot.py stale     [--repo owner/name] [--dry-run]
  tools/catalog_pr_bot.py automerge [--repo owner/name] [--dry-run]
  tools/catalog_pr_bot.py limit     [--repo owner/name] [--dry-run]
  tools/catalog_pr_bot.py labels    [--repo owner/name] [--dry-run]

labels: keeps `waiting-on-author` true to whose turn it is, so the queue can be filtered on it. A catalog PR whose latest decisive review
is "changes requested" gets the label, unless the author has pushed or commented since. The label comes off once the author has
pushed or commented after it was asked for (by that review, or by `/reply`), or once a later review approves. It never touches a PR opened by a maintainer (it
often waits on a third party) or one labelled `needs-maintainer` or `do-not-merge`, and never adds the label to a PR the author has already answered. It runs from the
schedule rather than from a review event because a fork PR's review event gets a read-only token.

stale: a catalog PR whose reviewer asked for changes (the latest review on it is "changes requested", or it carries the
`waiting-on-author` label) and whose author has neither pushed nor commented since gets a reminder after WARN_DAYS and is closed
after CLOSE_DAYS, with a note that it can be reopened at any time (the review doc's 30-day rule). A PR labelled `needs-maintainer`
is waiting on us, not the author, and is left alone.

limit: the review queue (docs/POLICY.md, "Review and merging"), for every author but owners, members and collaborators. An
author's oldest open new plugins fill QUEUE places, less the new plugins of theirs merged in the last 7 days, so no more than
QUEUE pass through in a week. The rest get the `over-limit` label, which comes off by itself, oldest first, as places free up.
Never a close. A pull request waiting on its author takes no place, and updates to a listed entry never count. Ones opened
from NOTE_FROM also get one note; the older backlog is labelled quietly. A maintainer makes an exception with `cap-exempt`.

automerge: a tier 1 entry update (docs/CATALOG_REVIEW.md "Who decides what": only light fields such as `screenshot`, `summary`,
`tags`, `tip` of one existing entry) is merged with a merge commit, pinned to the reviewed head, when all of these hold:
  - the PR changes exactly one existing `catalog/plugins/<id>.json` and catalog_precheck.tier_of_change() calls it tier 1;
  - its author owns the entry's `repo` (the entry's own author updating their card);
  - the `build` and `precheck` checks passed on the head, and none failed;
  - someone other than the author approved the head commit, and no reviewer's latest review asks for changes;
  - GitHub reports it mergeable, it is not a draft, and it has no `needs-maintainer` or `do-not-merge` label.
Only maintainers can merge here (the branch ruleset), so the merge needs a maintainer's token in CATALOG_MERGE_TOKEN; without one
the command only reports what it would merge. Nothing from a PR is executed: entries are read as JSON through the API.
Needs the `gh` CLI. Standard library only.
"""
import argparse
import base64
import datetime
import json
import os
import re
import subprocess
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import catalog_precheck  # noqa: E402

WARN_DAYS, CLOSE_DAYS = 23, 30
WARN_MARK = "<!-- catalog-stale-warning -->"
FOOTER = "\n\n---\n_Posted by the catalog PR bot (`tools/catalog_pr_bot.py`)._"
ENTRY = re.compile(r"catalog/plugins/[^/]+\.json")
NEW_ENTRY = re.compile(r"catalog/(plugins|closed|listings)/[^/]+\.json")
QUEUE = 10                       # new plugins per author in review at once, and through it in any 7 days
NOTE_FROM = "2026-12-30"         # pull requests opened before the cap are labelled without a note
CAP_LABEL, EXEMPT_LABEL = "over-limit", "cap-exempt"
LIMIT_MARK = "<!-- catalog-pr-limit -->"
EXEMPT = {"MEMBER", "OWNER", "COLLABORATOR"}
HOLD = {"needs-maintainer", "do-not-merge", "over-limit"}
LABEL = "waiting-on-author"


def days(a, b):
    return (b - a).total_seconds() / 86400


def ts(s):
    return datetime.datetime.fromisoformat(s.replace("Z", "+00:00"))


# ---------------------------------------------------------------- pure decisions
def stale_action(pr, now):
    """pr: {number, author, labels, catalog (touches catalog/), reviews [{user, state, at}], author_activity [iso times of the author's
    commits and comments], warned_at (iso or None)}. -> None, ("warn", text) or ("close", text)."""
    if not pr["catalog"] or HOLD & set(pr["labels"]):
        return None
    last_author = max((ts(t) for t in pr["author_activity"]), default=None)
    reviews = sorted((r for r in pr["reviews"] if r["user"] != pr["author"] and r["state"] in ("APPROVED", "CHANGES_REQUESTED")),
                     key=lambda r: r["at"])
    asked = None
    if reviews and reviews[-1]["state"] == "CHANGES_REQUESTED":
        asked = ts(reviews[-1]["at"])
    if asked is None and "waiting-on-author" in pr["labels"]:
        asked = last_author or now
    if asked is None or (last_author and last_author > asked):
        return None   # nothing asked, or the author answered since
    idle = days(max(asked, last_author) if last_author else asked, now)
    if idle >= CLOSE_DAYS:
        return ("close", "Closing this after %d days without a reply to the review, as docs/CATALOG_REVIEW.md describes. Nothing is lost: "
                "reopen it (or open a new PR) whenever you are ready, and it picks up where it left off. Thanks for the contribution!"
                % CLOSE_DAYS + FOOTER)
    if idle >= WARN_DAYS and not pr.get("warned_at"):
        return ("warn", WARN_MARK + "\nA friendly reminder: the review above is waiting on you. If there is no reply within %d days this PR "
                "will be closed, and you can reopen it any time after that. If you are stuck, just ask here." % (CLOSE_DAYS - WARN_DAYS) + FOOTER)
    return None


def label_action(pr):
    """pr: {labels, catalog, author, reviews [{user, state, at}], author_activity [iso times], label_at (when `waiting-on-author` was last
    added, iso or None)}. -> "add", "remove" or None. Whose turn it is: the author's after a "changes requested" review (or a `/reply`)
    until the author pushes or comments, the reviewer's after that."""
    if not pr["catalog"] or HOLD & set(pr["labels"]):
        return None
    has = LABEL in pr["labels"]
    last_author = max((ts(t) for t in pr["author_activity"]), default=None)
    decisive = sorted((r for r in pr["reviews"] if r["user"] != pr["author"] and r["state"] in ("APPROVED", "CHANGES_REQUESTED")),
                      key=lambda r: r["at"])
    latest = decisive[-1] if decisive else None
    asks = []
    if latest and latest["state"] == "CHANGES_REQUESTED":
        asks.append(ts(latest["at"]))
    if has and pr.get("label_at"):
        asks.append(ts(pr["label_at"]))
    asked = max(asks, default=None)
    if has:
        if asked and last_author and last_author > asked:
            return "remove"          # the author answered: the reviewer's turn
        if latest and latest["state"] == "APPROVED" and (not pr.get("label_at") or ts(latest["at"]) > ts(pr["label_at"])):
            return "remove"          # approved since the label was asked for
        return None
    if asked and not (last_author and last_author > asked):
        return "add"
    return None


def eligible(pr):
    """None when the PR is the kind auto-merge handles (a light-fields update of one existing entry), else why it never will be.
    Those are a maintainer's to merge and are listed apart from candidates that are only waiting on something."""
    f = pr["files"]
    if len(f) != 1:
        return "%d files" % len(f)
    if not ENTRY.fullmatch(f[0]["filename"]):
        return "not a plugin entry"
    if f[0]["status"] == "added":
        return "new entry (tier 2)"
    if f[0]["status"] != "modified":
        return "entry %s" % f[0]["status"]
    if pr["old"] is not None and pr["new"] is not None:
        tier, what = catalog_precheck.tier_of_change(pr["old"], pr["new"])
        if tier != 1:
            return "tier %d (%s)" % (tier, what)
    return None


def automerge_reasons(pr):
    """pr: {author, draft, labels, mergeable, files [{filename, status}], old, new (entry dicts), checks {name: conclusion},
    reviews [{user, state, commit}], head}. -> [] when it may be merged, else the reasons it may not."""
    why = []
    if pr["draft"]:
        why.append("draft")
    if HOLD & set(pr["labels"]):
        why.append("label " + ", ".join(sorted(HOLD & set(pr["labels"]))))
    if len(pr["files"]) != 1 or pr["files"][0]["status"] != "modified" or not ENTRY.fullmatch(pr["files"][0]["filename"]):
        why.append("not a change to exactly one existing entry")
    elif pr["old"] is None or pr["new"] is None:
        why.append("entry not readable")
    else:
        tier, what = catalog_precheck.tier_of_change(pr["old"], pr["new"])
        if tier != 1 or what == "no change":
            why.append("tier %d (%s)" % (tier, what))
        if pr["new"].get("id") != pr["old"].get("id"):
            why.append("id changed")
        owner = str(pr["old"].get("repo", "")).split("/")[0].lower()
        if pr["author"].lower() != owner:
            why.append("author %s does not own %s" % (pr["author"], pr["old"].get("repo")))
    for name in ("build", "precheck"):
        if pr["checks"].get(name) != "success":
            why.append("%s is %s" % (name, pr["checks"].get(name) or "missing"))
    bad = sorted(n for n, c in pr["checks"].items() if c in ("failure", "cancelled", "timed_out", "action_required"))
    if bad:
        why.append("failing checks: " + ", ".join(bad))
    latest = {}
    for r in pr["reviews"]:
        if r["user"] != pr["author"] and r["state"] in ("APPROVED", "CHANGES_REQUESTED", "DISMISSED"):
            latest[r["user"]] = r
    if any(r["state"] == "CHANGES_REQUESTED" for r in latest.values()):
        why.append("changes requested")
    if not any(r["state"] == "APPROVED" and r["commit"] == pr["head"] for r in latest.values()):
        why.append("no approval of the head commit")
    if pr["mergeable"] is False:
        why.append("merge conflict with main")
    elif pr["mergeable"] is not True:
        why.append("GitHub has not worked out mergeability yet (next run)")
    return why


def new_entries(files):
    """How many new plugins a pull request's files add. A moved entry (same file name removed elsewhere) is not new."""
    gone = {f["filename"].rsplit("/", 1)[1] for f in files if f["status"] == "removed" and NEW_ENTRY.fullmatch(f["filename"])}
    return sum(1 for f in files if f["status"] == "added" and NEW_ENTRY.fullmatch(f["filename"])
               and f["filename"].rsplit("/", 1)[1] not in gone)


def over_cap(prs):
    """Numbers of the open PRs the queue holds. prs: [{number, author, assoc, labels, open, created, entries}], holding the open
    PRs, and as not open the ones merged in the last 7 days."""
    held, used = [], {}
    for p in prs:
        if not p["open"]:
            used[p["author"].lower()] = used.get(p["author"].lower(), 0) + p["entries"]
    for p in sorted((p for p in prs if p["open"]), key=lambda p: (p["created"], p["number"])):
        if not p["entries"] or p["assoc"] in EXEMPT or EXEMPT_LABEL in p["labels"] or LABEL in p["labels"]:
            continue
        who = p["author"].lower()
        if used.get(who, 0) >= QUEUE:
            held.append(p["number"])
        used[who] = used.get(who, 0) + p["entries"]
    return sorted(held)


def limit_note(author):
    return ("%s\nThanks for the contributions, @%s. Each author has %d new plugins in review at a time, and no more than %d a week, "
            "so each gets a proper look. This one is waiting its turn: nothing needs doing, and the `%s` label comes off by itself, "
            "oldest first. To move it up, close one of your older open ones (a closed PR can be reopened). See docs/POLICY.md, "
            "\"Review and merging\"." % (LIMIT_MARK, author, QUEUE, QUEUE, CAP_LABEL) + FOOTER)


def merged_since(repo, since):
    """PRs merged on or after `since` (closed ones are listed by last update, so paging stops at the first one untouched since)."""
    out, page = [], 1
    while True:
        got = api("repos/%s/pulls?state=closed&sort=updated&direction=desc&per_page=100&page=%d" % (repo, page))
        out += [p for p in got if (p.get("merged_at") or "") >= since]
        if len(got) < 100 or got[-1]["updated_at"] < since:
            return out
        page += 1


def run_limit(repo, dry):
    since = (datetime.datetime.now(datetime.timezone.utc) - datetime.timedelta(days=7)).strftime("%Y-%m-%dT%H:%M:%SZ")
    open_prs = paged("repos/%s/pulls?state=open" % repo)

    def row(p):
        return {"number": p["number"], "author": p["user"]["login"], "assoc": p.get("author_association", "NONE"),
                "labels": [l["name"] for l in p["labels"]], "open": p["state"] == "open", "created": p["created_at"],
                "entries": new_entries(paged("repos/%s/pulls/%d/files" % (repo, p["number"])))}

    prs = [row(p) for p in open_prs if p.get("author_association") not in EXEMPT]
    waiting = {p["author"].lower() for p in prs if p["entries"]}
    used = {}
    for p in merged_since(repo, since) if waiting else []:
        who = p["user"]["login"].lower()
        if who in waiting and used.get(who, 0) < QUEUE:      # a full queue needs no further reading
            prs.append(row(p))
            used[who] = used.get(who, 0) + prs[-1]["entries"]
    held = set(over_cap(prs))
    for p in open_prs:
        n, labelled = p["number"], CAP_LABEL in [l["name"] for l in p["labels"]]
        if (n in held) == labelled:
            continue
        print("%s %s #%d%s" % ("add" if n in held else "remove", CAP_LABEL, n, " [dry run]" if dry else ""))
        if dry:
            continue
        if n not in held:
            gh("api", "-X", "DELETE", "repos/%s/issues/%d/labels/%s" % (repo, n, CAP_LABEL))
            continue
        gh("api", "-X", "POST", "repos/%s/issues/%d/labels" % (repo, n), "-f", "labels[]=" + CAP_LABEL)
        if p["created_at"][:10] >= NOTE_FROM and not any(LIMIT_MARK in (c.get("body") or "")
                                                        for c in paged("repos/%s/issues/%d/comments" % (repo, n))):
            gh("api", "repos/%s/issues/%d/comments" % (repo, n), "-f", "body=" + limit_note(p["user"]["login"]))


# ---------------------------------------------------------------- GitHub
def gh(*args, token=None):
    env = dict(os.environ, **({"GH_TOKEN": token} if token else {}))
    return subprocess.run(["gh", *args], capture_output=True, text=True, check=True, env=env).stdout


def api(path, *extra, token=None):
    return json.loads(gh("api", path, *extra, token=token) or "null")


def paged(path):
    out, page = [], 1
    while True:
        got = api("%s%sper_page=100&page=%d" % (path, "&" if "?" in path else "?", page))
        out += got
        if len(got) < 100:
            return out
        page += 1


def entry_at(repo, path, ref):
    try:
        return json.loads(base64.b64decode(api("repos/%s/contents/%s?ref=%s" % (repo, path, ref))["content"]))
    except (subprocess.CalledProcessError, ValueError, KeyError, TypeError):
        return None


def run_stale(repo, dry):
    now = datetime.datetime.now(datetime.timezone.utc)
    for p in paged("repos/%s/pulls?state=open" % repo):
        n, author = p["number"], p["user"]["login"]
        files = paged("repos/%s/pulls/%d/files" % (repo, n))
        comments = paged("repos/%s/issues/%d/comments" % (repo, n))
        pr = {"number": n, "author": author, "labels": [l["name"] for l in p["labels"]],
              "catalog": any(f["filename"].startswith("catalog/") for f in files),
              "reviews": [{"user": r["user"]["login"], "state": r["state"], "at": r["submitted_at"]}
                          for r in paged("repos/%s/pulls/%d/reviews" % (repo, n)) if r.get("submitted_at")],
              "author_activity": [c["commit"]["committer"]["date"] for c in paged("repos/%s/pulls/%d/commits" % (repo, n))
                                  if (c.get("author") or {}).get("login") == author]
                                 + [c["created_at"] for c in comments if c["user"]["login"] == author],
              "warned_at": next((c["created_at"] for c in reversed(comments) if WARN_MARK in (c.get("body") or "")
                                 and c["user"]["type"] == "Bot"), None)}
        act = stale_action(pr, now)
        if not act:
            continue
        print("%s #%d" % (act[0], n))
        if dry:
            continue
        gh("api", "repos/%s/issues/%d/comments" % (repo, n), "-f", "body=" + act[1])
        if act[0] == "close":
            gh("api", "-X", "PATCH", "repos/%s/pulls/%d" % (repo, n), "-f", "state=closed")


def run_labels(repo, dry):
    for p in paged("repos/%s/pulls?state=open" % repo):
        n, author = p["number"], p["user"]["login"]
        files = paged("repos/%s/pulls/%d/files" % (repo, n))
        if not any(f["filename"].startswith("catalog/") for f in files):
            continue
        if p.get("author_association") in ("OWNER", "MEMBER"):
            continue   # a maintainer's PR often waits on someone else (#1544 waited on the plugin's author): set by hand
        comments = paged("repos/%s/issues/%d/comments" % (repo, n))
        labels = [l["name"] for l in p["labels"]]
        label_at = None
        if LABEL in labels:
            label_at = max((e["created_at"] for e in paged("repos/%s/issues/%d/events" % (repo, n))
                            if e.get("event") == "labeled" and (e.get("label") or {}).get("name") == LABEL), default=None)
        pr = {"author": author, "labels": labels, "catalog": True, "label_at": label_at,
              "reviews": [{"user": r["user"]["login"], "state": r["state"], "at": r["submitted_at"]}
                          for r in paged("repos/%s/pulls/%d/reviews" % (repo, n)) if r.get("submitted_at")],
              "author_activity": [c["commit"]["committer"]["date"] for c in paged("repos/%s/pulls/%d/commits" % (repo, n))
                                  if (c.get("author") or {}).get("login") == author]
                                 + [c["created_at"] for c in comments if c["user"]["login"] == author]}
        act = label_action(pr)
        if not act:
            continue
        print("%s %s #%d%s" % (act, LABEL, n, " [dry run]" if dry else ""))
        if dry:
            continue
        if act == "add":
            gh("api", "-X", "POST", "repos/%s/issues/%d/labels" % (repo, n), "-f", "labels[]=" + LABEL)
        else:
            gh("api", "-X", "DELETE", "repos/%s/issues/%d/labels/%s" % (repo, n, LABEL))


def pull(repo, n, tries=4):
    """The PR, re-read while GitHub is still computing "mergeable" (null on the first read after a push or a change to main)."""
    for k in range(tries):
        full = api("repos/%s/pulls/%d" % (repo, n))
        if full.get("mergeable") is not None or k == tries - 1:
            return full
        time.sleep(3 * (k + 1))


def summary(lines):
    path = os.environ.get("GITHUB_STEP_SUMMARY")
    if path:
        with open(path, "a", encoding="utf-8") as f:
            f.write("\n".join(lines) + "\n")


def run_automerge(repo, dry):
    token = os.environ.get("CATALOG_MERGE_TOKEN")
    if not token:
        print("CATALOG_MERGE_TOKEN is not set: reporting only (only maintainers can merge)")
        dry = True
    merged, waiting, other = [], [], []
    for p in paged("repos/%s/pulls?state=open" % repo):
        n = p["number"]
        files = paged("repos/%s/pulls/%d/files" % (repo, n))
        if not any(f["filename"].startswith("catalog/plugins/") for f in files):
            continue
        path = files[0]["filename"] if len(files) == 1 else None
        base = {"author": p["user"]["login"], "files": [{"filename": f["filename"], "status": f["status"]} for f in files]}
        full = pull(repo, n) if path and files[0]["status"] == "modified" else p
        base["old"] = entry_at(repo, path, full["base"]["sha"]) if path and files[0]["status"] == "modified" else None
        base["new"] = entry_at(repo, path, full["head"]["sha"]) if path else None
        not_ours = eligible(base)
        if not_ours:
            other.append((n, p["title"], not_ours))
            continue
        head = full["head"]["sha"]
        runs = api("repos/%s/commits/%s/check-runs?per_page=100" % (repo, head))["check_runs"]
        pr = dict(base, draft=p.get("draft", False), labels=[l["name"] for l in p["labels"]], mergeable=full.get("mergeable"),
                  checks={r["name"]: r["conclusion"] or r["status"] for r in runs if r["conclusion"] != "skipped"},
                  reviews=[{"user": r["user"]["login"], "state": r["state"], "commit": r.get("commit_id")}
                           for r in paged("repos/%s/pulls/%d/reviews" % (repo, n))],
                  head=head)
        why = automerge_reasons(pr)
        if why:
            waiting.append((n, p["title"], "; ".join(why)))
            print("waiting #%d: %s" % (n, "; ".join(why)))
            continue
        approver = next(r["user"] for r in reversed(pr["reviews"]) if r["state"] == "APPROVED" and r["commit"] == head)
        print("merge #%d at %s (approved by %s)%s" % (n, head[:8], approver, " [dry run]" if dry else ""))
        merged.append((n, p["title"], "approved by @%s at `%s`%s" % (approver, head[:8], " (dry run)" if dry else "")))
        if dry:
            continue
        gh("api", "-X", "PUT", "repos/%s/pulls/%d/merge" % (repo, n), "-f", "merge_method=merge", "-f", "sha=" + head, token=token)
        gh("api", "repos/%s/issues/%d/comments" % (repo, n), "-f", "body=Merged automatically: a tier 1 update of `%s` by the "
           "entry's own author, approved by @%s on `%s` with `build` and `precheck` green (docs/CATALOG_REVIEW.md).%s"
           % (path, approver, head[:12], FOOTER))
    for n, t, why in other:
        print("not for auto-merge #%d: %s" % (n, why))
    rows = ["## Catalog auto-merge%s" % (" (report only)" if dry else ""), ""]
    for head_, items in (("Merged", merged), ("Tier 1 candidates waiting", waiting), ("Not for auto-merge (a maintainer merges)", other)):
        rows += ["### %s (%d)" % (head_, len(items)), ""] + (["| PR | Title | Why |", "|---|---|---|"] +
                 ["| #%d | %s | %s |" % (n, t.replace("|", "/"), w) for n, t, w in items] if items else ["none"]) + [""]
    summary(rows)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("command", choices=["stale", "automerge", "limit", "labels"])
    ap.add_argument("--repo", default=os.environ.get("GITHUB_REPOSITORY"))
    ap.add_argument("--dry-run", action="store_true")
    a = ap.parse_args()
    if not a.repo:
        print("--repo owner/name is needed (or GITHUB_REPOSITORY)", file=sys.stderr)
        return 2
    try:
        {"stale": run_stale, "automerge": run_automerge, "limit": run_limit, "labels": run_labels}[a.command](a.repo, a.dry_run)
    except FileNotFoundError:
        print("Error: the gh CLI is not installed or not on PATH", file=sys.stderr)
        return 1
    except subprocess.CalledProcessError as e:
        print("Error running gh: %s\n%s" % (e, e.stderr), file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
