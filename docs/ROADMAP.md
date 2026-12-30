# Roadmap

Repo-level features still to do, in rough priority order. Verified behaviour goes in `NOTES.md`; move an item
there (with the date) once it's done and seen on a device. Port-specific work lives in each port's repo.

## Catalog v2 site (`CATALOG.md`, "Catalog v2 site")
The new layout is built nightly at `/v2/` (2026-12-19, offline: unit tests and headless-browser checks). The change that makes it the main site (`--main`, the previous layout at `classic.html`) is ready (2026-12-20, offline); it goes live when the maintainers say.
- [x] Browse index, shelves, search, Support pill, guides, tip buttons, Companion Apps, Apps shelf (alternative OS), download menu, Device Patches (at the foot of the Addins shelf), links made for the current site (`#p=`, `#c=`, `#tab=`, `#q=`, `#plat=`).
- [x] Sign-in, likes, Works for me and the Plugin Manager's prefilled report (`#ott=`, `#report=`) in v2 (offline, mocked service; not tried with a real provider).
- [x] Plugin and collection follows, and the personal feed address (copy, regenerate), in v2 (offline, mocked service).
- [x] The plugin page's Community section and the Versions and issues table (who reported what, open issues) in v2 (offline, mocked service and GitHub).
- [x] Make v2 the main site (`catalog_browse.py --main`; previous layout at `classic.html`; `/v2/` redirects). Awaiting the go-live decision.

## Free closed-source plugins in Plugin Manager (`CLOSED_SOURCE.md`)
Catalog and website built 2026-12-12 (offline: unit tests and headless-browser checks).
- [x] `catalog/closed/` entries, their checks and `catalog-closed.json`; website badge, flags, source filter and warning.
- [x] Community likes, reports and follows for closed plugins (service code; offline tests).
- [ ] Deploy the signals service from `open-mpc.github.io` `worker/`, before the first entry is listed.
- [ ] Plugin Manager: feed, badge, filter, install warning (`open-mpc/plugin-manager`).
- [ ] Device check on 3.10.1 (an MPC and a Force).

## Skin controls
Building on parameter-driven visibility (`IndexedEnabling`, NOTES "Conditional visibility").

- [ ] **Font choice for live text.** Let a layout pick `Titillium Web` or `Roboto` and the weight/size for
      names and values (the only two families MPC resolves).
- [ ] **Build and preview from the browser editor.** A button in `studio.py serve` that builds the port's skin and
      shows `studio.py preview`'s pages (needs the port's vst.json and the renderer's Docker image).
- [ ] **Looks and images on a device.** Built and previewed offline (2026-09-25): check a skin with image knobs,
      an imported filmstrip, image toggles/buttons/segments, a panel picture, a popup list picture and a `picture`
      (one image per option) on a Force.
- [ ] **Builder features from other forks (docs/COMMUNITY_SKINS.md "Adoption list", 2026-10-07).** Port from
      `saustin2010/vst_instruments`' patch to `tools/shadow_skin.py`. Done offline 2026-10-07 (device check pending):
      `banks=`, `ns=`/`vs=`/`bw=` on knobs and sliders. Sliders and meters as stock filmstrips (frames of their own size, `numFrames` = count,
      <= 12288 px) done 2026-10-07. `lay=side` knobs, `ns=0`/`bw=` on toggles and `sh=` on enum_v
      followed the same day. All offline; check on a device.
- [ ] **Skin checker: the rest.** `tools/skin_check.py` (2026-10-07) covers TOUCH / EDGE / QLINK and runs in
      `gen_vst.py`; OPTS (incomplete switch groups) added the same day. Still to add: Q-Links out of the layout's order
      (needs the layout next to the skin).
- [ ] **VST programs and wrapper presets: device check.** vst.json `"programs"` / `"presets"` are in (2026-10-07, offline,
      host-tested); device-checked 2026-10-07 on a Force: the
      PRESET menu lists and loads them. Still to check on a device: a tweak surviving a project reload (and the name the menu
      then shows) and re-picking the current preset. Not yet supported: programs whose count
      changes at run time (user banks) or names stepped from an engine that can't name a preset without loading it.
- [ ] **MIDI CC 20-35 / NRPN control: device check.** In the wrapper 2026-10-07 (offline, host-tested); the other fork saw
      CC 20/21 from a sequencer move an instrument's controls on a Live II. Confirm with one of ours, and that MPC keeps
      none of CC 20-35 for itself.
- [ ] **One engine call at a time: device check.** Done offline 2026-10-07 (`eng_set()` etc. in `wrapper/vst2_wrap.c`, a
      two-thread section in `tools/host_test.c`); measure the uncontended cost on a device with docs/BENCH.md.
- [x] **Engine-driven live updates (2026-10-12).** Two ways now: `HAS_DISPLAY_REV` (the engine bumps `display_rev`; the
      wrapper polls it every ~100 ms and reports every value that moved, NOTES "display_rev") and `mpc_engine_changed()`
      in `wrapper/engine.h` (the engine names each key it changed; the wrapper reports those as it does a MIDI CC's, no
      poll; `poc/selfset` offline, a Live II with saustin2010's Percolator, NOTES 2026-10-12). Repainting still costs MPC's
      screen thread a lot (NOTES 2026-10-07). The gap this item was opened for (2026-09-25, `poc/meterprobe` on a Force:
      the wrapper never called the host back for a value the engine changed on its own) is in NOTES.
- [ ] **Tab images.** MPC draws the function-key tab bar; find how stock skins give tabs on/off images (from a
      stock TUI.json, described in NOTES, not committed) and whether a plugin skin can. `Indicator`
      (`indicatorId`, `numIndicatorsInGroup`, on/off images — see below) is an unverified candidate.
- [ ] **`MenuOverlay` naming check.** Very likely the same native list picker already confirmed **empty for
      VST2** (NOTES.md "Native picker (menu overlay): not available to VST2", 2026-09-24) under its real
      component name, not a new option — `popup` stays the way to do a list. Not separately verified.
## Porting and tooling
- [ ] **Catalog: MPC OS 2.x / 3.x compatibility field.** Derived by the release and catalog checks (glibc 2.32 or less, and the skin only uses
      versions 2.15.1's own skins use); badge and filter on the site, badge and warning in the installer app; developers opt in with the
      2.x skin shape. Plan and phases: [docs/OS2_SKINS.md](OS2_SKINS.md) ("Proposed direction").
- [x] **Gen2 (aarch64) builds — pilot proven on real hardware (2026-10-11).** Site badge/filter/buttons, `mpc-store.sh` and desktop app
      pick the zip by device arch, zip naming, checker, catalog `assets`/`gen2`, installer arch guard, `targets` build option, aarch64 host
      test, the reusable release workflow (real CI run, not a dry run) all done. Two ports (Crate Digger, Profit-08) loaded, registered
      and rendered their skin on a real MPC Live III. `pluginList-arm-64bit` confirmed as the correct Gen2 plugin-list key. Open: a
      Gen1-style Synths-folder default for Gen2 isn't needed (removable media works the same way), `bench.c` for aarch64, a port template
      repo, Crate Digger's Discogs search erroring on-device (not diagnosed), and there is still no SSH/root route on Gen2 that this
      project provides or documents — every Gen2 tester so far reached root through unofficial third-party means. [docs/GEN2.md](GEN2.md).
- [ ] **Q-Link feel on option lists and whole numbers.** A Q-Link event is one step on a Force (docs/NOTES.md "Stepping of option lists
      and whole numbers"), which is quick on a short range; the data wheel is right. Three prototypes of slowing it failed (NOTES). First
      thing to try: how the stock plugins (AIR, Akai) respond to the same Q-Link on a stepped param, by logging what MPC sends them
      and what they read back, then match that.
- [ ] **Desktop VST3, next:** use the editor's mouse input in a DAW by hand (it loads and draws in Reaper), ship engine data (DrumGizmo kits) inside the bundle for
      `MODULE_SUBDIR` ports, keyboard input for text fields, a Windows editor, running the Windows build on a real host, macOS (docs/DESKTOP_VST3.md, "Windows").
- [ ] **A reference port on `engine.h` + `params.json`** (e.g. `poc/synth.c` turned into a full example), so
      the repo shows a port that needs no adapter.

## Community catalog
The catalog, its site and the installer app are live (see Done). Still open, in `docs/CATALOG.md`:
- [ ] **Failure handling:** a bad new version is excluded and the previous good one kept; open an issue on the plugin's repo.
- [ ] **A port template repo** (`vst.json`, `build.sh`, release workflow, `tested.json` stub, README) so a new plugin is
      catalog-ready from its first commit.
- [ ] **Update notices honour `param_compat`** (a major bump warns that saved projects will change).
- [ ] **Catalog quality plan** (trust tiers, a visible bar, new entries start Experimental, trusted verifiers): steps in `docs/CATALOG_QUALITY.md`.
- [x] **Declared conflicts and dependencies** (2026-10-26, offline; docs/CATALOG_SPEC.md "Dependencies"): `depends` / `conflicts` in the
      manifest or the registry entry; the builder hides what can't be satisfied, both installers resolve and refuse, the site links them.
      Still prose: conflicts with things outside the catalog ("disable the legacy Force Link Audio addon first"). Next: try it on a device
      once a registry dependency is published (Percolator Out bringing Percolator along).
- [ ] **Unsupported plugins** (plan 2026-11-09, `docs/CATALOG_QUALITY.md` step 5: act on breakage, never on age): [x] 5a maintenance
      row and bar items from each repo's issues (2026-11-09, offline); [~] 5b losing Verified on confirmed breakage only (author label, maintainer list, or 3 people on one device and OS with 30 days of silence; dry run built 2026-11-09, offline; next: read Works for me, then go live);
      [ ] 5c Experimental after confirmed breakage, notice and 30 days; yanking stays manual; delisting only for a gone repo that is broken.
- [ ] **Announce to the community** and collect what people ask for before building more.
- [ ] **Free closed-source plugins in Plugin Manager** (policy adopted 2026-12-13; built, to release and check on devices): listed with a "Closed
      source" badge and an All / Open / Closed filter, with a warning on every install, from a separate `catalog-closed.json`. Design and order of work:
      `docs/CLOSED_SOURCE.md`.
- [ ] **Closed launcher apps, listed and installed** (2026-12-30; today they are link cards under Other sources only, `docs/POLICY.md`).
      A closed app entry in the catalog, shown with the "Closed source" badge and warning, installed by the Plugin Manager
      (`open-mpc/plugin-manager`, its ROADMAP.md). To decide first: the policy (track record, what an app may change on the device),
      a feed that older Plugin Managers never read, hosting, checks on the zip (checksum, one folder, imports shown on the card) and
      how uninstall works without running the developer's script unread.
- [ ] **Controller scripts with a program** (`docs/ADDINS.md`, 2026-12-26, offline): [x] the `"devices"` layout, its installer, packager, checks and
      `catalog-devices.json`; [ ] Plugin Manager, the desktop app and the website's cards; [ ] the first entry, with a device report;
      [ ] an install, update and uninstall on a Gen2 device.
- [ ] **Collections in the installers.** The site groups collections (live 2026-11-02, docs/CATALOG.md "Collections"); the desktop
      installer app, the Plugin Manager and `mpc-store.sh list` still list members one by one (they can read `collections[]` in `catalog.json`).

## Companion apps (catalog)
- [ ] **Install page: plugins and their ROMs onto a stick from the browser.** The page writes the Plugin Manager today (Write to USB,
      `tools/catalog_site/drivewrite.js`); plugins with ROMs still need the installer app. Needs same-site copies of plugin zips (size and
      bandwidth: see docs/CATALOG.md "Install page writes drives") or the user's own downloads.
- [ ] **One Plugin Manager download for every MPC on 3.10.1.** Swap the Gen1/Gen2 folder zips for the release's SDK-format zip once it
      is device-tested (Live III, then a Gen1 on 3.10.1).
- [ ] **Rebuilding the Plugin Manager re-pins three things:** the folder zips in `catalog/downloads.json`, the 3.9.1 stick (its
      checksum file covers the zips; `tools/usb_g2/build_stick.py` needs a stock 3.9.1 firmware file) and `tools/desktop/g2stick-pin.json`.
      A script that does all three from one release would stop them drifting.
- [ ] **SDK-format plugins on MPC OS 3.9.1**, by converting them into our release format (decided 2026-11-13: one install format, so
      every Plugin Manager, installer and stick already out there installs them). Done: `tools/sdk_release.py` (SDK folder -> per-build
      zips, SDK layout kept). `vst-release.yml` `sdk_project` input (builds with `vendor/`, converts, drafts). Catalog converts a release that has only an `*-mpc-sdk.zip` (docs/CATALOG.md). Registry `min_os: "3.10.1"` opt-out (catalog, site, TSV; Plugin Manager hides it on 3.9.1). To do:
      device test with SimpleSynth on a 3.9.1 Force and a 3.10.1 Live III.
- [ ] **Plugin Manager: empty MPC's skin image cache on load, if needed.** Today it is emptied only by APPLY (apply.sh, before MPC
      starts again) or a power cycle; the Manager just warns at 85%. On a Live III, reloading skin-heavy plugins many times filled the
      cache to 100% and parts of skins drew black; APPLY cleared it (device, 2026-11-03). Build only if users hit it: e.g. delete
      the `filmstrips/temp_*.img` files when the Manager loads and the volume is past 85% (see NOTES.md, 2026-10-28).
- [ ] **Per-plugin image cache cost, shown as a warning** (open-mpc/plugin-manager #114, cjnolet, 2026-12-21). One agent-built
      skin used over 1 GB of image cache; a Force has about 1 GB in all. The catalog estimates each version's cost from the skin in its
      release zip (frames x width x height x 4 per filmstrip, NOTES.md 2026-10-01) and stores it. The site and the Plugin Manager details
      show it under "Things to be aware of", with a warning past a set size; no hard limit, an install is never blocked. The
      mpc-vst-plugin skill gets a section on keeping the cache small (fewer and smaller strips, meters from a few small sprites, no
      image per frame), and `skin_check.py` flags big strips. Manager details after 3.0; the catalog estimate and the skill first.
      Open: whether SDK-format plugins that draw their own screen use the same cache (asked on #114), and whether MPC loads one image
      once when many components use it (the Manager's thumbnails suggest not: DESIGN.md in plugin-manager, 2026-10-28).
- [ ] A custom domain for the site (the old `github.io` URL is hardcoded in `tools/mpc-store.sh`, the page template's `SITE` fallback, the desktop app and the README).

- [x] **Installer app: version check** (built 2026-10-14, host tests only; in 0.5.5). Original ask: Tell the user when a newer `desktop-v*` release exists (asked for 2026-10-14). Ideas: compare the
      app's `version` (skip a `dev` build) with the newest published release at startup, show a dismissible banner with the link
      and the "which file do I need?" table, never block or auto-update, fail silently offline; say in the docs what is fetched
      (the app already downloads the catalog, so it can read the version from the same site or the Releases API). The Android fork
      (gmorb/mpc-installer-android) ships its own APK versions, so the check must be by release channel, not hard-coded to one repo.

## Patches (installer app)
- [ ] **"Advanced" step for device patches** (`tools/mpc_patch`: the drum-pad layout and drive exec, from #150). Plan in
      `docs/PATCHES.md`: a manifest, the script stays the unit (`status` / `install` / `uninstall`), typed confirmation, staged rollout.
      Built (2026-10-03/04): the script contract (`STATE` line with checksum, `install --confirmed`, restore of an unknown build from a
      verified stock backup), `catalog/patches.json`, and a read-only step 7 in the app. Seen on a Force 2026-10-04: the app's row, the
      restore and the reinstall (NOTES 2026-10-04). The drive exec patch from #150 (run plugins from a `noexec` drive) is built and listed
      (2026-10-05, offline only, real-mount tests). The button remap (`tools/mpc_patch/hwremap`, from akai_standalone_remap) is built and listed
      the same day, offline first; on 2026-10-10 its Force install and rules were run on a Force (NOTES 2026-10-10), the MPC Live map and `uninstall` on a device are not.
      **Still to do:** a Force run of the drive exec patch (install, reboot, a plugin loads, uninstall), a device run of the button-remap uninstall and its MPC Live map, and
      a Force test of Apply and Undo from the app (built 2026-10-10, offline only: `POST /api/patch/run`, typed `APPLY`/`UNDO`, default settings, no per-patch options yet).

## Verification
- [ ] **Stock, unmodded MPC and other models:** the ALSA MIDI-out port (`poc/midiport.c`) on stock firmware,
      and `tools/probe_device.sh` after firmware updates. Needs the hardware.

- [ ] **The 3.9.1 Plugin Manager stick on more models.** Device-tested on Forces and a Live III (MPC OS 3.9.1); offline-tested for
      the MPC One/Key loop-image layout and Gen2 `/nvme`. Wanted: Live, Live II, X, One, Key 61/37, One G2, Key G2 (send
      `g2-install-result.txt`).
- [ ] **The turn-on-SSH stick on MPC OS 2.x.** Offered by the installer for 2.x without SSH, built from the user's own firmware; whether
      2.x has the same stock USB-script reader is not yet known.

## Done
- [x] **Catalog collections** (live 2026-11-02, PR #686): a set of plugins from one repo is one card with its own view (members by
      kind, install ticks, Pick all) and one feed entry per release; more than 5 entries by one author in one repo need one. docs/CATALOG.md.
- [x] **Desktop VST3 build** (2026-10-30, offline): `tools/build_vst3.sh` builds any generic-wrapper port as a Linux VST3
      (`wrapper/vst3_wrap.c`, resampling, latency, bypass, presets, MIDI CC mapping, state), `tools/test_vst3.sh` tests it. Its editor
      (`wrapper/vst3_editor.c`) draws the port's MPC skin in the plugin window on Linux/X11, with mouse input. docs/DESKTOP_VST3.md.
- [x] Community catalog and installer (2026-10-02): https://sd88me.github.io/mpc-vst-plugins/ lists the community's plugins
      (registry in `catalog/plugins/`, releases read from GitHub nightly, every zip checked, per-version "Tested on", all-time
      downloads, Atom feed), with guides and a one-line shell install (`mpc-store.sh`). The MPC plugin installer app
      (Windows, Mac, Linux; `tools/desktop`, 0.3.x) installs, removes and prunes over SSH with one MPC restart. Plugins
      from several authors are listed, and build-yourself ports (Monomodule, Machinemodule) for engines that need your own
      firmware. Phases 0 to 4 of `docs/CATALOG.md` are done apart from the items above.
- [x] Loads on MPC OS 2.x (2026-10-02): the shared tools and the ports build against glibc 2.31 (`arm32v7/gcc:11-bullseye`; the
      build-yourself ports use a `debian:bullseye` cross image), and the catalog lists anything above 2.32 as MPC OS 3.x only (and rejects above 2.36, 2026-10-05). The installers
      use `acvs`, or `inmusic-mpc` where there is no `acvs`. NOTES 2026-10-01 has the report that led to this.
- [x] Control looks and images, offline (2026-09-25): built-in looks (knobs moog/chicken/metal/cap, slider fader,
      toggles led/switch), turning knob images with a still base, filmstrip import (knobs, sliders, meters), slider
      thumb/track, on/off images for toggles, buttons and segments, frame and popup panel pictures, bitmap and
      placed `art`, `picture` (images that follow a value), per-kind layout defaults; editor Look section and
      Assets tab. A skin without looks builds byte-identical to before.
- [x] Browser editor for layouts, `studio.py serve` (2026-09-25): canvas drawn by the browser renderer, move/resize,
      inspector, tabs, modes, Q-Link sets, theme colours, `art_css` editing with fonts, SVG art import, checks.
      Verified offline in Chromium: load and save without edits gives the identical file. Double-click launchers
      (`SkinStudio.command` / `.bat` / `.sh`) with a start screen; the `.sh` one tested on Linux, the macOS and
      Windows ones not yet run on those systems.
- [x] Browser renderer (`"art": "html"`, `art_css=`), SVG background art (`art file=`, studio round trip) and
      mode panels (`when=`), verified on a Force (2026-09-25); real-font baked text comes with the browser renderer.
- [x] Popups in Maze, JV-880, Acid and Euclidier, verified on a Force (2026-09-25).
- [x] Auto-layout picks `popup` for 7+ options; `wrapper/popup.h` shared by hand-written wrappers (2026-09-25).
- [x] One-command offline test: `tools/test_port.sh <vst.json>` (2026-09-25).
- [x] NOTES open issues reviewed and resolved items folded down (2026-09-25).
- [x] `popup` control, verified on a Force (2026-09-25).
- [x] Generic engine interface + `adapters/schwung` (2026-09-25).
- [x] `Envelope`/`EnvelopeOverlay`, `XYPad`/`Plotter`: checked on a Force (2026-09-25) — no stock `TUI.json`
      defines a component of any of these types; the one grep hit (TubeSynth) was a tab name, not a component
      type. Not available; see NOTES.md.
- [x] `KnobOverlay`: verified on a Force (2026-09-25, Maze Voice) — works fully for VST2 params (value, name,
      settable, reflects live Q-Link/automated changes). `NumericOverlay`: tested on a Force (2026-09-25,
      Maze Skin Test) — not a recognized overlay name, shows a blank/stuck panel instead. See NOTES.md.
- [x] Native `Meter` component: tested on a Force (2026-09-25, `poc/meterprobe`) — breaks the whole plugin
      screen (blank), not just left unrendered. Not usable; `look=native` now refuses at build time
      (`tools/skin_assets.py`) instead of building a broken skin (the filmstrip-fake `meter` stays the
      only way to show a level). See NOTES.md.

## Organisation (owner steps)
- [ ] **Private vulnerability reporting:** open-mpc/mpc-vst-plugins → Settings → Code security → Private vulnerability reporting (POLICY.md "Security").
- [ ] **A second owner** for the open-mpc org (People → role Owner), listed in MAINTAINERS.md.
- [ ] **POLICY.md decisions:** the three DECIDE items (wording about Akai, the delisting deadline, how the rules change).

