# Plugin catalog: design and roadmap

Goal: one public, browsable list of open-source MPC/Force VST plugins with their current version, download link,
checksum and device-verification status, that stays correct without anyone editing it by hand.

## Principles (what keeps it low maintenance)
1. **No server, no database, no accounts.** A static site on GitHub Pages, built from one generated `catalog.json`.
   Addresses (2026-11-01): the Plugin Manager reads `https://open-mpc.github.io/catalog.json` (the OpenMPC org's Pages repo
   `open-mpc/open-mpc.github.io`) and falls back to `https://sd88me.github.io/mpc-vst-plugins/catalog.json`. Older managers
   only know the second, so both must serve the same file. The `mirror-org` job in `.github/workflows/catalog.yml` copies each
   build's whole site there (since 2026-11-01 `https://open-mpc.github.io/` is the address users go to) (needs the `OPENMPC_PAGES_TOKEN` secret; skipped without it).
2. **Authors register once, never per release.** A plugin's catalog entry is a tiny file pointing at its GitHub repo.
   Versions, URLs and checksums are *discovered* from the repo's Releases by a scheduled job.
3. **The zip is the source of truth, not the registry.** Every release zip carries a machine-readable manifest
   written by `tools/release.py`. The catalog reads and validates it; nobody types a version number.
4. **Automatic on updates, human only on first entry.** A new plugin needs one reviewed PR. Later releases are
   picked up and validated by CI; a failed validation hides that version and opens or updates one issue per plugin on this catalog repo (not
   when a newer release of that plugin passes; see `tools/catalog_issues.py`).
5. **Installers execute as root on someone's device.** So: open source only, checksums shown, canonical
   `install.sh` checked, previous versions kept, a maintainer can yank a version.
6. **No other company's branding.** Listed skins, screenshots and plugin names carry no manufacturer names or logos
   (rule added 2026-10-12 after LXRXXL, #290, was delisted for it). See `catalog/README.md` "Skins and branding".
7. **The catalog never hosts or links a build that contains someone else's firmware.** A port whose DSP is compiled
   from the user's own firmware cannot publish a zip, so it lists as **build-yourself** (below): open source, no
   download, no checksum, a build command and the user's own files it needs. This is a separate distribution type;
   the checks for normal `release` entries are unchanged. Build-yourself is only for ports of **discontinued**
   products (2026-10-29). A port of firmware from a product still on sale is not listed in either form without the
   manufacturer's written permission; the author can write an independent engine instead (see #612).

## Keeping the old address alive after a move (tools/catalog_mirror.py, 2026-10-20, offline tests only)
After the repo changes owner the old Pages address stops answering, but installed copies of the desktop app and `mpc-store.sh` still
read it. `tools/catalog_mirror.py` turns the built site into a copy for that address: the data files (`catalog.json`, `catalog.tsv`,
`patches.json`, `apps.json`, `feed.xml`, `mpc-store.sh`, `sync.sh`, `plugin_list.awk`) verbatim, every HTML page as a redirect to the
same page at the new address. The `mirror` job of `catalog.yml` commits it to the repo named in the variable `CATALOG_MIRROR_REPO`
(for example `sd88me/sd88me.github.io`, whose Pages serves `<folder>/` at `sd88me.github.io/<folder>/`; checked with a scratch folder on
2026-10-20). It does nothing while that variable is empty. Setup: a deploy key with write access on the hosting repo, its private
half in the secret `MIRROR_DEPLOY_KEY`; optional variable `CATALOG_MIRROR_DIR` (default: this repo's name).

## Architecture
```
plugin repo (author)            catalog repo (community)              consumers
-----------------------         ---------------------------           ---------------------
vst.json + build.sh             plugins/<id>.json  (registry, PR)     website (Pages)
vst-release.yml  --release-->   nightly + on-dispatch workflow:       device script / desktop app
  zip + mpc-plugin.json           fetch releases -> download zip ->     read catalog.json
  (draft, tested, published)      validate -> catalog.json + site
```

### Registry entry (`plugins/<id>.json`, hand-written once)
`id`, `name`, `author`, `repo` (owner/name), `kind` (instrument | effect), `license` (an SPDX ID, or IDs joined by `AND`/`OR` when the zip
bundles a program under another licence, e.g. `MIT AND Apache-2.0`: open when every ID is), `summary`, `screenshot`
(optional `https://` URL; the site ignores anything else), `asset_pattern` (default `*-mpc-armv7.zip`), `homepage` (optional), `tip` (optional, an https link to the developer's tip jar: ko-fi.com, buymeacoffee.com, github.com/sponsors, patreon.com, liberapay.com, paypal.me or opencollective.com; the card popup shows a "Tip" button next to Video), `youtube` (optional, a `youtube.com` or `youtu.be` https link to a video or playlist about the plugin: the
catalog page's plugin popup shows a Video button next to Copy link; anything else fails the registry check),
`tier` (optional, only `"experimental"`) and `featured` (optional bool); see Trust tiers below. `flags_reviewed` (optional list of
risky-call categories a maintainer has looked at, e.g. `["network"]` for a remote-control plugin; see Validation), `collection` (optional, see
Collections below), `devices` (optional: the only devices it is for, today just `"mpc-sample"`; see "Device-limited entries" below),
`min_os` (optional, only `"3.10.1"`, or `"1.3"` / `"1.4"` on an entry limited to the MPC Sample alone, see below: the author supports only MPC OS 3.10.1 and later. The Plugin Manager does not offer it on 3.9.1 and
earlier, the site shows "MPC OS 3.10.1 and later", and `catalog.json` / `catalog.tsv` (25th column, `-` when unset) carry it. Older Plugin
Managers and installers don't know the field and still offer it there, where it installs the 3.9.1 way: an opt-out from support, not a
block. Added 2026-11-13). **On a Sample-only entry** (`"devices": ["mpc-sample"]`) `min_os` is the oldest MPC Sample *firmware* instead
(`"1.3"` or `"1.4"`: the Sample numbers its firmware itself, "MPC Sample 1.3.0", not MPC OS 3.x). The site shows
"Firmware: MPC Sample 1.4 and later" in the popup; `catalog.json` and the TSV carry it in the same field. It is an opt-out from support, as
above, not a block, and is declared by the author, so it is not evidence the plugin works there (that is `tested.json`). Added 2026-12-03,
offline: unit tests; no client reads it yet. Nothing versioned.
`catalog/added.json` (`{"<id>": "YYYY-MM-DD"}`) records when each entry joined the catalog, for the site's "Newest in catalog" sort and
its "New in the catalog" row. Backfilled 2026-10-24 from the first commit that added each registry file. The maintainer step of adding a
line on merge was missed for 315 of 466 entries by 2026-12-07 (they showed their oldest release date instead), so they were backfilled
the same way, and since then no step is needed (offline: `AddedDateTest`): the nightly build (`added_with_previous`) gives an entry
without a line the date the published catalog (`--previous`) gave it, and an entry the published catalog does not list yet today's
date. A line in `added.json` still wins, for a correction. Without a readable `--previous` the build falls back to the oldest release.

Length limits (checked by `tools/catalog_build.py`): `summary` at most 350 characters and `tags` 2 to 8 (since 2026-12-07; see "Tag
vocabulary"), so cards and the page stay readable. Put the full feature list in the repo README. Maintainers may edit a summary or tags for length and consistency, but do not
change claims about testing or safety without the author.

### Collections (2026-11-02; live 2026-11-02 (catalog build #770, checked on the published catalog.json, feed.xml and page))
One repo can publish many entries (22 from `mmiroshnikov/mpc-airwindows`, 20 more in PR #685 from `Bombest-Audio/op1-fx`), which floods
the grid. A **collection** shows them as one card. `catalog/collections/<id>.json` holds `id`, `title`, `author`, `repo`, `summary` and an
optional `https://` `screenshot`; each member entry adds `"collection": "<id>"`. Members are otherwise unchanged: own release, versions,
checks, `tested.json` tier, uid and download; `catalog.tsv`, the installer and `catalog_check.py` do not know about collections.
- **Rules** (`catalog_build.py`, `load_collections`): the collection file must exist, every member's `repo` must equal the collection's, a
  collection needs at least 2 members, and its `summary` has the plugin limit (350 characters).
- **Suites across repos (2026-11-14, offline; `test_a_suite_spans_one_authors_repos`):** an optional `repos` list lets one author's
  plugins kept one per repo form a collection. A member's `repo` may be the collection's `repo` or one listed in `repos`; a member from
  `repos` must have the collection's `author`, so the list cannot pull in someone else's plugin. `catalog.json` carries `repos` on the
  collection. Nothing changes for installers, `catalog.tsv` or the per-repo N-entry rule.
- **N-entry rule (N = 5, `MAX_UNCOLLECTED`):** more than 5 entries sharing a `repo` **and `author`** without a `collection` fails
  `--check-registry`, and so CI. Counted per author so that a repo hosting a few ports credited to different authors is left alone:
  `sd88me/mpc-vst-TR-MPC` lists 4 drum machines by athousanddetails beside 2 plugins by sd88me, which are not one set and stay separate
  cards. When the rule was added (2026-11-02) two repos were over it and got collections: `mpc-airwindows` (22 entries) and
  `airwindows-collection` (`sd88me/mpc-vst-airwindows`, 11).
- **Catalog v2 site (2026-12-19, offline: `tools/test_catalog_browse.py`, and a headless-browser run of the redirect on a site built from the live catalog):**
  the redesign prototype (`tools/catalog_proto/`: shelves, style tiles, one filter bar, evidence strip on every card, developer and collection
  pages; the decisions are in the overhaul plan) is built by the nightly run at `/v2/`, beside the current site. `tools/catalog_browse.py` reads
  `catalog.json` and `catalog-closed.json`, downloads each plugin's screenshot into `catalog/dist/shots` (kept between runs; one that fails only
  warns), reads the community counts from `GET /api/counts` (likes, Works for me, recent reports and likes; skipped when unreachable), and writes
  `v2/browse.json` (the compact browse index every client can read: shelf, style, entries, collections, tags), `v2/sheets/s<N>.jpg` (screenshots
  packed 100 to a sheet, needs Pillow) and the page. `?v2=1` on the current site's address redirects there (`index.template.html`). The workflow
  step is `continue-on-error`, so the current site goes out whatever happens to it. About 4.5 MB and 20 s for 597 entries. Not yet the main site:
  that follows once it has been used for a while.
  Main site (2026-12-20, offline: `tools/test_catalog_browse.py` and a headless-Chromium run on a site built from the live catalog; not yet live): the workflow runs `catalog_browse.py --main --out catalog/dist/site` after `catalog_site.py`, as a required step (a failure stops the deploy, so a site never goes out without a root page). It moves the current layout's `index.html` to `classic.html` (same folder, so its relative links still resolve) and writes the v2 app at the root with `browse.json`, `sheets/` and `guides/`; `/v2/` becomes a redirect to the root (the hash is kept). The new layout's top strip links to `classic.html`; `?classic=1` on the root opens it; `?v2=1` (on `classic.html`) opens the root; `classic.html` shows a "Try the new layout" strip. Share pages (`p/<id>.html`), `#p=` / `#c=` links, feeds (`feed/…`, linked without `../`), `catalog.tsv`, the installer files and the standalone guide pages are unchanged. `make_main` fails the build if the `?v2=1` line in `index.template.html` is renamed (`CLASSIC_REDIRECT`).
  Device mode (2026-12-20, offline: `tools/test_catalog_browse.py` and `tools/catalog_proto/device_browser_test.py` in headless Chromium against a fake Manager; no device run): `--main` also writes `device/` (`page.html`, `app.js`, `app.css`, `device.js`, `device.css`, `device.json`). It is what the Plugin Manager's web page on an MPC loads from the site: the Manager's shell (`/next`) reads `device/device.json`, and when its `api` equals the Manager's `device_api` it writes `device/page.html` over itself; otherwise, or with no internet, it shows its built-in page (`/classic`). `app.js` is the same file the site runs; `device.js` (loaded first, sets `window.PMD`) adds the MPC's installed and update marks, locks the devices to the MPC's CPU and hides sign-in, bookmarks and follows (they work only on the site's own address). Phase 2 (2026-12-20, offline, fake Manager): Install, Update, Remove and Cancel on the plugin page, the closed-source warning, and a bar that applies the queue and shows the step; Phase 3 (2026-12-20, offline, fake Manager): the pages of this MPC (`#mpc-installed`, `-updates` with Update all, `-locations`, `-patches`, `-settings`: drive, Enhancements, thumbnails, Sync) in a "This MPC" group at the top of the sidebar, the plugin's own files (ROMs) panel on a plugin page (the rules from its `mpc-plugin.json`, checked in the browser before anything is copied), and a Works for me link to the site, prefilled, in place of the sign-in button. Day and Night, the catalog mirror, channel and background server stay on the MPC's own SETTINGS. The sidebar is two groups, Manage (this MPC, Updates first, with a count) and Discover (the shelves); Overview starts with a line saying how many updates wait, and Installed has kind filters (`#mpc-installed:effect`). Design: plugin-manager `DESIGN.md`, "The web page as the catalog site's device mode". Bump `DEVICE_API` only with an incompatible change to the Manager's `/api/state` or POST verbs.
  Support in v2 (2026-12-19, offline, headless Chromium at 1280 and 390 px, Day and Night): `browse.json` also carries `support` (the funding goal
  from `catalog/pages/support.json`, with the yearly goal) and `pages` (the guides that have a menu entry) and each entry's `tip` (only the tip
  jars the current site accepts, `TIP_RE`). The foot of the sidebar has a Support pill in two lines, like the chip beside Support on the current site's menu and
  staying in view while the menu scrolls: "Support Open MPC", then the pill ("Month N%", or "✓ Month · Year N%" once the month is met) and what is
  left ("AU$380 to go", of the month, or of the year once the month is met); it opens the Support page; the sidebar also has a
  Guides group linking the existing guide pages (`../<slug>.html`), and each plugin's and developer's page a Tip button. The guide pages (`catalog/pages/*.md`) are rendered by the same build into `v2/guides/<slug>.html` and shown inside the v2 layout (`#guide-<slug>`, a section as
  `#guide-<slug>:<section>`), so they take its theme, Day/Night switch, sidebar and top bar; their links to each other and to their own sections are
  rewritten to those hashes (`guide_links`), `guides/guide.js` is the drive writer and the Install page's step-by-step guide (loaded when a page has one) and the
  page images are copied to `v2/img/`. The Support pill opens the Support guide. Device patches are in the Addins shelf (below).
  A plugin's page keeps the current site's download choice: one button for a single zip, otherwise a Download menu (MPC OS 3.10.1 or later, then the
  Gen1 and Gen2 builds for older MPC OS), from `dl_opts` in `browse.json` (`download_options` in `tools/catalog_proto/build.py`, the same rules as
  `dlButtons` on the current site). Companion apps (the Desktop apps tab renamed in #1847; `catalog/apps.json`, or the resolved copy beside the built catalog) are in `browse.json` as
  `apps` and `platformNames`: a Companion Apps entry under Browse, a strip on the overview and a page with a platform filter (only platforms that have an
  app are offered), each app with its screenshot, version, tested device, needs and download buttons. Screenshots are kept between builds (`catalog/dist/shots`, cached by `catalog.yml`), downloaded four at a time and retried on a server error (#2163, 2026-12-28, offline). The Plugin Manager's tiles cover the apps too (2026-12-27, offline): `tools/catalog_browse.py` fetches the `screenshot` of each `device_apps.json` and `controllers.json` entry that has one. No controller script has one yet. Apps, companion apps and controller scripts show downloads, likes and Works for me too (2026-12-27, offline: headless Chromium, mocked service): `tools/app_counts.py` adds up GitHub's download counts over all releases into `catalog/dist/app_counts.json`, `catalog_site.py` writes them as `downloads` into the published `device_apps.json` and `controllers.json` (the Plugin Manager reads those), and each card has the like and Works for me buttons (`docs/COMMUNITY_SIGNALS.md`). The Apps shelf is the alternative OS list (`catalog/device_apps.json`, `systems` in `browse.json`): cards with the reviewed flags, what the app
  writes, how to undo it, the stock firmware, the latest test and the checksum, filtered by My Devices (`mpc` for Gen1 and Gen2, `mpc-sample` for the MPC Sample), as on
  the current site's Alternative OS section. The Addins shelf lists anything that extends MPC OS, in three types shown as tiles at the top that filter one grid below them (`#atype-preload`, `#atype-script`, `#atype-patch`; 2026-12-28, offline: headless Chromium): Preload (`catalog/plugins` entries with kind `addin`, the preloaded libraries that run as root), Script (kind `"script"` entries in `catalog/controllers.json`, Lua only and sandboxed, installed by the Plugin Manager into `Devices/`, and `catalog/devices/` entries with `"controller": false`, which have a helper) and Device patch (`catalog/patches.json`, `patches` in `browse.json`, run by hand). The data stays where it is; the site works out the type from where the entry lives, and each card says how it runs: "Preloaded library, runs as root" for preload addins, "MPC script, Lua only, sandboxed" for scripts, and the helper wording for one that runs a program or loads a native library. The Controllers shelf shows controller mappings (kind `controller` and the ones with a helper) and, since 2026-12-30 (offline: headless Chromium), preload addins tagged `controller`, which stay under Addins too. The shelf shows every type in one grid: preload addins and scripts together by name, then the device patches under their own "not for most people" warning. Tapping a type tile shows only that type, tapping it again shows all; `#patches` (and the current site's `#tab=patches`) opens it filtered to Device patch. The header search lists matching MPC scripts above the plugins (2026-12-29, offline: headless Chromium); controller mappings and device patches are not searched. Every type uses the plugin card (2026-12-29, offline: headless Chromium): picture (or the type's drawing), name, developer, how it runs, a line of evidence, the link and bookmark buttons and the Source code link. The rest is on the entry's own page, `#script-<id>` or `#patch-<id>`: summary, downloads, requirements, install and uninstall, and for a patch the warning, what it changes, the backup, MPC restart, undo, the untested flag and the script with its sha256. Their share pages are `p/<id>.html` and `p/patch-<id>.html` (`item_share_pages` in `tools/catalog_browse.py`), and `#p=<id>` opens them. Each patch's guide is the patch's README, rendered to `v2/guides/patch-<id>.html` (`#guide-patch-<id>`, breadcrumb Overview / Addins / Device Patches). The Addins count is the three types together (preload addins, scripts and device patches), and the Controllers count leaves out kind `script`. The sidebar lists All Plugins (with its total) directly under Overview. The sidebar stays pinned while the page scrolls (the page is at least the window's height, not exactly it, so the sticky sidebar has the whole page to stay in; before 2026-12-20 it scrolled away with long pages). Links made for the current site open the same thing in v2 (`legacyHash` in `app.js`, 2026-12-19, offline, headless Chromium): `#p=<id>` (share pages and the Plugin Manager), `#c=<id>`, `#tab=instrument|effect|midi|addin|devapps|apps|patches`, `#q=<text>` and `#plat=sample` are rewritten to v2's hashes, so shared links keep working after a cut-over; an unknown id is left alone and shows Not Found. Community account (2026-12-20, offline: headless Chromium against a mocked service, `tools/catalog_proto/account_browser_test.py`; not tried with a real provider): the top bar's Sign in opens Discord, Google and GitHub (a navigation to the service, as on the current site, returning to `/v2/`); `#ott=` is verified and the token kept under the current site's key (`openmpc-signals-token`, same origin, so a sign-in on either shows on both). Signed in, the name opens Sign out and Delete my account. Likes go to the service (`/api/like`; a signed-out like asks for sign-in; the figure never goes below 0) and a plugin page has a Works for me button (`/api/working`: version, device, MPC OS; remembered; "Reported ✓" afterwards). The Plugin Manager's prefill (`#p=<id>&report=<version>&rdev=<device>`) opens that dialog filled in, surviving the sign-in round trip (30 minutes, as on the current site); nothing is sent by itself. Following: a Follow button on a plugin page and a Follow all on a collection page (`/api/follow`, one request per plugin, signed in; signed out they ask for sign-in) put new releases in one personal feed; the Following page (sidebar, and "Following and my feed" in the account menu) shows the secret feed address with Copy and Regenerate (`/api/feed/rotate`; the old address stops working), and the followed plugins with Unfollow. Without an account, a plugin's and a collection's own public feeds (`feed/<id>.xml`, `feed/c/<id>.xml` on the main site) are linked from their pages. Following a developer is unchanged: it stays in this browser and is listed under "Developers you follow". The plugin page has a Community section (`/api/plugin?id=`, anonymous: people reported working and on the newest version, likes, the devices and MPC OS they reported, the latest reports, your own with Withdraw) and a Versions and issues table: each version row shows its downloads, its working count and the plugin repo's issues (read from the GitHub API in the browser without a token, on demand, cached ten minutes in the session; an issue goes under the newest version its title or body names, else the release current on the day it was opened, marked "placed by date"; pull requests are left out), expanding under the row, with Report an issue, All issues and Discussions links. If the service or GitHub is down the section says so and the page works. This is the current site's popup content, ported (2026-12-20, offline: headless Chromium against mocked service and GitHub). The remaining pages the current site generates (share pages `p/<id>.html`, collection pages) stay as they are: they are link targets for sharing, not browsing.
  Source link (2026-12-29, offline: headless Chromium): every card in every section has a labelled **Source code** link at its foot (in the list view, under the name), collections included (`repo` in `browse.json`'s collections), and a plugin, script or patch page has a Source code button beside Bookmark. A closed-source plugin's card says Releases instead. Other Sources cards have none: they only link to the developer's site.
  Browse menu (2026-12-25, offline: `tools/test_catalog_browse.py` and headless Chromium on a site built from the live catalog; not yet live): Apps sits directly under Addins (in the sidebar and the overview's shelf tiles), and Browse ends with Other Sources. Other Sources (`#other`; the current site's `#tab=other`) shows the listings from `listings.json` beside the built catalog (`listings` in `browse.json`): the same notice as the current site, search, kind, price and sort, filtered by My Devices; cards only link to the developer's site. It is left off the Plugin Manager's page on an MPC, which never offers these.
- **First live build (2026-11-02, run #770):** 182 plugins on 148 cards, both collections listed (Airwindows Singles: 22 effects, Verified;
  Airwindows Collection: 11 effects, Listed), the TR-MPC entries as separate cards, `catalog.tsv` unchanged, the Airwindows Collection 0.1.0
  release as one feed entry ("11 plugins updated"), `p/c/<id>.html` share pages and the "Part of" breadcrumb present. Checked on the copy the
  build pushes to `open-mpc/open-mpc.github.io`, loaded in headless Chromium.
- **`catalog.json`:** `collections[]` with members, kind counts, best member tier, total downloads (`docs/CATALOG_SPEC.md`).
- **Site:** one card per collection (its screenshot, else a collage of up to four member screenshots; title, author, Collection badge,
  "13 instruments · 7 effects", best tier, the first member chips and +N, View all and Source). It shows under each tab its members cover,
  with counts and chips for that kind, and sorts by its best member tier and its most downloaded member's downloads. (2026-11-05, offline: grid cards fold their Details by default and show downloads in a bar under the title; a collection's community figures and downloads are its best member's, not a sum, 2026-11-06: a sum let a 100-plugin collection outrank any single plugin; `catalog.json` still carries the total.) Search and filters match the members and list the ones that
  match; a search for the collection's title lists all of them. `#c=<id>`, shared as `p/c/<id>.html`, opens the collection view:
  members by kind, each with its install checkbox and a Pick all per group, feeding the same install list. A member's popup and its
  `p/<id>.html` say "Part of <title>". Entries without a collection look as before.
- **Feed:** members of a collection released on the same day and channel are one `feed.xml` entry ("<title>: N plugins updated").
- **Per-plugin feeds (2026-11-05, offline):** `feed/<id>.xml` is an Atom feed of one plugin's releases (not yanked, newest first, at most 30, a beta
  marked, the release notes as the summary), with the same entry ids as `feed.xml`. A plugin's popup has a "Follow updates" button linking to it,
  and its share page advertises it with a `<link rel="alternate">`. A reader gets a new entry for every release or revision. A collection has its own feed,
  `feed/c/<id>.xml` (same-day member releases are one entry, as in `feed.xml`), linked from the collection popup's "Follow updates" button.

### Distribution types
`distribution` in the registry entry: `release` (default; everything above) or `build-yourself`. `build-yourself` is limited to
ports of discontinued products (rule 6 above); today's two entries, Monomodule and Machinemodule, are discontinued Elektron hardware.

A **build-yourself** plugin's build embeds firmware-derived code or data (for example the DSP statically recompiled from
the user's own Elektron OS file, plus ROM samples), so the built `.so` and its installer zip can never be published
without breaking the "no closed binaries or copyrighted ROMs" rule. The source is open (an SPDX open licence is
required; `source_available` is not accepted) and the repo ships a one-command build script that makes a personal
installer. What the catalog holds instead of a download:
- `requires_user_files`: the user's own files the build needs (`name`, `description`), non-empty.
- `build`: `command` (shown verbatim), `script` (its path in the repo), `docs_url` (`{tag}` becomes the shown version's
  git tag) and `needs` (tools, e.g. Docker).
- `components` (optional): the plugins one build installs (`id`, `name`, `kind`, `uid`), because one repo may install
  several (Monomodule One and FX). The kind filter matches any component.
- **Versions are git tags** `vX.Y.Z`, not release assets. The newest is `latest`. A tag counts only if the build script
  exists at that tag; an older tag without it is skipped quietly (tags are never moved) and only the newest tag missing
  it is reported. There is no zip, no sha256 and no `catalog_check.py`; `tested.json` is still read.
- **Guardrails** (`tools/catalog_build.py`): the repo must be readable; the licence must be open; `requires_user_files`
  must be non-empty; at least one valid tag must contain the script; and any GitHub release carrying a
  `*-mpc-armv7.zip` asset is reported loudly in `problems.json` (and so as a catalog issue), because publishing a built
  zip would break the licence position. The entry stays listed while that is fixed.
- **Site:** a "Build it yourself" badge, a box with the user's own files and the exact command, the tested-on line,
  and a fixed warning: the result contains firmware-derived data, build it yourself, install it on your own devices only,
  never share it. No download button, no checksum.

### Trust tiers (2026-10-10, offline: unit tests and a headless-browser check, not yet published)
Open registration plus bulk ports means the catalog needs a way to say how much to trust an entry, without gatekeeping who may
list. Each plugin gets a `tier` in `catalog.json`, computed by `catalog_build.py` (`tier_of`) from evidence, never typed:
`verified` (the newest stable, unyanked version has a `tested.json` entry), `listed` (valid release, no recorded test) or
`experimental` (no stable release, or the registry entry says `"tier": "experimental"`). The registry may only cap a tier
(`"tier"` accepts only `"experimental"`); `"featured": true` is a maintainer pick, ignored while experimental. The site hides
Experimental by default (the Tier filter and a "Show them" link reveal it), badges Verified and Experimental cards only (2026-10-11:
Listed is the unlabelled middle, still computed and filterable as "Not yet verified"), and the default sort,
"Recommended", is featured, then evidence points, with experimental always last (2026-11-05, offline; maintainer decision: people reporting a plugin works count
for more than the author's own record). A complete Verified plugin (every generation it ships verified: a Gen1-only build tested on Gen1, a
Gen2-only build tested on Gen2, or a dual build tested on both) is worth 3 points, a dual build verified on one generation 1.5, Listed 0.
With the community service reachable (public since 2026-11-06), each person who reported the newest release working adds 1, a person who only reported an older release
0.25, each like 0.2, and (trending, 2026-12-01, offline) each person who reported it working in the last 7 days 2.5 more, counting at most 6 people (and, since 2026-12-19, each like given in the last 7 days 1 more, at most 6) (weights raised the same day from 0.1, 1.5 and 4), so 4 people confirming a Listed plugin beat a Verified badge with no reports, and 2 do not. Without community counts the
order is the old one (complete Verified, partly verified, Listed). Ties go to the newest hardware-test date, downloads, and finally name. Verified is split by device generation (2026-10-12, offline: unit tests and a
headless-browser check): `verified_on` in `catalog.json` lists `gen1` and/or `gen2` (`verified_on` in `catalog_build.py`). A `tested.json`
entry whose `device` names Gen2 counts for `gen2`, and only when that version has an aarch64 build; any other entry counts for `gen1`.
The card shows one badge per generation ("Verified Gen1", "Verified Gen2"), the Tier filter has "Verified on Gen1" and
"Verified on Gen2", and the quality bar asks for a Gen2 test (`tested-gen2`) when a Gen2 build has none. The tier itself stays one
value (verified on either generation), so the sort is unchanged. Catalogs built before the field read a verified plugin as Gen1.
Since 2026-11-05 (offline: unit tests and the headless-browser check) the MPC Sample has its own: a `tested.json` entry whose `device`
names the MPC Sample counts for `sample` (on a version with an aarch64 build, which is what the Sample runs), not for `gen1` as before,
with a "Verified Sample" badge and a "Verified on MPC Sample" Tier filter option. Catalogs built before the field read as `listed`. Deliberately not done:
star ratings, comments, upvotes (few users, needs a backend and moderation; if wanted later, compatibility reports through
GitHub Discussions that feed `tested.json` fit the static model better, with any vote count only a tiebreaker inside a tier).

### Quality bar (2026-10-10, offline: unit tests and a headless-browser check)
`catalog_build.py` lists, per plugin, the bar items it does not meet yet (`bar_missing`, texts in `catalog.json` `bar`; `BAR` and
`bar_of`): no stable release, no screenshot, no skin, CPU verdict FAIL, no CPU bench figure, no `tested.json` entry for the newest
release. The card shows them in a collapsed "To improve this listing". Informational only: it changes no tier and hides nothing.
The build log prints how many plugins miss each item. Since 2026-11-09 (offline) two items come from the plugin's GitHub repo:
`issues-unanswered` (an open issue waiting more than 60 days with no reply) and `archived`; the same read gives the popup's
Maintenance row (`maintenance` in `catalog.json`). Plan and next steps: `docs/CATALOG_QUALITY.md` (step 5, unsupported plugins).
**Breakage dry run (2026-11-09, offline):** the build also writes `breakage.json`, the Verified plugins whose newest version would lose
Verified under step 5b (confirmed by the author's label, `catalog/confirmed.json`, or 3 people on one device and MPC OS with 30 days of
silence). It changes nothing yet.

### Zip manifest (`mpc-plugin.json`, generated by `release.py`)
`schema`, `id`, `uid` (VST uid), `name`, `version`, `so` file, `skin` dir, `kind`, `armv7`, `max_glibc`, `cpu`
(bench verdict), `requires` (firmware notes), `source_repo`, `license`, `param_compat` (the X in X.Y.Z:
bumping it breaks saved projects), `sha256` of every file. `INSTALL.md` stays for humans.

### Gen2 (aarch64)
A version may also have a `*-mpc-aarch64.zip` on the same release (arch `aarch64`, same id/uid/version). It is listed under the same
registry entry as `versions[].assets.aarch64` with `gen2: true`; `url`/`sha256` stay the armv7 asset. `catalog.tsv` carries the aarch64 zip in three trailing columns (size, sha256, url). A plugin with only a Gen2 build (`asset_pattern` for `*-mpc-aarch64.zip` alone) is `gen2_only: true`, with `-` in the armv7 columns. See [GEN2.md](GEN2.md).

### Releases with only an Akai SDK zip (2026-11-13, offline: unit tests)
A registry entry (no `asset_pattern`) whose release carries only `*-mpc-sdk.zip`, Akai's one-folder format, is converted by
`catalog_build.py` with `tools/sdk_release.py` into the per-build zips every client installs (MPC OS 3.9.1 registration included; the
SDK zip is still listed under `assets.sdk`). The converted zips are uploaded once by the catalog workflow to the `sdk-converted` release
of this repo (`<id>-<version>-<asset id>-mpc-<arch>.zip`) and reused from there by every later build, so the listed URLs and checksums
never change. A conversion that fails is reported like any bad release. A Gen2-only SDK release (no 32-bit binary) is refused: release it
with `vst-release.yml` `sdk_project` and `asset_pattern "*-mpc-aarch64.zip"`. Developers who run `vst-release.yml` with `sdk_project`
publish the per-build zips themselves and are not converted.

A release whose zip fails the check only because `plugin-meta.xml`'s `file=` is XML-escaped (`L&#x27;Cronx`: `release.py` before
#1816 wrote it so, and `install.sh` rolls such an install back) is repaired by `catalog_build.py` instead of being dropped:
`catalog_check.repair_escaped_meta()` copies the zip with that one attribute and its `SHA256SUMS` line fixed, the catalog workflow
uploads the copy once to the `repaired-zips` release of this repo (`repaired-<asset id>-<original name>`), and the version lists that URL
and the copy's checksum, with `repaired: {url, reason}` (the author's zip) and a warning. The same goes for the aarch64 sibling. A zip
with anything else wrong is reported as before. The author need not rebuild; a new upload of theirs is a new asset and is checked
again. The copy is not byte-identical to the author's release, which is why it carries the flag.

### Generated `catalog.json`
Per plugin (`distribution: release`): registry fields + `versions[]` (newest first, last N kept): `version`, `date`, `url`, `size`, `sha256`,
`channel` (stable, or beta for GitHub prereleases), `notes` (release body), `param_compat`, `yanked`,
`tested[]` (device, firmware, date; from an optional `tested.json` in the plugin repo or the release notes).
Versioned schema (`"schema": 1`) so the site and installers can evolve without breaking old clients.

### Validation (CI, per new version)
Zip layout matches the spec; manifest matches the registry (`id`, `uid`, repo); `.so` is ARM ELF with
GLIBC <= 2.36 for armv7 (above 2.32 it is listed as MPC OS 3.x only) and <= 2.39 for aarch64 (Gen2 runs MPC OS 3.x only); `install.sh`/`uninstall.sh`/`plugin_list.awk` are identical to this repo's canonical copies (or a
diff is flagged for manual review); checksums match; `uid` and `file=` name don't collide with any other catalog
entry; license file present. This reuses code already in `tools/release.py`.
Risky calls (2026-10-11, offline: `tools/test_catalog.py`): every ELF file in the zip has its imported functions read from
its dynamic symbol table (`RISKY_CALLS` in `tools/catalog_check.py`): network, running programs, loading code at runtime, changing the
system. A hit is a warning and a `flags` field on the version record, never a rejection: a person looks, or the author explains.
`dlopen` on its own is not flagged (toolchains import it); next to other calls it is.
It sees only what the file imports, so a determined author can hide a call; it catches the careless case, not a skilled one.
The nightly build re-checks every kept version and writes `flags.json` next to `problems.json`: the newest stable version of
each plugin, less the categories in its entry's `flags_reviewed`. `tools/catalog_issues.py` opens one issue per plugin and set of
categories ("Catalog: <id> flagged for review (network, runs programs)"). Closing it is the review: it is never reopened, a later
version with the same categories opens nothing, new categories open a new issue (2026-10-11, offline tests only; the first run
opened one issue per version, 70 in all, which this replaced).

### Device-limited entries (2026-11-05, offline: unit tests, Go tests, the site browser test)
The MPC Sample (AC50) runs MPC OS on aarch64, so it takes a release's Gen2 zip, but it is not a Gen2 MPC: an addin written for its
screen (the draw handler, the rack) loads and does nothing on a Live III. A registry entry can say so with `"devices": ["mpc-sample"]`
(`DEVICES` in `catalog_build.py`; unknown ids are refused). Then:
- `catalog.json` carries `devices`, and `catalog.tsv` a `devices` column (24th, comma list, `-` for every MPC).
- The site shows "MPC Sample only" in place of the Gen2 tag, and a Devices row in the popup. Its Download menu has one item, named for
  the device ("MPC Sample, MPC OS 3.10 or earlier"), with no Gen1 item (2026-11-06, offline: the site browser test).
  Every card with a build also shows three fixed pills under the version (Gen1, Gen2, OS 3.10.1+): dark when the newest release
  has that build, faded when not. The Download menu holds the files: MPC OS 3.10.1 or later (the `-mpc-sdk.zip`), then Gen1 and Gen2 for MPC OS 3.10 or earlier. The card's badge is the device
  label, so its `tags` should not repeat it (no `mpc-sample` tag).
- The catalog page has a device switch above the section tabs, "MPC / Force" | "MPC Sample", each with its catalog-wide count (2026-11-06,
  offline: the site browser tests). MPC / Force (the default) hides the entries limited to the Sample. MPC Sample lists only entries with
  evidence for it (maintainer decision 2026-11-06): made for the Sample (`devices`), Verified Sample (`tested.json`), or reported working on
  an MPC Sample through the community service (its `sample` count). A Gen2 build alone is not enough. While nothing qualifies, the view says
  how to add a report. The Gen1/Gen2 Device filter is hidden there; the choice is in the page address (`#plat=sample`) and survives Clear
  filters; the plugin tabs' counts and the "N of M" line follow the switch. "MPC Sample" is in the Works for me device list.
- **Sections and the device switch (2026-11-23, offline: the site browser tests and screenshots, not yet published).** The page's top row is
  now sections: Plugins, Addins, Apps, Device patches, Companion apps. Inside Plugins a second row picks the kind (All, Instruments, MIDI,
  Effects); All no longer includes addins, which are their own section on the same grid and filters. The device switch sits inside the
  open section (Plugins, Addins, Apps; not Device patches or Companion apps), labelled "Device", with that section's counts. A section
  with nothing in it for either device is hidden (Apps while `device_apps.json` is empty), so tabs do not come and go with the switch. The
  Apps tab keeps its name; its intro says "MPC Sample OS" under the Sample. The choice is remembered in the browser (`localStorage`
  key `openmpc.device`); a link's own `plat=` wins. Old links keep working: `#tab=` values are unchanged (`all`, `instrument`, `midi`,
  `effect`, `addin`, `patches`, `apps`, `devapps`).
  Later the same day (offline, same tests): the device switch sits at the right end of the section's first row (beside the kinds in
  Plugins); the filter row is Search (short), Tag, Sort by and a "More filters" button that opens Style, Developer, MPC OS, Device
  and Tier (it opens by itself when a link carries one of them, and shows how many are set). Inside a kind (and in Addins) the
  styles that kind has on the chosen device show as chips; styles with one entry fold behind "+N more". The Style dropdown stays
  in step with the chips. (Since 2026-12-07 the chips also show under All, and both rows fold to one line: "Finding things at 500 entries".)
  Tags are chips too (no Tag dropdown): the tags present in what the section, kind, device and style leave, used by two or more of
  them, ten at a time ("+N more"), counted without the tag filter itself so you can move from one tag to another; chosen tags show
  pressed, several must all match, "Clear tags" drops them (2026-11-23, offline: `filters_browser_test.py`).
- `mpc-store.sh` lists it as `[only for: mpc-sample]` and skips it (not an error) on other devices; the desktop app refuses it there
  (`CatPlugin.ForDevice`) and marks it. Both tell the Sample by its settings file (`MPC Sample.settings`); `MPC_STORE_DEVICE` overrides.
- The quality bar asks for a Sample test (`tested-sample`) instead of Gen1 and Gen2 ones.
- **Dependencies:** an entry may depend on a device-limited one only if it is limited to those devices too. `--check-registry` refuses
  the registry dependency otherwise, and the builder hides a version whose dependency (registry or zip) is only for devices it is not
  limited to, with the reason, so no installer can be asked to fetch a Sample-only addin for a Live III. The rack depends on the draw
  handler (`sample-draw-handler>=0.3.0`), both Sample-only. A plugin with a Sample page (`"sample_page"`) does not depend on the draw
  handler: the page is optional and the plugin works without it everywhere.

### Dependencies, requirements and addins that may break each other (2026-10-26, offline: unit tests, Go tests, the desktop addin UI test, the site browser test)
- **Dependencies and conflicts** (declared, CATALOG_SPEC.md "Dependencies"): a version can need other catalog plugins
  (`percolator>=2.0.0`, `machinemodule-gen2=same`) or conflict with some. The author declares them in the zip (`release.py --depends/--conflicts`),
  or a maintainer in the registry entry when the zips don't. The builder hides a version, per device generation, whose dependencies the catalog
  can't satisfy, and gives each dependency a version to install. Both installers add what is missing (or update what is too old) to the batch and
  say why, and refuse a conflict, a downgrade, a major update brought in for a dependency (`mpc-store.sh --major` allows it), or removing what
  an installed plugin needs, unless forced. The site's popup has a "Depends on" row
  linking to the other entry, and a "Conflicts" row. Registry entries carry five today: Incipience Out, Percolator Out, Machinemodule Tap (Gen2),
  TR-MPC Tap FX and Daemon Listen each need their host plugin (found by reading every catalog summary and README, 2026-10-26).
- **`requires`**, the author's one line from `release.py --requires`, was in every zip manifest but shown nowhere. It is now on each version
  record, a "Needs" row on the card, and printed by `mpc-store.sh` (`NEEDS:`) and the desktop app before installing. Some say another plugin must
  be in the same project; those are now also declared as dependencies (above), and `requires` stays for what isn't a catalog plugin.
- **Addins that may break each other**, computed, never declared: `catalog_check.py` records the functions each addin's library defines
  (`hooks`) and whether it looks like it passes a hooked call on (`chains`: it imports `dlsym` or `dlvsym`, and doesn't both import
  `dlopen` and name `libasound.so`). In `LD_PRELOAD` the first definition wins, so two addins that define the same function work together
  only if the first hands the call on, which is how the remote addin once hid hwremap's hooks (NOTES.md, 2026-10-12/13).
  `catalog_build.py` (`hook_overlaps_of`) lists a pair (`shares_hooks`, `overlaps.json`) only when they share a function **and** one of them
  doesn't chain. Such a pair is shown on both cards, warned about by both installers when the other is installed or chosen, and gets one
  catalog issue (closing it is the review). The import check is a heuristic: it can't see how each hook is written. A name overlap between
  two addins that both chain is not shown: usb-audio, skipback and force-link-audio all replace `snd_pcm_writei` and all chain, so on the
  published releases (2026-10-26) nothing is listed. A first version that warned on every overlap was dropped the same day as noise.
  Not caught: a conflict with something outside the catalog (a firmware or launcher addon), and an addin that replaces `dlsym` itself, which changes
  how every other addin finds the next function (commander, fixed 2026-10-13).

### Alternative OS entries (2026-11-22, offline: unit tests and a headless-browser check; no entries yet)
Issue #958 (RHYTHMER OS) asked to list a replacement OS for the MPC Sample, which fits none of plugins, device patches or companion apps.
The maintainers agreed to a separate tab with its own manifest. The same rules suit upcoming alternative OS for the standalone MPCs,
so it is one list, `catalog/device_apps.json` (named "alternative OS", not firmware: these run on the stock kernel and system and only take
the MPC app's place) (`device` `mpc-sample` or `mpc`; fields: CATALOG_SPEC.md "Alternative OS"), checked by
`tools/device_apps_check.py`, on one tab that follows the device switch (MPC Sample OS / Apps). The rules follow the requirements proposed in that issue, mapped onto what the catalog already checks:
a device report (as `tested.json`), pinned stock firmware (as `mpc_md5` in `patches.json`), a pinned zip and sha256, no root filesystem
writes and a stock Sample without the card, a way to skip it at boot, stock user data left alone (projects and samples always; settings
unless the entry lists each `MPC.settings` value it changes and a maintainer reviews the list, `mpc_settings_reviewed`, agreed in issue
#2046 on 2026-12-26 for an app that sets MPC's screen timeouts), full source and cleared content
(principle 6), bundled catalog plugins pinned by hash, and root / kernel modules / USB gadget / network services declared and reviewed by a
maintainer (`flags_reviewed`, as for plugins), all shown on the card. The catalog installs nothing from this tab; an entry of kind `tool` (a launcher app that replaces nothing, CATALOG_SPEC.md "Launcher apps") carries an `install` block and is installed by the Plugin Manager, after it checks the sha256 (2026-12-22). Open: whether entries need
an Experimental tier, and whether bundled plugin hashes should be checked against the plugins' releases at build time (today only the id is).

### Other sources: link-only listings (2026-11-23, offline: unit tests and headless-browser checks; no listings yet)
Closed-source and paid plugins, and launcher apps (`kind: "app"`, 2026-12-30, offline: unit tests and headless Chromium), can be listed as links to the developer's own site, never installed (policy: `POLICY.md`, "Other sources";
fields: `CATALOG_SPEC.md`). They are kept apart from the registry on purpose: their own directory (`catalog/listings/`) and their own
output (`listings.json`), so no installer or Plugin Manager can be offered one, even through a bug in a client or the build
(`catalog.json` is byte-identical with or without listings, tested). On the site, Other sources is a section at the right of the section
row, shown only when built with `--other-sources` and a listing exists; cards have a grey "Visit developer's site" button (red stays for
what the catalog installs). While Plugins is searched or filtered, a line says how many listings match the same search, style or tags.
The section has the same controls as Plugins (2026-12-02, offline: headless-browser test): search, kind, price, Sort by (as listed, name, developer, price with free first, kind, source) with a reverse button, Style, Tag, Developer and Source filters, and Clear filters. Listings carry no downloads or dates, so those sorts do not exist here; the choices are not in the URL hash.
Not built yet: a nightly check of `shop_url` links, a "not working on MPC OS x.y" marker for the 30-day rule (until then a maintainer edits the summary or delists), and maintainers' device tests shown on the card.

### Free closed-source plugins: `catalog/closed/` (2026-12-12, offline: unit tests and headless-browser checks; 19 entries on 2026-12-16)
Free plugins whose source is private can be listed so that Plugin Manager installs them (policy: `POLICY.md`, "Free closed-source
plugins in Plugin Manager"; design: `CLOSED_SOURCE.md`). Unlike an Other sources listing, the catalog converts and installs them.

**To submit one:**
1. Put one Akai SDK zip (`*-mpc-sdk.zip`: one `<Maker> - VST - <Name>/` folder with `plugin.json` and the skin) on a release of a
   public GitHub repo. The repo may hold no source. The release carries no per-build zips (`*-mpc-armv7.zip`, `*-mpc-aarch64.zip`)
   and no `install.sh`, in it or inside the SDK zip: OpenMPC converts the zip with its own installer (`tools/sdk_release.py`).
   `plugin.json` needs a four-character or hex `uid`, and `file32` (32-bit: the Gen1 MPCs and the Force), `file64` (64-bit:
   Gen2) or both. Neither is required on its own; the plugin is offered only to the devices it has a build for.
2. Open a PR adding `catalog/closed/<id>.json`: the fields of a `catalog/plugins/` entry plus `"source": "closed"`,
   `"license": "LicenseRef-Freeware"` (or your own `LicenseRef-...`) and `"min_os": "3.10.1"`. `kind` is `instrument` or `effect`.
   Not allowed: `source_available`, `flags_reviewed`, `depends`, `conflicts`, `collection`, `devices`, build-yourself.
   **Several plugins from one release repo** (2026-12-16, offline: unit tests): give each entry an `asset_pattern` that matches only
   its own SDK zip, such as `"vintage-vocoder-fx-*-mpc-sdk.zip"` and `"vintage-vocoder-sender-*-mpc-sdk.zip"`. The pattern must end in
   `-mpc-sdk.zip`. The zips can sit on one release together or on releases of their own (tags like `fx-v1.0.0` and `sender-v1.0.0`);
   a release with no zip for a plugin is skipped for it. Every closed entry on a shared repo needs a pattern, a zip that two patterns
   match is refused for both, and a closed entry can't share a repo with a `catalog/plugins/` entry. A plugin with a repo of its
   own needs no pattern. Each plugin is its own card (closed entries can't form a collection).
3. Open the PR from the account that owns the release repo or can write to it (or confirm the entry in that repo), and have issues
   enabled there or a contact on your `homepage`. Support expectations: `POLICY.md`, the same section.
   **Track record** (2026-12-20): 2 or more of your plugins in `catalog/plugins/`, or a link in the PR to a plugin of yours released
   publicly 2 months or more ago, or a maintainer vouching for you. Without one, you can list one closed plugin first, and more once
   it has been listed 30 days with no unresolved problem (`POLICY.md`, the same section).
4. Submitting the entry gives OpenMPC permission to host the converted zips on this repo's `sdk-converted` release.
   A free Other sources listing of the same plugin is removed in the same PR.

The build writes these to `catalog-closed.json`, never to `catalog.json`. A plugin folder or `uid` that an open plugin already uses
hides the version (it would be installed over that plugin). Checksums, `tested.json`, `yanked.json` and the failing-release issue work
as for any entry. The binary's risky calls are recorded as each version's `flags` and shown on the card; no review issue is opened.
A new version needs a new release tag: a converted zip is made once per SDK zip and never replaced.

### Controller scripts with a program: `catalog/devices/` (2026-12-26, offline: unit tests)
A controller script that starts a program or loads a native library is an addin with a layout of its own, `"devices"`: one folder in MPC's `Devices` folder, no `LD_PRELOAD`, and an
installer that restarts MPC (`ADDINS.md`, "Controller scripts with a program"; fields in `CATALOG_SPEC.md`, "Controller scripts with a helper"). The entries sit in
`catalog/devices/` and the build writes them to `catalog-devices.json`, never to `catalog.json`: clients released before this would install the zip as a
preloaded library. Each release is checked, hashed and yanked like any other. Folder and script names live in the entry as well as the zip, so a
clash with a controller script shows in the PR check. The website lists them on the Controllers shelf with the controller mappings, or under Addins, Script with `"controller": false` (Step Lock, since 2026-12-28, offline) (2026-12-27, offline: unit
tests and headless Chromium): `catalog_browse.py` reads `catalog-devices.json`, and each card says "Lua only", "includes a native library" or "runs a program
as root". Next: Plugin Manager and the desktop app.

### Fixed styles (2026-11-23, offline: unit tests, the registry check and the site browser tests)
The site's style chips only help if styles split the catalog: before this, 89 of 153 instruments said `synth` and effects used 28
free-form styles, half of them on one or two entries. `catalog/styles.json` holds one fixed list per kind (instrument 13, MIDI 4, effect
13, addin 3, after Schwung's taxonomy), each with a label and the old styles it replaced; `check_entry` refuses a style that is not on
the list for the entry's kind (MIDI means an instrument with `role: "midi"`). All 319 entries were moved over with `tools/style_map.py
--apply` (old style, else tags, else a short reviewed override list; `--summary` gives the counts: instruments Polysynth 25, Drum
machine 21, Sampler & rompler 17, Macro & hybrid 16, Mono & bass 14, Wavetable 14, ...). The site shows the labels. A new style is a
PR to `styles.json`. Since 2026-12-07 `style` is required (one entry, HEADDRUMZ KNOCK, had none and got `dynamics`).

### Tag vocabulary (2026-12-07, offline: unit tests, the registry check and the site browser tests)
At 466 entries and 58 listings the tags had drifted: 637 distinct tags, 361 of them on one entry, spelling variants that split one
filter in two or three (`lo-fi`/`lofi`, `physical-modelling`/`physical-modeling`, `poly`/`polyphonic`/`polysynth`,
`analog-modelling`/`analog-modelled`/`analog-model`), tags that repeat what the catalog already knows (`synth` on 39, `midi` on MIDI
plugins, `gen2`, `collection`, a reverb tagged `reverb`), and 70 entries and listings with 0 or 1 tag. A tag chip only helps if every
plugin it should find carries it.
- **`catalog/tags.json`**: every allowed tag, in groups with labels (Type & technique, Sounds like, Character, Features, Inspired by,
  Built on, Genre & scene); `aliases` (a variant and the tag to use instead); `retired` (tags that repeat the kind, the device generation
  or the collection, never valid). 538 tags after the cleanup.
- **Rules** (`catalog_build.tag_problems`, used by `check_entry` for registry entries and by `catalog_listings.py` for listings): a tag
  must be in a group; an alias is refused with the tag to use; a retired tag, or one equal to the entry's own kind, style or MIDI role, is
  refused; no repeats; at most 8; a registry entry needs `style` and 2 to 8 tags (a listing has no minimum). An unknown tag's error names
  the closest tags; a new tag is added to its group in the same PR.
- **`tools/tag_map.py`**: applies `aliases` and drops retired and own-kind/style tags (`--apply`), prints what would change (default)
  or the counts (`--summary`), and rewrites `tags.json` with the tags in use (`--write-vocab`). Run on 2026-12-07: 323 files changed; the
  70 thin entries and listings got tags by hand from their summaries. `suggest()` lists vocabulary tags (and aliases) the name or summary
  mentions and the entry lacks, only tags 2+ entries carry, minus words that mislead in summaries ("Akai MPC", "MPC pads", "port").
- **PR check**: `catalog_precheck.py` adds two notes per entry, its tags with their groups and the suggested ones (never a failure).
- **Site** (`index.template.html`, `catalog_site.py` `tag_groups()`, which puts the groups and aliases in the page): the tag chips show the
  10 most used as before; "+N more" now lists every tag under its group's label. A tag filter also matches the style of the same name, so
  `#tags=reverb` finds the Reverb-style plugins (which no longer carry the tag) and the multi-effects tagged `reverb`. Search splits on
  spaces and needs every word somewhere (name, developer, style and its label, tags, summary, collection title) in any order; a hyphenated
  word is one phrase (`lo-fi`), and a word that is an alias also matches its tag (`lofi`, `echo`, `warmth`). Under Recommended a search
  lists the best match first: a word in the name, then in the tags or style, then anywhere. The card's style tag shows its label.

### Finding things at 500 entries (2026-12-07, offline: `filters_browser_test.py` and a check on the published catalog.json)
- **Developer view:** the "by" line on every card and collection card links to `#dev=<name>` (the Developer filter). While it is set, a
  header above the grid gives the developer's plugins by kind, collections and total downloads, their tip jar (the first valid `tip` of
  their entries), a GitHub link (the repo owner spelled like the developer's name, else the owner of most of their repos: sd88me has 2
  repos under open-mpc) and "All developers" to clear it.
- **New in the catalog:** on the plain view (no search, filter, tag or other sort) a folding section above the grid, open by default and
  remembered per browser (`localStorage` `openmpc.newOpen`): "N in the last 7 days" and a sideways strip of up to 16 small cards
  (screenshot, name, developer, style, "Added today / yesterday / N days ago") for the plugins added in the 7 days before the newest
  `added` date, newest first, with the tab, device and tier rules of the grid; the last card switches to "Newest in catalog". 66 entries
  on the published catalog of 2026-12-07.
- **One-row chip rows:** the Style and Tags rows show the chips that fit on one line (pressed ones always) and end with "+N more" on that
  line (`fitRow`, run again on resize; on a phone, where a row doesn't wrap, the chips past the right edge fold the same way). "+N more"
  opens the whole row (tags under their groups) and "Fewer" folds it. Style chips now show under All too (every kind's styles with their
  counts), to jump to a style from there.
- **Load more:** the grid shows 60 cards (`GRID_PAGE`), then "Show 60 more (N left)". Any change of search, filter, tag, tab, device or
  sort starts again at the first page; picking plugins for the install list doesn't.
- **Similar plugins:** the popup ends with up to six plugins of the same kind (MIDI with MIDI, addins with addins) scored by the same
  style (3) and each shared tag (2), at least 4 points (3 for an entry without tags), not from its own collection and not experimental
  unless it is, ties in the Recommended order. It relies on the tag vocabulary above: shared tags only mean something once spellings agree.

### Reuse by other lists and tools (2026-11-23, no code change)
`catalog.json` is public and other projects read it: plugin managers, mirrors, community lists, some nightly. One in the wild (checked
2026-11-23, public repos only) takes the `repo` of every non-experimental, non-build-yourself entry as its starting list, merges it with
what it already had and never drops a repo, so a plugin we delist or yank can stay on that list; it credits OpenMPC only in a code
comment. The conditions for reuse are written in `catalog/README.md` "Reusing the catalog: terms": visible credit with a link, honour
delists, yanks and `experimental`, don't present our review as theirs, don't copy listing content. Why credit is a condition: the
catalog's value is the maintainers' review and validation (what the registry, `CATALOG_REVIEW.md` and CI do), not the file format.
What we can and can't do: the entries are facts about other people's plugins, so we can't restrict listing a repo as such; what we
ask for is credit for the compilation and the review, and that our removals are respected. We don't gate or change `catalog.json`
for this, since installers read it. A formal data licence (for example CC BY-SA 4.0 on the catalog data, with an attribution field in
`catalog.json`) would make the credit rule stronger and is a maintainer decision (open): see Risks and open questions.

### Site
Generated static HTML (`tools/catalog_site.py`, no JS framework): searchable/filterable grid, a page per plugin
(screenshot, description, version history, install steps, source link, checksum, tested-on), a "recently updated"
feed and an Atom feed. A collection is one card with its own view (Collections above). Fast-moving plugins are handled by the version list and the stable/beta channel split.

### Installer / updater (later, optional)
Same JSON, thin clients: (a) a BusyBox shell script on the device (`list`, `install <id>`, `update`, `remove`)
if the device has a usable `wget`/`curl` + TLS (**unverified: check on hardware first**); (b) a desktop helper that
downloads and pushes over SSH, like Schwung's. Both must: verify sha256, show the source link, warn on a
`param_compat` bump, and reuse the zip's own `install.sh` so there is one install path.

## Prior art: Schwung (reviewed 2026-09-29, `charlesvestal/schwung`)
- **Catalog** is one hand-edited `module-catalog.json` in the host repo (`catalog_version: 2`): a `host` block with
  channels, a `taxonomy` (component types, subcategories, tags), and ~146 module entries with only `id`, `name`,
  `description`, `author`, `component_type`, `subcategory`, `tags`, `github_repo`, `default_branch`, `asset_name`,
  `min_host_version`, `requires`. **No versions or checksums in the catalog**: clients resolve the latest GitHub
  release of `github_repo` and fetch `asset_name`. This confirms the "register once, discover versions" model.
- **Site** (`schwung-catalog-site`, planned in `docs/plans/2026-03-28-catalog-site-design.md`): static GitHub
  Pages, no framework; a daily + on-push Action fetches the catalog and GitHub download counts into `data/*.json`
  and commits them. Sort by popular/newest/A-Z, category tabs, cards with audio previews.
- **Installers:** a Tauri (Rust + web UI) desktop app that finds the device, sets up SSH, downloads the host
  tarball and chosen modules and deploys with scp; plus an on-device Go web manager (`schwung-manager`) that
  refreshes the catalog and updates modules. Not Electron, despite the chat.
- **Take:** copy the taxonomy idea (kind, subcategory, tags), download counts, and `min_host_version` (ours: min
  MPC OS version). Where we go further: checksums and a validated manifest, because our installer runs
  as root and edits `MPC.settings`. Our catalog is per-plugin files (PR-friendly, no merge conflicts) instead of
  one big JSON.

## Roadmap
Each phase is independently useful. Phases 0 to 3 are doable in this repo; the catalog can live under `catalog/`
here first and move to its own repo (recommended, for community ownership) once the format settles.

### Phase 0: Decide (needs the user)
- [x] Catalog home: `catalog/` in this repo (decided 2026-09-29; can be split out later). Hosting: GitHub Pages.
- [ ] Naming and domain (a `github.io` URL is fine to start).
- [x] Inclusion policy: open-source licence, or public source flagged `source_available` and shown with a Restricted use badge (JV-880's MAME licence; decided 2026-09-29) (SPDX list in `tools/catalog_build.py`), armv7 zip, no closed binaries (decided 2026-09-29).
- [ ] Ask early adopters which plugins exist today and which already publish GitHub releases.

### Phase 1: Make every release self-describing
- [x] Portable paths (2026-09-29; device-tested on a Force, `docs/PORTABLE_TEST.md`): `wrapper/plugin_dir.h` (since 2026-10-01 `/proc/self/maps` only: `dladdr()` binds to GLIBC_2.34, which MPC OS 2.x cannot load) so
      engines locate presets/assets next to the `.so` wherever it was loaded from (`/sdcard`, `/media/*/Synths`, ...).
      `install.sh`/`uninstall.sh`/`gen_vst.py` take the target dir from a variable or detect it. Reconcile with
      Locrian's `plugin-meta` export (need to see the file).
- [x] Spec: `docs/CATALOG_SPEC.md` (registry entry, manifest, catalog.json, channels), schema 1 (2026-09-29). JSON Schema files still to do.
- [x] `tools/release.py` emits `mpc-plugin.json` (`--id/--repo/--license/--requires`); checksums include it (2026-09-29).
- [x] `tools/catalog_check.py <zip>` and `tools/test_catalog.py` (2026-09-29).
- [x] `vst-release.yml` runs the validator; new inputs `plugin_id`, `license`, `requires` (2026-09-29; runs in CI on every port release).
- [ ] Port template repo (`vst.json`, `build.sh`, release workflow, `tested.json` stub, README) so a new plugin is
      catalog-ready from its first commit. Document in `PORTING.md`.
- [x] Back-fill (2026-10-02): the existing ports have catalog-conformant releases (portable layout, glibc 2.31): Acid 1.0.3, Crate Digger 1.1.5, Dexed (DX7) 1.0.4, JV-880 1.0.5, Maze Voice 1.0.1, Maze Sequencer 1.0.1 (its 1.0.0 is kept as a pre-release, MPC OS 3.x only), each device-tested on a Force before publishing. Euclidier is parked (0.5.0 spawns a firmware mod's add-on binary) and not listed.

### Phase 2: The catalog builder
- [x] (2026-09-29; runs against real releases, checked 2026-10-02) `tools/catalog_build.py`: read `plugins/*.json`, list GitHub releases (API, token via Actions), download
      matching assets, validate, write `catalog.json` + `catalog.schema.json`. Idempotent and cached by asset id.
- [x] (2026-10-03, offline tests and a dry run against the live registry) Failure handling: bad version excluded,
      previous good version kept, one issue per failing release on this repo (`tools/catalog_issues.py`). A failure
      that a newer passing, unyanked release supersedes gets no issue (an old tag can't be rebuilt); an open issue
      closes itself when its problem is gone or superseded; a closed per-tag title is never reopened (a tag can't
      be rebuilt, even if its release asset is later replaced); a closed "repo cannot be read" title reopens if the
      repo breaks again, since that one isn't tied to a fixed tag; duplicates close. Issues on the plugin's own
      repo: not done.
      2026-12-02 (offline tests): failing releases are reported in **one issue per plugin** ("Catalog: <id> release failed
      validation"), updated in place with a comment when another release fails, and closed when none fails. A hidden marker
      lists the tags it covers, so a closed one is not reopened for those tags; a new failing tag opens a new one. A new issue
      mentions the plugin repo's owner. Open per-tag issues of a still-failing plugin close, pointing to it. PROPHETIC 6 had
      opened ten per-tag issues for one renamed asset (#1271 to #1319). "found 0" now names the release's zips, a pattern that
      would match its armv7 zip, and the repo's new name when it was renamed (`catalog_build.asset_hint`).
- [x] (2026-11-24, offline unit tests; not yet seen in a real outage) Server errors are not plugin problems. On 2026-11-23
      raw.githubusercontent.com answered `503 Backend.max_conn reached` for 29 plugins' `tested.json` in one build: the
      published catalog dropped 19 of them from `verified` to `listed`, and 29 "cannot be read" issues opened (#1120-#1148)
      that wrongly said a release was excluded. Now every GitHub read retries a 5xx, 429 or timeout (`RETRY_DELAYS`, 4 tries);
      a `tested.json` that still fails keeps that plugin's test results from the published catalog (`--previous`, which the
      workflow passes); and the problem is marked `transient`, which opens no issue and leaves an open one as it is. A 404 (no
      file) or a file that won't parse is handled as before. A "cannot be read" issue's text now says what could not be read.
- [x] (`.github/workflows/catalog.yml`, builds and uploads an artifact; Pages deploy comes with Phase 3) Workflow: nightly cron + `repository_dispatch`/`workflow_dispatch`; an optional one-line "ping" step ports
      can add to their release workflow for instant updates.
- [x] (registry rules and licence list; 'latest release validates' runs in the full build) PR check for registry PRs: schema, repo exists, latest release validates, uid unique. Issue template
      "Add my plugin".
- [x] `catalog/yanked.json` mechanism for pulling a bad release without touching the author's repo.

### Phase 3: The website
- [x] `tools/catalog_site.py` generates the site from `catalog.json`; `catalog.yml` deploys with Pages on main (2026-09-29; checked in headless Chromium; Pages deploy live at https://sd88me.github.io/mpc-vst-plugins/).
- [x] List with search (every word, aliases and best match first since 2026-12-07; see "Tag vocabulary"), filters (kind, style, developer, tags, MPC OS 2.x / 3.x, Gen1/Gen2, tier, beta; the License and Distribution filters were removed 2026-11-05, and old links that carry `lic=` or `dist=` still load and ignore them; pick several tags, or click a tag on a card, and a plugin must carry all of them: `tags=a,b` in the URL hash) and sorting (updated, newest in catalog, downloads, name, developer, kind), state kept in the URL hash; plugin page with history, install steps, checksum, source link.
- [x] Guide pages Install, Build and Workflow (Add yours was merged into Workflow on 2026-10-09; add.html redirects) (2026-09-29): Markdown in `catalog/pages/*.md`, rendered by `tools/catalog_site.py`
- [x] Plugin Manager manual page (2026-12-16, offline: site built, `PagesTest`): `catalog/pages/plugin-manager.md`, in the menu and main-page tiles as Plugin Manager, first, before Install (the Workflow page has an AI-agent route first and a by-hand route below it, 2026-12-18; the Workflow and Support main-page tiles were dropped to make room, 2026-12-17, with `tile: false` in their front matter: they keep their menu entries, and the funding pill; `hidden: true` removes both). Covers browsing, install/update/remove and APPLY, drives, local zips, the web page and background server, every SETTINGS row, thumbnail packs and troubleshooting; screenshots `img/pm-*.png`. Written from the Plugin Manager 2.5.1 README, DESIGN.md and skin source, not re-checked on a device: update it when the Manager's screens or settings change.
- [x] Guide pages: FAQ page; images in pages (`![alt](img/x.png)` on its own line, files in `catalog/pages/img/`, copied to the site; only `img/` or https) (2026-11-02). Cards show "Needs your own ROM" and a Your files row from a release's required `user_files` (labels without "(optional)"), and an Install row pointing to the Plugin Manager.
- [x] Support page (2026-12-09, offline: `PagesTest`, site built from the live `catalog.json`): `catalog/pages/support.md`, in the menu as Support. States what the catalog costs (about AU$40 a month), that it stays free, what "checked" and the tier badges mean in plain terms, and the planned features. `.github/FUNDING.yml` and a README line link to the Ko-fi page. The Support page and a percentage chip on the Support menu item show a monthly goal from `catalog/pages/support.json` (`goal`, `currency`, `url`, and `months`, a map of `YYYY-MM` to what Ko-fi shows for that month: add one line a month; the page takes the current month from the build date, so it rolls over by itself and the build warns on stderr when the current month has no entry; delete the file to hide the goal; an optional `yearly_goal` adds a bar for a 12-month span that starts at the first month logged (or `yearly_start`) and restarts every 12 months, summed from `months`; once the monthly goal is met it shows under the monthly bar and the menu pill reads "✓ Month · Year N%" (before that "Month N%"); 2026-12-11, offline: `SupportGoalTest`); the page marks where the card goes with a `{{support-goal}}` line; 2026-12-09, offline: `SupportGoalTest`, screenshot in headless Chromium). The counts on the page are dated and updated at the half-yearly review; GitHub Sponsors is added to `FUNDING.yml` once enrolled.
- [x] Install page guide (2026-11-03, offline + headless Chrome): a `::: guide` line becomes a "Find your steps" box filled by `tools/catalog_site/guide.js` (model, then MPC OS version, then the steps with the right Gen1/Gen2 zip, or the desktop installer link when the app is needed). The full page text stays below it; a test checks that every link the guide gives exists on the page. A `::: folds` line makes every later `##` section a collapsed fold (the Install page starts with only the guide and section titles open).
- [x] Install page writes drives in the browser (2026-11-03, offline: `node tools/test_drivewrite.mjs` + real zips read; not yet on a real stick): `tools/catalog_site/drivewrite.js`, Chrome/Edge only (File System Access API). The user downloads the zip (GitHub release downloads have no CORS, so the page can't fetch them), chooses it, then the drive. 3.10.1: the Gen1/Gen2 folder zip goes into `VST2 Plugins/<folder>/` (an old copy of that folder is replaced). 3.9.1: our own Plugin Manager stick (the G2 stick, `tools/usb_g2/build_stick.py`; one prompt installs and registers the Plugin Manager and restarts MPC), checked against `tools/desktop/g2stick-pin.json` (the installer's pin) and written only to an empty drive; its required-files list is repeated from `g2stick.go`. Other browsers get the manual steps; Brave (Chromium, but the API is off by default) is told to enable `brave://flags/#file-system-access-api`. One step since 2026-11-03 (offline, Chrome end to end with the real zips): `tools/site_downloads.py` (CI, after the site is generated) copies the files in `catalog/downloads.json` from their releases into the site's `dl/`, checked against their pinned SHA-256 (the 3.9.1 stick reuses the installer's pin file), and writes `dl/downloads.json`; the page then downloads from its own site (no CORS problem) and writes in one click, with "use a zip you downloaded" kept as a fallback. A release that is not out yet is skipped with a warning; a checksum mismatch fails the build. **When a Plugin Manager release changes, update its pins in `catalog/downloads.json`.** The old-address mirror does not copy `dl/` (its pages redirect).
- [x] Install page for Plugin Manager 3.0 (2026-12-26, offline: tests + headless Chromium; not yet on a real stick): the guide's MPC OS 3.11 path writes the
  launcher app zip into `Launchers/` (`DriveWrite.appZip`, `pm-app` in `catalog/downloads.json`). Older MPC OS gets links only (2.6.1 for 3.10.1, the
  desktop installer's stick for 3.9.1 and earlier); the 2.x entries in `downloads.json` are still published but the guide no longer writes them.
      with a shared menu; checked in headless Chromium at desktop and phone width.
- [x] (2026-09-29; live, `feed.xml` and `catalog.tsv` both served, checked 2026-10-02) Atom feed `feed.xml`; "Tested on" from optional `tested.json` in the plugin repo; contributor docs in `catalog/README.md`.
- [x] (2026-10-03) `catalog/patches.json`, the device patches the installer app lists in its read-only step 7, is validated by `tools/patch_check.py` and published by `tools/catalog_site.py` next to `catalog.json` (`docs/PATCHES.md`).
- [x] (2026-10-09, offline: browser-checked at desktop and phone width, not yet published) The catalog page has tabs: All, Instruments, MIDI, Effects and Addins (2026-10-10; All is every plugin together; since 2026-10-14, offline, All is the first tab and the landing tab, so a link without `tab=` opens on All and an Instruments link carries `#tab=instrument`: MIDI is the optional registry field `role: "midi"`, tagged by hand on 14 sequencers/generators and listed there instead of under Instruments; the other tabs are the old single Plugins tab split by kind; they share the filter bar and grid, a bundle shows under each kind it installs, old `#tab=plugins` links open Instruments), Device patches (the `patches.html` cards) and
      Desktop apps (`catalog/apps.json`, `tools/app_check.py`; issue #232, MPC Link first; renamed Companion apps 2026-12-19, when `android` and `ios` became platforms). The tab is in the URL hash (`#tab=apps`). The site is named "Open MPC - Plugin Catalog" and the footer links the Discord.
- [x] (2026-10-09, tested offline against MPC Link v0.4.0 and a fake GitHub; the first nightly run is unverified) Companion app downloads are read from each app's newest stable GitHub release by `tools/app_resolve.py` (`assets` rules in `catalog/apps.json`), run by `catalog.yml`; pinned `downloads` are the fallback.
- [x] (2026-11-02, live the same day) Collections: one card per repo's set of entries, the more-than-5 rule,
      `collections[]` in `catalog.json`, the collection view with Pick all, a grouped feed (see Collections above).
- [ ] Announce to the community; collect what people actually ask for before building Phase 4.

### Distribution: build-yourself (2026-09-29)
- [x] Registry `distribution`, `requires_user_files`, `build`, `components`; tag-based versions; guardrails; site card;
      tests (`BuildYourselfTest`); entries for `monomodule` and `machinedrum-module`. Unit-tested with a fake GitHub only.
- [x] First real run (2026-10-02): the catalog lists Monomodule (0.10.2 and earlier tags) and Machinemodule (0.3.6 and earlier) from their `vX.Y.Z` tags on `main`, with "Tested on" from each repo's `tested.json`. A new version appears after pushing a tag on `main` that contains the build script and the next catalog build.
- [x] Installer/updater (Phase 4) skip `build-yourself` entries: nothing to download or install (they are not in `catalog.tsv`; the desktop app takes their built zips by drop).

### Layout migration: one self-contained folder per plugin (started 2026-09-29)
Locrian's installer uses a drop-in folder in `Synths` (`docs/CATALOG_SPEC.md`, "Portable layout"). Goal: make it our only layout.
- [x] `release.py` writes `portable/<skin>/`; `catalog_check.py` verifies it; the installer is tested against a copy of `MPC.settings`.
- [x] Device test passes (`docs/PORTABLE_TEST.md`; Dexed on a Force, 2026-09-29): loads from `/sdcard/Synths/<skin>/` and from a USB stick,
      upgrades an old install without duplicating, keeps user files, uninstalls cleanly. Results in `docs/NOTES.md`.
- [x] Ports stop hardcoding `/sdcard/...` and use `MODULE_SUBDIR`: Dexed, JV-880 and Monomodule done (their old-layout installs still
      resolve to the same folder); Crate Digger already used `dladdr`; `gen_vst.py` warns about a fixed path.
- [x] The portable folder is the only layout (2026-09-29): `install.sh` / `uninstall.sh` are the portable installers (they also move an
      old `/sdcard/vst` install and its user files over), the duplicate `payload/` and `plugin.xml` are gone, the manifest has
      `layout: "portable"`; `catalog_check.py` still accepts old-layout zips so earlier releases stay listed.
- [x] Monomodule (2026-09-30): `release/package.sh` builds two `release.py` packages (One and FX; both carry the user's OS file, One's
      `monomodule/dumps` is user data) plus a top-level installer that runs both. 0.9.2 verified on a Force (sound, presets); tag v0.9.2.
- [x] Re-release the current plugins in the new layout and test on a device (done 2026-10-02, verified on a Force): Dexed 1.0.4, JV-880 1.0.5, Acid 1.0.3, Crate Digger 1.1.5, Maze Voice 1.0.1, Maze Sequencer 1.0.1; Monomodule 0.10.2 and Machinemodule 0.3.6 are build-yourself (per-user builds go through `release.py`, so they are portable). Euclidier stays parked.
- [x] Guides (Install, Build, Workflow; Setup was merged into Build on 2026-10-01) checked against the new layout (2026-09-30): Install's manual steps use `plugin-meta.xml`,
      and it has "If a plugin disappears after a restart". Site cards carry no layout-specific text (`index.template.html`).
- [x] Old-layout releases are flagged (2026-10-13, offline: `tools/test_catalog.py`): warning in `catalog_check.py`, a builder problem for a newest stable release, and a PR check (`--require-portable`) for new or changed registry entries. Prompted by a third-party port whose release zip still used `/sdcard/vst` and did not show up in plugin managers. Since 2026-11-23 (offline: `ChangedEntriesTest`) the PR check skips entries whose only change is site metadata (`style`, `tags`, `summary`; `tools/changed_entries.py`), so a bulk edit such as moving every entry to the fixed styles does not rebuild every listed plugin.
- [x] Automated pre-check of catalog PRs (2026-11-27, offline: `PrecheckTest` in `tools/test_catalog.py`, the workflow not yet run on GitHub): `.github/workflows/catalog-precheck.yml` (`pull_request_target`, so a fork's PR needs no approval to get it) runs `tools/catalog_precheck.py` from the base commit and comments one report per PR (tier, entry rules, screenshot pin, release zips with `catalog_check.py --catalog`, ROM-looking files, licence text against `license`, `tested.json`, registry check). It reads the PR only as git blobs and runs nothing from it. `docs/CATALOG_REVIEW.md` says how reviewers use it and, in item 8, that an upstream author's confirmation is not needed when their licence allows redistribution.
- [x] Retained installer templates (2026-11-27, offline: `CatalogTest` in `tools/test_catalog.py`): `catalog_check.py` accepts a release's `install.sh` / `uninstall.sh` that matches the current template or one kept under `tools/release/previous/<date>/`, so a template change that only some installs need does not make every published release warn (docs/RELEASING.md says when to keep one and when not to). Seeded with the templates from before #1218 (`2026-11-26`).
- [x] Stray registry files are rejected (2026-10-15, offline: `tools/test_catalog.py`): `--check-registry` fails on any `*.json` directly in `catalog/` other than `added.json`, `apps.json`, `patches.json` and `yanked.json`. The build only reads `catalog/plugins/*.json`, so an entry added one folder too high (GitHub's "Create file" in `catalog/`) used to pass CI and never be listed (Fretty, #447).
- [x] Published releases still in the old layout dropped off a list-rebuilding scanner (NOTES 2026-09-30); all current plugins were re-released above, so the scanner and the catalog agree.

### Phase 4: Install and update from the device or desktop
- [x] Hardware check (2026-09-30, Force, NOTES.md): `wget` 1.20.3 and `curl` fetch HTTPS from GitHub and this site; `/tmp` is a 1 GB tmpfs.
- [x] `tools/mpc-store.sh` (BusyBox `sh`): `list`, `install <id[@ver]>...`, `update`, `remove`, `sync`; downloads and checks every zip's sha256
      from `catalog.tsv` before touching the device, stops MPC once, runs each zip's own `install.sh -y -n`, starts MPC once, remembers
      what it installed in `<synths>/.mpc-store`; holds back a major (`param_compat`) update unless `--major`; `--dry-run`; never
      restarts MPC without a confirmation (`-y` to skip). `catalog.tsv` (shell-friendly index of the downloadable plugins) and the
      helpers `mpc-store.sh`, `sync.sh`, `plugin_list.awk` (hash-checked against the index) are published next to `catalog.json` by
      `tools/catalog_site.py`. Build-yourself plugins are not in it. Tested offline against a local server (BusyBox) and, dry-run, on a Force.
- [x] (2026-09-30) Catalog page that builds the one-line command (`ssh -t root@<ip> "wget -qO /tmp/mpc-store.sh <site>/mpc-store.sh && sh /tmp/mpc-store.sh install acid jv-880"`: download, then run, not piped into `sh`, so the confirmation prompts can read the keyboard), with the script
      text and a "download and review first" version. Ticks on the cards, IP box, copy button, the review steps with the script's sha256; the
      selection lives in the link (`#sel=acid,jv-880`); `tools/catalog_site/browser_test.py` (Playwright in the html_art image) covers it.
- [x] (2026-10-12) Screenshot popup: a card's `screenshot` sits at the top of the card (cropped to 2:1, a dead link drops the frame); clicking
      it opens the whole card over a dark backdrop with the picture uncropped. The popup has its own link, `#p=<id>` added to the page's
      hash (ids are stable); a link without `tab=` opens on the plugin's tab. Escape, Back, the backdrop and × close it. Same browser test.
- [x] (2026-10-13) Share links: `catalog_site.py` writes `p/<id>.html` per plugin with the card's Open Graph and Twitter tags (title,
      summary, screenshot), since link previews read neither the `#p=` hash nor JS. The page sends a browser on to `index.html#p=<id>` by
      script (no meta refresh: Facebook's crawler would follow it). The popup's "Copy link" button, the card's title and its screenshot all
      link there; the title opens the popup on cards without a screenshot too.
- [x] Desktop helper (2026-09-30): `tools/desktop` (Go, one static binary per OS, one dependency): a local web page on 127.0.0.1 behind a random
      token; connect over SSH, pick catalog plugins and/or drop release zips (build-yourself ones too), install with one MPC stop/start;
      catalog downloads checked against the catalog's sha256; tar stream keeps modes/symlinks; older installers (no `-n`) run first
      with their own restart. Go tests with an in-process fake SSH device (race detector) and a browser test against a stand-in device.
      Unsigned binaries (first-run warnings documented). Release: workflow "Desktop installer" (draft release, then publish); v0.3.1 published 2026-10-01.
      Also removes plugins it can identify (catalog or a dropped zip), keeping the manifest's `user_data` (step 4 on the page), and prunes old
      `MPC.settings.bak-*` backups (step 5; `mpc-store.sh prune`). The catalog records per version whether the installer understands `-n`
      (`defer`), so the app states the exact restart count; `mpc-store.sh` runs an older installer by itself instead of passing it `-n`.
- [ ] Update notices honour `param_compat` (a major bump warns that saved projects will change).

### Addins (2026-10-02)
- [x] Libraries MPC preloads are a catalog kind (`addin`, `docs/ADDINS.md`): the shared LD_PRELOAD installer lives in
      `tools/release/addin` (tested with sh and BusyBox, `tools/test_addin.sh`), `tools/release_addin.py` packages an addin,
      `catalog_check.py` validates it, the registry, `catalog.tsv` and the site list it, and `mpc-store.sh` and the desktop app
      install, update and remove addins in the same single MPC restart as plugins.
- [x] Device test of released addins through the zip, `mpc-store.sh` and the desktop app (NOTES.md 2026-10-03).

### Phase 5: Nice to have
- [ ] Automated screenshot generation of every skin page from the zip (reuses `studio.py preview`).
- [ ] Skin-only and preset-pack entries (`kind: skin | presets`).
- [ ] Other architectures/devices if MPC OS variants appear; `catalog.json` already carries `armv7` explicitly.
- [ ] Optional signed manifests (minisign) if the community wants stronger provenance than HTTPS + sha256.

## Risks and open questions
- **Root install of third-party binaries.** Mitigated by open-source-only, canonical installer check, visible
  checksums and yanking. State clearly on the site that everything is community-provided.
  Done (2026-10-11): the catalog footer and the installer app's connect step say community-provided, root, at your own risk,
  no warranty, back up first, not affiliated with Akai. What Verified means (a hardware test, not a security review)
  is explained on the install page and in the README, not on every page.
- **Non-GitHub hosting.** Start GitHub-only; the registry's `repo` field can grow a `releases_url` later.
- **Authors not using `release.py`.** Support them by documenting the manifest; the validator is the contract.
- **Rate limits / token.** One nightly run with the Actions token is far below limits for hundreds of plugins.
- **Data licence for the catalog (CC BY 4.0 on `main` 2026-11-23; CC BY-SA 4.0 on `main` 2026-11-29, PR #1250; offline: unit tests).** The repo is MIT, which covers code, not the
  published data. Decision: the compilation is held by "the OpenMPC maintainers" (`MAINTAINERS.md`) under CC BY-SA 4.0 (`catalog/LICENSE-DATA.md`; changed from CC BY 4.0 on 2026-11-29, offline: unit tests, to keep derived catalogs open and credited);
  CC BY-family over ODC-BY for recognition, and because the draft already excludes plugin text and screenshots, which stay their authors'. Added: an
  `attribution` field in `catalog.json`, `<rights>` in the feeds and a footer line on the site and plugin pages. `catalog.tsv` is unchanged:
  it is positional. Compat (2026-11-23, run offline on a maintainer's machine with `tools/compat/run.sh`: the published catalog plus the one new `attribution` key against Plugin Manager v0.2.0 and v0.2.5 and desktop installers v0.5.5 and v1.1.2): every client showed the same output (Discover, Installed, Updates, detail pages, per-arch download picks), and `catalog.tsv` is unchanged. This is not a full rebuild from the branch, but the branch adds nothing else to `catalog.json` (the diff to `catalog_build.py` is the constant and the key). Copies of the data taken 2026-11-23 to 2026-11-28 are CC BY 4.0 (irrevocable for those copies); copies from 2026-11-29 are CC BY-SA 4.0, once the nightly build publishes the new `attribution` field and footers. Still open: a legal read of `catalog/LICENSE-DATA.md`.
- **Catalog scope creep.** Every feature that needs a server, a DB or manual curation is out of scope by default.

## Client addresses during the organization move (2026-10-20, offline tests only; new address live 2026-11-01)
The desktop app and `tools/mpc-store.sh` try `https://open-mpc.github.io/` first and the old
`https://sd88me.github.io/mpc-vst-plugins/` second (a custom `--catalog` / `--url` / `MPC_STORE_URL` is used as given; the script takes
several addresses separated by spaces). Since 2026-11-01 the OpenMPC org site (`open-mpc/open-mpc.github.io`) serves `catalog.json` and `catalog.tsv` at its root; a file it does
not have yet (`patches.json` until the mirror job copies it) comes from the old address, which stays a copy kept alive from
`sd88me.github.io` (`ORG_MIGRATION.md`, steps 2 and 3).
Helper files and `patches.json` come from the same folder as the catalog that worked. Releases published before this change only
know the old address.

## Old clients and catalog changes (`tools/compat/run.sh`)
Plugin Managers and desktop installers already in users' hands read the live catalog, so a change to its format must not change
what they show. `tools/compat/run.sh BASELINE.json CANDIDATE.json [BASELINE.tsv CANDIDATE.tsv]` runs each released client's own
code from its git tag (Plugin Manager G2 0.2.0 and 0.2.5 on a Gen2 and a Gen1 stand-in device, through `tools/compat/old_manager.c`:
every card and its details page on Discover, Installed and Updates; desktop installers 0.5.5 and 1.1.2: their `parseCatalog` and
`ForArch` for both builds) on the published catalog and on the candidate, and diffs what they show; it also checks `catalog.tsv`'s
header and column count. Docker (gcc:12, golang:1.26). Checked offline 2026-11-03: the live catalog against itself is the same for
every client; new fields at plugin and version level are the same; one plugin without its downloads, and tags turned into a string,
are both reported. Run it before any catalog format change (the SDK-format work); a deliberate change diffs only where intended.

**This repo's own Pages address** (`open-mpc.github.io/mpc-vst-plugins/`, 2026-11-03): not where users go (the site is
`open-mpc.github.io/`, the `mirror-org` job). The `catalog.yml` Pages deploy now publishes `tools/catalog_mirror.py`'s copy there: the
catalog data files, and every page as a redirect to the same page at the root. It used to publish a full duplicate site.
