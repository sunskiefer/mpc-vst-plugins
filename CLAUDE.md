# mpc-vst-plugins: agent guide

Native VST2 plugins for Akai MPC OS standalone devices (MPC Live/One/X/Key, Force), loaded by MPC's
built-in JUCE plugin host, with native MPC screen skins. Start here:

1. `docs/NOTES.md`: everything verified on hardware so far, plus open issues. Treat it as the source of
   truth, and add to it whenever you verify something new (with the date).
2. `docs/PORTING.md`: the checklist for porting an engine or app to a plugin. Emulator ports (firmware/DSP emulation): also
   `docs/EMULATOR_PORTS.md` (big.LITTLE pinning with `wrapper/fast_cores.h`, ring ahead of the host, measuring in MPC, PGO).
3. `docs/BENCH.md` (CPU check) and `docs/RELEASING.md` (release zip + installer) before shipping a port.
   `docs/ROADMAP.md`: repo features still to do. `docs/DESKTOP_VST3.md`: the same ports as a VST3 for a desktop DAW (local use; developed in the mpc-vst-desktop repo). `docs/COMMUNITY_SKINS.md`: design techniques from other people's ports. `docs/SKIN_3D.md`: realistic skins rendered in Blender, with reference plugins per feature. `docs/ADDINS.md`: addins (libraries MPC preloads) in the catalog. `docs/CATALOG_REVIEW.md`: the checklist for reviewing catalog PRs (skill `.claude/skills/catalog-review`). `docs/MPC_OS_REFERENCE.md`: a third-party
   map of MPC OS internals (boot, mounts, services, formats, protocols), unverified unless NOTES says so. `docs/AZ0X_SOURCE.md`: what inMusic's open-source release tells us (hardware per model, USB mux, `edisksd` mount defaults). `docs/MPC_SAMPLE.md`: brief for plugins on the MPC Sample. `docs/MPC_MODES.md`: MPC's `ModeID` table and the unused mode slots (offline analysis). `docs/CLOSED_SOURCE.md`: free closed-source plugins in Plugin Manager (catalog and website built, `catalog/closed/`; Plugin Manager part not yet).
4. `.claude/skills/mpc-vst-plugin/SKILL.md`: the build → skin → register → test workflow and gotchas.

Ground rules:
- Every port and release must be catalog-conformant (`mpc-plugin.json` via `release.py --repo --license`, `catalog_check.py --catalog`
  OK): see `docs/PORTING.md` section 5 and `docs/CATALOG.md`.
- Offline first: x86 host test (`tools/test_port.sh <vst.json>`, ASan) and an offline skin preview before anything goes
  to a device.
- The device is shared with the user's live setup. Ask before restarting MPC, back up `MPC.settings` before
  editing it (with MPC stopped), and stage files as `x.new` then `mv`.
- Never commit Akai's stock skin JSON or PNGs, or the Steinberg SDK. Describe formats instead; the VST2 ABI here is
  hand-written.
- Keep the repo device-generic: no private IPs, serials or firmware-mod-specific naming. Facts about
  mods go in NOTES.md only where they affect behaviour.
- Docs sync: a change that adds or alters a feature, tool, vst.json key, `defines` option, workflow or verified fact updates the docs
  it touches in the same PR (map in the skill's "Docs sync"; the PR template asks). Date new facts and say offline vs device. If
  none apply, write "no docs needed" in the PR. Before merging or finishing, list the recent PRs and check their docs for stale claims.
- Commit trailers per the session's instructions; one commit per concern.
