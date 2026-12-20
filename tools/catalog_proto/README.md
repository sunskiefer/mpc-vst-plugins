# Catalog site prototype (v2 browse model)

A working prototype of the catalog site rebuilt around one browse model: shelves (Instruments, Effects, MIDI,
Addins, and Sounds, Controllers and Apps for MPC OS 3.11 content), then styles, then entries or collections.
First built offline from the published catalog on 2026-12-19. Since 2026-12-19 the nightly build makes it too, at `/v2/` (`tools/catalog_browse.py`, docs/CATALOG.md "Catalog v2 site"); `--main` makes it the main site (classic layout at `classic.html`; see CATALOG.md).

What it shows: pad-style shelves, style tiles with counts, one dropdown filter bar (kind, style, tags, developer,
quality, source) with live counts, sorts including Trending, Most liked and Shuffle of the day, author spreading
(no more than two cards in a row from one developer), collections folded into one card, an evidence strip on every
card (device tests, Works for me, likes, last update, CPU, downloads), formatted release notes, and plugin,
developer, collection and starter-pack pages. Bookmarks, follows, likes and saved filters are kept in the browser.

## Build (by hand)

The nightly build does this with `python3 tools/catalog_browse.py`, which also downloads the screenshots and counts.

```bash
mkdir -p data shots
curl -sS -o data/catalog.json https://open-mpc.github.io/catalog.json
curl -sS -o data/catalog-closed.json https://open-mpc.github.io/catalog-closed.json
curl -sS -o data/counts.json https://openmpc-signals.open-mpc.workers.dev/api/counts   # optional
# download each plugin's screenshot into shots/<id>, then:
python3 build.py data shots out && cp index.html app.js app.css out/
```

`build.py` writes `out/browse.json` (the compact "browse index" the overhaul plan proposes for the site, the Plugin
Manager's web page and the MPC screen) and packs screenshots into `out/sheets/s<N>.jpg`. `out/` is generated and
not committed. Serve `out/` with any static server (`python3 -m http.server`).
