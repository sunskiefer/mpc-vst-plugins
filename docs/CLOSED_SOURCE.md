# Free closed-source plugins in Plugin Manager (design 2026-12-12; policy adopted 2026-12-13; built, released in Plugin Manager 2.4)

A design for the section in `POLICY.md` ("Free closed-source plugins in Plugin Manager"). Asked for in issue #1476 (now discussion #1548).

**Status (2026-12-13, offline only: unit tests, `tools/compat/run.sh` on fixture catalogs, headless-browser tests; not run on a
device):**
- Built here: `catalog/closed/`, its checks, `catalog-closed.json` (`CATALOG.md`, `CATALOG_SPEC.md`) and the website (badge, flags,
  All / Open / Closed filter, warning, and the community likes and reports, served by `open-mpc.github.io`'s `worker/`).
- Built in open-mpc/plugin-manager (#84) and released in Plugin Manager 2.4 (confirmed by the maintainer 2026-12-15, not re-checked against the release).
- 19 entries in `catalog/closed/` (2026-12-16).

## What it does
Free plugins whose source is private are listed in Plugin Manager beside the others, each marked "Closed source", and are
installed only after the user accepts a warning, every time. Accepting the warning is the opt-in; there is no setting. Every
client already in use sees exactly what it sees today.

## What already exists (read 2026-12-12, offline)
- **SDK zips get our own installer.** `tools/catalog_build.py` (`sdk_converted_assets`) turns a release whose only package is an
  Akai SDK zip (`*-mpc-sdk.zip`) into catalog-format zips with the canonical `install.sh` (`tools/sdk_release.py`), hosted once on
  the `sdk-converted` release of this repo. A closed-source developer never ships an install script.
- **Binary checks that need no source.** `tools/catalog_check.py` checks the ELF type (armv7 / aarch64), the newest glibc it needs,
  and the calls it imports (`RISKY_CALLS`: network, running programs, changing the system).
- **A model for hiding.** Plugin Manager (`open-mpc/plugin-manager`, `src/manager.c`) hides beta plugins in `hidden_here()`,
  which the screen and the web page share.
- **A model for the warning.** The restart prompt (`confirm`) takes every tap until it is answered.
- **A filter dropdown.** The header's kind filter (`kindf`: ALL, INSTRUMENTS, EFFECTS, ADDINS; `menu_open == 1`).

## Catalog (this repo)
- Entries go in `catalog/closed/<id>.json`: the fields of a `catalog/plugins/` entry, with `"source": "closed"` and a licence of
  `LicenseRef-Freeware` (or the developer's own `LicenseRef-...`). `repo` is the public GitHub repo whose releases carry the SDK zip.
  Several closed plugins may share one release repo (2026-12-16, offline: unit tests): each entry's `asset_pattern` then names its
  own SDK zip (`"vintage-vocoder-fx-*-mpc-sdk.zip"`), and the build converts only that zip for it (`sdk_pattern()`).
- `check_entry` gets a closed variant: no SPDX/`source_available` rule, `kind` is `instrument` or `effect`, `min_os` is `3.10.1`,
  and the release must be an SDK zip (a release with an `install.sh` of its own is refused).
- The build writes them to **`catalog-closed.json`** (same shape as `catalog.json`, `"source": "closed"` on every entry) and never
  to `catalog.json`. A test checks that no closed entry reaches `catalog.json`, and `tools/compat/run.sh` keeps passing unchanged.
- The risky calls found in the binary are written to each version in `catalog-closed.json` (`"flags": [...]`) for the card to show,
  not for review.
- Checksums, versions, yanking (`catalog/yanked.json`) and the automatic validation issue work as for any entry.
- The current link-only listings of free closed plugins (`catalog/listings/`) stay where they are. A developer who wants
  installs opens a `catalog/closed/` PR and the listing is removed in the same PR.

## Plugin Manager (`open-mpc/plugin-manager`)
- **Mark in the browse list.** Every closed card shows a "CLOSED SOURCE" badge on Discover, Installed and Updates (beside the
  beta badge, in its own colour), and the card's meta line starts "Closed source  ·". The detail page says it again at the top,
  repeats one line of the warning and lists the binary's flags (network, runs programs, changes the system) when it has any.
- **Filter.** A second header dropdown next to the kind filter: **ALL / OPEN / CLOSED** (`srcf`, a new `menu_open` value),
  for narrowing the list only. Starts on ALL; no warning when it changes.
- **Warning.** Pressing INSTALL on a closed plugin opens a prompt that takes every tap until answered (like `confirm`); CANCEL
  queues nothing. Shown every time an install is queued. An update of a closed plugin already installed does not ask again
  (the same developer, accepted at install), and a removal never asks. Wording:

  > **Closed-source plugins**
  > The code of these plugins is private: nobody outside the developer can read or rebuild it. OpenMPC checks the file's
  > checksum and the plugin's branding, and lists the risky system calls it finds, but has not reviewed what the plugin does.
  > A plugin runs inside MPC with full access to the device and your projects. Only install plugins from developers you trust.
  > [ INSTALL ]  [ CANCEL ]

  Reworded 2026-12-23 to match `POLICY.md`: the risky calls are shown, not reviewed (it said OpenMPC checks "what it asks the
  system for"). Both websites and the Manager's web page (`device.js`) carry this text, and `tools/test_catalog_browse.py` keeps
  them the same; Plugin Manager's own screen prompt lives in `open-mpc/plugin-manager` and has to be changed there.

- **Feed.** The catalog fetch also reads `catalog-closed.json` (beside `CATALOG_URL`, with the same fallback) and marks those
  packages `closed`. An installed one is also recognised by its `mpc-plugin.json` (`"source": "closed"`).
- **Hiding.** `hidden_here()` hides a closed package that is not installed when `vst2 != 2` (older MPC OS, or External Plugin
  Support off); the filter hides by source. An installed closed plugin always shows under Installed and Updates, so it can be
  updated or removed.
- **Install.** Unchanged: the converted zip, its checksum, our `install.sh`, into `VST2 Plugins` (`vst2_target`).
- **Web page.** `web.c` uses `hidden_here()`; it gets the same badge, filter and install warning.

## Website (`tools/catalog_site.py`)
- Closed entries are shown in the main catalog, not under "Other sources" (that tab stays for paid, link-only listings).
- A source filter (All, Open, Closed), default All, next to the existing kind filter.
- The same warning sits above a closed plugin's install steps.
- On the v2 site (`tools/catalog_proto/`) the badge is the classic page's purple (`#7245c4`) on cards, list rows, the plugin page, Following
  and the Manager page's Installed and Updates lists (2026-12-23, offline). The plugin page shows a short
  notice above its buttons, with any flags (cards show them too); "More" opens the full warning and what installing needs. It offers only the 3.10.1 SDK zip, or the releases page without one.
- The card shows the "Closed source" badge and its flags; the install instructions say they need a Plugin Manager that
  lists closed plugins, MPC OS 3.10.1 and External Plugin Support. As built: the grid card has no download button ("How to
  install" opens the plugin's pop-up), the pop-up shows the warning above the 3.10.1 SDK zip, closed plugins are not in the
  install-list command (`mpc-store.sh` reads `catalog.tsv`), and the filter shows once a closed plugin is listed.

## Who may submit, and support
The rules are in `POLICY.md`; the reviewer's checks in `CATALOG_REVIEW.md`. Both are checked by hand: nothing in the build tests them.
The track-record rule (2026-12-20: a developer new to OpenMPC lists one closed plugin first) and the reasons for listing closed
plugins at all are in that section too.

## CPU builds (2026-12-13, offline)
An entry needs at least one of `file32` and `file64`, and neither in particular. A 64-bit-only release becomes a `gen2_only`
version whose one zip is the aarch64 one, as for a Gen2-only open plugin; Plugin Manager does not list it on a 32-bit MPC, and the
website marks it Gen2 only. A 32-bit-only release is offered to the Gen1 MPCs and the Force only. Open plugins are unchanged: an
SDK-only release with no 32-bit build is still refused there (`CATALOG.md`).

## Existing listings (2026-12-13)
Moving a free listing to `catalog/closed/` is the developer's choice, made by their own PR; nobody converts a listing for them.
A listing left as it is stays as it is. Developers are invited once a Plugin Manager that installs closed plugins is released
and checked on devices. A move removes the listing's link to the developer's own site, and installs from the catalog need
MPC OS 3.10.1 or later, so the invitation says both.

## Not in scope at first
Paid plugins and licence keys; the desktop app and the USB stick (they read `catalog.json` only); addins, patches and
alternative OSes; MPC OS before 3.10.1.

## Work, in order (1 to 4 built; 5 is open)
1. Catalog: `catalog/closed/`, the closed `check_entry`, `catalog-closed.json`, tests (including "never in `catalog.json`").
2. Website: badge, source filter, warning.
3. Plugin Manager: feed, badge on every tab, source filter, install warning, `hidden_here()`; tests in `tests/drive.c` (badge,
   INSTALL and CANCEL on the warning, update without it, filter).
4. `CATALOG.md` and `CATALOG_REVIEW.md`: how to submit and what a reviewer checks (branding, and that the entry qualifies).
5. A device check on 3.10.1 (an MPC and a Force): badge in the list, warning, CANCEL, install, update,
   remove.
