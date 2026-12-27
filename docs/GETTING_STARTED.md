# Getting started

MPC OS 3.10.1 and later load third-party VST2 plugins from a folder named **`VST2 Plugins`** at the root of a drive: the internal drive,
an SD card or a USB drive. Each plugin is one folder inside it, `<Manufacturer> - VST - <Name>/`, with a `plugin.json`. Every
plugin in the [Open MPC catalog](https://open-mpc.github.io/) comes as such a folder.

## 1. Switch it on

1. **Preferences, Enhancements**: turn on **Enable Enhancements**, then **External Plugin Support**, and read the warning.
2. Wait a few seconds before restarting, so the setting is saved.

Works on Gen1 (Live, Live II, One, X, Key, and the Force) and Gen2 (Live III, One G2, Key G2, XL). The Force uses the Gen1 files.

## 2. Get plugins onto the MPC

**Easiest: the Plugin Manager** (MPC OS 3.11 or later). [Put it on your MPC](https://open-mpc.github.io/install.html) once: it is an app in
the mode menu that browses the catalog and installs, updates and removes. With **Background server** on in its Settings, the same works from
a phone or computer on your network, ROM uploads included. On 3.10.1 use
[2.6.1](https://github.com/open-mpc/plugin-manager/releases/tag/plugin-manager-g2-v2.6.1), the older Manager that runs on a track.

**A stick with plugins on it (no Wi-Fi).** In the [installer app](https://github.com/open-mpc/mpc-vst-plugins/releases/tag/desktop-v2.0.1),
open the **USB stick** tab, choose Gen1 or Gen2, tick the plugins you want, pick your USB stick or SD card and press **Download and write**.
Plugins that need your own ROM files ask for them there; each file is checked before it goes on the stick. Plug the stick into the MPC and
**restart MPC**.

**By hand.** Download a plugin's zip from the catalog (the Gen1 or Gen2 one), unzip it, and copy the folder inside
`portable/` (for example `sd88me - VST - Acid`) into `VST2 Plugins` on a drive. Restart MPC.

New plugins show in the plugin browser under **External VST Plugins** after MPC restarts (a rescan finds them, but the browser
updates at the next start).

## Already have plugins?

If you installed plugins on an earlier MPC OS (with the installer app, the Plugin Manager or a stick), they are registered in
`MPC.settings`, which 3.10.1 no longer lists in the plugin browser. Nothing is lost: the plugin folders and your ROMs are still on
the drive, and saved projects still load those plugins. To see them in the browser again, copy them into `VST2 Plugins`:

- **Plugin Manager:** open it with External Plugin Support on. It offers **Move N plugins to VST2 Plugins** (on its screen
  and on its web page); press **APPLY** (MPC restarts once).
- **Installer app:** connect over SSH (Developer mode starts it), then **MPC OS 3.10.1: move your plugins to VST2 Plugins**,
  **Check**, then **Move**.

Both copy each plugin folder with your files (ROMs, cartridges, presets) and never delete the old one or edit `MPC.settings`.
After the move, saved projects load the copy in `VST2 Plugins`.

## Good to know

- **MIDI generators and sequencers** (Maze Sequencer, Daemon, Acid…) still drive other tracks: pick the plugin's MIDI port as
  the other track's input (enable it in Preferences, MIDI, Enable Track first).
- **The web page** has no password: anyone on the same network can use it while it is on. Turn **Background server** off on a
  network you do not control.
- **Developer mode** (on 3.10.1) is not needed for any of this. It turns on SSH as root with no password. Switch it off when you are done on a network you do
  not control.
- Plugins are community software and run inside MPC: save often, and report problems on
  [Discord](https://discord.gg/sRRysZSgu3) or GitHub.
