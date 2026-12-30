# Notes: native VST2 plugins on MPC OS standalone

Origin: mpc-forums thread "Proof of Concept: Custom Standalone Plugins"
(viewtopic.php?f=48&t=220981, Sep 2026). Verified on a Force (MPC OS, with MockbaMod) 2026-09-23; paths below are
from the Force and may differ on MPC Live/One/X/Key (e.g. `Force Documents` vs `MPC Documents`).

## 2026-12-30: Plugin Manager app 3.0.5 (device, MPC Live III, MPC OS 3.11.0.12)
- With External Plugin Support on, a `noexec` vfat USB stick reads "Ready · installs go to VST2 Plugins" on Locations and has MAKE DEFAULT.
  A plugin installed there loaded and played; a normal install to internal storage still works. About 3.0.5; uninstall, first-run card, reinstall.
- MPC runs in its own mount namespace and drops `noexec` on the drive only there, when it loads a plugin from it. Read
  `/proc/<MPC pid>/mountinfo`: `/proc/mounts` over SSH keeps showing `noexec`.
- The Locations list does not pick up a drive inserted while the Manager runs until RESCAN.
- Once, after 35 hours of uptime, the tile did nothing: the kernel killed MPC's new process ("killed due to inadequate hugepage pool").
  Restarting MPC did not clear it; a power cycle did. The cause was not proved.
- Not tried: an SD card, a reboot with the stick in, reopening a saved project that uses a plugin on the stick, Force and Gen1.

## 2026-12-29: Plugin Manager app 3.0.4 (device, Force and MPC Live III, MPC OS 3.11.0.12)
- Seen on both: About 3.0.4; Step Lock and DupeTrack are under Addins, not Controllers; Step Lock installs from Addins (asks first), shows
  under Manage and removes cleanly. `uninstall.sh` leaves the other add-ins and MPC running; first-run card, reinstall and reopening work.
  The card's OK was sent as a touch event over SSH, not tapped by hand.
- Step Lock wrote a lock with a step held and the value dragged on screen. A physical Q-Link turn and playback of the lock were not tried.
  The phone web page was checked through `/api/state` only.
- Komplete Kontrol M32 is under Controllers on the Force but not listed on the Live III: `catalog-devices.json` offers only its armv7 zip,
  though the 1.5.1 release has an aarch64 one. Open, a catalog fix.
- Full-screen cards and splash screens (MPC stopped) do not appear on a Force viewed through MPC's screen mirroring.

## 2026-12-26: a controller script can start a program (MPC OS 3.11); installer for it offline only
- A controller script in `Devices/` can load a native library from its own folder with `package.loadlib(path, "*")`, and the library can start a
  program, which runs as root like MPC itself. Seen on an MPC One+ with MPC OS 3.11 (2026-12-20, anthonytheinventor/m32-mpc: the program draws on the
  controller's screen).
- `tools/release_devices.py` and `tools/release/devices/` package and install such scripts (docs/ADDINS.md, "Controller scripts with a program").
  Tested offline only, in dash and BusyBox 1.36.1 (`tools/test_devices.sh`): not yet run on a device.

## 2026-11-17: addins are not loaded on Hakai, whose launcher sets LD_PRELOAD itself (user report; fixed offline only)
- First reported in jacob-sabella/mpc-addin-usb-audio#4 (2026-10, MPC One, HAKAI 3.9.1, then 3.10; device, by the reporter)
  and again in jacob-sabella/mpc-addin-remote#7 (HAKAI 3.10): the addin installs, `install.sh` warns that MPC came up
  without it, and MPC never loads it. Hakai's `/usr/bin/az01-launch-MPC` sets its own `LD_PRELOAD` on four lines, one per
  branch (`export LD_PRELOAD="/usr/lib/hakai_driver.so /usr/lib/customBufferSizeMPC.so $CURSOR_SO"`, lines 39/43/49/53 on
  both versions), replacing the list from the `90-mpc-addins.conf` drop-in. Both reporters worked around it by hand: the
  first with `sed -i 's|\$CURSOR_SO"|$CURSOR_SO <so>"|'` on the launcher (still loaded after a reboot), the second with a
  copy of the launcher run through an `ExecStart=` drop-in. The addin READMEs pointed at this installer for a fix; no issue
  was filed here.
- The addin installer now also edits the launcher's own `LD_PRELOAD` assignments when it has any (docs/ADDINS.md, Hakai),
  the way the button-remap patch already does (2026-10-05). It does not copy the launcher, so a Hakai update can't leave
  MPC starting from a stale copy; instead the update drops the edit, and you install the addin again.
- Tested offline only (`tools/test_addin.sh` case 19, in bash and BusyBox 1.36.1 with its applets): not yet run on a Hakai
  device. The test launcher follows the line shape usb-audio#4 read on the device; on those lines the edit gives the same
  result as that reporter's `sed`, which ran on HAKAI 3.9.1 and 3.10.

## 2026-11-13: option values whose labels start with a digit ("1/16", "201") are read by name (offline only)
The wrappers read an engine's option answer with a leading `atoi()`, so `"1/16"` became option 1: the host read back the wrong
option and the control snapped back to its old value (mpc-vst-tape-echo SYNC/REVERB, MPC Live II, MPC OS 3.9.1.2, reported
2026-10-31). Now an exact option name wins and only a fully numeric answer is an index, clamped to the list (`vst2_wrap.c` #859,
`vst3_wrap.c` follow-up). An engine must answer an index as a bare integer: `"1.0"` or `"1 "` falls back to option 0. Offline:
`tools/test_port.sh` PASSED on jn106 and OTT (and tape-echo, djfx2 per #859); no local `vst.json` has a number-only option label
that differs from its index (167 checked). Not yet re-tested on a device.

## 2026-11-13: an Akai SDK build converted by tools/sdk_release.py installs and runs on MPC OS 3.9.1 (device, Force)
SimpleSynth from `vendor/mpc-plugin-builder-sdk` (built with the SDK's `tools/build.py`), converted with `tools/sdk_release.py`; the
armv7 zip's own `install.sh -y` run on a Force (3.9.1). It replaced the hand install from 2026-11-03 (same uid, one MPC.settings entry,
file= `/sdcard/Synths/MPC SDK Examples - VST - Simple Synth/VST/simple-synth-arm32.so`), kept the SDK layout (binary in `VST/`), and
after MPC restarted the plugin was listed under MPC SDK Examples, loaded with its full SDK skin (OSC/FILTER/AMP/LFO pages) and its
"Init Saw" preset, and took notes.

## Facts (verified)

- **The host processes in place**: an effect's `processReplacing` gets the same buffers as input and output, so read each
  frame's input before writing its output. Until 2026-10-31 the wrapper's effect path did not, for block sizes that are not a
  multiple of 128 (Preferences block size 32, 64, 96 or 192): the effect heard its own output instead of the track. Fixed in
  `wrapper/vst2_wrap.c`; `tools/host_test.c` now checks in-place against separate buffers at 32-256 frames. Effect ports pick
  up the fix on their next rebuild.

- `/usr/bin/MPC` contains `"pluginList"` + `"-arm"`, `KNOWNPLUGINS`, `VSTPluginMain`.
- Settings: `/media/az01-internal/Settings/MPC/MPC.settings`. Edit **with `acvs`
  stopped**; back it up first (malformed XML ⇒ MPC resets it to defaults).
- Entry format:
  `<PLUGIN name="X" descriptiveName="X" format="VST" category="Synth|Effect" manufacturer="V"
  version="1.0" file="/sdcard/vst/x.so" uid="<hex uniqueID>" isInstrument="0|1" fileTime="0"
  infoUpdateTime="0" numInputs="2" numOutputs="2" isShell="0"/>`
- Device: armv7l, glibc 2.39 on MPC OS 3.x (2.32 on MPC OS 2.x). Build with an older glibc: `arm32v7/gcc:11-bullseye` (2.31) is what
  `build_port.sh` uses since 2026-10-02; `arm32v7/gcc:12` (2.36) binds some pthread symbols to `GLIBC_2.34` and does not load on 2.x.
- Audio: 44100 Hz, 128-frame period; the engine interface (`wrapper/engine.h`) renders in exactly those blocks.
- AEffect magic must be `'VstP'` (0x56737450). **The forum snippet's magic is wrong.**
- Instruments: set `effFlagsIsSynth`, category 2, answer `effCanDo "receiveVstEvents"`;
  MIDI arrives via `effProcessEvents`.
- Tempo: `audioMasterGetTime` with `kVstTempoValid` works for synced LFOs.
- State: `effFlagsProgramChunks` + `effGetChunk`/`effSetChunk`.
- Skin search path is `SynthContentLocations` in MPC.settings; `/sdcard/Synths` is one of them
  (also `/media/662522/Synths`, `/usr/share/Akai/Content/Synths`).
- Skin folder name `<manufacturer> - VST - <plugin name>` matched. Reference skins:
  `/usr/share/Akai/Content/Synths/*/Plugin Skins/` (e.g. Decimator = simple, Bassline = 4 tabs,
  knobs + `btnBypass` + `slider` + `comboBox` + `Label` + `Focus`).
- `importFiles` in `TUI.json` resolve relative to the skin; use absolute
  `/usr/share/Akai/Content/Synths/...` paths when the skin lives elsewhere.
- Component library: `AKAI Components/AKAI Generic Components.json` (knobBlack/Blue/Green/Grip/
  Point/Red/Silver/Witch/Yellow). Bassline defines its own `btnBypass`, `comboBox`, `slider` locally;
  that's where to copy switch/button/menu definitions from.
- Gen2 (offline, 2026-10-09, from the MPC OS 3.9.1 Gen2 update image's main rootfs, not a device): userland is aarch64 only, `/usr/lib/libc.so.6` is
  GNU libc 2.39, so a Gen2 plugin is a separate aarch64 build with a 2.39 glibc ceiling. See `docs/GEN2.md`.

## Open issues (reviewed 2026-09-25)

1. Note timing is quantised to 128-frame DSP blocks (the engine interface renders whole blocks; MIDI lands
   at the start of the next one).
2. **MIDI-output plugins: MPC OS ignores plugin MIDI out** (tested 2026-09-23 with `poc/midiout.c`).
   MPC never asks canDo `sendVstEvents`/`sendVstMidiEvent` (only `receiveVstMidiEvent`, `bypass`);
   `audioMasterProcessEvents` is accepted silently and the events go nowhere. A plugin can't be picked as
   a MIDI input on another track, and the track's "MIDI send to" only forwards the notes coming *into* it.
   *(Note 2026-11-15: the discard is confirmed by the SDK, docs/host-contract.md:50, and on a stock Live III running 3.10.1, see
   2026-10-31 below. The SDK docs/host-contract.md:75 says the host asks canDo `sendVstMidiEvent` on 3.10.1+, which this 2026-09-23
   probe did not see; its firmware is not recorded here. The outcome is the same either way. See SDK-PORTING.md, "Where we differ".)*
   Transport/tempo via `audioMasterGetTime` do work (flags 0x7fc4, tempo and ppqPos valid), and so does MIDI in.
   **Workaround, verified 2026-09-23 (`poc/midiport.c`):** the plugin opens its own ALSA sequencer client/port
   (`snd_seq_create_simple_port`, CAP_READ|SUBS_READ; link `-lasound`, which ships with MPC OS) and sends notes
   with `snd_seq_event_output_direct`, synced to host `ppqPos`/tempo. MPC's own seq client ("MPC") hot-detects the
   new port, creates a matching input ("<client> <port>") and connects it with no restart. Enable Track on it in
   Preferences → MIDI, then any track can select it as MIDI input. Plugin sequencers/arps can drive other tracks.
   **Force, 2026-10-08 (device):** Maschine Group opened client 130 / "MIDI Out" and MPC subscribed
   (`129:6 "Maschine Group MIDI Out"`), but `MidiDevices.AutoEnableForTracks` was `0` and the port was
   absent from `MidiDevices.Table`. Rec wrote no clip events until that input was Enable Track. Do not
   flip AutoEnable globally on a unit that already has a long MIDI table; add this one port with
   `track: true` or turn Enable Track in Preferences.
   **Maschine Group kit switch (offline, 2026-10-08):** loading another group keeps Empty if Empty was
   selected; if any other pattern was selected, the new group starts on its first pattern.
   **Maschine Group scan (offline, 2026-10-08):** the default walk is only the plugin `groups/` folder.
   Walking `/media` and `/sdcard` listed leftover `.mxgrp` files from the user's own library (a Flumex
   kit under `/media/MPC/M8`) that nobody put in the plugin. Setup → Change folder / Refresh is how a
   copied `Groups/` + `Samples/` tree is added. A group/pattern row tap that arrives as 0 is ignored so
   the automate-off echo of the previous row does not unload.
   **Maschine Group Change folder (offline, 2026-10-09):** `tsize=` + `get=help_6` put a Titillium Value
   label on top of the button, remapped to the help string. The tap set that string param, not
   `root_pick`, so the button did nothing. Skin: a near-invisible hit plate on top of the caption,
   Mouse Down → Toggle Switch, pressed fill `theme_accent`. Needs an MPC restart to load the skin.
   **Maschine Group folder browser (offline, 2026-10-09):** Change folder and Use folder shared
   `root_pick`, so the same press opened the list and immediately committed (empty place list =
   close). Use folder is now `root_use`, and commit is ignored for ~350 ms after open. Refresh
   has no arrow glyph. Folder rows use a lighter tile fill (`color=2a2622`).
   Most likely stock MPC OS behaviour: MockbaMod's MidiLoop (`tkgl_anyctrl_lt.so`) only filters or blacklists
   ports; it doesn't create them. **Still unconfirmed on a stock unit.** Latency is about one audio block
   (direct, unscheduled send).

Resolved (details in the sections below): option params render as image-button radio groups or `popup`s,
not knobs, and `comboBox` menus stay empty for VST2 (see "Native picker"); knob names come from `Label`
`"type": "Name"`; the port builder is generic (`tools/build_port.sh` + `vst.json`, 2026-09-24); custom
layouts render on device (every port since Maze Voice).

## Skin layout facts (verified 2026-09-23)

- Nested pages: several `tabs` entries with the same `fnKeyIndex` and `fnKeySubIndex` 0,1,2…; Q-Link map
  entries use `Tab` = fnKeyIndex+1, `SubTab` = fnKeySubIndex+1 (as in stock DrumSynthMulti).
- Q-Link numbering: the 4x4 grid counts from the bottom row up (stock: top-left control = Q-Link 13). With
  `Bank Direction: Column`, the Force's 8 knobs read bank 1 = Q-Links 13,9,5,1,14,10,6,2 and bank 2 = those +2.
  `gen_vst.py` lays each page out as 2 rows of 8 (row = knob bank) and maps through that order.
- Custom geometry (2026-09-23): `tools/shadow_skin.py` takes a Force Shadow style layout file per port
  (Maze: `mpc-vst-maze/vst/layout.conf`) and emits `TUI.json` with free placement, a per-tab
  background image (frames and labels baked in), a knob filmstrip per radius (128 frames, `numFrames` 127, as in
  stock strips), and on/off images for toggles, triggers and option segments. Shadow canvas y 86..714 maps to the
  1280x628 plugin area. Several `qlinks` lines in one tab become nested pages that share the design but have
  different Q-Link sets. Values are MPC `Label` `Value` components (Titillium; the baked labels use the shadow font).
  Seen on device with every port since.

**No per-plugin "save preset" UI for a VST2 instrument (verified on a Force, 2026-09-27, Monomodule One).**
Saving the whole track Program works and round-trips the plugin's chunk (so the sound is preserved), but MPC has
no separate "save this plugin's preset" action the way it does for native instruments -- the user tried two ways to
reach one and found neither. So a VST2 port's own in-skin preset browser (like Monomodule One's PRESET strip) is
still the only way to give users a browsable, swappable *sound* library shorter of a whole Program; MPC's Program
save/load is the mechanism for keeping/recalling one sound, not for organizing many.

## Beyond synths: apps as plugins (probe run on a Force 2026-09-24)

A VST2 plugin is ordinary native code inside the MPC process, which has root, the network and the
filesystem. force-shadow (LD_PRELOAD in the same process) already makes HTTP calls and writes files from there,
so a plugin should be able to as well. `poc/netprobe.c` checks this on a device: DNS + HTTP, a file write into the
documents folder, `posix_spawn` of `/bin/sh` and of a script on /sdcard (noexec check). Log: `/tmp/netprobe.log`.

Rules for app-like plugins:
- Never block the audio thread: network, disk and child processes go on a worker thread; audio goes through a ring buffer.
- Spawn children with `posix_spawn` (vfork-style), not `fork()`: forking MPC's large, multithreaded,
  real-time process copies its page tables (audio dropouts), and only async-signal-safe calls are allowed before exec.
  The webstream/cratedigger core uses `fork()` in two places (yt-dlp daemon, ffmpeg pipe), so switch those.
- A plugin crash takes MPC down with it, so risky parts (yt-dlp/Python, ffmpeg) belong in a child process.
- UI is only the skin: parameters with display strings, static images, buttons. No text entry, no dynamic lists or
  images. Dynamic text works through parameter display strings, e.g. "Result 1..8" slot params whose value text
  is a track title, and filter enums for genre/style/decade.
- Files the plugin writes appear in MPC's browser; the plugin can't tell MPC to load a program.

Probe results (Force, MPC OS + MockbaMod, 2026-09-24): the plugin runs as **uid 0**. DNS + HTTP work
(example.com 200; api.discogs.com answers 301 to HTTPS, so real APIs need TLS). Writing to
`/sdcard/Force Documents/` works. `/sdcard` is ext4 mounted rw with exec allowed.
**Spawning children:** `posix_spawn` itself works, but the child inherits MPC's environment, and on MockbaMod
units that includes `LD_PRELOAD` of C++ libraries (mockbaMagic.so, tkgl_anyctrl_lt.so) that fail in a plain
process ("undefined symbol _ZSt4cout", exit 127). Always spawn with a cleaned environment (drop LD_PRELOAD).
Stock MPC OS has no such preload.
- HTTPS: MPC OS ships `/usr/lib/libcurl.so.4` (8.x), `libssl.so.3` and `libcrypto.so.3`, so a plugin can `dlopen("libcurl.so.4")` for HTTPS without bundling TLS.

## Dynamic text in skins (verified on a Force, 2026-09-24, `poc/textprobe.c`)
MPC polls parameter **value text** (`effGetParamDisplay`) by itself: a counter the plugin changes with no
notification at all ticks live on a `Label` `Value`. Parameter **names** (`Label` `Name`) also update live when the
plugin calls `audioMasterUpdateDisplay` (opcode 42). So readouts (status, time, now playing), filter names and
result lists can be plain parameters whose display text the plugin changes. Name changes without
UpdateDisplay are untested; call it whenever a name changes.

## Skin studio text: readability findings (2026-09-24, building the jv880 port)
- `label_cmds()`'s baked text (knob/toggle/slider/enum_h/enum_v names) and `shadow_art.c`'s
  `seg`/`button` commands, plus `render_conf_preview.c`'s `frame_box()`/`widget_button()` titles, all
  used a fixed 1.5x scale on the 9x9 bitmap font (`font8x8.h`). That font DOES have lowercase
  (`font_chars` includes a-z), but converted layouts that kept the original all-caps shadow_page.conf
  labels ("CUTOFF", "TVF DEPTH") at 1.5x read as too wide/shouty. Fixed by lowering the scale to 1.15
  everywhere it's used (`shadow_skin.py`'s `LABEL_SCALE`/`text_width`, `shadow_art.c`'s `seg` command,
  and `render_conf_preview.c`'s `frame_box()`/`widget_button()`) and switching generated label/title/
  option text to Title Case (an acronym allowlist keeps e.g. LFO/TVF/FXM from becoming "Lfo"/"Tvf").
  `render_conf_preview.c` is mpc-vst's actual skin-asset renderer (shadow_art.c `#include`s it), not a
  preview-only tool here, but it's a separate hand-ported copy from force_shadow.c's own on-device
  renderer, so this change doesn't touch the real Force's live rendering.
- A long `enum_h` option row (e.g. an 8-option reverb TYPE) reads cramped in one row; wrapping to
  `rows=2` (already-supported layout.conf syntax) once options exceed ~6 fixes it.
- An `env`-style bar/knob group (or any control whose *component bounding box* is taller than its own
  visible art, e.g. a slider's box padded for its value-label text below) must be positioned by that
  box's real height, not by eyeballing the visible art's center — sizing off a frame's own content
  area (skip its title+divider band, ~44px) and computing the component center from the box height
  keeps it from poking into the frame's title text. Diagnosed by comparing a skin's baked `sh_bg_N.png`
  (correct) against `tools/studio.py preview`'s composited output (showed the corruption) — the studio.py
  preview pastes each component's real filmstrip art at its real bounds, so it catches oversized-bounds
  bugs invisible in the background PNG alone.

## Control names: native Label "Name" beats baked bitmap text (2026-09-24)
The font-scale/Title-Case fixes above (previous entry) still read as "monospace" for real words:
`font8x8.h`'s glyphs mostly fill their whole 9-column cell, so trimming the advance to each glyph's
actual ink width (also tried) barely helped -- the letterforms themselves are blocky pixel art, not a
real typeface, so no amount of scale/advance tuning gets genuinely "normal typed font" spacing out of
it. The real fix: MPC's own native `Label` `"type": "Name"` component (same mechanism as the existing
`"type": "Value"` one) shows the assigned parameter's name using MPC's own on-device Titillium Web
font -- real proportional metrics, rendered by the device itself, zero relation to shadow_art.c's
baked font. `shadow_skin.py`'s knob/toggle/slider_v/slider_h defs now include a `_name_label()` sub
alongside the existing `_value_label()`; `label_cmds()` no longer bakes text for those three kinds
(it still does for frame titles and enum_h/enum_v's own group label + per-option segment text, none of
which bind to a single parameter index the way Name/Value can).
Consequence: `tools/studio.py preview` couldn't show this at all (it only drew an outline box for any
`Label`, since it has no access to a real on-device font) -- upgraded it to render actual text for
`Name` labels via Pillow's own bundled scalable font (`ImageFont.load_default(size=...)`, present in
Pillow 10.1+; the `python:3.11-slim` container's `pip install pillow` pulls a recent enough one). Not
pixel-identical to Titillium Web, but proportional and good enough to sanity-check spacing/overlap
offline before ever touching a device.

## Real-device findings from the jv880 skin's first hardware test (2026-09-24)
A screenshot of the actual device (not the offline `studio.py preview`, which can't catch these)
turned up two more bugs, both now fixed:
- **Stepper arrows showed the word "Button"** literally overlapping the arrow glyph. A `_button()`
  with `onImage`/`offImage` = `""` (no asset) makes MPC render a generic placeholder caption instead
  of nothing. Fixed by cropping the arrow glyph already baked into that tab's background (drawn by
  `widget_stepper`/`dot_stepper`) as the tap-zone's own image, instead of an empty string.
- **MPC's bottom function-key tab strip is genuinely unreadable with long qlink bank names.** Nested
  `qlinks "<name>" = ...` banks (multiple sub-pages per tab, docs/PORTING.md) each set that sub-page's
  name in MPC's own tab strip -- and that strip is not sized for 20+ character names, even
  truncated: on device it read as one unbroken, mid-word-truncated run-on across the whole strip
  ("OUTPUT + MACROS (OF CONTROL + BEND / POR TONE 1 WAVE / PITCH + ..."). Stock skins (single qlinks
  bank per tab, e.g. Maze) never exercise this since they only ever show ONE short tab name. **Keep
  every qlinks bank name short (one or two words, no concatenated frame titles)** -- jv880 uses
  "Play"/"Sends", "Patch"/"FX", "Tone N"/"Env N"/"LFO N".

## String-valued display params showed "0" (2026-09-24, jv880: bank/patch name readouts)
`vst2_wrap.c`'s `effGetParamDisplay` unconditionally reformatted every parameter's `get_param()`
string through `atof()` + `snprintf("%.*f", ...)` -- fine for a real numeric display ("63.5"), but
it silently destroys any non-numeric string (a bank name, a patch name, a status message) down to
whatever leading digits `atof` can parse, which for text like "Preset A" or "A.Piano 1" is nothing,
hence the field just showed "0". Fixed with an explicit opt-in: `param_t` gained a `string_display`
field (`gen_vst.py`, from a parameter entry's `"display": "string"`), and `effGetParamDisplay`
copies the DSP's string straight through when it's set instead of reformatting it. Verified against
real ROMs on x86 (`patch_name` -> `'A.Piano 1   '`, `bank_name` -> `'Preset A'`) before redeploying.
A second, related bug: a `stepper`'s displayed text was hardcoded to the SAME parameter it Q-Link
steps (e.g. jv880's numeric `preset` index), when the design wants a DIFFERENT parameter's text
(`patch_name`) shown instead. Fixed by giving `stepper` an optional `get=<key>` attribute (mirroring
Force Shadow's own shadow_page.conf attribute of the same name, dropped during the jv880 conversion)
that binds the text label to its own `"Text"` handle (`_placed()`'s `extra=` param) independent of
the stepper's own `"Data"` handle -- so the arrows/Q-Link still nudge `preset`, but the center text
shows `get_param("patch_name")`.

## bench.sh understates real cost for plugins with a real-time-paced background thread (2026-09-24)
jv880's real synthesis work happens on its own thread (`jv880-emu`), which paces itself against the
actual wall clock to keep a small ring buffer full for real-time playback -- not against how many
`render_block()`/`processReplacing()` calls have happened. `tools/bench.c` has no `sleep`/pacing
anywhere: it calls `processReplacing()` back-to-back as fast as the CPU allows, so a stage that's
*supposed* to represent ~1s of real playback can complete in a few ms of actual wall-clock time. The
background thread, pacing itself to the real clock, sees almost no elapsed time and does almost no
work in that window -- but `threads%`'s formula (`(proc - self) / (nblocks * BUDGET_US)`) divides by
the *real-time-equivalent* duration regardless of how little wall-clock time actually passed, so the
true cost gets divided away to near-zero. Measured on the device: `tools/bench.sh` reported
0.2-0.5% "threads%" for jv880 (a clean PASS), but sampling the real `jv880-emu` thread's CPU ticks
via `/proc/<pid>/task/<tid>/stat` against `/proc/uptime` while it was actually loaded on a track and
playing gave **20.8% of one core, sustained** -- roughly matching force-jv880's own "2.81x real-time"
claim (`1/2.81 ≈ 36%`), and nothing like the bench's number. This is exactly the class of plugin
docs/BENCH.md's own "Limits" section already warns about ("app-style plugins... do their real work in
worker threads... watch `top` on the device instead") -- jv880 just wasn't recognized as fitting that
category until checked directly. **For any port whose real work runs on a background thread paced to
the wall clock (not to render_block() call count), don't trust `bench.sh`'s `threads%` at all** --
sample the real thread's ticks on the device during actual playback instead:
```
u1=$(awk '{print $14}' /proc/<pid>/task/<tid>/stat); s1=$(awk '{print $15}' ...); t1=$(awk '{print $1}' /proc/uptime)
# ...play for N seconds...
u2=...; s2=...; t2=...
# cpu% = (u2-u1 + s2-s1) / 100 (ticks/sec, usually HZ=100) / (t2-t1) * 100
```
Update 2026-09-27 (jv880 v1.0.0, Force): sampling the same thread gave 19.8-19.9% of one core with no notes
and 46.8% over 30 s of chords and held notes. `bench.sh` still passed with p99 3.3% and reported the thread at
2.4%. The thread cost is not fixed: it rises while notes sound.

## Qlink curation for tabs with >16 controls (2026-09-24, jv880 port)
A tab with more controls than one 16-key Q-Link bank needs several `qlinks "<name>" = ...` lines
(already-supported nested-page mechanism, docs/PORTING.md). A naive "first 16 in source order"
split is a bad default for a busy tab: it silently drops every control past the 16th and often grabs
all of one section while missing others entirely (e.g. a Tone tab's Pitch Env only, missing Filter/
Amp Env and both LFOs). Better: group by FRAME first (accumulate whole frame-sections into a bank
until the next one would push past 16, then start a new bank named after the section(s) it holds),
so every control ends up in some bank and each bank reads as one coherent area (e.g. jv880's Tone
tabs split cleanly into "Wave/Pitch + Pitch Env" / "Filter Env + Amp Env" / "LFO 1 + LFO 2", 44
controls in 3 evenly-sized banks instead of losing everything past the first section).

## Stepper "_prev"/"_next" needs a real DSP verb, or a step_of/step_delta opt-in (2026-09-24, jv880)
A stepper's arrows were bound to "<key>_prev"/"<key>_next" as if the DSP understood those literal
keys as increment/decrement verbs -- it doesn't have to. jv880's `preset` has no such verb (only an
absolute `set_param("preset", N)`), so the arrows silently did nothing (confirmed on device, then
root-caused and fixed before touching it again). Two independent fixes, both needed depending on
what the DSP actually offers:
- **A real verb under a different name** (jv880's bank: `next_bank`/`prev_bank`): give `stepper` an
  explicit `prev=<key>`/`next=<key>` override (mirrors Force Shadow's own shadow_page.conf attribute
  of the same name) so the arrows call the real verb directly, while the stepper's own `key` can be
  an inert dummy (Q-Link nudge on it is a no-op).
- **No verb at all** (jv880's preset): a param can declare `"step_of": "<key>", "step_delta": N`
  (gen_vst.py, -> `param_t.step_target`/`step_delta`) to nudge that OTHER param by a fixed amount
  instead -- the wrapper reads its current value straight from the DSP, adds the delta, clamps to
  its min/max, and sets it back. This trigger's own key is never sent to the DSP at all.
Verified against real ROMs on x86 before redeploying: `preset_next` x3 advances the patch (name
text updates each step), `preset_prev` reverses it, `next_bank` switches banks with `patch_name`
updating to match.

## Q-Link banks used to share one screen; frames must stay atomic across banks (2026-09-24, jv880)
Every Q-Link bank of a multi-bank tab rendered the SAME screen -- only the physical Q-Link mapping
differed underneath (`build()`'s `componentsData` was one `kids` list built once per TAB and reused
for every bank's page def). Fine for a stock skin that only ever uses one bank per tab, but not a
real multi-page design (confirmed via user feedback + an offline preview: Play/Sends both showed
Output+Macros+Effect Sends together). Fixed: widgets are grouped into frame-based segments, and each
bank's page gets its OWN background + component list, containing only the frame(s) that have a key
in that bank (a `persistent=1` readout/stepper, e.g. a tab-level bank/patch bar, opts into every
bank without needing its own frame). This makes frame membership a hard constraint: `make_banks()`
(the port's own converter) must never split one frame's keys across two banks, or `build()`'s
"include a frame if ANY of its keys are in this bank" rule pulls the WHOLE frame into both (found
exactly this way: Effect Sends' reverb key had been grouped into the Play bank, so the Sends bank,
which had the frame's OTHER keys, showed the whole frame too -- chorus/tones included).

## Optional real-TrueType frame titles (2026-09-24, jv880)
shadow_art.c's baked 9x9 bitmap font, even Title-Cased and tightened (see the font-spacing entries
above), is blocky pixel art, not a real typeface -- there's a ceiling on how good "normal typed
spacing" can look baked that way. `vst.json`'s optional `"title_font"` (a `.ttf`/`.otf` path) makes
`shadow_skin.py` draw frame titles with a real font via Pillow instead: the background script emits
`frameblank` (box only, no baked text) and a PIL pass draws the title afterward once the PNG exists.
Off by default (`SHADOW_TITLE_FONT` unset) -- every existing port keeps its exact current look.
Google Fonts' GitHub repo (`raw.githubusercontent.com/google/fonts/main/ofl/<name>/<Name>-Regular.ttf`)
is a reliable direct-download source when `fonts.google.com/download` itself returns an HTML page,
not a zip, for the same request.

## A static param bound silently clamps a value the DSP tracks dynamically (2026-09-24, jv880)
`preset`'s declared VST range was `min=0, max=127` (an early guess, back when only internal patches
were being tested). The real total is 4133 once all 19 SR-JV80 expansions are loaded on this
device (`get_param("total_patches")` has the live number). Any patch index above 127 -- which is
almost every expansion-backed patch, since internal-only patches stop at 191 and expansions start
past that -- got silently CLAMPED back to 127 by the step_target mechanism's own
`if (cur > tp->max) cur = tp->max`, landing in "Preset B"'s own internal-bank range. From the
user's side this read as "stepping patches while in an expansion keeps reverting to Preset B" --
a real, reproducible bug, not a display glitch, and the DSP's own num-patches count was never wrong;
only the WRAPPER's static idea of the param's range was. Same caveat as `expansion_index`'s
declared range: a VST param's bound is fixed at build time, but the real count is device/ROM-set-
dependent, so this needed a generously oversized static max (8191), not the exact number -- a
future refinement could read the live count via `get_param("total_patches")` at clamp time instead
of trusting the static declaration, for a port where this matters more precisely.

## A readout bound elsewhere (get=) needs audioMasterUpdateDisplay to ever refresh (2026-09-24, jv880)
Found live on a real device: patch_name/bank_name-style readouts (a stepper's get= binds its
displayed text to a DIFFERENT param than the one it steps, via a separate "Text" handle -- see the
"shows 0" entry above) painted correctly ONCE, then never updated again, regardless of whether the
underlying param changed via the stepper's own arrow tap or a direct Q-Link turn on the stepped
param. Root cause: such a readout is deliberately given a degenerate min==max range (its own
reported normalized value never changes, since nothing should ever Q-Link-nudge it meaningfully),
so MPC has no value-change signal telling it to re-poll THAT param's display text just because some
OTHER param changed it indirectly -- there's nothing to notice.
`audioMasterUpdateDisplay` (opcode 42) is the fix, already documented above as refreshing a Label
"Name" -- calling it makes MPC re-poll everything currently displayed, sidestepping the fact that it
has no way to know get='s cross-parameter dependency exists. **Not safe to call directly inside
setParameter()** though: this repo's wrapper already has an established rule against re-entering the
host from inside its own call to us (`w->release[]`'s existing comment, same reasoning -- momentary
triggers already defer their own `audioMasterAutomate` call to `processReplacing()` for exactly this
reason). Added a `need_update_display` flag alongside it, consumed the same way: coalesced to at
most one `audioMasterUpdateDisplay` per audio block, regardless of how many params changed within
it. Worth remembering for ANY future `get=`-bound (or otherwise cross-parameter-dependent) readout:
it needs this call somewhere, or it will only ever show its initial value.

## A continuously-nudgeable control on a synchronous, expensive DSP action can "hang" the plugin (2026-09-24, jv880)
Reported on device as "banks and patches hanging, says loading emulator". Root cause: jv880's
`jump_to_expansion` does a synchronous 8MB `memcpy` (plus a first-access disk read+unscramble --
measured ~900ms against real ROMs) with no debounce, and it was bound to a plain continuously-
nudgeable `knob`. One touch/turn gesture can fire several `setParameter` calls in quick succession
(each a real, distinct value along the drag), so a single knob nudge could queue up multiple ~1s
synchronous DSP calls back to back -- easily several real seconds of apparent hang. Notably, the
same DSP's own `preset` parameter handler already defers/debounces a cross-expansion patch change
by design (~9ms) for exactly this reason; `jump_to_expansion` just didn't have the same protection.
Fix was two-sided: added real `next_expansion`/`prev_expansion` DSP verbs (one bounded transition
per call, mirroring `next_bank`/`prev_bank`) and switched the control to a `stepper` -- an arrow tap
is structurally one discrete UI event, so it can't flood the DSP the way a knob drag can. **General
rule for a port: any VST parameter whose DSP-side `set_param` does real, slow, synchronous work
should be a discrete trigger/stepper, never a continuously-nudgeable knob or slider** -- a knob's
whole *value range* being reachable by one drag gesture means the DSP has to be able to absorb many
rapid calls, which is a much stronger requirement than "one value change is affordable".

## Split-screen Q-Link banks: tried, reverted -- the real fix was one bank per tab (2026-09-24, jv880)
The "every bank shows the same screen" architecture (see the section above) was built out into
real separate-screen pages, then reverted after user feedback on the actual device: a small tab
(Play/Sends, 17 controls -- one over the 16-key Q-Link limit) read as needlessly fragmented across
two screens when it fit comfortably on one combined page (this is, after all, exactly how the
original shadow page worked -- several Q-Link banks, one screen). The per-bank-page mechanism
(frame-based segments, `persistent=1`) was reverted entirely rather than left as a half-used code
path.

That combined-screen revert still left MPC's own sub-page NAVIGATION in place (the dots/arrows
letting you swipe between Play and Sends), even once their content was identical -- confirmed with
the user this was still the actual complaint, not just a display bug, before changing anything
further. The real fix isn't in mpc-vst-plugins' shared tooling at all: a tab only gets multiple
Q-Link pages because its OWN `layout.conf` declares multiple `qlinks "..." = ...` lines --
`shadow_skin.py` just does whatever the layout asks for. So a port that wants ZERO sub-page
swiping, even for a genuinely busy tab (jv880's Tone tabs, 44 controls), emits exactly ONE
`qlinks` line per tab, capped at 16 keys by priority (a main knob or an envelope LEVEL first, an
envelope TIME or enum selector next, a toggle/trigger last) -- the rest stay on screen and
touchable, just without a dedicated Q-Link knob. Confirmed directly with the user which tabs
should get this treatment (all of them, accepting that Tone tabs lose knob access to roughly half
their controls) rather than guessing a third time on a design question this session had already
gotten wrong twice.

## Dotted-arc knobs (2026-09-24, jv880)
shadow_art.c's `knob_body()` drew a solid ring; changed to a dotted arc (dot count/size scale with
radius) to match the JV-880 shadow mockups' "dark knob, green dotted arc, small pointer" look. Only
in shadow_art.c (this repo's own offline asset renderer) -- force-shadow's shared, on-device
`render_conf_preview.c` keeps its plain ring, so this doesn't touch how any real Force page looks.

## No draggable/graph widgets in plugin skins (checked 2026-09-24)
Pulled and inspected several stock `TUI.json` skins off the device, including AIR's own **TubeSynth**
(which has real ADSR envelopes) and **Electric**/**Hype**. The full set of distinct `type` values across
them is only knobs (`greyKnob`, `blueKnob`, `hypeKnobLarge`, …), `comboBox` variants, `fader`, `Button`,
`switchButton`, `bypassButton`, `Label`, `Value`, `Image`, `Decorator` — no graph/curve/XY-pad component
anywhere. So a Force Shadow-style draggable envelope graph (`env` widget) is not portable: Shadow can draw
one because it owns the whole touchscreen framebuffer and its own touch driver, but MPC's plugin skin is a
declarative JUCE component list bound directly to VST parameters, with no custom-drawn/gesture widget
escape hatch. Even TubeSynth, which needed one, uses plain knobs per envelope stage instead. Port envelope
UIs as knob rows (time/level per stage), not graphs.

## Native picker (menu overlay): not available to VST2 (tested 2026-09-24, `poc/menuprobe.c`)
MPC's menu overlay (`comboBox` / `Show Overlay "menu overlay"`) opens **empty** for VST2 parameters. MPC never
calls `effGetParameterProperties` (opcode 56; absent from the probe log), and a `<plugin>.vstxml` ValueType next to
the .so made no difference. Use image-button selectors (`enum_h`/`enum_v`) or steppers instead.

**Why Hype/TubeSynth's setup tabs look like they use it (checked on-device, 2026-09-24):** their
`TUI.json` (`/usr/share/Akai/Content/Synths/AIR Music Technology - MPC - {Hype,TubeSynth}/Plugin Skins/`)
does bind real `comboBox`/`blueComboBox` components straight to a plugin parameter (e.g. Hype's "Mode",
"Legato Mode", "MW Dest", "Ctrl LFO Shape"; TubeSynth's "Polyphony" is a `blueComboBox`), with no
option-text list embedded in the skin JSON — so the value list has to come from somewhere live, same
shape as our probe expected. But **Hype and TubeSynth are not external VST2 plugins at all**: there is
no `Hype`/`TubeSynth` `.so` anywhere under `/usr`, they never appear as `PLUGIN` entries in
`MPC.settings`, and `strings /usr/bin/MPC` shows them as internal DSP part types (`H3Part Type='Hype'`,
`Type='AnaloguePoly' Name='TubeSynth'`) baked directly into the MPC binary alongside AIR's other stock
instruments (Bassline, TubeDrive). They just reuse the VST-plugin-skin *format* (`TUI.json`,
`localComponentDefinitions`, the same component type names) for their UI. Because MPC owns the DSP
object directly with no VST2 ABI in between, it can supply the picker's live value list itself —
something a real, external, VST2-loaded plugin (including ours) structurally cannot get MPC to do,
since that path never calls `effGetParameterProperties`. Conclusion unchanged: for a real plugin, the
native picker is not available — this only rules out one theory for why *stock* skins can use it.

**Retest with a correct `.vstxml` (2026-09-24): still empty.** The first probe's `.vstxml` was malformed for
JUCE: `juce::VSTXMLInfo` (compiled into `/usr/bin/MPC`, as are `VSTParametersStructure`/`numberOfStates`)
only parses children of `<VSTParametersStructure>`, and the `<ValueType>` sat outside it, with no
`numberOfStates`. Fixed file (`poc/menuprobe.vstxml`, ValueType inside, `numberOfStates="4"`, plus a
states-only param) **was** read: MPC called `effGetParamName` only for the one param not in the xml, so JUCE
took names (and so the value strings) from it. All four menus still opened empty. So MPC's menu overlay
does not use JUCE's hosted-parameter value strings for a VST2 param; the list only exists for MPC's internal
instruments. Don't retry `.vstxml` / parameter properties.

## Conditional visibility works for VST2 params: `IndexedEnabling` (tested 2026-09-24, `poc/menuprobe_skin.py`)
A component's `bounds.additionalInvalidatingHandles: ["IndexedEnabling/<i>/<N>/Parameter <p>"]` shows it
only while parameter p, read as an N-way choice, is at index i (stock use: AIR Amp Sim swaps its whole
background image per amp model; also AIR Diff Delay, TouchFX, Hype's GUI-Popout). On the probe, four stacked
Value labels per param with `IndexedEnabling/0..3/4/Parameter p` showed exactly one at a time, following the
knob, for both a param with `.vstxml` states and one without — so MPC computes the index from the skin's N
and the normalized value itself; the plugin needs no metadata. Stock skins pair it with
`showWhenDataModelInvalid: "Show"`. Opens up: mode-dependent panels (show a different control set per osc
type), pictures that follow a value (per-waveform image), and a self-drawn pop-up picker (a hidden "open"
param toggled by tapping the field, an option list visible only while it's open).

**Pop-up picker prototype: works (2026-09-24, probe's PICKER tab).** Field = local component with
`Mouse Down`/`Enter Pressed` → `Toggle Switch` on the "open" param (Data handle), showing the enum's value via
a second `Text` handle. Panel image + one radio-group `Button` per option (bound to the enum), all with
`IndexedEnabling/1/2/Parameter <open>` and placed after the other page components. On device: tap opens it;
a visible panel takes the touch over a control underneath (no pass-through); a hidden panel takes no touches.
Auto-close: the plugin clears "open" when the enum is set while open and reports it with
`audioMasterAutomate(open, 0)` from `processReplacing` (not from inside `setParameter`); MPC re-evaluates the
visibility and the panel closes. Caveat: a Q-Link nudge of the enum while open also closes it (the plugin
can't tell a touch from a Q-Link).

**Now a layout control: `popup` (2026-09-25).** `shadow_skin.py` `popup cx= cy= w= h= key=<enum> [cols=]`;
the list opens below the field, else above, adding columns until it fits. `gen_vst.py` appends a hidden
`<key>__open` param (`popup_of` in params.h); `vst2_wrap.c` keeps it locally (not sent to the DSP, not in the
chunk) and closes it only on an exact option value, so a Q-Link nudge (between options) leaves it open.
**Verified on the Force 2026-09-25** (Maze Voice test build, LFO1 SYNC DIV as an 8-option popup): opens as a
two-column list under the field, a pick closes it and shows the choice, a Q-Link turn steps the value with the
list left open.

**Rolled out (2026-09-25; seen working on a Force the same day):** `studio.py auto` picks `popup` for 7+
options. Ports: Maze (LFO sync divisions), JV-880 (reverb type), Acid (scale, root, regen) and Euclidier (lane
divisions, randomise lane); the last two have hand-written wrappers and use `wrapper/popup.h`. Not used where a
list is filled at run time (Crate Digger's genre/style steppers): popup option text is baked into the artwork.
The artwork font gained `#` (force-shadow fa456fc), so note names like C# show; it still has no brackets.

**Mode panels: `when=<param>:<option>` (verified on a Force 2026-09-25, "Maze Skin Test": LFO1 SYNC swaps the RATE knob for a SYNC DIV popup and shows mode-only art).** Any layout line
can carry it. Its components get the same `IndexedEnabling/<option>/<count>/Parameter <p>` handle (with
`showWhenDataModelInvalid: "Show"`) as the popup list; its baked parts (frame, title, text boxes, group labels)
are drawn into a per-mode image, the page background redrawn with that mode's parts and cropped to them, placed
over the base background (which leaves them out). A popup's list itself isn't tagged, so a list left open
while the mode changes stays open until a pick.

## Browser-rendered artwork (verified on a Force 2026-09-25, "Maze Skin Test")
`tools/html_art.py` takes shadow_art.c's stdin commands and draws them as SVG in headless Chromium (Playwright
1.47, `tools/html_art/Dockerfile`), so the layout and skin builder are unchanged. Maze Voice's whole skin renders
in about 7 s. Differences that matter on a device: knob/slider filmstrips and the images of toggles, buttons and
option segments are **RGBA** (transparent edges, so they sit on art); stock skins' filmstrips are PNGs with
alpha, and MPC also honours alpha in a `Button`'s on/off images: controls showed clean edges over a gradient.
Real fonts, `art_css=` restyling and `art file=` SVG art all showed as previewed. Backgrounds, mode images and popup
panels stay opaque. `art file=` (SVG art) is only drawn by this renderer; shadow_skin refuses it otherwise.

## Patching MPC's own picker: not practical (checked 2026-09-25)
`/usr/bin/MPC` links JUCE statically and is stripped (no `.symtab`); of ~8000 exported dynamic symbols none
names a menu/overlay/combo/parameter class (only ~92 JUCE-related, all typeinfo/vtables of unrelated
templates). So `LD_PRELOAD` interposition can't reach the code that fills the menu overlay; the only route
would be reverse-engineering the 73 MB `.text` and patching it in memory per firmware build — crash risk to
MPC and breaks on every update. The skin-drawn `popup` covers the need.

## `.so` update without restarting MPC (verified 2026-09-24, menuprobe)
Replacing `/sdcard/vst/x.so` (staged `.new` + `mv`) and then removing **every** instance of the plugin and
inserting it again loaded the new build (version line in the probe log), no MPC restart. JUCE drops the module
once its last instance is gone and re-opens it on the next insert. A restart is still needed for a new
`MPC.settings` entry.

## Skin fonts: Titillium Web + Roboto only (tested 2026-09-24, `poc/menuprobe_skin.py`)
`Label` components name their font per component (`textStyle.font.name/style/height`). Stock skins use
`Titillium Web` (Regular/SemiBold/Light/Italic…) and `Roboto` (Regular/SemiBold); both are embedded in
`/usr/bin/MPC` in every weight, and both render. `Liberation Mono`/`Liberation Serif` (installed in
`/usr/share/fonts/ttf`, a fontconfig dir) and a bogus name all fell back to Titillium, so MPC does not resolve
system fonts by name and installing a `.ttf` on the device won't give skins a new native font. Choice for
live (value/name) text: those two families at any weight/size. Any other typeface has to be baked into PNGs
(`vst.json` `"title_font"`).
*(Note 2026-11-15: superseded in part. The SDK lists three families, Titillium Web, Roboto and Nexa, and says an unknown name renders as
Titillium Web: SDK docs/ui-reference.md:131-139. The fallback finding above agrees. Nexa was never tested here, on 3.9.1 or the Force.)*

## VST3: not supported by MPC OS (checked on a Force, OS base 5.0.17, 2026-09-24, `tools/probe_device.sh`)
MPC's JUCE host has only `juce::VSTPluginFormat` compiled in. The binary has no `VST3PluginFormat` /
`VST3PluginInstance` RTTI and no `GetPluginFactory` string (which JUCE needs to load any VST3 module), and no LV2
either. The only `VST3` / `.vst3` strings are JUCE's wrapper-type names and a desktop-project file-extension list.
So a VST3 bundle can't be loaded, whatever the settings say, and VST3 value lists can't fix the empty picker.
Rerun the probe after firmware updates and on other models.

## MIDI-generator VST wrapping a standalone-process engine (Force Acid, 2026-09-24)
Force Acid (`force-acid`, a MockbaMod standalone process using RtMidi + a timer thread as its own
"chain host" for `acid_core.c`) ports to a VST2 the same way as a block-rendering engine for
the MIDI-out and clock problems, but needed a hand-written wrapper (`force-acid/vst/acid_vst.cpp`, not
`wrapper/vst2_wrap.c`, which assumes `render_block` audio DSP): `tools/gen_vst.py` still generates
params.h + the skin from a hand-written parameter file (transcribed from the standalone
build's CC table, kept in sync by hand) since that pipeline only cares about the key/name/min/max/options/
momentary shape, not the real host API.
- **Clock, without a physical MIDI cable:** the standalone build derives BPM/transport from real 0xF8/
  0xFA/0xFC MIDI clock (EMA of inter-pulse interval). A VST host hands this over cleanly instead:
  `audioMasterGetTime` gives exact `tempo` and `ppqPos`. The first port synthesized the same 24-PPQN clock byte
  stream from the ppqPos delta each block and let the core count pulses; **that is superseded (2026-10-08):
  pulse counting keeps the step phase relative, so a lost pulse, a mid-song start or a loop wrap shifts it
  for good. Place each step from `ppqPos` instead -- see docs/MIDI_TIMING.md** (mpc-vst-acid PR #8 does, unreleased as of 2026-10-08; the core
  only needed a 0xF9 "step boundary" message and the wrapper owns the grid).
- **Host API with no instance argument** (`host_api_v1_t.get_bpm`/`get_clock_status`, acid_core.h): fine
  to leave process-wide (one set of atomics, `move_midi_fx_init` called once), since MPC has one shared
  transport for every plugin instance anyway -- matches host_shim.cpp's own simplification.
- **MIDI out still needs the ALSA seq port workaround** (see "MIDI-generating plugins" above):
  `effProcessEvents`/VST MIDI out reaches nowhere, so generated notes go out `snd_seq_event_output_direct`
  from inside `processReplacing`, same as `poc/midiport.c`. Silence is written to the VST audio outputs
  (`numOutputs=2`, no DSP) since the plugin only exists to reach MPC's plugin-parameter automation and the
  MIDI routing UI.
- **Chunk save without a "state" key in the core:** upstream/host_shim has no preset serialisation
  (DESIGN.md's own "Known limitations"), so the wrapper builds its own `key=value;...` chunk from every
  non-momentary param's `get_param()` and replays it with `set_param()` on `effSetChunk` -- no core changes.
- Bench: **an app-style/MIDI-generator plugin's own work (clock synthesis + ALSA send) happens inside
  `processReplacing`** here (not a background thread like Crate Digger's stream player), so unlike Crate
  Digger, `tools/bench.sh` *does* exercise the real per-block cost. x86 local run (relative numbers only):
  PASS, worst block 2.0%, p99 0.1%. **Device run (Force, 2026-09-24): PASS, worst p99 0.7%, worst block
  1.4%, threads 0.0%** -- comfortable headroom for several instances alongside a live project.
- Verified with x86 host test under ASan/UBSan (two instances, enum/float param round-trip, a 400-block
  synthesized-clock run, chunk round-trip), an offline skin preview (`tools/studio.py preview`), and
  `tools/bench.sh` on a real Force. Installed and registered on a Force 2026-09-24 (`.so` on
  `/sdcard/vst`, skin on `/sdcard/Synths`, `pluginList-arm` entry added, `MPC.settings` backed up first).
  User plugin-list/insert/play/Q-Link/save-reload test on the touchscreen still pending.

## A skin needs its app's own theme copied in, not left at the tool's default (Force Acid, 2026-09-24)
Force Acid's first skin pass built and previewed without error -- correct layout, correct controls,
looked like a plausible plugin skin -- but didn't look anything like the real force-acid shadow page
(which is yellow chassis / red buttons / dark knobs, from `addon/shadow_page.conf`'s `theme_*` lines).
Cause: `vst/layout.conf` had no `style=`/`theme_*` lines at all, so `shadow_art` rendered with its own
generic default palette (cream knobs, dark plate, orange accent) -- the same palette Crate Digger's and
Maze's *un-themed* previews would also fall back to, except those two ports happened to copy their
source app's theme into `layout.conf` already, so the gap wasn't visible before. Fix: copy the
`style=`/`theme_*` block from the app's own `addon/shadow_page.conf` verbatim into the top of the
port's `layout.conf`. Mechanism: `shadow_skin.py`'s `build()` sends the whole layout file to `shadow_art`
as `theme|<layout.conf>`, which loads it with `render_conf_preview.c`'s own `load_conf()` -- the exact
theme system force-shadow's on-device renderer uses, every `theme_*` key, not just the dozen or so
`apply_theme()` uses Python-side for label text colour. This is now step 1 of docs/PORTING.md's Skin
section and called out in the skill's "Custom layouts from Force Shadow pages" section -- do this before
laying out a single control, and always compare the preview against the app's own screenshot/mockup
(not just "does this look like a plausible skin") before calling a skin done.

## DX7 port: moved to sd88me/mpc-vst-dx7 (2026-09-25)
Its findings (a retired control-socket attempt, then an in-process schwung-dx7 build that works) are in that
repo's `docs/NOTES.md`. The generic lessons are in `PORTING.md`: check for an in-process engine build before
writing a control-socket wrapper, and check an engine's data-folder convention under `MODULE_DIR`.

## No `Envelope`/`EnvelopeOverlay`/`XYPad`/`Plotter` component type in any stock skin (checked 2026-09-25)
Re-ran the "No draggable/graph widgets" check (2026-09-24) more broadly per a reverse-engineering reference
claiming these are real, template-verified component types (with a specific `envelopeName: "Pitch"` example).
`grep -rl '"Envelope"\|"EnvelopeOverlay"\|"XYPad"\|"Plotter"' "/usr/share/Akai/Content/Synths/"*/"Plugin
Skins/TUI.json"` on the Force found exactly one hit: AIR TubeSynth. Inspected it directly — both occurrences
are a **tab name** (`"tabName": "Envelope"`, TubeSynth's ADSR screen) and that tab's own `componentName`
field, not a `"type"` value; grepping every stock `TUI.json` for `"type": "Envelope..."` / `"XYPad"` /
`"Plotter"` (any file, not just the one hit) found zero matches anywhere. No stock instrument has a "Pitch"
envelope skin component. This confirms and extends the earlier finding: not just "TubeSynth's own ADSR UI
uses knobs instead" but "no shipping `TUI.json`, in any panel of any instrument, defines a component whose
`type` is Envelope/EnvelopeOverlay/XYPad/Plotter" — the reverse-engineering reference's terminal-component
list for these four does not match what's actually on this device. ROADMAP's Envelope/XYPad/Plotter item
resolved as **not available**, same conclusion as the native menu picker.
*(Note 2026-11-15: superseded. What this entry shows is that no stock skin uses these types, not that MPC cannot draw them. The SDK
documents Envelope, XYPad, Meter and Plotter (SDK docs/ui-reference.md:1216-1391, the last three marked "less tested" at :1318,1333,1360),
and Envelope works on hardware in our SDK ports (SDK-PORTING.md sections 3 and 4, "Envelope"). XYPad, Meter and Plotter are untested here.)*

## KnobOverlay: works for VST2 params (verified on a Force 2026-09-25, Maze Voice)
Every knob/slider/stepper this repo builds already fires `Show Overlay "knob overlay"` on Double Click and
Enter (`shadow_skin.py`'s `_action`), but nothing had confirmed what actually renders. Double-clicking a
knob on an installed port (Maze Voice) on a real device: an overlay **does** appear, and it's fully
functional for a real VST2 parameter — shows the current value, shows the parameter's name/label, lets you
set a value directly from the overlay (drag/tap), and reflects a live Q-Link turn or an
`audioMasterAutomate` change from the plugin itself while it's open. Unlike the menu overlay (empty for
VST2, NOTES.md "Native picker"), this native overlay only needs the bound `Data` handle's normalized value
— no `effGetParameterProperties`/value-list dependency — so it plausibly worked as shipped the whole time.
ROADMAP's "Native overlays" item resolved for `KnobOverlay`.

**`NumericOverlay`: not a real overlay name (tested 2026-09-25, "Maze Skin Test").** Patched the already-
installed test skin's knob actions from `Show Overlay "knob overlay"` to `Show Overlay "numeric overlay"`
(every knob, reverted after) and tried it on a real device: a blank black overlay panel appears with no
content, and it doesn't dismiss on a second double-click or Enter the way the working `knob overlay` does —
had to navigate to a different menu and back to clear it. So `"numeric overlay"` is not a name MPC
recognizes for a typed-entry keypad (or any working overlay); it just falls into some default/broken empty
panel state. No native typed-value-entry overlay found under this name for VST2 params. Don't build on it;
`popup`/steppers stay the only precise-value input this repo has.

## Native `Meter` component: breaks the whole page, not just left unrendered (tested 2026-09-25, `poc/meterprobe`)
Built a small test port (`poc/meterprobe`: `engine.c` free-runs a ~2s sawtooth "Level" param with no user
input, `layout.conf` a single `meter ... look=native img=... peak=...` widget) to check the experimental
native `Meter` component (`tools/shadow_skin.py`'s `look=native` path, ROADMAP "A native Meter component",
merged unverified on `claude/native-meter-prototype`). Installed on a Force: **the whole plugin screen came
up blank/broken** (frame, title and the readout below the meter never appeared either), not just a missing
meter widget — MPC's own log only showed `Initialising VST: meterprobe` with nothing after, no crash, no
error text. Isolated with a same-layout rebuild swapping the native `Meter` for the existing (already
"built", NOTES "Control looks and images") filmstrip-fake `meter` (`strip=`/`frames=`, a plain `Knob`
component with `knobType: "FilmStrip"`) and nothing else changed: that skin rendered completely normally
(frame, meter art, readout all visible). So the JSON-level guessed `"type": "Meter"` component (`direction`,
`invert`, `inactiveImage`, `peakImage`/`peakHandle`) isn't just inert — MPC's TUI parser appears to fail
constructing the whole page when it hits an unrecognized top-level component type, unlike an unrecognized
*attribute* on a known type (which is silently ignored elsewhere in this repo's skins). **Conclusion: the
native `Meter` component as guessed from the reverse-engineering reference does not work on a real device
and should not be used** — ROADMAP's ports both this item and the filmstrip-fake `meter`'s design stays the
only working way to show a live level.

## Engine-driven parameter changes never reach the display: a `wrapper/vst2_wrap.c` gap, not an MPC limit (tested 2026-09-25, `poc/meterprobe`)
Same test port, filmstrip `meter` version (renders fine, see above): with the meter's "Level" param free-
running inside `engine.c`'s `render()` (called continuously — confirmed by testing with the transport
actually playing, not just sitting on the edit screen) neither the meter bar nor the "Level" readout text
next to it moved at all, even over several seconds of playback; touching/swiping the meter did make it
jump immediately to wherever the touch landed and updated the readout at that instant, but the free-running
value underneath was never reflected. This looks like it contradicts NOTES.md's "Dynamic text in skins"
entry (2026-09-24, `poc/textprobe.c`) that MPC polls a parameter's display text on its own with no plugin-
side notification — but the mechanism is different: `poc/textprobe.c` is a **hand-written** AEffect whose
`effGetParamDisplay` case (opcode 7) computed its text live from a counter on every call MPC made, and
separately called `master(e, audioMasterAutomate, ...)` once a second regardless of any touch. This repo's
**generic engine wrapper** (`wrapper/vst2_wrap.c`) is different: `setParameter()` sets `w->need_update_display`
and defers `audioMasterAutomate`/`audioMasterUpdateDisplay` calls to the next `processReplacing()` block
(`run_block()`, `w->release[]`/`need_update_display` handling) — but that flag is **only ever set from inside
`setParameter()`**, i.e. only in response to a host-initiated change (a touch or a Q-Link turn). Nothing in
`render_frames()`/`run_block()` calls back into the host when the DSP engine changes a bound parameter's
value on its own between host-initiated calls, so MPC is never told to re-poll — it's not that MPC can't
redraw a live plugin-driven value (textprobe already proved it can), it's that **this repo's generic wrapper
has no code path that reports an engine-driven change to the host at all**. A future engine-driven readout
(a meter, a "now playing" field whose text the plugin changes on its own with no user touch) built on
`engine.h`/`vst2_wrap.c` needs a new mechanism — e.g. the engine flagging "this key changed" and the wrapper
calling `audioMasterAutomate`/`audioMasterUpdateDisplay` from `run_block()` regardless of `setParameter()`
having fired — that doesn't exist yet. ROADMAP's "Meters" question (does MPC redraw a FilmStrip live from an
engine-set value) stays open for a genuinely live meter; this finding narrows it to a wrapper gap, not an
MPC limitation.

## CPU layout (Force, 2026-09-24)
RK3288, 4x Cortex-A17 @ 1.8 GHz (governor `performance`), `isolcpus=2-3`. MPC runs `AudioWorker0-3` (SCHED_FIFO),
one pinned per core, plus `Audio Processing` (prio 20). Plugins run on these workers, so tracks spread across
cores. `tools/bench.sh` measures a plugin against the 2902 µs block (docs/BENCH.md).

## Skin design lessons from the jv880 redesign (2026-09-26, verified on a Force)

**List tiles: the on/off state must not be the tile's text.** A `list` tile is bound to a string param whose
`get_param` is the tile's label. The wrapper derived the tile's value with `atof()` on that text, so any name that
started with a digit ("01 Pop", "10 Bass") read as 1 and drew the "on" border, while "Preset A" read as 0. Symptom:
highlights on some tiles and not others, on both lists. Fix (wrapper + DSP convention): for a `string_display`
param the wrapper first asks the DSP for `<key>_on` ("1"/"0") and uses that as the value, falling back to the old
path if the DSP returns nothing. The DSP answers it with real selection state (jv880: `bank_slot_N_on` = browsed bank,
`patch_slot_N_on` = loaded patch). MPC does not re-read a button's value on `audioMasterUpdateDisplay`, so
`run_block` also calls `audioMasterAutomate(i, value)` for each such param whenever its `_on` value changes
(`last_on[]` caches what the host was told). Without that push the highlight showed only sometimes.
  Follow-up (2026-10-08): MPC calls `setParameter` from inside that `audioMasterAutomate`. Fed back into the
  engine, the row that just turned off is selected again, so a tap above the current row never sticks and a
  long list only highlights. The wrapper now ignores that echo (the same index and value it just pushed).
  A real row touch changes the skin's host-side `Toggle Switch` before `setParameter`; the wrapper must copy
  that value into `last_on` when the call arrives. Otherwise the cache still thinks the row has its previous
  value and may never correct it, leaving several rows lit. With the cache synchronized, the next `<key>_on`
  poll turns the previous row off and leaves only the engine's single selection on.
  For lists whose rows are mutually exclusive by definition, `list select=<param> select_n=<N>` avoids that
  independent-switch state entirely: every row is a button in one radio group bound to the shared integer
  parameter (0 = none, 1..N = row). Until that lands in the skin builder, a row tap must ignore value 0
  so the automate-off echo of the previous row does not become a new selection.
  Follow-up (2026-10-01, Chordsmith): that push only ran after a parameter set, so a tile whose `_on` changed
  from MIDI alone (a pad plays a chord, nothing on screen touched) never lit. `housekeeping()` now polls every
  `_on` every 10 ms (441 frames) and pushes a change with `audioMasterAutomate` plus an `UpdateDisplay`;
  verified on the device: the tile lights while the pad is held and goes dark on release. A second poll, every
  100 ms (4410 frames, counted on its own whatever the block size), hashes every text readout's value and asks
  for an `UpdateDisplay` when it changed: on a page without tiles a chord
  name played from MIDI stayed stale until something else was tapped (seen in a screen recording). Skin side:
  `theme_tile_on=RRGGBB` fills the selected/sounding tile (default: the LCD fill, border only) and
  `list ... order=pads` numbers the rows from the bottom like a pad bank (pad 1 bottom left).

**The orange box on a control is the Focus subcomponent, not the Q-Link bounds.** `_focus()` in `shadow_skin.py`
adds a `WhenFocussed` outline plus a faint white fill sized to the control's whole placed slot (about 130 x 155 for a
knob or slider), so on dense envelope pages it spilled over neighbours and the frame below. `hideQLinkBounds` only
sets a per-component flag and did not remove it; zeroing `qlinkBoundsData` did not either. What worked: make the
focus style transparent (`backgroundColour` and `outlineColour` `00000000`, `outlineThickness` 0). List tiles keep
their selected look because that is baked into the tile image, not the focus ring. Page `qlinkBoundsData` is now
`"0 0 0 0"` and every `hideQLinkBounds` is true.
**Per-column outlines, opt-in (MPC One, 2026-09-30, MPC Plaits):** with `qlink_bounds=column` in the layout, pages get
one `qlinkBoundsData` rectangle per Q-Link column (slots 1-4, 5-8, ...) and `hideQLinkBounds` is false, as in stock skins
(AIR OPx-4): MPC outlines the column the Q-Links drive, and each press of the MPC One's Q-Link button moves the outline to
the next one. Buttons count toward their column's box. The orange box above was the Focus outline, so hiding the bounds
was never needed to fix it; still, the outline is only checked on an MPC One, so the default stays "0 0 0 0" and hidden.

**Q-Links stuck on integer params (fixed in `wrapper/vst2_wrap.c`).** Symptom: a Q-Link on a 0..127 param flicked
between two values on a slow turn and would not climb. Causes, in order: (1) the value went to the DSP as `%g` text
and the DSP `atoi()`ed it, which truncates ("5.99999" -> 5); (2) even rounded, MPC sends a slow turn as a step
smaller than one integer, and reads the value back from `getParameter`, which is the rounded integer, so every
nudge is lost. Fix: `norm_to_str` rounds params flagged `"display": "int"`, and the wrapper keeps `shadow[i]`, the
unrounded position last set, and returns that from `getParameter` while the DSP still holds the value it rounds to
(dropped if anything else changes the param). Applies to every port with `display: int` params (jv880, dx7).
Float params (maze) are parsed with `atof` and never had this.

**Native labels ignore `label=`.** A control's name text is the assigned parameter's own name (see "Control names"
above), so the same key placed twice shows the same name twice. A `REVERB` knob in an OUTPUT frame and the
reverb frame's `LEVEL` knob both read "REVERB". Don't repeat a key on one page; if a control must appear twice,
expect identical labels.

**Global CSS knobs and what they touch (`skin.css` `:root`).**
- `--button-size` sets button text, but the layout sizes each button from a much smaller font estimate
  (`text_width(label) + 36`, plus 28 + 4 for `style=td3`; "PREV" -> 108 x 52). A wide face at 21 px overflowed; 14 px fits.
- `--seg-size` (enum segment text, default 17 in a generated skin) and `--label-size` (the baked label above an
  enum/popup) apply to every page. Segment height is fixed at 33 px in `seg_rects`; only `sw=` is per widget.
- `--sheen` is one global gradient (buttons, segments, knob faces). A per-button gloss is not possible from CSS.
- Button colour comes from `theme_btn_bg` and `theme_btn_text` in the layout. Corner radius: override
  `.button-bg` and `.button-sheen` with `rx: 0` in `skin.css` for square keycaps.
- Give a `.button-bg` a `stroke` for a bezel; a black button on a dark panel is otherwise invisible.

**Measured spacing on the 1280 x 628 skin canvas** (layout y; the device screen shows it about 25 px lower under
its own header, and the tab bar cuts off at about layout y 712):
- A knob's value text sits at about `cy + r + 34 .. cy + r + 58` below its centre (label first, then value).
  Leave 60 px below `cy` before the next row's knob top, or 70 for r=27.
- An enum or popup draws its label about 30 px above its centre line; keep that clear of the row above.
- A frame's title rule is about 28 px below `frame y`; nothing should start within 12 px of it.
- `readout` with `style=dotmatrix` is 50 px tall, a `button` about 52.
- Three readouts and two buttons make a convincing single LCD strip: give the gaps a constant width and compute the
  button width from `button_rect` instead of guessing.

**Adding a param to an existing port.** Append it at the end of `chain_params`. MPC stores values by index, so
inserting mid-list shifts every later saved value (docs/RELEASING.md, versioning).

**Offline preview needs Pillow.** `tools/studio.py preview` imports `PIL`; on a bare WSL install it is missing and
there is no `pip`. Preview is what to look at before deploying; without it, deploy the skin alone (a changed skin
needs an MPC restart, see the 2026-10-04 note) and read the screenshot.

**Integer param display beats truncation everywhere.** Any port with integer DSP params should set
`"display": "int"` on them (gen_vst.py `int_display`): it fixes the formatting *and* enables the rounding and
shadow behaviour above.

## Portable layout verified on a Force (Dexed), 2026-09-29
Verified on a Force (armv7l, BusyBox 1.36.1 userland; MPC OS version not read directly, `MPC.settings` mentions 3.8.0.25 and
3.9.1), 2026-09-29, with `install-portable.sh` / `uninstall-portable.sh` from `claude/portable-installer` and a Dexed (DX7) 1.0.1
test zip (`docs/PORTABLE_TEST.md`). **Result: pass, steps 0-6.** The catalog check printed OK; the offline host test
(`tools/test_port.sh`) has one failure that predates this work (below).

| step | result |
|---|---|
| 0 prepare | pass. Settings backed up to the host (sha256 matched the device file); no `noexec` on any mount |
| 1 build the zip | pass. `catalog_check.py --catalog` OK, 0 warnings; `plugin-meta.xml` `file=` starts with `%payload-path%/` |
| 2 install (old layout to portable) | pass. Folder in `/sdcard/Synths`, `uid` count 1, `file=` is the `/sdcard/Synths/...` path, old `/sdcard/vst/dx7_dexed.so` removed, no duplicate entry |
| 3 use in MPC | pass (user report): listed once, adds to a track, plays, skin shows, Q-Links, project save and reload, banks found |
| 4 upgrade | pass. Second run: still one entry, plays, the user's test file and 35 banks they copied into `dx7_carts/` all kept (69 files), no `.new`/`.old`/`.keep` folders, a new `.bak-` file |
| 5 uninstall | pass. Entry gone (`<PLUGIN>` count 11 to 10), `.so`, skin and metadata gone, `dx7_carts/` (user data) kept, a project that used Dexed opens without it |
| 6 other location | pass. `-t /media/<id>/Synths` on the exfat USB stick: registered, loads and plays; then a reinstall at `/sdcard/Synths` moved the entry back and kept the 69 user files |

Mount lines (no `noexec` anywhere):
```
/dev/mmcblk0p7 on /media/acvs-synths type ext4 (ro,relatime)
/dev/mmcblk0p8 on /media/az01-internal type ext4 (rw,relatime)
/dev/mmcblk1p1 on /sdcard type ext4 (rw,relatime)
/dev/mmcblk1p1 on /media/az01-internal-sd type ext4 (rw,relatime)
/dev/sda1 on /media/<id> type exfat (rw,relatime,fmask=0022,dmask=0022,iocharset=utf8,errors=remount-ro,uhelper=edisksd)
```
Registered entry after step 2: `file="/sdcard/Synths/sd88me - VST - Dexed (DX7)/dx7_dexed.so" uid="46445832"`.

Findings:
- **MPC loads a `.so` from inside a Synths folder**, both on the internal SD card (`/sdcard/Synths`, ext4) and on a USB stick
  (exfat, which reports every file as executable through its mount mask). Neither is `noexec`.
- The stick's `Synths` folder was already one of MPC's `SynthContentLocations`, so the skin was found there too.
- **Engine data must sit next to the `.so`.** Dexed had `MODULE_DIR=/sdcard/vst/dx7_carts` hardcoded. It was changed to
  `"MODULE_SUBDIR": "dx7_carts"` (the absolute `MODULE_DIR` stays as a fallback) and `release.sh` got `--user-data dx7_carts`.
  In the old layout the `.so` is in `/sdcard/vst/`, so the same setting resolves to the old folder and still works.
- `--user-data` behaved as documented: files the user adds, or copies in, survive an upgrade and an uninstall.
- **Pre-existing host-test failure, not caused by the portable work:** for Dexed, `tools/test_port.sh` fails
  `set preset 0.25 -> get 0.000` with and without the `MODULE_SUBDIR` change (the other checks pass). Likely the host has no
  bank folder to scan; not investigated. On the device, preset selection worked.
- The installers were run by the user in a terminal (an automated `-y` run was declined by the tooling), so their console
  output was not captured here; the resulting state was checked from the device after each step.
- The old bank folder `/sdcard/vst/dx7_carts` is left behind by the move (unused). The installer does not remove data it did not install.

## Portable folder is now the only release layout (2026-09-29, offline only)
`tools/release.py` now writes one plugin folder, `portable/<skin>/` (`.so`, skin, data, `plugin-meta.xml`), with `install.sh` /
`uninstall.sh` (the former `-portable` scripts); `payload/`, `plugin.xml` and `--no-portable` are gone, the manifest has
`layout: "portable"` and `folder`. `--extra` DEST is relative to the plugin folder (a leading `vst/` is still accepted).
`install.sh` also handles an old `/sdcard/vst` install of the same plugin: after the settings edit succeeded it removes the old
`.so` and the data the package ships there, and moves the user's own `--user-data` folders from `/sdcard/vst/<path>` into the plugin
folder (merged over the shipped files; nothing else in `/sdcard/vst` is touched). `catalog_check.py` still accepts old-layout zips.
Checked offline only: `tools/test_catalog.py` (45 tests, dash), and a real Dexed build packaged and installed into scratch folders against
a copy of a real `MPC.settings` with a fake old install (one entry, old `.so` gone, user bank merged with the 33 shipped ones).
**Not yet run:** under BusyBox (no `busybox` on the build machine this time) or on a device with an old-layout install that has user
data, e.g. JV-880 ROMs.

### 2026-09-30: JV-880 v1.0.2 old-layout upgrade on the Force (install.sh, pre-restart checks)
Installed the published v1.0.2 zip over an old `/sdcard/vst` install with ROMs. Result: old `jv880.so` removed, `/sdcard/vst/jv880-roms` moved into `/sdcard/Synths/sd88me - VST - JV-880/jv880-roms/roms` (all ROM files present), one `jv880` entry in MPC.settings, settings backup made. Load test in MPC: OK (plugin loads, ROMs found).

### 2026-09-30: Monomodule One + FX in the portable layout (Force)
Per-user zip 0.9.2 (package.sh -> two release.py packages) installed over an old `/sdcard/vst` install: dumps moved into One's `monomodule/dumps`, old `.so` and OS copy removed, one settings entry each. Sound works. Gotcha: a `.so` built before the plugin-dir lookup (no `/proc/self/maps` string) ignores `MODULE_SUBDIR`, looks in the removed `/sdcard/vst/monomodule` and logs `engine failed: cannot open .../Elektron_SFX6-60_OS1.32B.syx` (no presets, no sound). That happened with 0.9.1; package.sh now refuses such a `.so`. Always rebuild the port before a layout release.

### 2026-09-30: lost exec bits / symlinks in a copied package (Crate Digger)
Staging a release for the Force by unzipping with Python `extractall` and `scp -r` dropped the exec bit on `yt-dlp`/`ffmpeg` and turned the private Python's symlinks into text files; the plugin loaded but search failed (`search_status=error` in `/tmp/cratedigger_vst.log`). The release zip itself was right (0755, symlinks). The same happens to anyone who unzips on Windows and copies the folder. `release.py` now writes a `MODES` file (executable files and symlinks inside the plugin folder) and `install.sh` re-applies it after copying (test: `test_lost_exec_bits_and_symlinks_are_restored`). Stage zips for a device as a tar stream that keeps modes, or unzip on the device.

### 2026-09-30: MockbaMod `vstscanner` / `vstmanager` (community tools, read + offline-tested; not run on a device)
MockbaMod users may use the Force VST distribution's `vstscanner.sh`. It rebuilds the WHOLE `pluginList-arm` from `/media/*/Synths/*/plugin-meta.xml` (filling `%payload-path%` with that Synths folder; `plugin-meta.xml.disabled` = disabled by `vstmanager`), between `MPC-CUSTOM-PLUGINS BEGIN/END` markers, stops/starts `acvs` and does NOT back up `MPC.settings`. Our portable plugin folders match that rule as they are: an offline run (script copy pointed at a fake `/media/card/Synths` holding the real JV-880 and Monomodule One packages, `systemctl` stubbed) registered both with the right name/uid/`file=`, a second run changed nothing, the settings stayed valid XML. Consequences: (1) a plugin still installed the old way (`.so` in `/sdcard/vst`, no folder in a Synths dir) is dropped by the next scan; (2) `/sdcard` and `/media/az01-internal-sd` are the same mount on the Force, so the scanner writes `file=/media/az01-internal-sd/Synths/...` where our installer writes `/sdcard/Synths/...` (our uninstall/upgrade match by uid too, so both work); (3) `install.sh` swaps the whole folder, so an upgrade re-enables a plugin that `vstmanager` had disabled. Kept out of the generic docs on purpose (MockbaMod-specific).

### 2026-09-30: user reports of plugins vanishing from the list after a restart (analysis, not reproduced on a device)
Community reports: "installed third-party plugins, restarted, they aren't in the list", "a command pasted into PuTTY uninstalled all
my plugins", "some install one way and some another, which rewrites the file that tells the MPC what's installed". The plugin list
is the single `pluginList-arm` value in `MPC.settings`, so every install method edits the same list and one can undo another. Likely
causes, from the facts above: (1) the file edited while `acvs` runs (the reason for the stop-first rule; MPC keeps its settings in
memory and saves them itself; not tested separately here); (2) a list-rebuilding scanner such as MockbaMod's `vstscanner` (entry
above), which drops every plugin that is not a Synths folder with a `plugin-meta.xml`, i.e. hand-added entries and old-layout
(`/sdcard/vst`) installs, while the files stay on the card; (3) malformed XML, which makes MPC reset the file to defaults (empty
list). Our current releases survive (2) because they are such folders; `install.sh` stops MPC before editing and re-adds only its
own entry, so re-running each plugin's installer is the safe recovery. The site's Install guide now has "If a plugin disappears after
a restart" with these causes, a check that lists each registered `file=` and whether it exists, and the recovery steps (generic
wording, no MockbaMod naming). Still unverified: that a running MPC actually overwrites an external edit, and whether a JUCE entry
whose file is missing at startup is dropped from the saved list.

### 2026-09-30: installer tests under BusyBox
`INSTALLER_TEST_PATH` with BusyBox 1.38 (static musl build, applets symlinked, python3 added): `tools.test_catalog.InstallerTest`, 11 tests OK, including the MODES restore. The Force has BusyBox 1.36.1, so this is close to, not identical to, the device userland.

### 2026-09-30: device hardware check for an on-device installer (Force, MPC OS, MockbaMod)
`wget` (GNU 1.20.3, musl) fetched this site's `catalog.json` over HTTPS and `curl` reached github.com; `/tmp` is a 1 GB tmpfs (RAM), `/sdcard` ext4 with GBs free. Present: `python3`, `dialog`, BusyBox `unzip`/`tar`/`sha256sum`/`nc` (no BusyBox `httpd`); `python3` and `dialog` may be MockbaMod additions. MPC drops a plugin-list entry whose file is missing at startup. `tools/mpc-store.sh` `list`, `install --dry-run acid` (real download + sha256 check from GitHub, extracted, nothing installed) and `sync --dry-run` (planned 4 additions: unregistered AIRWINDOWS folders) ran on the device against a catalog served from the device itself; MPC.settings unchanged.

## Multiple outputs and shared state between instances (tested on a Force, 2026-09-30)

- **MPC uses only the first stereo pair of a VST2 instrument.** `poc/multiout.c` (as registered, `numOutputs="8"`, one sine per
  output): MPC calls `effGetOutputProperties` up to pin 7 and passes 8 valid `processReplacing` buffers, but a track only offers
  one audio-out setting (1,2) and only the main pair is heard; the mixer's return/submix buses have no input selector. So per-track
  outputs from one instance are not possible.
- **Every instance of a plugin lives in one process with one copy of the library's statics.** `poc/shared.c` (three instances,
  a process-wide id counter, log in /tmp/shared.log): same pid, ids 0,1,2, `effClose` sees the shared count. `effOpen` is called
  twice per instance. `processReplacing` (n=128, every ~2.9 ms per instance) runs on MPC's pool of worker threads (4 on a Force),
  and the thread for one instance changes between calls, so instances run concurrently and in no fixed order: share data between
  them producer/consumer style, never drive a shared engine from a callback.
- Used by mpc-vst-machinedrum's Machinedrum Tap / Tap FX (separate plugins that read one Machinedrum Module's tracks and sends):
  measured on the Force, the primary's callback ran 166-256 us before the tap's in each period, so a tap can pick the same block.
  A plugin in its own Synths folder finds another plugin's loaded copy with `dlopen("<its soname>", RTLD_NOLOAD)` (or its path
  from /proc/self/maps).
- Build note: these PoCs are plain C; on a recent cross toolchain add `-U_TIME_BITS -D_TIME_BITS=32` if you call time functions,
  or the .so asks for GLIBC_2.34 time64 symbols.

### 2026-09-30: desktop installer (tools/desktop) verified against a stand-in device
Go app, one 7-8 MB static binary for Windows/macOS/Linux (amd64 and arm64 build fine). `go test -race`: package validation (traversal, absolute paths, escaping links, old layout, wrong arch), tar keeps modes/symlinks and drops the top folder, catalog download hash/size/https checks, the guard (token, Host, Origin, CSP), and a fake in-process SSH device running the whole install (one stop/start, exec bits and links survive, failure still restarts MPC and installs nothing after it, refused device untouched, shell quoting). Browser test (Playwright, sshd in a container with shims): real Acid 1.0.1 downloaded from GitHub, sha256 checked, installed with its old installer (which restarts MPC itself) plus a current-installer package in one batch: MPC calls stop/start, stop/start; both entries in MPC.settings; `.mpc-store` written; /tmp clean; page marks Acid "on the device". Found and fixed: the on-device list was only read at connect (now refreshed after an install); dialog said "restart once" although an old installer restarts it itself (now "at least once"). NOT yet run against the real Force (Docker here cannot reach the LAN).

### 2026-10-01: desktop installer tried on the real Force; filters added
Read-only pass and a same-version reinstall of Acid through the page on the real Force (MPC OS, key login): connect, device info, catalog marks, real Acid zip validated and installed; afterwards no /tmp/mpc-installer-* left, one settings entry per plugin, `.mpc-store` written, MPC active. Added to the page for a growing catalog: search, kind/developer/show/sort filters (updates use the versions recorded in `.mpc-store`), selection kept while filtering, sticky selection bar. Browser test with a 41-plugin synthetic catalog (`tools/desktop/ui_test/ui_filters.py`) found a real bug (toolbar ignored the hidden attribute before connecting); an apparently blank dropdown was a Playwright quirk (`select_option(value="")` selects nothing), not a page bug.

### 2026-10-01: desktop installer can remove plugins
Step 4 of the page lists the plugin folders on the device (uid and name read from each plugin-meta.xml) and removes the ones it can identify: stop MPC once, back up MPC.settings, edit the plugin list with the embedded plugin_list.awk (checked: root element, XML when python3 exists, the uid really gone), then delete the folder keeping the manifest's user_data, forget the recorded version, start MPC. Nothing is deleted if the settings edit cannot be trusted; MPC is always started. Unidentified folders are listed but refused (cannot tell which files are the user's). The plan is rebuilt on the server from the device and the catalog, never from the page. Tests: device-side behaviour against a fake SSH device (mutation-checked: skipping the delete makes three tests fail), refused plans (path tricks, bad uids, shell characters in keep paths), server refusal of unknown folders, embedded awk identical to the canonical one, and a browser run against the stand-in device. Not yet run on the real Force.

### 2026-10-01: re-release of Acid 1.0.2, Crate Digger 1.1.4, JV-880 1.0.3 in the current installer (verified on the Force)
Built in CI (mpc-vst-plugins d55a431: installer -n, MODES, new `user_data` input of the shared vst-release workflow; JV-880 got its own workflow, Acid/Crate Digger were re-pinned), no code changes since the previous releases (only docs). Dropped into the desktop app and installed in ONE batch on the Force: one MPC stop/start; JV-880 ROMs kept in `jv880-roms/roms`; one settings entry per plugin, valid XML; `.mpc-store` recorded the new versions; Crate Digger engine kept exec bits and symlinks; /tmp clean; plugins load and play. Published; the catalog lists them as latest. NOT re-released: Dexed (1.0.1 still has the old installer, so a batch with it restarts MPC twice). Its CI build fails because the skin fonts (EurostileExtendedBlack, FilmotypeFord, Helvetica) are commercial and deliberately not in the repo (gitignored, README: supply your own); it can only be built on a machine with the fonts and armhf emulation (`release.sh`). The `MPC.settings.bak-*` files pile up on the device (64 after a day of testing): the app and installers never prune them.

### 2026-10-01: catalog `defer` flag, installer-aware mpc-store.sh, backup pruning
`catalog_check` records `defer` per version (the zip's install.sh has `DEFER=`, i.e. understands -n); it is in catalog.json and the last column of catalog.tsv; the desktop app uses it for the exact restart count and marks older-installer releases. Bug found while doing it: `mpc-store.sh install` passed `-n` to EVERY installer, which an old one (Dexed 1.0.1) rejects; it now greps the downloaded install.sh, runs old installers first with their own restart, then the rest between one stop/start (test: a package with the -n option removed). Pruning: `MPC.settings.bak-*` files (64 after a day of testing on the Force) are deleted except the newest N (default 10, minimum 1), only files with that name, MPC untouched: app step 5 and `mpc-store.sh prune [--keep N]`; mutation-checked (an off-by-one in the kept count fails the tests).

### 2026-10-01: desktop app: install locations (cards and drives) and Register plugin folders
The device scan now lists every writable Synths location (/sdcard/Synths = the internal drive, default; /media/*/Synths for cards and drives), de-duplicated by storage (`stat -L -c %d:%i`; /sdcard and /media/az01-internal-sd are one), with filesystem, free space, whether MPC lists it as a content location (`<Location>` in MPC.settings) and whether it can hold symlinks (FAT/exFAT/NTFS cannot). Found on the real Force during a read-only run: `/media/acvs-synths/Synths` (read-only system mount, 0 KB free) was offered because `test -w` succeeds as root on a read-only mount; fixed by reading the mount options (a test covers it). Real Force locations: Internal drive (ext4, content location) and Drive 662522 (exFAT, content location, no symlinks). Install goes to the chosen location (installers get -t; state file `.mpc-store` per location), is refused for a package with symlinks on exFAT and when there is no room (checked with a tenth to spare, rounded up: a test with a tiny package found the integer-division hole), removal works per location (the plan is rebuilt server side from the device and catalog). New collapsed step 5 "Register plugin folders" (embedded sync.sh, dry-run for the list, one MPC stop/start to apply), backups became step 6. Tested: go test -race (fake device with a card, aliased storage, register, refusals; two mutations caught), browser run against a stand-in device with a second location (selector and warnings, register, install to the card, remove from the card). Not yet exercised on the real exFAT drive.

### 2026-10-01: wrapper no longer needs GLIBC_2.34 (MPC OS 2.x loads again)
Report: Dexed 1.0.1 does not load on a Gen-1 MPC One, MPC OS 2.15.1 (glibc 2.32): `/lib/ld-linux-armhf.so.3 --list <so>` says `version GLIBC_2.34 not found`; Dexed 0.4.0 loads. Cause (from source, not yet confirmed with `readelf -V` on the 1.0.1 .so): `plugin_dir.h` called `dladdr()`, which binds to `GLIBC_2.34` when built in `arm32v7/gcc:12` (glibc 2.36). `plugin_dir.h` now reads `/proc/self/maps` only (host-checked: returns the executable's directory). To test on a device without a toolchain: `/lib/ld-linux-armhf.so.3 --list <so>` must print no "not found". The catalog limit (`MAX_GLIBC` 2.36) still lets 2.34+ through, so ports can regress again; MPC OS 2.15.1 = glibc 2.32, MPC OS 3.x = 2.39.

### 2026-10-01: MPC's service is `inmusic-mpc` on Hakai-enabled systems (reported, fix not yet device-tested)
Issues sd88me/mpc-vst-plugins#88 and sd88me/mpc-vst-dx7#6 (user report, MPC OS 2.15.1 with Hakai): `systemctl stop acvs` fails with "Unit acvs.service not loaded", the desktop installer stops with status 3 and installs nothing; the reporter verified the unit is named `inmusic-mpc` there. The installers (`install.sh`, `uninstall.sh`, `sync.sh`, `mpc-store.sh`) and the desktop app's generated scripts now pick the service with `systemctl cat acvs` / `systemctl cat inmusic-mpc` (acvs if neither is found, so stock firmware is unchanged). Host-tested against a fake systemctl for both names; NOT yet run on a Hakai device or stock hardware. Zips already released still carry the old `install.sh` (acvs only), so Hakai users need the desktop app or a rebuilt release.


## 2026-10-02: arm builds move to glibc 2.31 (bullseye)

`arm32v7/gcc:12` (glibc 2.36) binds `pthread_create`, `pthread_join`, `pthread_setname_np` and `pthread_setaffinity_np` to `GLIBC_2.34`, like `dladdr` before, so any threaded port (JV-880 1.0.3, probably Crate Digger) does not load on MPC OS 2.x (glibc 2.32). `build_port.sh` and `bench.sh` now use `arm32v7/gcc:11-bullseye` (glibc 2.31): JV-880 builds with highest symbol `GLIBC_2.17`. `catalog_check.py` limit lowered from 2.36 to 2.32 so this cannot regress. Port CI workflows pin `tools_ref`: bump it to the merge commit of this change before the next CI release. Ports still to rebuild and re-release: acid, crate-digger, jv-880, maze-voice (Dexed 1.0.3 is already fine).

## 2026-10-02: optional drum-pad patch (tools/mpc_patch), verified on a Force
`tools/mpc_patch/mpc-drum-pad-patch.sh` gives chosen plugins MPC's 16-pad drum layout on MPC OS 3.9.1.2 (all 16 pads lit, pad n sends
note n-1). It patches Akai's factory `/usr/bin/MPC` on the device, so it is a standalone opt-in script (warnings, exact-checksum gate,
typed confirmation, full backup, `status` / `uninstall`), not part of any plugin release or installer. It generalises the
Machinedrum-only patch (mpc-vst-machinedrum `release/mpc_patch`): the plugin-name check is a table in `matcher.S`. Tested offline
(name matcher under qemu-user at its real address; the script in BusyBox 1.36 against copies of the binary: install, cancel, repeat,
uninstall from either backup, upgrade from the earlier patches, refusal of other firmware) and on a Force (6W6, 8W8, CW-78, 9W9: drum
layout, pads 1-n play voices 1-n). Needs plugin notes 0-15 for the pads (the tr-drums ports remap them). To add a plugin: add its exact
plugin name to the table, rebuild (`asm.sh`, `make_patch.py <stock MPC>`, `build_script.py`) and run both tests.

## Input probe: what MPC sends for a Q-Link turn, a data wheel click and a touch drag (2026-10-03, Force, MPC OS 3.9.1)
`poc/inputprobe` is a silent plugin with a continuous knob (`cont`), a whole-number knob (`int`, 1..8), a 9-option list
(`opt`) and a MARK button. It is built with `"defines": {"WRAP_TRACE": 1}`: the wrapper then calls `wrap_trace(kind, index,
value)` from `setParameter` (kind 0) and `getParameter` (kind 1), and the probe's engine writes `/tmp/inputprobe.log`
(`INPUTPROBE_LOG` moves it; it stops at 2 MB). `WRAP_TRACE` is off by default and costs nothing then. Why: #90 reports every
Q-Link event as one 1/128 step from the value MPC last read back (Key 37), while #130 reports data wheel ticks as the
current value plus a fraction of a step and drag/Q-Link sweeps measured from where they started (MPC One); the wrapper cannot tell
a wheel click from a Q-Link event by the number alone, so the two stepping designs need real numbers per device.

Log lines: `<ms> S <key> <host value> <value in the param's units>` (a raw setParameter), `<ms> G ...` (what getParameter
returned, only when it changed), `<ms> E <key> <string>` (what the wrapper handed the engine after rounding/stepping),
`<ms> MARK <n>` (the MARK button).

Test (one control at a time, tap MARK before each step so the log splits cleanly): focus the control, then (1) one slow click or
nudge, (2) five slow ones in a row, (3) one fast spin, (4) a reversal, (5) a touch drag across the control. Do it with the
Q-Link knob of that control and with the data wheel. Read `S` values to get the delta per event (in the param's own units: option
index, whole number, or the 0..1 value), and compare each `S` with the `G` just before it to see whether MPC measures from the
read-back value or from where the gesture started. Results go here, with the device, MPC OS version and date.

**Result (2026-10-03, Akai Force, MPC OS 3.9.1; one run, one device; Key 37 and MPC One not re-measured).** Every `S` is the
value MPC last read back (`G`) plus a small delta: nothing is measured from where a gesture started, for either input. Deltas
below are in 1/128 of the host's 0..1 range:
- **Q-Link, `cont` and `int`:** exactly 1 per event, one event per click. A fast spin sends 1..3 per event; a reversal is the same
  size, negative. (`int` 1..8: 1/128 of the range is 0.055 of a whole number.)
- **Data wheel, `cont` and `int`:** exactly 1.28 (0.01) per event, one event per click; fast spin 1.28 and 2.56. Reversal negative.
- **Touch drag, either control:** about 4 to 7 (0.04) per event, still from the last read-back, so a drag is a stream of larger nudges.
- **`opt` (9 options), Q-Link:** 1 per event (0.0625 of an option), 1..3 on a fast turn, negative on a reversal.
- **`opt`, data wheel:** 1.28 and 1.92 alternating (0.08 and 0.12 of an option) per event, one event per click; each event lands
  between options, so today's wrapper steps one option per click. The first attempt produced no `setParameter` at all (the
  wrapper logs before it acts, so MPC sent nothing); after a retry the wheel drove it. What changed between the two attempts
  (focus or tile selection) was not recorded.
- **Tap on an option tile:** one `S` on the exact option (a jump of up to 7 options).
- **Distinguishing wheel from Q-Link by delta:** not reliable. A slow wheel click (1.28) is only 28% above a Q-Link click (1),
  a fast Q-Link event (2..3) overlaps the wheel's 1.92 and 2.56, and a drag overlaps a fast spin. Treat both as "a small delta
  from the read-back value".
- **Consequence for #90 and #130:** counting several events per option (#90's `QLINK_TICKS` 3) also applies to wheel clicks, which
  arrive one per detent: three clicks per option. Tick counting therefore has to be a per-param opt-in (`qlink_ticks`, default 1),
  not a wrapper-wide default, until the wheel can be told apart.

## 2026-10-03: MPC OS 2.15.1: plugins load, skins do not draw (user reports on an MPC Live, plus other 2.x users; not reproduced by us)

Unit: MPC Live (first generation), MPC OS 2.15.1, Buildroot 2021.02, BusyBox userland (no `ldd`, `file`; `head -n`, not `head -3`; `tar` has no `-z`, so use `tar cf` and `gzip` separately if it exists), `armv7l`. **glibc 2.32** (measured 2026-10-05 by running the library: `/lib/libc.so.6` is executable and prints `GNU C Library (Buildroot) stable release version 2.32.`); the Force prints 2.39 the same way. `tools/mpc-store.sh` and the desktop app (PR #179) read it from that line, or from `libc-X.Y.so`. MPC runs as `inmusic-mpc.service`; there is no `acvs`.

- **Service name.** Release zips built before the installers picked the service themselves ran `systemctl stop acvs` and aborted ("Unit acvs.service not loaded") before touching `MPC.settings`. Fixed in the installers and in the desktop app (a `systemctl` shim for old zips, desktop v0.3.2).
- **glibc.** Builds that need `GLIBC_2.34` (`dladdr`, `pthread_*`: Dexed 1.0.1-1.0.2, JV-880 1.0.0-1.0.3, checked with `objdump -T`) were registered correctly (right `file=`, file present, executable) but MPC showed only "Load Plugin". Dexed 1.0.4 (needs 2.29) installed through the app loads: the log shows `Attempting to load VST`, `Creating VST instance`, `Initialising VST`. The two old releases per plugin are yanked in `catalog/yanked.json`.
- **Skin location was not the cause.** The plugin's folder was under a `Synths` path listed in `SynthContentLocations` (SSD and internal SD both tried), `Plugin Skins/TUI.json` present. The edit page showed MPC's frame (header "Plugin 001", preset `<none>`) with an empty body; the log has no skin or JSON message. Q-Links showed and drove the parameters.
- **2.x does read a skin from a plugin folder.** Copying the stock AIR Compressor `Plugin Skins` over the Dexed folder made the Compressor page appear as Dexed's edit page. So the fault is in our `TUI.json`, not in how MPC finds it.
- **Imports exist.** Our `TUI.json` imports `/usr/share/Akai/Content/Synths/Generic/Generic Knob Overlay.json` and `Generic Menu Overlay.json`; both exist on 2.15.1 (also `Generic Slider.json`, `version.xml`).
- **Format versions (counts of `"version": N` over every stock `Plugin Skins/TUI.json`).** 2.15.1: 1 = 10884, 2 = 3030, 3 = 45 (no 4 or 5). Force, OS base 5.0.17: 1 = 9259, 2 = 5929, 3 = 224, 4 = 388, 5 = 76. Our generator (`tools/shadow_skin.py`) writes component definitions at version 4 (94 in the Dexed skin), tabs at 3, film-strip knob data at 5, `Q-Links.json` at 4: the same shape as the Force's stock Decimator skin. Hypothesis: 2.x does not accept versions above its own. **Open:** the 2.x shape of those objects; needs a stock `TUI.json` (and one with knobs) from a 2.x unit. The same stock AIR Compressor skin lays out identically on 2.15.1 (MPC Live) and on the Force, so screen size is not the issue.
- Akai's support pages (read 2026-10-03) say standalone MPC does not support third-party plugins at all, list the standalone models, and say new built-in plugins need newer OS versions (Native Instruments 3.5+, Spitfire 3.7.1+). Forum posts say 2.15.x is no longer updated by Akai. None of this covers skin formats.

### 2026-10-03: addins installed end to end on a device (zip install.sh, mpc-store.sh, desktop app)
Both addins (remote 0.1.0 → 0.2.0, usb-audio 0.1.0) were installed, upgraded and removed through all three paths. The zip's `install.sh`/`uninstall.sh`, `mpc-store.sh install/update/remove` and the desktop app (drop both zips, one confirmation, remove one in step 4, the other stays) each passed. A batch of two addins restarts MPC once; an upgrade keeps an edited setting (`max_fps`); removal leaves the firmware's own `LD_PRELOAD` list and no drop-in. With both loaded, notes sent through the remote's MCP `play_notes` come out of the USB audio interface (main out about -25 dBFS, silent inputs about -98); all 17 MCP tools answer on the device. Found:
- `mpc-store.sh`'s `stop_mpc` ended with `pidof MPC && die`. As a function's last command it returns 1 when MPC has stopped, so `set -e` ended the script after stopping MPC (the EXIT trap started it again, so nothing was installed). Fixed.
- The addin `install.sh` summary named the shared drop-in as "the list", not the unit that sets it. Fixed.
- Remote addin: its capture opened `/dev/dri/card0`, and DRM makes the first opener of a card with no master the master. When it got there before MPC, MPC failed with "Failed to initialise display" and systemd gave up after its restart limit (`systemctl reset-failed acvs` and start). **Any addin or tool that opens the DRM card must `DRM_IOCTL_DROP_MASTER` right after opening it.** While MPC boots, the card scans out the console framebuffer (3840x800), not MPC's 1280x800. Fixed in 0.2.0.
- Remote addin: Chromium shows a multipart part only once the next part arrives, so a stream that sends frames only on change must resend the last frame when the screen goes idle; without that the page is blank until something changes. Fixed in 0.2.0.

### 2026-10-03: MPC leaks `temp_*.img` files in /var/tmp/filmstrips at every start
Each MPC start writes `temp_*.img` files (one start: 71 files, 178 MB; the largest 11 MB) to `/var/tmp/filmstrips` (the overlay's upper dir is on /data) and never deletes them. A day of restart-heavy testing left 2.5 GB of them and filled /data. Files no process holds open can be deleted. Delete them through `/var/tmp/filmstrips`: deleting them from the upper dir directly doesn't give the space back until `echo 2 > /proc/sys/vm/drop_caches`. Not a plugin or addin bug, but anything that restarts MPC often (installers, tests) adds to it.

### 2026-10-03: the Plugin Manager's TESTING.md passes on an MPC Key 37 (addins and the browser tile)
poloq-instruments/mpc-vst-manager#1 (addin support) run end to end on the Key 37 (MPC OS 3.9.1, install target `/storage/Synths`), with the two
addin catalog entries from #144 added to a copy of the live catalog (`CATALOG_URL` compiled to a `file://` path on the device, since the
device can't reach this computer's firewall-blocked HTTP server). All seven rows pass: Acid installed, loaded and removed through the manager
(one restart each way, `MPC.settings.bak-acid-*` written each time); MPC Remote 0.2.1 installed from the Addins pill to
`/data/mpc-addins/remote`, listed in the `90-mpc-addins.conf` drop-in and in MPC's own `LD_PRELOAD` after the restart, answering on 6720 with
a screen capture, then removed (folder, drop-in line and port gone). The manager's offline suite gained a fake device for the Key 37's layout.
Also verified: a vst.json `"tile"` (#90's tooling) shows in the INSTRUMENTS browser and opens its Default preset, which loads the plugin on
the track. Presets are indexed at MPC start only: a tile installed without a restart is drawn but its tap does nothing until the next start,
and the install's own restart covers it. Taps were injected over the network with the remote addin's standalone: a touch needs a hold of
about 300 ms to register, the first touch after a project opens is often dropped, and a field popup (PLUGIN) opens on a double-tap.

### 2026-10-03: the commander addin loads on the Key 37 without an MPC restart (pre-install check)
mpc-addin-commander 0.1.0 (the plugins MPC loads, served to a desktop app; a sequencer port for transport and MIDI; a project snapshot)
was checked on the Key 37 (MPC OS 3.9.1) before any install, by preloading its `.so` into a copy of `/usr/bin/dbus-monitor` renamed `MPC`
in `/tmp` (the addin gates on the executable's name, so this starts it without touching the real MPC; BusyBox applets can't be used for
this: a copy named `MPC` says "applet not found"). Verified: it starts and serves on its port; `GET /project` reads `recentProject1` from
`/media/az01-internal/Settings/MPC/MPC.settings`, inflates the `.xpj` with the device's `libz.so.1` (loaded at run time) and reports the
real project's tempo, current sequence and 36 tracks with mixer state and plugins (stock instruments show as format `MPC`, e.g. `MPC:Hype`;
track kinds seen: 0 drum, 3 plugin, 6 audio, 7 return, 8 submix, 9 output, 10 input). **MPC hot-detects a new sequencer client and
connects it both ways by itself**: within a second of the port appearing, MPC's client 129 had new ports "MPC Commander Out/In" connected to
the addin's `Out`/`In` (`/proc/asound/seq/clients`), with no restart and no preference change (`MidiDevices.AutoEnableForTracks=1`). Whether
MPC also sends clock/MMC on such a port without the sync output being enabled in preferences is not verified yet. A leftover check process
keeps its sequencer client (and MPC's mirror ports) until killed: find it through `/proc/*/exe`, never by the name `MPC`. Release tooling
found: `release_addin.py`/`release.py` read the glibc requirement by scanning the file for `GLIBC_x.y` strings, so a `dlvsym` version
name in `.rodata` counted as a requirement; both now parse the ELF version-needs section (41ebc53). The real install (restart) is pending.

### 2026-10-03: the commander addin installed on the Key 37: plugins, MIDI and transport verified
Installed with the zip's `install.sh` (one restart; `MPC.settings` backed up first), then restarted once more to swap
in a fix. Inside MPC with Matt1 open: both NAM instances listed with all 60 params, values and display text; a `set`
from the computer changed NAM's Bass and MPC showed the new value; a note played into the addin's `In` port with
`aplaymidi` arrived as `midi_in`. Transport, learned on the device:
- MPC connects a new sequencer client both ways by itself and lists it as "MPC Commander In" (MPC's output to it) and
  "MPC Commander Out" (MPC's input from it) in `MidiDevices.Table`, with track on and sync on the output side.
- With clock sync out on the port, MPC sends MIDI clock (24 per beat at the project tempo). After a restart it sent
  none until the sync preferences were set again.
- MPC's Play sends no MIDI start: it sends an MMC locate (`F0 7F 00 06 44 06 01 hh mm ss ff F7`, a time code
  position with no sub-frame byte, 12 bytes) then MMC play, and pauses its clock while stopped. A clock-only follower would miss start.
- Play and stop sent from the computer as MMC (with MIDI real-time alongside) did nothing until **Receive MMC** was on;
  then MPC obeyed both and reported each change back over MMC. Preference changes are not written to
  `MPC.settings` right away (still 0 there afterwards), so the file can't be used to check them.

### 2026-10-03: MPC obeys an MMC locate from the commander app
With Receive MMC on for the addin's port and the transport stopped, an MMC locate sent from the app
(`F0 7F 7F 06 44 06 01 hh mm ss ff sf F7`, 30 fps) moves MPC's playhead: after a locate to 0:00:10.05 (bar 5 at
94.19 bpm in 4/4) MPC's next Play reported its start as `F0 7F 00 06 44 06 01 00 00 0A 05 F7`, and after a locate
to zero as all zeros. MPC's own locate is the 12-byte form without the sub-frame byte, so a decoder that wants the
13-byte form misses it (the commander addin takes both since then).

### 2026-10-03: recording from the commander app; what a restart drops
- Record from the app works: the MMC record strobe then play (`F0 7F 7F 06 06 F7`, `F0 7F 7F 06 02 F7`) put MPC in
  record, and MPC reported it back over MMC (the addin's transport showed `recording: true`); MMC stop ended it.
- MPC ignores transport (MMC and real-time alike) while its New Project dialog is up, which it shows at startup
  when `MpcEditor.Show.NewProjectDialogAtStartup` is 1. Open or create a project first.
- Receive MMC set in the preferences was never written to `MPC.settings` (`receiveMMC` stayed 0), so a restart
  turned it off again. Setting `receiveMMC` to 1 in the file with MPC stopped keeps it across restarts. The port's
  per-device entry in `MidiDevices.Table` has its own `sync` flag per direction.

## 2026-10-03: drum-pad patch name table gains Machinemodule and Lucky Dip (script v3)
`matcher.S` now lists `Machinemodule` (the renamed Machinedrum Module; the old name stays for older installs) and `Lucky Dip`.
Patched checksum `7cf96599ec61b1079688f253f3b65b9f`. The script recognises the previous published build (`f899e581...`) as an
earlier version and upgrades it. Offline: `test_matcher.sh` (qemu-user, 8 names match, 15 others fall through) and
`test_script.sh` (BusyBox 1.36, 23 cases incl. upgrade from `f899e581...`; working copies are removed between cases to keep a
tmpfs from filling) all pass. Not yet run on a device in this form.
  Rebased on main's script v5 on 2026-10-04 (script v6): the same name table, regenerated with `build_script.py`, the patched
  checksum `7cf96599...` unchanged, v5's patched build (`f899e581...`) is recognised as an earlier version and upgraded;
  `catalog/patches.json` re-pinned to this script (`tools/patch_check.py` OK). `test_matcher.sh` (qemu-user) passes: the eight names
  match and `Lucky`, `Lucky Dips`, `Machinemodule Tap` and the others fall through. `tools/test_patches.py` has one failure
  (`test_confirmed_install_needs_no_typed_word_then_undo`) with this host's dash, identical on main, not caused by this change.

## Sample-accurate note starts (opt-in, 2026-10-03; offline only here, device numbers from issue #137)
`effProcessEvents` used to hand each event to `engine->midi()` and drop `VstMidiEvent.deltaFrames`, so every note started at
the block start (README's "128-sample blocks, ~3 ms"). Reported on a Force (MPC 3.x, issue #137): sequenced notes arrive with
`deltaFrames` 0..127 (e.g. 9, 73, 72, 8, 71, 7), drifting with tempo; live pad notes always 0. `"defines": {"SAMPLE_ACCURATE": 1}`
(instruments only; an effect build is an `#error`) makes the wrapper queue each block's events (256 at most, sorted by frame, more
are applied at once) and render the block in pieces: `render()` gets exactly the frames up to the next event, at most 128 per call,
the event goes in, the rest follows. No 128-frame buffering in that mode, so a host block that is not a multiple of 128 is
handled too, and there is no added latency. An event past the end of the block (`deltaFrames >= n`) goes in at the start of the next
one; a negative one at frame 0. Cost: up to one `render()` call per distinct event frame, so bench a dense chord on a heavy engine.
Default off: every existing port builds as before, because engines written for 128-frame blocks (block-counting sequencers,
fixed-block cores) may not take other sizes. Test: `poc/sampleprobe` (note-on switches a constant level on from the next frame) with
the `SAMPLE_PROBE` section of `tools/host_test.c`; with the define set to 0 the same checks fail, so they do test the wrapper.
Still to do on a device: the first real port to opt in.

- **A real 2.15.1 skin (stock Decimator `TUI.json` and `Q-Links.json`, sent by a user, read 2026-10-03; analysed in scratch, never committed).** `TUI.json`: tab `version 1` with the page inline as `componentDefinition` (`version 2`: `actions`, `backgroundData`, `ignoreMousePresses`, `disableCoarseDataWheel`, `componentsData`), no local definitions, children `version 2` with `bounds version 1`, knobs of the shared type `knobYellow` (from `AKAI Components/AKAI Generic Components.json`), imports by relative path (`../../Generic/...`, `../../AKAI Components/...`), one `Image` child for the artwork. Ours: tab `version 3` pointing at a local definition by `componentName` (plus `initialSize`, `scale`), definitions `version 4` (adds `repeats`, `hideQLinkBounds`), film-strip `Knob` data `version 5`, `Button` data `version 2` (adds `gestureBehaviour`), absolute imports. (`bounds version 2`, which adds `additionalInvalidatingHandles`, also exists on 2.15.1, so it is not a difference.) `Q-Links.json` is the same on 2.15.1 and on the Force (`version 4`, `Screen Mode Q-Links` `version 4`), so it is not the cause. A 2.15.1 skin with local definitions exists too (AIR Compressor `GUI-Popout.json`: `localComponentDefinitions`, `value.version 2`). **Film-strip knobs exist on 2.15.1 (AIR Amp Sim `TUI.json`, 2026-10-03):** type `Knob`, data `version 1` with only `knobType: FilmStrip`, `filmStrip`, `numFrames`, `handleName` (ours, version 5, also has `invert` and `dragOrientation`); `Button` data `version 1` has `onImage`, `offImage`, `buttonId`, `numButtonsInGroup`, `handleName`. `Image`, `Label` and `Focus` data are identical to ours. Local widget definitions are `value.version 2` (with `disableCoarseDataWheel`) or `1` (without it), never with `repeats` or `hideQLinkBounds`. **Offline conversion test (scratch, not in the repo):** Dexed 1.0.4's `TUI.json` converted by those rules (tab 3 to 1 with the page inlined, definitions 4 to 2 without `repeats`/`hideQLinkBounds`, `Knob` 5 to 1, `Button` 2 to 1) has only versions 1 and 2 (2009 and 1643 objects), and its tab and page-definition key sets equal the stock Amp Sim tab's. It loses `gestureBehaviour: Instant` on 79 buttons and `invert: false`, `dragOrientation: Vertical` on 3 knobs. **Not yet tried on a device.**


## 2026-10-03: Force SSD is mounted `noexec`, plugins installed there only show "Load Plugin" (user report, Force, volume `/media/SSD - Force`)

A user batch-installed plugins to the Force's SSD with the desktop installer: all listed under VST, each shows only "Load Plugin" when added to a track. The same plugins installed to the SD card load fine. The user's mount line:
```
/dev/sda1 on /media/SSD - Force type exfat (rw,nosuid,nodev,noexec,relatime,nosymfollow,fmask=0022,dmask=0022,iocharset=utf8,errors=remount-ro,uhelper=edisksd)
```
- **Cause: `noexec`.** MPC cannot `dlopen` a `.so` from that mount. Not the plugin build, not the glibc, and not the spaces in the volume name. This differs from the 2026-09-29 test, where an exFAT USB stick (`/dev/sda1`, no `noexec`) loaded and played, so the options depend on how the drive is mounted (here `uhelper=edisksd`, a drive in the Force's SSD slot): always check the mount line, not the filesystem.
- Independent report (issue #150, Force Gen1, MPC OS 3.9.1): the ForceHD SSD is `noexec`; their patch makes only `/media/ForceHD/vst` executable and loads Dexed and Plaits from it. Not run by us.
- Workaround: install to the internal drive or an SD card (`/sdcard/Synths`).
- Second user report (2026-10-04, Force, volume `/media/FORCE 2`, installer app / web UI): same "mounted noexec" refusal. Fix that worked for them: create a `Synths` folder at the root of the internal drive (with WinSCP) and install there; plugins then load. User report, not run by us. Remounting the drive `exec` is not something we do or document (it needs MPC stopped and a hand edit of the mounts); see `docs/PATCHES.md`.
- **Desktop app bug found while looking (not the cause), fixed:** `readInfo` (`tools/desktop/device.go`) took the mount point from `df ... $NF`, so `/media/SSD - Force` became `Force`; the `/proc/mounts` lookup then found nothing (it writes spaces as `\040`) and the filesystem and options came back empty, which also skipped the symlink and read-only checks. It now reads `df -kP` fields 6+ and matches the escaped name.
- Third user report (2026-10-11, MPC One, installer app 0.5.1): "0 plugin folders found", only the exfat SD card listed, and refused as `noexec`; the internal drive was not offered at all. Cause of the missing internal drive: the scan lists only an existing, writable `Synths` folder, and this MPC One had none on `/sdcard` (its official plugins are on the card). Fix (host test `TestMissingInternalSynthsFolderIsCreated`, not yet run on the device): the app now creates `/sdcard/Synths` at connect when `/sdcard` exists and is writable. The card's mount line was not collected; the refusal says it is `noexec`, so an MPC One SD card can be `noexec` too.
- User report (2026-10-11, installer app 0.5.2, drive `/media/MPC-DRIVE`): after the drive exec patch (status "applied"), the app still called the drive's `Synths` "mounted noexec" and refused to install. Cause: the app took the mount point from `df`, which names the drive for a bind mount of one of its folders, so it read the drive's `noexec` and not the patched folder's `exec`. Fix (host test `TestAnExecBindMountOfTheSynthsFolderIsNotNoexec`, not yet run on the device): the options come from the longest `/proc/mounts` mount point on the location's path. Not a device fact yet that plugins then load from it.
- **noexec check (host tests only, not run on a Force):** the app flags a location mounted `noexec` (`Root.NoExec`, a note on the location, install refused with the reason); `install.sh` prints a warning (it still installs, so a hand-made exec mount is not blocked). Tests: `TestNoexecMountWithSpacesInItsNameIsFlaggedAndRefused` (fake BusyBox-style `df` line and an escaped `/proc/mounts` line; fails with the old parsing), `tools.test_catalog` (70 OK), `install.sh` fragment run against a fake `df` and `/proc/mounts` with and without `noexec`.

## 2026-10-03: network addins bind to 127.0.0.1 by default; the hardened installer on a device (Key 37)
Remote 0.2.2 and Commander 0.1.1 (both built with the installer from 83c6cbd) installed with `install.sh -y -n`, then one
restart. Commander upgraded over 0.1.0 and kept the device's `bind=0.0.0.0`; Remote went on fresh and listened on
`127.0.0.1:6720` only (`netstat -ltn`). From a computer on the LAN, port 6720 refused the connection, and through
`ssh -N -L 16720:127.0.0.1:6720 root@<device>` `/info` and `/screen.png` answered. The shared drop-in gained its
`# lib: 2` line. `sh /data/mpc-addins/remote/uninstall.sh -y` then took Remote out of `LD_PRELOAD`, restarted MPC and
removed the folder (nothing else was in it); Commander and the usb-audio addin kept running. The install message of an
upgrade says the addin listens on the device only even when the kept settings say `bind=0.0.0.0`.

## Stepping of option lists and whole numbers: `settle()` (2026-10-04, offline; from #130 and the Force input probe)
Until now an integer param kept an unrounded "shadow" position so a slow Q-Link turn accumulated, and an option list stepped one
option per event. Two measurements say that cannot serve both inputs: on a Force (MPC OS 3.9.1, "Input probe" above) a Q-Link event
is the read-back value plus 1/128 of the range and a data wheel click the read-back value plus 0.01, one event per detent, so the
wrapper cannot tell them apart; on an MPC One (#130) the wheel on a 1..8 param "only trembled" with the shadow (0.07 of a step per
click, 14 clicks per step) and a drag or Q-Link sweep, measured from where it started, flickered between two values. `settle()`
(wrapper/vst2_wrap.c, code from #130 by poloq-instruments) rounds toward the way the value moves: from the host's last position
while it moves continuously, else from the current value; `shadow[]` is gone. Result: one step per wheel click or Q-Link event, a
sweep up or down without flicker. Cost: a short whole-number range (1..8) crosses its range in about seven Q-Link events on a Force,
where the shadow took about 18 per step. Counting several events per step is #90's opt-in `qlink_ticks`, because the wheel then needs
as many clicks. Test: `poc/steptest` with the stepping section of `tools/host_test.c` (six wheel clicks, six Q-Link events, a sweep
up and back, for an option list and an integer); on the previous wrapper the same checks fail. Not yet re-checked with a hand on a
Q-Link or the wheel after this change.

**Checked on a Force (MPC OS 3.9.1, 2026-10-04), probe build of poc/inputprobe with this wrapper:** `S` is what MPC sent, `E` what the engine got.
- Q-Link on `int` (1..8): each event is +0.055 from the read-back value and steps one whole number (4 events: 5, 6, 7, 8), the known
  cost. On `opt` (9 options) each event steps one option (8 events: 1 to 8).
- Data wheel: +0.07 (`int`) and +0.08/+0.12 (`opt`) per click, one step per click (0 to 5 in six clicks).
- A slow touch drag (0.2 to 0.3 step per event) goes up and back down steadily: engine values 1,2,2,3,3,3,3,4,4,4,4,5,5,5, then
  back to 1 with the reversal taking effect at once. No flicker.
- **A fast drag (0.5 to 0.9 step per event) flickered once:** positions 7.66, 7.22, 6.66, 6.11 gave 7, 7, 6, 7, then 5, 4, 3, 2, 1.
  When two events are half a step or more apart, `settle()` ignores the host's last position and takes the direction from the
  value: 6.11 against a value of 6 reads as "up". The same numbers are what a wheel reversal sends (pos = value - 0.07 after an up
  click, 0.86 above the previous position), so the two cannot be told apart from one event; the 0.5 limit is the compromise that keeps
  wheel reversals right. Known limit: a fast drag over a short range can step one the wrong way at a time.

## Restarting MPC from inside a plugin via `systemd-run` (MPC One, 2026-10-01)
For a plugin that must restart MPC (e.g. to register a new `pluginList-arm` entry), the restart script must not be a plain
child: `acvs.service` has `KillMode=control-group`, so `systemctl stop acvs` kills everything spawned from MPC.
`systemd-run --unit=<name> --collect /bin/sh <script>` starts a transient service in its own cgroup instead. Verified:
launched from a shell placed in `/system.slice/acvs.service` with `LD_PRELOAD=/usr/lib/libforce_cursor.so` set (as a
plugin child would be), `systemd-run` returned 0; the script ran in `/system.slice/<name>.service` with `LD_PRELOAD`
unset (systemd builds the unit's environment, nothing is inherited from MPC), stopped `acvs` (rc 0, inactive),
survived the stop, started it again (new MPC pid, active ~8 s later). The device also has `unzip`, `sha256sum`, `wget`
(BusyBox 1.36.1), `libarchive.so.13`, `libz.so.1`. On this unit `/sdcard` is an empty dir on the nearly full root fs
(~17 MB free); plugins live in `/media/az01-internal/Synths`.

## Plugin Manager POC: install from the MPC screen (MPC One, 2026-10-01)
`mpc-vst-manager` (separate folder) lists `catalog.json` on the plugin's screen, queues installs/removals and applies them:
the plugin downloads each zip with the system libcurl (`dlopen("libcurl.so.4")`, CA bundle `/etc/ssl/certs/ca-certificates.crt`),
checks the catalog sha256 with `sha256sum`, unpacks with `unzip` (children spawned with a clean environment), writes `apply.sh`
and starts it with `systemd-run`, which stops MPC, runs the package's own `install.sh -y [-n] -t /media/az01-internal/Synths`
and starts MPC. Verified end to end with MPC Plaits 1.0.0: one plugin-list entry, settings backup made, MPC back up.
Lessons: GitHub release downloads from the device can stall for tens of seconds (a 30 s low-speed abort failed at 4.5/7 MB),
so resume with `CURLOPT_RESUME_FROM_LARGE` and retry; and text a worker thread changes is never redrawn unless the plugin
sends `audioMasterUpdateDisplay`: `HAS_DISPLAY_REV` in the wrapper polls the engine's `display_rev` every ~100 ms for that.

## MPC's filmstrip cache fills internal storage over a session (MPC One, 2026-10-01)
Every time a plugin screen loads, MPC decodes its filmstrip images (knobs, sliders, `meter`s: `Knob` components with
`knobType: FilmStrip`) into `/var/tmp/filmstrips/temp_<hex>.img`, raw RGBA, and never deletes them while running. `/var` is
an overlay whose upper dir is on the internal data partition (`/data/system/var/overlay`, the same 2.7 GB partition as
`/media/az01-internal`), so the cache eats the space plugins and settings live on. All files dated from the last boot,
so a reboot seems to clear it (not confirmed); MPC restarts (`acvs`) don't. A test session with many plugin reloads
and restarts reached 729 files / 2.2 GB and filled the partition (copies failed with "No space left on device").
The files are not held open between loads, so `rm -f /var/tmp/filmstrips/temp_*.img` frees the space safely
(delete through `/var`, never the overlay's upper dir).
Size per load is frames × frame area × 4. Filmstrip frames used to be square-padded (`square_strip`), so a wide thin
bar as a `meter` was very expensive (a 360×4 bar became 128 frames of 360×360 = 66 MB per load); since 2026-10-07
slider and meter frames are their own w × h (see "reported by other forks" below), which makes that bar ~0.7 MB. For bars use `picture`
(one image per step, mode images, no filmstrip), as the Plugin Manager does.

## Device screenshots (MPC One, 2026-10-01)
`/dev/fb0` exists but stays black: MPC draws through DRM/KMS. The scanout buffer is readable instead: `/dev/dri/card0`
(the display; `card1` is the GPU and refuses KMS ioctls) has one active CRTC with an 800x1280 XRGB8888 buffer, linear
(modifier 0), so GETFB2 + PRIME export + mmap gives the exact screen. The panel is portrait: rotate 270 degrees. The plugin
area is 1280x628 at y=110 of the upright image. `tools/screenshot.sh` does all of it.
Same on an MPC Key 37 (MPC 3.9.1.2, 2026-10-05): the same 800x1280 portrait scanout, upright after the rotation, and
`--plugin` crops both an instrument's edit screen and an insert effect's screen cleanly (both headers are 110 px tall).
The catalog shots for NAM, Chordsmith and Keyscope were taken this way.

## 2026-10-03: patches step (read only) in the installer app, offline only
Design in `docs/PATCHES.md`. Built so far: the drum-pad patch script v4 (`status` ends with a `STATE` line; `install --confirmed` skips the typed question; `status` unmounts the bind mount of `/` that it opened, which v1-v3 left mounted: found by reading the script, fixed and checked with shimmed `mount`/`umount`/`mountpoint`), `catalog/patches.json` + `tools/patch_check.py` (the site build publishes it only if it validates), and step 7 of the app (list and `status` only; no apply). Checked on the host only: `tools/test_patches.py` (13 tests: the script contract against a synthetic stand-in for the MPC binary with its checksums rewritten, the checker, the site build), `go test -race` in `tools/desktop` (new `patches_test.go`, six mutations each fail a test), and `tools/desktop/ui_test/ui_patches.py` (Chromium, API stubbed). **Not run:** `tools/mpc_patch/test_script.sh` with Akai's real MPC (not in the repo), the app against a real Force, or any apply/undo from the app (not built).

### 2026-10-04: the first user of the patches step got "firmware not supported" on the machine the patch was built on (script v5)
Force, Settings says MPC OS 3.9.1. The page showed "This firmware is not supported" with no reason. `status` on the device: `MPC checksum: 7cf96599ec61b1079688f253f3b65b9f`, state unsupported, `/sdcard/MPC-backup/MPC-3.9.1.2.orig` present (its md5 is the stock `592eebc8...`, checked on the device) and `orig-regions.txt` present. So the program is an unrecognised build, most likely an earlier development version of the patch (not confirmed; that checksum is not in the repo): neither stock, nor the current patch (`f899e581...`), nor the two known earlier builds. The app and the script were right; the problem was that `install` and `uninstall` both refused an unknown build, leaving a verified stock backup unusable, and the page gave no reason. Script v5: `uninstall` restores an unknown build from the full backup only when the backup's md5 is the stock one (typed `RESTORE` or `--confirmed`, result verified), `status` ends with `checksum=`; the app shows the checksum, what the patch supports and a pointer to the restore. Tests: `tools/test_patches.py` (the restore, its four refusals, the typed word, the checksum; each mutation-checked) and `patches_test.go`. **Not yet run on the Force:** the restore itself (it stops and restarts MPC and copies 112 MB over `/usr/bin/MPC`).

### 2026-10-04: desktop v0.3.5 tried on the Force that has the unknown MPC build
The patches step (read only) showed what it should on that device: "This firmware is not supported", the device's checksum `7cf96599ec61b1079688f253f3b65b9f`, the checksum and OS the patch supports, and the pointer to the saved backup. One bug in the same row: "a backup goes to true" (the manifest's `backup` folder and the device's has-backup flag shared the JSON key `backup`; the flag won). Fixed (`hasBackup`), with a test of the JSON. The restore from the verified backup has still not been run on the Force.

### 2026-10-04: restore of an unknown MPC build and reinstall of the patch, verified on a Force (script v5)
Force, Settings: MPC OS 3.9.1, MockbaMod. The device had an unrecognised MPC build (checksum `7cf96599ec61b1079688f253f3b65b9f`, see the entry above; what made it is not known) and a saved full backup whose md5 was the stock `592eebc8e1ce0797dc8c98e7002143b8`. With the project saved, the user ran script v5 (`tools/mpc_patch/mpc-drum-pad-patch.sh` at commit `0adeb93`) on the device, over SSH as root: `uninstall` (typed `RESTORE`) printed `restored stock MPC from the full backup`; `install` (typed `PATCH`) printed `patched OK`; the final `status` ended with `state=patched` and the patched checksum `f899e581cba179a831212083f9a55ae0`; and step 7 of the desktop app (v0.3.5) then showed the patch as **Applied**. All four checks passed, reported by the user (the output was not pasted, so the exact lines were not captured here). So on one device and one firmware build the restore-from-backup path of `uninstall`, the reinstall, the `STATE` line with `checksum=` and the app's row all work. Not covered: another firmware, a backup that is not stock (refused in the offline tests only), a device with no backup (offline only), and Apply/Undo from the app (not built).

### Q-Link slow-down prototypes on a Force (MPC OS 3.9.1, 2026-10-04): none kept
Tried on top of `settle()` with the probe build (all offline-tested, then felt on the Force). A Q-Link event is the read-back value plus a
whole number of 1/128 of the range, exact to float precision; a slow turn sends a repeating 1, 2, 3 units.
- **Count units, suppress the event (4 units per step):** wheel and drags unaffected, but the knob does not follow between steps and
  the cadence is uneven (1, 2, 3 units per event): "sticky/jumpy". A touch drag event that happened to be a whole number of 1/128 within
  0.03 (8.03) was counted as a Q-Link burst and jumped two steps up in a downward drag; the test needs to be exact (0.002).
- **Smooth the knob (return a fractional read-back, 8 units per step):** works on an option list (MPC adopts the read-back: 41 events,
  a step per 8 units) but not on a whole number: MPC kept its own count (S 1.05, 1.11, 1.05, 1.11 against read-backs 1.00, 1.12), the
  event after the first looked like a drag and cleared the count, so a slow turn stayed on 1 for 153 events; fast turns jumped out of it.
  The old unrounded "shadow" worked because it returned exactly what MPC had sent; a scaled read-back does not.
- **Touch drag:** `settle()`'s ceil/floor makes the end values reachable only at the very end of the travel and the first event of a
  drag cannot be told from a wheel click (same numbers), so it can step one the wrong way. Plain rounding for continuous drags fixed the
  ends, but a selection on a step must clear the stored drag position or the next wheel click does nothing.
Not tried: what MPC does with a read-back on a multiple of 1/128 for a whole number, and how the stock plugins handle the same Q-Link
(ROADMAP). Per-param counting stays an opt-in in #90 (`qlink_ticks`) with this caveat.

## Engine-driven skins: long text, when= panels and meters switch without a tap (MPC One, 2026-10-01, poc/uiprobe)
`poc/uiprobe` (62 params, 152 IndexedEnabling parts, `HAS_DISPLAY_REV` + `PARAM_TEXT_MAX 128`), nothing touched:
- **Value text up to 80+ characters shows in full** on a wide readout. The 23-character limit was only the wrapper's own
  copy (`copy_str(…, 24)`); `PARAM_TEXT_MAX` raises it per port.
- **when= panels follow values the engine changes by itself** (a 4-state phase every 2 s, three rows with a 6-way
  button state and two badges, 40 three-way values every 0.5 s), once the wrapper reports them with
  `audioMasterAutomate` (it does now under `HAS_DISPLAY_REV`, for every non-text, non-trigger param whose value moved).
- **`meter` redraws live** from an engine-driven value (a 2 s sawtooth), pauses and resumes with it.
- **A dense page stays responsive**: the 40-value tab cycling every 0.5 s, with pads, scrolling and tab switches normal.
So a skin can be a real app screen: status lines, state-dependent buttons/badges/banners and progress bars, all driven
from a worker thread.
Since 2026-10-04 the wrapper re-reads every text readout every 100 ms anyway (see the readout poll above), which covers
status text on its own. `HAS_DISPLAY_REV` runs on that same poll and adds the rest: values that aren't text (states,
meters) and the `when=` panels that hang on them. Rebased on that poll 2026-10-05; not re-run on the device since.

## 2026-10-01: MIDI-generator and control-surface facts from Chordsmith on an MPC Key 37
- **Own port echoes back.** MPC enables a plugin's new ALSA port for track input (`MidiDevices.AutoEnableForTracks`), so every note-on and note-off a MIDI-generating plugin sends comes back into its own track moments later, on the channel it was sent on (verified: output on ch2 returns on ch2, keys stay on ch1). Count sent ons and offs per channel and note and swallow exactly those; filtering only "a note-on for a note still sounding" lets a re-chord's note-offs through as keys let go, which in a mode where every note is a root ran away into a cascade of chords.
- **MPC merges an echo with a held key on the same channel and note**: the key's note-off never reaches the plugin and its chord hangs. Default a generator's output to a channel other than the keys' (ch2). The merged echo's note-on never reaches the plugin either (verified 2026-10-01: the chord's other three echoes came back, the held note's did not, and no note-off followed the key release), so a plugin cannot detect the clash from the echo itself: Chordsmith flags it when a sent note on the keys' channel, for a key still held, has no echo back after 250 ms while other echoes have been seen.
- **Pads send their pad-mode notes**, not 36-51: with a scale pad layout the 16 pads sent C-major notes from C5 (72-98). A plugin that maps pads by note needs the track's pads on plain chromatic notes.
- **Q-Links** are relative encoders on the control surface (CC 0x10-0x13 on ch1, 01 = +1, 7f = -1, accelerated up to about ±4; CC 0x64 is the jog wheel). What MPC makes of them is in "Input probe" above: each event is the value MPC last read back plus a whole number of 1/128 of the range. The Key 37 measurement here (2026-10-02, a logging build, a hand on a Q-Link) agrees with the Force's: one 1/128 step per event on a slow turn, from the read-back value, never from where the turn started. The two differ only in a fast spin: the Key 37's smooth encoders give about 80 events per revolution (a hair of rotation is already 3) and accelerate to about 10 steps per event, 10 ms apart, where the Force probe saw 1 to 3 per event; one run each, so treat both as ranges. In a spin MPC's own running value drifts from the plugin's snapped option until it reads back (after about a second idle it reads back and starts from there again), so a counted direction is noisy and the direct-set branch (a move of half a step or more) does the work. With `settle()` (one step per event) a 9-option list races by on a Key 37 Q-Link and a wobble flips a switch. Opt-in `qlink_ticks` counts events per option or whole-number step instead: at 3 a 9-option list went by in a quarter turn; at 6 about half a turn, a wobble never flipped anything, and a spin walked the list without racing. The count does not time out, so two tiny nudges add up like a detented knob. It stays per param and off by default: the data wheel sends the same small moves (0.01 per click, "Input probe"), so it takes N clicks per step too, and on a Force a counted Q-Link felt sticky and uneven ("Q-Link slow-down prototypes on a Force" above). `"qlink_ticks": 6` is the value for a short list on a port that wants it, checked on a Key 37 only.
- **Tapping the option already selected in a popup list sends nothing** (no setParameter), so the wrapper can't close the list then; tapping the field again closes it.
- **Value text was cut at 23 characters** by the wrapper's own 24-byte copy in effGetParamDisplay, not by MPC. #130 adds `PARAM_TEXT_MAX` (48 in vst.json "defines" shows 47 characters) so a status readout can say a whole sentence; until it merges, text is cut at 23. MPC drew a 42-character readout whole (2026-10-01, Chordsmith).
- **Seven tabs** show as five plus a ">" pager; page 2 shows "<" and the last five.
- **Instruments-browser tiles** (verified 2026-10-01, Key 37, 3.9.1.2). Sounds > INSTRUMENTS draws a plugin as a 270x110 artwork tile when its plugin folder holds `Plugin Skins/browser_images/soundsmode.png` (`.jpg` is tried second); the page builder resolves every plugin in the plugin list to its folder (`<location>/Instruments/<folder>/Plugin Skins`, then `<location>/<folder>/Plugin Skins`) and looks there. The file is read when the page is drawn: no restart. Akai's own instruments map through a name table to firmware `soundsbrowser/sounds-<name>.png` instead (an earlier note here claimed no lookup happens for VSTs; wrong, the file was in the wrong place). Tapping the tile opens the plugin's preset page, which lists `<plugin folder>/Presets/*.xpl` (indexed at MPC startup: new files need a restart); with no presets the tap does nothing. An `.xpl` is `<pluginstate>` with the plugin's `<PLUGIN .../>` description, `<preset>Name</preset>` and a `<state>` holding a JUCE fxb chunk set (`CcnK`/`FBCh`, the uid, the wrapper's chunk) in JUCE's base64 variant (`<size>.` + 6-bit groups, low bits first); `tools/xpl.py` writes one with an empty chunk (the engine's defaults) and `gen_vst.py` ships it with the tile for a vst.json `"tile"`, `file=` using `%payload-path%` that install.sh fills in (whether MPC matches the preset by uid alone is untested). Stock DrumSynth folders also hold a 64x64 `browser_images/trackedit.png`: per the MPC Plugin SDK 1.2 (`docs/plugin-images.md`, read 2026-12-19, not yet device-checked here) it is the TRACK EDIT button's picture on the Main mode panel of a plugin track, drawn unscaled and centred in a 194x70 button; a vst.json `"browser_images"` folder ships it with the tile. Presets saved on the device go to `MPC Documents/Plugin Presets/Instruments/<folder>/`.
- **Toggle and knob names** (MPC draws them from the param names) are a fixed 15-17 px and ignore `label_scale`, so a layout at 1.3 had small names under big values and a toggle's name overran its 120 px box. `scale_names=1` in layout.conf makes them 21 px × label_scale and grows the toggle box and its Q-Link bounds with them (checked on the device at 1.3); it is opt-in so no existing skin re-renders. (2026-10-24, offline only: `slider_v`/`slider_h` ignored it and kept 17/22 px names and values in a 130 px box; with `scale_names=1` they now follow `label_scale` like knobs, and are unchanged without it; `test_shadow_skin.py`.)

### 2026-10-04: a changed skin needs an MPC restart; skins are found by folder name (Key 37, MPC OS 3.9.1)
- Re-inserting the plugin does **not** reload a changed skin: MPC keeps skins in memory and only a restart showed the new one. This
  corrects the 2026-09-24 note and the skill's earlier "skin-only change needs no restart". Browser tiles and `.so` updates are
  unchanged (see above).
- MPC finds a skin by folder name (`<vendor> - VST - <product>`, beside the plugin folder), even when the `.so` loads from another folder.
- The filmstrip cache (2026-10-03 note above) filled the 2.5 GB `/data` partition after a day of restarts (1,201 files, 2.4 GB): the next
  MPC start wrote empty cache files and an addin install failed with "No space left on device" (its `.new` staging kept the live install
  intact). The running MPC had none of the files open and deleting them freed the space. Whether a reboot clears the folder is not known.
- Credit: found by jacob-sabella (PR #162, closed; written up here).

## Knob filmstrips over 16384 px drift as they turn (MPC One, 2026-09-27, MPC Plaits)
A knob with r=80 (170 px frames x 128 = 21760 px strip) visibly moved up and down on the screen while its value
changed; r=58 knobs (126 px frames, 16128 px) on the same page were fine. Most likely MPC's image/texture limit of
16384 px, beyond which the strip is resampled and the frame offsets no longer line up. Keep `2r+10 <= 128`, i.e.
r <= 58 (the largest seen working; r=59 lands exactly on 16384 and is untested). `shadow_skin.py` now warns.

## step_of on an option param (2026-09-27, MPC Plaits)
`step_of`/`step_delta` now also works when the target is an option list: it steps by index, wrapping like a hardware
selector button, and reports the new value with `audioMasterAutomate` from `processReplacing` so the host redraws
anything bound to it (the value text, `IndexedEnabling` pictures). Used for Plaits' two model buttons (a `stepper`
with `prev=`/`next=`). Verified offline; not yet on a device.

## Eurorack/firmware DSP assumes zeroed RAM; a plugin's heap isn't (MPC One, 2026-09-27, MPC Plaits)
Plaits' FM 2-Op engine and most engines after it played silence inside MPC but fine in every offline test (x86,
32-bit ARM under QEMU, and `tools/bench.sh` on the device itself). A device log showed healthy raw engine output
and LPG gain, yet the voice output stayed at Plaits' silence value. Cause: several engines' `Init()` never set
some state (e.g. `FMEngine`'s downsampler taps). On the module that RAM is `.bss`, zeroed at boot; MPC's
long-running process hands the plugin reused heap, so the state could start as NaN, which then stuck in the
voice's LPG filter (a NaN reaches ARM's float->int conversion as 0, i.e. silence) and silenced every LPG engine
on that voice. Fresh test processes get zeroed pages, which is why nothing offline ever failed. Reproduced
offline by overriding `operator new` to fill allocations with 0xFF (`mpc-vst-plaits/tests/dirty_heap.cc`); fixed
by allocating the engine state with `calloc` + placement new. For any port of firmware code: allocate its state
zeroed, and run the host tests with a dirty heap.

## 2026-10-05: ForceHD VST Exec (timomacquis, #150) read in full, adapted and tested offline; not yet run on a device by us
The contributor shared his package (a systemd timer service that makes one folder of a `noexec` SSD executable) and gave it to the project (the maintainer's word; the maintainer is confirming the licence with him; a written confirmation on #150 is wanted). **Listed as untested** (2026-10-05): the maintainer has no SSD to test with, so the patch is marked untested in the manifest summary and the guides and testers are being asked for. All 25 files were read, nothing was run on a device; the shell files parse (`dash -n`), the distribution zip's scripts and units equal its `Source/`, no network access or `eval` anywhere.
- **His evidence (his logs, a Force Gen1, MPC OS 3.9.1, kernel `6.18.26-az01`):** the SSD is an exFAT partition that `edisksd` mounts at `/media/<volume label>` as `rw,nosuid,nodev,noexec,relatime,nosymfollow,...` (the same line our SSD user reported). `dlopen` of a probe library on it fails with "failed to map segment from shared object"; inside his child bind mount (remounted with `exec`, parent unchanged) it loads; a copy outside the folder still fails. Persistent after a full reboot (bootstrap 1.17 s, MPC active at 7.4 s), Dexed and Plaits sound and reopen a saved project. His stated gaps: auto-loading a project before the SSD is ready, absent/late/reconnected disk cases, and the 0.1.3 uninstall and helper apply/revert were not validated on hardware; the English edition was never run on a Force.
- **Our review found:** it hard-codes the drive name `/media/ForceHD` and the folder `vst`; the `/proc/self/mountinfo` compare (`awk '$5==p'`) cannot match a name with a space (the table writes `\040`; reproduced); our plugins keep the `.so` in `Synths/<skin>/`, which his folder choice leaves `noexec`; `status` exits non-zero when inactive and has no machine-readable line; the timer polls forever while the drive is absent; the unit goes into the factory image (`/usr/lib/systemd/system`, root remounted writable then restored). The mount logic itself is careful: `flock`, mount-ID ownership, parent-mount check, a rollback trap, no forced or lazy unmount.
- **Adapted (version 0.2.0, `tools/mpc_patch/drive_exec`, **renamed "drive exec" on 2026-10-05**: nothing in it is specific to that drive or to a Force, "ForceHD" was the label of the contributor's own drive; the on-device names are `/etc/drive-exec`, `drive-exec.timer` and so on, so it never collides with his original `force-vst-exec`, which `status` reports and `install` refuses to touch, `reason=other-install`):** drive and folder chosen and strictly validated (the config is sourced by a root service), default folder `Synths`, mountinfo paths compared escaped, the empty `acvs` drop-in dropped, a wrapper with the `STATE` line (new state `partial`, new `reason=` tokens), typed words, one file. His three systemd units are his, with only the names changed.
- **Tested offline, with real mounts** (`tools/test_drive_exec.py`, root, `unshare -m`): a `noexec` tmpfs at `/media/SSD - Force`; a compiled library really `dlopen`ed before, with, and after the patch (blocked, loads from `Synths`, outside stays blocked, blocked again after removal); the parent mount's id and options never change; install, status, uninstall, repeated apply, an absent drive, a plugin held by a process blocks removal, a failed install rolls back, the typed words, hostile drive and folder names (really mounted, e.g. a quote, `$(...)`), a foreign mount, another version, and the embedded files equal `src/`. Seven mutations of the script each fail a test. **Not covered (tmpfs is not exFAT, no systemd, no MPC):** a Force, exFAT specifics, a reboot, MPC loading a plugin from the folder, `Register plugin folders` after, and any firmware update. The patch is listed in `catalog/patches.json` (read-only in the app); applying it from the app is not built.

## 2026-10-05: button remap as a device patch (hwremap), installer tested offline only
`tools/mpc_patch/hwremap` vendors https://github.com/mmiroshnikov/akai_standalone_remap at `9d2aa57a570b` (MIT; `hwremap.c`, its host test, `configs/mpc-live.conf`, `configs/force.conf`, unchanged) and installs it the same way as the other device patches: one script, `status` / `install` / `uninstall`, a typed word, a backup under `/data/mpc-vst-plugins/backups`. Listed in `catalog/patches.json` as `button-remap`. The library is 32-bit ARM, built with `arm32v7/gcc:11-bullseye`; the highest glibc symbol it needs is 2.17 (`clock_gettime`), plus `pipe2` from 2.9.
- **What the shim's author already tried** (that repo's README, not re-checked here): an MPC Live on Hakai, MPC 3.9.1, and a Force on stock firmware 3.9.0. Hakai gets `/usr/lib/hwremap.so` and a line in `/usr/bin/az01-launch-MPC`. The Force gets `/data/hwremap/hwremap.so` and a systemd drop-in that keeps the `LD_PRELOAD` already on `acvs`. Config is `/sdcard/hwremap.conf`.
- **This installer** picks those two styles itself (launcher file, otherwise `acvs` or `inmusic-mpc`), stops and starts MPC, rolls back a failed install, and will not overwrite a config that is already there or a hwremap that was installed by hand. **Not run on a device.** Offline: `tools/test_hwremap_patch.py` (scratch root, shims; both styles, typed words, rollback, an edited config, a preload that is not a plain path; the unpacked library matches the built `.so`, and the same hex decodes identically with BusyBox awk). The library's host tests passed under ASan/UBSan in Docker (`gcc:11`). The manifest URL is pinned to `82e1c322f8a511e9c8546e9ad1f891b4df54c1c4`.
- **Review fixes (offline, host-tested with a fake systemctl; not run on a device):** a launcher line with an unquoted `LD_PRELOAD=a.so cmd` now gets `:/usr/lib/hwremap.so` (a space made the library the command that ran), and the script checks the unpacked library's size and sha256 before it moves it into place (the awk unpacker has to emit NUL bytes, and a device awk that drops them would otherwise put a corrupt library into MPC's `LD_PRELOAD`). The script now also needs `wc`, `tr`, `cut` and `sha256sum`.

## 2026-10-10: the button-remap installer run on a Force; MockbaMod's input path
Force, MPC OS 3.x, over ssh with no terminal (so the checklist did not show).
- **Stock path works.** With MockbaMod's `boot.sh` moved aside, `sh hwremap-patch.sh install` (typed word on stdin, default options) installed the drop-in and `/data/hwremap/hwremap.so`; `status` reported patched, MPC's `LD_PRELOAD` held the remote addin and hwremap, and the library hooked "Akai Pro Force Private". By hand, every default rule worked: Edit twice (editor), Clip + Left (Arrange), Menu twice (Main Mode), Mixer twice (Master), Mixer + the four arrows (tabs). With the `skipback` rule added, the log showed `remap 93 (double)` (the note-127 tap went out; nothing listens for it). The Mode Menu was at its default layout. Not run on a device: `uninstall`, the checklist, the Knobs options, the MPC Live map.
- **Two installer bugs only a device showed** (fixed in the same PR): `status` chose the launcher style on a Force because `/usr/bin/az01-launch-MPC` exists there without an `LD_PRELOAD` line, and BusyBox's shell exits on `read < /dev/tty` when there is no tty even with `2>/dev/null ||` after it (dash does not, so the offline tests missed it).
- **MockbaMod on: the remap does nothing.** MockbaMod running with MidiLoop, hwremap loaded (a small addon appended it to MockbaMod's preload list): MPC opens a `Virtual RawMIDI` port only and the library, which filters the port named "...Private", attached to nothing.
- **MockbaMod on, MidiLoop disabled (its launcher `AddOns/run_midiloop.sh` renamed): no pads and no buttons after the restart.** Restored by renaming it back and restarting. Re-tried on 2026-10-11 with hwremap not loaded at all (the in-RAM preload list deleted before the restart, so it was rebuilt from the enabled addons only): the pads and buttons were dead again, so it is the missing MidiLoop, not hwremap. On that install the controller's input depends on MidiLoop's preload library (`tkgl_anyctrl_lt.so`) or process; the rest was not investigated.
- **hwremap does not pair with MidiLoop / MockbaMod's input path.** MidiLoop (running) and MockbaMod's `mockbaMagic` put the controller behind a `Virtual RawMIDI` port, which hwremap does not filter, so none of its rules fire; MidiLoop cannot be switched off under MockbaMod without losing the pads and buttons. A Force that wants the remap runs the stock path (MockbaMod's `boot.sh` moved aside), and then loses MidiLoop and the other MockbaMod addons.
- **Key login on the stock path.** MockbaMod keeps the SSH keys in a `/root` overlay that only exists while it boots, so on the stock path key login is refused (password login still works). The stock `/etc` is a persistent overlay (`/data/system/etc/overlay`): a second key file `/etc/ssh/authorized_keys.root` plus `AuthorizedKeysFile .ssh/authorized_keys /etc/ssh/authorized_keys.root` in `/etc/ssh/sshd_config` gave key login back (checked with a second `sshd` on port 2222 that read only the new file). `sshd_config.d` is not included by this `sshd_config`.

## 2026-10-09: hwremap on a Force, checked by hand (button notes, touch taps, combo rule); the installer's options are offline only
Tried on a Force (MPC OS 3.x) with a build of the vendored library loaded through an `acvs` drop-in and a config in `/sdcard/hwremap.conf`; the installer script itself was not run on it.
- **Button notes** (channel 1, from the library's input log): Edit 37, Clip 9, Mixer 11, Menu 2, Shift 49, Up 112, Down 113, Left 114, Right 115 (Rec read as 93; not used).
- **Touch taps** (`tX,Y` writes `ABS_MT_POSITION_X/Y`): the panel reports X 0..1280 and Y 0..720 (`EVIOCGABS` on `/dev/input/event0`) and is rotated against the 1280 x 800 screen: raw x = screen y x 1.6, raw y = 720 - screen x x 0.5625. Checked by taps that opened Arrange (`280,487`), Grid View (`280,360`) and the mixer's bottom tabs (`1232,540 / 301 / 181 / 421`). The stock config's `331,655` converts to screen (115, 207): the Clip Matrix tile at the top of the fixed left column, not the Main Mode house in the grid.
- **`m<Name>` does nothing on a Force.** It presses note 123 (the MPC Live's Menu button) and a channel-10 pad; the Force's Menu is note 2. The rule is logged as fired and MPC ignores it. The Force map therefore taps by position (`b2 t...`).
- **`combo HOLD SRC tokens...`** (the local patch in `VENDORED.md`) fired as designed: Clip (9) + Left (114) and Mixer (11) + Up/Down/Left/Right. The Mixer double-press rule and the Mixer + arrow rules did not interfere. Edit twice sending `d49 b9 u49` (Shift + Clip) opened the plugin editor; Mixer twice reached Master.
- **MockbaMod diverts the buttons.** With MockbaMod's `boot.sh` running, MPC opened only a `Virtual RawMIDI` port and the library, which filters the port named "...Private", attached to nothing (its log showed no buttons). With `boot.sh` renamed away, MPC opened `hw:1,0,1` ("Akai Pro Force Private") and the library hooked it. MockbaMod also rebuilds MPC's `LD_PRELOAD` from its own list file, replacing the drop-in's value.
- **MPC holds the touchscreen**: reading `/dev/input/event0` while a finger (or the remote addin) tapped returned nothing, yet the library's writes to it land. Calibrate by `EVIOCGABS` and a known icon, not by capturing taps.
- **`LD_PRELOAD` in a drop-in needs quotes when it holds a space** (`Environment="LD_PRELOAD=a.so b.so"`): unquoted, systemd splits it into two assignments and drops the value (the loaded unit kept the old list). The installer already writes it quoted.
- **After a full reboot MPC started without the drop-in's preloads** (no `LD_PRELOAD` in its environment; no library mapped) until `systemctl restart acvs`. Cause not found.
- **Installer 0.2.0 (offline only):** the Force map is option blocks (`mixer-master`, `mixer-tabs`, `edit-editor`, `clip-arrange`, `menu-main-mode`, `knobs-short`, `knobs-long`, `knobs-double`; Knobs off by default; `skipback` off too: Rec Arm twice taps note 127 as a placeholder trigger for the skipback-save addin, nothing listens yet, Rec Arm read as note 93 from the press order only). Install shows a checklist on a terminal or takes `--options`, `--with`, `--without`; `options` lists them; `status` shows the choice. `status` on the Force said "launcher" because `/usr/bin/az01-launch-MPC` exists there too (the script the service runs; it sets no `LD_PRELOAD`), so the style check now needs an `LD_PRELOAD=` line in that file and otherwise takes the systemd drop-in. The first real install attempt over ssh with no terminal died at the typed-word prompt: BusyBox's shell exits when `read < /dev/tty` cannot open the tty (`can't open /dev/tty`), even with `2>/dev/null` and a `|| read` fallback, and dash (the offline tests) does not, so the tty is now tried in a subshell first (nothing had been changed at that point). 32 offline tests pass (`tools/test_hwremap_patch.py`, dash; one checks the script text for the unguarded form), and the option, checklist and render paths were run under BusyBox sh and awk in Docker. The manifest URL is pinned to the commit that holds this script.
- **The `skipback` option was removed again (2026-10-10).** It tapped note 127 as a placeholder trigger for a skipback addin. The MPC Skipback addin (`sd88me/mpc-addin-skipback`, 0.3.0) turned out not to need a remap: it hooks `snd_rawmidi_read` on the Private port (read below `hwremap.so` in the preload chain, so it sees the raw hardware bytes, and the bytes pass through unchanged), sees Rec Arm (note 93) pressed twice within 350 ms, saves, and blinks the LED by writing a control change on channel 1 to the same port (controller = button, value = state). Verified on the Force (MPC 3.9.1) with this patch's `hwremap.so` loaded: the double press saved 30.0 s and the LED flashed. A remap-side action would also have had to sit before the addin in `LD_PRELOAD` to inject a note it could read, which the installer's append order doesn't give. An `f/PATH` token that creates a file was built for the same purpose and dropped unpushed. Script otherwise unchanged; manifest re-pinned.

## 2026-10-05: long integer lists skipped entries on a Q-Link and the wheel (Dexed banks, a Force); `nudge_pct` and `order=cols`
Reported on a Force (Dexed 1.0.5 test build): on the BANKS tab the bank Q-Link and the wheel skipped several carts at a time. Cause, from the wrapper (`wrapper/vst2_wrap.c`, "whole numbers"): the bank index is an integer parameter spanning 0..998, and MPC sends a Q-Link event as the read-back value plus 1/128 of the range and a wheel click as plus 1/100 (NOTES "Input probe"), i.e. about 8 and 10 entries on that span; `settle()` rounds toward the move, so each event landed that far on (a short range such as 0..31 stays one step per event, as measured). Fix, opt-in per parameter: `"nudge_pct": N` (gen_vst.py, `param_t.nudge_pct`) makes any move up to N% of the range one step in its direction (combinable with `qlink_ticks`); a larger move still sets outright, and a move that lands on the minimum or maximum from inside that distance counts as a step, because MPC clamps what it sends (a nudge down from bank 3 sends 0, not -4.8). Test: `poc/steptest` has a `long` 0..998 param with `nudge_pct` 10, and `tools/host_test.c` checks six Q-Link events and six wheel clicks up one step each, back down to the minimum, a jump landing outright, and a clamped move at the top (all pass, `tools/test_port.sh poc/steptest/vst.json`, 31 checks). Offline only; not yet tried with a hand on the Force. Same report: the BANKS lists numbered across each row (1 2 / 3 4 ...), so a Q-Link stepping through them jumped left and right; `list ... order=cols` (`shadow_skin.list_keys`) numbers down each column first (left column 1..rows, then the next), so the lists read and step top to bottom.

## 2026-10-07: reported by other forks (Live II, 2026-10-02..05; read from their notes, not re-verified here)
`saustin2010/vst_instruments` keeps a patch against an older commit of this repo (`framework/mpc-vst-plugins.patch`)
whose NOTES sections were verified on an MPC Live II by its owner. Summarised here so ports don't re-learn them; each
needs a check on our devices before it becomes a rule. Survey of the techniques: `docs/COMMUNITY_SKINS.md`.
- **FilmStrip `numFrames` is the frame count.** Stock skins use non-square frames: frame height = image height /
  `numFrames` (Bassline `knob_phase` 76x258 = 3 frames of 86; Electric `slider_distance` 250x6969 = 101 of 69).
  Display meters square-padded and resampled to 128 frames with `numFrames` 127 drew each frame a few px off per step
  (~4.5 px with 32 frames of 141 px). Laid out as stock (frames of the meter's own w x h, `numFrames` = count) they
  drew right. Knob strips (128 square frames, `numFrames` 127) are fine as they are.
- **Tall slider strips.** Square-padded 128-frame slider strips 16640 to 30720 px tall animated wrongly; knob strips
  up to 96x12288 are fine. Their builder caps slider strips at 12288 px (fewer frames). Compare our own 16384 px
  knob limit ("Knob filmstrips over 16384 px drift", 2026-09-27).
- **Animation is expensive.** A display parameter changed from `processReplacing` plus `audioMasterUpdateDisplay` or
  `audioMasterAutomate` does repaint, but MPC's main (screen) thread pays: one 566x122 strip at 15 fps 25-55% of a
  core; a 48-column dot scope at 10 fps 46-58% (peaks ~95%); with one `audioMasterAutomate` per column 107-113%.
  Audio threads were unaffected. Keep pictures still between changes. MPC decodes skin images at 4 bytes/pixel:
  a 566x122 x 384-frame set is ~106 MB of ~970 MB free.
- **Q-Link outlines: one per column.** A 4-knob MPC drives one 4-slot column at a time and outlines that column's
  `qlinkBoundsData` rectangle, so lay each column's controls out together (cf. our `qlink_bounds=column`).
- **The Q-Link sidebar covers x >= ~1025.** Touching a Q-Link slides MPC's panel over the right ~255 px of the page;
  keep controls you watch while turning out of that strip.
- **MPC's PRESET menu lists VST programs** (`numPrograms`, `effGetProgramNameIndexed`, `effSetProgram`): their wrapper
  maps an engine preset parameter (vst.json `"programs"`) or a `presets.json` to programs. In this repo since 2026-10-07 (section "VST programs from the wrapper" below).
- **Plugin menu.** Sorted by type, VST plugins land in one VST folder (instruments, or effects with two inputs); the
  plugin-list `category` moves nothing. Sorted by manufacturer, each manufacturer is a folder. Names sort
  case-sensitively (digits, capitals, lower case).
- **Two-thread engine calls.** The JUCE host sets/reads parameters on its message thread while audio runs on another;
  an engine that assumes one caller can crash (Noisemaker's voice-count change). Their wrapper holds a recursive,
  priority-inheriting mutex per instance around every engine call. In this repo since 2026-10-07 (section "one engine
  call at a time" below).
- **Screen grabs.** `/dev/fb0` is black (MPC draws through a DRM plane); map the scanout buffer from `/dev/dri/cardN`
  (GETPLANE, GETFB, MAP_DUMB). The card number changed between boots (card0, then card1). Cf. `tools/drmgrab.c`.
- **ALSA mirror ports.** MPC adds its own copy ("<client> <port>") of each new sequencer port on its client, which has
  a lower number, so a substring search by port name finds MPC's copy first. Match exactly, or by pid.

## 2026-10-07: VST programs from the wrapper (offline; device-checked in part)
`wrapper/vst2_wrap.c` now reports VST programs (`numPrograms`, `effSetProgram`/`effGetProgram`, `effGetProgramName`,
`effGetProgramNameIndexed`) when vst.json has `"presets"` (a `presets.json` compiled into `params.h` by gen_vst.py) or
`"programs": {"param": key}` (an engine preset parameter: one program per option or whole number). Another fork saw
MPC's PRESET menu list and load such programs on a Live II ("reported by other forks" above). Behaviour, host-tested
(`tools/host_test.c` program checks, ASan) on `poc/steptest` variants:
- Picking a preset sets each listed parameter through the engine's `set_param`, in file order, and reports each one to
  the host from `housekeeping()` (never from inside the host's call), plus `audioMasterUpdateDisplay`.
- Picking the program that is already current does nothing, so a host re-selecting program 0 at load can't overwrite
  a restored chunk. The picked preset index isn't in the engine's state: after a project reload the menu shows the
  first preset's name (the sound is restored from the chunk as before).
- `"programs"` on a `"display": "int"` param names program n by `get_param("<key>:<n>")`, else "<Name> <n>".
- Device check (2026-10-07, Force, MPC OS version not noted; test port = `poc/steptest` copy with `presets.json` of Init/Bright/Dark
  and a 3-control layout): MPC's PRESET menu lists the presets, and picking Bright, Dark and Init moves MODE, NUM and CONT
  on screen (user-observed). **Not checked on the device:** a tweak surviving a project reload and the name the menu then
  shows, re-picking the current preset, and CC 20 moving the first Q-Link (the MIDI CC section stays offline only).

## 2026-10-07: one engine call at a time per instance (offline)
`wrapper/vst2_wrap.c` now wraps every engine call but create/destroy (`eng_set`, `eng_get`, `eng_midi`, `eng_render`,
`eng_process`) in a per-instance recursive, priority-inheriting mutex, never held while calling the host. Why: the
JUCE host calls parameters, chunks and displays on its message thread while audio runs on another, and another fork
saw an engine that assumed one caller abort MPC on a Live II ("reported by other forks" above). `tools/host_test.c`
now runs 3000 screen-side sets/reads/display reads on a second thread while rendering (ASan); every `poc/` port with
a test passes. Links need `-lpthread` (added to `build_port.sh` and `test_port.sh`): on the device toolchain's glibc
2.31, `pthread_mutexattr_setprotocol` is in libpthread. Not yet run on a device; the uncontended cost (one atomic
operation per call) should be checked with docs/BENCH.md.

## 2026-10-07: MIDI CC 20-35 and NRPN control in the wrapper (offline)
After the other fork's Live II finding ("reported by other forks": CC 20/21 from a sequencer moved an instrument's
controls through the track's MIDI input; MIDI-learning from a plugin's port froze MPC there):
- gen_vst.py writes `PLUG_CC[16]` from the first tab's first `qlinks` line (column 1 top to bottom = CC 20-23, column 2 =
  24-27, ...; `-`, triggers and text readouts get none). `effProcessEvents` sets the parameter as a touch would (option
  lists and whole numbers round to the nearest step) and keeps the CC from the engine.
- NRPN n (CC 99 MSB / 98 LSB) with its value on CC 6 (7-bit) and CC 38 (14-bit with the last CC 6) sets parameter n on
  any page; CC 101/100 (an RPN) deselects it and goes to the engine as before.
- The host hears of CC-driven changes from `housekeeping()` at most every 1024 frames, so the screen follows without a
  flood. On by default; vst.json `"cc": false` / `"nrpn": false` turn each off (an engine that reads those CCs itself).
host_test checks a CC 20 move and its report, and an NRPN set, on any parameter that keeps a value set from outside
(engine-driven displays don't). Not yet run on a device.

## 2026-10-07: drive exec `status` was confusing on a Force with two names under /media (user report, Discord, installer v0.4; offline fix)

A Force user saw `No drive under /media is mounted noexec` on the first `status`, then `Drives mounted noexec: /media/662522` (`state=stock`) after closing the plugin manager page and the terminal. Their `/media` held `662522`, `acvs-synths`, `az01-internal`, `az01-internal-sd` and `SSD - Force`; they asked whether the SSD, not `662522`, must be patched.
- `status` only lists mounts that `/proc/self/mountinfo` shows as `noexec` (`candidates`), so `662522` is the drive MPC mounted `noexec` at that time; `SSD - Force` was not a `noexec` mount then (not mounted, or mounted `exec`). `edisksd` names the mount point after the volume label, or a number when there is none; a leftover folder in `/media` is not proof of a mounted drive. Which of the two is the SSD was not shown by the output: needs `mount | grep /media` from the user (not yet received).
- Why the first run found nothing is not established (the drive was probably not mounted yet or was remounted; the user's mount lines were not captured).
- Change (offline only, tested against fake mountinfo and `tools/test_drive_exec.py`): `status` now also prints every mount under `/media` with filesystem, device and `exec`/`noexec`, so the output says which name is which drive.

### 2026-10-09: first Gen2 (MPC Live III) tester report, via SSH as root (device, user-reported)
- `MPC.settings` is at `/data/Settings/MPC/MPC.settings` on Gen2, not `/media/az01-internal/Settings/MPC/`. Our `install.sh` stopped with "MPC.settings not found (not an MPC OS device?)". The tester's staging folder was on a USB drive (`/media/<id>/VST Staging/`, read-only/noexec until `mount -o remount,rw,exec`).
- Fix (offline, host-tested only): every installer (`install.sh`, `uninstall.sh`, `sync.sh`, `mpc-store.sh`, `probe_device.sh`) and the desktop app's default settings glob now also look in `/data/Settings/*/MPC.settings`. Not yet re-run on a Gen2.
- The tester then hit "files damaged (SHA256SUMS mismatch)": expected after hand-editing `install.sh` (it is in SHA256SUMS). Not a bug; no key is involved. The fix above removes the reason to edit.
- Still unknown on Gen2: Synths dir location (`/sdcard/Synths` may not exist), the service name for the stop/start, whether `/sdcard` is the same mount. Ask for `probe_device.sh` output.

### 2026-10-09: Gen2 (MPC Live III) partition dumps read offline (`tools/gen2_image_facts.sh`, tester's `dd` images)
Eleven `mmcblk0pN` dumps, read read-only with `debugfs`. Layout: p1-p6 raw/boot data (not ext4), p7 `factory` (empty ext4), p8/p9 `kernel.fit` (A/B), p10 rootfs (4.1G ext4), p11 `data` (11G ext4, label `data`).
- Confirmed: `MPC.settings` is `Settings/MPC/MPC.settings` at the root of the `data` partition, i.e. `/data/Settings/MPC/MPC.settings` (matches the tester's shell). It holds 5 `<Location>` entries and one `pluginList-arm` line, as on Gen1.
- Confirmed: rootfs has `/usr/lib/ld-linux-aarch64.so.1` and `libstdc++.so.6.0.32` (GCC 13), consistent with glibc 2.39.
- Confirmed: the MPC service is `acvs.service` (plus `acvs-user-partition.service`); there is no `inmusic-mpc` unit on stock Gen2, so the installers' acvs default is right.
- Not yet known: the rootfs `/etc/fstab` does not mount `/sdcard`, so where the internal drive and Synths folders live comes from `acvs-user-partition.service` (see the next run of the script). The rootfs has top-level `/sdcard`, `/synths`, `/content`, `/storage`, `/nvme`, `/data`.

### 2026-10-10: Gen2 (MPC Live III) partition dumps, round 2 (offline, `tools/gen2_image_facts.sh` with symlink/unit output, same tester's `dd` images; p1-p6 raw strings)
- `/sdcard` is mounted from a real partition (`sdcard.mount`, `What=/dev/disk/by-path/...-part1`, i.e. a physical SD/MMC slot), not the internal drive, unlike Gen1/Force where `/sdcard` *is* the internal drive. `/synths`, by contrast, is a **plain empty rootfs directory with no `.mount` unit and no `/etc/fstab` line** on this unit; the rootfs itself is mounted `ro` (`/dev/root / auto ro`), so nothing can be written under `/synths` unless something else bind-mounts a writable filesystem there first.
- `acvs-user-partition.service` (`ExecStart=/usr/bin/setup-acvs-user-partition.sh`) only runs when the devicetree has `chosen/inmusic,acvs-loopback-content`. When it runs, it creates `/data/user-storage-image` (a GPT image file, one partition, PARTUUID `49e572b2-...`, label "MPC User"/"Force User", exFAT), loop-mounted at `/storage` (`storage.mount`, `What=PARTUUID=49e572b2-...`, `Where=/storage`) — this is Gen2's analog of Gen1's internal `/sdcard`. On this tester's device, `/data/user-storage-image` **does not exist**, so `/storage` has never been created/mounted there either.
- `MPC.settings`' `<SynthContentLocations>` (read from the `data` partition's real `/Settings/MPC/MPC.settings`, 82279 bytes) lists exactly: `/media/9A5E-BA8A/Synths`, `/media/Force Disk/Synths` (removable), `/synths/Expansions`, `/synths/Synths` (internal — the Gen2 analog of Gen1's `/sdcard/Synths`), `/usr/share/Akai/Content/Synths` (factory, read-only). Its one plugin-list key is `pluginList-arm` (see the `pluginList-arm-64bit` entry below), holding only factory AIR plugins (e.g. "AW Reverb - kCosmos") — this device has never had a third-party aarch64 `.so` registered, so it doesn't by itself prove what key an installed one would use.
- **Still open**: why `/synths/Synths` is listed in `MPC.settings` as a content location when nothing currently mounts anything at `/synths` on this unit. Possibilities: a udev rule or boot step we haven't found bind-mounts `/storage` (or the SD card) onto `/synths` once created; this tester's unit just never had its user partition provisioned; or `MPC.settings`' location list is written once at factory and is aspirational. Ask a tester to run `tools/probe_device.sh` (now also prints `mount | grep -E 'sdcard|synths|data|media|storage'`, `ls -ld /sdcard /synths /synths/Synths /content /storage`, and `systemctl cat acvs-user-partition`) on a live, booted Gen2.
- Fix applied regardless (harmless either way): `sync.sh`'s default Synths-folder scan now also looks at `/synths/Synths` when it's a real directory (in addition to `/sdcard/Synths` and `/media/*/Synths`), so a plugin manually placed there gets picked up once the mount question above is settled.
- Independently confirmed (second real device, matches the 2026-10-06 Discord report from different hardware): `strings` over the raw `spl1`/`spl2`/`uboot1`/`uboot2` partitions find **no `inmusic-unlock-magic` string**; fastboot plumbing is present but not the OEM unlock command (see `docs/FIRMWARE_BUILDER.md`).

### 2026-10-10: Gen2 (MPC Live III) `probe_device.sh` output, live device (tester-run, settles the `/synths` question above)
Two probe runs on the same unit (root via two different unofficial boot methods, both unrelated to this project; irrelevant to the result, both gave the same facts): `aarch64`, OS base `5.0.18 (scarthgap)` (the az01/buildroot base; the official user-facing version is MPC OS 3.9.1, as the info screen shows — same as other Gen1/Force units here that run a 5.0.x base), 8 cores (`0xd05`/`0xd0b`, i.e. Cortex-A55/A76, matches RK3588), VST2 compiled in (no VST3/LV2), `/data/Settings/MPC/MPC.settings` confirmed again.
- `mount` shows **`/synths` is mounted** from `/dev/nvme0n1p1`, **exfat, `ro`** (`fmask=0022,dmask=0022`) — so `/synths/Synths` exists and (per `ls -ld`, 131072-byte dir, dated Jan 5 2026) is populated, but **nothing can be installed there: it's read-only on this unit.** This settles the open question above: `/synths/Synths` being listed in `MPC.settings` doesn't mean it's writable; whether it's writable depends on what's on the device's NVMe drive and how it got formatted/mounted.
- `/storage` and `/content` are **not mounted at all** (no line in `mount`) — confirms the eMMC-dump finding that `/data/user-storage-image` / the `acvs-user-partition` loopback has never been provisioned on a real unit we've seen, on two separate devices now.
- The only **writable** Synths locations on this device are removable media: `/media/9A5E-BA8A/Synths` and `/media/CARD/Synths` (both exfat, `rw`) — i.e. exactly the existing generic `/media/*/Synths` fallback our installers already scan. **No special Gen2 default is needed for install**; a Gen2 user installs with `-t "/media/<label>/Synths"` for whatever SD card or USB drive they have inserted, same as Gen1/Force with removable media. `/sdcard` and `/synths` are both unusable as install targets on this unit (`/sdcard` isn't mounted at all here; `/synths` is read-only).
- `settings key parts: -arm pluginList` (from `strings` on the live `/usr/bin/MPC`) — same as the offline finding: the binary only has the literal `pluginList` and `-arm` as fixed substrings, nothing fixed for `-64bit`; the full key is built at runtime, consistent with either answer to the open `pluginList-arm-64bit` question.
- Bug found and fixed in `tools/probe_device.sh`: `systemctl cat ... | head -20` isn't valid BusyBox `head` syntax (needs `-n 20`); it errored instead of printing the unit. Fixed; not yet re-run.
- Not yet answered: the `pluginList-arm-64bit` question (needs an actual install attempt with the Crate Digger aarch64 zip, `-t` pointed at a removable Synths folder) and the `acvs-user-partition` unit's `Exec`/`After` lines on a live device (probe bug above).

### 2026-10-10: unverified third-party report — Gen2 plugin browser needs `pluginList-arm-64bit`, not `pluginList-arm` (device, not reproduced by us)
A beta tester of the Hakai VST Manager, testing the Crate Digger aarch64 test release, reports that MPC's plugin browser on a real Gen2 only shows a registered aarch64 `.so` when its entry is under `<VALUE name="pluginList-arm-64bit">`; an entry under `pluginList-arm` sits in `MPC.settings` but never appears in the browser. We have **not** reproduced this ourselves (no aarch64 pilot has loaded on hardware yet), and the one real Gen2 `MPC.settings` we've read offline (above) has only `pluginList-arm`, holding factory plugins — consistent with either key naming being right for third-party `.so` files. Treating it as credible but unconfirmed: `plugin_list.awk` now takes an optional `-v listkey=...`, and `install.sh`/`sync.sh` pick `pluginList-arm-64bit` for an `aarch64` package and `pluginList-arm` otherwise (`tools/desktop/sync.sh` and `tools/desktop/plugin_list.awk` kept identical to the `tools/release/` copies, as `test_catalog.py` checks). **Must be confirmed or corrected on real hardware** by the aarch64 pilot port (docs/GEN2.md item 3) before calling this settled either way.

## 2026-10-09: Maschine Group on an MPC Live (device)
GROUP and SETUP screenshots, now in the plugin's own repo (mmiroshnikov/mpc-maschine-group, `docs/`), taken with `tools/screenshot.sh --plugin`. Writing packed evdev events to the ILI2116 node updates absinfo but does not move MPC's UI (the main thread has that node open). Tab switches for the shots were done on the glass. SETUP showed the copied library path and the How to Add NI Groups copy. GROUP showed the kit list, 4×4 pads and pattern cells with 8-Ball Kit loaded (3 samples missing). Writing `/tmp/maschine-pattern.mid` cannot feed GRID Shift+Paste: `/usr/bin/MPC` has no system clipboard, and GRID reads MPC's own event buffer.

### 2026-10-10: installer app Apply / Undo on the Force (device, user-reported; PR #260)
The Force (MPC 3.9.1.2, drum-pad layout patch already applied, stock backup present, `status` read over SSH before the test) was driven through the 0.0.0-applytest build of the desktop app, step 7. The user reported that it "works well". What was and was not checked by us: before the test, `status` printed `STATE state=patched supported=1 backup=1 checksum=7cf96599ec61b1079688f253f3b65b9f` over SSH (read only); the click-through itself (Undo then Apply, typed `UNDO` / `APPLY`) was done by the user, and the checksums after each step were not read back by us. Only the drum-pad patch was tried; the drive exec and button remap patches have no Apply/Undo run yet, and the app offers default settings only (no per-patch options).

## MPC's host toggles parameter 0 on insert and on every STOP (Live II, 2026-10-10)
A trace on an MPC Live II (MPC OS 3.9.1) showed, on inserting a plugin and on every press of STOP: `effMainsChanged`,
`effSetSampleRate`, `effSetBlockSize`, `effMainsChanged`, then `setParameter(0, 1.0)` and `setParameter(0, <old>)`
(or 0.0 then old, when old >= 0.5). That is JUCE's `prepareToPlay` in its VST2 host ("a dodgy hack to force some
plugins to initialise the sample rate", for plugins without an editor), which MPC runs again on STOP. Harmless for a
knob, but where parameter 0 is a preset (Hera, Fizzik, NuSaw, Percolator's kit ...) each set loaded one, so every knob
moved since went back to the preset when STOP was pressed. The wrapper now holds a host set of parameter 0 until the
next block (or until a read of it, its display text, a preset, the state or another parameter comes) and drops a pair
that ends where it started (`setParameter`, `flush_pend0`); the host's toggle reads nothing in between.
`tools/host_test.c` replays the toggle with every knob moved (`param0_toggle_check`: Hera, a preset at parameter 0,
failed it with 20 of 22 knobs changed before the fix). The toggle is from the device trace; the fix is checked offline
only so far (2026-10-10).

### 2026-10-11: first Gen2 (MPC Live III) plugin load, Crate Digger 1.1.9 aarch64 (device)
Installed with `install.sh -t "/media/<label>/Synths"` (a removable drive; `/synths/Synths` was read-only on this unit, see the
2026-10-10 entry above). It registered, **showed up in MPC's plugin browser, opened and its skin rendered correctly.** This
confirms `pluginList-arm-64bit` (not `pluginList-arm`) is the right key for an aarch64 package on Gen2, settling the previously
unverified third-party tester report (`plugin_list.awk`/`install.sh`/`sync.sh` need no further change). First "Gen2 verified" load
for any plugin from this catalog (`mpc-vst-cratedigger`'s `tested.json`).
- **Not working yet:** the plugin's Discogs search returned an error on-device. Not diagnosed remotely; candidates are network/DNS,
  TLS/certificate store differences in the bundled Python, or something aarch64-specific in the bundled yt-dlp. Needs device-side
  diagnostics (e.g. the daemon's own log, or a manual run of the bundled `python3`/`yt-dlp` with verbose output) before it's fixed.
- The `SHA256SUMS mismatch` installer error hit along the way (1.1.8) was **not** an Akai signing/key issue — see the 2026-10-10
  terminfo entry in `mpc-vst-cratedigger`'s history: the bundled Python's terminfo database has ~25 case-only duplicate filenames
  that collide on the tester's case-insensitive exFAT drive. Fixed by stripping `share/terminfo` at build time (unused, no
  curses/readline UI); worth checking any other plugin that bundles a full interpreter/runtime for the same risk.

## 2026-10-12: hwremap needs to be first in LD_PRELOAD when the remote addin is loaded
On the Force (MPC OS 3.9.1, stock path) with `LD_PRELOAD` = remote addin : hwremap : skipback : commander, no hwremap rule fired and `log 1` wrote no `/tmp/hwremap.log` at all, although `hwremap.so` was mapped in MPC. `mpc_remote_addin.so` exports its own `snd_rawmidi_open`, `snd_rawmidi_read`, `snd_rawmidi_close`, `poll` and `__poll_chk`, so with it first the dynamic linker resolves MPC's calls to it and hwremap's hooks are never called. Putting hwremap first (`hwremap : remote : skipback : commander` in the `acvs` drop-in, then `systemctl restart acvs`) made Mixer x2, Edit x2 and Menu x2 work (user confirmed, device). The installer now puts hwremap at the front of the list (both the systemd drop-in and the launcher style); it used to append. Addins installed later by `addin-lib.sh` add themselves behind it (they edit the winning drop-in). Offline: `tools/test_hwremap_patch.py` passes with the new order. Any other addin that exports `snd_rawmidi_*` or `poll` has the same effect on whatever sits behind it.

## 2026-10-11: the MPC Skipback addin (0.3.0, 0.4.0) on a Force; listed as Experimental
`sd88me/mpc-addin-skipback`: records main out continuously and saves the last 30 to 60 s as a 24-bit WAV on a double press of a controller button. Run on the Force (MPC 3.9.1) with `hwremap.so` loaded before it in `LD_PRELOAD` (device checks 2026-10-10, offline tests ASan/UBSan against a fake libasound and rawmidi):
- **Audio:** MPC opens `hw:2` (ADA2) as 4 ch S32 44.1 kHz interleaved; channels 0/1 are main out. A save is exact (30.0 s = 7,938,044 bytes) and takes 2 to 5 s on the SD card; the audio thread only copies samples.
- **Controller port:** MPC opens the Private port once, input and output, as `hw:1,0,1` (`'Akai Pro Force' / 'Akai Pro Force Private'`). The addin hooks `snd_rawmidi_read` on it (reading below `hwremap.so` it sees the raw hardware bytes and changes none) and `snd_rawmidi_write` (to learn each LED's last value). Rec Arm is note 93 (`90 5D 7F`); a double press within 350 ms saves.
- **LEDs:** MPC sets a button LED with a control change on channel 1 to the Private port (controller = button, value = state), only when it changes; the addin blinks the button's LED (three quick flashes on the press, three slow ones when written) and writes MPC's last value back. Seen values: LED 53 alternates 1/3 with the tempo, 94 = 1, 113 = 4, 56 = 2/4, 0 = 1, 67 = 3. MPC never wrote LED 93 in the tests, so the blink restores 0. The CC protocol is only known on the Force: `led=auto` sends nothing to other models.
- **Where saves go:** `output_dir=auto` takes a mounted `/dev/sd*` volume first (here the 29 GB exfat USB drive at `/media/662522`, saved as `/media/662522/Skipback`), then an external SD card (`/dev/mmcblk1+`), then the Samples folder from `MPC.settings` (`folder3 = /sdcard/Force Documents/Samples`). The rules for other models are unchecked.
- **Other models:** the default button there is Overdub (80), unverified; `button=learn` lets a user double-press any button to teach it (`button.learned`). Not run on a device yet.
- **Installer:** the addin install landed in `hwremap.conf`'s quoted `LD_PRELOAD` (the last drop-in systemd reads) and kept the file's other entries; it also noticed an old MockbaMod `run_skipback.sh` on the USB stick and said so. Buffer: about 48 MB of RAM over the first couple of minutes whatever `window_sec` is.
- **Catalog:** listed as Experimental (`catalog/plugins/skipback.json`; the releases are GitHub prereleases, so the build shows a beta channel and no stable version). A local `catalog_build.py` run on the entry alone: 1 plugin, 2 versions, 0 problems, no risky-call flags.

## 2026-10-11: addins missing after a reboot: `/etc` is mounted after systemd reads its units (Key 37, MPC OS 3.9.1; device)
Reported on a stock Key 37 3.9.1.2 (mpc-addin-usb-audio #2) and a Live II on custom firmware (#1): after a reboot the addin
was not loaded, `systemctl show acvs -p DropInPaths` was empty although `90-mpc-addins.conf` existed, and
`systemctl daemon-reload` plus a restart fixed it. Cause, read on a Key 37 (az01 base 5.0.17): `/etc` is an overlay
(`upperdir=/data/system/etc/overlay`) mounted by systemd's own `etc.mount` (6.6 s into boot), after PID 1 read its units
from the read-only lower `/etc`, so the drop-in in the upper layer is not seen until a reload. That boot started MPC at 8 s
without addins. Nothing stock runs from writable storage after `/etc` is mounted (every unit's `ExecStart`, the launcher
`az01-launch-MPC` and `az01-script-runner` checked), so the fix needs the root filesystem. Not caused by #238: the drop-in
path dates from 2026-10-02. Fix: the addin installer's `mpc-addins-reload.service` (ADDINS.md, "After a reboot").
**Device test (Key 37, 2026-10-11):** USB Audio 1.0.2 reinstalled with the new installer files wrote the unit and the
`acvs.service.wants` link, `/` back read-only. After a reboot: `etc.mount` at 6.6 s, the reload unit 8.8-9.7 s (reload
776 ms), MPC started at 10.2 s with every addin in its `LD_PRELOAD`, `NRestarts=0`, and USB Audio tapping from that first
process. About 1 s is added to boot. Not tested: the uninstall path on a device, MPC OS 2.x (no overlay, so no unit) and
a firmware update.

## 2026-10-13: the real cause of "only the first preloaded MIDI shim works" is the commander addin's `dlsym` (device, offline-verified fix)
The 2026-10-12 entry above blamed the remote addin shadowing hwremap; the preload order was a workaround. `LD_DEBUG=bindings` on the Force (MPC 3.9.1) showed every preloaded library's `dlsym` binding to `mpc_commander_addin.so`, which exports `dlsym`. libc resolves `dlsym(RTLD_NEXT, …)` relative to the library that called libc, which was commander (last in the list), so hwremap, the remote addin and skipback each got libasound's `snd_rawmidi_open` instead of the next shim's: only the first of them ever saw MPC open the controller's Private port. With remote first, hwremap logged nothing; with hwremap first, the remote addin said "MPC's button input wasn't found". Without commander both orders chain (fake MPC with the device's own libraries and libasound, on the Force). Fixes, offline: commander `hook.c` now walks the objects after the caller (test: two preloaded shims ahead of it, 21 expected, 1 before); hwremap 0.2.1, the remote addin and skipback find the next symbol through libc's `dlsym` fetched with `dlvsym` (not interposed), which works with the old commander in any order (x86 host test, preloads remote/hwremap/skipback/commander, both commander builds). Not yet rebuilt or run on the Force. `dlvsym(RTLD_NEXT, name, version)` on the symbol itself does not work: a versioned lookup never matches another shim's unversioned definition.
- **Device-verified (Force, MPC 3.9.1.2, 2026-10-13):** with hwremap 0.2.1 and the fixed remote and skipback shims in front of the old commander, the hardware remaps fire and the remote addin's `/button` presses (SHIFT, CLIP) reach MPC, also after a power cycle. Then with the fixed commander (`dlsym_next` walks the link map after the caller) swapped in, hwremap, remote `press_button` and commander's own features all still work. The shims no longer depend on the preload order.

## 2026-10-12: MIDI channels through a plugin's own port; engine-made changes reach the screen (Live II, MPC OS 3.9.1; device)
From saustin2010's Percolator 2.0.0 (four drum voices, a MIDI channel each, like the Erica Synths Pērkons;
[mpc-vst-percolator](https://github.com/saustin2010/mpc-vst-percolator), `src/midiin.h`):
- **MPC hands a plugin on its track every note-on on channel 1**, whatever channel the MIDI track sent it on, and its
  note-off on the channel it came on (traced: a MIDI track on channel 3, routed into the plugin's track, arrived as
  `90 41 7f` then `82 41 40`). So a plugin can't tell channels apart through its track, and should end a note on its
  note-off whatever the channel (a drone never stopped otherwise).
- **A plugin's own ALSA sequencer input port works as a MIDI track's output.** A writable port (client named after the
  plugin, port "MIDI In"; libasound dlopen()ed, read without blocking at the start of each block, no thread) is listed
  in a MIDI track's MIDI OUTPUT PORT as "<client> MIDI In", and the track's notes and CCs reach it on their own channels.
- **Engine-made changes reach the screen** with `mpc_engine_changed()` (`wrapper/engine.h`): the engine sets its knobs
  and switches from that port's CCs and names each, and the wrapper reports them as it does a MIDI CC's change. On the
  Live II a knob on the page followed a CC stream. Offline: `poc/selfset` in `tools/host_test.c` (reported once, then
  at most every 1024 frames; an option's change with an UpdateDisplay; nothing the engine didn't name).

## 2026-10-13: community USB plugin manager (autorun stick): what it is, what it needs (read offline; not run on a device by us)

A community developer's on-device installer ("Plugin Manager USB", MIT, its own repository; we link to it and do not host it) installs catalog plugins from a USB stick with no SSH. Read from its public docs and `package.py`; **nothing was run**.

- **Reported by them:** tested only on a Live II Retro (Gen1), MPC OS 3.9.1. No Force or Gen2 claim. Windows and native Linux build hosts unverified.
- **How the stick is accepted (from its packager):** `autorun.check` is the SHA-256 of `autorun.json`, `open.sh` and every listed runtime file in sorted order, plus a salt. The salt is 37 bytes read from a fixed offset in the stock `usr/bin/MPC`, XOR-ed with an 8-byte key. The packager accepts one exact `MPC` build (one SHA-256) and one offset.
- **Offline comparison (2026-10-13):** the stock Akai Gen1 3.9.1 update image's `MPC` (112 MB) is exactly the build their packager expects. A modified Gen1 image (extra preload libraries, packed `MPC`) gave no match and no salt; use stock images only. Scanning for 37-byte windows that decode with the published key finds the salt in stock Gen1 3.9.1 (one copy, at their offset), stock Force 3.9.1 (two copies, different offsets) and a device Force `MPC` 3.9.1.2 that differs from stock: **the salt value is identical in all three**. Only its location moves.
- **So** a stick checked for Gen1 3.9.1 should also pass on a Force at 3.9.1 (inference: not tried on a device; whether Force's firmware has the autorun reader at all is unchecked). Open: other MPC OS versions and Gen2. The salt value is Akai-derived: keep it out of the repo; a generator should find it in the user's own firmware by scanning.
- **Risks to state wherever it is linked:** the route can be closed by an Akai update; package scripts run as root with no sandbox; a script that fails partway can leave a partial change; no full rollback; saving the session first matters (the app stops).
- **Not done:** no run on a Force, no docs link yet (add it after a tested result).
- **Force, MPC OS 3.9.1.2 (device, 2026-10-13):** their v1.0.0 stick (FAT32, checksums verified) showed the stock "Have you saved your project?" prompt on inserting it; Open made `az01-script-runner` run `sh /media/<label>/autorun/open.sh` as root (journal). So **the Force accepts the `autorun.check` made for Gen1 3.9.1 and has the autorun reader** (the salt is shared, see above). The stick mounts `noexec`; the runner uses `sh`. Their `setup.sh` then exited at once with "Existing preload setup is unsupported" (our `LD_PRELOAD` addins are in the `acvs` unit's Environment) before stopping MPC, which kept running. Also blocking on a Force: it looks for a MIDI port named "MPC Private", the Force's is "Akai Pro Force Private". Not tried: an unmodified Force with no addins.
- **Our own stick (offline, 2026-10-13):** `tools/usb_stick/` (see `docs/USB_STICK.md`): a generator that scans the user's firmware for the salt (found once or twice, identical, in the stock Gen1 and Force images, raw or as an update image; no false hits over whole root filesystems), writes the same `autorun` layout, and a stick script that runs `mpc-store.sh` (plugin manager by default). The check formula was reproduced exactly against Eurikon's published stick. Ten offline tests with a made-up salt. Not run on a device yet.
- **Our stick on a Force (device, 2026-10-13):** generated from the stock Force 3.9.1 `MPC`, FAT32 stick, MPC OS 3.9.1.2 with four `LD_PRELOAD` addins. Prompt appeared; Install ran `open.sh` as root via `az01-script-runner`, which started `mpc-usb-install.service` (RAM copy of the runtime); `mpc-store.sh` fetched `plugin-manager` 1.2.0 with `wget` (no TLS validation, hashes checked), stopped and started `acvs`, and added the plugin entry. Done in 5 s, MPC running afterwards, `plugin_manager.so` and its entry present, backup beside `MPC.settings`. Addins untouched. Plugin Manager then loaded on a track and worked (user-reported).

## 2026-11-04: the Plugin Manager stick on Gen2 (owner-reported)
The repo owner ran the one-prompt Plugin Manager stick on a Gen2 MPC on MPC OS 3.9.1 around the desktop installer's 1.0 and 1.1
releases: accepted and installed (device, owner-reported; not repeated for the 0.9.0 stick, which is built the same way with both the
armv7 and aarch64 Plugin Manager zips). This closes the "no Gen2 autorun stick run by us" gap below.

## 2026-10-20: autorun route confirmed on Gen2 (community-reported; not run by us)

TheKikGen's MPC-LiveXplore wiki published a write-up of the autorun-stick mechanism (same mechanism as the 2026-10-13
section above: USB/SD script run as root after the on-screen prompt). It frames autorun as a general no-hack root route on
MPC **and** Force firmware up to ~v2.9 / v3.9.1, regardless of prior SSH modding, and **predicts Akai will patch it in
v3.10+** (unverified speculation — a risk to watch for our USB-stick route and the plugin manager).

Community Discord follow-up (2026-10-19/20, relayed, not run by us): the route works on **both generations** — one user
("fuzboxz") reports it confirmed on **Gen2**, and says he found the same bug independently and used it to **enable SSH** on
Gen2. This is the first report that the autorun reader exists on Gen2 and yields root/SSH there. It directly addresses the
open "no documented Gen2 root route" gap in `docs/GEN2.md`, but is **community-reported only**: we have not generated or run a
Gen2 autorun stick ourselves, and the Gen2 salt/offset (which stock `MPC` build, which location) is still unverified by us.

**Offline check against the Gen2 stock image (2026-10-20, us):** `tools/usb_stick/saltscan.py` run over `MPC-3.9.1-Gen2-update.img`
finds the autorun salt in the Gen2 main rootfs (xz stream at offset 35289200), **identical to the Gen1/Force value**
(redacted here — Akai-derived, not stored in the repo — 36 bytes, two copies). So the autorun-check scheme and salt are the **same on Gen2** —
offline corroboration of the Gen2 device report, and our generator's stick should be accepted on Gen2. This is still offline: no
Gen2 device run by us. Caveat/tooling gap: `find_salt()` won't auto-pick on the Gen2 image — it reports "7 different salt
candidates" because the aarch64 rootfs yields 6 coincidental 37-byte printable runs (max WIDTH, no reserved zero-padding) alongside
the real 36-byte salt.

**Fixed (2026-10-20, us):** `saltscan.find_salt()` now drops any candidate whose length equals `WIDTH` (no zero padding) when a
shorter, zero-padded candidate is also present, and only refuses if more than one *padded* value remains. Verified against all three
stock images: Gen2, Gen1 and Force each resolve to the same single value (redacted here — Akai-derived, not stored in the repo; 36 bytes, 2 locations
each) with no manual override needed. `tools/test_usb_stick.py` gained `test_full_width_runs_are_noise`; its two-values test was
adjusted so both artificial salts are genuinely padded (so the "refuse on real disagreement" case still holds). 11/11 tests pass.
`tools/usb_stick/make_stick.py` can now build a Gen2 stick unattended from a stock Gen2 image; still no real Gen2 device run.

## 2026-10-13: users cannot install to external drives (noexec) and the drive exec patch "does not work" (user reports, offline changes only)
- Reports (MPC One / Hakai 3.9.1, a Force, a Crate Digger user): the SD card and a USB stick both "mounted noexec", the app's Install to destination "not selectable", the patch applied but the plugin still did not load. Same cause as 2026-10-03: noexec drives; the app's wording left no way forward.
- Changed (offline: `go test ./...`, `tools/test_drive_exec.py`, no device): the app picks an exec location by default, shows the Install to chooser even with one noexec location, labels it "cannot run plugins: noexec", and links to step 7; its refusal and `install.sh`'s warning name both fixes (internal drive, or the drive exec patch). The patch has a `verify` command (also run after install) that reads MPC's own `/proc/<pid>/mountinfo` to tell "installed" from "MPC sees it". Not known yet whether MPC runs in a separate mount namespace; `verify` will say (`mpc-blind`). Ask the next reporter for the `verify` output. A real bug found by the new test: `awk -v` expands the `\040` in a mountinfo path, so a drive name with a space never matched; use `ENVIRON`.
- Patch limits stated in the docs: `/media/<name>` only, one drive, 32-bit ARM only (a Gen2 device is refused). Multi-drive and `/sdcard`-style mounts are not done.

## 2026-10-14: installer app reconnects and copies again when the SSH connection drops during a copy (offline only)
- Ported from the Android installer fork (gmorb/mpc-installer-android, user-reported on a phone: "software caused connection abort" when the app lost the network mid-copy). Applies to the desktop app too (sleep, Wi-Fi or VPN change).
- `Device.reconnect` dials again with the password kept in memory for the connection and refuses a device whose host key changed; `RunInstall` retries a package copy once (removing the half-copied folder first) and gives up with "Nothing was installed and MPC was not stopped" on a second drop. `connectionLost` treats a closed channel with no exit status (`ssh.ExitMissingError`) as a drop. Safe because MPC is only stopped after every copy has finished.
- Tested offline with the fake SSH device cutting the connection when `tar -xf` starts (`TestACopyThatLosesTheConnectionIsRetriedOnce`); NOT run on a real device or a flaky network.

## 2026-10-14: installer app can create a Synths folder on a drive that has none (offline only)
- Ported from the Android installer fork. The scan (`readInfo`) also lists writable drives under `/media` (`Config.DriveGlob`, their own mount point only, not `az01-*`/`acvs-*`, not read-only) that have no `Synths` folder; the page shows a **Create Synths folder** button per drive; `Device.MakeRoot` runs `mkdir <drive>/Synths && sync` for a drive from the last scan only (a typed path is refused) and scans again, so the folder is a plugin location like any other.
- Our difference: after creating the folder the page selects it only if it is not `noexec` (the existing noexec guidance still applies; nothing here remounts a drive).
- Tested offline: `TestADriveWithoutSynthsGetsOne` (fake device), `tools/desktop/ui_test/ui_drives.py` (stubbed API). NOT run on a real device.

## 2026-10-14: installer app registers every plugin folder as part of an install (offline only)
- Ported from the Android installer fork. A tick box under Install to (on by default) sends `register: true`; `RunInstall` copies the embedded `sync.sh` and `plugin_list.awk` to the device's private temp folder and the generated install script runs `sync.sh -y -n -t <each location>` after the packages, while MPC is stopped for the batch, so MPC restarts once. A failure (exit 5) is reported and MPC is started again. The separate "Register plugin folders" step (step 5) stays for repairs.
- Tested offline with the fake device (`TestInstallCanRegisterEveryPluginFolder`, `TestInstallWithoutRegisterLeavesHandCopiedFoldersAlone`); NOT run on a real device. The user-reported value: plugin folders on a drive that was out when MPC started are dropped from the list and had to be registered again by hand.


## 2026-10-14: working out a "drives always mount executable" patch: remount mechanism and a probe (offline only)
- Known: a user's SSD mount line carries `uhelper=edisksd`, so a helper daemon mounts drives and applies `noexec` (see 2026-10-03). Unknown: whether it has a config option, hard-codes the option, or re-applies `noexec` later (sleep, rescan).
- Offline (x86 container, private mount namespace, tmpfs `noexec,nosuid,nodev` named `SSD - Force`): `dlopen` of a `.so` on it fails with "failed to map segment from shared object"; after `mount -o remount,exec` on the mount it loads. Mechanism only; nothing run on a device.
- New read-only probe `tools/probe_mounts.sh` (`ssh root@<device-ip> sh -s < tools/probe_mounts.sh`) reports the mount options, the disk daemon and its units, config and udev rules mentioning `noexec`, strings in the daemon binary, and whether MPC's process shares the shell's mount namespace. Output from a Gen1 with a drive plugged in decides between a config edit, an automatic mode of drive-exec (bind mount of each drive's `Synths` folder, no choices), or a whole-drive remount.

## 2026-10-14: mount probe on a Force Gen1 (device-verified, read-only; OS base 5.0.17 image (MPC OS 3.9.1), kernel 6.18.26-az01-2026-04-30-rt4, armv7l)
- Run with `tools/probe_mounts.sh` plus read-only `busctl`/`strings`/`cat`; nothing changed. Drive plugged in: the Force's SD slot (an exFAT card via the "Akai MPC SD Card Reader", `/dev/sda1`, label-less, mounted at `/media/662522`).
- **That card was mounted WITHOUT `noexec`** (`rw,relatime,fmask=0022,dmask=0022,iocharset=utf8,errors=remount-ro`, no `nosuid`/`nodev`, no `uhelper=`). So noexec is not applied to every drive by the daemon: it depends on the caller or the drive. The 2026-10-03 SSD line (`nosuid,nodev,noexec,...,uhelper=edisksd`) was not reproduced here (no SSD plugged in).
- The mounter is `edisksd` 0.19 (`/usr/libexec/edisksd`, systemd `edisksd.service`, D-Bus `io.github.inmusicdev.edisksd`, objects `/io/github/inmusicdev/edisksd/dev/<name>`, `Filesystem.Mount(a{sv}) -> s`). No config file for it (no `/etc` file mentions noexec/mount options); udev rules (`80-edisksd.rules`, `90-edisks-az01.rules`, `90-edisks-smex.rules`) only set `EDISKSD_IGNORE` / `EDISKSD_REMOVABLE`, never mount options. The binary holds the strings `nosuid`, `nodev`, `noexec`, `showexec`, `DefaultMountOptions`, `options`: so the option set is built in the program and/or passed in the D-Bus `Mount` options by the caller. **No config switch exists** (approach 1 is out). Whether the D-Bus caller (MPC) or edisksd chooses `noexec` was not determined.
- MPC (pid 860) shares the shell's mount namespace (`mnt:[4026531832]`), so a mount or remount made from SSH is visible to MPC.
- `/` is read-only (stock fstab, root `ro`); `/media` is a tmpfs.
- Not seen: an internal SATA SSD mount, a `noexec` mount of any kind on this device, `drive-exec` installed.
- Second probe, same device, a USB stick added (device-verified, read-only): `/dev/sdb2` FAT32 at `/media/E6CA-9201` is mounted `rw,nosuid,nodev,noexec,relatime,nosymfollow,...,showexec,...` (edisksd's default set; `showexec` is its vfat option so files look executable though the mount is not). MPC sees it with the same options (`/proc/<MPC>/mountinfo`, same mount namespace). So edisksd does mount `noexec` by default; the exFAT card at `/media/662522` in the same listing had none of those options, so something other than the default path mounted it (cause not found; not by a patch, `/etc/drive-exec` does not exist). Both facts favour a per-mount fix that does not assume every drive is `noexec`: bind-mount each `noexec` drive's `Synths` folder with `exec`.

## 2026-10-14: auto exec patch, an executable Synths folder on every noexec drive (offline only; not run on a device)
- Why: the probe above found no config switch for `noexec` in `edisksd`, so the fix is per mount. New `tools/mpc_patch/auto_exec` (version 0.3.0, separate from drive exec, which stays until this is device-verified): a timer bind-mounts `Synths` with `exec` on every `noexec` mount directly under `/media` (internal storage, executable drives, drives without a `Synths` folder, symlinked or already-mounted folders are skipped; nothing is created). Same contract as drive exec: `status` / `install` (type PATCH) / `uninstall` (type REMOVE) / `verify` (+ `release`), a backup, a `STATE` line.
- New problem it has to handle, offline-reproduced: with a child mount on `Synths` the drive itself cannot be unmounted (EBUSY). `release` removes our mounts before an eject; the timer drops mounts of drives that are gone. Whether `edisksd` copes on a real eject is unknown (device test needed).
- Tests (`tools/test_auto_exec.py`, 13 tests, real tmpfs mounts, `unshare`): `dlopen` of a probe library blocked, loads from `Synths` of two drives at once, outside stays blocked, executable drive untouched, late plug-in and unplug, busy release, hostile drive names, foreign mount, other installs, failed install rolls back. Mutations (drop `exec` from the remount; drop the name check) each fail tests. Not covered: exFAT/vfat specifics, systemd, reboot, MPC itself.
- **Device-verified 2026-10-14 (Force Gen1, USB stick FAT32 mounted `noexec` by edisksd, auto exec 0.3.0):** `install` found the stick without choices; the `Synths` bind mount is `rw,nosuid,nodev,relatime,nosymfollow` (no `noexec`), the stick stays `noexec`; before the patch a copied binary failed with "failed to map segment", after it ran from `Synths` (via `ld.so`) while a copy outside `Synths` still failed; `verify` says MPC (shared mount namespace) sees it; applying again does not stack mounts; `release` removed the mount and the timer re-applied it within 8 s. With the desktop installer 0.5.5 draft (Create Synths folder and register ticked, per the user) MonkSynth was installed to the stick and **loaded and played in MPC** (user report; `verify` result=ok plugins=1, two MonkSynth entries in MPC.settings). Not yet tried: unplug without `release`, a reboot, the SSD, the SD card (already executable), the dropped-network copy, `uninstall`.

## 2026-10-14: installer app waits for auto exec; auto exec replaces drive exec (user test on a Force; host tests)
- Device (user + read-only checks): a second empty USB stick (`/media/10B9-5261`) was power-cycle-proof: auto exec survived the reboot, and the first stick's plugin still loaded. On the second stick the app offered Create Synths folder, then refused the install as "noexec" and pointed to step 7; applying drive exec there said `/media/.../Synths is already a mount point: refusing`. Cause: the app checked the mount before auto exec's timer (up to 5 s) had bind-mounted the new folder; drive exec's refusal was correct. The `Synths` mount was in fact executable (`rw,nosuid,nodev,relatime,nosymfollow`, drive still `noexec`).
- Fix (host tests only, `go test ./...`, `TestInstallWaitsForAnExecMountToAppearOnANoexecDrive`): after Create Synths folder on a noexec drive, and before refusing an install on a noexec location, the app rescans for up to 8 s (`execWait`); the noexec note and refusal name the auto exec patch and say to wait five seconds if it is installed.
- Decision (user): auto exec replaces drive exec. Both stay in `catalog/patches.json` (drive exec's summary says it is replaced, so installs can still be removed); the patches refuse each other. Release 0.5.5; the internal drive is not hidden behind a warning.

## 2026-10-14: installer app version check (host tests only)
- The page asks `/api/version`; the app reads `api.github.com/repos/sd88me/mpc-vst-plugins/releases` (hourly, 5 s timeout), takes the highest published `desktop-v<x>.<y>.<z>` tag (drafts, prereleases and other tags ignored; numeric compare, so 0.5.10 > 0.5.4), and the page shows a dismissible banner with the link when it is newer than the app. Silent on a `dev` build, offline, a non-200 or a bad answer; `--no-update-check` disables it. Tests: `versioncheck_test.go`. Not tried on a real network yet.

## 2026-10-15: SurgeXXL yanked from the catalog (user reports of crashes; not reproduced by us)
- Users reported SurgeXXL (`sunskiefer/SurgeXXL`) from the catalog crashing their system. Device, MPC OS and plugin versions were not
  collected; not reproduced by us.
- All versions are yanked (`"surgexxl@*"` in `catalog/yanked.json`): no version is in `catalog.tsv`, so the device store cannot install
  it, and with no stable, unyanked release the build makes it Experimental, hidden from the default site view. The desktop app skips yanked versions too. Devices that already have
  it installed are not touched.
- A `"tier": "experimental"` cap alone was not enough: it only hides the card on the site; `catalog.tsv` lists every stable,
  unyanked version whatever the tier.
- To undo: once a fixed release is out, replace `"surgexxl@*"` with the bad versions (`"surgexxl@<version>"`) or remove it.

## 2026-10-21: a port author's review of the wrapper (source review, plus production reports)
A port author who built a Dexed+ port on this wrapper sent a list of six flaws. Two are fixed in code: the UpdateDisplay on every
host write (above, plus a 50 ms cap) and index-bound params (params.lock, above). The other four are design limits and are now
in docs/PORTING.md:
- every report waits for `processReplacing()`, so nothing reaches the host while MPC isn't rendering;
- readout polls run on the audio thread, and their cost grows with the number of polled params;
- one lock covers set, get, MIDI and render; their SQLite query in `set_param` clicked on every press (production);
- there is no `effGetParameterProperties`, so a control can't be disabled from the host side; make it do nothing in the engine.
Still open: whether MPC's host reads opcode 56's switch and whole-step flags, which could let Q-Links step option and
integer params natively. That needs a probe plugin on the device.

**Result (Force, MPC OS 3.9.1, 2026-10-23): MPC ignores parameter properties.** `poc/propprobe.c` was inserted as an instrument and its Q-Links turned on
track edit → automation. Opcode 56 was never sent (the host only called set/get name, display and label, plus the usual init toggle of
parameter 0). Every param, including the one declared a switch, the integer 0-7 (step 1) and the float with a 0.25 step, received plain
1/128 increments (0.0078, 0.0156, ...), the same as the undeclared one. So declaring `effGetParameterProperties` cannot make Q-Links
step options or whole numbers natively; the wrapper's `settle()` stepping stays the way. Not changed: nothing in the wrapper. (The
fifth param, "display index", was not turned.)

2026-10-22 (offline): `poc/propprobe.c` is that probe. A hand-written AEffect with five params (switch,
integer 0-7 step 1, float step 0.25, plain, display index) that answers opcode 56 and logs every dispatcher opcode and every
`setParameter` value to `/tmp/propprobe.log`. Build with `arm-linux-gnueabihf-gcc -O2 -fPIC -shared -o propprobe.so poc/propprobe.c`
(Gen1) and register it like `textprobe`. Read: is opcode 56 ever sent, and do Q-Link turns of the IntStep/Switch params arrive as
whole steps (compare with Plain)?

## 2026-10-21: params.lock, a build check on parameter order (offline only)
A port author reports from production: inserting one parameter mid-list renumbered everything after it, and the RANDOM
button then wrote a different parameter. Our skins resolve keys to indices when they are built, so a rebuilt skin follows the
new order. A hand-edited or stale TUI.json does not, and neither do saved MPC projects, automation lanes or Q-Link maps, which
store indices. `gen_vst.py` now writes `<port>/params.lock` (the keys in order) and fails the build when an existing key
changes index. Tested offline on a copy of poc/steptest with a param inserted.

## 2026-10-21: at most one UpdateDisplay per 50 ms (offline only)
Follow-up to "no UpdateDisplay on a host write" above: `housekeeping()` now sends at most one `audioMasterUpdateDisplay`
every 2205 frames. A request inside that window waits for the next block after it rather than being dropped, so a held
stepper or readouts that change on every poll can no longer trigger a screen rebuild on every block. host_test checks a
stepper pressed every block for 4096 frames (2 UpdateDisplays). Not yet tried on a device.

## 2026-10-21: no UpdateDisplay on a host write (a port author's device report; verified on our Force)
Reported by another port author (a Dexed+ port built on this wrapper), checked on their Force: on track edit →
automation the physical Q-Links did not move a plugin parameter, or it snapped straight back, while the on-screen knobs
worked. Instruments for sure; effects reported too. Cause: `set_param_now()` set `need_update_display` on every host write,
so each Q-Link event and automation step was followed by an `audioMasterUpdateDisplay`, which MPC answers by rebuilding its
parameter screen (the same rebuild that closed the PRESET popup, `DISPLAY_REV_NO_UPDATE`). They confirmed that removing it fixes
the problem on the device. Our version (`wrapper/vst2_wrap.c`) drops it for plain writes and keeps it for
`step_of` buttons and for params with the new `"refresh_display": true` (gen_vst.py). The 100 ms readout poll (2026-10-01)
already covers what the jv880 fix of 2026-09-24 needed it for. The host test checks that 32 writes cause no UpdateDisplay.
2026-10-23 (device, Force): TR-MPC's slot panels stopped reskinning on a voice change, because `sNN_fam` (the kit, derived from `sNN_src` in the engine) drives
the skin's `when=` panels and MPC no longer re-read it. `"refresh_display": true` on `sNN_src` fixed it (trmpc-vst-v1.0.2, checked on the Force).
Ports that need the opt-in: `dynamic_name` labels following a selector (Machinedrum's `trackN_machine` → `syn1..8`) and
`"poll": false` readouts that depend on a written param. Every port must be rebuilt to get the fix. Checked on our Force (2026-10-21,
JV-880 rebuilt with this and the 50 ms cap): Q-Links on track edit → automation work, and the bank and patch readouts still follow
the stepper arrows and a direct Q-Link turn.

## 2026-10-22: JN-106 (ultramaster_kr106 DSP) on a Force (device)
JN-106 0.1.0 (sd88me/mpc-vst-jn106, catalog id `j106`) loads from Sounds > Instruments, plays and loads its 256 presets on our
Force (MPC OS 3.9.1, armv7). CPU with `tools/bench.sh`, six held notes, by VCF oversampling: 1x 20%, 2x 31%, 4x 53% of a block,
so the port offers 1x/2x only (2x default) and fixes the voice count at six. The Q-Link sweep stays at p99 47% (FAIL) at 2x;
not yet profiled. Open: the PRESET dropdown in the plugin header does not open for this plugin (the Sounds browser works).
The aarch64 zip has not been run on a Gen2 device.

## 2026-10-22: auto exec does not start at boot under a `/usr` overlay; 0.3.1 draft (device read-only checks + host tests)
- Tester report (SSD-less Force, USB stick, 0.3.0): after a reboot the bootstrap unit is loaded and listed under `multi-user.target`, but it was never queued (`Job=` and `ConditionTimestamp=` empty, no journal lines). `/` is `ro`, `/etc` is an overlay, and **`/usr` is an overlay** (`lowerdir=/tmp/usr:/usr`, upper under `/media/az01-internal/system/usr/overlay`) that something mounts after systemd starts. Which add-on mounts it is still unknown.
- 0.3.0's `root-bootstrap.sh` wrote the unit and its wants link to `/usr/lib/systemd/system` while that overlay was mounted, so they went into the overlay's upper layer. systemd builds the boot transaction before the overlay exists, so it never saw them. A later daemon-reload makes them look installed. **Confirmed on the tester's Force (2026-10-22, read-only):** through a bind mount of `/` the root filesystem has no `auto-exec-bootstrap.service`; the overlay's upper dir holds the unit and the link (dated the 0.3.0 install). Only `/etc/mtab` mentions `/tmp/usr`, so what mounts the overlay is still unknown.
- Control (user's Force, 2026-10-22, read-only): no `/usr` overlay, the unit and link are in the root filesystem (seen through a bind mount of `/`), and the bootstrap started at boot.
- 0.3.1 (host tests only): the unit is written through a bind mount of `/` (under any overlay); `status` reports `partial reason=bootstrap-missing` when the root filesystem lacks it. Tests: `test_the_bootstrap_lands_in_the_root_filesystem_under_a_usr_overlay` (fails on 0.3.0), `test_status_reports_a_bootstrap_that_only_an_overlay_holds`. **Device-verified 2026-10-22 (tester's Force, USB flash drive as the exec drive):** 0.3.0 removed with its uninstaller, 0.3.1 installed from the installer app (0.5.5 with a test catalog via `--catalog`), two reboots without manual starts: the exec mount came up and plugins loaded from the drive both times.
- **0.3.2 (2026-10-22, offline):** the tester then found the internal-bay SSD (`/media/Force SSD`, exFAT, `noexec`) was never picked up: `noexec_drives()` only printed the USB stick. Cause: BusyBox awk treats the backslash in `[^\/]` as a literal, so `/media/Force\040SSD` failed `^\/media\/[^\/]+$`. gawk and mawk accept it, which is why the host tests (with a "SSD - Force" drive) passed. Reproduced and fixed with `busybox:1.36` in Docker (the pattern is now the string `"^/media/[^/]+$"`); a test rejects `[^\/]` in the script. `drive_exec` (replaced, kept for uninstalls) still has the old pattern.
- **In-place update (2026-10-22, offline):** the installer app only runs the current script, which refused an installed 0.3.0/0.3.1 (`unsupported reason=other-version`), so users had to uninstall over SSH. 0.3.2 now reports those as `state=old-patch supported=1` (the app shows "Older version applied" with Apply and Undo), and `install`/`uninstall` remove them with their own `/etc/auto-exec/uninstall.sh` first. Unknown versions are still refused. Test: `test_an_older_version_is_updated_in_place` installs the real 0.3.0 and 0.3.1 scripts from git history (CI now checks out with `fetch-depth: 0`). Not yet run on a device.

## 2026-10-22: MPC Live III (Gen2) network reachability from a brand-new unit, stock MPC OS 3.9.1

A fresh Live III (no MockbaMod, no SSH setup) was brought onto the network for the first time, alongside the existing Force
path above (which already has SSH; see `docs/FIRMWARE_BUILDER.md` and the device-specific access note kept out of this repo).

- **USB-C is audio/MIDI only.** Plugged into a PC, it enumerates purely as a USB class-compliant audio interface and MIDI
  device (confirmed from the host OS's device list: one MIDI endpoint, one audio in/out pair, no network adapter, no mass
  storage, no serial/debug interface). USB-C is not a path to the device's filesystem or network stack on this hardware;
  don't plan on it for install/SSH/debug access.
- **Wi-Fi gotcha: router "Smart Connect" / tri-band auto-steering breaks the connect with no useful error.** On a tri-band
  router merging 2.4/5/5GHz under one SSID with band-steering, the Live III's embedded Wi-Fi stack associated then failed
  with a bare "Failure" (no detail) — WPA2-Personal/PMF-off were already correct, so this wasn't a security-settings issue.
  A temporary guest 2.4GHz-only SSID connected fine, confirming it. Fix: disable Smart Connect's auto band selection and
  give 2.4GHz its own dedicated SSID (same WPA2-Personal credentials, mode b+g+n, channel width 20/40MHz, AP isolation off,
  PMF disabled) rather than letting the router steer it. The Live III joined that split SSID and got a normal DHCP lease.
- **Stock device has no SSH.** Once on the LAN with a real IP: ICMP ping succeeds; TCP port 22 actively refuses the
  connection (no sshd running, not just filtered); port 80 answers HTTP with a 404 (likely Akai's `az0x-webserver`, see
  `docs/FIRMWARE_BUILDER.md` "Why"). So a stock, unmodified unit is reachable on the LAN for read-only network probing but
  has no root/SSH access — that still needs the firmware-builder route (Force-only, unflashed so far) or the autorun-stick
  route (`docs/USB_STICK.md`, Gen1/Force-verified only; Gen2 is offline-corroborated, not run by us; see `docs/GEN2.md`).

## 2026-10-23: MPC OS 3.10.0 removes the autorun-stick root route (offline, static analysis of the stock update image)

Compared the stock `MPC-3.9.1-Gen2-update.img` and the just-released `MPC-3.10.0-Gen2-update.img`: extracted each image's main
xz rootfs with `debugfs`/`xz`, diffed the `MPC` executable. 3.9.1's `MPC` has the `autorun`, `.json`, `.check`, `open.sh` literal
strings that the autorun-stick mechanism depends on, and `tools/usb_stick/saltscan.py` finds the salt at two offsets as before.
**3.10.0's `MPC` has none of those strings or the salt bytes** — they are gone outright. In their place, immediately next to the
same "Script detected... Do you want to run it?" prompt code, 3.10.0 adds `*.scriptpkg` and `/usr/bin/az01-signed-fs`: a signed-
package scheme replacing the salted-hash check. This matches TheKikGen's prediction (NOTES.md 2026-10-20) that Akai would patch
autorun at firmware v3.10+ — now confirmed, not speculative. `docs/USB_STICK.md` and `docs/GEN2.md` updated. Not flashed to any
device; purely a binary diff of the two stock images. (See also a single unverified community report, relayed, that a live
3.10.0 OTA update left one device's rootfs still reporting "3.9.1" underneath — if real, the live update path and a full image
reflash may not behave the same way; not something to rely on without a direct device check.)

## 2026-10-23: poloq's Plugin Manager had no Gen2 (aarch64) build; Gen2-compat PR opened upstream

`tools/usb_stick`'s stick defaults to installing `plugin-manager` (poloq-instruments/mpc-vst-manager) via `mpc-store.sh`, which
already refuses an install with no Gen2 build — and that plugin had none, so the stick's default install did nothing on a real
Gen2 device. Forked the repo, branch `gen2-compat`: `vst.json` now lists `aarch64` in `targets`; the device probe's `bad_fs()`
now accepts `exfat` (Gen2's `/nvme` is exFAT, not ext4); the `MPC.settings` glob now also checks `/data/Settings` (Gen2 has no
`/media/az01-internal`); the installed-plugin scan reads `pluginList-arm-64bit` on aarch64 instead of `pluginList-arm`; the
internal-storage preference and defaults list include `/nvme/Synths`; and `do_launch()`'s restart path was `#ifdef __arm__`
(32-bit ARM only — on a real aarch64 build it silently took the dry-run branch and never actually restarted MPC), now
`#if defined(__arm__) || defined(__aarch64__)`. Tested offline only: a new fake device `tests/devices/gen2.sh` (modelled on the
confirmed Live III layout) resolves to `/nvme/Synths` under the existing x86 `tests/run.sh`, and the same build re-run under real
aarch64 emulation (QEMU, `arm64v8/gcc:12-bookworm`) confirms the `uname()`-gated branches actually take the Gen2 path for real.
PR: <https://github.com/poloq-instruments/mpc-vst-manager/pull/12>. Not run on real Gen2 hardware; not merged.

## 2026-10-23: three addins confirmed together on a real Gen2 device (Live III, MPC OS 3.9.1); two device-found installer bugs fixed

mpc-addin-remote, mpc-addin-skipback and mpc-addin-commander (each already Gen2-compat per their own PRs above) installed and
device-tested on a Live III, all three loaded together with no conflicts (`tested.json` in each repo):
- **remote** 1.0.1: screen capture `"ok"` at 1280x800, touch device found — the RK3588 AFBC/tiled-buffer risk flagged in its PR did
  not materialize; this device's scanout is a linear buffer.
- **skipback** 0.6.1: loaded, LD_PRELOAD confirmed.
- **commander** (PR already merged upstream as v1.1.0 before this session caught up to it): loaded, HTTP answering, its
  `dlsym(RTLD_NEXT)` preload-chaining fix holds with the other two present.

**Found installing the first one (remote): the shared addin installer never worked on this device at all.** Two bugs, both in
`tools/release/addin/addin-lib.sh`, neither caught by the existing test suite because no test ever made the drop-in's own target
directory genuinely unwritable (only the *unit file* in the read-only-root test case, never the drop-in's folder):
1. `preload_add`/`preload_remove` never remounted root before writing the shared `LD_PRELOAD` drop-in to `/etc/systemd/system` —
   only `boot_reload_add`/`remove` did, for a different problem (the `/etc`-is-an-overlay boot race). Worked by luck on every
   device seen before (Gen1/Force: a writable root, or `/etc` already on a writable overlay).
2. Even with that fixed, this device's root is **true dm-verity** (`/dev/dm-0`): `mount -o remount,rw /` is refused outright, not
   just permission-denied, so there is no way to write under `/etc` at all, ever. Fixed with a `/run` (tmpfs) fallback
   (`resolve_dropin_root()`): not persistent, so `install.sh` now also carries into the installed folder (`install.sh` and
   `mpc-plugin.json` added to `SELF_FILES`), letting `sh /data/mpc-addins/<id>/install.sh -y -n` redo the entry after a reboot
   without the release zip.
3. The USB stick's `run.sh` (`tools/usb_stick`, branch `usb-bootstrap`, local only) now does exactly that for every installed
   addin on each boot it is inserted for, so reinserting it restores both SSH and every addin in one step on this device.

Verified end to end on the device itself: wiped the `/run` drop-in by hand (what a real reboot does) and ran the stick's exact
loop — all three addins' `LD_PRELOAD` entries came back correctly from just their own folders. docs/ADDINS.md documents the new
"/run fallback" case; `tools/test_addin.sh` cases 15/16 (remount works / is refused outright) and 3c (the folder's own install.sh
after a simulated reboot) cover it offline. Issue #515 (the nightly catalog build failing commander's Gen2 asset on the
now-stale "addins are armv7 only" check) is the first real-world confirmation the fix was needed; #512 merged to close it.

## 2026-10-23: MPC fills its filmstrip cache in RAM and never empties it (MPC Live III, Gen2, MPC OS 3.9.1; device)
Found while testing a plugin with a many-knob skin: MPC raised a **"Low Memory!" System Resources dialog** (a 100% meter) with the
project idle. `/var/volatile` is a 3.9 GB tmpfs on this device, and it was 100% full: all of it in `/var/volatile/tmp/filmstrips/`
(`/tmp/filmstrips` shows the same files on Gen1/Force), 1,660 `temp_<hash>.img` files, 3.96 GB, the oldest from the boot a day earlier.
MPC writes one file per distinct knob filmstrip each time it loads a skin and **does not delete them** (not on project close, not on an
MPC restart through `acvs`; only a reboot clears the tmpfs). `MemAvailable` was 380 MB of 8 GB, with 5.7 GB of it shown as `Shmem`.
- A skin with ~190 live knobs wrote 86 files / 195 MB each time it was loaded (several loads per install and restart); the same plugin's
  later skin, which reuses one knob strip and fewer controls, wrote 11 small files. So **many distinct knob sizes or strips per skin
  cost RAM on every load**: keep knob sizes and strips few (docs/PORTING.md's skin checklist).
- MPC held none of the files open or mapped (checked `/proc/<pid>/fd` and `maps`); deleting all of them over SSH freed 3.96 GB
  (`MemAvailable` 380 MB -> 4.4 GB) and the running project kept drawing. Workaround on a device that shows the warning: reboot, or
  `rm /var/volatile/tmp/filmstrips/temp_*.img`. Not verified on a Gen1/Force or whether MPC re-reads an old file by name.
- It refills fast: after the clean-up above, several MPC restarts and plugin loads (a plugin being reinstalled and re-added) put **2,091 files / 3.97 GB** back into the
  tmpfs within about two hours, and the "RAM at 100%" the user saw when changing a plugin's ROM was this cache, not the plugin. Emptied again (`MemAvailable` 0.46 -> 4.5 GB, MPC's
  own `RssShmem` unchanged at 1.38 GB). Osirus's emulator memory shows in MPC's process as two 576 MB `/dev/zero` shared mappings (gearmulator's DSP memory), about 1.4 GB of shmem with a Virus C ROM.

## 2026-10-23: Osirus (Access Virus emulation) CPU on a Live III (device; first reading, one patch, no bench)
The Osirus port (own repo, Gen2 only) runs gearmulator's DSP56300 JIT on an emulator thread inside MPC. Playing a Virus A ROM
(likely; the first ROM in the folder) the emulator thread used **about 59% of one core** over 10 s (`/proc/<pid>/task/<tid>/stat`,
nice -10), MPC's four AudioWorkers 2-5% each, load average 1.1 on 8 cores. The same engine renders a Virus A at ~9x realtime on an x86
WSL host, and `tools/bench.sh` is useless for this plugin (silent PASS, 5% p99): its worker thread is paced by the audio ring, which
the bench's unpaced loop starves (docs/BENCH.md already warns about background threads). Virus B and C need more DSP time; their
default DSP clock reduction (45% / 35%) comes from a Move's Cortex-A72 and has not been checked here. Sound and the skin were confirmed
working by the user on the same unit.

## 2026-10-23: the wrapper spreads its text polls over the blocks, and skips text the skin never shows (offline only)
Two of the follow-ups from the port author's review (flaw 3, poll cost on the audio thread). `housekeeping()` used to read every
polled readout in one block every 100 ms (and every `<key>_on` in one block every 10 ms), so a port with hundreds of text params had
a spike on the audio thread at each poll. Now each block visits its share of the list (`poll_list`, a cursor and an accumulator of
frames x params), so every param is still read about once per 10 / 100 ms and a changed text still asks for an UpdateDisplay within a
period, but no block reads them all. And `gen_vst.py` (`shown_keys`) marks a `"display": "string"` param `no_poll` when the layout never
mentions its key (a widget's `key=`, `get=`, `when=`, a list's `<key>_N` tiles, a `qlinks` line): nothing on the skin shows it, so nothing needs
refreshing. `"poll": true` keeps one polled; a layout with `%`, `*`, `{` or `$` in a widget value, no layout, `custom_skin` and `skin_post` poll everything.
Checked offline with `poc/polltest` (40 readouts, 30 shown, one tile with `_on`): 0 reads of the 10 unshown, about 297 reads a second of the shown,
at most 1 read in any block (the old wrapper: 40 in one block and 100 reads of the unshown), a change reported in under 40 blocks, a tile within 3,
the tile asked about every 10 ms. The same test fails on the old wrapper. Not measured on a device; the saving is the old worst-block cost (docs/BENCH.md).
On our ports it skips: Clementine 3 (`patch_name`, `bank_name`, `browse_bank_name`), Luckydip 2, Morpho-PE 1, Sturm 3 (`patch_name`, `bank_name`, `bank_range`),
Maschine 4, Rhythmbank 6; JV-880, Dexed and Profit-8 show all theirs. Existing builds keep polling everything until rebuilt.

## 2026-10-24: MPC 3.10 app on a Live III kept on MPC OS 3.9.1, at every boot from a USB stick (device: Live III, MPC OS 3.9.1)
- The 3.10.0.49 binary resolves against the 3.9.1 rootfs libraries (same 23 NEEDED, all undefined symbols resolve,
  glibc ceiling 2.39; offline), and `acvs.service` and `az01-launch-MPC` are identical in both releases. So a drop-in
  `BindReadOnlyPaths=<kit>/MPC:/usr/bin/MPC <kit>/Akai:/usr/share/Akai` on /run starts 3.10 in MPC's own mount namespace;
  nothing on the read-only root changes and a reboot reverts it. The Live III's controller firmware is byte-identical in
  both releases, so 3.10 flashes nothing. Ran on the device across several MPC restarts and two reboots with addins (commander, remote, Skipback) loaded.
- The stick's `autorun.json` with `askQuestion: false` runs without a prompt at MPC start, once per boot (the MPC restart
  it causes did not run it again; journal count 1). Hands-free boot to 3.10 in about 30 s.
- The autorun check salt read from the official `MPC-3.9.1-Gen2-update.img` signs identically to the one in the device's
  own binary. Built with `tools/mpc310_on_391/` (2 copies of the salt found in the image, as in the binary).
- Caveats: 3.10 may rewrite `MPC.settings` (the stick backs it up first); projects saved in 3.10 may not open in 3.9.1.


## 2026-10-26: Xenia (Waldorf Microwave XT emulation) port started (offline only, no ROM, no device)
Own repo `mpc-vst-xenia` (Gen2 only, GPL-3.0), built like the Osirus port. "Xenia" is gearmulator's name for its Microwave XT plugin (`waldi/xt/xtLib`, on `wLib`, the
68k `mc68k` emulator and the DSP56300 JIT); unlike Osirus there was no Schwung glue to adapt, so `src/dsp/xenia_engine.cpp` drives `xt::Device` through
`synthLib::Plugin` itself. Facts so far, all from source and offline runs, none from a ROM or a device:
- ROM: `xt::RomLoader::findROM()` takes a 256 kB `.bin` starting `C0 DE`, or two 128 kB halves (starting `C0 00` / `DE 00`), or an OS update `.mid` (166-171 kB) over a full ROM; the highest version wins.
- Parameters: single parameter change sysex `F0 3E 0E <dev> 20 <part> <idxH> <idxL> <raw> F7`; `xt::State` caches the edit buffer and ROM singles (bank A/B, `getSingle` offsets 0 and 100)
  and forwards to the device; a ROM single is fetched by a `SingleRequest` (`00 <bank> <prog>`) the device answers with a 265-byte dump (name at byte 247, 16 chars).
- The device runs at 40 kHz with 4 output channels (main 0/1); `Plugin` resamples to the host's rate. Boot is synchronous inside the `xt::Device` constructor (runs the firmware until `isBootCompleted`).
- Offline: the wrapper host test passes with the engine linked (x86, ASan/UBSan, no ROM: the engine reports "No Microwave XT ROM in xenia/roms/"); an aarch64 `xenia.so` links with `--no-undefined`.
  A Debian bookworm toolchain (the Docker image) keeps glibc <= 2.36; an Ubuntu 24.04 cross toolchain links `__isoc23_strtol` (GLIBC_2.38), which the catalog would reject.
- A Chromium without Docker can render the skin: `pip install --target` Playwright, a `sitecustomize.py` that gives `launch()` the installed browser's `executable_path`, and `tools/gen_vst.py` / `studio.py preview` run unchanged.
- Popup lists of 97 options (wavetable names) open as a 9-column x 11-row panel with `cw=118`; a list of 128 numbered options (LFO delay, arp tempo) cannot fit and is a knob instead.
Open: the first boot of a ROM, level, CPU on a Live III, everything on a device. Status and next steps: `mpc-vst-xenia/docs/DEVELOPMENT.md`.


## 2026-10-27: Xenia first ROM boot (x86) and first run on a Live III (device: Live III, MPC OS 3.9.1.2)
`mpc-vst-xenia`, tested with a real Microwave XT ROM (two 128 kB halves). x86 facts come from `test/engine_test.cpp`, device facts from the user's Live III.
- **The XT boots in Multi mode, and a single dump to the Single-mode edit buffer (`0x20`) is accepted and ignored.** On the device the bank/preset steppers changed the name and the
  value cache but the sound stayed the same; the x86 test reproduced it (four different presets: the same rms and brightness). Sending the ROM single to the Multi-mode edit buffer
  (`0x30`, location 0 = part 1, checksum redone) makes the presets sound different. Single parameter change sysex works either way (the part byte addresses it). The test compares a
  note's rms and brightness across presets: names alone prove nothing.
- Boot of the emulator takes 0.5-0.7 s on x86. The engine must not report Ready until the first sound has arrived, or the first notes play the power-on state (silence).
- ROM single requests are sometimes dropped by the emulated XT (one request per four blocks): the name harvest needed 3 passes on x86 to get all 200 names, so it re-scans for what is
  still missing (bounded); a once-through harvest left tiles blank until selected on the device.
- Level: with the sound in the right buffer a note (MIDI 60, velocity 100) peaks at 0.165 (-16 dBFS) at 1.0 gain, so the GAIN default is 250% (peak about 0.31 on x86). **Not compared with a
  factory instrument:** the Live III has no audio capture tool and the factory synths are firmware built-ins.
- **CPU on the Live III:** the emulator's thread (`DSP A`) takes 35-36% of one of the eight cores (three 10 s windows, DROPOUTS 0); x86 21%. The cost is the emulated DSP running at the real
  instrument's speed, so it is the same whatever is playing. Method: `utime + stime` (fields 14 and 15) of `/proc/<MPC pid>/task/<tid>/stat` (the process-level `stat` is the main thread
  only); BusyBox has no `getconf`, CLK_TCK is 100. `bench.sh` is meaningless here (silent PASS).
- Skin: a list row's text defaults to `theme_accent`; with `theme_lcd` == `theme_accent` the text is invisible on an idle tile and only shows on the lit one (and the same for readouts and
  popups), so keep the two apart (Xenia: olive `theme_lcd` 9fae62, near-black accent 1f2414) or set `tcolor=` on the list. A selected tile's border takes `theme_seg_active` (from `shadow_skin.py`, not checked by eye on the device). Panel frames come
  from `skin.css` (`.frame-border`, `.frame-title`, `.frame-rule`); the chassis brightness is set in `tools/make_skin.py` (a wordmark baked against the old colour needs its RGB brightened with
  the same factor, or a darker box shows behind it).
- Q-Link sub-pages: several `qlinks "Title" = key,...` lines under one tab make one MPC sub-page each (up to 16 keys, four per outlined column, `-` leaves a slot empty). A tab with more knobs than
  one set holds needs them or the rest have no Q-Link. A column that mixes keys from several rows outlines one big rectangle: group each column by what is drawn together.
- Install: `install.sh` into `/nvme/Synths` prints `cp: can't preserve ownership` for every file (harmless). Once in nine installs `acvs` was left inactive after the installer's stop (no
  "canceled" message): `systemctl start acvs` brought MPC back. A restart cleared the filmstrip cache (524 MB afterwards; 3.9 GB before the first install).
- Verified on the Live III: loads, sound, bank and preset steppers, BANKS tiles and the data wheel on banks and patches, Q-Link sub-pages, the option popups (wavetable list), DROPOUTS 0.
  **Not verified:** saving and reloading a project, INIT PATCH, long sessions (a stuck note seen once at the start of the early builds did not recur; PANIC clears it), the level against a
  factory instrument.

## 2026-10-27: desktop installer "easy stick" (offline; device test pending)

- Eurikon's `v1.2.0-beta.1` zip (sha256 `8e8aa956...ab22`, 1.8 MB) read offline: a universal stick (`autorun/` for 3.9.1, `Plugin Manager helper.xpa` for 3.10, runtimes `armv7` and `aarch64`); `open.sh` chooses by `uname -m`; Gen2 uses `/data/Settings/MPC/MPC.settings` and prefers `/nvme/Synths`. He has Gen1 hardware only. Nothing from it was run on a device yet.
- `tools/desktop/easystick.go`: downloads the pinned release, checks the hash, unpacks onto an empty drive (path-traversal refused, nothing written if any name is unsafe). Go tests green (docker golang:1.26).
- Our firmware-built stick is kept under Advanced (SSH, addin reapply). Our previous Force/Live III stick was backed up to `~/stick-backup-ours-2026-10-27` (outside the repo; contains `autorun.check`, not the salt).

### Device test, Live III (Gen2), MPC OS 3.9.1 then 3.10 (2026-10-27, device)

- **3.9.1: works.** Eurikon's `v1.2.0-beta.1` stick: stock prompt appeared on a fresh insertion, Open launched the manager, it installed Daemon 1.0.1 (aarch64) into `/nvme/Synths` and updated `MPC.settings` (backup made); MPC returned; the plugin loaded on a track. Shift + Menu (2 s) reopened the manager. Teardown logged `ERROR: Could not restore CRTC` (harmless here).
- Autorun runs **one** script at boot: with a second autorun stick already inserted at boot (our 3.10-on-3.9.1 stick), that one wins and the other stick gets no prompt; reinsert it after boot. With the 3.10 overlay active, no autorun prompt appears at all (the 3.10 binary has no autorun reader).
- **Addin clash (found, not fixed):** his temporary `99-mpc-usb-shortcut.conf` uses an `EnvironmentFile` that replaces our `Environment=LD_PRELOAD` (drop-in on `/run`). His supervisor reads `LD_PRELOAD` from the running MPC's `/proc` environment; on Gen2 the addins were applied after MPC started, so it saw none and MPC ran with only his hook until the session ended. Reading `systemctl show acvs -p Environment` would include the `/run` drop-ins.
- **3.10 on Gen2: helper loads but the manager does not open.** `Plugin Manager helper.xpa` imported to `/nvme/MPC Documents/Devices/Plugin Manager helper`; after restart the journal shows `Found, link: Plugin Manager` then `Plugin manager helper: native UI binding unavailable`; Shift + Menu does nothing. Its Lua reads `debug.getupvalue(mpc.ui.popups.ShowInfoPopup, 2)` and needs a userdata, which this MPC (3.10.0.49 run as an overlay on 3.9.1) does not give. Not conclusive for a stock 3.10 Gen2 (ours is an overlay); reported to the author.

### Live III (Gen2), 3.10 overlay: the community manager's helper opens, then MPC crash-loops on return (2026-10-27, device + offline)

- **Native UI binding on Gen2 3.10.0.49:** the helper's `pmu_ui_init` failed at its first data check: the std::function manager/invoker are at `base + 0x1926ce0` / `0x1926740`, not the `0x18f7720` / `0x190e6a0` in `v1.2.0-beta.1`. Every other fingerprint and pointer-chain value matched (firmware hash, 10 instruction words, closure, member, queue words), checked with an instrumented build on the device. With the two constants changed Shift + Menu opened the manager on a Gen2 3.10.
- Our 3.10-on-3.9.1 overlay is only inside MPC's mount namespace, so the helper's `bootstrap.sh` (a systemd unit, host namespace) sees the 3.9.1 `/usr/bin/MPC` and exits "unsupported firmware" (status 10). Test-only quirk; on a real 3.10 it passes.
- **After Return to MPC, MPC segfaulted about 1.4 s after every start (18+ restarts, Sentry uploads).** Two crashpad minidumps (`/data/sentry/.sentry-db`) show the same deterministic crash: `pc` = `mpc_remote_addin.so + 0x13ae4` (entry of its `snd_rawmidi_read`, stack at its limit), `lr` = `forcespoof.so + 0x63e4` (its `snd_rawmidi_read` calling its next function). That is runaway recursion between the two shims' `snd_rawmidi_read` wrappers, which appeared when the manager's temporary `99-mpc-usb-shortcut.conf` appended its `shortcut-hook.so` (a fifth `snd_rawmidi_read` wrapper) after commander, forcespoof, remote and skipback. Recovery: `systemctl stop mpc-usb-manager` (removes the drop-in) then restart `acvs`. Likely cause, not proven here: commander's `dlsym` breaks `dlsym(RTLD_NEXT)` chaining (see 2026-10-13); the shims on this device may predate the dlvsym fix.

### 2026-10-27: desktop installer: Advanced is now "turn on SSH", optionally combined with the plugin manager (offline only)

- `BuildSSHStick` (tools/desktop/stick.go) replaces the Go `BuildStick`: SSH (key or password, one required) + addin reapply, plus the community manager's bundle when ticked (default). The manager's files stay byte-identical; its `open.sh` moves to `autorun/manager-open.sh`; our wrapper `open.sh` detaches into `mpc-usb-advanced`, runs `mpc-extras.sh`, then `exec`s the manager. `autorun.check` covers all listed files (so it still needs the firmware salt, 3.9.1 only); `USB-SHA256.json` is regenerated.
- `mpc-extras.sh` restarts `acvs` once when `systemctl show acvs -p Environment` LD_PRELOAD differs from the running MPC's `/proc/<pid>/environ`: that is the case on a Live III after a reboot, and it stops the manager's supervisor reading no addins (see the 3.10 entry above).
- Dropped from the app's stick: the preset catalog list (`install.txt`) and the embedded `mpc-store.sh`; `tools/usb_stick/*.py` keep them. Go tests (docker golang:1.26) cover layout, check, inventory, refusals and a run of the wrapper plus extras with fake addins. Not run on a device yet.

### Live III (Gen2, 3.9.1): the combined advanced stick, first device run (2026-10-27, device)

- Stick built by the desktop code from the Live III's own `/usr/bin/MPC` (3.9.1, sha256 a36af088...) plus the pinned manager release. Stock prompt appeared, Open ran the wrapper: `mpc-extras-result.txt` shows SSH enabled with the key, all five addins reapplied, "Restarting MPC once so the addins load", then the manager opened, downloaded the catalog and closed on Return.
- **Two problems found.** (1) SSH was gone afterwards (port 22 closed) although the log said sshd was running: sshd was started from the stick's transient unit and killed when it ended. Fixed in `enable_ssh.sh` (own unit `mpc-usb-sshd`); not re-tested on the device. (2) After Return MPC crash-looped (display not lit) because the released `shortcut-hook.so` crashes MPC when commander is loaded (the dlsym/RTLD_NEXT chain, see the 3.10 entry); pulling the stick ended the session and MPC came back. Upstream PR with the hook fix: https://github.com/Eurikon/plugin-manager-usb-for-open-mpc/pull/1.
- The Live III's remote addin answers on its LAN port even with SSH down: its MCP endpoint (`POST /mcp`) can read the stick's result files when SSH is unavailable.

### 2026-10-28: Eurikon merged our PR; installer pin moved to v1.2.0-beta.2 (offline check; device retest pending)

- His PR #1 (the two Gen2 3.10 offsets, and resolving the hook's next `snd_rawmidi_read` through libc's versioned `dlsym`) was merged 2026-10-27 and shipped as `v1.2.0-beta.2` (zip sha256 `44a43647...b3a1`). He also changed the supervisor to read the service's current environment and ordered environment files before restarting MPC, which covers the addin-clash note. Compared with beta.1: same file list and an identical `autorun/open.sh`; changed only the helper `.xpa`, the checksum files and the shortcut/hook binaries. The aarch64 hook now contains `dlvsym`.
- `easyStickVersion`/`easyStickSHA256` in `tools/desktop/easystick.go` now point at it. Still to confirm on the Live III: the hook no longer crashes MPC with commander loaded, the easy and combined sticks end to end, and 3.10.

### 2026-10-28: Live III (Gen2, 3.9.1) retest with the community manager v1.2.0-beta.2 (device)

- The combined advanced stick (our wrapper + beta.2 bundle, built from the Live III's own `/usr/bin/MPC` and the sshd fixes) ran end to end: stock prompt, SSH step, five addins reapplied, one MPC restart, manager opened, catalog install of a plugin (CW-78 1.1.2) worked, Return to MPC.
- **Confirmed fixed:** no crash after Return with commander loaded (beta.2 hook, `dlvsym`); the manager's session kept the four addins in `LD_PRELOAD` in order with its hook appended last (its supervisor now reads the service's environment); `mpc-usb-sshd` (own unit) keeps SSH up after the stick's script ends.
- Found and fixed on the way: `enable_ssh.sh` aborted with status 5 under `set -e` when `systemctl stop mpc-usb-sshd` met a unit that did not exist yet (the first sshd fix); the new test in `tools/test_usb_stick.py` runs that exact block against a `systemctl` that exits 5 and fails on the old script.
- Not retested: MPC OS 3.10 on Gen2 with beta.2's helper (our 3.10 is an overlay on 3.9.1, where the helper's `bootstrap.sh` also needs `MPC=` pointed at the 3.10 binary, a quirk of that setup only).

### 2026-10-28: Live III (Gen2), MPC 3.10.0.49 overlay on 3.9.1, community manager v1.2.0-beta.2 helper (device)

- Imported the beta.2 `Plugin Manager helper.xpa` into `/nvme/MPC Documents`, restarted: the helper logged no "binding unavailable" (his corrected Gen2 offsets work). With the overlay-only `MPC=` patch in the helper's `bootstrap.sh`, a fresh stick insertion opened the manager; it downloaded the catalog and closed on Return. MPC restarted into 3.10 with the four addins in `LD_PRELOAD` in order and the manager's hook last, `NRestarts=0`, no core dumps: the commander `dlsym` crash is gone on 3.10 as well.
- Non-fatal log line: `Plugin manager helper: loading popup unavailable; continuing launch` (the optional native loading dialog). Still not a stock 3.10 install: the overlay needs the `bootstrap.sh` patch above to pass its firmware check; a real 3.10 would not.


### 2026-10-28: installer pin moved to the community manager's stable v1.2.1 (offline check; device retest pending)

- Twisted Cable (Eurikon) promoted beta.2 to the stable `v1.2.0`, then shipped `v1.2.1` (2026-10-28; zip sha256 `c05199ae...2b9f`, matches his published `.sha256`). 1.2.1 fixes Gen2 plugin installs when the selected SSD has no `Synths` folder: storage follows MPC's Content Download Drive setting, SETUP > Plugin location allows manual drive/folder choice, and an unsuitable drive stops the install instead of silently picking another (his offline validation only; hardware confirmation pending). Compared with beta.2 (1.2.0; 1.2.1 likewise): `autorun/open.sh` and `autorun.json` are identical, so our wrapper's assumptions hold; only the two `manager` binaries, the helper `.xpa` and the checksum files changed. `easyStickVersion`/`easyStickSHA256` in `tools/desktop/easystick.go` now point at it.
- His note: people on 1.1.x or the 1.2 betas must re-download (1.2 is a migration, not an update); from 1.2 on, auto-update works. The helper's "loading popup unavailable" log line is expected on our 3.10-over-3.9.1 overlay (the popup only hides a background flicker); a stock 3.10 device is still unconfirmed.
- **Pin file (offline-tested):** the installer now reads the reviewed release from `tools/desktop/easystick-pin.json` on `main` at run time (5 s timeout), so adopting a tested release is a one-file PR with no installer release. A pin is accepted only if its URL is under the manager project's releases and the sha256 is 64 hex digits; anything else, or no network, falls back to the compiled-in pin. The zip hash is checked either way. Anyone who can push to `main` can therefore change what the stick runs as root, the same trust as our releases.
- **2026-10-28 rollback to v1.2.0 (user report, not reproduced by us):** a Live III owner on MPC OS 3.10 (his repo's issue #3) reimaged the stick with the latest bundle and re-imported the helper; Shift+Menu then gives a brief black screen and returns to project select, and going back to the previous release worked again (reported to us second-hand). The 1.2.1 helper `.xpa` differs from 1.2.0 only in its runtime hash files (`bootstrap.sh`, `controller.ini`, the entry `.so` files are identical); the `manager` binaries differ (`main.cpp`/`plugin_storage.cpp` added for the Content Download Drive). So the suspect is the 1.2.1 manager failing at start, not the helper. The tradeoff: 1.2.0 can fail installs on an SSD with no `Synths` folder (his issue #2). The pin file and the compiled-in fallback now point at v1.2.0 until he has looked at it.
- Still to do on the Live III: one run of the v1.2.0 / v1.2.1 stick (3.9.1 path), to confirm nothing regressed from beta.2.

## 2026-10-27: skin search path, read-only look at a Live III (3.10) and a Force (3.9.1) (device, read-only; hypothesis not yet tested)

Question: do plugins installed to some folders load on MPC OS 3.10 but show no skin because the folder is not a `SynthContentLocations` entry? Nothing was written to either device.
- **Live III (Gen2), device:** rootfs 3.9.1, running `MPC` 3.10.0.49 (bind-mounted from a kit on `/data` over `/usr/bin/MPC` and `/usr/share/Akai`, see 2026-10-24). The journal still prints `MPC 3.9.1`, so it is not a version check there. Key `pluginList-arm-64bit`. `SynthContentLocations`: `/nvme/Synths`, `/synths/Expansions`, `/synths/Synths`, `/usr/share/Akai/Content/Synths`. All 29 registered third-party plugins are under `/nvme/Synths` (listed) and have `Plugin Skins/TUI.json`.
- **Force (Gen1), device:** 3.9.1, key `pluginList-arm`. Locations: `/media/662522/Synths`, `/sdcard/Expansions`, `/sdcard/Synths`, `/synths/Synths`, `/usr/share/Akai/Content/Synths`. All 72 registered plugins are under a listed location (66 `/sdcard/Synths`, 6 `/media/662522/Synths`); 70 have a skin folder, 2 Airwindows channel plugins have none.
- Both units' `MPC.settings` kept every registration across many saves, and the Live III's across the move to 3.10 (13 entries in `bak-before-310`, 29 now). No unlisted-folder case exists on either unit, so this shows nothing yet about skins for unlisted folders.
- `<PLUGIN>` tags span several lines in `MPC.settings`; a per-line grep undercounts them. Join the lines first.

## 2026-10-27: a plugin's skin is found only through a `SynthContentLocations` entry; tested on MPC 3.10.0.49 (device: Live III, Gen2)

*(Note 2026-11-15: this holds for 3.10.0.49 and 3.9.1. On 3.10.1+ MPC also looks in the `VST2 Plugins` folder, by `<Manufacturer> - VST - <Name>`
built from the binary's strings: SDK docs/plugin-folder-format.md:7-25, docs/ui-reference.md:68-81, and our 2026-10-31 entry below. The SDK says nothing
about `SynthContentLocations` or about a stale `Synths` copy winning (2026-11-02 below).)*

Write test on a Live III running the 3.10.0.49 app from a kit over a 3.9.1 rootfs. A copy of an installed plugin was registered in `pluginList-arm-64bit` with a new name and uid, in a `Synths` folder (`/nvme/Synths-test/Synths`, exfat, rw) that is not in `SynthContentLocations`. The plugin always loaded from its `file=` path (the log shows `Attempting to load VST: <that path>`); only the skin varied.
- **A copy whose binary still reports the original name is a trap.** With the copy's own `Plugin Skins` hidden, a skin still drew: MPC found the original plugin's skin in a listed folder, apparently by the name the loaded binary reports (the log shows `Creating VST instance: lucky_dip`), not the registered name. The test only means something once the copy's binary reports its own name (same-length patch of the name string and the uid in the `.so` copy).
- **Unlisted folder, own skin present, binary renamed: loads, no skin.**
- **Same folder added to `SynthContentLocations` with MPC stopped, then start: the skin draws.**
- **Trailing slash** (`<Location>/nvme/Synths-test/Synths/</Location>`): the skin still draws, and MPC's own later save keeps the slash verbatim.
- **MPC 3.10 kept our edits:** after each start and a later save, the locations list (order and content) and the plugin entry were unchanged; the only diff against what was written was the unrelated `MidiDevices.Table` line. Not tested: a clean-quit rewrite, a location with a space in its own path, a leaf not named `Synths`.
- `MPC.settings` has CRLF line endings: a pattern ending in `/>` needs `[ \t\r]*$`, and inserted lines need `\r` or the file ends up mixed.
- Offline from this: a plugin installed under a folder that is not a content location loads but shows no skin, so an installer or manager that falls back to such a folder needs to say so or add the location. Read-only look at the two devices is in the 2026-10-27 entry above.

## 2026-10-27: MPC 3.9.1 vs 3.10.0 binaries, skin and content-location strings (offline, stock update images; hashes checked against device)

Extracted the rootfs (largest xz stream) of `MPC-3.9.1-Gen2`, `MPC-3.10.0-Gen2`, `MPC-3.10.0-Gen1` and `Force-3.9.1` update images with `debugfs -c`, diffed `strings` of the four `MPC` executables, and read one stock Gen2 `data` dump. Gen1 3.9.1 is the Force image (board `inmusic,ada2`; the 3.10.0 Gen1 image is `inmusic,acv5`), so the Gen1 comparison is Force 3.9.1 against MPC 3.10.0, not like for like. Everything below from strings is **inference**; no disassembly (no aarch64 disassembler here).
- **Device check of the binaries:** a Live III's rootfs `MPC` and its 3.10 kit `MPC` are byte-identical to the Gen2 3.9.1 and 3.10.0 image binaries. The Force's `/usr/bin/MPC` has the image's size but a different hash (patched, as expected for that unit), so use the image as the stock reference.
- **3.9.1 → 3.10.0, both generations the same:** the path literals are unchanged (`/sdcard`, `/nvme`, `/synths`, `/storage`, `/content`, `/media/az01-internal`, `/media/az01-internal-sd`, `/media/acvs-content`, `/media/acvs-synths`, `/usr/share/Akai/Content/Synths`, `/data/Settings`), and `Plugin Skins` and `SynthContentLocations` sit in the same string-table neighbourhood. Nothing skin- or location-related is new. New in 3.10.0: `*.scriptpkg`, `/usr/bin/az01-signed-fs`, `autorun.json` and the "Script detected on ... Do you want to run it?" prompt (autorun only; no plugin or skin folder is named near it), `/usr/bin/umount`, `nvme.mount`/`synths.mount` (next to USB-mux and xhci strings, so apparently unit names for USB mode, not scanning). Gone: the `.check` literal. `autorun` and `.json` are still present in 3.10 (the 2026-10-23 entry said they were gone).
- **Gen1 vs Gen2 (same version):** same path literals (the `/nvme` string is in the Gen1 binary too). The plugin key suffix `64bit` is a literal only in the Gen2 binaries; `pluginList` and `-arm` are separate literals, so the key is built at run time.
- **What MPC does not contain:** `plugin-meta.xml` is not referenced by `MPC` or any other `/usr/bin` or `/usr/sbin` binary (only `MPC` mentions `Plugin Skins`), and there are no `noexec`, `/proc/mounts`, `getmntent`, `exfat` strings, so nothing says a location is filtered by mount type before it is scanned. `removable`, `statfs` and `edisks` are present once to three times; what they gate is unknown.
- **Fresh-install default list, device/dump evidence only:** a stock Gen2 `data` dump (2026-10-09, before any plugin) lists `/synths/Expansions`, `/synths/Synths`, `/usr/share/Akai/Content/Synths` and removable drives, **without `/nvme/Synths`**; `/synths` is read-only there. A Live III used with our tools lists `/nvme/Synths` (in every backup since 2026-10-23); MPC did not add `/nvme/Synths-test/Synths` on three restarts, and nothing in this repo writes `SynthContentLocations`, so who added `/nvme/Synths` is unknown. The Gen1 evidence is one Force (oldest backup 2026-10-21): `/sdcard/Synths` and `/sdcard/Expansions` are listed. No stock MPC One/Live/X settings file was available, so whether a fresh Gen1 unit lists `/sdcard/Synths` is **not verified**.
- Strings are not code: where MPC builds the default list, and what it does on a first run, would need a disassembly of the function that references `SynthContentLocations`.

## A one-shot trigger is a tap, not a drag (2026-10-26, MPC Live II, MPC OS 3.x)

DjFx2's `PANIC` trigger was scored **38.5 % p99 / 66.4 % max** of a 2902 µs block in the Q-Link sweep, which
made a plugin with cheap continuous controls look like a FAIL. Cause: the sweep turned the trigger like a knob,
so `set_param("panic")` ran on every swept frame, and each call walks the panic state machine and memsets the
module buffers over three blocks with the output muted. 63 % of 2902 µs is 1828 µs, about what 9 MB of memset
costs on this ARM. A diagnostic build with the panic branch compiled out measured a sweep of 7.8 % p99 / 9.2 %
max (PASS) on the same device — that run isolated the trigger, it is not a release measurement.

The plugin was fine; the measurement was wrong. A tap is one discrete event, a drag is a stream, and a sweep
that changes 4 random parameters per block cannot tell them apart. Every port with a trigger parameter was
being scored as if a hand could hold the trigger down.

Fix, on both sides of the wrapper/bench boundary:
- `wrapper/vst2_wrap.c`: vendor opcode `0x7F01` (`EFF_MPC_IS_MOMENTARY`) answers 1 for a `momentary`
  parameter. MPC never sends it; a plugin built before it answers 0 from the default branch, and the bench
  then sweeps every parameter as before.
- `tools/bench.c`: probes that opcode, sweeps only continuous controls, and fires each trigger once per eight
  blocks in a new **trigger fire** stage. The stage is printed and written to `-j` as `triggers` /
  `trigger_max_pct`; it does not decide the verdict like a continuous stage, but a tap that reaches
  `TRIGGER_WARN_PCT` (90 % of a block) turns a PASS into a WARN, because such a tap glitches the next block.
- `docs/BENCH.md` documents the stage, the threshold and the reasoning.

DjFx2 with the fix (bench on the device, MPC Live II, MPC OS 3.x): sweep 7.7 % p99 / 9.2 % max (**PASS**),
trigger fire 38.5 % p99 / 66.4 % max. The trigger cost is real and stays visible; it just is not the verdict
for a plugin whose continuous controls are cheap.

General rule, same shape as the jv880 stepper lesson above: **if a parameter's `set_param` does bulk work it
must be a one-shot trigger, and a trigger must be measured as a tap, not as a drag.**

Offline check of the trigger stage (2026-10-28, x86 host, no device): `poc/steptest` built as a `.so` with the new wrapper
reports `triggers: 2` and a "trigger fire" stage; the same plugin built with the previous wrapper reports none and is swept
as before. A synthetic effect whose trigger burns 2 ms of CPU FAILs under the old bench (sweep p99 69 %) and PASSes with the
new one (trigger max 70 %); at 2.8 ms (over `TRIGGER_WARN_PCT`) it WARNs. `bench.c` is clean under ASan/UBSan. Not run on a device.

## OpenMPC Plugin Manager G2: what the Live III showed (2026-10-28, device, MPC OS 3.10.0.49 unless marked offline)
- **One tap arrives as two `set` events** for a trigger param, with no release between: seen on a THEME toggle (trace: `set theme_btn=1` twice, the
  pill flipped and flipped back), the page arrows and INSTALL/UPDATE. The manager ignores the same button twice within 250 ms (THEME 700 ms). A
  quick deliberate double tap is lost by design.
- **A tap on a readout may not reach a button drawn under it.** The Kind/Sort pills already put an invisible button over the text; the THEME pill
  now draws its button after its readout. Fixed in layout order; the whole-pill tap was reported, not separately retested on the device.
- **The MPC OS version cannot be read reliably.** `/etc/os-release` is the Yocto base (`VERSION="5.0.17 (scarthgap)"`), and `MPC.settings` keeps a stale
  `StartupWizard.LastVersionShownFor` (3.9.1.2 on a device that runs 3.10). The manager reads the device's glibc at run time and infers MPC OS 2.x
  (below 2.39) or 3.x from it.
- **Catalog zips are per architecture**: `versions[].assets.armv7` / `.aarch64`; the top-level `url` is the armv7 zip. acid-303, commander and tr-mpc have an
  aarch64 asset; remote and skipback have none (offline: from the live `catalog.json`). A manager that took `url` made three updates fail on the Live III
  ("this build is for Gen1 ...", read from the apply log).
- **Offline only (x86 container, fake devices):** the rollback of a failed install (folder and `MPC.settings` restored), zip inspection before unpacking, and the glibc/OS
  and architecture refusals. See `tools/plugin_manager_g2/DESIGN.md`.
- **Offline only, added the same day (x86 container, fake devices):** `plugin-history.json` beside the state file, backup pruning (keep the newest 10
  `MPC.settings.bak-*` after a successful apply), local zips (`<drive>/local-plugins/<name>.zip` become cards), and REGISTER for a folder that has a
  `plugin-meta.xml` but no list entry (the installer's `plugin_list.awk`, `MPC.settings` snapshotted first). A test orphan was made on the Live III
  (2026-10-28) to try registration; not yet run there. A big plugin's rollback copy goes beside it on its own drive, not in RAM.
- **MPC's skin image cache can fill a Live III's RAM and make parts of a screen draw black (device, 2026-10-28, MPC OS 3.10.0.49).** `/var/volatile` (a 3.9 GB
  tmpfs; `/var/cache`, `/var/spool` and `/srv` are overlays over it) held `/var/volatile/tmp/filmstrips`: 3497 `temp_*.img` files, 4.15 GB, 100% used, free RAM
  1.4 GB of 8. Each skin load of the manager wrote 100 to 400 files (250 to 830 MB) while its skin had a thumbnail button per catalog id per row
  (159 ids x 5 rows); with the volume full, the THEME text, the ONLINE pill, the disk bar, the UPDATES count and the status line drew as black rectangles
  (identical on three builds, so not the skin layout). MPC had none of the files open; deleting them (with the owner's OK) took the volume to 0% and
  the skin drew normally after reopening the plugin. A load of the same skin with thumbnails only for the 39 ids that have an aarch64 zip added 14 MB
  (96 files). Only a reboot is known to empty it otherwise (not tried). The manager now warns at 85% used. Same mechanism as the 2026-10-04 note above.


### 2026-10-28: MPC One (Gen2) layout; the installer's Gen2 internal drive is no longer only `/nvme/Synths` (offline + a user report)

- A user's MPC One (aarch64, OS 3.9.1) sent `mount | grep ...` and `df -h`: no `/nvme`; `/synths` = eMMC ext4 (91% used), `/storage` = a 31 GB loopback with 17 GB free, `/data` 100% (it holds the loopback image), SD at `/media/MPC`. This is the layout behind their earlier "unknown internal drive path" report and behind Eurikon's v1.2.0 "Plugin content folder or settings missing" (it guessed `/nvme/Synths`).
- Firmware (stock Gen2 3.9.1 image, read offline): `nvme.mount` is conditioned on the device tree flag `inmusic,nvme-fitted`, `storage.mount` on `inmusic,acvs-loopback-content`, `content.mount` on `inmusic,emmc-content`, `sdcard.mount` on `inmusic,internal-sd-fitted`; hostname files map `acva3` to the One, `acvc` to the XL, `acvg` to the Live III, `acvr2` to the Key 37. MPC also reads `inmusic,panel-rotation` for its screen orientation (see the XL entry).
- Change: `SynthsAlt` in `tools/desktop/device.go` is now an ordered list (`/nvme/Synths /storage/Synths`; the first found becomes the internal drive when `/sdcard/Synths` is absent), `/storage/Synths` is a root and `/storage` a drive that can be given a Synths folder; two new tests (`gen2_test.go`) cover a One with no NVMe and the first-wins order. `go test ./...` passes. `tools/mpc-store.sh` has the same fallback. Not run against a real One.

### 2026-10-28: MPC One (Gen2) follow-up from the same user: `/storage/Synths` confirmed (user report, SSH output)

- `mount`: `/synths` ext4 `ro`; `/data` ext4 `rw`; `/storage` (`/dev/loop0p1`) exfat `rw,relatime,fmask=0022,dmask=0022,iocharset=utf8,errors=remount-ro` (no `noexec`).
- `MPC.settings` plugin locations: `/media/MPC/Synths` and `/storage/Synths`, with eight plugins registered under the latter (Gm0rb Liminal Amp and Hz, athousanddetails 6W6/8W8/9W9/CW-78, johnny Tributary, sd88me Acid-303). So `/storage/Synths` exists, is exec-capable and is MPC's own scanned location on a One; PR #589 (`/storage/Synths` as the Gen2 internal drive) matches it.
- The community manager's 1.2.1 storage code is generic (it follows `Content.Manager.Directory` in `MPC.settings` to a mounted rw, exec drive and uses its `Synths` folder), so it should work on a One without a layout special case; its 1.2.0 guessed `/nvme/Synths`. Their `Content.Manager.Directory` (asked for, answered the same day) is `val="/media/MPC/"`: the SD card. So 1.2.1's automatic location on this One is `/media/MPC/Synths`, the choice MPC itself makes; `/storage/Synths` is the one the user has used so far. Whether the SD mount is exec-capable was not shown.

### 2026-10-29: installer pin moves to the community manager's own v1.2.2 (it contains our fixes); fork retired as the pin target

- Eurikon merged all five of our pull requests (#4 helper failure log, #5 the Gen2 settings crash, #6 running-MPC overlay check, #7 linear settings scan, #8 display rotation override, each with his own hardening) on 2026-10-28 and released `v1.2.2` (zip sha256 `cd02c6d5...b3e2`, matches his published `.sha256`). Compared with v1.2.1: the same 21 entries, only the two `manager` binaries, the helper `.xpa` and the checksum files differ; `autorun/open.sh` and `autorun.json` are identical, so our SSH wrapper's assumptions hold.
- Device (Live III, MPC 3.10.0.49 over 3.9.1, five addins): a build of his `main` (= v1.2.2) plus our unmerged welcome-screen change was opened with Shift+Menu with the helper UNPATCHED: his `running_mpc` check accepted the overlay (before, the helper needed a hand edit of `MPC=`), the manager opened, and it installed a plugin. His official zip itself was deployed to the stick but not opened separately; the tested binary differs from it only by the welcome-screen change.
- `tools/desktop/easystick-pin.json` and the `easyStickVersion`/`easyStickSHA256` fallback now name v1.2.2. Installers already out read the pin file from `main`, so they pick it up without a new installer release; a new release only refreshes the offline fallback and the page text.
- The earlier draft pin to our fork's v1.2.2 (PR #591) is closed: upstream now carries what the fork had.

### 2026-10-29: installer pin moves to our fork's v1.2.3 (upstream v1.2.2 + the OpenMPC Plugin Manager G2 option) until upstream carries it

- Why: upstream's welcome screen still offers poloq's Plugin Manager, which has no Gen 2 package and is about to leave the catalog. Our change (upstream pull request #10: the option installs OpenMPC Plugin Manager G2 by tag prefix, and is disabled until a plugin location is chosen) is under review there, so the installer pins a fork build meanwhile. When upstream releases with it, set the pin back to his release; the allowlist accepts both.
- Fork `sd88me/plugin-manager-usb-for-open-mpc` v1.2.3 = upstream v1.2.2 + the G2 option + `MPC_MANAGER_REPO` (so the manager's own update check follows the fork instead of moving users to a release without the option). Build: upstream's Dockerfile and `package.py` run on this machine; versus his v1.2.2 zip the same 21 entries, only the two `manager` binaries, the helper `.xpa` and the checksum files differ; zip sha256 `030e239d...aa05`. Built from a clean clone at tag `v1.2.3` so the manager reports itself as a release (git inside the old build image needs `git config --global --add safe.directory`, its environment-variable form is ignored).
- `easystick.go` now accepts pin URLs under upstream's or the fork's release page only.
- Device: the same code (his main + the G2 change) installed OpenMPC Plugin Manager G2 0.2.0 on a Live III through the option (see the 2026-10-29 entries above).

## 2026-10-28: skin variants in one plugin — a skin binds at insert, `when=` hides widgets but never tabs (device: MPC Live II, MPC OS 3.9.1.2)

From shipping three interfaces inside one plugin on two ports (MPC DJ FX 2 3.1.0/3.1.1, MPC Tape Echo 1.2.0), written up for port authors in `docs/SKIN_VARIANTS.md`:

- **A skin binds when the instance is inserted.** MPC reads `Plugin Skins/TUI.json` and the Q-Link banks at that moment and keeps them in memory; there is no reload call and no notification, so a switch can only stage the *next* insert and the running instance keeps the old skin.
- **`when=<param>:<option>` hides widgets, never tabs.** A throwaway page with three labels (one per option) showed exactly one, following a tap — device-verified. `pageData.tabs[]` has no visibility field, and a tab whose components are all hidden still shows in the bar (the union measured 14 tabs), so variants with different *navigation* need separate skin folders, not `when=`.
- **Rewriting `TUI.json`/`Q-Links.json` under a live instance was safe in our tests, and that is all it is.** The instance kept running and the next insert picked up the new files, on the device and OS above; nothing documents it as an MPC guarantee, so keep the switch to those two small JSON files (`.tmp` + `rename()`) and never touch an image the running instance still samples.
- `ui.txt` is the truth: a project or preset carrying an older value must not rewrite another interface. And `"defines": {"MODULE_SUBDIR": "\".\""}` is required, or `create()` gets an empty `dir` and the copy silently does nothing — that cost a device round trip on Tape Echo.

## 2026-10-29: poloq's Plugin Manager removed from the catalog (offline change)

poloq agreed to remove `plugin-manager` (poloq-instruments/mpc-vst-manager) because it will not be worked on any more; the OpenMPC Plugin Manager G2 (`plugin-manager-g2`, a fork of it, Gen1 and Gen2) replaces it. Removed `catalog/plugins/plugin-manager.json` and its `catalog/added.json` line; the USB stick's default install id (`tools/usb_stick/make_stick.py`, `run.sh`) is now `plugin-manager-g2`. Older entries above that name `plugin-manager` describe what was true when they were run. Not run on a device: a stick built with the new default.

## 2026-10-29: installer v1.1.0 pre-release, Level 1 stick and SSH-stick findings (device-verified where stated)

- **Level 1 stick** (`tools/usb_g2`, installer's "Basic user" section): our own autorun script installs the bundled OpenMPC Plugin Manager G2. Confirm one prompt on MPC OS 3.9.1 or earlier and it installs. Worked on a Force (armv7) and a Live III (aarch64), device-verified. The installer asks the MPC OS first, because 3.10 has no USB prompt.
- **SSH stick, Live III (device-verified):** the password option fails by design on a Gen2: its root is verity read-only, so the script refuses ("use a key"). A key works, on tmpfs, until the next reboot. The installer now blocks a password stick when the firmware looks Gen2 and says "Gen2 needs a key". The addin re-apply step also failed for a Commander install whose `addin-lib.sh` predates `resolve_dropin_root` (a stale installed addin, not a stick bug).
- **SSH stick, Force (device-verified):** busybox has no `chpasswd`, so the password step died with status 127 and SSH stayed off. `enable_ssh.sh` now falls back to a crypt hash written to the shadow file (openssl, mkpasswd or cryptpw), then `passwd`, and reports success only if root's entry changed (offline-tested with stand-in tools; which of those the Force has is not yet confirmed).
- **Bundled manager on the SSH stick** opened on every insertion; it now opens the first time and again only when `open-plugin-manager.txt` is on the stick.
- **Windows:** the installer's folder dialog could not leave `C:\`; it now lists mounted drives.

## 2026-10-29: plugin manager stick confirmed on a Live III running stock MPC OS 3.10 (device)

On a Live III running stock 3.10 (not the 3.10-over-3.9.1 overlay), the plugin manager stick (the installer's "Plugin manager stick" section, with the helper imported) opened the manager when the stick was inserted and also with Shift + Menu. Why it opens on insertion is not understood (the helper may watch for the stick); to ask the manager's author. The installer's Gen2 callout said 3.10 was unconfirmed on stock and now says it is confirmed on a Live III.

Its `manager-result.txt` (Live III, stock 3.10, 2026-10-29, device): `Display: mode 800x1280, portrait=1, flipped=0, devicetree panel-rotation=[]` (a Live III has no rotation setting, as expected); "Failed to create /root/.cache for shader cache (Read-only file system)" (harmless); `Could not restore CRTC` at start and end (seen on a normal run, harmless as far as seen); the catalog (`catalog.tsv` 140 KB, `catalog.json` 2.1 MB) fetched with busybox `wget`, which says "TLS certificate validation not implemented" (the manager's own size and sha256 checks on packages are what protect an install); "Manager closed; RAM catalog and downloads discarded". The welcome screen's OpenMPC Plugin Manager G2 button said "Installed", because G2 (0.2.1) was already on the device and the manager shows "Installed" for any plugin it finds, even one it did not install (so it did not offer 0.2.2).

Reading Eurikon's helper `bootstrap.sh` (v1.2.2, offline, 2026-10-29): on 3.10 it checks the stick's `autorun/runtime` files against a checksum list built into the helper and copies a fixed file list to RAM, then runs its own `setup.sh`. It never runs the stick's `autorun/open.sh`, so our SSH and addin wrapper cannot run on 3.10. Asking him for an optional hook (for example an unchecked `extras/run.sh`) would be the way.

## 2026-10-29: why the manager opened on insertion on stock 3.10 (device + his README)

The stock 3.10 Live III opened the manager when the stick was inserted, and the user thought the helper import was no longer needed. It is still needed: the helper from the earlier 3.10-overlay tests was still in `/nvme/MPC Documents/Devices/Plugin Manager helper` (read over SSH 2026-10-29 after the downgrade; files dated 2026-10-28), and that folder is shared by the overlay and stock 3.10. Eurikon's README says that once the helper is installed, a fresh insertion on 3.10 offers Open or Cancel, with Shift + Menu for a stick already inserted at boot. A clean test (delete the helper, restart, insert the stick) would show the stick alone does nothing, as expected.

## 2026-10-30: the plugin manager is renamed in wording: OpenMPC Plugin Manager VST (offline, wording only)

"G2" made people think the plugin was Gen2-only; it runs on Gen1, Force and Gen2. Wording in the installer, the stick's prompt and result text, the docs and the README now says **OpenMPC Plugin Manager VST**. Older entries in this file keep the old name because they record what was verified then. Not renamed yet, because each needs a plugin release or another repo: the plugin's own name on the device and its skin (`vst.json`, `params.json`, `make_images.py`), the install folder `OpenMPC - VST - Plugin Manager G2`, the release tags and zip names (`plugin-manager-g2-v*`, `Plugin-Manager-G2-*.zip`), the catalog id and entry, the workflow names, and the welcome-screen button in the community manager fork (the upstream PR #10 merged it as "OpenMPC Plugin Manager G2").

## 2026-10-29: `"legacy": true` params, so retired controls do not become the host test's "first knob" (offline)

Asked by a submitter (issue #628) whose port keeps a retired channel selector and an eight-lane selector in the table so saved projects keep their indices: `host_test` chooses its representative controls by position (the first continuous knob, the first option list of more than two options after parameter 0, the first whole number), so a retired control that comes earlier than the live one was tested and failed. A param can now carry `"legacy": true` in params.json; `gen_vst.py` writes `PLUG_LEGACY` / `PLUG_LEGACY_COUNT` to params.h and `host_test` skips those in all of its picks (it still moves them in the parameter-0 toggle check, which is about restoring every knob). Offline only: `tools/test_port.sh poc/steptest/vst.json` passes unchanged, and with the first param flagged the knob check moved to the next one and still passed. Not run on a device.

## 2026-10-30: a Force whose system SD has little free space and whose Akai content lives on a noexec SSD (tester logs, r3 to r5 test builds)

A tester's Force (armv7, MPC OS 3.9.1) refused the basic stick three times, and the reports show why (device photos of `g2-install-result.txt`):
- MPC lists four plugin folders: `/media/SSD 512GB/Synths` (the tester says all their Akai synth content is there), `/sdcard/Expansions`, `/synths/Synths` (ext4, read-only, MPC's own content) and `/usr/share/Akai/Content/Synths` (factory). No internal writable `Synths` folder is listed.
- Internal storage: `/sdcard` and `/media/az01-internal-sd` are both ext4 `rw`. The r5 report read **17240 KB free on `/sdcard`**: the drive really had that little room, so the refusal was right. This is by design, not a fault: a Force's internal SD (`/sdcard`, `/media/az01-internal-sd`) is the system partition and is meant to hold little free space; `/media/az01-internal` (`/data`) is the user space. (An earlier theory, that busybox `df` without `-P` wrapped a long device name and made the free space read as nothing, is a real bug that is fixed (#638), but it was not the cause here.)
- The SSD, a 128 GB FAT SD card and a Sandisk drive are `rw,nosuid,nodev,noexec`: MPC cannot load a plugin file from them, so nothing there is usable even though the SSD is a listed location (Akai content is data, a plugin is code).
- So a Force whose content is on an SSD cannot take a plugin on the system SD (too little room by design) or the SSD (`noexec`); the user space `/media/az01-internal` takes it (see the r7 entry below), or the SSH installer with the auto-exec patch. Nobody should be told to free space on the system SD. The package is about 40 MB unpacked (the stick's old 330 MB comment and 600 MB RAM check were wrong; now 150 MB).
- Whether `/sdcard` and `/media/az01-internal-sd` are one drive on this tester's Force is not shown by the report (it printed no device). On our own Force they are one (same `stat` id; `docs/NOTES.md` 2026-10-04 and the desktop scan dedupe by it). The report now prints the device, free space and folder id of each mount.

## 2026-10-30: the r6 report from a Force, and the internal user data partition as a second choice (device report)

The r6 report's new detail (device, free space, folder id) on the tester's Force: `/sdcard` and `/media/az01-internal-sd` are one drive (`/dev/mmcblk1p1`, same id `45921:2`, 17240 KB free); `/synths` and `/media/acvs-synths` are `mmcblk0p7`, read-only; `/data` and `/media/az01-internal` are `mmcblk0p8`, read-write, executable, **5188484 KB free**; the SD card, SSD and Sandisk are USB drives (`sdb1`, `sdc1`, `sda1`) mounted `noexec`. The stick now tries the model drive first (`/sdcard`, `/nvme`, `/storage`) and, only when none of them is usable, `/media/az01-internal` (where an MPC One keeps its plugins, per the plugin manager's own code), creating `Synths` there and listing it in MPC's settings. Offline-tested only; plugins loading from `/media/az01-internal` on a Force has not been seen.

Read-only look at a Live III (2026-10-30), for a naming-free drive scan: the sysfs path of each block device (`readlink -f /sys/class/block/<dev>`) says whether it is on a USB bus, an eMMC (`mmc`) or an NVMe, which separates internal from external better than the `removable` flag (it was 0 for the NVMe and internal eMMC, 1 for one USB stick and empty for a card reader). A scan by flags alone would also match `/factory` (internal eMMC, read-write ext4) and `/var/lib`, so it needs a deny-list of system folders.

## 2026-10-30: a drive scan in the stick's report, no model names (shadow mode, device + offline)

r7 adds a scan of every real drive to `g2-install-result.txt`: a block device that is not on a USB bus (read from `/sys/class/block/<dev>`), read-write, executable, lasting, with 64 MB free, not a system folder (`/`, `/usr`, `/var`, `/etc`, `/boot`, `/factory`, `/synths`, `/media/acvs-*` ...), one line per partition. It chooses nothing yet: the model drives and the data partition still decide. Reports from many models will say whether this rule can replace them. Dry run on a real Live III: `/nvme` and `/data` qualify (the Live III lists `/nvme/Synths`), `/`, `/factory` and `/synths` are system folders, and the two USB drives are external. A One or Key keeps its internal drive (`/storage`) as an image file on `/data` through a loop device, so a loop device counts as internal when its backing file is on `/data`, `/sdcard`, `/nvme` or `/storage` (layout from the One tester's report; offline-tested, not yet seen on a One by the scan).

## 2026-10-30: the Level 1 stick on a Force whose system SD has little room: installed in the user space, loaded and worked (device, r7)

A tester's Force (armv7, MPC OS 3.9.1; the r7 test build, `g2-stick-v0.2.2-r7`): `/sdcard` (`mmcblk1p1`, also `/media/az01-internal-sd`) had 17240 KB free, `/nvme` and `/storage` do not exist, so the stick fell back to the internal data partition `/media/az01-internal` (`/data`, `mmcblk0p8`, 5188484 KB free, read-write, executable). It created `/media/az01-internal/Synths`, stopped MPC, backed up `MPC.settings` (to the stick and as `/data/Settings/MPC/MPC.settings.bak-g2loc-...`), added the folder to `SynthContentLocations`, ran the package's installer with `-n`, started MPC, and the plugin manager appeared in MPC's plugin list and worked (tester's report). So on a Force MPC loads plugins from `/media/az01-internal/Synths` once that folder is listed.

The report's drive scan agreed with that choice: `/data` would qualify; `/` and `/synths` are system folders; `/sdcard` (the system partition) has too little free space; the SD card, SSD and Sandisk drive are on a USB bus (external). Earlier refusals of the same stick (r3 to r6) were correct: the system SD has little free space by design, and the other drives are `noexec` USB drives. (A suspicion that busybox `df` without `-P` mis-read the free space was a real bug, fixed in #638, but it was not the cause here.)

## 2026-10-30: the stick tries the user space first on a Force (offline; user's decision)

When MPC lists no internal Synths folder, the Level 1 stick now tries the internal user data partition (`/media/az01-internal`, mounted by itself, read-write, executable, 64 MB free) first and the model's own drive (`/sdcard`, `/nvme`, `/storage`) only if the user space cannot take the plugin. On a Force the internal SD is the system partition and is meant to hold little free space, so the user space is the right default. Folders MPC already lists still win, so a Force or Live III that lists its folder behaves as before. The r7 test build used the opposite order and installed into `/media/az01-internal` on a tester's Force only because `/sdcard` had too little room. Offline-tested (35 tests, swapping the order fails one); needs a new bundle to reach people.

The report's drive scan agreed with that choice: `/data` would qualify; `/` and `/synths` are system folders; `/sdcard` has too little free space; the SD card, SSD and Sandisk drive are on a USB bus (external). Earlier refusals of the same stick (r3 to r6) were correct: the internal SD was nearly full, the other drives are `noexec` USB drives, and the free-space reading (a `df -k` wrapping suspicion) was real, not a misread.

## 2026-10-30: the plugin manager lists local zips with no network (0.2.3, offline test only)

`do_refresh` in `tools/plugin_manager_g2/src/manager.c` used to give up when the catalog could not be fetched or read ("Can't reach the plugin catalog"), before it looked at `local-plugins`, so a zip could be installed only with the MPC online. It now carries on with an empty catalog: the zips in `local-plugins`, the installed plugins and unregistered folders are listed, the network pill shows offline, and a warning status says so ("...showing the zips in local-plugins (N) and what is installed"). A half-read catalog is discarded, not shown. Installing a local zip never needed the network (a `file://` package, its own SHA-256, the usual checks and rollback). Test: `tests/run.sh` builds the manager with `CATALOG_URL=file:///nonexistent/catalog.json`, checks the status text and installs `Mine-1.0.0.zip` through APPLY; with the offline path removed it shows no cards, so it fails. Not yet seen on a device or in the skin; the README's "Install a plugin by hand" section is updated.

## 2026-10-30: plugin manager 0.2.3 on a Live III: local zips listed and queued offline (device)

Plugin manager 0.2.3 (the draft release build from `main` d408cbf, aarch64 zip, sha256 `3b8ca027...`) installed with its own `install.sh -y -t /nvme/Synths` over 0.2.1 on the Live III (MPC OS 3.9.1; MPC restarted normally, one plugin-list entry). With a zip in `/nvme/local-plugins/` the card ("local zip") appeared and queued while online. With the catalog host blocked (a temporary blackhole route for `185.199.108.0/22`, removed afterwards; `iptables` has no kernel module on the Live III, and MPC runs in its own mount namespace, so a hosts-file change would not reach it, but it shares the network namespace) and REFRESH pressed, the manager showed the offline warning, the offline pill and the local-zip card, and the full-screen "can't reach" panel did not replace the list (user's report from the screen). The online catalog loaded again after the block was removed. Not tried: APPLY of a local zip offline on the device (the offline install path is covered by the stand-in test).

## 2026-10-30: one tap on a drawn button arrives as two presses 30-140 ms apart; momentary params now ignore the second (Live III trace, offline tests)

A user saw a letter typed twice on the plugin manager's drawn keyboard and the same on their other Gen2 plugins ("Program >", "Bank >", "Page >" stepping two). With the manager's trace on (`touch /tmp/openmpc-pm/trace`) and a polling recorder on the Live III (MPC OS 3.9.1), every tap on a drawn key, the search button, BACK, CLEAR, HIDE and the next-page arrow reached the plugin as **two `set <key>=1` events with no `=0` between**, 30, 50, 90, 90, 100, 100, 110 and 140 ms apart (10 ms resolution): the finger going down and lifting, not one event sent twice. (`/proc/uptime` ticks at 10 ms here; busybox `tail -f` polls once a second, so a recorder built on it shows nothing.) The manager already ignored a repeat of its buttons within 250 ms (THEME flicker, 2026-10-28) but left the keyboard keys out of that guard.

Fixes (offline-tested; not yet on a device): the manager's keys get the same 250 ms guard per key (`tests/run.sh` sends every tap twice and checks the letters; a different key typed right away is not held back); and the shared wrapper, `wrapper/vst2_wrap.c` with `gen_vst.py`'s new `param_t.debounce_ms`, ignores a second press of a **momentary** param within `debounce_ms` of the last one acted on (default 250, `"debounce_ms": 0` opts out; releases pass). `poc/steptest` has `push` and `push_raw` params and `tools/host_test.c` checks both (removing the guard fails three checks); the step-button checks there set `debounce_ms: 0` because they press one button several times in a row on purpose. A fast second tap on the **same** button within 250 ms is now merged: if a port needs faster repeats on a trigger, give it `"debounce_ms": 0`. The fix reaches a plugin only when it is rebuilt with this wrapper and re-released.

## 2026-10-30: 16-pad drum layout patch on Gen2 (aarch64), MPC OS 3.9.1 and 3.10.0 (offline + Live III device)
`tools/mpc_patch/gen2/make_patch_gen2.py` builds the aarch64 version of the drum-pad patch from a user's stock `MPC`; `mpc-drum-pad-patch.sh` (version 7) picks the Force path or the Gen2 path by `uname -m`.
- **Where, in both Gen2 builds (found with a string and table cross-reference; the code is laid out like the armv7 build):** the one-caller helper that tests for `DrumSynth:Multi` (3.10.0 `0x2c0cf80`, 3.9.1 `0x28b00a0`, called once; `strb w0,[x20,#0x40]` stores the result), six `mov w1,#8` / `mov w2,#0x80` / `csel ... eq` pad-count sites (8 becomes 16), and the pad-colour loop that walks the 8-entry table (3.10.0 `0x2c0d170`, 3.9.1 `0x28b0290`). Same three edits as the armv7 patch.
- **Room:** 3.10.0 has 3.6 KB of zero tail in the code segment's last page. 3.9.1 has only 120 bytes after `.fini`, so the name table sits in a 2 KB zero run in `.rodata` (`0x4c92f3c`); no `adrp` in the code reaches that page (inference, not proof that nothing reads it).
- **Offline:** the matcher and colour loop run under Unicorn (aarch64) for both builds (8 names match, `DrumSynth:Multi`, near misses and the empty string fall through, 16 colour calls); `test_script_gen2.sh` (41 checks) runs the script in BusyBox 1.36 against the real stock binaries, rebuilding the same patched checksums (3.10.0 `b6a49a4f20055cf0aa937e55acd9856f`, 3.9.1 `0c819376e5a72803ec97c5c8b582f36e`).
- **Device (Live III, rootfs 3.9.1 with the 3.10.0 kit, 2026-10-30):** a patched 3.10.0 copy bound over the kit's MPC by an edited `95-mpc310.conf`, then `systemctl restart acvs`: MPC ran it (`/proc/<pid>/exe` had the patched checksum), `NRestarts=0`, no core dump, and the user confirmed the drum plugins show 16 lit pads. **Not on a device: the 3.9.1 patch.**
- **Gen2 cannot be patched in place:** `/` is dm-verity, read-only, so the script copies the MPC the system would run to `/data/mpc-drumpad/MPC` and adds a `/run` drop-in. systemd keeps the **first** `BindReadOnlyPaths=` for a path (test unit on the Live III: drop-ins `95` then `96` gave the 95 file; `94` then `95` gave the 94 file), so the drop-in is `94-mpc-drumpad.conf`, ahead of the 3.10 kit's `95-mpc310.conf`. `/run` is cleared by a reboot, so the script has `reapply` for a boot stick to call; nothing on the device re-applies it by itself (the addins' own `/run` drop-in is likewise recreated by the stick each boot). The script keeps a copy of itself in `/data/mpc-drumpad`, and `tools/mpc310_on_391/stick/run.sh` calls its `reapply` after writing the 3.10 drop-in and restarts MPC if the running one is not the patched copy (offline test `tests/run_test.sh`; not run from a real stick yet). On the Live III the script's own `install --confirmed` was run (2026-10-30, device): it found the kit as its source, prepared the copy, MPC restarted onto it, `status` said PATCHED, `NRestarts=0`; with the drop-in removed (a reboot's effect) `status` said not active and `reapply` brought the drop-in back. `uninstall` was not run on the device.
- **Not covered:** Gen1 MPC (Live/One/X/Key) 3.9.1 and 3.10.0 builds have their own binaries (not looked at); `catalog/patches.json` still lists the armv7 build only (its script URL is pinned to an older commit, so it is re-pinned after this merges); the desktop app now accepts a comma-separated `supports.arch`.

## 2026-10-31: 16-pad drum layout patch on Gen1 MPC OS 3.10.0 (armv7), offline only; Gen2 uninstall and reinstall on the Live III (device)

- **Device (Live III, 3.10.0 kit):** `uninstall` removed the `94-` drop-in and MPC came back on the stock 3.10.0 (md5 `15a664f6...`); `install --confirmed` then ran the patched copy again (md5 `b6a49a4f...`, `acvs` active). Still not run on a device: the Gen2 3.9.1 patch and a real stick boot calling `reapply`.
- **Gen1 3.10.0 (`MPC-3.10.0-Gen1-update.img`, rootfs `MPC` md5 `b6cc8e7a398bdf6c3fd8f7176eecd3ee`, armv7):** all three Force-patch sites are in it, found by their instruction shapes (Force offsets in brackets): the `DrumSynth:Multi` helper at `0x28584e0` (`0x2494954`), the colour loop at `0x2858740` (`0x2494bb4`), and six `movne r1,#8` after `bl 0x2858478; cmp r0,#0; moveq r1,#0x80` at `0x1193600, 0x1194100, 0x11942c0, 0x11954bc, 0x1195550, 0x11958a8`. The cave is the zero tail of the R+X segment's last page (`0x6c7c730`-`0x6c7d000`; the patch uses 241 bytes). Tests: Unicorn (8 names match, others fall through, 16 pad colours) and the script in BusyBox on the real stock binary. **Not run on a Gen1 device.**
- **Gen1 3.9.1 is not covered:** the `MPC` in `MPC-3.9.1-Gen1-update.img` is UPX-packed (static, no section headers, md5 `250368c6a337970028b2a5ce96308d15`), so a byte patch has no fixed code to hit; it would need unpacking and repacking, which this repo does not ship.

## 2026-10-31: Plugin Manager G2: zip checks never ran on devices (BusyBox unzip has no -Z); a successful apply could show "N failed" (offline + Live III device)

- **Zip checks (offline, fixed):** before installing, the manager refuses a package with unsafe names (absolute, `..`, backslash) or more
  than 600 MB unpacked. Both checks used `unzip -Z1` / `unzip -Zt`. BusyBox's `unzip` (the one on the MPC) has no `-Z`: it printed its usage
  to the log (`unzip: invalid option -- 'Z'`, seen on a Live III) and the pipeline read nothing, so **every zip passed both checks unread**
  (0.2.x). The catalog's sha256 check still applied to downloads. Now they read `unzip -l` (the same columns in BusyBox and Info-ZIP), count
  BusyBox's `removing leading '/'` / `'../'` warning as an unsafe name (it strips those from what it lists), and refuse a zip that cannot be
  listed. Checked under both unzips with a good zip and with `../`, absolute, mid-path `..`, backslash and >600 MB zips.
- **"Last apply: 1 done, 2 failed" + garbage after a successful uninstall (Live III, device):** the result file held one `ok` line. MPC
  creates the plugin more than once and each instance refreshes; two instances parsing the file with `strtok` at the same moment corrupt
  each other. `show_result` now claims the file by renaming it (one instance reports it) and result/history parsing use `strtok_r`.

## 2026-10-31: MPC OS 3.10.1 official VST2 support: the VST2 Plugins folder (Live III device; firmware strings offline)

- **The folder (device, Live III, 3.10.1.6):** with Preferences, Enhancements, **VST2 Support** on, MPC lists plugin folders in
  `<drive root>/VST2 Plugins/<Manufacturer> - VST - <Name>/` that hold a `plugin.json` (`name`, `manufacturer`, `uid`, `kind`,
  `numInputs`, `numOutputs`, `file32` / `file64` relative to the folder, ...). Our portable plugin folder works unchanged with the `.so`
  at its root: Acid-303 and Machinemodule were found by the Developer-mode VST2 manager's rescan, listed under **External VST Plugins**
  after an MPC restart (a rescan alone does not update the browser), and played. Machinemodule found its own firmware files through
  `mpc_plugin_dir()` (`MODULE_SUBDIR`) from the new location; JV-880 loaded its ROMs from it (journal `JV880 v2: Loading from
  /nvme/VST2 Plugins/...`), Airwindows skins drew their shared `../../AW Skin/` images from a sibling folder in `VST2 Plugins`.
- **Legacy registrations (device):** plugins registered in `MPC.settings` (`pluginList-arm-64bit`) are **not offered in the plugin
  browser on 3.10.1, with VST2 Support on or off**; the list stays intact and the scan does not write to it. Saved projects still load
  them by the stored path, and when that path is gone they **fall back to the `VST2 Plugins` copy** (same uid/name/vendor) and play.
  So copying installed folders into `VST2 Plugins` is safe for projects (`tools/vst2_migrate.sh`: 41 plugins + `AW Skin` in 2 min).
- **Settings (device):** the switches are `Enhancements.Enabled`, `Enhancements.VST2Support`, `Enhancements.DeveloperPanel` in
  `MPC.settings`; switching VST2 Support off is saved lazily (a restart straight after the toggle kept it on; a later reboot kept it off).
- **Developer mode (device):** starts sshd; root login with an empty password; survives a reboot.
- **MIDI out (device):** plugin MIDI through our ALSA sequencer port still works (Maze Sequencer drove a synth on another track);
  VST MIDI output is still not used by the host.
- **glibc (offline, both 3.10.1 images):** 2.39 on Gen1 and Gen2.
- **noexec drives (firmware strings, offline; not yet seen on a device):** MPC remounts a noexec drive with exec for `VST2 Plugins`.
- **Gotcha (device, our error):** a hand edit that removed only the first line of a four-line `<PLUGIN>` element from
  `KNOWNPLUGINS` made MPC crash at start (SEGV, restarts until systemd gave up). Edit the plugin list as whole elements, keep CRLF.
- **Force:** no 3.10.1 image yet (board `ada2` is not in the Gen1 image's board list); the Force stays on the MPC.settings route.
  *(Superseded 2026-12-11: the Force has had MPC OS 3.10.1 since November, with the same External Plugin Support switch; see
  2026-11-11 and "2026-12-11: the Force runs MPC OS 3.10.1" below.)*

## 2026-11-02: MPC OS 3.10.1 draws the skin of an old Synths copy over the VST2 Plugins one (Live III, 3.10.1.6, device)

- With a plugin in both `/nvme/VST2 Plugins/<folder>/` (the copy MPC runs: MPC.settings and plugin.json point there) and an older
  copy of the same folder in `/nvme/Synths/<folder>/`, MPC drew the **old copy's `Plugin Skins`**: the Plugin Manager 1.0.0 showed
  its 0.2.4 copy's thumbnails, every card with another plugin's picture. Renaming the old copy's `Plugin Skins` and restarting MPC
  fixed it at once; the new skin was then drawn from `VST2 Plugins`.
- So a plugin moved to VST2 Plugins and then updated would show its old skin. `tools/vst2_migrate.sh` now renames the old copy's
  `Plugin Skins` to `Plugin Skins.vst2-moved` (nothing deleted) after a move, for plugins moved before, and after every install's
  `--json` run. On the test unit that was 41 plugins. Saved projects that name the old path still load (and draw the new skin).
- 2026-11-15 (offline only, scratch trees): `vst2_migrate.sh` wrote `file64`/`file32` as the binary's bare file name, so a plugin
  that keeps its `.so` in a subfolder (the Akai SDK layout, `VST/x.so`) got a `plugin.json` pointing at nothing after a Plugin Manager
  install (plugin-manager#12, reported on an MPC One G2 and a Key 37 G2), and the move from a Synths folder skipped it ("binary not
  in the folder"). It now writes the path inside the plugin folder (`relfile`); a `.so` at the top of the folder gives the same
  `plugin.json` as before.

## 2026-11-01: a plugin can serve a web page on the local network (Live III, MPC OS 3.10.1.6, device)

- MPC runs as root (`/usr/bin/MPC`, thread "MPC 3 Main") and the kernel has no iptables/nftables support: nothing filters incoming
  connections. MPC itself already listens on 7447 and 41401, Akai's DeviceControlService on 51000; all reachable from the LAN.
- The Plugin Manager's server thread (port 8790) answered from inside MPC while the manager was on a track, **with Developer mode
  off as well** (no SSH needed). Install + APPLY from a phone browser worked; the page drops while MPC restarts and returns when MPC
  reopens a project with the manager on a track.
- MPC creates the plugin more than once: only one instance can bind the port, so the others retry and take over when it closes.
- A browser page cannot fetch GitHub release zips itself (the `github.com` 302 has no `Access-Control-Allow-Origin`); the catalog
  JSON on github.io can be read (`*`). A page served by the manager doesn't need the zips: the MPC downloads them.

## 2026-10-30: desktop VST3 build of a port (offline only; no device involved)

- **What:** `tools/build_vst3.sh` builds a generic-wrapper port as a Linux VST3 (`wrapper/vst3_wrap.c`); docs/DESKTOP_VST3.md. MPC OS
  still loads only VST2 (2026-09-24 above), so this is for desktop DAWs only.
- **ABI:** the hand-written structs in `wrapper/vst3_abi.h` have the same sizes and offsets as the VST3 SDK's headers (3.8, x86_64
  Linux, checked with a scratch build against the SDK; now `_Static_assert`s). Linux IIDs are plain big-endian bytes and
  `kNoInterface` is -1 (no COM compatibility).
- **Steinberg `validator -e`** (built from the SDK outside the repo, `validator` target only): Keyscope 537 passed, 0 failed, including
  rates from 1234.5678 Hz to 1234567.8 Hz. It wants a bypass parameter that survives state (now added) and readout text it can read back.
- **Resampling:** Keyscope (passes audio unchanged) gives its input back at exactly the reported latency (128 / 179 / 355 frames at
  44.1 / 48 / 96 kHz); error -86 dB at 44.1 kHz (the engine's int16), -85 / -84 dB at 48 / 96 kHz.
- **Engines report option values as indices:** an option named "0" (a list "-1, 0, +1") must not be read as the option named "0".
  Engine values parse index first; text a person types parses option names first.
- **Not yet:** any DAW by hand (only the validator and `tools/vst3_host_test.c` have loaded it).

## 2026-10-30: the desktop VST3 editor draws the MPC skin (offline only; no device involved)

- **What:** `wrapper/vst3_editor.c` draws the port's built skin (flattened by `tools/desktop_skin.py`) in the plugin window as an
  X11 view, with live values, mouse input and a tab strip; docs/DESKTOP_VST3.md.
- **Tests:** `tools/test_vst3.sh` opens it in an X11 window that is never mapped, with a fake host run loop. It passed for
  Keyscope, Chordsmith, Groover, Tuner, DrumGizmo and Stompbox under ASan. Steinberg `validator -e` gives 537/537 for each.
- **cairo:** an image painted onto an Xlib surface keeps an uploaded copy cached on the image. That copy holds the X connection
  open after the window closes (6 device references at `removed()`, LeakSanitizer reports in libcairo). Drawing into one image
  backbuffer, freed before the connection closes, fixes it.
- **Name labels:** studio.py preview shows a component's name. On MPC a Name label shows the parameter's name, which a
  `dynamic_name` parameter takes from the engine (Stompbox's per-model knob names). The editor does the same.
- **Reaper 7.82 (Linux, Hyprland, Reaper under Xwayland), 2026-10-30, desktop only:** all six ports loaded from `~/.vst3`, and
  their editors opened and drew their skins. Reaper gives the view an `IRunLoop`, and a tiled window scaled the page. Not
  clicked in Reaper. Screenshots: docs/images/desktop-vst3/.
- **Groover's map (skin order, open):** in Groover's `TUI.json` the five full-page per-style images (`art ... when=style:`)
  come after the 25 map pictures (`picture key=mapdot`). They are opaque, so drawn in file order they hide the map dot; the
  editor and studio.py both show no dot. On a device this is not checked (Groover TESTING.md row 5). If the dot shows
  there, MPC does not stack in file order. If not, the per-style images should come before the picture in the layout.

## 2026-10-31: desktop VST3 review fixes (offline only; no device involved)

- **Big host blocks:** the output FIFOs held 9216 frames plus the latency, so a host block larger than that (16384, an offline
  render) hung an instrument in `fill_out()` and dropped part of an effect's output (Keyscope's passthrough error went from
  -86 dB to -2 dB in `vst3_host_test.c` with one 16384-frame block). `process()` now runs a host block in pieces of 4096.
- **Repeated controller values:** a CC with the same value as the last one was dropped, which lost NRPN data entry (CC 6 = 64
  for two parameters in a row). Every controller move is sent now.
- **Also fixed:** a half-failed `init_audio` left buffers behind that `process()` then used; engine-side changes were cleared
  when the host passed no `outputParameterChanges`; program 0 could not be picked on a fresh instance; FreeType was shut down
  while cairo's font cache still held faces (each face now owns its library); without an `IRunLoop`, the editor's thread and
  the host's `onSize()` drew and resized the same window unlocked; each redraw read every value from the engine twice.
- **Tests:** `test_vst3.sh` passes for Keyscope (`--passthrough`), Chordsmith, Tuner, Groover, DrumGizmo and Stompbox
  (`build/gen/vst.json`, with `alloc_dealloc_mismatch=0` for guitarix's generated chorus code) under ASan/UBSan, editor
  window included. Steinberg's `validator` was not rerun (not built on this machine).

## 2026-11-04: MPC Sample (AC50) on the device: plugins load from a project, screen drawing, input (device)

First hands-on day with an MPC Sample (MPC Sample app 1.3.0.12, az07 base 5.0.14 scarthgap, kernel 6.12.60-rt, 4x Cortex-A55,
aarch64). Corrects the 2026-11-03 entry below where they differ.
- **Settings:** `/data/Settings/Akai/MPC Sample/MPC Sample.settings` (one folder deeper than assumed). `/data/Settings/MPC Sample/`
  holds only `MPC Sample.running`, so the `/data/Settings/*/*.settings` glob misses it. No `recentProject*` keys are written.
- **Version:** the app reports "MPC Sample 1.3.0" (its own version line, not MPC OS 3.x); `/tmp/com.akai.mpcsample.version`
  holds `1.3.0.12` (`com.akaipro.mpc.version` does not exist).
- **No place to install by default:** `/` is read-only (`/synths` empty), the only drive is the SD card at `/media/MPCSD`
  (exfat, `noexec`). A bind mount of `/media/MPCSD/Synths` remounted `exec` made it loadable (lost at reboot). `/data` is exec
  but not a plugin location. The installer's noexec check (df of the folder) still warned on the bind-mounted folder.
- **Registration:** an entry under `pluginList-arm-64bit` (installer run with `MPC_INSTALL_TEST=1 MPC_SETTINGS=...`, MPC stopped)
  was kept, and MPC added `/media/MPCSD/Synths` to `SynthContentLocations` itself on the next start. `cp -a` onto exfat prints
  ownership errors (harmless).
- **The Sample's UI cannot pick a third-party plugin.** Its only effect picker (SHIFT + KNOB FX) is a fixed list of 25 built-in
  effects; the `AC50*` UI classes have no plugin browser. The VST2 host is in the binary (shared MPC code).
- **A plugin loads from the project file.** The open project is a working copy, `/data/TempProjects/Temp-Project.xpj` (gzip,
  header `ACVS / 1.3.0.12 / SerialisableProjectData / json / Linux`, saved as you go; the first line of
  `original_project_data.txt` beside it is the project's name, the second where it was saved). Adding an insert to
  `data.mixer.outputs[0].mixable.inserts.effects` (or `data.mixer.input...`) with `pluginFormatName: "VST"`,
  `fileOrIdentifier: <.so path>`, `uid: <VST2 uniqueID as int>`, `state: ""`, then restarting MPC with that file in place, loaded
  it ("Attempting to load VST", "Creating VST instance", "Initialising VST"). Done for Tuner 1.0.0, Stompbox 1.0.0 and a local
  aarch64 build of NAM 1.0.10 (`-mcpu=cortex-a55`, models with lite A2 submodels at Quality Lite, and nano). Audio thread:
  about 25% of one core with Stompbox's default chain or NAM (Clean Tone, Lite), stopped transport. NAM on the input chain with
  `AC50AudioRecordingProperties.InputEffectsEnabled=1` and Monitor on: guitar heard through it (user, by ear).
- **Commander** (addin branch with "MPC Sample" process name, settings fallback, Sample version file and working-copy project)
  showed and drove these plugins live from the desktop app.
- **Screen:** 320x240 ST7796S SPI panel (`st7796s` DRM driver), one plane, XR24, rotation 0. MPC double-buffers: its DRM
  ioctls over its first 30 s (logged by mpc-addin-sample-draw-handler 0.1.0) were `CREATE_DUMB` x3, `ADDFB` x2, `PAGE_FLIP`
  x13 and no `DIRTYFB`; it flips only when its UI changes (an idle screen made no flip in 16 s). A separate process writing
  into the buffer on screen got only slivers onto the glass. `DRM_IOCTL_MODE_DIRTYFB` is refused (EACCES) on a non-master fd;
  on MPC's own master fd (borrowed with `pidfd_getfd` for the test; code inside MPC can use it directly) it is accepted and
  the drawn box shows on the panel at once (seen by the user).
- **mpc-addin-sample-draw-handler 0.1.0 (device):** wraps `ioctl` in MPC; on each of MPC's page flips it saves MPC's new frame
  and paints the owning client's layer over it, and a client's present() copies its rectangle and calls `DIRTYFB` on MPC's
  fd. Its test pattern (`/test?on=1` on port 6740) held the screen while MPC changed page underneath (two flips), and
  `/test?on=0` brought back MPC's screen showing the page it changed to.
- **Input:** MPC reads the buttons and the dial from `/dev/snd/midiC0D0` (rawmidi). Subscribing to the control surface's
  sequencer port (client 16) from another process fails with EAGAIN while MPC holds it, so a plugin cannot listen alongside MPC.
- **Addins** load through a drop-in in `/run/systemd/system/ac50.service.d/` (tmpfs): gone at reboot.
- **Page button (draw handler 0.2.0):** it wraps `read`/`poll`/`ppoll` on MPC's `/dev/snd/midiC0D0` fd. A short press still
  reached MPC; a long hold (800 ms) cycled the screen (MPC -> test pattern -> MPC), and MPC never saw it. First tried on note 0,
  which is KNOB FX (it has its own hold action), not PAD FX: see the control map below.
- **MPC reads the surface port in ALSA's timestamped framing** (draw handler 0.3.0, logged raw): 32-byte frames, byte 1 the
  MIDI length (1-16), the timestamp at 4-15, the MIDI at offset 16. Read as a plain byte stream the timestamps looked like
  stray notes (the "note 207 ch 12" lines of 0.2.0) and made a short press of the page button fail; 0.3.0 cuts taken controls
  out of whole frames and holds back the page button's press frame until release.
- **Control map (channel 1, by finger, 2026-11-04):** PAD FX note 1 (now the page button: short tap = MPC's, long hold =
  next page), KNOB FX note 0, the three keys above the screen notes 12/13/14, the data dial CC 100 relative (1 = +1,
  127 = -1) and pressed in note 111, K1-K3 CC 16/17/18 absolute (0-127). Pads are channel 10 notes. Releases are note offs.
- **Draw handler input (0.3.0 API 2, 0.4.0 API 3):** the client with the screen can take the three keys, the dial (turn and,
  0.4, press) and K1-K3; MPC then never sees them. A client is told where the knobs are when it gets the screen (for
  pickup). 0.4.0 adds `show(name)`: one page hands the screen to another, and a long hold there comes back. NAM's page
  (models on the dial and keys, three knob banks with pickup) and the RACK addin use them; seen on the panel.
- **The project's mixer copies are what MPC loads:** inserts live in `data.mixer` (input, outputs, submixes) and in each
  track's `program.mixable`; the input/output/submix programs of type 8/9 elsewhere in the file mirror the mixer copy and
  are ignored. An insert is `{index (slot 0-3), plugin {..}, enable}`. MPC rewrites the working copy at start and on
  changes, not on stop, so an edit made with MPC stopped survives into the next start.
- **No project-load command from outside:** the Sample's web server (port 80, `/api/v1/subtree`, `object-meta`,
  `object-properties`, `object-method`) answers with an empty tree and "DataModel: Client not found" for objects, so
  adding or removing a plugin means editing the working copy and restarting `ac50.service`.
- **mpc-addin-sample-rack 0.1.0 (device):** the RACK page lists every channel's inserts from the working copy and the effect
  plugins MPC knows (`pluginList-arm-64bit`), queues add / remove / on-off, and APPLY runs a helper outside MPC's cgroup
  (`systemd-run`, as `ac50.service` is `KillMode=control-group`) that stops MPC, edits the file (keeping `.rack-backup`) and
  starts it. Used by the user: removed NAM from the input, then added Stompbox there; both came back after the restart.
- **No Wi-Fi or Bluetooth hardware (checked 2026-11-04):** the network interfaces are `lo` and `usb0` (the USB gadget link SSH
  runs over). The device tree (`inmusic,ac50`, `inmusic,az07`, `rockchip,rk3566`) has no Wi-Fi or Bluetooth node, and its two
  MMC hosts are the eMMC and the SD card, with no SDIO device. The shared az07 image still ships the Broadcom 43456 firmware,
  `brcmfmac`, `btbcm`, `wpa_supplicant` and connman. It has no USB Wi-Fi drivers either (`rtl8150`, USB Ethernet, only).
- **Hardware, read from the device (2026-11-04):** Rockchip RK3566, 4x A55 at 1.8 GHz (governor `performance`), 2 GB RAM,
  7.6 GB eMMC (`/content` 3.9 GB with the factory Demos and Kits, `/data` 1.7 GB, `/factory`), mains power only (no battery;
  `generic-adc-mains-supply` on the SAR ADC). Audio: one AK4558 stereo codec on I2S (card 2, S32 2 ch 44.1 kHz, period 128),
  jack detection for headphones and line out as input events; the factory test list also has a built-in mic and speakers,
  a sync out, MIDI loopback (a serial "External MIDI" port, card 1) and an RTC (AT8563S, keeps time). The panel and its
  buttons, pads and pots are a separate controller on a UART (card 0, "Control Surface"). USB-C is a gadget with UAC2
  audio, MIDI and NCM networking (the SSH link) at once. Also: RGA (`/dev/video0`), a hardware RNG, the RK817 PMIC's
  power key as `event0`. No NPU device node.
- **Page button = the manager (draw handler 0.5.0, user's call):** a long hold of PAD FX opens RACK and closes it again
  instead of cycling through every page; a plugin page opened from RACK (dial press) goes back to RACK on a hold. Conf
  `page_home` (default RACK; `-` = the old cycle, also used when RACK isn't open). Offline tests; deployed.
- **NAM's own page** (`wrapper/sample_draw.h`, NAM built in arm64v8/gcc:12-bookworm for glibc 2.36; a host cross g++ linked
  glibc 2.43 libmvec symbols): NAM opened a client named "NAM" on load; granted the screen, it drew model, live in/out
  meters and knob values on the panel (17 presents in about 1.5 s, none failed), and release gave MPC's screen back.
- **vst.json `"sample_page"` (offline only so far):** the wrapper's own page for a port (`wrapper/sample_page.h`), configured
  per port: Tuner (needle drawn by the engine), Keyscope (key, chord and readouts as lines), Stompbox (presets on the dial).
  Seen in a stand-in host with the addin preloaded and a file as the screen; not yet on the panel.

## 2026-11-03: MPC Sample (AC50) support (offline)

The MPC Sample is an aarch64 device on the same az0x platform as Gen2. Its JUCE host has VST2 support
(see 2026-11-04 above: plugins load from a project, not from the Sample's own UI). Differences from Gen1/Gen2 relevant to the installer:

- **Service:** `ac50.service` (not `acvs`). **Binary:** `MPC Sample` (note the space in the process name).
- **Settings:** wrong here; it is `/data/Settings/Akai/MPC Sample/MPC Sample.settings` (2026-11-04, device).
- **Plugin list key:** `pluginList-arm-64bit` (same as Gen2).
- **Build:** aarch64, same as Gen2. An existing Gen2 aarch64 build should load.

The installer scripts and desktop app now handle the Sample: `mpc_service()` tries `ac50` first, settings
globs include `*/*.settings`, and `pidof` checks both `MPC` and `"MPC Sample"`. Not yet tested on hardware.

## 2026-10-31: desktop VST3 for Windows (prepared)

Offline only: `VST3_TARGET=windows` in `tools/build_vst3.sh` and `tools/test_vst3.sh` cross-builds the wrapper with mingw-w64
and runs the host test under Wine 11 (passes for `poc/uiprobe`). Not tried on real Windows or in a DAW; no editor on Windows;
the Maschine engine does not compile (`dlfcn.h`). Details: docs/DESKTOP_VST3.md, "Windows".

## 2026-11-02: Gen1 internal drive on MPC OS 3.10.1 (offline, firmware only)
The Gen1 3.10.1 image (`sme0`) bind-mounts `/sdcard` on `/media/az01-internal-sd` (the user's internal drive) and `/data` on
`/media/az01-internal` (settings). So `VST2 Plugins` on a Gen1 internal drive is `/sdcard/VST2 Plugins/`; Gen2 is `/nvme/VST2 Plugins/`.
Not yet seen on a Gen1 device running 3.10.1. The image's board list has no Force (`ada2`).
*(Note 2026-12-11: the Force has its own 3.10.1 image, `Force-3.10.1-update.img`; see "2026-12-11: the Force runs MPC OS 3.10.1".)*

### 2026-11-03: Open: does Controller Mode show the internal drive on 3.10.1?
- The Live III and Force manuals say Controller Mode (Computer Mode on the Force) gives the computer the SD card, USB and added SATA drives, not the internal drive; the Install page and the installer follow that. The owner will test on a Live III; if the internal drive shows and `VST2 Plugins` written there loads, make the card optional in both places.

### 2026-11-03: a VST2 Plugins stick is picked up without a restart (device, owner's test)
- On a Live III (MPC OS 3.10.1), a USB stick with `VST2 Plugins/OpenMPC - VST - Plugin Manager G2/` (written by the Install page's
  Write to USB) showed up in the plugin browser as soon as it was plugged in, with no restart, and the Plugin Manager loaded from it.
  The Install page guide and the installer now say "plug it in, no restart needed" for a stick or card. A folder moved into the
  internal drive's `/nvme/VST2 Plugins` (one `mv`, MPC running) did NOT appear without a restart (same day): MPC watches drives being
  plugged in, not the internal folder, so the Wi-Fi way keeps its restart step. After a restart it was listed and loaded.
- Unplugging the stick removes the plugin from the plugin browser at once, again with no restart (same test). Plugging it back in shows it again straight away. Pulling the stick while a track uses the plugin stops it and its screen goes black; plugging it back in brings the track back (the guide and
  installer now warn about this). Not yet known: whether a saved project finds it again after re-plugging.

### 2026-11-03: the 3.9.1 Plugin Manager stick 1.0.0, written by the Install page (device, owner's test)
- Force on MPC OS 3.9.1: our own G2 stick (tools/usb_g2/build_stick.py, Plugin Manager 1.0.0), written from the Install page's
  Write to USB, installed and registered the Plugin Manager after one Open prompt; MPC restarted with it listed, and it loaded and worked.
  The stick's autorun.check is the same built from the Gen1, Gen2 and Force 3.9.1 update images. (The page first used the Eurikon USB
  manager stick by mistake: its Open only arms a SHIFT + MENU shortcut and installs nothing by itself.)

### 2026-11-03: MPC OS 2.x is not supported by the Plugin Manager path (decision; stick check device-tested on a Force)
- Decision (owner): the Plugin Manager, its USB stick and the installer's guided path are for MPC OS 3.x. On 2.x, plugins whose card
  says "MPC OS: 2.x and 3.x" are installed by hand (Install page, "MPC OS 2.x"). The guide and the installer now ask 3.10.1+ / 3.0 to 3.9.1 / 2.x.
- The 3.9.1 stick (`tools/usb_g2/run.sh`) refuses a 2.x MPC before changing anything: it runs glibc's own library (`/lib/libc.so.6`
  prints "... version 2.39."), and below 2.39 reads as 2.x (2.x ships 2.32), the Plugin Manager's own rule. Checked on a Force (3.9.1:
  reads 3.x; with the version forced to 2.32: refuses with the message). Not run on a real 2.x unit.

### 2026-11-03: Controller Mode and internal drives (Akai support articles; device test pending)
- Akai's support articles "MPC Live III | Internal Drives" and "Understanding the MPC's internal drive": only the **MPC Live III and
  MPC XL** mount their internal drives on a computer in Controller Mode, as **MPC Content** (39.9 GB: Demos, Expansions, Synths) and
  **MPC User** (79.2 GB: Features, MPC Documents, Splice; "Internal" on the MPC). Gen1 internal drives do not mount; the One G2 and Key G2
  are not listed. Don't format either drive.
- On our Live III, `/nvme` is `nvme0n1p2`, exFAT, 79.2 GB: the **MPC User** drive, with `VST2 Plugins` at its root. So on a Live III / XL
  the USB-cable way copies into `VST2 Plugins` on MPC User (no card); everyone else needs a card or drive in the MPC. Guide, installer and
  Install page now say so per model. Owner's test (Live III, MPC OS 3.10.1, Windows): the drives appear once Akai's USB driver is installed (none before). The steps now say so.

### 2026-11-03: Plugin Manager: drive names with spaces, and one storage listed twice (user report on 0.2.5; fixed offline in 1.0.0)
- A user's MPC One (Gen1, Hakai 3.9.1.2) with a 1 TB exFAT USB drive saw only the internal entries; the Manager said "/media is tmpfs".
  Cause: `/proc/mounts` writes a space in a mount point as `\040` (also `\011`, `\012`, `\134`), and the Manager compared the raw text, so
  `/media/<label with a space>` never matched its own path (the parent `/media`, tmpfs, did). The same raw text kept such drives out of
  the MPC OS 3.10.1 VST2 Plugins drive menu (`safe()` refuses a backslash). Now decoded in all three readers (`mount_unescape`).
- Two listed paths to one storage (a Force's `/sdcard/Synths` and `/media/az01-internal-sd/Synths`) showed as two Internal targets: now
  compared by device and inode (`same_folder`). device.txt lists the `usable:` targets.
- Tests: tests/devices/label-space, same-storage, gen2-310-label-space (the first two fail on the old code). The reporter also had a
  patch with ARMv7 tests.

## 2026-10-26: published addins that replace the same functions (offline, read from the release zips)
Read from the zips the catalog serves (catalog.json of 2026-10-27T02:32Z, sha256 checked; armv7, and aarch64 where there is one), with
`catalog_check.py` on this branch. What each addin's library defines, and whether it looks up the next definition (`chains`):
- usb-audio 1.1.0: `snd_pcm_open`, `_close`, `_hw_params`, `_writei`, `_writen`, `_readi`, `_readn`, `usbg_enable_gadget`; chains (imports
  `dlsym`; its source uses `dlsym(RTLD_NEXT)`, `src/addin.c`).
- skipback 0.6.0: `snd_pcm_open`, `_close`, `_hw_params`, `_writei`, `_writen`, `snd_rawmidi_open`, `_close`, `_read`, `_write`; chains
  (imports `dlvsym` and `dlsym`, the 2026-10-13 fix).
- force-link-audio 1.1.0: `snd_pcm_hw_params`, `_writei`, `_writen`; chains (imports `dlsym`, no `libasound` in the binary; source not read).
- commander 1.1.0 (both builds): `dlsym` and its start function. remote 1.0.3: its start function only (the `snd_rawmidi_*` and `poll` it
  defined on 2026-10-12 are gone). filebrowser 1.0.0 (both builds): its start function only. Commander and remote open `libasound.so.2`
  themselves, so the check says they don't chain, but they share no name with another addin.
So the three audio addins replace the same `snd_pcm_*` calls and all three hand them on: not a known conflict, and the catalog lists no pair
(docs/CATALOG.md). None of the three has been run together with another of them on a device as far as these notes record. The one
multi-addin device test is 2026-10-23 on a Live III: remote 1.0.1, skipback 0.6.1 and commander together. filebrowser and usb-audio
were not part of it.

## 2026-10-26: plugins that need another catalog plugin (offline, read from catalog summaries, READMEs and source)
Read every catalog entry's summary and README for "needs", "companion", "with X in the project" and the like; five need their host plugin, and
are declared in their registry entries (`depends`, docs/CATALOG_SPEC.md "Dependencies"):
- incipience-out: `incipience>=1.0.0`; percolator-out: `percolator>=2.0.0` (its summary says 2.0.0 or later).
- machinemodule-tap-gen2: `machinemodule-gen2=same` (its README asks for the same version).
- tr-mpc-tap-fx: `tr-mpc`, any version: `trkit_tap.h`, the shared tap layout, is byte for byte the same in every TR-MPC tag, so a same-version
  rule would only force needless downgrades (TR-MPC is at 1.0.2, the tap at an older number).
- daemon-listen: `daemon`.
Not a dependency: Monomodule FX processes any audio and only mentions Monomodule as a pairing. Simulated against the live catalog
(2026-10-27T02:32Z): nothing is hidden and every dependency has a build for each generation its dependent ships.
- **`mpc-store.sh` on a Key 37 (Gen1, MPC OS 3.9.1.2), 2026-10-31, device:** this branch's script and a catalog built by this branch's
  `catalog_build.py` and `catalog_site.py` from the four Gen1 dependent pairs (machinemodule-tap-gen2 is Gen2 only), served to the device. Dry runs: installing each of incipience-out,
  percolator-out, daemon-listen and tr-mpc-tap-fx alone adds its host plugin to the batch; `install percolator@1.2.0 percolator-out` is
  refused (needs >=2.0.0), nothing changed. For real: `install incipience-out` installed it and incipience 1.1.1 with one MPC stop and
  start (journal), both registered; `remove incipience` was refused while incipience-out was installed; `remove incipience
  incipience-out` removed both with one restart and left `MPC.settings` identical to its copy from before the test. Not tried on a
  device then: the desktop app's dependency handling (done below), and anything on Gen2.
- **The code-review fixes, same Key 37, 2026-10-31, device (dry runs into a scratch Synths folder: MPC not restarted, nothing installed):**
  the catalog rebuilt by this branch with the Machinemodule pair added. `install machinemodule-tap-gen2 incipience-out` skips the Gen2-only tap
  (its dependency has no Gen1 pick) and plans incipience-out plus incipience, exit 0 (before the fix the dependency check refused the whole
  batch). With percolator 1.2.0 recorded, `install percolator-out` is refused ("would update percolator to 2.1.0, a major change"), and with
  `--major` plans percolator 2.1.0 "(replaces 1.2.0)". With Incipience OUT's folder there but no recorded version, `remove incipience` is
  refused (it now counts as installed), and removing both is planned.
- **The desktop app's dependency handling, same Key 37, 2026-10-31, device:** this branch's app (driven through its HTTP API, not the page)
  with the same test catalog. Plans: Percolator OUT adds Percolator 2.1.0, Incipience OUT adds Incipience 1.1.1, Daemon Listen plus TR-MPC
  Tap FX adds both hosts, Percolator plus Percolator OUT adds nothing; Machinemodule Tap (Gen2) is refused (its dependency has no Gen1
  build) and installing it anyway without force gets 409, nothing changed. For real: installing Incipience OUT installed and registered it
  and Incipience with one MPC stop and start (journal); removing Incipience alone got 409 while OUT was installed; removing both took one
  restart and left `MPC.settings` byte-identical to its copy from before the test. Not tried on a device: anything on Gen2.

## 2026-11-05: MPC Sample: a reboot loses the `exec` bind mount, and every plugin then fails silently (device)

- **Symptom:** the Commander addin (and any dlsym-hook addin) saw 0 plugin instances although the open project held Stompbox, NAM
  and Gain PoC. MPC logged "Attempting to load VST: ..." for each and nothing after it (no "Creating VST instance"), the `.so`
  was not mapped, and no `VSTPluginMain` lookup ever reached the hook (a debug build logging every lookup stayed silent).
- **Cause:** `/media/MPCSD` is `exfat ... noexec`. After a reboot the bind mount from 2026-11-04 is gone, so MPC cannot map the
  plugin: `/usr/lib/ld-linux-aarch64.so.1 --list <plugin>.so` prints "failed to map segment from shared object". Checked on the
  device: the Sample had rebooted ~3 min before the test; `/run` (the addin installer's LD_PRELOAD drop-in) was empty too.
- **Fix that worked:** `mount --bind /media/MPCSD/Synths /media/MPCSD/Synths && mount -o remount,bind,exec /media/MPCSD/Synths`,
  then restart MPC: NAM loaded ("Creating VST instance", "Initialising VST") and Commander listed it with its skin. Both the bind
  mount and the drop-in are lost again at the next reboot.
- **Debugging tip:** when a plugin "attempts to load" but never appears, run the loader on the file (`ld-linux-aarch64.so.1 --list`)
  before suspecting a hook; it names a `noexec` mount at once.

## 2026-11-05: MPC Sample: the installer finds its settings file; the Sample page's threads (device and offline)

- **Settings lookup (device):** the install, sync, uninstall and store scripts and the desktop app looked for
  `/data/Settings/*/*.settings`, one folder short of the Sample's `/data/Settings/Akai/MPC Sample/MPC Sample.settings`, so
  they stopped with "MPC.settings not found" there. That pattern could also pick another `*.settings` file before
  `MPC.settings` on other devices (`ls` sorts all its matches). The lookup now names the Sample's file
  (`/data/Settings/*/MPC?Sample/MPC?Sample.settings`). Checked on the Sample (finds that file) and on a Gen1 Key 37 (still
  `/data/Settings/MPC/MPC.settings`); `sync.sh --dry-run` ran on both with nothing to do. A real install of a Tuner
  aarch64 zip on the Sample (`install.sh -y -t /media/MPCSD/Synths`, run from `systemd-run` because SSH there lives inside
  `ac50`) stopped and started MPC, backed up the settings and re-registered Tuner (the same entry, moved to the end of
  `pluginList-arm-64bit`).
- **`install.sh` noexec warning:** it warned that `/media/MPCSD/Synths` was `noexec` although the exec bind mount was in
  place: BusyBox `df` names `/media/MPCSD`, the drive under it. The check now takes the longest mount point the folder is
  in from `/proc/mounts`. On the device: the Sample's Synths folder reads exec, `/media/MPCSD` noexec; on the Key 37,
  `/media/acvs-content/Synths` exec and its exfat card noexec.
- **`stick_extras.sh`** restarts MPC's own service (`acvs`, `ac50` or `inmusic-mpc`) and waits for `MPC` or `MPC Sample`.
- **Sample page (offline):** the page set params and loaded presets from the draw handler's threads, alongside MPC's
  threads (the held parameter 0, the CC "absolute" flag, Q-Link counters). It now posts its changes and the wrapper applies
  them at the start of the next audio block (a preset after the held parameter 0, as effSetProgram does). The page opens at
  the first effMainsChanged, so a scan or probe instance opens none; it draws from a copy of its state taken under its lock;
  a programs dial stops at the last program; a bank key keeps its arrow. The held parameter 0 is now read and written
  atomically, and the CC flag is per thread (both were races before the page, between the host's thread and the audio
  thread). `tools/test_sample_page.sh` (TSan, a stand-in draw handler) passes for Tuner, Keyscope and Stompbox, and reports
  races and a page at creation on the previous wrapper.
- **Sample page (device, the same day):** Stompbox, Tuner and Keyscope built with this wrapper, with the draw handler 0.6.0
  (`/snap` reads the screen back) and the rack addin 0.2.0. The handler listed one page per plugin, so the lazy open holds in
  MPC. On Stompbox the dial showed the pending preset and loaded it once still; it stopped at the last of 41 programs; a bank
  key moved the page on with its arrow kept; K2 ignored the knob until it reached the value, then followed it. The test
  programs (`host_test`, and `sample_page_test` with its stand-in handler) also ran natively on the Sample (aarch64) and on a
  Gen1 Key 37 (armv7) against the built plugins: all passed.
- **Rack from a browser (device):** with mpc-addin-commander's browser UI and the rack addin's exports, adding Stompbox and
  Tuner on the input and Keyscope on the main out, then turning Tuner off and removing Keyscope, each applied in one MPC
  restart (the project's working copy edited, its previous copy kept), and MPC created exactly the plugins left on.
- **Key 37 regression (device, Gen1 armv7):** Commander, Tuner, Keyscope and Stompbox armv7 builds with this wrapper installed
  in one pass (settings entries only rewritten); Commander served its UI with no Rack button (`/rack`: unavailable).
- **Key 37, not new, and fixed (device):** at each MPC restart a second process ran the other preloaded addins' start-up
  and for a moment bound their ports (Commander 6730, Lua 6740, Hermes 6750) and made a second "MPC Commander" MIDI client;
  whichever lost the race lost its port (Lua binds once, so it could stay without one). It was FileBrowser's grandchild,
  between its fork and its exec: the fork runs in FileBrowser's constructor, before the other preloads' constructors (the last
  preload is initialised first), and the device's MIDI injector preload overrides `open()` and `close()`, which the
  grandchild called. With only raw `syscall()`s between fork and exec (mpc-addin-filebrowser), two restarts showed the
  addins' start-up only in MPC, one MIDI client, every port held by MPC. Rule for any addin that spawns: fork as late as
  possible, and between fork and exec call nothing a preload may override. Not reproduced on a desktop glibc.

## 2026-11-05: the catalog knows the MPC Sample: device-limited entries, a Verified Sample badge, dependencies (offline)

- **Why:** the Sample takes Gen2 (aarch64) zips, so the catalog treated it as Gen2: the draw handler and rack addins would have been
  offered to a Live III, where they load and do nothing, and a `tested.json` entry naming the Sample counted as a Gen1 test.
- **What changed:** registry `devices` (`["mpc-sample"]`), carried to `catalog.json` and a 24th `catalog.tsv` column; `mpc-store.sh` and the
  desktop app offer such an entry only on that device (told by its settings file); the site shows "MPC Sample only" and a "Verified Sample"
  badge and filter; a Sample test counts as `sample` in `verified_on`. Details: CATALOG.md "Device-limited entries".
- **With the dependency system (from #675):** a dependency on a device-limited entry is allowed only from an entry limited to the same
  devices (`--check-registry`, and the builder hides a version that breaks it, whether the dependency is in the registry or the zip). The
  rack depends on the draw handler (`sample-draw-handler>=0.3.0`). Plugins with a Sample page don't depend on the draw handler: the page
  is optional. The draw handler replaces `close`, `ioctl`, `poll`, `ppoll` and `read`; the build's hook-overlap check (`shares_hooks`)
  covers it like any addin once it has a release.
- **Registry entries** `sample-draw-handler` and `sample-rack` are added; they list nothing until their repos publish a release (each needs
  a release workflow calling `addin-release.yml`, which can only run once this branch is in open-mpc).
- **Checked offline:** `test_catalog.py` (all pass, with new tests for devices, the Sample badge, the bar, the store and the dependency rule),
  the desktop Go tests (a new `ForDevice` test), the site browser test (a Sample-only, Sample-verified fixture), `--check-registry` clean.
- **Test pitfall:** stand-in processes named `MPC Sample` left running from a page test make every store test that stops MPC fail with
  "MPC did not stop" (the store waits for `MPC` or `MPC Sample` to exit). Kill them before running the suite.

## 2026-11-06: MPC Sample: 16 Levels, Scale Mode, sample root notes, display refresh cost (device)

MPC Sample app 1.3.0.12, with mpc-addin-sample-scalemode 0.3.0 (`jacob-sabella/mpc-addin-sample-scalemode`, was Enable Scale
Mode) and mpc-addin-sample-draw-handler 1.0.1. Checked remotely: presses injected into MPC's control-surface stream, the screen
through the draw handler's `/snap` and a webcam, audio from the Sample's USB audio interface on a computer.

- **Buttons:** the 16 Levels button and Shift arrive as notes 40 and 49 (ch 1). Shift+16 Levels cycles the 16 Levels Type
  (on screen: Tune, Velocity, Filter; the int at `*(this+0x50)+0x34` steps 0 -> 2 -> 1); which value is which name isn't mapped.
  The button's handler (base+0x1542260) tail-calls the Type cycle (base+0x1542030) when Shift is down. 16 Levels on/off is
  bit 0 of the byte at `*(this+0x50)+0x2a3`.
- **Button lights:** MPC lights buttons with CC on ch 1 to the surface (`b0 <button> <state>`): 16 Levels 40 (2 on, 1 off),
  Play 82, Stop 81, Overdub 80 (records into the sequence), Rec 73. Rec is **audio** recording ("Tap pad to record") and
  turns 16 Levels off; it is not sequence record.
- **16 Levels slots and the note map:** with 16 Levels on, the note-mapping function (base+0x21472f0) is called from
  base+0x211a5b8 with the 16 Levels object and the slot (0-15). That object's int at `+0x104` is the source pad's index.
  Pads without a sample never reach it. The note setter's offsets are semitones from the sample's own pitch with a -24
  base; an octave offset of +2 puts slot 0 on the root.
- **Sample root note:** a sample's root note (the one MPC's root note setting edits; its setter is base+0x29458c0) is the int
  at `*(sample+0x130)+0x3e4`. From the 16 Levels object: `+0x110` -> `+0x110` -> track, `+0xb8` -> program (a drum program's
  128 instruments: begin/end at `+0x2808`/`+0x2810`), `instruments[pad]`, `+0x22e8` -> layer 1, `+0x4a8` -> sample (its name,
  a std::string, at `+0xa8`). Read 60 for an untagged WAV and the WAV's `smpl` unity note otherwise. A Moog lead tagged 62
  measured C# (MIDI 37), as its file name says: the tag, not MPC, was off.
- **A sample's audio** (read for pitch detection): `sample+0x170` is its audio object, a `SampleImpl` subclass (RTTI names):
  a `MemorySample` (a 1.2 s test tone, fully in RAM) or a `DiskSample` (a 3.6 s Moog lead, streamed from its file).
  MemorySample: `+0x18` is the sample's data object again and `*(+0x28)` the frames, interleaved 32-bit floats; the data
  object (a make_shared payload) has channels, frames, rate and bits (32) as ints at `+0x0`..`+0xc`. A DiskSample keeps only
  pinned regions in RAM, in 36 KB extents of a separate page pool, so it was read from its file instead: `sample+0x120` is a
  JUCE File, its path text (`/data/TempProjects/Temp-Project_[ProjectData]/<name>.WAV` for project samples). Which class a
  sample gets wasn't mapped beyond these two (length is a guess). YIN on the frames read 48.00 for the C3 tone and 37.10 for
  the Moog, as on the computer.
- **Pad Perform:** forcing the PadPerform "supported" bool makes the Sample boot in Pad Perform, and MPC then refuses 16 Levels
  ("16 levels is not enabled because pad perform is active"). Its settings dialogue is built from touch components; the
  Sample has no touchscreen. (Scale Mode no longer forces it, and no longer adds Scale to the Type cycle: holding 16 Levels
  toggles it.)
- **Recording:** 16 Levels hits recorded into a sequence (Overdub while playing) store the source pad's note with
  `modifierValue0` = 0.5 + semitones/240 (`Tuning (coarse)`, active), so Scale hits keep their scale notes; played back with
  Scale off they sounded at exactly the stored pitches (17 of 17). The project working copy
  (`/data/TempProjects/Temp-Project.xpj`) is written when MPC stops, not on each change.
- **Display refresh cost:** MPC double-buffers (fb 41/42) and redraws only what changed in the buffer going out, so a page
  over its screen needs a shadow per framebuffer (with one, the page stayed on the glass under MPC's waveform after release;
  fixed in draw handler 1.0.1). A refresh is a synchronous transfer to the SPI panel that MPC's own screen updates wait on:
  a page refreshing the whole screen 16 times a second made pad hits up to 80 ms late (18 ms on average, measured against
  an exact grid of injected hits in the USB audio). Sending only the rectangles that change removed it (no measurable delay).

## 2026-11-08: inMusic's published open-source release read: hardware map, USB mux, `edisksd` mount defaults (offline; no device involved)

Read the G1, G2 and Sample kernel trees and `edisksd` from <https://github.com/inmusic-software/az0x-open-source> (source only;
details and the fetch recipe in `docs/AZ0X_SOURCE.md`, the Sample brief in `docs/MPC_SAMPLE.md`).
- **Nothing contradicts a verified fact here.** Additions: product codes (Force ADA2; Live III ACVG, XL ACVC, One G2 ACVA3,
  Key 37 G2 ACVR2, Sample AC50), SoCs per group (G1 RK3288, G2 RK3588/RK3588S, Sample RK3566), PREEMPT_RT everywhere.
- **The Force/Gen2 "usb-mux" is a device-tree overlay switch** (`virtual-mux`, states `internal`/`external`, 25 ms before and,
  on the Force, 1000 ms after a switch; Force select GPIO high = internal, with an SMSC USB5537B hub set up over I2C).
- **`edisksd` mounts removable drives `nodev,noexec,nosuid,nosymfollow` unless `/etc/edisksd/main.conf` or the caller says
  otherwise**; mount point `/media/<label>` with only `/` replaced, so spaces stay. This is the likely origin of the `noexec`
  seen on drives. Not yet checked on a unit: `cat /etc/edisksd/main.conf`.
- **Sample:** `&gpu` is disabled in the AC50 device tree; the Wi-Fi and Bluetooth nodes are in the shared base file but only
  another product enables them (matches 2026-11-04: no Wi-Fi or Bluetooth hardware).
- Not answered by the source: plugin hosting, skins, SMEX, update signing, whether LoadPin and dm-verity enforce.
## 2026-11-08: Force, Live II, X: the USB-B socket is behind the internal hub, so no standalone USB gadget reaches a computer (device report + firmware images)

A Force owner (firmware 3.10 stock with SSH, Windows 10) installed usb-audio 1.1.0: the addin loaded, MPC built no standalone
gadget, the fallback built `mpcusbaudio`, the UDC read `configured`, and the PC saw nothing. His `/proc/asound/cards` listed
our gadget as the Force's **own** card 5 ("MPC USB Audio at usb-ff500000.usb-1.7"), and the UDC stayed `configured` with the
PC cable unplugged: the Force enumerates its own gadget. His `/sys/bus/usb/devices`, all under one internal hub `2-1`
(`09e8:5040` "Force Hub"): `2-1.1` the USB-A sockets (his external hub with two controllers), `2-1.4` a JMicron `152d:0578`
USB-SATA bridge (the SATA bay drive, `/dev/sda`), `2-1.5` `09e8:0040` "Akai Pro Force" (the pad/knob board: two class-01
interfaces, a plain USB MIDI device), `2-1.7` our gadget. Nothing of the processor's is wired to the USB-B socket. (The entry above, from inMusic's published kernel sources, describes
the mux driver itself, a `virtual-mux` overlay switch, and notes the Gen2 devices carry one too; this entry is what it means
in practice, seen on a unit.)

From the Force 3.10 image (`Force 3.10.0 Updater.exe` → `update.img`, `AZ01` header, xz ext4 rootfs; kernel 6.18.44-az01) and the
Gen1 3.9.1 image: the device tree (`rk3288-az01-ada2.dtb`, "Akai Professional Force") has a `usb-mux` (`compatible = "virtual-mux"`,
states `internal`/`external`, default `internal`) that re-pins the hub node (`usb5537@2d`, `smsc,usb5537b`, I2C-configured with a
config blob naming "Force Hub") and resets it: the mux moves the hub's upstream between the processor's host controller
(`ff500000`, `internal`) and the USB-B socket (`external`). The device port (`ff580000`, dwc2 OTG) is wired to hub port 7. MPC
(same strings in the Force and Gen1 binaries: `/sys/devices/platform/usb-mux/state`, "failed to switch mux to external/internal")
runs `/usr/bin/az01-usbmux-switch <state>` on entering Computer Mode; the script holds the SATA bridge in reset across the switch
(byte-identical in both images). Nothing else in the rootfs (no udev rule, no unit) touches the mux. The same `usb-mux` node is in
the Gen1 trees for the MPC Live II (`acvb`), X SE (`acv5s`), `acv5`/`acv8` and one of the two Key 61 trees (`az01-acvm`); the
MPC One (`acva`), One+ (`acva2`), Key 37 (`acvr`) and the `az05` Key 61 tree have none, and on the Key 37 the standalone gadget
goes straight to USB-B (verified since 2026-10-03). In standalone mode MPC builds **no** gadget at all on the Force (a gadget there
would only reach the Force itself); on the Key 37 it builds `f_midi`. Both kernels have `f_uac2`, `f_midi`, `f_fs`, `f_ncm`/`ecm`/`rndis`
and FUSE built in, no `cifs`/`nfs`/`usbip`, no `snd-virmidi`/`aloop`.

Independent confirmation: the catalog's `force-link-audio` addin (macdigi) found the same USB5537B hub and mux on a Force and flipped
it from standalone: the gadget enumerates on the computer, and every control except the touchscreen goes dark (the board is on the hub;
the touchscreen is I2C). It streams the main mix over the network as Ableton Link Audio instead. Not run by us: the flip.

Consequences, recorded in mpc-addin-usb-audio (branch `force-hub-mux`, host tests): the addin reads the mux at start and builds
nothing when it says `internal`, logging why and pointing at `force-link-audio` (`hub_mux_check=0` overrides); as a backstop for the
same wiring without a mux node, a gadget of ours that shows up on the device's own USB bus (`/sys/bus/usb/devices`, `1d6b:0104`,
manufacturer `mpc-addin-usb-audio`) is removed again. README, `docs/DEVICE_TEST.md` section 7 and the catalog summary say the
Force, Live II and X are out. `tested.json` is unchanged: its entries only mean "works". A USB audio mode on these models is only
possible by flipping the mux and relaying the hub's devices back through the computer (the board is pure ALSA rawmidi in MPC:
`snd_card_next`/`snd_ctl_card_info`, `snd_rawmidi_open("hw:%d,%d,%u")`, ~20 calls; the Key 37's board is the same kind, `09e8:0057`,
`/dev/snd/midiC0D0`), with the SATA drive gone meanwhile unless served back over a USB network function. Not started.

## 2026-11-09: a Caddy gateway in front of the addins' web pages, on the Key 37 and the MPC Sample (device)

mpc-addin-gateway (Caddy 2.11.9, static, run by an addin library's script beside MPC at nice 19, idle I/O class, `GOMAXPROCS=1`)
tested on a Key 37 (Gen1, 3.9.1.2) and an MPC Sample (1.3.0.12):

- **Startup:** HTTPS on 443 about 4 s after MPC starts on the Key 37, about 1 s on the Sample. `tls internal` issues certificates
  for bare IP addresses (served without SNI), and they verify against the device's own root certificate.
- **Cost:** Caddy's RSS is 46-47 MB (Key 37) and 49-51 MB (Sample). On the Key 37 it takes 0% of a core idle and while
  MPC plays, under 1% while relaying Remote's screen stream, and about 20% of one core over 200 back-to-back logged-in page
  loads; MPC's own share didn't move (20-22% while playing). The Sample: 9% under the same load. Basic auth is a bcrypt
  check (0.17 s on the Key 37 for a wrong password); a right one is cached after the first, then pages take about 20 ms.
- **Routing:** FileBrowser, Remote (`/info`, `/screen.png`, and the multipart `/stream`, which arrives unbuffered; Remote has no
  WebSocket) and Commander (its `/ws` WebSocket upgrades with 101, and its page shows "connected" in Chromium through basic
  auth over `wss`) all work through the gateway's ports, with `Host: 127.0.0.1:<port>` as through a tunnel.
- **Up or down** comes from the LISTEN rows of `/proc/net/tcp` and `tcp6`. On the Key 37, MPC's own `MPC Main Thread` holds
  6740, 6750 and 41401, and `az0x-webserver` has 80. Nothing in that table tells MPC's ports from an addin's, which is why
  the gateway lists only what manifests declare (`ADDIN_WEB_*`, `docs/ADDINS.md`).
- **The MPC Sample's process name is `MPC Sample`** (`/usr/bin/MPC Sample`), not `MPC`. An addin that only starts in a
  process named `MPC` never starts there (FileBrowser and Remote check only `MPC` today). Its `LD_PRELOAD` drop-in goes in
  `/run/systemd/system/ac50.service.d/` (`/etc` isn't persistent; the service is `ac50`, the Key 37's `acvs`).
- **Both devices' BusyBox (1.36.1) lacks `head -c` and `head -<N>`;** `head -n N` and `dd bs=1 count=N` work. A script made
  on a desktop that uses either fails on the device.

## 2026-11-10: Plugin Manager G2: a local zip of an installed plugin showed INSTALL forever (#782), offline only

`scan_installed()` in `tools/plugin_manager_g2/src/manager.c` matches an installed plugin to a card by the `id` in its `mpc-plugin.json`. A zip put in
`local-plugins/` is a card with id `local-<id>`, so it never matched: the card stayed "not installed" (INSTALL, no Remove), and the reporter had to rename
`uninstall.sh` to `install.sh` inside the zip to remove a plugin. The match now strips the `local-` prefix. Offline test (`tests/run.sh` safety section, `drive localcard`
on the fake MPC One): before the fix the local card was state=1 inst=0; after it is state=3 inst=1, Remove queues and APPLY reaches ready with the zip's `uninstall.sh`
in apply.sh. Not yet checked on a device. A local zip whose `mpc-plugin.json` has no `id` is still matched by name only (the card is named after the file).

### 2026-11-03: a plugin built with Akai's SDK works on MPC OS 3.9.1 (device, owner's test on a Force)
- Akai's SDK example SimpleSynth, built unchanged with the SDK's `tools/build.py` (zig; arm32 needs GLIBC_2.27), was copied in the SDK
  layout (`plugin.json`, `VST/simple-synth-arm32.so`, `Plugin Skins/`, `version.xml`) to `/sdcard/Synths/MPC SDK Examples - VST - Simple Synth/`
  on a Force (MPC OS 3.9.1). One `pluginList-arm` entry was added by hand from its `plugin.json` (name, manufacturer, version, category,
  `file` = the `file32` path, `uid` = the four-character code as hex, `MxSy` = `4d785379`, isInstrument, numInputs/numOutputs), MPC
  stopped and `MPC.settings` backed up first. MPC listed it, it loaded and worked. So the binary sitting in `VST/` and an SDK skin both
  work on 3.9.1's host.
- What this means: the Plugin Manager and the installer can support SDK-built plugins on 3.9.1 by copying the folder into `Synths` and
  writing the entry from `plugin.json` (file32 on Gen1/Force, file64 on Gen2), no `plugin-meta.xml` needed. Not built yet (ROADMAP).

### 2026-11-11: the switch is called "External Plugin Support" in the released MPC OS 3.10.1 (offline, read from the 3.10.1.12 firmware and Akai's plugin SDK docs)
- The MPC binary of 3.10.1.12 (Gen2 and Force images) has the label "External Plugin Support" (and "Enable Enhancements"); the string "VST2 Support" is not in it. The setting key is still `Enhancements.VST2Support` in `MPC.settings`. The "VST2 Support" wording in the entries above is what the 3.10.1.6 beta showed. User-facing text now says External Plugin Support; the Plugin Manager's on-screen hint (`manager.c`) still says VST2 Support until its next rebuild.

### 2026-11-12: MPC OS 3.10.1 on a Gen1 Key 37 (device): user access, a stacked /etc, and addins after the update
- Updated from 3.9.1.2 (MockbaMod) to 3.10.1.12 (`MPC 3.10.1.12`, AZ01 build 20261106). The stock root replaced MockbaMod; SSH
  comes from Akai's user access (`/usr/lib/az0x/user-access/enable.sh`: copies `data-skel` to `/data`, then mounts a read-only
  overlay `lowerdir=/usr/lib/az0x/user-access/etc-overlay:/etc` over `/etc`, then reloads sshd). Stock port 80 is Akai's
  "AZ0X Web Server"; nothing else listens until addins load.
- `/etc` is two overlays: the 3.x writable one (`upperdir=/data/system/etc/overlay`) and user access's read-only one on top.
  The addin drop-in in the writable layer survived the update; writing `/etc` fails. Editing the file in the upper layer works,
  but the read-only overlay shows the old content until `echo 2 > /proc/sys/vm/drop_caches`; then `systemctl daemon-reload`
  sees it. The addin installer now does this (docs/ADDINS.md, "After a reboot").
- The update removed `mpc-addins-reload.service` (root filesystem) and the drop-in's base libraries
  (`/usr/lib/libforce_cursor.so`, `/usr/lib/mpc_midi_inject.so`); the stock unit sets no `LD_PRELOAD`. With the base emptied
  and the unit restored, every addin loaded (commander, filebrowser, gateway, remote, usb-audio, tmpclean). The gateway's Caddy
  serves on 443 beside Akai's port 80, no conflict. usb-audio's gadget, the DRM screen layout (card1, DSI-1, 800x1280, MPC maps
  it rw-s) and MPC's `snd_rawmidi` imports are unchanged.
- `Enhancements.VST2Support` is `1` and our plugins are still registered in `pluginList-arm` under `/storage/Synths`
  (still mounted); they load in the bench, but none is in a `VST2 Plugins` folder, so (per 2026-10-31) the browser doesn't
  offer them. Confirmed on this Gen1 device: after installing into `/storage/VST2 Plugins/` (release `install.sh -t`, or a copy
  plus `tools/vst2_migrate.sh --json`) and one MPC restart, the browser listed Chordsmith (instruments) and Keyscope, NAM,
  Stompbox and Tuner (effects, under the vendor), and each loaded from there (`/proc/<MPC>/maps`) with its skin; Tuner drew live.

## 2026-11-08: drum-pad patch for Gen2 MPC OS 3.10.1.8 (device + offline)
- 3.10.1.8 (`38fdde70994`) `/usr/bin/MPC` md5 `4280be03...` is a different binary from 3.10.0 and from the earlier 3.10.1.6 pre-release (md5 `2f918554...`), so the 3.10.0 patch was refused ("not compatible"). Sites were re-found by pattern (string xref of `DrumSynth:Multi`, the `mov w1,#8` pad counts, the colour loop); `gen2/make_patch_gen2.py` now knows `3.10.1`; script v9.
- Offline: Unicorn emulation passes (8 names match, others fall through, 16 colour calls); BusyBox script test passes for 3.10.1.
- Device (Live III, 3.10.1.8 rootfs, no kit): `install --confirmed` made `/data/mpc-drumpad/MPC`, MPC restarted on the patched copy (`/proc/<pid>/exe` md5 = patched), and all five addin preloads (skipback, commander, forcespoof, filebrowser, remote) are mapped. 16 lit pads confirmed by the user on the Live III.

## 2026-11-15: the 16-pad patch survives a reboot on Gen2 through Addin Restore 1.2.0 (offline only)
- **Why:** on Gen2 the 16-pad patch is a patched copy of MPC in `/data/mpc-drumpad` plus `/run/.../94-mpc-drumpad.conf`; a reboot empties
  `/run`, so MPC came back stock. Only the mpc310-on-391 stick called `reapply`, and that stick is obsolete with the official 3.10.1.
- **Addin Restore 1.2.0** (`tools/mpc_patch/addin_restore/`): the library is now open source (`src/addin_restore.c`), rewritten from the
  unpublished 1.1.0 binary's behaviour (strings and aarch64 disassembly: guard `/run/addin-restore-done`, first `*.so` of each
  `/data/mpc-addins/<name>` up to 16, MPC's current `LD_PRELOAD` first then the missing ones, `daemon-reload` and `restart acvs` 8 s later
  from a double-forked child). New: when the 16-pad copy is installed and its drop-in is gone, the child runs the patch's saved
  `reapply` (it refuses a copy made from another MPC) and the one restart covers both. The `.lua` and signed `.ini` are byte-identical to
  1.1.0's, so MPC's signature check still passes. Built with Zig 0.13 (aarch64 needs GLIBC 2.17, armv7 2.4, nothing but libc).
- **Catalog:** `drum-pad-layout` gets `"also_installs": {"aarch64": ["addin-restore"]}` (new key, `patch_check.py` validates it); the
  Plugin Manager installs or updates Addin Restore before the 16-pad patch on Gen2, after its warning (plugin-manager PR).
- **Offline:** 12 library cases under ASan/UBSan, the script's status/install/update (of a stand-in and of the real 1.1.0)/uninstall in
  Docker for both CPUs, 21 manifest tests. **Not yet on a device:** a Live III reboot with both installed (expect one restart, then
  PATCHED), and a reboot with addins and the 16-pad patch together.

## 2026-11-15: Addin Restore 1.2.0 install failed on the device: `head -c` / `od -A` (device, Live III, MPC OS 3.10.1)
Found in the Plugin Manager 1.3.0 device test. The 16-pad patch's APPLY installs Addin Restore first; its script checked the new `.so`
with `head -c 4 | od -An -c`, which BusyBox 1.36.1 does not have (`head: invalid option -- 'c'`, `od: invalid option -- 'A'`), so it
died with "the .so came out empty or broken" (exit 1) and the manager's APPLY went back to idle without restarting. The payload was
fine. Fixed with `dd bs=1 skip=1 count=3` compared to `ELF` (installs on the device, 8808-byte `.so`); `test_script.sh` now fails on
`head -c` / `od -A`. The catalog still pinned the old script until its pin moved to the fixed commit.

## 2026-11-15: Plugin Manager 1.3.0 + Addin Restore 1.2.0 on a Live III (device, Gen2, MPC OS 3.10.1)
Test of the 16-pad patch with the manager's detached APPLY and `also_installs`. Start: patch applied, old Addin Restore, manager 1.1.x.
- **Passed:** manager 1.3.0 installs (`install.sh -t '/nvme/VST2 Plugins'`, ABOUT shows 1.3.0). Detached APPLY of the 16-pad patch restarted MPC
  and the page showed "applied while MPC restarted. Now: patched.", 16 lit pads on 6W6, exe md5 `f9f37837...`. After a full reboot (no stick) Addin Restore
  1.2.0 logged "16-pad drop-in written (reapply exit 0)", restarted MPC once, both drop-ins and the five addins came back, pads lit.
  `mpc-drum-pad-patch.sh uninstall` (by SSH) restarted MPC to stock md5 `b24b7955...`, Addin Restore stayed.
- **Failed, fixed (PR #921):** the `also_installs` step died with exit 1 (BusyBox has no `head -c` / `od -A`, see the entry above); APPLY returned
  to idle with no restart. Worked once Addin Restore was installed by hand.
- **Failed, fixed in the script (same PR as this entry):** after the patch is on, the manager's CHECK/UNDO read "unsupported". Inside MPC's mount
  namespace `/usr/bin/MPC` is the patched copy (checksum `f9f37837...`, no stock build), so the script found an unknown build. The on-screen UNDO was not
  tested until the fixed script is pinned in the catalog.
- **Open (plugin-manager):** pressing APPLY again while the detached restart is slow launched it three times (three `openmpcpm-apply-*` units); no
  "restarting" feedback, so it looked as if nothing was happening.

## 2026-11-15: SDK claims re-tested on a Key 37 (device, Gen1, MPC OS 3.10.1.12)
Checks of the Akai SDK (`vendor/mpc-plugin-builder-sdk` @ febd2ca) against the hub's findings; table in SDK-PORTING.md.
- **Q-Link banking (Stompbox, 16 Q-Links a page):** tapping a control moved the 4 knobs to its bank, as the SDK says. Before any
  touch the knobs drove thresh/attack/level/release, not bank 1. Not tested: whether the Q-Link bank button cycles banks.
- **Parameter-0 nudge (NAM):** on insert NAM read its first model, then its last one 170 ms later, so the insert nudge happens on
  3.10.1.12. STOP (stopped, and after PLAY) caused no model change. The STOP nudge was seen on a Live II with 3.9.1 only.
- **`.xpl` presets (Chordsmith):** the INSTRUMENTS tile is drawn; a short tap (not a ~300 ms hold) lists the shipped
  `Presets/0000-Default.xpl` and loads the plugin from it. A preset saved on the device went to
  `MPC Documents/Plugin Presets/Instruments/<plugin folder>/` with `<state>` (JUCE base64) and a hex `uid`, not `<state64>`. Seen
  in Chordsmith: the PRESET field stays blank after loading Default, and two labels are clipped.
- **Probe skin:** `MenuOverlay` with `replacementStrings` exactly as SDK 3.3: blank rows (a checkmark on the current one), a tap picks
  nothing, a tap outside does not close it; only the MENU button leaves. `NonZero/` never hid, in either the "Show" or the SDK "Hide"
  shape; `IndexedEnabling` worked in both. `Meter` v3 followed its parameter; `Plotter` v2 loaded but drew nothing.
- **`"automatable": false` (a Keyscope build with the wrapper's `"automatable"` flag, #925; `hold` and `status` off):** both were missing from Grid
  view's automation "Add New > Insert 1: Keyscope" list; the on-screen Hold toggle still worked. Not tested: a Q-Link on Hold.
- **Not tested yet:** block size 64.

## 2026-11-16: Plugin Manager 1.3.0 on-screen APPLY, CHECK and UNDO of the 16-pad patch: passed (device, Live III, MPC OS 3.10.1)
Follow-up to the 2026-11-15 entry, with the fixes of #921 (BusyBox), #922 (script reads our own copy as stock) and plugin-manager #15 merged (a local aarch64 build
of main, `.so` md5 `8778086c...`, put on the device; one MPC restart to load it). Start: stock MPC, Addin Restore removed.
- APPLY on the PATCHES page: companion step "patch addin-restore (for drum-pad-layout) install: exit 0, now patched", then the detached restart; the status after it read "patched". The restart took much less time than the first run.
- CHECK with the patch on: `patched` (was "unsupported"). UNDO on screen: `uninstall (detached): exit 0, now stock`, exe md5 `b24b7955...`, `94-mpc-drumpad.conf` and `/data/mpc-drumpad` gone, Addin Restore stayed.
- **Open (UX):** the "Restarting MPC…" and result messages are on the status line of the main page, which you do not see while on PATCHES. Show them on the PATCHES page.
- Not re-tested: the double-tap guard on a device (offline test only), Gen1/Force.

## 2026-11-16: CV outputs through the internal `Private` rawmidi port (community lead, offline only)
A community report says the CV jacks are fed by the ALSA rawmidi port `Private` (usually `hw:1,0,1`): 16 slots, each two CCs on channel 16
(`BF 00 xx BF 01 yy`) forming a 14-bit value, 0x7F/0x7F = 5 V. `/usr/bin/MPC` in the stock Gen1 and Force images contains `CvPort`,
`CvPortAndData`, `Private`, `snd_rawmidi_write` and `hw:%d,%d,%u`, which fits (offline). **Not measured on a device.** Details, open questions and a draft
recipe in `docs/CV_OUTPUTS.md`.
- Live III (device, OS 3.10.1, read-only, same day): `Private` is `hw:0,0,1` on card 0 (MPC's own card; `Public`, `Private`, `DIN-A`, `DIN-B`), held open by MPC with
  ~640 KB out / ~175 KB in, so it is a busy link (the Live III has 4 stereo TRS CV/Gate outputs, so CV may share it). Find it by name; not written to.
- **Device capture (Live III, OS 3.10.1, same day):** a read-only static `strace` of MPC while a CV track played shows 6-byte writes `BF 00 hi BF 01 lo` (14-bit, CC0 = MSB, CC1 = LSB, 0..16382) to the `Private` output at ~250/s for the active slot; slots 1..15 and the CC numbers not yet observed. Plugin writes to a slot MPC is driving would be overwritten. `docs/CV_OUTPUTS.md`.

## 2026-11-18: drum-pad patch adds 8X8 and 9X9 (offline)

8X8 and 9X9 (sd88me's Gen2 circuit-solved 808 and 909, from mpc-vst-TR-MPC) are in the drum-pad patch's name table (10 names;
script version 10), rebuilt for every supported MPC: Force 3.9.1.2, Gen1 3.10.0 and Gen2 3.9.1 / 3.10.0 / 3.10.1.8 / 3.10.1. Gen2
3.9.1's cave fills its gap exactly (0x4b3b908-0x4b3b980; its table has its own zero run, checked). Tests, offline: the armv7 matcher
under qemu, `test_gen1_emu.py` and `test_gen2_emu.py` under Unicorn for all five (8X8 / 9X9 match, the others unchanged), and the
Gen1 and Gen2 script tests in BusyBox (14 and 89 checks, all four Gen2 builds). The Force script test was not run (its fixture,
an MPC with the old Machinedrum-only patch, was not at hand). The template had lost the "run from inside MPC" fix that was made in
the generated script on 2026-11-15; it is back in `script.template.sh`, so a regenerated script keeps it. Not on a device yet;
`catalog/patches.json` still pins the previous script (its URL and sha256 move to this commit once it is on main).

## 2026-11-19: `uninstall.sh` left the plugin folder behind on MPC OS 3.10.1 (device, Key 37, Gen1, MPC OS 3.10.1.12; fix offline only)

Found while device-testing a third-party release zip made by `sdk_release.py` at 864411da (issue #1037). `sh install.sh -y` picked
`/storage/VST2 Plugins` by itself and installed there. `sh uninstall.sh -y` then removed the `MPC.settings` entry, printed
"Removed", exited 0 and left the whole plugin folder (131 files): the uninstall template had no drive lookup and only ever
looked in `/sdcard/Synths`. `uninstall.sh -y -t "/storage/VST2 Plugins"` removed it, and `MPC.settings` was then byte-identical
to the copy taken before the install. The settings entry stayed gone across that MPC restart with the folder still present.

Fix: without `-t`, `tools/release/uninstall.sh` now looks for `<drive>/VST2 Plugins/<skin>` on the drives `install.sh` uses, in
the same order, and falls back to `/sdcard/Synths`. If there is no folder to delete it prints a note instead of only "Removed".
Offline only so far: two new `InstallerTest` cases in `tools/test_catalog.py` (they fail on the old template), and the full suite
passes (218 tests). Not re-run on a device. Releases made before this carry the old `uninstall.sh`, so `catalog_check.py` now
warns that theirs differs from the current template, and on MPC OS 3.10.1+ they still need `-t`.

## 2026-11-21: the PR check judged a sibling's release as the entry's own; stale pins shipped old installers (offline only)

Reproduced offline on #1041 (8X8). **Release selection:** `tag_prefix()` cut a tag at its first digit, so `8x8-vst-v1.0.0`,
`9x9-vst-v1.0.0`, `8w8-vst-v1.3.1` and `9w9-vst-v1.3.1` all gave `""` (`cw78-vst-v1.3.1` gave `"cw"`), and `--require-portable <id>`
built only that entry, so `shared_repo` was false: 9X9, published three seconds later, was taken as 8X8's newest release
("expected one asset matching 8X8-*-mpc-aarch64.zip, found 0"). A full build was unaffected, which is why it passed after merge. The
tag prefix now starts at a literal `v<digits>` (a digit-leading name stays whole; a tag with no `v` falls back to the first
number) and `build(all_entries=...)` decides "shared repo" from the whole registry in the PR check as well (3 tests; the suite
is otherwise unchanged: one add-in installer test, `AddinTest.test_installer_shell_tests`, fails in the container on `main` too, cause not investigated).
**Stale installers:** the 8X8/9X9 release workflows were pinned to `606d78b` (2026-11-19, before the `uninstall.sh` fix of
2026-11-19 above) and the older ports to `70c1623`, so 8X8/9X9 1.0.0 carried the old `uninstall.sh`. `catalog_check.py` only warns
and `--require-portable` ignores warnings. 1.0.1 (2026-11-20, pinned to `122ac4e`) checks clean: `install.sh` 225 and `uninstall.sh`
94 lines, both 0 warnings. The 1.0.0 tags and releases were deleted, so reviews that quoted their SHA-256 went stale. Also found:
the plugin repo's `tested.json` has 7 records and none has an `id`, so with several entries in the repo none of them counts for any
entry: by the build's own rule the six listed entries of that repo (6W6, 8W8, 9W9, CW-78, TR-MPC, Tap FX) are Listed, not Verified (the live cards were not looked at). The docs and the review checklist now say so.

## 2026-11-20: `vst2_migrate.sh --json` wrote a plugin.json naming a binary that is not in the folder (offline only)

Plugin Manager issue open-mpc/plugin-manager#46 (MPC One+, MPC OS 3.10.1.12): a Manager installed from the universal zip has
`openmpc_pm_g2-arm32.so`/`-arm64.so` and a plugin.json naming them. A failed self-update still ran `--json` on the folder, which
took `file=` from the old MPC.settings entry (`openmpc_pm_g2.so`), wrote that name as `file32`, and MPC stopped listing the
Manager. `--json` now keeps a plugin.json whose binary for this CPU is in the folder, and never writes a name that is not there
(it exits 1 and leaves plugin.json as it was). The Plugin Manager also runs it only after a successful install now. Tested offline
(the Plugin Manager's vst2 test section); not yet on a device.

## 2026-11-22: Addin Restore did not find the content drive of an MPC One G2 (device report, #1040; the fix offline only)

Reported by a user on an MPC One (Gen 2, MPC OS 3.10.1.12, aarch64): `addin-restore-patch.sh` 1.2.0 `status` said
`unsupported supported=0 reason=no-root` and `install` refused, because `find_content_root()` only tried `/nvme`, `/sdcard` and
`/data/UserData`. On that unit `/nvme` and `/sdcard` are empty directories on the read-only root (their `.mount` units need the
`inmusic,nvme-fitted` / `inmusic,internal-sd-fitted` device-tree flags, which are absent) and `/data` holds only the loopback image;
`MPC Documents` is on `/storage` (`/dev/loop0p1`, exfat, from `storage.mount`, flag `inmusic,acvs-loopback-content`). It also blocked
the 16-pad drum layout patch, which lists addin-restore under `also_installs` on aarch64. The script now tries `/storage` last, so a
device that resolves `/nvme`, `/sdcard` or `/data/UserData` today keeps the same root; `catalog/patches.json` pins the new script.
**Verified:** on the reporter's unit, with the one-line change, `status` returned `/storage` and `supported=1` (their report). Offline
here: the old script gives `no-root` on a simulated `/storage`-only layout and the new one `stock supported=1`, installs under
`/storage/MPC Documents/Devices/Addin Restore`, is idempotent and uninstalls; with several roots present `/nvme` wins, then `/sdcard`.
**Not verified:** `install` and the restore after a reboot on a One G2, and whether MPC 3.10 on that model scans `/storage/MPC
Documents/Devices` for device scripts (if it does not, the patch installs and never runs). The Lua fallback list (`/nvme`, `/sdcard`,
`/data/UserData`) is unchanged: it is only used when `debug.getinfo` is missing, and the `.ini` `checksum=` (unchanged since the first
script) is not the sha256 of the Lua, so it cannot be regenerated here. `test_script.sh` has a `/storage` case (needs Docker; not run).

## 2026-11-22: the Patches check failed on ubuntu-latest (26.04): uutils' dd truncates `dd 1<>file` (CI only; the device is not affected)

`ubuntu-latest` became Ubuntu 26.04 (runner image 20261116.202.1), whose `dd` is uutils coreutils 0.10.0 (`/usr/lib/cargo/bin/coreutils/dd`).
`mpc-drum-pad-patch.sh` writes each patch region with `printf ... | dd bs=1 seek=N 1<>file`. **Verified in CI on that image:** after
`printf 'ABC' | dd bs=1 seek=16 1<>f` a 1 MiB file is 19 bytes (truncated at the end of the write), while `dd of=f bs=1 seek=16 conv=notrunc`
keeps its 1048576 bytes. In `test_patches.py` the first region write therefore cut the stand-in binary short, the md5 check failed, the
script printed "checksum mismatch after patching; restoring the original" and **exited 0**, so `test_confirmed_install_needs_no_typed_word_then_undo`
saw the stock md5 (`#1084`'s PR run and the `main` push run). On the same image `test_hwremap_patch.py` (31 tests), `test_drive_exec.py`
(20) and `test_auto_exec.py` pass, and `test_patches.py` passes (21) with BusyBox's applets first on PATH (BusyBox 1.37.0 on the image; the
device has 1.36.1). `coreutils-from-gnu` cannot be installed beside the image's `coreutils-from-uutils` (apt reports a conflict), so
switching the runner back to GNU is not a one-line fix. **Fix:** `test_patches.py` links BusyBox's applets for the tools the device scripts
use and puts them first on PATH (and skips with a message when only uutils' dd is available), and `patches.yml` installs `busybox-static` and
runs on `ubuntu-latest` again (the `ubuntu-24.04` pin of #1086 is gone). The device script is unchanged: it is pinned by hash in
`catalog/patches.json` and works on BusyBox and GNU; its portable form, for the next script version, is `dd of="$F" bs=1 seek=N conv=notrunc`.
**Not verified:** that BusyBox 1.36.1 on a device accepts `of=`/`conv=notrunc` (BusyBox documents both; not run there), and whether other uutils
`dd` cases differ.

- **Catalog build: download cap raised to 128 MiB (2026-11-22, CI log + release API; fix tested offline only).** The `g2-stick-v2.0.0` stick zip is 72,916,787 bytes, over the 64 MiB cap in `tools/site_downloads.py`, so "Copy the Install page's downloads" failed on every push to main (PR runs skip that step, so they stayed green). Both that cap and the Install page reader (`drivewrite.js`) are now 128 MiB. Not yet checked on a real stick or in the deployed Chrome page.

## 2026-11-23: an SDK-format zip from `tools/sdk_zip.py` loads on MPC OS 3.10.1 by folder copy (device, MPC Live Gen1, MPC OS 3.10.1)

Nepenthe 1.0.2's `-mpc-sdk.zip`, made by `tools/sdk_zip.py` from the release's armv7 and aarch64 zips, was unpacked in place of the
per-build folder at `/sdcard/VST2 Plugins/ikloX - VST - Nepenthe/` with MPC stopped and no settings edit (root was used only to do the
swap). The folder held `nepenthe-arm32.so` and `nepenthe-arm64.so` at its root, a `plugin.json` with both `file32` and `file64`, and no
`plugin-meta.xml`. After MPC restarted the plugin was listed, loaded and worked with its skin drawn (owner's check on the screen), and MPC
left `MPC.settings` byte-identical to a copy taken before the swap. The per-build folder was put back afterwards.

So on a Gen1 unit on 3.10.1, MPC takes the `file32` binary from a folder that holds both, and binaries at the folder root (not in the SDK's
`VST/`) load, as `sdk_zip.py` assumes. This is the first device result for the format, which RELEASING.md described as offline only.
**Not verified:** Gen2 (`file64`), the Force, other plugins (REV-246 and Costello Reverb's SDK zips pass `catalog_build.sdk_check` but
were not loaded), a project saved with the per-build folder reopening on the SDK one, and the catalog site's hand-copy download.

## 2026-11-21: the "empty MPC mode slots" 0x2090, 0x2092, 0x2099 are retired `ModeID` values (offline, from the binary, not run on a device)

Details, addresses and the feasibility notes are in `docs/MPC_MODES.md`. Verified facts only:
- MPC's `ModeID` enum has screen modes `0x2080..0x20a4` (3.10.1) and popups `0x3080..0x3112`. In `getModeName` (Gen2 3.10.1
  `b24b7955`: `0x1bed7c0`), 0x2090, 0x2092 and 0x2099 are the only mode-range values with no name. The same three holes are in Gen2
  3.9.1, 3.10.0, 3.10.1.8 and 3.10.1, Gen1 3.10.0 and Force 3.9.1.2. New modes are appended at the end (0x20a3 Activation in 3.10.0,
  0x20a4 Developer in 3.10.1), and the only rename is 0x2083, Channel Mixer → Track Mixer.
- In 3.10.1 `b24b7955`, nothing is registered for the holes: there is no controller `Mode` object (the only inserts into the
  `std::map<int, Mode*>` are the 68 calls at `0x1631058..0x1631494`), and the touch UI maps them to `TouchDummyPage` (`0x38895cc`,
  table `0x6712c58`). 0x2090 is still a member of one "sequencer family" bitmask (`0x13331` at `0x16352c4`). 0x2092 and 0x2099 are never
  loaded as immediates.
- Name → ID (`0x1bee9e0`, used by Lua `engineMode.RequestModeChange`) compares `getModeName` strings, so a hole is not addressable
  until something gives it a name. An ID without a controller `Mode` counts as available (`0x1beafc0` returns 1).
- Modes are compiled C++ (name switch, `*Mode` controller objects, `Touch*Page` pages). `Resources/Pages` and `ACVS/layout` JSON
  define no modes (Gen2 3.10.0.23, Force 3.10.1.8), so a mode cannot be added by resources alone. 3.10.1 contains a Hermes
  `TouchJSUIPage` (`Resources/jsui`, `binary.hbc`), but nothing constructs one and the Force 3.10.1.8 image has no `jsui` folder.
- `tools/mpc_patch/modeslot` (proof-of-concept shim naming 0x2090 "Open MPC") builds, and its offline tests pass: `build.sh test`
  (aarch64 under qemu, hooking a stand-in with the same entry instructions) and `build.sh check` against the official 3.10.1
  binary (build-id `8b28179d…b837`; entry `d503233f a9be7bfd 2a0003e1 52862240`; no BTI property note). Not loaded into MPC yet.
- **Device, 2026-11-22 (Live III, 3.10.1 with the drum-pad copy `b4283ece` bound over `/usr/bin/MPC`):** the drum-pad copy keeps
  the build-id and `getModeName`'s entry (its changes start at `0x17b20a9`). With `modeslot.so` appended to `LD_PRELOAD` in a
  `/run` drop-in (`99-modeslot.conf`), MPC logged `modeslot: installed: MPC 3.10.1.12 (f088e9c8427) ...`, the entry in the running
  process read `ldr x16, #8; br x16; <hook>`, and MPC stayed up (no crash after a minute). Not yet tried: entering the mode (needs a
  Lua `RequestModeChange("Open MPC")`), `GetAvailableModes`, save/reload with it as the last mode.
- **Device, 2026-11-22, entering the slot (Live III, shim loaded):** a signed Lua device script calling
  `mpc.engineMode.RequestModeChange("Open MPC")` (dot form) from `HandleTimer` was accepted: `CurrentMode` went
  Main Mode → "Open MPC" and the screen showed MPC's placeholder page ("page coming soon", `TouchDummyPage`). MPC did not crash, but
  the mode buttons did not leave it (no further mode change logged): with no controller `Mode` object for 0x2090 nothing handles
  them. An MPC restart (script removed) got out. `mpc.engineMode.GetAvailableModes` is nil in 3.10.1, and `mpc` is nil at script
  top level (only from `OnLoad` on).
- **Offline, 2026-11-22: modeslot v2.** `TouchDummyPage`'s "page coming soon" is a PNG drawn through
  `juce::ImageCache::getFromMemory` (not text). The MENU grid stores its tiles by mode name in `MPC.settings`
  (`ModeMenuPage<p>Slot<s>`, read on the Live III). MPC registers one controller object for Main, Track View, XYFX, Clip
  Matrix, Navigate, Arrange, Clip Editor and Grid View. The shim now hooks five functions (name, borrowed Main controller,
  current mode, page picture, MENU icon). `build.sh test` and `build.sh check` pass. Not yet on a device.
- **Device, 2026-11-22: the slot works as a mode (Live III, modeslot v2, six hooks).** The MENU grid ignored
  `ModeMenuPage2Slot13 = "Open MPC"` in `MPC.settings` until hook 6. The grid is built from a list of allowed modes
  (`0x154da40`), and the loader (`0x154c7a0`) only moves modes already in it. With the slot appended to that list it is
  a tile with our 70×70 icon. Tapping it shows our 1280×800 PNG instead of "page coming soon". Main and Menu leave it
  (Main Mode's controller registered for 0x2090). Play/Stop and the other controls work while in it (user). The settings
  entry survived MPC restarts.
- **Device, 2026-11-22: Mode Slot 0.1.0 as an addin (Live III).** The zip's `install.sh -y` installed to
  `/data/mpc-addins/modeslot`, added it to the `/run` drop-in, restarted MPC and confirmed MPC loaded it. With no
  `MPC.settings` entry, MPC put the "Open MPC" tile on the MENU grid itself (with its icon). Tapping it opens the page,
  and Main or Menu leave it (user). The shim did not stand aside (nothing else claims 0x2090 there). Not yet tried: a
  reboot (Addin Restore should put it back), `uninstall.sh`.
- **Device, 2026-11-22: the live page host works (Live III, Mode Slot 0.2.0 + `demo/pagedemo`).** In the slot the
  demo's frames replace the placeholder, and taps, drags and releases reach it as `down`/`drag`/`up` (hundreds of events
  in its log), along with `enter`/`leave`. The moving bar shows that frames written between touches get drawn, so the
  1×1 repaint poll keeps running. MPC did not crash. The page is **1280×628** (between MPC's top and bottom bars), not
  1280×800: a 1280×800 frame was scaled to fit, and the touches no longer lined up with it. Drawn at the reported size,
  the cross sits under the finger (user). The first demo redrew for every drag event (a 3 MB PNG each) and fell behind;
  reading the whole batch of events first, then drawing once, made dragging feel much better (user). The shim now
  resends `size` every 2 s, so an app started while the page is up learns the size.
- **Device, 2026-11-22: full height (Live III, modeslot shim with `setBounds`).** Other modes keep a 110 px header
  band above their page; Developer mode's page runs from y=0 to 738 with only the bottom tab strip (0x2090's placeholder
  page: 0,110 1280×628). The shim now stretches the page to 0,0 1280×738 on entering. Two device findings:
  - **The touch UI's member at `+0x6268` is not the page.** It is a holder, and the page pointer is at holder `+0x300`
    (read from MPC's memory; the holder's getter `0x3881960` is `ldr x0, [x0, #0x300]`). The first build called
    `setBounds` on `this + 0x6268 + 16` and crashed MPC on entering the slot; MPC restarted itself. The shim now
    follows the holder and acts only on an object with `TouchDummyPage`'s vtable.
  - **The header band is a sibling drawn after the page.** Each mode's page sits in a 1280×738 wrapper. The slot's
    wrapper holds the page and a 1280×110 header component, in that order, so the stretched page was drawn under a
    black band (user: "top row is cut"). Moving the page to the end of the wrapper's child list (juce::Component:
    parent at `+0x18`, child array at `+0x40`, count at `+0x4c`) fixed it: the Plugin Manager page fills the screen
    from the top to the bottom strip, and the header and tabs take taps (user).
- **Device, 2026-11-22: the whole screen, and the Plugin Manager in the slot (Live III).** The page's parent is the
  mode's wrapper (vtable `0x7d7fae0`, 0,0 1280×738, one per mode under a 1280×800 parent; MPC's bottom strip is a
  separate 0,738 1280×62 component drawn before the wrappers). Stretching the wrapper to 800 as well gives the slot the
  whole screen. The Plugin Manager's daemon draws all five skin tabs there with its own tab bar in the strip, six card
  rows on PLUGINS (its own engine instance pages by 6), and the status line fitted to its box. Tabs switch, and leaving
  and coming back works (user). No crash in the log.
- **Device, 2026-11-22: test restarts fill MPC's filmstrip RAM disk.** After about ten MPC restarts in a day
  `/var/volatile` (3.9 GB tmpfs) was 100% full (5,362 `temp_*.img`), free RAM was ~350 MB and the Plugin Manager warned
  that skins would draw black. Deleting `/var/volatile/tmp/filmstrips/temp_*.img` with MPC stopped freed it (free RAM
  4.6 GB). Clear it during device test sessions that restart MPC often.
- **2026-11-22: the shim moved to open-mpc/plugin-manager (`modeslot/`).** It is now packaged with the Plugin Manager,
  whose daemon draws the slot's page; the slot is named "Plugin Manager" and its MENU icon is the Open MPC logo. This
  section keeps the history under the old path `tools/mpc_patch/modeslot` and the old name "Open MPC".
- **Device, 2026-11-23: the zip path from scratch (Live III).** With the old Mode Slot removed by its own `uninstall.sh` and the
  Plugin Manager folder replaced from `OpenMPC-Plugin-Manager-2.1.0-Gen2.zip` (unzipped into `VST2 Plugins`), `Mode-Slot-0.4.0`'s
  `install.sh -y` installed the addin and restarted MPC. MENU showed a "Plugin Manager" tile with the Open MPC logo. The old
  tile name stays in `MPC.settings` (`ModeMenuPage2Slot13 = "Open MPC"`, a name MPC no longer knows); whether MENU
  shows anything for it was not checked. The tile first showed the fallback page (the installed background-server daemon was
  the old one); loading the plugin once replaced the daemon (`bg_heal`), and the tile then showed the full-screen Manager 2.1.0
  with its tabs, details, keyboard and menus (user: "works ok").
- **Device, 2026-11-23: the Plugin Manager app (one addin, no plugin needed; plugin-manager `modeslot/app`).**
  `Plugin-Manager-App-2.1.0`'s `install.sh -y` (after removing Mode Slot) restarted MPC; the shim ran the app's start script,
  which unpacked the skin into `/run/openmpc-pm-app`, stopped the plugin's daemon in the `openmpc-pm-daemon` unit and
  started the app's own there (log `pm-app: stopping the other daemon ... started`). The tile, the full-screen Manager and
  the web page on :8790 (version 2.1.0) worked without loading the plugin (user). **Reboot:** MPC started without addins;
  Addin Restore wrote the drop-in at 15.7 s and restarted MPC at 25 s; the shim started the app at 26 s and it replaced
  the plugin's daemon, which the plugin's own launcher had started at 15.7 s (its once-per-boot guard then left the app's
  alone). **Bug found and fixed:** cards past the first ~120 thumbnails showed one picture (the page table's option
  lists, ~3,600 characters, were cut at 1,500 by the page's loader).
- **Offline, 2026-11-23: Mode Slot profiles for Gen1 MPC and Force, MPC OS 3.10.1.** The shim's 32-bit ARM version (open-mpc/plugin-manager,
  `modeslot/`) has a profile for the Gen1 MPC 3.10.1 build (`851d050e...`) and for the final Force 3.10.1 build (`1d935334...`; not the
  3.10.1.8 pre-release, `02639aca...`, which would have been refused). Addresses and what differs from Gen2 (hidden result pointer is `r0`,
  `Rectangle<int>` in four registers, long-branch veneers, `strd` prologues, `.ARM.exidx` for function starts, `b`-table switches, 4-byte
  Component layout) are in `docs/MPC_MODES.md`. Done offline only: found from the update images, checked against both binaries by
  `check_profile_a32.py` (six deliberate profile errors are each reported), and the hooks run through the real patching engine on 32-bit
  ARM under qemu-user. Not yet on a device (no Gen1 MPC; the Force is on an older MPC OS); the compat emulator runs the real firmware.
  Also fixed by the 32-bit test: the live page host took the `decodeImage` vtable slot in units of 8 bytes.
- **Offline, 2026-11-24: the shim on the real Gen1, Force and Gen2 binaries (user-mode emulation).** Running each update image's real `MPC`
  in a chroot with the shim preloaded (arm32v7 / arm64v8 under Docker binfmt; modeslot/real_mpc_test.sh): Gen2 3.10.1, Gen1 3.10.1 and
  Force 3.10.1 print `modeslot: installed:` and MPC's own startup runs on; Gen2 3.10.0, Gen1 3.9.1 and the Force's 3.10.1.8 print
  `modeslot: refused: unknown MPC build-id` and MPC starts as before. MPC stops later for lack of a display (as it does without the
  shim). The UI path (the tile, the page) was not run: QEngine's full emulation of Gen1 3.10.1 did not get through boot on this host
  (the guest's 90 s wait for its data device expired under TCG; the harness waits for MPC's first start were fixed-length).

## 2026-11-22: a Quad Cortex mini over USB on a Key 61: silent unless the host plays to it; MPC rejects it as audio device on the rate (device, Key 61, Gen1, MPC OS 3.10.1)

Tried bringing a Neural DSP Quad Cortex mini (`152a:892f`, class-compliant USB audio) into MPC, first as a plugin track
(MPC USB Bridge 0.2.3, `noxed-mpc-usb-bridge`), then as MPC's own audio device in Preferences. Everything here was seen on the
device; the user played the guitar through the QC during each capture.

- **How the QC enumerates.** High speed on `ehci-platform` (`usb-ff500000`, a USB-A socket behind the Key 61's internal hub
  `09e8:504b`), ALSA card `mini`: playback and capture, 8 channels each, S32_LE (24 valid bits), **48000 Hz only**, 125 µs packets.
  Playback runs in **implicit feedback** mode: its sync endpoint is the capture endpoint (0x82 IN). The Key 61's own cards
  are `M61` (`09e8:004b`, the keybed's USB audio, full speed) and `ACVM` (internal, not USB).
- **The QC sends only zeros unless the host is also playing to it.** A capture-only stream delivers frames at the right
  rate (288000 frames in 6 s), but every sample on all 8 channels is exactly 0. With a second stream playing silence to the QC's
  playback side, capture carries the signal: ch1 -4.3 dBFS peak / -16.9 RMS, ch2 -5.0 / -16.8, ch3 -21.3 / -34.5, ch4 at the noise floor,
  ch5-8 zero (QC output set to USB 1/2). Capture and playback can be held by **different processes** (MPC's plugin captures, a
  helper plays) when both use the same period and buffer (128 / 1024 frames at 48 kHz); no xruns in about 20 minutes.
- **Capture buffer size mattered (cause not known).** With `snd_pcm_set_params(..., latency)`, a 100 ms or 21.3 ms latency made the
  first `snd_pcm_readi` fail with EIO and 0 frames, and the stream status never left Stop; 5.3 ms worked every time.
- **MPC USB Bridge 0.2.3 on the QC:** STATUS STREAMING (`S32 8ch 48.0 kHz (measured 48.00) -> MPC 44.1 kHz, period 128`) but
  `peak -inf`, because it opens capture only, takes channels 1-2 and never plays to the device. With the helper above running it
  worked well (user: "tremendously well"), latency reported as 20.1 ms. Other findings: it sends an UpdateDisplay whenever its
  status text changes, checked every 500 ms, so while audio plays the plugin-picker menu on its track jumps and selects the wrong
  item (the menu rebuild described in `docs/EMULATOR_PORTS.md`); its report's "Seen, but cannot open audio" verdict is wrong while
  the Bridge itself holds the capture (EBUSY, owner is MPC's own thread). Reported upstream (molgino/noxend-mpc-plugins#4).
  The catalog listed it with no installable version: the repo was renamed to `noxend-mpc-plugins` and the registry still named
  the old one (fixed in #1101).
- **Installing that release by hand:** the Key 61 has no `/sdcard/Synths`; its plugins are in `<drive>/VST2 Plugins` on the
  attached drive. The release's `install.sh` is an older template that defaults to `/sdcard/Synths`, so it needs
  `-t "<drive>/VST2 Plugins"`; with that it installed and MPC restarted cleanly. `/data/Settings/MPC/MPC.settings` and
  `/media/az01-internal/Settings/MPC/MPC.settings` are the same file (same inode).
- **Recording a plugin track's sound:** arming the plugin track records MIDI, not audio. The audio track's input list has no
  Resample entry on this device (seen by the user), even though `/usr/bin/MPC` contains the strings "Resample L", "Resample R"
  and "Resample L+R". The Sampler's Resample input does record it.
- **The QC as MPC's audio device (Preferences):** MPC reads the card's mixer controls ("Ignoring non-boolean control Playback
  Channel Map", ...), then logs `Error: 44100 may not be a supported sample rate on the external device. Code: -22, Message:
  Invalid argument` twice and `Failed to open ALSA device for capture hw:2`. It opens the device **by card index** (`hw:2`),
  shows the same error on screen, and falls back to the Key 61's own audio: `Audio 44100Hz; 2-in; 4-out; 192sample buffer`.
  So on this device MPC's period is 192 frames, not 128. The rate is the only refusal seen; no vendor or model check showed up.
- **Userland for audio work on this Key 61:** no `arecord`/`aplay`, no `/usr/lib/alsa-lib/` (so ALSA has no speex or libsamplerate
  converter, and `plughw:` would fall back to linear interpolation), no `/etc/asound.conf`, BusyBox 1.36.1 without `pkill` or
  `head -c`. `libasound.so.2` is alsa-lib 1.2.11.
- **What MPC calls, from a trace (`poc/alsatrace`, same day).** MPC opens its audio device as `hw:<index>`, playback then capture, each:
  `hw_params_any`, `set_access RW_INTERLEAVED`, `set_format S32_LE`, **`set_rate 44100` (exact)**, `set_channels_near 32` (Key 61:
  4 out, 2 in), `set_period_size_near 192`, `set_periods_near 3` (playback) / `2` (capture), `hw_params` (buffers 576 / 384); sw params:
  start threshold = boundary, stop threshold = buffer, avail_min = period, silence threshold 0. Its audio thread then drops and prepares
  both streams, writes 3 periods ahead, starts capture then playback, and loops `readi`/`avail`/`writei`. **No `snd_pcm_link`.** It
  recovers an underrun (-32) with drop/prepare/start, not `snd_pcm_recover`. Choosing the QC in Preferences: MPC closes `hw:1`
  first, then on `hw:2` access and format succeed and **`set_rate 44100` returns -22** on both streams. That is the only failing call;
  MPC closes it and reopens `hw:1`. The log appeared only once MPC opened audio, about 30 s after its restart.
- **Startup errors with the QC plugged in.** The user gets two error dialogs at every MPC start while the QC is connected. The trace
  shows MPC opening `hw:1` successfully, then about a second later trying `open "hw:1"` again twice (playback and capture) while still
  holding it: `-16` (EBUSY), logged as `Failed to open ALSA device for capture hw:1` twice. MPC never tried `hw:2` at that start.
  The audio already running is unaffected. (Later the same day: it happens with no addins and no QC too; see the startup re-open below.)
- **Which converter fits MPC's sequence** (`poc/alsatrace` `mpc_negotiate`, replaying it on the device): `hw:CARD=mini` fails at the
  exact rate as MPC does (channels 8..8). `plughw:CARD=mini` offers 1..10000 channels, so `set_channels_near 32` returns **32**, and
  its capture `hw_params` fails (-22) with MPC's 2-period request: not usable. alsa-lib's plain `type rate` PCM over `hw:mini` at
  48000 (inline config, `snd_pcm_open_lconf`) keeps 8 channels, accepts the whole sequence (periods round up: 4 playback, buffer 771;
  3 capture, buffer 768) and streams 44097 frames/s, duplex, 0 xruns. Its converter is the same 16-bit linear one: recorded through
  `plughw` at 44.1 kHz versus native 48 kHz, the user heard no difference (amp-sim guitar, stereo reverb), but the converted take has
  only 16-bit resolution and more energy above 10 kHz (10-16 kHz band -65 versus -79 dB of the total, 16-22 kHz -74 versus -115).
- **The QC as MPC's audio device, through an addin (same day).** A preview addin (mpc-addin-rate-bridge, hooks `snd_pcm_open` only)
  opens alsa-lib's `type rate` PCM over `hw:<card>` at 48 kHz when MPC opens a USB card whose `stream0` lists no 44100. Installed with
  the shared addin installer next to skipback and usb-audio. MPC then accepted the QC in Preferences and logged
  `Audio 44100Hz; 8-in; 8-out; 128sample buffer`; for that device MPC asks for a 128-frame buffer, which the converter runs as 140-frame
  periods at 48 kHz (buffers 421/420). MPC's output and input meters both moved. To hear it: QC USB audio set to **Multi Out**, and
  MPC's output sent to **outputs 3/4**; the Key 61's own outputs are silent while the QC is MPC's device. The Key 61's MAIN volume
  knob works with the QC selected (user, 2026-11-23; an earlier "no effect" report was made before the outputs were set up). A guitar take recorded on an audio track (input 1/2) played back
  cleanly (user), with no audio errors in MPC's log for the session.
- **Round-trip latency through that addin** (cable from a QC output into QC input 2, MPC's metronome on outputs 3/4, the dry input
  recorded on an audio track at 120 BPM, then the saved WAV measured against the beat grid): **736 samples (16.7 ms)** from MPC's output
  to its recording, identical on all 16 clicks (±0.5 sample) and no drift. MPC stores each take with `sliceStart: 672` in the project
  JSON (`.xpj` is gzip; the event's `audio.sliceStart`), so it skips 672 samples (15.2 ms) as its own latency compensation, the same
  value on every take this session, and takes land 64 samples (1.45 ms) late. MPC never records the metronome itself: measuring needs
  the physical loop.
- **MPC doesn't keep an external audio device across restarts (same day).** After the QC was selected in Preferences, an MPC restart
  (00:27) and a power cycle (00:08) both came back on `hw:1` (the Key 61's own audio); MPC never tried `hw:2` at startup.
  `MPC.settings` holds `<VALUE name="audioSetup"><DEVICESETUP audioOutputDeviceName="" audioInputDeviceName=""/>` and an
  `AudioDevices` list with only `Internal`, i.e. the default. MPC rewrites `MPC.settings` while running (about a minute after start,
  and when leaving Preferences): with the QC selected and running (00:34:31) it saved at 00:35:32, `audioSetup` still empty; the QC
  appears in the file only as a MIDI device ("Quad Cortex mini MIDI 1"). So MPC 3.10.1 does not persist an external audio device. The two startup dialogs ("AUDIO DEVICE ERROR: Failed to open Capture
  Stream", the EBUSY re-open of `hw:1` above) also appeared with skipback and usb-audio removed and only the rate-converting addin loaded.
  (Later: it also happens with no addin at all; see below.)
- **MPC re-applies its saved audio device at every startup by opening before closing (same day, traced with `poc/alsatrace` and a
  stock start).** About 0.7 s after opening and starting `hw:1`, MPC runs its device-open routine again, twice, without closing the
  first handles (no card enumeration in between). The outcome depends on `audioSetup` in `MPC.settings`:
  `Internal` or empty: the extra opens of `hw:1` get EBUSY (-16): the two "AUDIO DEVICE ERROR: Failed to open Capture Stream" dialogs.
  Reproduced with **no addins at all** (the shared drop-in moved aside, no `LD_PRELOAD` in MPC's environment) and with the QC unplugged:
  stock MPC behaviour on this unit, 7 of 7 starts. With the QC's ALSA longname saved (`Neural DSP Quad Cortex mini at
  usb-ff500000.usb-1.1, high speed`, by hand, MPC stopped, backup first): the QC opens (through the rate-converting addin) while `hw:1` is
  still running, the audio thread starts all four streams, and MPC aborts with `terminate called without an active exception`
  (`status=6/ABRT`), at every restart (3 of 3) until the backup was restored. Choosing the QC in Preferences works because MPC closes
  `hw:1` first. Plugging the QC in while MPC runs triggers no re-open. Settings backups show `audioSetup` was `Internal` (with the QC in
  the `AudioDevices` list) until 22 Nov 17:26 and empty by 22:14, before any addin of ours existed; selecting Internal in Preferences
  did not bring `Internal` back, and writing it by hand restores it (Preferences shows Internal, not `*`) but not the dialogs. No safe
  addin fix: making the duplicate open succeed leads into the crashing path.

## 2026-11-24: unsigned `autorun.sh` on MPC OS 3.10.1.12 (Live III, device-tested)

Device: Akai MPC Live III (Gen2), hostname `mpc-live-iii`, MPC OS 3.10.1.12, az0x 5.0.18, kernel 6.18.44. Disposable-by-owner
FAT32 stick `10C1-8A76` (vfat, mounted `rw,nosuid,nodev,noexec`). Probe script wrote one marker file next to itself and one
`logger -t AUTORUNTEST` line, nothing else. Journal is volatile on this device (`/var/log/journal` absent): read it before any reboot.
Run once with YES; every other prompt answered NO or not shown.

**1. Trigger path.** USB-A stick **root** works: `/media/<label>/autorun.sh`. Not yet tested: a named folder, SD card
(`/media/card`), internal `/nvme` (see "To test").

**2. Prompt.** Never silent. Dialog titled **AUTORUN SCRIPT**, text: *"The drive 10C1-8A76 contains an autorun script. Do you want
to run it now?"*, buttons YES / NO. NO runs nothing and the dialog does not return on its own. Different wording from the
"Script detected... Do you want to run it?" string seen in the 3.10.0 binary diff (2026-10-23): that string may belong to the signed
`.scriptpkg` path, or it changed in 3.10.1; unresolved.

**3. Developer-mode gating.** The Developer Panel setting is read live, not latched:
- Developer mode OFF, stick inserted: no prompt, no run (control).
- Developer mode ON at insert: prompt.
- Developer mode switched ON with the stick already mounted: prompt appears immediately.
- ON, then OFF, then insert: no prompt (enabling once does not leave the route open). Switching ON again: prompt again.
Turning Developer mode OFF also stops SSH; the firmware's off handler logged `mount: /etc ... overlay` failing and
`sshd.service is not active, cannot reload` (firmware's own, not ours; SSH returned normally on re-enable).

**4. Privilege.** Root. Marker and journal: `uid=0 pwd=/ drive=/media/10C1-8A76`.

**5. Signed path unaffected.** Journal on YES, all at the same second:
```
az01-launch-MPC: About to run unprotected script: /media/10C1-8A76/autorun.sh
systemd: Started /bin/sh /media/10C1-8A76/autorun.sh.
az01-launch-MPC: Running as unit: autorun-sh.service
AUTORUNTEST: T1-root-devOFF uid=0 pwd=/ drive=/media/10C1-8A76
autorun-sh.service: Deactivated successfully.   (240 ms)
```
So: a plain `autorun.sh` run by `/bin/sh` as a transient `autorun-sh.service` launched by `az01-launch-MPC` ("unprotected script"). No
`.scriptpkg` and no `az01-signed-fs` in the log. The `noexec` mount does not matter because it is run via `sh`. (Marker is named
`T1-root-devOFF` because the tag was set before we knew the run would come from the Dev-ON toggle; the run was with Developer mode ON.)

**Differs from earlier assumptions.** The 2026-10-23 entry says 3.10.x removes the autorun root route. True for the salted
`autorun/autorun.json` + `autorun.check` route, but on 3.10.1.12 an **unsigned `autorun.sh` is accepted, as root, after a YES, while
Developer mode is ON**. It is not a no-hack route: it needs Developer Panel enabled (where SSH root is already available), and the
user taps YES. No 2026-11-24 entry was found in the local repo's docs/NOTES.md to compare against.

### How to write an autorun script (3.10.1.12)
1. Developer mode ON (Preferences > Enhancements > Developer Panel).
2. Put a plain `autorun.sh` in the **root** of a FAT32/vfat drive. LF line endings, no CRLF. No signing, hash or JSON.
3. Insert the drive (or toggle Developer mode ON with it already inserted). Tap **YES** on the AUTORUN SCRIPT dialog.
4. It runs as `/bin/sh /media/<label>/autorun.sh`, root, cwd `/`, as `autorun-sh.service`, so use `$(dirname "$0")` for the drive
   path (the drive is `noexec`; call helpers with `sh helper.sh`, not `./helper.sh`).
5. Output: write to files on the drive or use `logger -t TAG ...`; read with `journalctl -t TAG --no-pager`. A long-running job
   should hand off properly (a transient service ends when the script exits).
6. Probe template used here:
```sh
#!/bin/sh
TAG="T1-root-devOFF"
D="$(cd "$(dirname "$0")" 2>/dev/null && pwd)"
TS="$(date +%Y%m%d-%H%M%S)"
echo "$TAG $TS uid=$(id -u) pwd=$(pwd) drive=$D script=$0" > "$D/AUTORUN_MARKER_${TAG}_${TS}.txt"
logger -t AUTORUNTEST "$TAG uid=$(id -u) pwd=$(pwd) drive=$D"
exit 0
```

### To test next
- Named folder: derive candidate names from strings in the `MPC` binary of `MPC-3.10.1-Gen2-update.img` (it is on the stick), then
  test one name at a time (e.g. `autorun/autorun.sh`).
- SD card (`/media/card`): needs a disposable card or owner OK; one script only.
- Internal `/nvme`: changes the device (one file); owner decision.
- Insert while Developer mode ON **and** a project with unsaved changes: does YES/NO touch the project? (Not observed to.)
- Does anything else (the `.scriptpkg` / `az01-signed-fs` path) get offered, and with what wording? One dialog seen so far.
- Two drives with scripts at once; script that takes long or forks; whether the prompt repeats after NO on reinsert vs. only on toggle.
- Reconfirm on 3.10.1.x updates; keep 3.10.1 details out of public PRs/commits until Akai launches (see memory `no-public-3101-mentions`).

State left on the stick: `autorun.sh` (T1 tag) and one `AUTORUN_MARKER_T1-root-devOFF_20261124-120908.txt`. Nothing else changed on the device.

## 2026-11-24: MPC Sample 1.4.0.8 (emulator, QEngine, mpc-compat-tests `mpc-sample-140`; not yet checked on a device)

- **Settings moved** to `/data/Settings/MPC Sample/MPC Sample.settings` (1.3.0.12: `/data/Settings/Akai/MPC Sample/...`). The
  installers' and the desktop app's glob missed it ("MPC.settings not found" on every route); they now look in both places.
- **VST2 Support switch.** Preferences > Enhancements, the same keys as MPC OS 3.10.1 (`Enhancements.Enabled`,
  `Enhancements.VST2Support`). With them off MPC never tries to load a plugin in the project; with them on it does.
- **The card is remounted exec by MPC.** With VST2 Support on, the first time MPC loads a plugin from the SD card it remounts the
  card without `noexec`. The bind-mount workaround (2026-11-05) is not needed, and a plugin in the project still loads after a reboot.
- **Where plugins go.** MPC loads the path the project names. A plugin copied to `<card>/VST2 Plugins` was not picked up when MPC
  started, so the card's `Synths` stays the install target on a Sample; the desktop app no longer treats a Sample's VST2 Support as
  MPC OS 3.10.1's VST2 mode.
- MPC's main thread is named `<MPCSample>` (1.3: `MPC Sample`).
- To check on a device: the remount, and whether 1.4's VST plugins page lists anything from `<card>/VST2 Plugins`.

## 2026-11-24: MPC Sample 1.4.0.8, plugin pages on the device (device, MPC Sample)

- **A pad's Knob FX is two instances.** Putting a plugin on one pad's Knob FX makes two instances; both get
  effMainsChanged, only one ever gets processReplacing (a per-instance trace, 344 blocks of 128 frames a second at 44.1 kHz,
  in place, one thread). In the project it is Submix 1's insert (`mixer.submixes[0].mixable.inserts`), and the pad's
  `audioRoute` is destination 1 (submix), sub-index 0.
- **The page waits for audio.** With a page opened at effMainsChanged, both instances registered a page under the same
  name. `wrapper/sample_page.h` now starts a small thread at effMainsChanged that opens the page once the instance has
  processed a block, so only the instance that plays has one (the idle one's thread exits at effClose). Offline only so
  far: `tools/test_sample_page.sh` checks it (no page before audio, one after); not yet isolated on the device.
- **Screen refreshes cost MPC audio.** The panel is SPI; while a draw-handler page refreshed the whole screen at 15 fps, MPC's
  audio thread ran 252 blocks a second instead of 344, heard as stutter. Refreshing only the rows that changed, in separate
  bands, kept all 344 while scrolling RACK (mpc-addin-sample-draw-handler 1.1). Keep a page's redraws to what changes.
- **1.4 presents with DRM atomic commits** (FB_ID and FB_DAMAGE_CLIPS on the primary plane), not page flips: a draw handler
  older than 1.1 paints nothing on 1.4.

## 2026-11-24: Knob FX knobs in plugin.json (offline)

- Akai's SDK (docs/knob-fx.md, MPC Sample 1.4+) maps a Knob FX's three knobs and the three SHIFT knobs with `knobs` /
  `shiftKnobs` in `plugin.json`; without them the Sample puts params 0-5 there, labelled `Param 1`-`Param 6`. Releases had
  neither. `gen_vst.py` now writes `build/knob-fx.json` from vst.json `"knob_fx"`, or from an effect's `"sample_page"` banks,
  and `release.py` adds it to `plugin.json`; `sdk_release.py` keeps an SDK plugin's own. Not yet checked on a device.

## 2026-11-25: an addin never loaded when another addin's drop-in sorted after ours (Force, MPC OS 3.10.1; device-tested by hand, installer fix offline)
- Force 3.10.1.12 with a `hwremap.conf` drop-in that sets the whole `LD_PRELOAD` list: the Plugin Manager app installed, MPC restarted, and
  `/proc/<MPC>/environ` had no `modeslot.so`. systemd applies drop-ins in name order, so `hwremap.conf` (h) is read after
  `90-mpc-addins.conf` (9) and replaces our list. `/etc` there is the stacked layout of case 18 (a read-only overlay on a writable one), so
  `unit_with_preload` found `hwremap.conf` but `writable` refused the read-only view, and the installer fell back to the shared drop-in.
- Fix (`upper_of` in addin-lib.sh): when the file that wins is also in the writable layer, edit that copy (add on install, remove on
  uninstall) and drop the cached view. Test case 18b. Not run under the device's BusyBox yet. By hand on the Force the same edit loaded the
  app (`modeslot: installed: Force 3.10.1`) and it survived a reboot.
- Lesson: editing the upper directory with `sed -i` (new inode) behind a mounted overlay left `/etc` showing the old file; `etc_refresh`
  (drop_caches) or an in-place write fixes the view, and a reboot always does.

## 2026-11-26: which MIDI reaches a VST2 instrument on the MPC Key 61 (device, Key 61, Gen1, MPC OS 3.10.1)

A silent probe instrument (`midiprobe` in the mpc-vst-ondes port repo: logs every `midi()` call; vst.json `"cc": false,
"nrpn": false` so the wrapper hands every CC on) on a track, with the keyboard's own controls. Everything arrived on channel 1:

- **Pitch bend (0xE0): real 14-bit.** The pitch wheel swept 0 to 16383 with 94 distinct LSB values in 177 messages, about one
  every 5.8 ms (about 170 per second), never more than 680 apart. It returns to 8192 (once 8191).
- **Touch strip:** in a pitch-bend mode it sends the same 14-bit bend as an absolute position: it jumps straight to where the
  finger lands and snaps back to the centre on release (steps of 8192 seen). In a modulation mode it sends CC 1. Several of its
  other modes sent nothing to the plugin (not identified one by one).
- **Mod wheel: CC 1**, 0-127. **Expression pedal: CC 11**, 0-127. **Sustain pedal: CC 64**, 0 / 127.
- **Aftertouch: channel pressure (0xD0)** 0-127; no poly aftertouch (0xA0) seen.
- Notes with velocity (1-105 seen in this test).

So a plugin can use bend, mod wheel, expression, sustain and channel pressure as played controls on this keyboard. Not tried:
other Gen1/Gen2 models, MIDI from an external controller, and what a sequenced track's recorded bend sends.

## 2026-11-26: the release installer missed `VST2 Plugins` on an external drive; exFAT ownership noise; noexec (device, Key 61, MPC OS 3.10.1.12; fix offline)

Installing Ondes 0.5.0 from its release zip on an MPC Key 61 whose only `VST2 Plugins` folder is on an external SSD (`/media/SSD`, exFAT):
- **Wrong folder (device):** `install.sh` looked for `VST2 Plugins` only on `/nvme /storage /media/az01-internal /sdcard`, found none, and
  installed into `/sdcard/Synths` with an `MPC.settings` entry (creating `/sdcard/Synths`, which this Key 61 did not have). On 3.10.1 such
  a registration is not offered in the plugin browser (2026-10-31 above). `-t "/media/SSD/VST2 Plugins"` installed it correctly.
- **Noise (device):** every file copied onto the exFAT drive printed `cp: can't preserve ownership of ...: Operation not permitted`
  (BusyBox `cp -a`; it exits 0, so the install went on).
- **noexec (device):** `/proc/mounts` showed `/media/SSD` `noexec` earlier in an MPC session and without it after a restart of the device,
  while plugins in its `VST2 Plugins` loaded both times. That matches the firmware-strings note (2026-10-31: MPC remounts a noexec drive
  exec for `VST2 Plugins`), but the remount itself was not watched happening.
- **Fix (offline: `tools/test_catalog.py` InstallerTest, 7 new tests, also with BusyBox as the userland; all 7 fail on the old
  templates):** `install.sh` and `uninstall.sh` look on the internal drives first, then on every mounted `/media/<drive>` (not Akai's
  `az01-*`/`acvs-*` mounts; names with spaces work); `copy_a` drops only the ownership lines of `cp -a` (other errors still show and
  fail, also when GNU `cp` exits 1 for the ownership complaint); a `VST2 Plugins` target gets no noexec warning (a Synths folder still
  does). Test hooks: `MPC_TEST_DRIVES`, `MPC_TEST_MEDIA`, `MPC_MOUNTS`, `MPC_TEST_OSV`. Not yet run on a device; reaches a plugin when
  its zip is rebuilt with this `main`.
- Also seen: `uninstall.sh` removed that `/sdcard/Synths` install cleanly but left the empty `/sdcard/Synths` it had created.
- **Emulator check of the fix (2026-11-30; QEngine, Akai's MPC OS 3.10.1.12 firmware, Gen1 and Gen2; not hardware).** The "external
  SSD" was a virtual disk the firmware's own `edisksd` mounted as removable, `/media/SSD - Force`, exFAT, with no internal
  `VST2 Plugins`. `install.sh` without `-t` picked it, MPC loaded the plugin after the install and after an update, and
  `uninstall.sh` found and removed it. The old installer missed it on both (Gen1: into `/sdcard/Synths`). The release routes
  (`install.sh` with and without `-t`, the desktop app) also passed with an internal `VST2 Plugins`.
- **noexec remount, watched (same emulator run):** the drive was mounted `noexec` and stayed so after the install and an MPC
  restart; it was executable once MPC had loaded the plugin from its `VST2 Plugins`.
- **Ownership lines (same emulator, Gen1, BusyBox `cp`):** only when the source files belong to another user than root: the old
  installer printed 8, the new one none, and both installs succeeded.
- **A silent `cp` failure (offline, found in review):** the first `copy_a` also passed a `cp` that failed without a message (a
  killed one), so a half copy replaced the install and the user's own files were lost. It now lets a failure through only for exit
  status 1 with nothing but ownership lines; one more InstallerTest case covers it.
- Open (offline): on MPC OS before 3.10.1, a `VST2 Plugins` target on a `noexec` drive gets no warning either.

## 2026-11-27: uninstalling one addin removed the boot-reload unit others needed (Force, 3.10.1, device)

On a Force whose addins are listed in `hwremap.conf`, uninstalling the only addin in `90-mpc-addins.conf` removed
`mpc-addins-reload.service`, and reinstalling did not write it again (no shared drop-in). Nothing then reloaded systemd after
boot, so `/etc` overlay drop-ins (addins, connman's restart policy) were not seen. The unit is now kept while any drop-in in
`/etc` preloads from the addins' folder, and its condition is a non-empty drop-in folder. Tests: case 18b.

## 2026-11-26: five optional wrapper behaviours and a `pthread_once`, from Cadenza's toolchain branch (device: Force, MPC OS 3.9.1; MPC One, MPC OS 3.10.1)
- Origin: six commits on `Shrekage2024/mpc-vst-plugins` branch `chordseq/open-mpc` over `52c1fb0` (2026-11-13), the toolchain
  Cadenza 0.28.1 ships with; they apply here without conflict. All five options are off by default, so a port that sets
  none builds as before. Device evidence below: Cadenza's own test history on a Force, MPC OS 3.9.1
  ([tested.json](https://github.com/Shrekage2024/cadenza-force/blob/main/tested.json)), and a run of Cadenza built on this
  branch on an MPC One, MPC OS 3.10.1, 2026-11-26.
- `ON_NO_UPDATE_PREFIX`, `LIT_UPDATE_ON_TEXT_POLL`: every `audioMasterUpdateDisplay` makes MPC re-list the programs, which restarts
  its PRESET drawer's slide-in. Cadenza's PLAY page lights a playhead tile each beat and changes readouts at bar lines: the
  drawer restarted about five times a second and could not be used while playing (Force, Cadenza 0.22.0). With playhead tiles
  (`"ph_"`) reporting by automate alone and the remaining UpdateDisplays held 100 ms from the first change: one restart in about
  two bars (Force, Cadenza 0.28.1, 100 frames), and on the MPC One the drawer opens and stays open while playing, restarting
  at most once a bar.
- `ECHO_GUARD_POLLED_ONLY`: Cadenza's bar-editor buttons (DONE, CANCEL, LOCK) are `"poll": false` list tiles that never light.
  The echo guard kept their second and later touches from acting until a poll reset it, and no poll comes (Force, Cadenza
  0.24.0 before its release fix). With the guard kept to polled tiles, every touch acts (Force; MPC One: LOCK and UNLOCK
  three times in a row, DONE and CANCEL each time).
- `OPTION_ANSWER_INDEX`: Cadenza answers every option param with its index, and its MIDI channel options are labelled
  "1".."16"; since #859 the answer "9" reads as the label "9", index 8, so channels and GATE read back wrong. With a numeric
  answer taken as the index first, a new instance shows channels 1, 2, 3 and GATE 100 % (Force, Cadenza 0.28.1; MPC One).
- `g_api` under `pthread_once`: two instances created on two threads at once share one engine table instead of racing on it; no
  visible effect in a device run.
- `NO_ENGINE_CHANGED`: leaves out the `mpc_engine_changed` hook, whose weak undefined reference does not link on Apple
  platforms (Mach-O), for an engine also built for macOS and iOS. Not tested here: no Apple build.
- Offline: `tools/test_port.sh` PASSED with Cadenza's `vst.json` (all five on; its engine's ALSA port needs the LeakSanitizer
  suppression Cadenza's own tests use, `leak:alsa_open`) and with `poc/steptest`, `poc/polltest` and `poc/selfset` (all off).
  `vst3_wrap.c` is unchanged: the options answer MPC's VST2 host.
- 2026-11-27, after review (offline only): `poc/wrapopts` turns all five on and `tools/host_test.c` checks each; with each
  option removed in turn, its check fails. Without `ECHO_GUARD_POLLED_ONLY`, one touch in three of an unpolled tile that
  never lights reaches the engine: the guard drops the others, in any port with such tiles. `ON_NO_UPDATE_PREFIX` must be
  a C string literal (`"\"ph_\""` in `vst.json`); the build now fails otherwise. The engine table is set under a mutex
  rather than `pthread_once`, so that a NULL from `mpc_engine()` is asked again at the next `VSTPluginMain`, as before;
  `poc/wrapopts` checks both.

## 2026-11-29: unpolled list tiles act at every touch by default, debounced on Gen2 only (offline only)
- `ECHO_GUARD_POLLED_ONLY` (#1223, opt-in) is now the default. Without it, a `"poll": false` list tile that never lights acted
  on one touch in three (`poc/wrapopts`, 2026-11-27): MPC reads it back as 0 and sends 1 at each touch, and the echo guard
  drops every 1 after the first until a poll resets it, which an unpolled tile never gets.
- The guard also absorbed the second press of one tap that a Gen2 MPC delivers as two presses (the section of 2026-10-30
  above, "one tap on a drawn button arrives as two presses 30-140 ms apart": a user's trace on one Live III, MPC OS 3.9.1,
  of the plugin manager's drawn keys, search button, BACK, CLEAR, HIDE and next-page arrow, eight presses 30, 50, 90, 90,
  100, 100, 110 and 140 ms apart at 10 ms resolution; the momentary params' debounce came from it). Taken out of the guard, an unpolled tile is debounced
  instead by `TILE_DEBOUNCE_MS`, set by architecture: **150 ms on aarch64 (Gen2)**, just above the longest doubled press
  seen, and **0 on armv7 (Gen1)**, where no doubled press has been seen (Cadenza runs its tiles and momentary params with
  no debounce on a Force, MPC OS 3.9.1, and an MPC One, MPC OS 3.10.1, repeated LOCK/UNLOCK taps alternating correctly).
  The first press always acts at once; a deliberate tap is lost only if it follows the last one within the window (people
  tap at 4 to 6 a second at their fastest, 170 to 250 ms apart: the finger-tapping test of the Halstead battery,
  https://en.wikipedia.org/wiki/Tapping_rate, and computerised norms for 1 519 adults, https://pubmed.ncbi.nlm.nih.gov/24175464/;
  so 150 ms keeps nearly all of them, where the momentary params' 250 ms does not).
- **The 150 ms margin rests on that one trace and may need adjusting**: eight samples from one device and one plugin say
  little about the longest interval; at 10 ms resolution the logged 140 ms may be up to about 150, so the window covers the
  worst case observed with almost no margin; and the trace is of drawn buttons and keys, not list tiles, which may not
  double at all. A doubled press later than 150 ms would act twice; a Gen2 owner's trace of a list tile would settle it. `"TILE_DEBOUNCE_MS"` in a
  port's `"defines"` changes it; `"debounce_ms"` on a tile overrides it there.
- Offline: `poc/wrapopts` (the option now by default, `TILE_DEBOUNCE_MS` set to Gen2's 150 so that the x86 test checks it)
  checks three touches 200 ms apart (three actions) and two presses 50 ms apart (one); with `"ECHO_GUARD_POLLED_ONLY": 0`
  the first fails, with `"TILE_DEBOUNCE_MS": 0` the second. The default resolves to 150 for aarch64 and 0 for armv7 and
  x86 (clang, preprocessed). `tools/test_port.sh` PASSED with `poc/steptest`, `polltest`, `selfset`, `chunktest`,
  `songpos` and Cadenza. Not on a device: a Gen2 run would confirm that list tiles see the doubled press, and its spread.
- 2026-11-30, after review (#1273): the 150 ms default is for aarch64 **Linux** only (`defined(__aarch64__) &&
  defined(__linux__)`): an Apple-silicon macOS build of the wrapper (a host test or a desktop build on a Mac) is aarch64
  too and would otherwise have taken Gen2's debounce. Resolved by clang, preprocessed: 150 for aarch64 Linux, 0 for
  aarch64 macOS, armv7 Linux and x86.

## 2026-11-30: display_rev no longer echoes host writes; DISPLAY_REV_MS (offline only)
- Reported on Griddler (#1256, MPC One, MPC OS 3.10.1): Q-Links flicked back on slow turns and values jumped on long ranges.
  Cause: `rev_scan` compared each param with `last_norm`, which only the scan itself updated. After a host write, the next
  changed `display_rev` (every 100 ms in a playing sequencer) reported the param again with the value the engine read, which
  for an engine that rounds (an integer range) differs from what the host sent, and in a slow turn trails it. Fix: after
  every host `setParameter`, `last_norm` takes the value as the engine now reads it (`rev_mark`), so the scan reports only
  what the engine changed by itself.
- `DISPLAY_REV_MS` (default 100, at least 10) sets the `display_rev` interval, for both the audio-thread scan and
  `DISPLAY_REV_THREAD`. Asked for on Griddler, whose LEDs lagged by up to 100 ms.
- Offline: `poc/revtest` (display_rev changes every block, integer values, `DISPLAY_REV_MS` 50). With the old wrapper, a
  slow turn of eight host writes was reported back twice; with the fix, never. An engine-driven change is still reported
  within one interval. `test_port.sh` PASSED with `uiprobe`, `wrapopts`, `steptest`, `polltest`, `selfset`, `chunktest`
  and `songpos`. With `DISPLAY_REV_THREAD` the scan runs on wall-clock time, so the x86 test only checks the echo there.
- **Device, 2026-12-01 (MPC One, MPC OS 3.10.1, Griddler, commit `817fe0b`, by the Griddler author):** the Q-Link and data
  wheel flick-back is gone and knobs move more smoothly. With `DISPLAY_REV_MS` 50 the LEDs are a little more responsive. The
  later review changes (atomics, VST3, and the nudge resync below) were checked offline only.
- 2026-12-01, after review (#1287): `vst3_wrap.c` gets both (a host write records the engine's read-back in `reported[]`;
  `DISPLAY_REV_MS` sets its poll); `tools/test_vst3.sh` passes with `revtest`, `uiprobe` and `selfset` (it has no echo check
  of its own). `last_norm` is read and written with `__atomic`, as the host's thread and the scan's both write it.
- 2026-12-01, the same device test: on 0-255 params with `nudge_pct`, a slow Q-Link sweep sometimes skipped numbers and the
  pointer moved in coarser steps. Cause, found offline: the wrapper moves such a param one step per tick, not to the value
  the host sent, and the scan's report had been what told MPC the real value; recording every host write as not-news
  dropped that report, so MPC's running value drifted from the plugin's. Fix: `rev_mark` records the engine's value only when
  it is within half a step of the host's (rounding); when the wrapper moved it further (a `nudge_pct` or `qlink_ticks`
  tick, an option settled from a drag), it records the host's value, so the next scan reports the real one. `poc/revtest`
  checks both (a direct set of 10.7 settles on 11, not reported; a tick of 1.85 from 11 moves to 12, reported once; the
  second fails on the previous commit). Offline only: not yet re-run on the device. VST3 needs no change: it moves no value
  per tick.
- Device retest of `f4a9359`, 2026-12-01 (MPC One, MPC OS 3.10.1, Griddler 1.0.11, by its author): slow sweeps of its 0-255
  params (`"display": "int"`, `"nudge_pct": 3`) still skip numbers. **Known limitation of `nudge_pct` on a short range:** it moves
  one step per Q-Link event while MPC moves its own value 1/128 of the range (about 2 counts on 0-255), so during a continuous
  sweep MPC runs ahead and the scan's report corrects it only once the knob stops. `nudge_pct` is for long lists (a bank list
  of up to 998 entries), and it is unchanged in this PR, because a larger step would make long lists skip entries again.
  **Correction, 2026-12-03:** the first advice here, to leave `nudge_pct` out of a short range, was wrong for a port that needs
  every value reachable with both the Q-Links and the wheel: a data wheel click is about 2.55 counts on 0-255, so without
  `nudge_pct` six clicks settle on 3 each and `test_port.sh` fails (Griddler's own run, offline). So on a short range the drift
  stays a known limitation of #1287; fixed by the 2026-12-03 and 2026-12-05 entries below (#1360).
  (Superseded 2026-12-05: leaving it out also lets the wheel skip counts, 2.55 a click; see "nudge_pct on a 0-255 range" below.)

## 2026-12-03: nudge_pct during a slow sweep (#1287 follow-up, offline only)

On a 0-255 param with `nudge_pct`, MPC's own value moves 1/128 of the range an event (about 2 counts) and the plugin one step, so MPC runs ahead.
`|pos - cur|` passed `tickmax` after a few events and the next one landed outright as a jump (Griddler, MPC One 3.10.1). `set_param_now` now keeps when
the host's last position arrived (`last_pos_ms`): within `NUDGE_GESTURE_MS` (300) of the previous event, once MPC is `tickmax` or more ahead, an event
is a tick by how far MPC moved since the previous one (`pos - last_pos`), in that direction, and still one step from the plugin's value. Closer than
`tickmax` the rule is unchanged (direction of `pos - cur`: MPC that sends the read-back plus a delta, which `steptest` models, has the wrong sign in
`pos - last_pos`). Nothing resets `last_pos` but time: a mid-turn report from `rev_scan` may or may not be taken by MPC, and either way works.
`poc/revtest` models the running value: 30 events of +1.99 move 30 steps (the old wrapper: 60, with six oversized steps), a reversal goes down one
step an event, a turn after idle starts from the plugin's value, a value clamped at the top does not move it down. Not run on a device.

## 2026-12-05: nudge_pct on a 0-255 range: a Q-Link event moves 2 counts, a wheel click 1 (#1360)

Device-tested on an MPC One, MPC OS 3.10.1, Griddler 1.1.0 test builds, 2026-12-04/05 (MAP X/Y, 0-255, `"display": "int"`, `"nudge_pct": 3`). A device log
(`pos`, `cur`, `last_pos` per event) showed that a Q-Link advances MPC's value by exactly 1/128 of the range per event (1.992 counts on 0-255), while a data
wheel click does not: it repeats the same value or steps 2.55 counts (155.55, 155.55, 155.55, 158.10, 158.10, 160.65). Leaving `nudge_pct` out lets the wheel skip counts
(2-3 at a time, which matters on a 25-node map that is interpolated between neighbours); keeping it makes both one step, and MPC then runs ahead during a sweep.
The wrapper now tells the two apart: an event whose MPC value moved 1/128 of the range since the previous one (within 2%) is a Q-Link, and two in a row
make a run; from the second one on, a Q-Link event moves `round(span / 128)` counts (2 on 0-255), the first of a run and every wheel click one. A wheel click
can land on that step by chance (about 2 from the previous value), which is why two in a row are needed. The 2-count step applies only to spans of 256 or less,
so a long bank list (up to 998) stays at one entry per event. `poc/revtest` and `tools/host_test.c` model MPC's running value on a 0-255 range: 30 events of
+1.99 move 1 + 1 + 28 x 2 = 58 steps, none bigger than two; a reversal steps down the same way; six wheel clicks of 2.55 counts move six; a long list stays
one step per event. Device-verified for the Q-Link and wheel counts (build 32: Q-Link smooth at 2 counts, wheel exactly 1 per click, touch drag works); the
knob still jiggles slightly on a Q-Link, because MPC keeps its own running value on whole-number params and re-reads the plugin's only at idle. On an option list
MPC adopts the plugin's read-back (no jiggle), but a 256-entry list stepped 2-3 on the wheel and the nudge there jumped every ~7 Q-Link events on a device,
so it was not taken further.

## 2026-12-07: mpc-store.sh without -t missed a VST2 Plugins folder on a mounted drive (device: MPC One+, MPC OS 3.10.1)
- An MPC One+ (Gen1) keeps its plugins in `/media/MPCDATA/VST2 Plugins` on an SSD; the internal drive (`/storage`, the same
  overlay as `/media/acvs-content`) has no `VST2 Plugins` folder. `mpc-store.sh install` with no `-t` looked for `VST2 Plugins` on
  the internal drives only, found none and fell back to `/storage/Synths`: 22 plugins were installed there, with their
  `.mpc-store` record, and 3.10.1's browser did not list them. The per-plugin `install.sh` was fixed for this on 2026-11-26
  (`drive_list`), but mpc-store passes its own `-t`, so the fix never applied to catalog installs.
- Fix (offline test; the device was repaired by hand with `-t "/media/MPCDATA/VST2 Plugins"`): `mpc-store.sh` now uses the same
  `drive_list` (internal drives first, then every mounted `/media/<drive>` except Akai's `az01-`/`acvs-` mounts), and on 3.10.1+ with
  no `VST2 Plugins` folder anywhere it warns instead of installing into a `Synths` folder silently.
- Three releases installed that way had no `plugin.json` (DroneXXL 0.1.0, MPC Multihead Echo 1.0.3, Clif Tape 0.2.0); written with
  `vst2_migrate.sh --json`.

## 2026-12-11: the Force runs MPC OS 3.10.1 (stale-claim correction; offline, from earlier entries and the code)
- The 2026-10-31 line "Force: no 3.10.1 image yet" was true for the 3.10.1.6 beta only. The Force has its own 3.10.1 images
  (3.10.1.8 pre-release and the final `Force-3.10.1-update.img`, `docs/MPC_MODES.md`), and its 3.10.1.12 `MPC` has the External
  Plugin Support switch (2026-11-11, `Enhancements.VST2Support`). Forces running 3.10.1.12 are in the 2026-11-25 and 2026-11-27 entries (device).
- **Not yet recorded:** a Force on 3.10.1 listing and loading a plugin from `<drive>/VST2 Plugins/`. Expected to work as on the MPCs
  (same switch, same key); record it here once tried.
- The desktop installer already treats a Force like an MPC (code read, not run on a Force): the Wi-Fi (SSH) install chooses
  `VST2 Plugins` from the `Enhancements.VST2Support` key in `MPC.settings`, not from the model (`tools/desktop/job.go`), and the setup
  guide gives a Force on 3.10.1 the same plan as an MPC (`tools/desktop/web/index.html`, `wzPlan`). Its README said the Force on
  3.10.1 was not supported; that line was stale and is corrected.
- So on 3.10.1 the Force can use the folder install too. The `MPC.settings` route (and the root installer) remains for MPC OS 2.x
  to 3.10.0, MockbaMod, the MPC Sample, and any device with External Plugin Support off.

## 2026-12-19: plugins from a vendor with an apostrophe failed to install (#1816; reported on an MPC Live Gen1, MPC OS 3.11.0; reproduced and fixed offline)
- Reported (third party, MPC Live Gen1, MPC OS 3.11.0, Plugin Manager VST 2.5.3, target `VST2 Plugins`): DISTRUCTION 0.2.3,
  FM1EXXL 0.1.13 and WEBSHRUB 0.1.8 (L'Cronx) stopped with `settings edit failed (entries: 0 by file, 1 by uid)` and rolled back.
- Cause (reproduced offline with `InstallerTest`): `release.py` wrote the folder name into `plugin-meta.xml`'s `file=` with
  `html.escape()`, so `L'Cronx` became `L&#x27;Cronx`. `install.sh` checks the edited `MPC.settings` with a plain-text
  `grep -c "file=\"$FILE\""`, which never matches the escaped form. `catalog_check.py` unescaped `file=` before comparing it, so it
  passed those zips.
- Fix: `release.py` writes the folder name as it is (an apostrophe is legal inside a double-quoted XML attribute) and refuses `&`,
  `<` and `"` in it (no catalog vendor has them); `catalog_check.py` compares the raw `file=`. Plugin Manager runs each zip's own
  `install.sh`, so zips already published stay broken until rebuilt; the catalog check now fails them, which drops those versions
  from the catalog (the builder reports a newest stable one as a problem).
- Zips already published stay broken (Plugin Manager runs each zip's own `install.sh`), so `catalog_build.py` now lists a repaired
  copy of them (offline): `catalog_check.repair_escaped_meta()` unescapes that one `file=` and its `SHA256SUMS` line, the workflow
  hosts the copy in the `repaired-zips` release, and the version carries `repaired` and a warning (docs/CATALOG.md). The repaired zip
  was installed offline with `InstallerTest`; not tried on a device.
- Not checked on a device: that MPC loads an entry whose `file=` has a plain `'`. An older release written that way (DINXXL 1.0.0)
  installs and is reported to work.

## 2026-12-19: follow-up to #1816: a folder name with `&` (Found & Lost, GreasyCratez; offline)
- After #1818 the first catalog build dropped Found & Lost v0.1.2 and v0.1.3 (#1831): their `file=` has `&amp;`, which my check
  rejected, and the repair deliberately skips `&`. The error was mine: "no vendor uses & < \"" was checked on author names, not plugin or
  folder names. Those zips could not install before either (`install.sh` grepped for a plain `&`; reproduced offline with `A&B`).
- Fix: `install.sh` also accepts the path with `& < > "` escaped (`FILE_X`), `release.py` writes exactly that form (an apostrophe stays
  plain), and `catalog_check.py` accepts it for a zip whose `install.sh` has `FILE_X`. Zips with `&amp;` and the older installer stay
  refused (they cannot install, and a repair would need a new `install.sh`); the author rebuilds with a current `release.py`.
- Same build (offline): #1818's repair listed 18 versions of 11 plugins, not the 3 in the report: every plugin with an apostrophe in its
  folder name released since `html.escape()` was added had the problem.

## 2026-12-23: desktop VST3 work found two wrapper bugs (offline only)
- `wrapper/vst3_abi.h` here has interface IDs and error codes in the Linux layout on Windows too, so a Windows bundle from this repo's
  `tools/build_vst3.sh` cannot load in a DAW. Fixed in mpc-vst-desktop, where the desktop build lives. Left as it is here because
  mpc-vst-desktop's `vst3host/` includes this header and swaps the IDs itself.
- An engine that answers an option parameter as a float ("2.0000", Maze Voice's Route) is read as option 0. `wrapper/vst2_wrap.c`
  `str_to_norm()` has this on devices; not changed, since it could not be tried on one. Fixed in mpc-vst-desktop's `vst3_wrap.c`.
- For that repo's SDK adapter: `mpc_engine_float()` in `wrapper/engine.h`; in vst.json a preset's `"program"` and `build.libs_windows`
  (`tools/gen_vst.py`), and `"adapter": "sdk"` beside `"params"` (`tools/params.py`). Device builds are the same as before.

## 2026-12-24: Addin Restore could preload the wrong `.so` of an addin (device, Live III, MPC OS 3.11.0; fixed in 1.3.1)
- Up to 1.3.0 Addin Restore preloaded the first `*.so` that `readdir` gave in `/data/mpc-addins/<name>/`. On ext4 that order comes from a hash
  seeded per filesystem, so an addin with two `.so` files could come back after a reboot with the wrong one on some units and be fine on others.
- Seen with MPC Sidekick, which shipped `panel.so` (its `ADDIN_SO`) and `bridge.so` (loaded by its controller script). On a Live III with a
  copy of the bridge whose name sorts first, 1.3.0 wrote the bridge into `LD_PRELOAD` and the addin never started. Probably also what a
  user saw on an MPC One G2 (jhirn/mpc-sidekick#1; not confirmed on that unit).
- Fix (1.3.1): the file `ADDIN_SO` in `addin.manifest` names, when it is there; otherwise the first `*.so`, as before. `ADDIN_BOOT` is read by
  the same code, so a comment after its value now works too.
- Checked on that Live III, same setup for both: a throwaway addin with `other.so` and `right.so` (the folder lists `other.so` first,
  `ADDIN_SO=right.so`), the `/run` drop-in and guard removed, MPC restarted. Installed 1.3.0: MPC loaded `other.so`. Installed 1.3.1: MPC
  loaded `right.so` (both read from the drop-in and `/proc/<pid>/maps`). The same addin after a real power-off
  with 1.3.1 installed: `right.so` again. **Not yet:** the armv7 build on a device.

## 2026-12-29: a skin `uiversion` above 0.1.0.0 makes MPC refuse the plugin (reports from users, MPC OS 3.11; check added offline)
- Jupe-6 1.0.1 shipped `<uiversion>0.1.0.1</uiversion>` in `version.xml`; users got "Please update MPC 3 Software" (mpc-vst-jupe6 #1, #3).
  1.0.2, the same files with `0.1.0.0`, was installed on a Live III (MPC OS 3.11.0.12) and works; the refusal was not reproduced there.
- `tools/catalog_check.py` now rejects a higher `uiversion` in a release zip or SDK zip (`tools/test_catalog.py`; run on the real 1.0.1 and
  1.0.2 zips). All 4,274 release zips of the 671 listed plugins were read the same day (`version.xml` only): 1.0.1 of Jupe-6 is the only
  one it refuses. `tools/release.py`'s own skins write no `uiversion`, so this only concerns SDK-built skins.
