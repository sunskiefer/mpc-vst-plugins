## What and why

## Checks
- [ ] Offline first: `tools/test_port.sh <vst.json>` (x86, ASan) and/or `python3 tools/test_catalog.py`; skin changes previewed offline
- [ ] Device-verified, or marked "offline only" here and in NOTES (device, MPC OS version, date)
- [ ] Catalog-conformant if it is a port or release (`catalog_check.py --catalog` OK)
- [ ] New or changed catalog entry or skin: no manufacturer names or logos in the skin art, screenshot or plugin name (descriptive "X-style" in summary/tags is fine)
- [ ] New catalog entry: it starts as Listed (or Experimental if untested bulk work); add a `tested.json` entry in the plugin repo, with device and MPC OS version, to be Verified
- [ ] New or changed catalog entry: `style` from `catalog/styles.json` and 2 to 8 `tags` from `catalog/tags.json` that describe it (a new tag added to its group there)
- [ ] New or changed catalog entry: opened from a topic branch (not your fork's `main`), one entry per PR, with the `catalog_check.py --catalog` output and each release zip's SHA-256 pasted under "What and why", and a `screenshot` URL pinned to a tag or commit
- [ ] Docs synced (map in `.claude/skills/mpc-vst-plugin/SKILL.md`, "Docs sync"): NOTES / PORTING / RELEASING / README / ROADMAP / SKILL / docstrings, or "no docs needed: <why>"
- [ ] Repo stays device-generic (no IPs, serials, Akai stock skin files or Steinberg SDK)
