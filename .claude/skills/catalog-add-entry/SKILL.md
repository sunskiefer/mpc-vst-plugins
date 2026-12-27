---
name: catalog-add-entry
description: Add a controller script, a launcher app, an alternative OS, a plugin or an add-in to the open-mpc/mpc-vst-plugins catalog - package it, pin the release, write the entry, run the checker and draft the PR. Use when someone wants to list something in the catalog or package an existing community project (for example the scripts in open-mpc/mpc-controllers) for it.
---

# Add an entry to the catalog

The how-to is `docs/ADDING_TO_THE_CATALOG.md`; the rules are `docs/CATALOG_SPEC.md`. Read the section for the kind first. If this skill and the docs
disagree, the docs win: say so.

## Pick the kind, then follow its steps
- Controller script (`.ini` + `.lua`) → `catalog/controllers.json`, package with `python3 tools/package_controller.py <folder> --version X.Y.Z --out dist`.
- Launcher app (`launcher.json` folder) → `catalog/device_apps.json` with `"kind": "tool"`.
- Alternative OS → `catalog/device_apps.json`, no `kind`; listed only.
- Controller script with a program or native library → `catalog/devices/<id>.json`, package with `python3 tools/release_devices.py` (`docs/ADDINS.md`,
  "Controller scripts with a program").
- Plugin / add-in / closed-source / companion app → the older paths named at the end of the doc.

## Steps for a community project (for example a script from `open-mpc/mpc-controllers`)
1. Read the project's own repo first (licence, what it needs, who the author is). Credit the author in `author`; their repo is `repo`. Do not rename or relicense.
2. Package it from a clean checkout of a tagged release, not a working tree: `package_controller.py` prints the sha256 and the entry skeleton. If the zip
   must change, change the project (a PR to their repo), not the zip by hand.
3. A release asset must exist at the URL in the entry **before** the catalog PR. Make the release in the project's repo only if the user says to.
4. A device report must be real: the entry's `tested` is who ran it, on which MPC OS and model, with which hardware. Never invent or copy one. If it has not
   been tested on a device, say so and stop before the entry goes in (it can be drafted but not merged).
5. Fill the entry with plain words (no marketing, no manufacturer branding). Leave `flags_reviewed` and `mpc_settings_reviewed` alone: a maintainer
   sets them. An app that changes values in `MPC.settings` sets `user_data.changes_stock_data` to `true` and lists each in `user_data.mpc_settings`.
6. Run `python3 tools/controllers_check.py` (or `device_apps_check.py`) and `cd tools && python3 -m unittest test_catalog`.

## Hard limits
- **Never push, open a PR, create a release or comment on GitHub** unless the user asks for that specific action in this session. Draft the PR text in chat.
- **Never publish to a fork or repo that is not the user's own** without asking; a PR to a contributor's repo is drafted, not sent.
- Never include the user's name, email or private paths in an entry or a PR.
- Do not set `flags_reviewed` or `mpc_settings_reviewed`, and do not add a `checksum` line to a controller script's `.ini`.
