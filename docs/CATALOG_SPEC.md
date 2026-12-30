# Catalog specification (schema 1)

Three formats: the **release manifest** inside every zip (written by `tools/release.py`), the **registry entry**
(written once by a plugin's author), and the generated **catalog.json**. Design and roadmap: `docs/CATALOG.md`.
Validate a zip with `tools/catalog_check.py <zip> [--catalog]`; the offline test is `python3 tools/test_catalog.py`.

## Release zip
`<Name>-<X.Y.Z>-mpc-armv7.zip`, one top folder `<Name>-<X.Y.Z>/` (layout in `docs/RELEASING.md`), containing
`mpc-plugin.json`, `install.sh`, `uninstall.sh`, `plugin_list.awk`, `INSTALL.md`, `SHA256SUMS` and the plugin folder
`portable/<skin>/` (below). Every file except `SHA256SUMS` is listed there. No absolute or `..` paths, no symlinks leaving
the package. Releases made before 2026-09-29 have the old layout (`payload/`, `plugin.xml`, no `layout` field in the manifest);
`catalog_check.py` still accepts them so the catalog can list their history, but new releases are always the plugin folder.

### Plugin folder (`portable/<skin>/`)
The plugin is **one self-contained folder**, the same shape as installers that copy a folder into the device's `Synths`
content folder and register it from a file inside it (Locrian's builds; verified on a Force 2026-09-29, `docs/NOTES.md`):
```
<Vendor> - VST - <Name>/
  version.xml          identical to our skin's version.xml (<plugincontent>, identifier <vendor>.vst.<name>, version from vst.json `version`, e.g. 3.1.2.0)
  plugin-meta.xml      the plugin-list <PLUGIN .../> element, with file="%payload-path%/<Vendor> - VST - <Name>/<so>"
                       (the folder name with only & < > " XML-escaped, an apostrophe plain: install.sh matches it as plain text or in that form)
  <name>.so            the plugin, inside the skin folder
  Plugin Skins/        the skin
  <extras>             any engine data, next to the .so (relative paths like `engine/` for MODULE_SUBDIR)
```
`install.sh` / `uninstall.sh` (`sh install.sh [-y] [-t <synths-dir>]`; without `-t` they pick the folder this MPC OS loads
from: `<drive>/VST2 Plugins` on MPC OS 3.10.1 and later, `/sdcard/Synths` before it) copy the folder in,
register it with `%payload-path%` replaced by the Synths folder, and replace an older entry of the same `uid` (an old
`/sdcard/vst/...` install is not duplicated). Files the user adds inside the folder are kept across upgrades and
uninstalls: the paths in the manifest's `user_data` (folders where the user puts ROMs, kits or banks, given to `release.py`
with `--user-data`). For a plugin installed the old way the installer also removes the old `.so` and the data the package
ships in `/sdcard/vst`, and moves the user's own `user_data` files from `/sdcard/vst/<path>` into the plugin folder (merged
over the shipped files), only after the settings edit succeeded.

`%payload-path%` is a placeholder the installer replaces with the directory it copied the folder into (for example
`/media/<card>/Synths`). The folder name in `file=` must equal the folder's own name. Because the `.so` can end up
anywhere, engines must find their data next to it (`wrapper/plugin_dir.h`, `MODULE_SUBDIR`), never at a fixed
`/sdcard/...` path; `gen_vst.py` warns about a fixed path.

## `mpc-plugin.json`
(For a plugin. An addin's manifest is under "Addins" below.)

| field | meaning |
|---|---|
| `schema` | `1` |
| `id` | catalog id, `[a-z0-9]+(-[a-z0-9]+)*`; never changes |
| `name`, `manufacturer` | as in the plugin list entry |
| `version` | `X.Y.Z`; X bumps when parameter indices change |
| `param_compat` | equals X: a bump means saved projects change |
| `kind` | `instrument` or `effect` |
| `uid` | VST uid (hex), same as `plugin-meta.xml`; never changes |
| `layout` | `"portable"` (the plugin folder). Absent in releases of the old layout |
| `vst2` | `true` when the plugin folder has a `plugin.json` (Akai's folder format, read by MPC OS 3.10.1 and later from `<drive>/VST2 Plugins/<Manufacturer> - VST - <Name>/`). `release.py` writes both from the plugin-list entry: `name`, `manufacturer`, `uid` (`"0x"` + the 8 hex digits), `kind`, `category`, `numInputs`, `numOutputs`, `version`, and `file32` (Gen1) or `file64` (Gen2) naming the `.so` at the folder root, so the folder works unchanged from a Synths folder (older firmware, `install.sh`) and from `VST2 Plugins`. `catalog_check.py` checks the file against the manifest (folder name, uid, `file32`/`file64`, `numOutputs` > 0); a release without one is listed with a warning (older releases are converted when the catalog is built). |
| `so` | library file name |
| `skin`, `folder` | skin folder name; the plugin folder in the zip, `portable/<skin>` |
| `extras` | data shipped next to the `.so`, relative to the plugin folder |
| `user_data` | list of folders inside the plugin folder that hold the user's own files; the installer keeps them (and moves them in from `/sdcard/vst` for an old-layout install) |
| `retire` | list of old plugin folders (`<vendor> - VST - <name>`) a renamed plugin replaces; the installer removes each one that holds this plugin's id in its `mpc-plugin.json`, moving its `user_data` files into the new folder first (`release.py --retire`) |
| `user_files` | optional. The user's own files the plugin needs but a release cannot carry (a synth's ROMs): a list of folders, each `{path, label, description?, hint?, rules}`. `path` must be inside a `user_data` folder (so an upgrade keeps what was uploaded). Each rule says what a good file is: `label`, `ext` (e.g. `[".bin"]`), `size` or `size_min`/`size_max`, `header` (the file starts with this text) or `header_hex` (with these bytes, e.g. `"c0de"`), `signature` (it contains it) with `versions` (`[{prefix, label}]`: the text in the next `[...]` after the signature picks the label, first prefix match wins), and `unverified` + `note` for a kind whose content cannot be checked (it is listed as "looks right" and the plugin has the last word). For a plugin that loads files by name: `save_as` (the name the plugin loads; an upload is saved under it whatever it is called on the computer, and a file already in the folder passes only under that name), `names` (the only names the rule accepts, for kinds of the same size the plugin tells apart by name) and `name_contains` (text the name must contain). Given to `release.py` as `--user-files <json>`; `catalog_check.py` validates it (`tools/user_files.py`). The desktop installer's "Your ROMs and files" step checks each file with these rules before copying it into `<plugin folder>/<path>/` on the device, and lists what is there with the same checks. |
| `arch` | ELF machine of the `.so`; the catalog accepts `armv7` (Gen1 and the Force, 32-bit) or `aarch64` (Gen2, 64-bit; `ARCHES` in `tools/catalog_check.py`, docs/GEN2.md), and the `.so` must be an ELF of that kind |
| `max_glibc` | highest `GLIBC_x.y` symbol version needed. Up to 2.32 (MPC OS 2.x) it can be 2.x-compatible; above that and up to 2.36 it is listed as MPC OS 3.x only (a warning); above 2.36 is an error (MPC OS 3.x has 2.39, the catalog toolchain 2.36). `aarch64` builds run MPC OS 3.x only, so their ceiling is 2.39 (`MAX_GLIBC_GEN2`) |
| `os_compat` | `["2.x", "3.x"]` or `["3.x"]`: the MPC OS generations the plugin works on. `release.py` computes it (`tools/skin_compat.py`); a developer may narrow `["2.x", "3.x"]` to `["3.x"]` by hand, never widen it |
| `about`, `requires` | one-line description; extra requirements |
| `depends`, `conflicts` | optional: the other catalog plugins this version needs, and the ones it must not be installed with ("Dependencies" below). Written only when the release passes `--depends` / `--conflicts` |
| `source_repo`, `license` | `owner/name` on GitHub; SPDX id. **Required for the catalog** |
| `cpu` | `{p99_pct, max_pct, verdict}` from `tools/bench.sh -j`, or null |

## Validator rules (`catalog_check.py`)
Errors (exit 1): unsafe paths; missing required file; manifest missing a field or wrong schema; bad id/version;
`param_compat` != major; arch neither armv7 nor aarch64; GLIBC above 2.36 (above 2.39 for aarch64; 2.33 to 2.36 on armv7 only warns, and the version is listed as MPC OS 3.x only); `.so` not ELF, or not the manifest's `arch`; a file missing from or wrong in `SHA256SUMS`;
a plugin folder (`portable/<skin>/`) that is missing `version.xml`, `Plugin Skins/TUI.json`, `plugin-meta.xml`, the `.so` or
an extra; a `plugin-meta.xml` whose `file=` is not `%payload-path%/<skin>/<so>` as written (an XML-escaped folder name such as `L&#x27;Cronx` fails) or whose `uid`/`name` disagree with the manifest;
an `os_compat` that is not `["2.x","3.x"]` or `["3.x"]`, or that claims 2.x when the check below does not confirm it;
a skin `version.xml` whose `<uiversion>` is above `0.1.0.0` (MPC refuses to load it; no `<uiversion>` is fine; the builder checks
a release's own SDK zip the same way);
an unknown `layout`; with `--catalog`, no `source_repo` or `license`; with `--expect-id/--expect-repo`, a registry mismatch.
Zips of the old layout (no `layout` field) are checked against their own rules (`payload/`, `plugin.xml`). `catalog_check.py` warns for each one ("old layout"); with `--require-portable` it is an error. The builder reports a problem (and `catalog_issues.py` opens an issue) when a plugin's **newest stable** release is of the old layout; older versions stay silent history. A PR that adds or changes a registry entry runs `catalog_build.py --require-portable <ids>`, so a new listing must already release the portable folder. The plugins those entries depend on are built
too, so the dependency check sees them, but only the named entries are judged (2026-10-31: before this, every dependent's PR failed with its
host "not in the catalog").

**MPC OS compatibility (`tools/skin_compat.py`, docs/OS2_SKINS.md).** The checker works out `os_compat` itself, for every version, so releases
made before the field existed are classified too. A version is `2.x` and `3.x` when the `.so` needs glibc 2.32 or less and every
object in `Plugin Skins/TUI.json` and `Q-Links.json` has a version, with fields, that the stock skins of MPC OS 2.15.1 use (the table is
`tools/skin_roles_2x.json`: version numbers and field names only, rebuilt with `skin_compat.py build <stock Synths folder>`); otherwise it
is `3.x` and the record carries `os_compat_why`, up to five short reasons ("TUI:tabs[] version 3 (2.15.1 uses 1)"). This is a check against
one 2.x version's own skins, not a test on a 2.x unit: the site and installer should say so, and show a plain "2.x" only for versions
with a 2.x device test in `tested.json`. Add-ons have no skin and carry no `os_compat`.
Warnings (need a human look): `install.sh`/`uninstall.sh`/`plugin_list.awk` differ from the repo's current template
(regenerated from the manifest and compared; not done for old-layout zips), `max_glibc` not recorded.

## Registry entry: `plugins/<id>.json` (catalog repo)
```json
{ "id": "my-synth", "name": "My Synth", "author": "Someone", "repo": "someone/my-synth-vst",
  "kind": "instrument", "license": "MIT", "summary": "One line.",
  "style": "polysynth", "tags": ["analog", "pads"], "source_available": false,
  "screenshot": "optional https URL", "youtube": "optional https://youtu.be/... link", "asset_pattern": "*-mpc-armv7.zip" }
```
`tip` (optional) is an https tip-jar link (ko-fi.com, buymeacoffee.com, github.com/sponsors, patreon.com, liberapay.com, paypal.me, opencollective.com); `catalog.json` copies it and the popup shows a Tip button. `youtube` (optional) is a `youtube.com` or `youtu.be` https link (a video or playlist, at most 200 characters, no spaces); `catalog.json` copies it
to the plugin item and the catalog page's popup shows a Video button next to Copy link. `style` (one of the fixed styles for the entry's kind in `catalog/styles.json`, refused otherwise; an instrument with `role: "midi"` takes the MIDI styles) and `tags` (2 to 8 from the vocabulary in `catalog/tags.json`, never the entry's own kind or style; since 2026-12-07) are required and drive the site filters. `role` is optional, `"midi"` only, and only on an `instrument`: the plugin is a MIDI generator or sequencer that plays other tracks (or outboard gear) rather than making its own sound; the catalog page and the installer list it under their MIDI tab instead of Instruments. A synth with a built-in arpeggiator is not `midi`. `source_available: true` is required
when `license` is not on the open-source list; the site shows a "Restricted use" badge.
No version fields: they are read from the releases (or, for `build-yourself`, the git tags). `id` must equal the manifest `id`, `repo` the manifest
`source_repo`. Stable releases are GitHub releases that are not prereleases; prereleases form the beta channel.
`depends` and `conflicts` (optional, release entries only) are the fallback for releases whose manifest has no such key: a maintainer can
declare a dependency the author's zips don't, without a new release ("Dependencies" below).
`previous_repos` is optional: a list of other `owner/name` repos that hold this plugin's older releases (a plugin that moved repo). Their releases are read too (each checked against the repo its manifest names), so the version history and the download count carry over; a tag already in `repo` wins. Works for me reports and likes are keyed by `id`, so they carry over anyway.
`collection` is optional: the id of a `collections/<id>.json` with the same `repo`, or one of its `repos` (below).

### Collections: `collections/<id>.json` (2026-11-02, live)
```json
{ "id": "my-pack", "title": "My Pack", "author": "Someone", "repo": "someone/my-pack",
  "summary": "One line about the set.", "screenshot": "optional https URL" }
```
Several entries from one repo shown as one card. A member entry sets `"collection": "my-pack"`; nothing else about it changes (own
release, versions, checks, tier, uid and download). Rules (`catalog_build.py`): the file exists and is named `<id>.json`, every member's `repo`
equals the collection's, at least 2 members, `summary` at most 350 characters, no other fields. More than 5 entries sharing a `repo` and
`author` without a `collection` is a registry error (per author, so a repo hosting ports credited to different authors is not forced
into one).

`repos` is optional (2026-11-14, offline): a suite kept in several repos by one author, `["owner/name", ...]`, none repeated and not
the collection's own `repo`. A member's `repo` may then be the collection's `repo` or one of `repos`, and a member from `repos` must
have the collection's `author`. `repo` stays the suite's home for the Source link and need not hold a member.

### Build-yourself entries
For a plugin that cannot publish a zip because the build embeds the user's own firmware. Schema 1 is unchanged: the
fields below are additive and `distribution` defaults to `"release"`, so existing entries and readers are unaffected.
```json
{ "id": "monomodule", "name": "Monomodule One + FX", "author": "sd88me", "repo": "sd88me/mpc-vst-monomodule",
  "kind": "instrument", "license": "AGPL-3.0-only", "summary": "...",
  "distribution": "build-yourself",
  "requires_user_files": [ { "name": "Monomachine OS 1.32B .syx", "description": "Your own copy of the OS file." } ],
  "build": { "command": "release/release.sh <Monomachine OS 1.32B .syx> [-d <device-ip>]", "script": "release/release.sh",
             "docs_url": "https://github.com/sd88me/mpc-vst-monomodule/blob/{tag}/README.md#install", "needs": ["Docker"] },
  "components": [ { "id": "monomodule-one", "name": "Monomodule One", "kind": "instrument", "uid": "MnmO" },
                  { "id": "monomodule-fx", "name": "Monomodule FX", "kind": "effect", "uid": "MnmF" } ] }
```
| field | rules |
|---|---|
| `distribution` | `release` (default) or `build-yourself` |
| `license` | an open SPDX id from the list in `tools/catalog_build.py`; `source_available` is rejected |
| `requires_user_files` | required, non-empty: `{name, description}` each |
| `build.command` | required; shown verbatim and must contain `build.script` |
| `build.builds` | optional: the builds the script makes, `["armv7"]` (default), `["armv7", "aarch64"]` or `["aarch64"]`. `aarch64` sets `gen2` on every listed version (`gen2_only` when `armv7` is absent), so a Gen2 `tested.json` entry counts and the bar asks for the generation still missing; without it only Gen1 tests count |
| `build.script` | required; a path inside the repo (no leading `/`, no `..`); a tag without it is not listed |
| `build.docs_url` | required, `https://`; `{tag}` is replaced by the shown version's tag (`HEAD` if none) |
| `build.needs` | optional list of strings (tools the build needs) |
| `components` | optional non-empty list of `{id, name, kind, uid?}`; ids are unique across the whole registry; `uid` is the four characters from `vst.json` |
| `asset_pattern` | not allowed |

`requires_user_files`, `build` and `components` are rejected on a `release` entry.

Versions are the repo's `vX.Y.Z` git tags (a leading `v` is optional; other tags are ignored). A tag is listed only if
`build.script` exists at it. An older tag without the script is skipped quietly (tags are never moved, so it could not
be fixed); only the newest tag missing it is reported. Builder checks and reports in `problems.json`: repo unreadable,
no valid tag, script missing at the newest tag, and (loudly, `LICENCE RISK`) a GitHub release with a `*-mpc-armv7.zip` asset. A tag without a root
`LICENSE`/`COPYING` file gets a version warning. There is no zip, so no `catalog_check.py`, sha256 or size.

## Closed-source entry: `closed/<id>.json` and `catalog-closed.json` (2026-12-12, offline: unit tests)
The entry is a registry entry with `"source": "closed"`, a `LicenseRef-...` licence, `"min_os": "3.10.1"` and `kind` `instrument`
or `effect` (rules and how to submit: `CATALOG.md`, "Free closed-source plugins"). Its optional `asset_pattern` names its Akai SDK
zip (it must end in `-mpc-sdk.zip`) and is required on every closed entry of a repo that several closed entries share (2026-12-16).
`catalog-closed.json` sits beside `catalog.json`
and has the same shape (`schema`, `generated`, `attribution`, `bar`, `plugins`; no `collections`). Differences:
- every plugin has `"source": "closed"`, and so does the `mpc-plugin.json` inside each converted zip (`release.py --closed-source`),
  which is how a client recognises one that is installed;
- every version has `flags`: a list, possibly empty, of `"network"`, `"runs programs"`, `"loads code at runtime"` and
  `"changes the system"` (in `catalog.json`, `flags` is only present when something was found, and is a per-file object).

Clients that show no "Closed source" mark and no install warning must not read it. `catalog.json`, `catalog.tsv` and `feed.xml`
never carry these plugins.

## `catalog.json` (generated)
`{"schema": 1, "generated": <ISO time>, "attribution": {"source", "url", "license", "license_url", "text"}, "plugins": [ <registry fields> + "versions": [ <record>, ... ], "latest",
"latest_beta", "downloads", "updated", "tier", "verified_on", "bar_missing", "featured", "maintenance"? ]}`, versions
newest first. `attribution` (2026-11-23) is the credit line and licence of the compilation (`catalog/LICENSE-DATA.md`); readers ignore it, and
installers and managers are unaffected. `feed.xml` and the per-plugin feeds carry the same text in `<rights>`. A record is what `catalog_check.py --json` prints (`version`, `size`, `sha256` of the zip,
`param_compat`, `max_glibc`, `os_compat`, `os_compat_why`, `cpu`, `defer`, `requires`, `manifest`, and for an addin `hooks`) plus `url`, `date`, `channel` (`stable`|`beta`), `notes`, `yanked`
and `tested` (`[{device, firmware, date}]`), added by the builder; `repaired` (`{url, reason}`, optional, 2026-12-19) means `url`/`sha256` are the
catalog's repaired copy of the author's zip at `repaired.url` (docs/CATALOG.md): clients treat it like any other version. `tier` is `verified`|`listed`|`experimental`; `verified_on`
(`[]`, or `gen1`, `gen2` and/or `sample`) says which devices the newest stable release was tested on: a `tested` device naming the MPC
Sample is `sample` and one naming Gen2 is `gen2` (both only on a version with an aarch64 build), any other is `gen1`. `devices` (optional,
from the registry) lists the only devices the plugin is for (`"mpc-sample"`); clients must not offer it on others. `min_os` (optional,
from the registry, only `"3.10.1"`): the author supports only that MPC OS and later; clients should not offer it on older MPC OS (an
old client that ignores it installs it the old way). On an entry whose `devices` is exactly `["mpc-sample"]` it is instead the oldest MPC
Sample firmware (`"1.3"` or `"1.4"`, the Sample's own numbering, not MPC OS 3.x; 2026-12-03); a client that can read the Sample's firmware
version should not offer it on older firmware, and one that cannot ignores the field. Readers must treat a missing `verified_on` on a verified plugin as `["gen1"]`. `maintenance` (optional, 2026-11-09; absent when the
repo could not be read): `{archived, open_issues, unanswered, oldest_unanswered?}`, from the repo's open issues (pull requests left
out); `unanswered` counts issues waiting more than 60 days with no comment, not opened by the repo owner. Informational: it never
changes `tier` (docs/CATALOG_QUALITY.md step 5).
A version may also carry `assets.aarch64` and `gen2: true` (a Gen2 build beside the armv7 zip, docs/GEN2.md). **Gen2 only:** an entry whose `asset_pattern` names the
aarch64 zip and no armv7 one (`"*-mpc-aarch64.zip"`) lists that zip alone: `assets: {aarch64: {...}}`, `gen2: true`, `gen2_only: true`, and `url`/`sha256`/`size` are the
aarch64 zip (a reader that knows no `gen2_only` still parses it); in `catalog.tsv` the size, sha256 and url columns are `-`. A client on a Gen1 device or a Force must not offer a
`gen2_only` version. The zip's manifest `arch` must be `aarch64`.
**MPC OS 3.10.1 (Akai's plugin folder format, added 2026-11-03, offline).** `vst2: {folder}` when every build's portable folder has a
`plugin.json` naming a `.so` inside it (that folder copies straight into `VST2 Plugins`); `assets.sdk: {url, size, sha256}` when the release also has a `*-mpc-sdk.zip` (`tools/sdk_zip.py`: one folder
for every MPC) that holds exactly the `vst2.folder` with the binaries its `plugin.json` names (a bad one is a warning, not listed). Clients that
read `assets` by `armv7`/`aarch64` are unaffected: checked with `tools/compat/run.sh` against Plugin Manager 0.2.0/0.2.5/1.0.0 and
installers 0.5.5/1.1.2/2.0.0, all showing the same as without these fields. These fields only drive the site's "MPC OS 3.10.1 or later"
entry in the card's Download menu (for copying by hand): the Plugin Manager 1.0 installs every plugin on 3.10.1 whatever its zip holds (it writes the `plugin.json`),
so the site shows no per-plugin "3.10.1" badge. Whether a plugin was tried on 3.10.1 is in its `tested` entries and Works for me reports.
`defer` is true when the zip's `install.sh` understands `-n` (the caller stops and starts MPC), false for an older installer that restarts MPC by
itself; batch installers (the desktop app, `mpc-store.sh`) run such a zip separately and use the flag to say how often MPC will restart.
`requires` (2026-10-26) is the manifest's one line of extra requirements, trimmed (`""` when none): ROMs, a network connection, another
plugin in the same project. The site shows it as a "Needs" row and both installers print it before installing. Older catalogs have it only
in `manifest.requires`; readers fall back to that.
**Addins that may break each other (2026-10-26):** an addin's record has `hooks`, the functions its `so` defines (global or weak functions
in its dynamic symbol table, less `_init`/`_fini` and a bundled C/C++ runtime's names, `catalog_check.RUNTIME_PREFIXES`; data and its helper programs
don't count; 2026-10-31), and `chains`, true when that library looks like it passes a hooked call on (it imports `dlsym` or `dlvsym`, and doesn't
both import `dlopen` and contain `libasound.so`; a record without it counts as true). A version with a Gen2 zip has both builds' hooks, and chains
only when both builds do (2026-10-31).
Each addin plugin gets `shares_hooks: [{id, name, symbols, unchained}]`: the other addins whose newest version (stable, else beta) defines some of the
same names, listed only when at least one of the two doesn't chain (`unchained`, their ids). The builder writes the same pairs to `overlaps.json`
(`[{ids: [a, b], versions: [va, vb], symbols, unchained}]`). In `LD_PRELOAD` the first definition wins, so such a pair may stop one of them
working. It is information, never a rejection: the site shows it on the card, `mpc-store.sh` and the desktop app warn when the other addin is
installed or chosen too, and `catalog_issues.py` opens one issue per pair and set of functions.

### Dependencies (2026-10-26)
A version may need another catalog plugin (an Out or Tap that only works with its host plugin), or be unable to live beside one.

- **Syntax** (`tools/deps.py`, the one parser): a dependency is a catalog id with optional rules, joined by commas, all of which must hold:
  `tr-mpc`, `incipience>=1.0.0`, `percolator>=2.0.0,<3.0.0`, `tr-mpc=1.2.0`, or `machinemodule-gen2=same` (the declaring version's own version;
  `same` stands alone after `=`). Operators: `>=`, `<=`, `>`, `<`, `=`. A conflict is a bare catalog id; either side declaring it counts.
  An id is listed once, never as both a dependency and a conflict, and never the plugin's own.
- **Where they come from:** the manifest's `depends` / `conflicts` (`release.py` / `release_addin.py --depends ... --conflicts ...`) when the key is
  there, else the registry entry's. `catalog_check.py` and `catalog_build.py --check-registry` reject bad specs.
- **In `catalog.json`:** each version record has `depends: [{id, rules: [[op, X.Y.Z], ...], pick: {armv7, aarch64}}]` (`same` resolved) and
  `conflicts: [ids]`. `pick` is the newest listed version of the dependency that meets the rules and has a build for that device generation
  (`null` when none).
- **Hiding:** a version is listed for a device generation only when every dependency has a listed, unyanked version that meets the rules and has
  that generation's build; a stable version needs a stable one. The builder repeats this until nothing changes (hiding one version can hide
  what depends on it). A version that loses its Gen2 build loses `assets.aarch64` and `gen2`; one that loses its Gen1 build becomes `gen2_only`;
  one that loses both is dropped. Each hidden build is a problem the builder reports (`catalog_issues.py` opens an issue).
- **Installers** (`mpc-store.sh`, the desktop app, the same rules): a batch's plugins with no build for the device are skipped first
  (`mpc-store.sh`; the app doesn't offer them), then it gains each missing dependency at its `pick`, or the update of an
  installed one that is too old, with the reason shown. They refuse, with nothing changed, unless forced (`mpc-store.sh --force`, the app's
  "Install anyway" / "Remove anyway"): a dependency with no build for the device, one that would have to go back to an older version, a batch
  that doesn't fit what it needs, an install that breaks an installed plugin's dependency (when a newer version of that plugin fits, it is
  updated instead), a dependency update or such an update that is a major change (`param_compat`; `mpc-store.sh --major` allows it, as for
  `update`; 2026-10-31), a conflict either way, and removing a plugin that an installed one needs. An installed plugin whose version wasn't
  recorded is left as it is, but still counts as installed for conflicts and for what it needs (2026-10-31: both installers).

Every plugin also has `distribution`. For `build-yourself` plugins the record carries the entry's `requires_user_files`,
`build` and `components`, and each version is `{version, tag, date, channel: "stable", source_url, yanked, downloads: 0,
warnings, tested, notes: ""}`: no `url`, `size`, `sha256`, `param_compat` or `manifest`. Readers must treat those
keys as absent for such entries (an installer must skip them: there is nothing to download).

`collections` (2026-11-02, live; absent when there are none): `[{id, title, author, repo, repos?, summary, screenshot?, members, kinds, tier,
verified_on, downloads, updated, added}]`. `members` are plugin ids (by name), `kinds` a count per `kind`, `tier` the best member tier,
`verified_on` the generations of its verified members, `downloads` the members' total, `updated` the newest member update and `added` the
oldest member's. A member plugin carries `collection` (the id). The plugins themselves stay in `plugins` unchanged, so installers and
`catalog.tsv` need nothing new; only the site groups them.

## Addins (`kind: "addin"`)

On the catalog site the Addins shelf holds every addition to MPC OS, of three types: **Preload** (these entries), **Script** (`kind: "script"` in `catalog/controllers.json`, below) and **Device patch** (`catalog/patches.json`, "Device patches"). The data stays in its own files; the site works out the type from where the entry lives. Each card says how it runs: "Preloaded library, runs as root" for these entries, "MPC script, Lua only, sandboxed" for a script.
An addin is a library MPC preloads (`docs/ADDINS.md`), released with `tools/release_addin.py`. Schema 1 is unchanged; an addin's
zip uses `layout: "addin"`:

- **Zip:** `<Name>-<X.Y.Z>-mpc-armv7.zip`, one top folder holding exactly `mpc-plugin.json`, `install.sh`, `uninstall.sh`,
  `addin-lib.sh` (from `tools/release/addin`), `addin.manifest`, `INSTALL.md`, `SHA256SUMS`, the `.so` and the settings and data
  files the manifest names. No sub folders, nothing else.
- **`mpc-plugin.json`:** `schema`, `id`, `name`, `version`, `param_compat` (the major version), `kind: "addin"`, `layout: "addin"`,
  `so`, `conf` (the settings file or null), `files` (the other files), `user_data` (`[conf]`), `arch`, `max_glibc`, `about`,
  `requires`, `source_repo`, `license`, `cpu: null`. No `uid`, `skin` or `folder`.
- **Validator:** the plugin rules that apply (paths, checksums, id, version, glibc, `--catalog` fields, registry match), plus:
  `addin.manifest` is only plain assignments of the known `ADDIN_*` keys and agrees with `mpc-plugin.json` (id, name, so, conf,
  files, version); `ADDIN_NETWORK` and `ADDIN_LOGIN` are empty, `0` or `1`; `ADDIN_WEB_PORT` is 1-65535;
  `ADDIN_WEB_PORT_SETTING` (letters, digits, `_ . -`, and an `ADDIN_CONF`) and `ADDIN_WEB_PATH` (`/seg/…/`, no `.` or `..` segments) need
  `ADDIN_WEB_PORT` (`docs/ADDINS.md`, "Declaring a web page"); `release_addin.py` refuses the same; the `.so` is a 32-bit ARM ELF; nothing else is in the package. A changed installer is a warning, as for plugins.
  `defer` is true for the installer (it understands `-n`).
- **Registry:** `"kind": "addin"` on a release entry (never `build-yourself`); the builder refuses a release whose zip is an addin
  under a plugin entry, or the reverse.
- **`catalog.tsv` columns** (tab separated, `-` when empty; clients read the ones they know and ignore extra ones): `plugin`, `id`, `version`, `latest`
  (1 for the newest stable), `kind`, `name`, `skin`, `uid`, `param_compat`, `size`, `sha256`, `url`, `user_data` (comma list), `defer` (1 when the
  installer understands `-n`), `os_compat` (`2.x,3.x`, `3.x` or `-`), `max_glibc` (the newest glibc the library needs, or `-`), `size64`, `sha256_64`,
  `url64` (the Gen2 zip), `requires` (the version's `requires`), `shares_hooks` (comma list of the addin ids in `shares_hooks`, 2026-10-26), `depends` (`id:rules:pick:pick64`
  joined by `;`, rules as `>=1.0.0,<2.0.0` or `*` for any version, a missing pick `-`), `conflicts` (comma list of ids) and `devices` (comma list
  of the only devices it is for, `mpc-sample`, or `-` for every MPC; 2026-11-05) and `min_os` (`3.10.1` or `-`; 2026-11-13; `1.3` or `1.4` on a Sample-only entry, 2026-12-03). `mpc-store.sh` and the
  desktop app use `os_compat` and `max_glibc` to warn about a plugin that will not load on the device (it needs a newer glibc than the device has) or is 3.x only on
  a device that looks like MPC OS 2.x (glibc below 2.34); they warn and never block.
- **`catalog.tsv`, addins:** `skin` and `uid` are `-`. `mpc-store.sh` installs an addin to `/data/mpc-addins/<id>` and reads the installed
  version from the folder's `addin.manifest` (`ADDIN_VERSION`), not from `.mpc-store`.

- **Share pages, `p/<id>.html`** (MPC scripts too, and device patches as `p/patch-<id>.html`, from `tools/catalog_browse.py --main`, without a feed)**:** `catalog_site.py` writes one small page per plugin id (ids that are lowercase words joined by hyphens) next to
  `index.html`. It carries the card's Open Graph and Twitter tags (title, summary, https screenshot) because link previews read neither the
  `#p=<id>` hash nor scripts, then sends a browser on to `index.html#p=<id>` by script (not a meta refresh: Facebook's crawler would follow it).
  The catalog page's popup, "Copy link" button and card links point at these pages. Not part of `catalog.json`, `catalog.tsv` or any installer.

## Controller scripts with a helper (`catalog/devices/<id>.json` and `catalog-devices.json`) (2026-12-26, offline: unit tests)
Controller scripts with the programs they start, in one folder of MPC's `Devices` folder (`docs/ADDINS.md`, "Controller scripts with a program"),
released with `tools/release_devices.py`. Schema 1 is unchanged; the zip uses `layout: "devices"`:

- **Zip:** `<folder>-<X.Y.Z>-mpc-armv7.zip` or `-mpc-aarch64.zip`, one top folder holding exactly `mpc-plugin.json`, `install.sh`, `uninstall.sh`,
  `devices-lib.sh` (from `tools/release/devices`), `INSTALL.md`, `SHA256SUMS` and `<folder>/`, which has no sub-folders and no links.
- **`mpc-plugin.json`:** `schema`, `id`, `name`, `version`, `param_compat`, `kind: "addin"`, `layout: "devices"`, `folder`, `scripts` (the `.lua` names
  without `.lua`), `native` (every ELF file), `files` (everything in the folder), `arch`, `max_glibc` (the highest of the native files), `min_os`
  (`3.11`), `about`, `requires`, `source_repo`, `license`. Not allowed: `so`, `conf`, `depends`, `conflicts`. One key per line, because `install.sh`
  reads it with `sed`.
- **Validator:** the rules that apply to every zip, plus: the three lists match the folder; each `.lua` is readable source and is named by one `.ini`
  that has `device`, `script` and `scriptVersion` and no `checksum`; every ELF file is for `arch` and dynamically linked; file names are plain, not
  the installer's own, and differ in more than upper and lower case; no compiled Lua. A `#!` script counts as "runs programs", since its calls can't
  be read from a symbol table, and a program that only loads code at runtime is flagged too. A changed installer is a warning.
- **Registry entry:** the fields of an addin entry, plus:

| field | rules |
|---|---|
| `layout` | `"devices"`; refused in `catalog/plugins/` |
| `min_os` | `"3.11"` |
| `folder` | the folder in `Devices`; a release that installs another is refused |
| `scripts` | the script names; a release with one that is not listed is refused |
| `builds` | optional: `["armv7"]` (the default) or `["armv7", "aarch64"]`. An aarch64 zip on a release is listed only with the second |
| `asset_pattern` | optional; ends in `-mpc-armv7.zip` |
| `controller` | optional; `false` when the script maps no MIDI controller (Step Lock): the site then shows it under Addins, Script, not on the Controllers shelf |

  Not allowed: `source`, `depends`, `conflicts`, `collection`, `devices`, `role`, build-yourself fields. The id, repo, folder and script names must
  be free: `catalog_build.py --check-registry` compares them with `catalog/plugins/`, `catalog/closed/`, `catalog/controllers.json` and the other
  scripts with a helper (folder and script names in upper or lower case).
- **`catalog-devices.json`** sits beside `catalog.json` and has the same shape as `catalog-closed.json`. Each item also has `layout`, `folder`, `scripts` and
  `min_os`. Checksums, `flags_reviewed`, `tested.json`, `yanked.json`, `added.json` and the failing-release issue work as for a plugin. `catalog.json`,
  `catalog.tsv` and `feed.xml` never carry these addins. A client reads the file only if it installs with the zip's own `install.sh`; it must not
  treat the zip as a preloaded addin. It should list them with the controller scripts, say which ones start a program (`flags` has `runs programs`, or
  `native` in the manifest names a file that isn't a `.so`) or load a library, and ask before it installs one.

## Companion apps (`catalog/apps.json`)
Desktop and phone apps that work with a standalone MPC but are not plugins. Not part of `catalog.json`, `catalog.tsv` or any installer: the site
shows them on its Companion apps tab (named Desktop apps until 2026-12-19), and `apps.json` is published next to `catalog.json`. Checked by `tools/app_check.py` (the site build
refuses an invalid file). `{"schema": 1, "apps": [...]}`, each app:

| field | |
|---|---|
| `id`, `title`, `summary`, `author`, `license`, `repo` | required; `id` is lowercase words joined by hyphens, `repo` is `owner/name` |
| `release` | required https URL of the release page |
| `platforms` | required, from `macos`, `windows`, `linux`, `android`, `ios` (`android` and `ios`: a phone or tablet app, 2026-12-19) |
| `release` | https URL of the release page; optional when `assets` is given (then set from the release) |
| `assets` | optional rules `{platform, label, pattern}` (`pattern` is an fnmatch over asset names); `tools/app_resolve.py` reads them against the newest stable release (no drafts or prereleases) and fills `downloads`, `version` and `release` |
| `downloads` | optional list of `{platform, label, url, sha256}`, `platform` one of the app's, `url` https, `sha256` 64 lowercase hex. Written by `app_resolve.py`; when there are no `assets`, or the release can't be read, the pinned list in the file is used |
| `version`, `needs` (list), `tested` (`{device, os}`) | optional, shown on the card |
| `screenshot` | optional https URL of a picture for the card (as a plugin's `screenshot`: 1280×628, the plugin area's shape, fits best; the card shows it at 2:1) |

`tools/app_resolve.py` runs in the Catalog build workflow (nightly, on pushes to `main` touching the catalog, and by hand) and writes `catalog/dist/apps.json`, which `catalog_site.py` prefers over `catalog/apps.json`. The sha256 is the asset's GitHub `digest`, else its line in a `SHA256SUMS` asset of the same release; an asset with neither is left out and reported. A failed read keeps the pinned `downloads`, so a bad night does not blank a card. A new release therefore appears on the next build, with no PR to this repo.

## Controller scripts (`catalog/controllers.json`) (2026-12-22, offline: unit tests; no site tab yet)
MIDI controller scripts, and Lua scripts that are not MIDI controller mappings, for the standalone MPCs and Force on MPC OS 3.11 and later (Akai's scripting interface: a `.ini` file and the sandboxed
Lua script it names). A section of its own, not plugins and not the Apps shelf: `{"schema": 1, "controllers": [...]}`, published next to
`catalog.json`, checked by `tools/controllers_check.py` (CI), pinned by hand like the Apps shelf (a new release is a PR, so a maintainer sees each).

| field | |
|---|---|
| `id`, `title`, `summary`, `author`, `license`, `repo`, `release`, `version` | required, as for the Apps shelf |
| `kind` | optional: `"controller"` (default) gives MPC a MIDI controller mapping (shown on the site's Controllers shelf); `"script"` is a Lua-only device script that is not a MIDI controller mapping (a workflow or utility script that works inside a project, with no controller hardware) and needs no `works_with` and no `controller` in its `tested` reports. The site shows it under Script on the Addins shelf, not on the Controllers shelf. Everything else (zip, `install`, `tested`, `content`) is the same; the packager takes `--kind script` |
| `works_with` | required for `kind: "controller"`: the controllers it is for, named as its `.ini` `device` line names them (the Manager shows them and matches them to a connected port). Optional for `kind: "script"` (e.g. the `device` line of a script that adds a port); when given, a non-empty list of strings |
| `download` | required: `{url (https), sha256}` of the release zip, which holds one folder |
| `install` | required: `{"type": "controller", "folder": <the one folder in the zip>, "script": <the .lua name without .lua>, "min_os": "3.11"}`. The Manager copies the folder to `Devices/<folder>/` in `MPC Documents` (`Force Documents` on a Force) on the internal drive. `script` is unique across the list because MPC loads only one script of a base name |
| `tested` | required: a report from a real device for the listed version: `by`, `date`, `version`, `firmware` (the MPC OS), `device` (the MPC model), `controller` (the hardware used; `kind: "script"` entries may leave it out) and `covered` with `install`, `normal-use` and `uninstall` |
| `content` | `source_complete` and `no_manufacturer_branding` true |
| `screenshot`, `docs`, `models` | optional (`models`: the standalone models it was made for) |

The zip must hold exactly one folder with a `.ini` whose `[info]` has `device`, `script` and `scriptVersion`, and the `.lua` it names, and no
`checksum` line (that is for Akai's official scripts). The Manager checks the file names before it unpacks anything, as for launcher apps. A script
runs in MPC's sandboxed Lua (`base`, `string`, `table`, `math`: no files, network or programs), so there are no risk flags. One that loads a native library
(`package.loadlib`) belongs in `catalog/devices/` ("Controller scripts with a helper"). A `kind: "script"` entry is a Lua-only device script that does not map a MIDI controller (for example a workflow
script that copies a track's MIDI when MPC duplicates the track): same zip, same `install` block (`"type": "controller"`, so the Plugin Manager installs it into `Devices/` unchanged), but `works_with` is omitted
unless it names a device, and the `tested` report needs no `controller`. **What the person must know:**
MPC skips a script without a valid checksum unless the **UNVERIFIED CONTROLLER SCRIPTS** enhancement is on, and rescans only at start or when
that enhancement is turned off and on; the Manager says both after an install. Uninstall deletes the folder.

## Alternative OS (`catalog/device_apps.json`) (2026-11-22, offline: unit tests and a headless-browser check of the tab)
Standalone apps that replace the stock MPC app at boot, for the MPC Sample (issue #958) or for the standalone MPCs and Force. Not plugins,
not part of `catalog.json`, `catalog.tsv` or any installer. The site shows them on one tab that follows the device switch: **Apps**
(entries with `device` `mpc`) under MPC / Force, **MPC Sample OS** (`device` `mpc-sample`) under MPC Sample. `device_apps.json` is published
next to `catalog.json`. Checked by `tools/device_apps_check.py` (CI, and the site build refuses an invalid file). Pinned by hand: there is no
resolver, so a new release is a PR. `{"schema": 1, "systems": [...]}`, each system:

| field | |
|---|---|
| `device` | required: `mpc-sample` or `mpc` (the standalone MPCs and Force) |
| `models` | required for `mpc`, not allowed for `mpc-sample`: the models it runs on, from MPC Live, MPC Live II, MPC Live III, MPC One, MPC One+, MPC One G2, MPC X, MPC X SE, MPC Key 37, MPC Key 61, MPC Key G2, MPC XL, Force |
| `id`, `title`, `summary`, `author`, `license`, `repo`, `version` | required, as for companion apps |
| `release` | required https URL of the release page; `docs` (install/recovery guide) and `screenshot` optional https URLs |
| `download` | required `{url, sha256}`: the exact release zip |
| `stock_firmware` | required, non-empty `[{version, binary_hash}]`: the stock versions it starts on and the md5 or sha256 of the stock binary it checks before starting (like `mpc_md5` in `patches.json`) |
| `tested` | required device reports `[{by, date, version, firmware, covered}]`; `firmware` is one of `stock_firmware`, `device` (required for `mpc`) one of `models`, and at least one report for the listed `version` must cover all of `first-boot`, `normal-use`, `return-to-stock`, `uninstall` |
| `footprint` | required `{rootfs_writes: false, without_media: "stock", uninstall}`: runs from its card or drive and RAM, booting without it gives the stock device, `uninstall` says how (deleting one folder) |
| `boot_skip` | required: how to skip it at boot without pulling the card (the stock autorun prompt, or a documented button hold) |
| `user_data` | required `{changes_stock_data, writes_outside: [paths]}`: the stock app's projects and samples are untouched, and anything written outside its own folder is listed. `changes_stock_data` is `false` when it leaves MPC's settings alone too, or `true` when it changes named values in `MPC.settings`, each listed in `mpc_settings` (below) |
| `user_data.mpc_settings` | required with `changes_stock_data: true`, not allowed with `false`: `[{name, purpose}]`, every `MPC.settings` value it changes, `name` as in the file (`<VALUE name="...">`, e.g. `TUI.Screensaver.Timeout`), each once, `purpose` one line on why. It changes these and no other stock data (2026-12-26, issue #2046, offline: unit tests) |
| `mpc_settings_reviewed` | required with `mpc_settings`: `{by, date, settings}`, a maintainer's login and exactly the names listed. A new or changed name needs a new review. The card shows the list with a "Changes MPC settings" warning and who reviewed it |
| `content` | required `{source_complete, third_party_cleared, no_manufacturer_branding}`, all `true`: source for everything it runs (kernel modules included), no third-party banks, samples, ROMs or firmware without permission, no manufacturer branding (principle 6). The reviewer checks these against the zip |
| `bundled_plugins` | optional `[{id, version, sha256}]`: catalog plugins it ships, unchanged upstream release zips pinned by hash; `id` must exist in `catalog/plugins/` |
| `flags` | required `{root, kernel_modules, usb_gadget}` (booleans) and `network` (`[{port, auth, purpose}]`, `[]` for none) |
| `flags_reviewed` | required when any flag is set: `{by, date, flags}`, a maintainer's login and exactly the flags set. Shown on the card with the flags |

### Launcher apps: `"kind": "tool"` (2026-12-22, offline: unit tests of the checker, the build and the card)
An entry that runs beside the stock app instead of taking its place (the first is the Plugin Manager's own launcher app, MPC OS 3.11 and later),
set apart from an alternative OS (`"kind": "os"`, the default) because it replaces nothing. Same file, same tab, same pinned release and reviewed flags. The
differences, checked by `tools/device_apps_check.py`:

| field | |
|---|---|
| `kind` | `"tool"` |
| `install` | required: `{"type": "launcher", "folder": "<id>", "min_os": "3.11"}`. `download` is a zip holding exactly that one folder (with its `launcher.json`); the Plugin Manager checks the sha256, then copies the folder into `Launchers/` on the internal drive. `install.conflicts` (optional) lists add-in ids that must be removed first: the Plugin Manager refuses to install while `/data/mpc-addins/<id>` exists (an app that replaces an add-in, such as the Plugin Manager's own, would otherwise load two libraries). Only a tool has `install`: an alternative OS is listed and never installed |
| `uninstall` | required: how to remove it (deleting the folder from `Launchers/`, and anything else it installed) |
| `stock_firmware`, `boot_skip`, `footprint` | not allowed: they describe taking the stock app's place |
| `tested` | each report needs `by`, `date`, `version`, `firmware` (the MPC OS version tested, free text) and `device`; at least one for the listed `version` must cover `first-run`, `normal-use` and `uninstall` |
| `user_data`, `content`, `flags`, `flags_reviewed`, `mpc_settings_reviewed` | as for an alternative OS. A tool that installs anything outside its own folder (a library into the preload, a patch) lists it in `user_data.writes_outside` and sets the matching flags, which a maintainer reviews. A tool that changes MPC settings (an app that sets MPC's screen timeout, issue #2046) lists each in `user_data.mpc_settings`, which a maintainer reviews in `mpc_settings_reviewed` |

The site draws a tool as a "Launcher app" card (needs MPC OS x or later, tested on MPC OS y). The catalog and the site install nothing; the
Plugin Manager does, and only an entry with `install`.

## Other sources (`catalog/listings/<id>.json`) (2026-11-23, offline: unit tests and a headless-browser check)
Closed-source or paid plugins and launcher apps that their developers host and sell themselves: link-only cards on the site's Other sources section
(policy: `docs/POLICY.md`, "Other sources"). One file per listing, checked by `tools/catalog_listings.py` (also run by
`catalog_build.py --check-registry`). The build writes the entries, sorted by id, to `listings.json` next to `catalog.json`, and only when
there is at least one; `catalog.json` and `catalog.tsv` never carry a listing, and the old-address mirror (`catalog_mirror.py`) does not copy
`listings.json`. The site shows the section only when built with `catalog_site.py --other-sources` and there is a listing. Nothing is
fetched or resolved: a listing has no versions, zip or checksum. Unknown fields are refused.

| field | |
|---|---|
| `id`, `name`, `author`, `summary` | required, as for a registry entry (`id` a lowercase slug and the file name; `summary` at most 350 characters). `id` must not be a plugin in `catalog/plugins/` |
| `kind` | required: `instrument`, `effect` or `app` (a launcher app, 2026-12-30, offline; no addins). The card of an `app` says it runs as root and is not checked |
| `source` | required: `closed` or `source-available` (`open` is refused: that plugin belongs in the catalog proper) |
| `price` | required, at most 40 characters: `Free`, or as the developer prices it (`from $29`). A listing is paid unless the price is `Free` |
| `shop_url` | required https link: the page where people buy or download it |
| `support` | required for a paid listing: `{contact, response_days}`, an https link and 1 to 14 |
| `demo_url`, `homepage`, `screenshot` | optional https links (`screenshot` pinned, as for a registry entry) |
| `style`, `tags` | optional, lowercase slugs; tags at most 8, from `catalog/tags.json` as for a registry entry (no minimum) |
| `devices` | plugins only. Optional: `["mpc-sample"]` if the developer says it works on the MPC Sample. A developer claim, shown as one ("Developer says it works on"); MPC / Force leaves out a listing whose only device is the Sample |

## Portable paths (for engines)
Engines locate their data next to the `.so` (`wrapper/plugin_dir.h`, `MODULE_SUBDIR`), never at a fixed `/sdcard`.
The installers currently still install to the directory in the entry's `file=` and skins to `/sdcard/Synths`.
