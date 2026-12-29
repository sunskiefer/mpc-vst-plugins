# Plugin catalog

Open-source MPC/Force VST plugins, with versions and download links discovered from each plugin's GitHub releases.
Design: `docs/CATALOG.md`. Formats: `docs/CATALOG_SPEC.md`.

## Add your plugin
Using an AI coding agent? The [workflow page](https://open-mpc.github.io/workflow.html#with-an-ai-agent-recommended) has a prompt that
runs the steps below for you and stops for your approval before it opens the PR.

1. Make a release zip with `tools/release.py` (or the `vst-release.yml` workflow) with `--repo owner/name --license <SPDX>`,
   and check it: `tools/catalog_check.py <zip> --catalog` (from the current `main` of this repo, and build with that `main` too:
   a warning that `install.sh` or `uninstall.sh` differs from the template means the zip was built with older tools and may lack
   an installer fix, so rebuild it). Publish it as a GitHub release on your repo. (A plain Akai SDK
   folder zip, with `plugin.json`, `version.xml`, `VST/` and `Plugin Skins/`, is not a release zip. Either use `release.py`,
   or attach it as `<Name>-<version>-mpc-sdk.zip` and leave `asset_pattern` out: the catalog converts it, see
   `docs/CATALOG.md`. The conversion suits a simple plugin; one that needs `--requires` / `--depends` / `--conflicts`,
   or is Gen2-only, must publish per-CPU zips, and `vst-release.yml` with `sdk_project` does that from an SDK project on
   every release.) If it needs something
   else (your own ROMs, a network connection, another plugin in the same project), say so in one line with `--requires`: the
   site shows it as "Needs" and the installers print it before installing. If it needs another catalog plugin (an Out that plays
   its host plugin's outputs), declare it with `--depends percolator>=2.0.0` (or `--depends tr-mpc=same` for the same version; repeat
   the flag for more), and a plugin it must not be installed with with `--conflicts <id>` (workflow inputs `depends`, `conflicts`,
   space separated). The installers then add the dependency for the user and refuse the conflict; the catalog hides a version whose
   dependency it can't offer. An entry can also carry `"depends": [...]` / `"conflicts": [...]` itself, used when the zip has none
   (docs/CATALOG_SPEC.md, "Dependencies").
2. Open a PR adding `catalog/plugins/<id>.json` (the `<id>` in your manifest; a file directly in `catalog/` is never read, and
   `--check-registry` fails on it):
   ```json
   { "id": "my-synth", "name": "My Synth", "author": "Your name", "repo": "you/my-synth-vst",
     "kind": "instrument", "license": "MIT", "summary": "One line.",
     "style": "sampler-rompler", "tags": ["rompler", "vintage"], "screenshot": "optional https URL", "youtube": "optional https://youtu.be/... link", "asset_pattern": "*-mpc-armv7.zip" }
   ```
   `style` is one of the fixed styles for your plugin's kind (`catalog/styles.json`, which also has their labels; CI refuses any
   other); `tags` are 2 to 8 from `catalog/tags.json` (CI refuses others, see below). Both feed the site's chips and search. The styles:
   - Instruments: `polysynth`, `mono-bass`, `wavetable`, `fm`, `macro-hybrid`, `physical-modeling`, `keys-organ`, `drum-machine`, `sampler-rompler`, `groovebox`, `experimental`, `dj-players`, `utility`
   - MIDI (`role: "midi"`): `step-sequencer`, `generative`, `arp-chord`, `utility`
   - Effects: `reverb`, `delay`, `modulation`, `distortion`, `lofi-tape`, `dynamics`, `filter-eq`, `granular`, `pitch-vocal`, `glitch-performance`, `multi-fx`, `mixing`, `utility`
   - Addins: `audio`, `control`, `utility`
   If none fits, propose one in your PR (an entry in `catalog/styles.json`). If your license is not on the open-source list but
   the source is public, add `"source_available": true`: the plugin is listed with a "Restricted use" badge and
   its own license text shown. `screenshot` is an `https://` link to an image (a raw GitHub link to a PNG/JPG in your
   repo, pinned to a tag or commit); the card shows it in a 2:1 frame, cropping other shapes. Anything but `https://` is ignored.
   `youtube` is an optional `https://youtube.com/...` or `https://youtu.be/...` link (a demo video or playlist); the plugin's popup on the catalog
   page shows a Video button next to "Copy link". Any other address fails the registry check.
   **Tags** are clickable on the cards and drive the tag chips. Pick 2 to 8 from `catalog/tags.json`, which groups them: *Type & technique*
   (`granular`, `tape-echo`, `subtractive`), *Sounds like* (`drums`, `pads`, `vocal`), *Character* (`lo-fi`, `ambient`, `vintage`),
   *Features* (`tempo-sync`, `multi-out`, `user-roms`), *Inspired by* (`tr-808`, `dx7`), *Built on* (`airwindows`, `vcv-rack`) and *Genre &
   scene*. Don't repeat your kind or style (a reverb's style is already `reverb`; the Reverb tag filter finds it). CI refuses a spelling
   variant and names the one to use (`lofi` -> `lo-fi`), and refuses a tag not in the file; if nothing fits, add your tag to the right group in
   the same PR. The PR check lists your tags with their groups and suggests ones your summary mentions.
   A plugin that exists for Gen2 (aarch64) only, because its engine can't run on 32-bit ARM, sets `"asset_pattern": "*-mpc-aarch64.zip"` and
   ships just that zip (docs/GEN2.md); it is listed as "Gen2 only".
3. CI checks the entry and your latest release. Once merged, new releases appear automatically (nightly, or
   run the "Catalog build" workflow).

Reviewers check new entries against [docs/CATALOG_REVIEW.md](../docs/CATALOG_REVIEW.md); reading it first saves a round trip.
These are the points reviewers most often send back:
- **Name and id:** `author` is the name you want shown (it's public). Don't reuse another author's plugin name or `id`,
  and don't put "OpenMPC" in the name.
- **Summary:** it describes the plugin, with no credit lines and plain ASCII punctuation. It says up front if the plugin
  restarts MPC, needs root, writes outside its folder or works only on some MPC OS versions. It claims only the testing
  you did.
- **Screenshot:** it comes from your own repo, and the file exists at the pinned tag.
- **The PR:** fill in the template, with the `catalog_check.py --catalog` output and the zip's SHA-256. Open it from a
  branch, with one PR per entry and nothing unrelated in the diff.
- **Other people's material:** no ROMs, firmware, samples or other copyrighted content (such as MIDI files of real songs).
  No tools in your repo that fetch a manufacturer's ROM from an unlicensed source.

One thing to know before you open several: until your first PR is merged you can have at most 5 catalog pull requests open at
once. A bot notes any beyond that and they wait until you finish or close some (a closed PR can be reopened).

## Change your listing
A new screenshot, a better summary, tags or a tip link: change your own entry the same way you added it, with a PR. You don't
need a clone or a command line:
1. Open `catalog/plugins/<id>.json` on GitHub and click the pencil ("Edit this file"). GitHub offers to fork the repo for you.
2. Change the field (for a screenshot, a raw GitHub link pinned to a tag or commit) and click "Propose changes", then
   "Create pull request".
3. Say in one line what changed. A reviewer checks it against [docs/CATALOG_REVIEW.md](../docs/CATALOG_REVIEW.md) and merges it.

For a screenshot: the card shows it in a 2:1 frame (1280x640 is ideal) and crops other shapes, so a 5:4 image loses its top and
bottom. An image with a dark background looks dark on the card, so a lighter, opaque background stands out more. A change to
`id`, `repo` or `author` goes to a maintainer for review, so say why in the PR.

## Many plugins from one repo: a collection
If your repo publishes several plugins (each with its own release zip and `asset_pattern`), group them so the catalog shows one card
instead of one per plugin. **More than 5 entries from one repo by the same `author` without a collection fail the registry check (CI).** Entries
credited to different authors are counted separately, so a repo that hosts a few ports of other people's plugins is not forced into one.

Several entries in one repo (with or without a collection) need three things: a tag prefix of their own for each product, ending in
`v<version>` (`8x8-vst-v1.0.0`, not `1.0.0`); a distinct `asset_pattern` for each; and an `id` on every `tested.json` record. A record
without `id` counts for no entry once the repo has two or more, so a repo whose `tested.json` has none shows every entry as Listed.

1. Add `catalog/collections/<id>.json`:
   ```json
   { "id": "my-pack", "title": "My Pack", "author": "Your name", "repo": "you/my-pack",
     "summary": "One line about the set.", "screenshot": "optional https URL" }
   ```
2. Add `"collection": "my-pack"` to each member's `catalog/plugins/<id>.json`. Every member must have the collection's `repo`, and a
   collection needs at least 2 members. Nothing else changes: each member keeps its own release, versions, checks, tier and download.

**A suite kept in several repos** (one repo per plugin, by one author): add `"repos"` to the collection file, listing the members'
repos; `repo` stays the suite's home (a README or overview repo, used for the Source link) and may itself hold no plugin:
```json
{ "id": "my-suite", "title": "My Suite", "author": "Your name", "repo": "you/my-suite",
  "repos": ["you/mpc-vst-one", "you/mpc-vst-two"], "summary": "One line about the set." }
```
Each member's `repo` must be `repo` or one of `repos`, and every member must have the collection's `author`. People can still pick
single members from the collection view, as with any collection.

The card shows the collection's screenshot (or a collage of the members'), how many instruments and effects it holds, and the first few
members; View all opens a list grouped by kind where people tick members (or Pick all) for the install list. The collection appears under
each tab its members cover, sorted by its best member tier and its most downloaded member. A release that updates several members on one day is one
feed entry. (Live since 2026-11-02.)

Open-source licenses (list in `tools/catalog_build.py`) or public source with `source_available` set. No versions or
checksums go in the entry.

**Skins and branding.** A listed plugin's skin, screenshot and name must not use another company's name or logo: no
manufacturer logos or wordmarks, no logo-bearing front-panel artwork, no trademarked product art, no manufacturer's name as
the plugin's title. The summary and tags may name what you model in a descriptive way ("Minimoog-style", "inspired by the
LXR-02"), as long as they don't suggest the original maker made or endorses it. Put the full credit in your repo's README. A listing found to break this is removed by a PR that deletes `catalog/plugins/<id>.json`; once the
skin and screenshot are clean, re-add the entry with a new PR (the same one-file change as the first listing).

## Addins
The catalog site's Addins shelf lists anything that extends MPC OS, in three types: **Preload** (a library MPC loads when it starts, through
`LD_PRELOAD`, kind `"addin"`, running as root), **Script** (`kind: "script"` in `catalog/controllers.json`, Lua only and sandboxed, installed
by the Plugin Manager; or a `catalog/devices/` entry with `"controller": false`, which has a helper) and **Device patch** (`catalog/patches.json`, run by hand).
An addin (a library MPC loads when it starts, through `LD_PRELOAD`) is listed the same way, with `"kind": "addin"` in its
entry. Package it with `tools/release_addin.py` instead of `release.py`: see `docs/ADDINS.md`. If your library replaces a function
another addin also replaces and either of you doesn't pass the call on (no `dlsym`/`dlvsym` lookup), both cards say so: docs/ADDINS.md.

**A controller script that starts a program** goes in `catalog/devices/<id>.json` instead, with `"layout": "devices"`. Package it with
`tools/release_devices.py`: docs/ADDINS.md, "Controller scripts with a program". A script without a program goes in `catalog/controllers.json`
(docs/ADDING_TO_THE_CATALOG.md); a Lua-only script that is not a MIDI controller mapping (a workflow or utility device script) uses the same file
with `"kind": "script"` and `tools/package_controller.py --kind script`; the site shows it under Script on the Addins shelf, not on the
Controllers shelf.

## Alternative OS
An app that replaces the stock MPC app at boot is listed from `catalog/device_apps.json` on the site's Apps tab: **MPC Sample OS** under
the MPC Sample switch (`"device": "mpc-sample"`), **Apps** under MPC / Force (`"device": "mpc"` plus the `models` it runs on).
Open a PR adding one object to `systems` (fields: docs/CATALOG_SPEC.md, "Alternative OS"). Before you do, you need: a device report
on a real device for the version you list (first boot, normal use, returning to the stock app, uninstall), a check of the stock binary's
hash before starting, nothing written to the root filesystem, the stock device back when booting without your card or drive, a way to skip
it at boot, the stock app's projects and samples left alone (and its settings, unless the entry lists each `MPC.settings` value it changes
in `user_data.mpc_settings`, which a maintainer reviews), full source (kernel modules too) and no third-party content or manufacturer branding you lack
permission for. Root, kernel modules, USB gadget changes and network services are fine but must be declared in `flags`; a maintainer
reviews them and adds `flags_reviewed`, and the card shows them. `python3 tools/device_apps_check.py` checks the file.

## Other sources (closed-source or paid plugins)
A plugin whose source is closed, or that you sell, can be listed as a link on the site's **Other sources** section. The card links to
your own site; the catalog hosts no file, shows no checksum and installs nothing, and Plugin Manager and the installers never offer it.
Free closed-source plugins go here too (or, to be installed by Plugin Manager, in `catalog/closed/`: docs/CATALOG.md,
"Free closed-source plugins"). Open a PR adding `catalog/listings/<id>.json` (fields: docs/CATALOG_SPEC.md, "Other
sources"); `python3 tools/catalog_listings.py` checks it. Add an optional `screenshot` (an `https://` link to an image, shown
on the card as a thumbnail that links to your shop page; same 2:1 framing advice as above). A maintainer reviews every listing against `docs/POLICY.md`, "Other sources":
no ROMs, firmware or unlicensed samples, no other company's branding, no closed binary built from GPL code; for a paid listing a support
contact answered within 14 days, and a refund policy on your shop page. A licence key may need a connection to activate or renew;
if it does, say so in the summary, including how often. If your source is open,
add your plugin to the catalog proper instead (above).

## Companion apps
A desktop or phone app that works with a standalone MPC but is not a plugin (for example MPC Link) is listed on the site's **Companion apps**
tab from `catalog/apps.json`, not from `catalog/plugins/`. Open a PR adding one object to `apps`: `id`, `title`, `summary`, `author`,
`license` (open source), `repo` (`owner/name`), `release` (https link to the release page), `platforms` (`macos`, `windows`, `linux`, `android`, `ios`),
and `assets` (`{platform, label, pattern}` rules, for example `MyApp-*-macOS.zip`), plus optional `version`, `needs` (list) and `tested` (`{device, os}`).
The nightly build reads your newest stable GitHub release and fills in the download links, version and sha256 (from the asset's digest, or a `SHA256SUMS`
file in the release), so a new release needs no PR here; `tested` is the one thing you update by hand. Without `assets`, give `release` and pin `downloads`
(`{platform, label, url, sha256}`) yourself. `python3 tools/app_check.py` checks the file; `python3 tools/app_resolve.py --out /tmp/x` shows what the build would publish.
Nothing is installed on the device by the catalog or the installer app: the card only links to your release.

## If your plugin can't publish a zip: build-yourself
Some ports compile the user's own firmware into the plugin (for example a DSP statically recompiled from an Elektron OS
file, with ROM samples), so the built `.so` and installer zip are firmware-derived and must never be published or shared.
Those are listed as **build-yourself**: no release, no download, no checksum. Your repo needs:
- an open-source SPDX license (not `source_available`) and a root `LICENSE` file;
- a one-command script that builds a personal installer from the user's own files, and a `vX.Y.Z` git tag that contains it;
- **no GitHub release with a `*-mpc-armv7.zip` asset**, ever (the nightly build reports it as a licence risk).

Add `catalog/plugins/<id>.json` with `"distribution": "build-yourself"` and the three extra fields:
```json
{ "id": "my-firmware-port", "name": "My Firmware Port", "author": "You", "repo": "you/my-firmware-port",
  "kind": "instrument", "license": "AGPL-3.0-only", "summary": "One line.",
  "distribution": "build-yourself",
  "requires_user_files": [ { "name": "Device OS 1.0.syx", "description": "Your own copy of the OS file." } ],
  "build": { "command": "release/build.sh <Device OS 1.0.syx> [-d <device-ip>]", "script": "release/build.sh",
             "docs_url": "https://github.com/you/my-firmware-port/blob/{tag}/README.md#building", "needs": ["Docker"] },
  "components": [ { "id": "my-firmware-port", "name": "My Firmware Port", "kind": "instrument", "uid": "MyFw" } ] }
```
`components` is optional; use it when one build installs several plugins. The site shows a "Build it yourself" badge,
your `requires_user_files`, the exact `build.command`, the tested-on line and a fixed warning that the result contains
firmware-derived data and must not be shared. `{tag}` in `docs_url` becomes the shown version's tag. Field rules:
`docs/CATALOG_SPEC.md`. `tested.json` works the same as for release plugins.

## Report what you tested on
Optional `tested.json` at the root of your repo's default branch; the nightly build shows it as "Tested on" for the
matching release:
```json
[ { "id": "my-synth", "version": "1.2.0", "device": "MPC Live II", "firmware": "3.6.0", "date": "2026-09-29" },
  { "id": "my-synth", "version": "1.2.0", "device": "MPC Live III (Gen2)", "firmware": "5.0.18", "date": "2026-10-11" } ]
```
`id` must match the plugin's registry ID. It is required when several registry entries share a repo, so plugins with the
same version do not inherit each other's tests. Older records without `id` still work for a repo with one registry entry;
an explicit wrong, empty or null `id` is ignored. This applies to release and build-yourself entries.
A test of your Gen2 (aarch64) build needs "Gen2" in `device`, as in the second line; any other device counts as Gen1.

## Trust tiers
Every plugin has one tier, worked out by the nightly build (nobody sets it by hand). Only Verified and Experimental get a badge on
the card: a plugin with no badge is simply in the catalog (the Listed tier), and the Tier filter calls it "Not yet verified".
- **Verified**: the newest stable release has a `tested.json` entry (above). Say on what, and tell the truth: an entry is a claim
  a maintainer may ask you to back up. Each generation gets its own badge: **Verified Gen1** for a test on a Gen1 device,
  **Verified Gen2** for a test on a Gen2 device (only when that release has a Gen2 build). The Tier filter can pick either.
- **Listed** (no badge): the release passed the catalog checks, but no hardware test is recorded for the newest release. This is where a
  plugin stays until you add a `tested.json` entry, and where it returns when you release a new version without testing it.
- **Experimental**: no stable release yet (a beta alone counts), or a maintainer capped the entry with `"tier": "experimental"`
  (for example a bulk port nobody has run). Hidden from the default catalog view, shown by the Tier filter.

The default sort ("Recommended") lists featured plugins, then Verified, then Listed. Plugins are ordered by evidence points: a Verified plugin with every build tested earns 3 (a Gen1-only plugin tested on Gen1 counts as fully tested, as does a dual Gen1 and Gen2 plugin tested on both), a dual build tested on one generation 1.5, and a Listed plugin 0. Where the catalog shows community reports, each person who reported the newest release working adds 1 (an older release 0.25, a like 0.2), so a handful of independent confirmations can outrank one recorded test. Experimental plugins are always last. Ties go to the newest hardware-test date, then downloads, then name. `"featured": true` in the
registry entry is a maintainer's pick and is ignored for Experimental plugins. A listing can be capped, never raised, by the
registry: `"tier"` accepts only `"experimental"`.

## Improve your listing
Each card has a collapsed "To improve this listing" list of what your plugin does not meet yet. It is advice, never a block: nothing
is hidden or demoted because of it. The items:
- publish a **stable** release (a beta alone makes the plugin Experimental)
- add a **screenshot** (the `screenshot` link in your registry entry)
- ship a native **skin** (instruments and effects)
- run the **CPU bench** (`docs/BENCH.md`; `release.py` records the figure), and bring the CPU down if the verdict is FAIL
- add a **`tested.json`** entry for your newest release (this is what makes a plugin Verified), and one on a Gen2 device if the release has
  a Gen2 build

## Feed
The site publishes `feed.xml` (Atom, newest 50 non-yanked releases). Members of a collection released on the same day are one entry.

## Reusing the catalog: terms
The OpenMPC catalog is maintained by volunteers. Every entry is reviewed by hand against `docs/CATALOG_REVIEW.md`, and every release is
validated: open-source licence, checksums, a canonical installer, no other company's branding, a yank or delist when something is wrong.
That review is what the catalog is worth, and the data is published so people can use it. Using it carries these conditions.

**You may** read `catalog.json`, `catalog.tsv` and `feed.xml` (and the `catalog/plugins/*.json` registry) to build a plugin manager, a
mirror, a community list or any other tool, including one that competes with ours.

**Licence:** the compilation is CC BY-SA 4.0 (`catalog/LICENSE-DATA.md`); `catalog.json` carries the
credit wording in its `attribution` field. Condition 1 below is the licence's attribution term, and the licence's ShareAlike term
means a derived catalog you publish must use CC BY-SA 4.0 or a compatible licence too; 2 to 4 are terms of publication.

**You must:**
1. **Credit OpenMPC visibly, with a link.** Put "Plugin list from OpenMPC, https://open-mpc.github.io" (or equivalent wording naming
   OpenMPC and linking it) in your README and on any site or in any app screen that shows the list. A code comment does not count: users
   have to be able to see where the vetted list comes from. This applies whether you copy the file, mirror it, or use it to decide
   which repos to list (for example by taking every `repo` from the registry).
2. **Honour our decisions.** A plugin that has left the catalog, a yanked version and an `experimental` tier must not appear in your
   copy as a normal, recommended listing. Read the data fresh on every build; do not keep repos from an old read.
3. **Not present our review as yours.** If you rely on it, say so. If you add your own checks, describe them as yours.
4. **Not copy listing content.** Summaries, screenshots and skins belong to their authors, and a screenshot or summary may have been
   edited by our maintainers. Link to the plugin's page or repo instead.

**Not covered here:** the code in this repository is MIT (`LICENSE`), which requires its copyright notice in copies of the code. The
conditions above are the terms on which OpenMPC publishes the catalog data and its review. If you can't meet them, don't use the data.

Maintainers who find a project that doesn't meet them contact its owner first, point at this section, and ask for the credit or the
fix. Questions: open an issue on this repo.

## Yank a release
Add `"<id>@<version>"` (or `"<id>@*"` for all versions) to `yanked.json`. It stays in the catalog marked yanked and is
never offered as the latest.

## Build locally
`python3 tools/catalog_build.py --check-registry` validates entries and `catalog/collections/` (and fails on more than 5 entries
from one repo by one author without a collection, and on any `*.json` directly in `catalog/` other than
`added.json`, `apps.json`, `patches.json` and `yanked.json`: an entry put one folder too high); without the flag it fetches releases (set
`GITHUB_TOKEN` to avoid API limits) and writes `catalog/dist/catalog.json` and `problems.json`.
In `problems.json`, `superseded: true` marks a failing release that a newer, unyanked release of the same plugin
replaces; `transient: true` marks a read that failed with a server error or timeout after retries (no issue opens for it;
`--previous <published catalog.json path or URL>` lets a `tested.json` that failed that way keep its published results).
`python3 tools/catalog_issues.py --dry-run` shows the issues the nightly would open and close.
`python3 tools/catalog_site.py` then writes the site to `catalog/dist/site/` (open `index.html`).

## Guide pages
The site's Install, Build and Workflow pages are the Markdown files in `catalog/pages/`. Edit one and
the next site build publishes it. A page starts with front matter (`title`, `nav` for the menu label, `order`,
`summary`); a new file is added to the menu automatically. The Markdown subset is described in `tools/catalog_md.py`.
