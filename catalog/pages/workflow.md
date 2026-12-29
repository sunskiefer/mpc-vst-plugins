---
title: Release workflow
nav: Workflow
tile: false
order: 30
summary: The path from a working build to a tested, checksummed release, and how to get it listed in the catalog: plugins, controller scripts, launcher apps and alternative OSes.
---

Develop on your PC, test on the device once, and let a workflow package the zip people install. The order matters because the device is somebody's live setup.

This is the Open MPC part of the job. However a plugin is built (Akai's SDK or this repo's wrapper), the release workflow turns it into the zips the catalog, the Plugin Manager, the installer and the sticks use, for Gen1 and Gen2 and for MPC OS 3.9.1 as well as 3.10.1+, with checksums, a CPU rating and an SDK-format zip for copying by hand.

There are two routes through the same steps:

- **[With an AI agent](#with-an-ai-agent-recommended) (recommended).** A coding agent (Claude Code, Codex, Cursor, Copilot and the like) builds, tests, packages and drafts the catalog pull request, and stops at every step that touches your MPC or publishes anything. You stay in charge of what goes out.
- **[By hand](#by-hand).** Every command, for when you prefer to run it yourself or want to know what the agent is doing. It is also the reference the agent works from.

The device steps (the CPU check and the smoke test) are yours on either route. The device is somebody's live setup.

## With an AI agent (recommended)
This repo is set up for agents: its `CLAUDE.md`, `docs/PORTING.md`, `docs/RELEASING.md` and the `mpc-vst-plugin` skill describe the build, the checks and the rules, and the prompts below tell the agent to read them first. Use an agent you already trust with your code. It does the typing and the checking; it does not touch your MPC and it asks before it pushes, tags or opens anything.

**What the agent does:** builds the plugin, runs the host test, previews the skin, packages the zip, runs the same checks as the catalog, writes the catalog entry and drafts the pull request.

**What stays with you:** running the CPU check and the smoke test on your MPC (the agent gives you the commands and waits for the results), choosing what is published, and reading the pull request: your name, the summary and the screenshot are public.

### 1. Build and package a release
Open the agent in your plugin's folder or repo, fill in the lines at the top and paste:

```
I want to build and package a release of my MPC plugin for the Open MPC catalog.

My plugin: <path or you/your-plugin-repo>
Version: <1.0.0>
Repo to credit in the zip (--repo): <you/your-plugin-repo>
License (SPDX id, --license): <MIT>

Read these first, from https://github.com/open-mpc/mpc-vst-plugins (main):
CLAUDE.md, docs/PORTING.md, docs/RELEASING.md, docs/BENCH.md and
.claude/skills/mpc-vst-plugin/SKILL.md. Work from a checkout of that repo
(set MPC_VST to it) and use its tools; do not copy them into my project.

Do this, in order:

1. Build with tools/build_port.sh <vst.json>. Show me the output.
2. Run the host test (tools/test_port.sh <vst.json>). It must print PASSED.
3. Preview the skin offline (tools/studio.py preview) and show me every page.
4. STOP. Do not connect to my MPC. Give me the exact commands for the CPU
   check (tools/bench.sh, docs/BENCH.md) and the smoke test (load it on a
   track, play it, turn every page and Q-Link, save and reload a project,
   run uninstall.sh), and wait for me to tell you the results.
5. Package the zip with tools/release.py, with my version, --repo and
   --license and the bench result, then run tools/catalog_check.py <zip>
   --catalog and show me the output and the zip's SHA-256. Report any warning;
   do not fix one by guessing.
6. Ask me before you push, tag or publish anything. Prefer a draft GitHub
   release made by the vst-release.yml workflow, so the zip I tested is the
   zip people get.

Never include ROMs, firmware, samples or Akai's own skins, and never put my
secrets or tokens in a commit, a release or a pull request.
```

Run the commands it gives you on your MPC, tell it what happened, and publish the draft release yourself.

### 2. List it in the catalog
Once there is a **published GitHub release** with the zip, the agent can check it, write the entry file and open the pull request. Open the agent in a checkout of **your plugin's repo**, fill in the two lines at the top and paste:

```
I want to list my MPC plugin in the Open MPC catalog.

My plugin repo: <you/your-plugin-repo>
Catalog id (lowercase letters, digits, hyphens; never changes): <your-plugin>

Do this, in order, and stop to ask me before you push or open a pull request:

1. Read these first, from https://github.com/open-mpc/mpc-vst-plugins (main):
   catalog/README.md, docs/CATALOG_REVIEW.md, catalog/styles.json, and
   https://open-mpc.github.io/workflow.html#list-it-in-the-catalog
2. Check my repo meets the rules: public source, a root LICENSE file (tell me
   the SPDX id), and a published GitHub release with a *-mpc-armv7.zip built by
   tools/release.py or the vst-release.yml workflow with --repo and --license.
   If anything is missing, tell me what and stop. Do not build or upload a
   release without asking me.
3. Download the release zip, run tools/catalog_check.py <zip> --catalog from the
   current main of open-mpc/mpc-vst-plugins, and show me the output and the
   zip's SHA-256. Fix nothing by guessing: report any warning.
4. Fork open-mpc/mpc-vst-plugins and create a branch. Add ONE file,
   catalog/plugins/<id>.json, with: id, name, author (the name I want shown
   publicly: ask me), repo, kind (instrument or effect), license, a one-line
   summary, style (one value from catalog/styles.json for my kind) and 2 to 8
   tags from catalog/tags.json that describe it (not its kind or style). No versions or checksums: the catalog reads those from my
   releases.
5. The summary describes what the plugin sounds like or does, in plain ASCII,
   with no credit lines. It says up front if the plugin restarts MPC, needs
   root, writes outside its folder or works only on some MPC OS versions. It
   claims only testing I tell you I did. Ask me if unsure.
6. If I have a screenshot of the plugin's MPC screen committed to my repo, add
   "screenshot" as an https://raw.githubusercontent.com link pinned to a tag or
   commit, never a branch, and check that the file exists at that tag. Do not
   add a screenshot from anywhere else.
7. Run the registry check the repo's CI uses (tools/catalog_build.py
   --check-registry, see catalog/README.md) and fix any complaint about the
   entry.
8. Show me the diff. Then, when I say so, push and open one pull request with
   nothing else in it, filling in the repo's PR template with the catalog_check
   output and the SHA-256.

Never include ROMs, firmware, samples or Akai's own skins, and never put my
secrets or tokens in the pull request.
```

Then read what it proposes: it should stop and ask before it pushes anything or opens the pull request. Check the pull request itself, since your name, the one-line summary and the screenshot are public.

- A maintainer reviews the first listing against the [review checklist](https://github.com/open-mpc/mpc-vst-plugins/blob/main/docs/CATALOG_REVIEW.md). Agents tend to oversell, so read the summary and make sure it only claims what you tested.
- Plugins that need the user's own firmware to build can't ship a zip. Tell the agent to follow [Plugins that can't ship a zip](#plugins-that-can-t-ship-a-zip) instead of step 2.
- Later changes (a new screenshot, a better summary) are a one-file pull request too. The agent can do them with the same prompt, skipping steps 2 and 3 of it.

## By hand
Everything the agent does, as plain commands. If you use an agent, this is also what it reads, so a fix here fixes both.

## The loop
1. **Build** with `tools/build_port.sh`. It produces the `.so`, the skin and the plugin-list entry.
2. **Host test** with `tools/test_port.sh`. It must print `PASSED`.
3. **Preview the skin** with `tools/studio.py preview`, and look at every page.
4. **Measure CPU** on a device: `tools/bench.sh build/x.so <device-ip> -j | tee build/bench.txt`. It must **PASS**, or **WARN** with a note in your release notes. A plugin gets about 2.9 ms per audio block and shares it with everything else in the project.
5. **Package** the zip (below).
6. **Smoke test the zip** on a device with its own `install.sh`: load the plugin on a track, play it, turn every page and Q-Link, save and reload a project, then run `uninstall.sh`.
7. **Publish** the release on GitHub.

## Package the zip
```
tools/release.py --so build/x.so --skin "build/skin/<vendor> - VST - <Name>" \
    --entry build/pluginlist-entry.xml --version 1.2.0 --bench build/bench.txt \
    --about "One line about the plugin." \
    --repo you/your-plugin-repo --license MIT -o dist
tools/catalog_check.py dist/Name-1.2.0-mpc-armv7.zip --catalog
```

You get `Name-1.2.0-mpc-armv7.zip`: the plugin, its skin, `install.sh`, `uninstall.sh`, a generated `INSTALL.md`, checksums and a manifest (`mpc-plugin.json`) the catalog reads. `catalog_check.py` runs the same checks the catalog does, so a zip that passes here will be listed.

## Or let GitHub build it
Your repo can call this repo's reusable workflow, which builds, tests, packages and attaches the zip to a **draft** release:

```
jobs:
  vst:
    uses: open-mpc/mpc-vst-plugins/.github/workflows/vst-release.yml@<commit>
    permissions: { contents: write }
    with:
      tag: my-plugin-vst-v${{ inputs.version }}
      version: ${{ inputs.version }}
      tools_ref: <commit>
      vst_dir: vst
      build: vst/build.sh
      license: MIT
      about: One line about the plugin.
```

Pin the same commit in both places. The CPU check and smoke test need a device, so they stay with you: run them on the draft's own zip, then publish it. The zip you tested is then the zip people get. Publishing the draft creates the tag.

## Versions
Use `X.Y.Z`.

| Bump | When |
|---|---|
| Z | Fixes |
| Y | New parameters or pages |
| X | Parameter positions change (this breaks saved projects, so avoid it) |

Keep the plugin `uid` and the `.so` name fixed forever. Projects find the plugin by uid, and the installer replaces the entry with the same uid or file name.

## Say where you tested
Add a `tested.json` at the root of your repo's default branch to show it on the release:

```
[ { "version": "1.2.0", "device": "MPC Live II", "firmware": "3.6.0", "date": "2026-09-29" } ]
```

## List it in the catalog
The catalog is a list of plugins you point it at. It reads versions, links and checksums from your GitHub releases, so you never edit it for a new version. You can write the entry yourself, as below, or [have your AI agent do it](#2-list-it-in-the-catalog).

### What can be listed
There are three ways to be listed. The full rules are in the [listing policy](https://github.com/open-mpc/mpc-vst-plugins/blob/main/docs/POLICY.md).

| Your plugin | How it is listed |
|---|---|
| **Open source**, or public source with a license that limits use, such as non-commercial (shown as *Restricted use*) | In the catalog: the steps below |
| **Free, source kept private** | In the catalog, marked **Closed source**, with a warning before each install. See [Free closed-source plugins](#free-closed-source-plugins) |
| **Paid**, or free closed-source that does not qualify | A link to your own page under **Other sources**. Nothing is hosted or installed |

For an open-source entry you need:

- **A GitHub repo** with the source and a license file.
- **A release zip** built with this repo's `tools/release.py` (or its workflow), for Gen1 and the Force (32-bit), Gen2 (64-bit) or both, with a version like `1.2.0`.
- **No closed binaries**, and nothing that ships Akai's own skins or files. Do not include sound content you have no right to share.

> Does your plugin need the user's own firmware to build, so that a built zip would contain someone else's code or ROMs? Then you can't publish a release. See [Plugins that can't ship a zip](#plugins-that-can-t-ship-a-zip) below.

### 1. Publish a release the catalog can read
Build your zip with a repo, a license and, if you like, a catalog id, then check it locally:

```
tools/release.py ... --repo you/your-plugin-repo --license MIT --id your-plugin -o dist
tools/catalog_check.py dist/Your-Plugin-1.0.0-mpc-armv7.zip --catalog
```

Attach the zip to a GitHub release on your repo. The [release workflow](workflow.html) page has the whole path.

### 2. Add one file
Open a pull request to [mpc-vst-plugins](https://github.com/open-mpc/mpc-vst-plugins) adding `catalog/plugins/<id>.json`, where `<id>` is the id in your zip's manifest:

```
{ "id": "your-plugin", "name": "Your Plugin", "author": "Your name",
  "repo": "you/your-plugin-repo", "kind": "instrument", "license": "MIT",
  "summary": "One line that says what it sounds like or does.",
  "style": "sampler-rompler", "tags": ["rompler", "vintage", "pads"] }
```

| Field | Notes |
|---|---|
| `id` | Lowercase letters, digits and hyphens. The file name must match. Never changes. |
| `kind` | `instrument`, `effect` or `addin`. A MIDI plugin is an `instrument` with `"role": "midi"` |
| `license` | An SPDX id such as `MIT` or `GPL-3.0-only` |
| `source_available` | `true` if the license is not on the open-source list but the source is public. Shows the *Restricted use* badge. |
| `style` | One of the fixed styles for your kind in [`catalog/styles.json`](https://github.com/open-mpc/mpc-vst-plugins/blob/main/catalog/styles.json), such as `polysynth`, `sampler-rompler`, `drum-machine`, `reverb` or `delay`. Required. |
| `tags` | 2 to 8 tags from [`catalog/tags.json`](https://github.com/open-mpc/mpc-vst-plugins/blob/main/catalog/tags.json): what it is (`granular`, `tape-echo`), what it sounds like (`pads`, `drums`), its character (`lo-fi`, `ambient`), what inspired it (`tr-808`), what it is built on (`airwindows`). Don't repeat the kind or style. CI refuses a tag not in the file and names the spelling to use; if none fits, add yours to the right group in the same PR. Required. |
| `screenshot` | Required for a new plugin. An `https://` link to an image, shown at the top of your card; see [Screenshots](#screenshots). |
| `homepage` | Optional link |
| `asset_pattern` | Optional. Which release file to use. The default is `*-mpc-armv7.zip`. |
| `collection` | Optional. The id of a `catalog/collections/<id>.json` for your repo, so several plugins show as one card. Needed when one repo lists more than 5 plugins by the same author; see [catalog/README.md](https://github.com/open-mpc/mpc-vst-plugins/blob/main/catalog/README.md#many-plugins-from-one-repo-a-collection). |

Do not put versions or checksums in this file. The catalog reads them from your release.


### Screenshots
Add a `screenshot` field to your entry and the card shows that image at the top, edge to edge. Clicking it opens the full image.
1. Commit a PNG or JPG of your plugin's MPC screen to your plugin's repo, for example `docs/screenshots/your-plugin.png`.
2. Put its public raw link in the entry: `"screenshot": "https://raw.githubusercontent.com/you/your-plugin-repo/<tag-or-commit>/docs/screenshots/your-plugin.png"`.
3. Open the pull request. The image appears after the next catalog build; it is not part of a release, so you do not need a new one.

- The link must start with `https://`. Anything else, including a relative path, is ignored and the card shows no image.
- Every card uses the same 2:1 frame. An image close to 2:1 is shown whole; other shapes are cropped at the edges, so keep the important part in the middle. A very wide banner is cropped hardest.
- The site links to your image instead of copying it. Use a tag or commit in the link, not a branch, so renaming or deleting the branch does not leave an empty box on your card.

### 3. What happens next
- The pull request runs a check on your entry, and a maintainer merges it.
- Every night, and whenever the catalog build is run, the catalog reads your releases, downloads each zip and checks it: file layout, checksums, ARM build, the highest glibc it needs, that the installer matches the standard one, and that the id, uid and repo agree with your entry.
- A release that passes appears on the site with its date, size and checksum. GitHub prereleases show up as beta.
- A release that fails is left out, your previous good version stays, and an issue is opened on the catalog repository explaining why.

### MPC OS 2.x and 3.x (optional)
Every release is classed **2.x + 3.x** or **3.x only** (the card's MPC OS line and the MPC OS filter; MPC OS 3.x is the standard, so the only card badge is **MPC OS 2.x tested**, for a 2.x + 3.x release with a 2.x device test in `tested.json`). You do not declare it: the check works it out from your zip, and a 3.x-only plugin is listed like any other.
- **2.x + 3.x** needs both: the library needs glibc 2.32 or less (the default build does), and the skin only uses the file versions MPC OS 2.15.1's own skins use. A skin written with the current tools uses newer versions, so it is labelled 3.x only, and on MPC OS 2.x it shows no touchscreen page (the Q-Links still work).
- **To offer 2.x**, write the skin in the 2.x shape (the generator writes it when built with `SHADOW_SKIN_MPC_OS=2`; for a hand-written skin see [the table](https://github.com/open-mpc/mpc-vst-plugins/blob/main/docs/OS2_SKINS.md)), run `python3 tools/skin_compat.py check "<skin>/Plugin Skins/TUI.json" "<skin>/Plugin Skins/Q-Links.json"` to see what still stops it, and publish a new release. The label updates on the next catalog build, and `tools/release.py` prints it when you build the zip.
- A library that needs glibc 2.33 to 2.36 is still listed, as 3.x only; more than 2.36 is rejected.
- Whether to support 2.x is your call: earlier releases keep their label, and people on MPC OS 2.x are told before they install a 3.x-only plugin.

### Plugins that can't ship a zip
Some plugins compile the user's own firmware into the plugin. Their build contains firmware-derived data, so it must never be published or shared. Those are listed as **Build it yourself**: the catalog shows what you need, the exact build command and a warning, and offers no download.

Your repo needs an open-source license and a root `LICENSE` file, a one-command build script and a `vX.Y.Z` git tag that contains it. Never put a `*-mpc-armv7.zip` on a GitHub release; the nightly build flags it. The pull request adds the same registry file with `"distribution": "build-yourself"` and three extra fields: `requires_user_files`, `build` and, for a build that installs several plugins, `components`. The [catalog README](https://github.com/open-mpc/mpc-vst-plugins/blob/main/catalog/README.md#if-your-plugin-cant-publish-a-zip-build-yourself) has a complete example.

### Free closed-source plugins
An instrument or effect you give away without publishing its source can be installed from the Plugin Manager and the website, on MPC OS 3.10.1 and later.

- **Release** an Akai SDK zip (`*-mpc-sdk.zip`) on a public GitHub repo. The repo may hold no source. You ship no install script: the catalog adds its own.
- **Submit it yourself**, from the account that owns the release repo, as `catalog/closed/<id>.json` with `"source": "closed"`, a `LicenseRef-...` license and `"min_os": "3.10.1"`.
- **Track record:** two or more plugins in the catalog, a public release of yours at least 2 months old, or a maintainer vouching for you. Otherwise you start with one.
- **Support:** have issues enabled or a contact link, and fix a break from an MPC OS update within 30 days.
- Licensed code must allow closed distribution (no GPL or AGPL code without permission), and no firmware, ROMs or samples you lack the rights to.

OpenMPC may audit a closed plugin at any time. Every condition is in the [listing policy](https://github.com/open-mpc/mpc-vst-plugins/blob/main/docs/POLICY.md#free-closed-source-plugins-in-plugin-manager-adopted-2026-12-13).

### Keeping it working
Keep the `uid`, the `.so` name and the catalog id fixed, and follow the [versioning rules](#versions) above. To pull a bad release, open a pull request adding `"<id>@<version>"` to `catalog/yanked.json`. It stays listed as yanked and is never offered as the latest.

### Quality bar

Anyone can list a plugin that fits the policy. To keep the catalog useful as it grows, each entry has to stand on its own:

- **It does something of its own.** A plugin that differs from a sibling by a preset, a colour or a name is a variant, not a new plugin. Put variants inside the one entry (a preset bank or a skin option), or ask the reviewer about a collection.
- **It is described properly.** A pinned screenshot, a plain summary of what it does, and a note of the device and system version you tested on. An entry with no "tested on" note is listed as untested and shows that way.
- **No duplicates.** Search the catalog before you open the pull request for the same plugin under another name or developer. If yours is a fork or a port of someone else's work, credit the original in the summary or README.
- **A reviewer may ask for changes** before listing. That is a request about the plugin, never about you.

### How many at once

Large drops are welcome. Reviewers check each one, so a big set may take more than a week to get through.

- **At least 10 new plugins per developer are merged in any 7 days**, oldest pull request first, and more when the reviewers have time. Open as many as you like: the rest are reviewed in turn, so nothing is closed or lost.
- **Sending a large set?** An issue first helps: the reviewers can agree an order, or a collection card, with you.
- **The website's front pages show variety.** New This Week and the default sorts group by developer so no one developer fills a page, and rankings go by evidence (tested, Works for me, likes), not by how many plugins someone has.

### Rules of the road
This is community software that runs as root on people's devices. Say what the plugin does, say whether its source is public, and fix release problems quickly. Maintainers may remove a plugin that is unsafe or misleading.

### A desktop tool, not a plugin?
A tool that runs on the user's computer next to an MPC (not a plugin, nothing installed on the device by the catalog) is listed on the **Companion apps** tab: add an entry to `catalog/apps.json` with your repo and, per platform, a pattern for the release asset: the nightly build then fills in the links, version and checksums from your newest stable release. See `catalog/README.md`.

## List other things in the catalog
Plugins are not the only thing the catalog lists. Controller scripts, launcher apps and alternative OSes have their own pages on the site and their own file in the catalog repo. Each has the same two routes: an agent that does the checking and drafting, or the steps by hand. The rules and every field are in [docs/ADDING_TO_THE_CATALOG.md](https://github.com/open-mpc/mpc-vst-plugins/blob/main/docs/ADDING_TO_THE_CATALOG.md) and [docs/CATALOG_SPEC.md](https://github.com/open-mpc/mpc-vst-plugins/blob/main/docs/CATALOG_SPEC.md).

These three kinds are pinned by hand: the entry holds the release zip's address and sha256, so a new release is a pull request and a maintainer reads each one. The device test and the pull request are yours on either route. An agent never invents a device report.

### A controller script
A script that teaches MPC OS **3.11 or later** a MIDI controller: a `.ini` and the Lua file it names, installed by the Plugin Manager into `Devices/` in MPC Documents. Only unsigned, readable scripts are listed: no `checksum` line in the `.ini` (MPC runs it when UNVERIFIED CONTROLLER SCRIPTS is on), and the Lua is the source people can read. A Lua-only script runs in MPC's sandbox, with no files, network or programs. A Lua-only script that is **not** a MIDI controller mapping (a workflow or utility script, e.g. one that copies a track's MIDI after MPC duplicates the track) is listed under Script on the Addins shelf as a **script**: set `"kind": "script"` and package it with `package_controller.py --kind script` (no `works_with`, no controller in `tested`; see docs/ADDING_TO_THE_CATALOG.md, "A script that is not a MIDI controller"). One **with a helper** (it starts a program or loads a native library) is listed with the controller scripts, or under Script on the Addins shelf if it maps no controller, with a label that says so, but has its own package and review: see [A controller script with a program](https://github.com/open-mpc/mpc-vst-plugins/blob/main/docs/ADDING_TO_THE_CATALOG.md#a-controller-script-with-a-program).

**With an AI agent (recommended).** Clone [mpc-vst-plugins](https://github.com/open-mpc/mpc-vst-plugins), open the agent in that folder and paste:

```
I want to list my MPC controller script in the Open MPC catalog.

My script folder or repo: <path or you/your-script-repo>
Version: <1.0.0>
The controller it is for: <name>

Use the catalog-add-entry skill (.claude/skills/catalog-add-entry/SKILL.md) and
docs/ADDING_TO_THE_CATALOG.md, section "A controller script". Do this, in order,
and stop to ask me before you push, tag, release or open a pull request:

1. Check my folder: one .ini ([info] with device, script and scriptVersion, no
   checksum line) and the .lua it names, plain file names, no sub-folders.
   Tell me what is wrong; do not guess.
2. Package it with tools/package_controller.py --version <version> and show me
   the output and the zip's SHA-256.
3. Tell me to attach the zip to a GitHub release (tag v<version>) in my repo.
   Do not make the release unless I ask you to.
4. Tell me exactly how to test it on my MPC (MPC OS 3.11 or later: copy the
   folder into Devices/, turn UNVERIFIED CONTROLLER SCRIPTS off and on, use the
   controller, remove the folder) and wait for my results. Write the "tested"
   report only from what I tell you. Never invent one.
5. Write the entry in catalog/controllers.json (plain words, no manufacturer
   logos), run tools/controllers_check.py and the unit tests, show me the diff,
   and when I say so, fork, push and open one pull request with only that entry.
```

**By hand.**
1. Put your `.ini` and `.lua` in one folder. The `.ini` starts with `[info]` and has `device`, `script` (the `.lua` file name) and `scriptVersion`, and no `checksum`. File names use letters, digits, `-`, `_` and `+`.
2. In a clone of mpc-vst-plugins run `python3 tools/package_controller.py YourScript --version 1.0.0`. It checks the folder, writes the zip and prints the sha256 and an entry skeleton.
3. Attach the zip to a GitHub release (tag `v1.0.0`) in your repo.
4. Test it on a real MPC on 3.11 or later: copy the folder into `Devices/` in MPC Documents (`Force Documents` on a Force), turn UNVERIFIED CONTROLLER SCRIPTS off and on, plug the controller in and use it, then remove the folder.
5. Add the entry to `catalog/controllers.json`: title, one-line summary, author, licence, repo, release page, version, `works_with` (the controllers, as the `.ini` names them), the zip's `download` url and sha256, `install` (`{"type": "controller", "folder", "script", "min_os": "3.11"}`), and a `tested` report: who, when, the version, the MPC OS and model, the controller, and that you covered `install`, `normal-use` and `uninstall`.
6. Run `python3 tools/controllers_check.py` and `cd tools && python3 -m unittest test_catalog`, then open a pull request.

### A launcher app
An app MPC OS **3.11 or later** starts from the Launchers page of the Mode menu: a folder with `launcher.json` and your program. The Plugin Manager installs it into `Launchers/` on the internal drive. The entry goes in `catalog/device_apps.json` with `"kind": "tool"`.

**With an AI agent (recommended).** Same start: clone mpc-vst-plugins, open the agent in it and paste the controller prompt above with these changes: say "launcher app" for "controller script"; in step 1 check that the zip's one folder holds `launcher.json` (`name`, `file32`, `file64`) and the program, and that anything the app installs outside its folder has an `uninstall.sh` in the folder that undoes it; in step 2 the entry is a `kind: "tool"` system in `catalog/device_apps.json` (`install` with `type: "launcher"`, `folder` and `min_os`, an `uninstall` line, `user_data.writes_outside`, `flags` for root or a network service, and `user_data.mpc_settings` with `changes_stock_data: true` if the app changes values in `MPC.settings`) and the check is `tools/device_apps_check.py`. Never let it set `flags_reviewed` or `mpc_settings_reviewed`: a maintainer does.

**By hand.**
1. Build a release zip with exactly one folder, named like `install.folder`, with `launcher.json` at its top. Add an `uninstall.sh` there if the app installs anything outside the folder. If it replaces a catalog add-in, list that add-in's id in `install.conflicts` so the Manager refuses to install both.
2. Attach the zip to a GitHub release and note its sha256 (`sha256sum file.zip`).
3. Test on a real MPC on 3.11 or later: install from the zip, run the app from the Launchers page, remove it. The report covers `first-run`, `normal-use` and `uninstall`.
4. Add the entry (the fields are in `CATALOG_SPEC.md`, "Launcher apps: kind tool"), run `python3 tools/device_apps_check.py`, and open a pull request. If the app changes values in MPC's own settings (`MPC.settings`), set `user_data.changes_stock_data` to `true` and list each value in `user_data.mpc_settings`; a maintainer reviews the list, and the card shows it.

### An alternative OS
A standalone system that takes the stock MPC app's place at boot. It is listed with its reviewed warnings and a download link; the Plugin Manager does not install it. The entry goes in `catalog/device_apps.json` without a `kind`, and it has the strictest rules: the stock firmware versions it starts on (with the stock binary's hash), nothing written to the root filesystem, a documented way to skip it at boot, stock user data left alone, and every risky behaviour (root, kernel modules, USB gadget changes, network services) declared and reviewed by a maintainer. Read `CATALOG_SPEC.md`, "Alternative OS", first; an agent follows the same prompt with those rules. Open a pull request and expect a maintainer to read the zip against the entry.

## After the release
The catalog finds new releases by itself every night, so there is nothing to submit. A failed release is explained in an issue on the [catalog repository](https://github.com/open-mpc/mpc-vst-plugins/issues) (see [What happens next](#3-what-happens-next)).
