# Reviewing catalog PRs

How to review a pull request that adds or changes a file in `catalog/plugins/` or `catalog/collections/`. Written for
catalog reviewers (the `catalog-reviewers` team), code reviewers (`code-reviewers`) and maintainers. The rules themselves live in
`catalog/README.md` (what authors are told) and `docs/CATALOG.md` (design, trust tiers, distribution types); this page is
the order to check them in, and what to do with the result. `.claude/skills/catalog-review` runs the same checklist with
Claude Code; you don't need it.

## Who decides what

| Tier | Typical PR | Who reviews and approves | Who merges |
|---|---|---|---|
| 1. Entry update | A new screenshot, summary, tags or `tip` on an entry that is already listed | A catalog reviewer, once CI is green | A maintainer |
| 2. New entry | A first listing (`catalog/plugins/<id>.json` added) | A catalog reviewer, after the whole checklist below, with a recommendation comment | A maintainer |
| 3. Maintainer call | Anything under "Hand it to a maintainer" | A maintainer | A maintainer |
| 4. Code and pipeline | `wrapper/`, `tools/`, `.github/workflows/`, docs | A code reviewer | A maintainer |

Only maintainers merge (the ruleset below enforces it). The catalog's trust files (`catalog/downloads.json`, `yanked.json`,
`confirmed.json`, `added.json`, `patches.json`), `.github/CODEOWNERS`, `.claude/` and this page are reviewed and approved by
maintainers only. A reviewer never approves their own PR, or an entry from a repo they maintain. If unsure which tier a PR is,
treat it as the next one up.

## Checklist

Run it in order: the first items are mechanical and catch most problems.

**Start from the automated pre-check.** `.github/workflows/catalog-precheck.yml` posts one comment on every PR that touches
`catalog/` (and updates it on each push), made by `tools/catalog_precheck.py`. It does the mechanical half of items 1 to 7, 9, 12
and 15 for each added or changed entry: the tier, the entry rules, a plain-ASCII summary, the screenshot (pinned to a tag or
commit, the plugin's own repo, loads as an image, with a 320 px thumbnail of it in the comment and an OCR pass: tesseract
reads the image and a manufacturer name in its text (Roland, Korg, Akai, Moog, Novation, Boss, Yamaha and more, listed in
`BRANDS`) is a `CHECK` row; without tesseract on the runner the row says OCR was skipped), the newest release's zips (SHA-256 against the PR text,
`catalog_check.py --catalog` with the tools at current `main`, files that look like ROMs or samples, the licence text in the
zip against `license`; since 2026-12-13 a newest release with no asset matching the pattern is a `FAIL` row, as `build` fails on it, and the
zips checked are then those of the newest release that has them (#1577); a repo that answers under another name is a `CHECK` row), a "Tested on" claim against `tested.json`, and the registry check on the PR's files. Read it first: a
`FAIL` or `CHECK` line is a point for the comment, a clean report still leaves the section at its end to you (names and
branding, licence doubt, GPL source, trust fields, opening the screenshot: the thumbnail saves the click for a first look, but OCR
reads text only, so a logo drawn as a picture and a name OCR misreads still need your eyes). It runs for a fork's PR without a maintainer
approving it (`pull_request_target`; it only reads the PR as data and never runs it), so it is there before you are. It informs;
it never approves, and a release can change after it ran, so item 9's re-check before merging stays yours.

**The other shelves** (`tools/shelf_precheck.py`, since 2026-12-30, offline tests only until a PR runs it). The same comment covers
each added or changed entry of Apps (`catalog/device_apps.json`), Controllers (`catalog/controllers.json`), Companion apps
(`catalog/apps.json`) and closed-source (`catalog/closed/`): the shelf's validator, the screenshot and its OCR, and the release.
For Apps and Controllers it downloads the pinned asset (GitHub releases only), compares the SHA-256, and reads the archive without
unpacking it: the `install.folder`, licence text, ROM-like files, what the programs and scripts ask the system for (network, running
programs, systemd, the USB gadget, kernel modules, `MPC.settings`), set against the entry's `flags` and `user_data`, and on an update
what is new since the listed version. Controller scripts are also checked for programs and for Lua that leaves the sandbox.
Companion apps get their download hashes and asset rules checked; their programs are not opened. A closed-source SDK zip is
repackaged with `tools/sdk_release.py`, as the build does, and goes through `catalog_check.py --catalog`. These entries are always
tier 3, so they are never labelled `precheck-clean`. The hints are text and symbol matches: a missing hint is not proof, so the
source review still stands.

The pre-check also raises the points that used to need a person's eye on the entry: a licence off the open list (with or without
`source_available`), ROM/EPROM/firmware-import wording (a maintainer call), and whether the
README says bundled audio is original (item 13). When the releases API is not readable it falls back to the newest git tags and the public
release page. A report with no findings, touching only plugin entries, labels the PR `precheck-clean`: a filter for the queue, not an approval.
A report longer than a comment holds (a bulk edit of many entries) is cut, with a note; the whole report is in the precheck run's job
summary (2026-12-07, after #1436's 466-entry report failed to post).
Maintainer commands (write access, typed by a person; GitHub's filter rewrites them in a comment a bot or Claude writes): `/merge-check` (one
PR) or `/merge-check all` (every `precheck-clean` PR) re-checks the current head; `/reply <key> [<key> ...]` posts canned text from
`tools/catalog_reply.py` (`--list` shows the keys) and adds `waiting-on-author`. A "changes requested" review adds the label too, and
it comes off again once the author pushes or comments, or a later review approves: `catalog-pr-bot.yml` runs `catalog_pr_bot.py labels`
hourly (not from a review event, whose token is read-only on a fork's PR; 2026-12-13). The queue filter `label:waiting-on-author` is therefore
safe to use; `needs-maintainer` and `do-not-merge` PRs are never relabelled.

### A. Mechanics (tier 1 and 2)
1. **CI is green.** The `build` check runs `tools/test_catalog.py` and the registry check. A red check is the author's to
   fix; quote the failing line from the log in your comment. Locally: `python3 tools/catalog_build.py --check-registry`.
   If the failure is in files the PR doesn't touch, say so: the branch was cut before a registry-wide change, it isn't
   the author's error, and merging `main` in fixes it (#890, #892). A job that shows `failure` with no jobs and no log
   is a CI hiccup: re-run it before judging (#1052, #1015).
   **`--require-portable` errors on entries the PR doesn't touch, right after another PR changed them on `main`**: before
   2026-11-23 the step compared the PR with the tip of `main` instead of the base it was merged with, so a listing merged while
   the run was queued looked changed by the PR (#1094, #1096, #1099 after #1101). Fixed in `catalog.yml`; for a run from before
   the fix, update the branch (a re-run reuses the old merge commit).
   **`expected one asset matching X-*, found 0` in a repo with several entries**, while the author's asset is on its release, is
   release selection: another entry's newer release was judged as this one's. A tag that starts with a digit (`8x8-vst-v1.0.0`)
   and `--require-portable` building only the entry under review used to cause it (#1041, fixed 2026-11-21 in `catalog_build.py`).
   If it comes back, it isn't the author's error either.
2. **Only catalog files change.** A catalog PR that also touches anything outside `catalog/plugins/` or
   `catalog/collections/` is tier 4. Also look for unrelated hunks, entries carried in from a stacked or stale branch,
   and conflict resolutions that roll `main` back (a delisted entry re-added, `flags_reviewed` dropped, an older entry
   restored: #397, #408, #663). Ask for them to be dropped. Use one PR per entry, unless the entries form a collection
   (#453).
3. **The PR is mergeable and comes from a branch, not the fork's `main`.** A PR from `main` can't be updated cleanly
   (#724); ask for a branch.
4. **Summary:** 350 characters or fewer (CI enforces it), plain description, no marketing, no other company's name used
   as a brand ("M1-style" in the summary or tags is fine; a manufacturer name or logo in the plugin name, skin or
   screenshot is not: `docs/CATALOG.md` principle 6). It describes the plugin itself:
   - No credit lines. The `author` field carries credit (#437).
   - Plain ASCII punctuation (#453).
   - Tags agree with it (#685).
   - Say up front if the plugin restarts MPC, needs root, writes outside its own folder, can't run alongside a legacy mod,
     or works only on some MPC OS versions. The detail goes in the README (#438, #706, #724, #876).
   - Testing claims match what was tested: one device means "tested on", not "supports" (#437, #685).
5. **Screenshot:** a `raw.githubusercontent.com` URL pinned to a tag or commit, never a branch, so the image can't change
   under the card. Open it: it shows the plugin's MPC page, and no manufacturer logo. Optional, but ask for one on a new
   entry (comment template below). Check that the file exists at that tag and that it's in the author's own repo, not
   another entry's (#437, #453). A version bump should move the pin too (#783).
6. **`tip`:** a plain link to the author's own Ko-fi, Patreon, GitHub Sponsors or similar page.
7. **PR description:** the PR template is filled in. That means "What and why", plus the `catalog_check.py --catalog`
   output and SHA-256 for each zip, the testing status, and ticked boxes only where the notes back them up (#520, #535,
   #536, #543). If the description is empty, or free text that skips the template (no checks, no SHA-256), ask for the
   template to be filled in as a smaller point; don't skip it because the entry itself looks fine (#408, #990).

### B. Who and what (tier 2)
8. **`repo` and `author`:** the repo exists and is public, and the PR author owns it, belongs to its organisation, or is
   named in its README. If someone lists another person's plugin, ask the owner on the plugin repo before merging.
   **Exception, a port of someone else's open-source plugin** (compiled from their published source): the upstream author's
   confirmation is not needed when their licence allows redistribution (item 12: an SPDX open licence on the list in
   `catalog_build.py`, the licence text shipped in the zip, the source of the binary published). Don't ask for it. Ask only
   when the licence is non-OSI or unclear (that goes to a maintainer: "Licence doubt"), or when the upstream author asks to
   be left out (a delisting request). The port's author still lists the upstream author in `author`, and the zip keeps
   their licence and notices (item 14).
   `author` is the name the person wants shown on the card. It's a name, not a description of the port (#448). It does not
   have to match the repo owner (a developer or brand name differing from the GitHub account is normal), and the pre-check no
   longer flags it. Ask only if it looks like another person's or company's name, or the PR author isn't tied to the repo.
9. **A release exists:** the repo's latest release has an asset matching `asset_pattern` (for example
   `*-mpc-aarch64.zip`), built with `release.py` (it carries `mpc-plugin.json`). The scheduled catalog build validates it
   after merge; a release that fails shows as an issue on this repo, so a missing release just means the card stays empty.
   A build-yourself entry has no release by design (`catalog/README.md`, "If your plugin can't publish a zip").
   For a new entry, also run what CI runs: `python3 tools/catalog_build.py --require-portable <id>`.
   **Run `tools/catalog_check.py <zip> --catalog` with the tools at current `main`, not the PR's base, and read the warnings.**
   "install.sh/uninstall.sh differs from this repo's current template" means the release was built with older tools. CI cannot
   catch it (`--require-portable` passes with warnings), and the author's "0 warnings" is only true for the day they ran it.
   A script that matches a template kept in `tools/release/previous/` (docs/RELEASING.md) gives no warning: a maintainer decided
   that older template still installs correctly, so don't ask for a rebuild for it.
   Ask for a rebuild unless you can show that the missing block is unreachable for this entry, and say why (#1013: the
   zip installed to `/sdcard/Synths` on 3.10.1+; #1016: `retire: []`, benign; 8X8/9X9 1.0.0: `uninstall.sh` left the folder).
   **Releases change after review.** A tag can be deleted and re-cut (8X8/9X9 1.0.0 became 1.0.1 on 2026-11-20, so the
   SHA-256 in the PR no longer matched anything): before a maintainer merges, check the head SHA, the release's asset
   and its SHA-256 again.
   **If it fails on a zip that unpacks to `plugin.json`, `version.xml`, `VST/` and `Plugin Skins/`**, that is Akai's SDK
   one-folder format, not a missing-`release.py` mistake. Offer both fixes: rebuild per-CPU zips with `tools/release.py`
   (or `vst-release.yml` with `sdk_project`), **or** keep the SDK zip, name the asset `*-mpc-sdk.zip` and remove
   `asset_pattern` from the entry, and the catalog converts it itself (`docs/CATALOG.md`, "Releases with only an Akai SDK
   zip"; needs a 32-bit binary in `plugin.json`). Which to suggest: the conversion is the least work for a simple first
   listing, but it takes no `--requires` / `--depends` / `--conflicts` (`tools/sdk_release.py` has none) and refuses a
   Gen2-only plugin, so those need per-CPU zips. For an author who will keep releasing, point them at `vst-release.yml`
   with `sdk_project`, which publishes the per-CPU zips on every run. A literal
   `asset_pattern` (no `*`) is also worth a note: a rename or a new version silently matches nothing.
10. **`id` and `name`:** the `id` is lower case, stable and not already used. It can never change after merge. Neither the
    `id` nor the `name` may take another author's plugin. A second port of the same plugin gets a distinct name and `id`
    (e.g. "OB-Xd by 3dthc"), or the existing author agrees to hand over their entry (#448, #453, #463). The `name` doesn't
    include "OpenMPC", because that reads as published by this project (#845).
11. **`kind`, `style`, `tags`** match what the plugin is (CI checks `style` is on the kind's list in `catalog/styles.json` and that there are 2 to 8
    tags, all in `catalog/tags.json`; you check they are the right ones, and that a PR adding a style or a tag to those files is needed). The
    precheck comment lists each tag with its group and the tags the summary mentions that the entry lacks: ask for the ones that describe
    it (a tape delay without `tape`, a TR-808-style kit without `tr-808`). A new tag goes in the group where people would look for it, and
    isn't a spelling of one already there (add an alias instead). If `min_os` is set it is `"3.10.1"` (CI enforces the value; `"1.3"` or `"1.4"` on a Sample-only entry, where it means the Sample's firmware) and
    the plugin really needs that MPC OS (or Sample firmware) or later: its README or `tested.json` says so. It only hides the card on older
    OS versions (`docs/CATALOG.md`), so a reviewer may approve it; ask the author if nothing supports it.

### C. Licence and contents (tier 2)
12. **Open source:** the repo has a licence file and it matches `license` (an SPDX id). For GPL and LGPL plugins the
    complete source of the released binary must be published: in the repo, or as a source archive the repo links,
    with build steps. A binary-only repo is not listed.
13. **Nobody else's firmware, ROMs or samples in the release.** An emulator that needs the user's own ROM must say so in
    the summary and ship none. `docs/CATALOG.md` principle 7 covers firmware-compiled ports (build-yourself, discontinued
    products only).
    - **Look inside the release zip, not just the repo:** list it (`python3 -I -c "import zipfile..."`, never extract and run)
      and check the skin folder for Akai's stock skin JSON or PNGs, and for bundled third-party "framework files" that need
      crediting (item 14).
    - **Other copyrighted content:** also not allowed, e.g. MIDI files of real songs (#549).
    - **No ROM-extraction tools:** the plugin repo must not ship or promote a tool that pulls a manufacturer's ROM from an
      unlicensed source (#938).
    - **Gaps in existing entries:** if an existing entry slipped through, that's a gap to fix, not a precedent (#901).
14. **Third-party code is credited:** a port of someone else's engine names it in the summary or README and keeps its
    licence and notices.
15. **Device run for installers that touch the system:** a custom installer, or anything that runs as root or hooks MPC
    (`LD_PRELOAD`, fixed addresses), needs one real install, update and uninstall on a device. The output goes in the PR
    before you recommend merge (#571, #834). An ordinary plugin entry can still be listed untested (Listed tier).
    A device claim in the PR ("device-verified on a Live III") has to be in the plugin repo's `tested.json` as well, for that
    entry and version. If the repo has several registry entries, each record needs `"id"`: a record without one counts
    for no entry (`catalog/README.md`, "Report what you tested on"). Check the file, not the PR text (#1041).

## Quality bar and pace

The catalog is open to anyone whose plugin fits the policy. These two rules keep it readable as it grows, and give every developer's work a chance to be seen. They apply to what is submitted, never to who submits it.

**Quality bar (tier 2, with the checklist above).** Hold an entry, with a comment that names what is missing, when:
- it is a variant of a sibling entry (a preset, a colour or a name apart) and would be better as a bank, a skin option or a collection;
- it has no "tested on" note (list it as untested rather than refusing it), no pinned screenshot or no plain summary;
- the same plugin is already listed under another name or developer, or it is a fork or port with the original not credited in the summary or README (item 14).

**Pace.** The aim is 10 new plugins per developer in any 7 days, oldest pull request first (2026-12-29; an aim, not a promise). It matches the review queue (`docs/POLICY.md`): 10 places per developer, refilled as pull requests are merged or closed. Leave `over-limit` pull requests until the label comes off. The pre-check notes when 10 of a developer's plugins were merged in the last 7 days (counted by merge date; updates, moves of an existing entry and repo moves do not count).

**Pre-check rows for the quality bar** (`tools/catalog_quality.py`, new entries only). It fails a new entry with no screenshot (addins excepted), or with the same name or screenshot URL as a listed one. It asks you to look at: a likely variant (same style and similar summary, or one name extending the same developer's other), a summary that reads as a helper for another plugin, and a missing `tested.json` record. It compares with `main`, not with other open pull requests, and does not compare binaries. Whether a plugin does something of its own is yours to decide.

## The daily digest

`catalog-digest.yml` keeps one issue, labelled `review-digest`, up to date each day (run it by hand from the Actions tab). It
lists the open catalog pull requests by what they need next, with each new plugin's screenshot and, when a quarter or more of its
`src/` also appears in one other plugin's repo, which one; `over-limit` ones are only counted. "Looks ready" means CI green,
`precheck-clean` and no shared code; it is not a review, so still look at the screenshot and the names (checklist items 4, 5 and
10). It approves and merges nothing.

The digest is private: it goes to a private repo named by the `DIGEST_REPO` variable, with a fine-grained token in the
`DIGEST_TOKEN` secret that has "Issues: read and write" on that repo only. Without both, or if the repo is public, nothing is
written. It is never printed to this repo's workflow logs or summaries, which anyone can read.

## Hand it to a maintainer

Don't approve, and don't reject either. Comment that you have asked a maintainer, add the `needs-maintainer` label, and
mention `@open-mpc/maintainers` with one line on why. Hand over when:
- **Licence doubt:** a non-OSI or non-commercial licence (PolyForm, CC-NC, "free for personal use"), source said to be
  available but not found, or a port of freeware whose redistribution terms are unclear (#901).
  An unlicensed abandonware engine is the one case a maintainer may accept, under the conditions in `docs/POLICY.md` ("Abandonware",
  if adopted); never approve it as a reviewer.
- **Someone else's product:** an emulation of hardware still on sale, anything that runs a manufacturer's firmware, or a
  name, skin or screenshot that may carry a brand.
- **Risky calls:** the plugin opens network sockets or runs programs, or the entry adds or changes `flags_reviewed`.
  Only a maintainer sets `flags_reviewed`. The pre-check names any risky-call category the entry doesn't list yet and prints the
  exact JSON line to paste into the entry: set it before merging, or the nightly build opens a flag issue for it (2026-12-02).
  The strings are exactly the keys of `RISKY_CALLS` in `tools/catalog_check.py` (spelled and cased as here, no others are accepted):
  `"network"`, `"runs programs"`, `"loads code at runtime"`, `"changes the system"`. List every category the pre-check names, e.g.
  `"flags_reviewed": ["network", "runs programs"]`. `tools/test_catalog.py` checks the pre-check's line against `catalog_check.py`.
- **Controller scripts with a helper** (`catalog/devices/<id>.json`, controller scripts whose programs run as root): always a maintainer. Read the source of every program and
  its build script, compare the calls the checker found with what the add-in says it does, check that the programs stop with MPC and write nothing
  outside their folder, that the `summary` says it runs a program as root, needs the UNVERIFIED CONTROLLER SCRIPTS enhancement and names the MPC
  OS versions tested, and that the device report covers install, update and uninstall. `"aarch64"` goes into `builds` after such a report from a Gen2 device.
- **Controller script entries** (`catalog/controllers.json`): always a maintainer, one entry at a time. Download the zip and check it against the
  entry: the sha256, one folder, a `.ini` with `device`, `script` and `scriptVersion` and no `checksum`, the `.lua` it names, the `script` name in
  `install` matches and is not taken, the Lua is readable source (not obfuscated), no manufacturer artwork, and the device report is real. A
  `kind: "script"` entry (a Lua-only device script that is not a MIDI controller mapping) is reviewed the same way; it has no `works_with` or
  `controller` to check, so read what it does to the project and that `install`/`normal-use`/`uninstall` were covered on the device named.
- **Alternative OS entries** (`catalog/device_apps.json`): always. Check the zip against the entry (stock binary hash check, no rootfs
  writes, `boot_skip`, `content` claims, bundled plugins) and that the device report is real, then hand over; a maintainer sets `flags_reviewed`.
  An entry with `user_data.changes_stock_data: true` lists the `MPC.settings` values it changes in `user_data.mpc_settings`. Read the code that writes
  them: it writes only the names listed, only while MPC is stopped, after a backup and in one replace, refuses a file it does not recognise, and
  offers values MPC itself accepts (for a preference, those in MPC's Preferences menu). The PR says what uninstall leaves behind. Not for
  the plugin list (`pluginList-*`) or `SynthContentLocations`: those are the installers'. Then a maintainer adds `mpc_settings_reviewed`
  with exactly those names (issue #2046).
- **Closed-source entries** (`catalog/closed/`, `CATALOG.md` "Free closed-source plugins"): always. The source and the licence text
  are not reviewed, and there is no `flags_reviewed` step. An audit is separate from this review (`POLICY.md`, "Audits"). Check
  these, then hand over:
  - **Submitter:** the PR author owns the release repo or can write to it, or the owner has confirmed the entry there.
  - **Track record** (`POLICY.md`, 2026-12-20): the developer has 2 or more entries in `catalog/plugins/`, or the PR links a plugin of
    theirs released publicly 2 months or more ago, or a maintainer vouches in the PR. If none holds, count their entries in
    `catalog/closed/`: none yet, the PR may add one; one or more, the oldest has been listed 30 days with no unresolved problem (open
    bug issue, yank or security report), otherwise request changes. Entries listed before 2026-12-20 are not re-checked.
  - **Contact:** issues are enabled on the release repo, or the entry's `homepage` gives one.
  - **Branding:** no other company's names, logos or wordmarks in the plugin name, maker, skin or screenshot (the same rule as for any entry).
    The pre-check converts and checks a closed entry's SDK zip and reads its card screenshot, not its skin: download the zip and look.
  - **It qualifies:** free to download and use; an instrument or effect (no addin, patch or OS); a public repo whose release carries
    one `*-mpc-sdk.zip` (on a repo shared by several closed plugins, one per plugin, each matched only by its entry's `asset_pattern`)
    and no installer of its own; no third-party firmware, ROMs or samples without the rights (OpenMPC hosts the
    converted zip); CI green (it converts the release and runs `catalog_check.py`).
- **Other sources listings** (`catalog/listings/`): always. For a launcher app (`kind: "app"`), also check that the summary says
  what it does on the device and that its page does not say it changes MPC's program or system files. Check that `tools/catalog_listings.py` passes, the shop page works and
  matches the listing (name, price, closed or source-available), the plugin is not built from GPL code without its source, there is no
  ROM, firmware or other company's branding, and for a paid listing the support contact and refund policy exist; then hand over
  (`docs/POLICY.md`, "Other sources").
- **Trust fields:** `featured`, `tier`, `depends`, `conflicts`, `devices`, `retire`, or a new collection. (`min_os` is not one: it is an author opt-out, checked in item 11.)
- **Ownership doubt:** the PR author isn't clearly the repo owner, or an entry changes `repo` or `author`.
- **A yank or a delisting request**, a security report, or a complaint from another author or company.

## After the review
- **All good:** approve, and leave a recommendation comment for the maintainer who merges: the tier, "recommend merge",
  what you checked and anything you couldn't (template below). For a tier 1 update one line is enough. The maintainer merges
  with a merge commit, not a squash, so the author's commits are kept. Right before merging, comment `/merge-check` on the PR
  (write access needed): `catalog-merge-check.yml` re-runs the pre-check on the current head and posts the result, which covers
  item 9's re-check of the release and its SHA-256s. A **tier 1 update by the entry's own author** needs no maintainer:
  once someone else approves the head commit and `build` and `precheck` are green, the hourly `catalog-pr-bot.yml` merges it
  (`tools/catalog_pr_bot.py automerge`; it needs a maintainer's token in the `CATALOG_MERGE_TOKEN` secret, and only reports
  without one). Each run's summary page lists what it merged, the tier 1 candidates still waiting (and on what), and the PRs
  that are a maintainer's to merge. The pre-check marks as FAIL a PR that removes a maintainer-only field (`flags_reviewed`,
  `devices` and so on): that usually means the author edited an older copy of the entry (#1328, 2026-12-02).
- **Small fix needed:** request changes with the exact edit, for example a shorter summary that you counted. For an
  entry update on a branch in this repo you may push the fix yourself; never push to someone else's fork.
- **No reply for 30 days:** close it with a note that it can be reopened at any time. `catalog-pr-bot.yml` does this daily
  (`tools/catalog_pr_bot.py stale`): a reminder after 23 days without a reply to "changes requested" (or the
  `waiting-on-author` label), then the close. `needs-maintainer` PRs are left alone.
- **The branch can't be updated:** a maintainer may reapply the change on current `main` and close the original with a link
  and the reason. The author keeps credit: either their commits are kept through a merge commit, or the new commit has a
  `Co-authored-by` line (#201, #586, #616, #672).
- **One of your points was wrong:** correct it in a new comment rather than editing silently (#893).
- Never edit `downloads.json`, `yanked.json` or `confirmed.json` in a catalog PR.

## Writing the comment
- **Start positive:** thank the author and name something specific before listing problems.
- **Group the points:** use **Blocking**, **Smaller points** and **Optional** sections, and end with one verdict line
  (e.g. "Requesting changes for the name only.").
- **Ask before guessing:** when the intent is unclear, ask (#408, #565).
- **Shared failures:** if `main` fails the same way, say so, so the author isn't blamed for it (#539, #834).
- **Rights disputes:** state the principle and how other entries met it, then give the compliant path (the user's own ROM,
  stand-in data). Don't argue about other entries (#901, #938).
- **Many open PRs from one author:** the review queue is each author's 10 oldest new plugins
  (`QUEUE` in `tools/catalog_pr_bot.py`, 2026-12-29). The hourly bot labels the rest `over-limit`; skip those. A maintainer may
  add `cap-exempt` (a collection split across PRs, say).
- **First-time contributors:** when the PR doesn't follow the catalog flow, give a numbered guide from release to entry
  (#402, #549).

## Comment templates

Screenshot:
> Thanks for listing <name>! Could you add a `screenshot`? The catalog card and the Plugin Manager show it. Use a raw
> GitHub URL pinned to a tag or commit, not a branch: `https://raw.githubusercontent.com/<owner>/<repo>/<tag>/<path>.png`.

Summary too long:
> CI stops at 350 characters for the summary (yours is <n>). Here is a version at <m>: "<text>". Detail belongs in your
> README, which the card links to.

PR from `main`:
> Could you open this from a branch instead of your fork's `main`? Your `main` is <n> commits behind ours, so this PR
> conflicts, and it can't be updated without rewriting your `main`.

Recommendation (after approving):
> Reviewed against docs/CATALOG_REVIEW.md: tier <n>, **recommend merge**. Checked: CI, registry check, summary (<n> chars),
> pinned screenshot, licence <id> with published source, release asset, no ROMs or firmware. Not checked: <anything>.
> Optional for the author: <nits, or "none">.

Handed to a maintainer:
> Thanks! The entry passes the checklist. I've asked a maintainer to look at <reason> before it goes in.

## Code review (tier 4)
A code reviewer checks the change against the PR template's checklist: the offline tests it names were run (and pass in CI),
device claims are dated and say which device, docs are synced, and the repo stays device-generic (`CLAUDE.md`). Approve with
a recommendation comment (what you ran, what you could not), or request changes. Anything touching install scripts, checksums,
release signing or root-on-device behaviour also gets a maintainer's review before merge.

## GitHub setup (maintainers, once)
1. Teams in the `open-mpc` org: `maintainers` (Maintain or Admin on this repo), `catalog-reviewers` and `code-reviewers`.
   `.github/CODEOWNERS` names all three. A team's approval only counts as a code-owner review if it has Write on the repo,
   so give both reviewer teams Write; the ruleset (next step) still keeps them from merging or pushing to `main`. Until
   someone is trusted with approvals, add them with Triage instead (labels, comments, closing).
2. A branch ruleset on `main`: require a pull request with 1 approval, require review from Code Owners, block force
   pushes and deletion, and **Restrict updates** so that only the bypass list can merge. Bypass list: the `maintainers`
   team only. Don't add required status checks: every workflow here runs only for some paths (`build` in `catalog.yml`
   only for catalog and catalog-tool changes), and a required check that never starts blocks the PR for good. Reviewers and
   the merging maintainer look at the checks that did run. The workflows that push (`catalog.yml`'s mirror jobs) push to
   other repositories, so the ruleset doesn't affect them.
3. Labels: `catalog`, `new-entry`, `needs-maintainer`, `waiting-on-author`, `precheck-clean` (set by the pre-check).
4. Add people to a reviewer team after a few reviews that a maintainer has looked over.
