---
title: Plugin Manager
nav: Plugin Manager
order: 10
summary: How to use the Plugin Manager 3.0, the app for MPC OS 3.11 and later.
---

This is the manual for the **OpenMPC Plugin Manager 3.0**, which installs, updates and removes what is in the catalog on your MPC or Force. To put it on your MPC, use the [Install page](install.html). Quick answers are in the [FAQ](faq.html).

It needs **MPC OS 3.11 or later**. On 3.10.1 the last version is 2.6.1, a plugin on a track: see [MPC OS 3.10.1 and earlier](install.html#mpc-os-3-10-1-and-earlier).

**Moving from an older Manager on MPC OS 3.11:** open **Addins** in it and install **Plugin Manager 3** (if you have the **Plugin Manager App** add-in, it shows as an **Update**). MPC restarts once, then **Plugin Manager** is in the mode menu.

## What's new in 3.0

Plugin Manager 3.0 is an app with its own tile in the mode menu.

1. **Opens over MPC.** With the small display add-in, MPC keeps running while you browse.
2. **A new front page.** Instruments, Effects, MIDI, Addins, Apps and Controllers, with picks, trending and new plugins.
3. **Everything in one place.** Plugins, add-ins, launcher apps and controller scripts.
4. **Discover and Manage.** Discover shows what you don't have yet. Manage shows what is installed and what has an update.
5. **Easier to find things.** One filter sheet, grid or list view, and the data wheel moves between cards.
6. **Lighter and faster.** Bigger text, quicker screens and a much smaller download.

## Opening it
Open the mode menu, go to the page after the last page of modes, and tap **Plugin Manager**. It needs a network connection for the catalog. **EXIT** goes back to MPC.

| Tab | What it is for |
|---|---|
| **Discover** | What you do not have yet. |
| **Manage** | What is installed and what has an update. |
| **Locations** | The drives, and where new plugins go. |
| **Patches** | Changes to MPC itself, each confirmed on screen. |
| **Settings** | Theme, beta plugins, the web page server, MPC's image cache, About. |

## Finding plugins
The front page has the six kinds (Instruments, Effects, MIDI, Addins, Apps, Controllers), with rows of picks, trending and new plugins. Drag to scroll, or use the buttons at the right edge to move by a row, by a page, or to the top or bottom.

![The front page: the six kinds, then picks, trending and new plugins](img/pm3-home.webp)

- **Search** matches the name, the developer, the style and the tags.
- **Filters** opens a full page where you sort and narrow the list by type, style, tag, developer, open or closed source, and first letter.
- **Grid or List** changes how the cards are shown.

![The filter page](img/pm3-filters.webp)

**Tap a card** for its page: the picture, what it does, what is new, version, size, downloads, CPU and tags. Tap a tag to find similar plugins.

![A plugin's page with its Install button](img/pm3-details.webp)

Closed-source plugins are listed beside open ones with a **CLOSED SOURCE** badge, and ask for confirmation every time you install one.

## Installing, updating and removing
**Plugins and add-ins are queued.** Tap **INSTALL**, **UPDATE** or **REMOVE** on as many as you like, then **APPLY**. It shows what will be done and where, and MPC restarts once for all of it. If something fails, the plugin folder and MPC's settings are put back. If the power goes in the middle, the next start finishes or undoes that step.

> Save your project before you press APPLY. MPC restarts.

**Launcher apps and controller scripts** install and remove straight away. Controller scripts also need MPC's setting for unverified controller scripts.

**Manage** shows what is installed and what has an update. **UPDATE ALL** takes plugins, apps and controller scripts. A newer build you installed by hand is left alone.

![Manage: installed plugins, two with updates](img/pm3-manage.webp)

### Where plugins go
New installs go to the first usable drive, internal first. Choose another on **Locations**. Plugins go into a folder named **`VST2 Plugins`** on the drive, and **External Plugin Support** must be on (Menu → Preferences → Enhancements). Plugins you had from before MPC OS 3.10.1 show a **Move N plugins to VST2 Plugins** item on APPLY: it copies them with their ROMs, presets and settings, and deletes nothing.

### Plugins that need your own files
A plugin marked **Needs your own ROM** takes it on the [web page](#the-web-page), under **Your files**. The page checks each file against the plugin's rules and puts it in the folder the plugin looks in.

### A plugin you downloaded yourself
For a plugin that is not in the catalog, or a beta someone sent you: put its package zip (`…-mpc-armv7.zip` for Gen1 and Force, `…-mpc-aarch64.zip` for Gen2, not the "Source code" zip) in a folder called **`local-plugins`** next to your plugins' drive, for example `/nvme/local-plugins/`. Press **REFRESH** and it appears as a card marked **local zip**. This works with no network. Nothing vouches for a local zip, so compare its checksum with the page you got it from.

## Data wheel and buttons
With the display add-in, the wheel moves a highlight from card to card and pressing it opens the card. MENU, MAIN and the other buttons that change MPC's screen close the Manager.

## The web page
Switch on **Background server** in Settings, then open the address shown there (`http://<your MPC>:8790`) on a phone or computer on the same Wi-Fi. It shares the Manager's queue, and adds:

- **Updates and Installed** for this MPC, and the catalog's shelves with their screenshots.
- **Progress** while MPC applies your changes.
- **Your files:** upload ROMs for plugins that need them.
- **Locations** and **Patches**. A patch you ask for on the web page still needs a tap on the MPC to confirm it.
- **Works for me:** report that an installed plugin works on your MPC.

![The web page on a phone](img/310-web-page-phone.webp)

> The web page has no password: anyone on your network can use it while it is on. On a network you don't trust, turn **Background server** off.

## Settings

| Row | What it does |
|---|---|
| **Theme** | Light or dark. |
| **Beta plugins** | Shown or hidden in Discover. Plugins you have installed always show. |
| **Background server** | Keeps the web page on, started at boot. |
| **Image cache** | Shows how full MPC's skin cache is. When it fills up, parts of plugin screens draw black. **Clear** empties it on the next APPLY. |

## Removing the Manager
Run `sh <drive>/Launchers/plugin-manager/uninstall.sh` over SSH, then delete the folder. Deleting the folder alone leaves the display add-in installed.

## When something looks wrong
- **Plugin Manager is not in the mode menu:** check that **Enable Enhancements** is on and **Launchers** is ticked, and look on the page after the last page of modes. The drive with the `Launchers` folder must be in the MPC.
- **No plugins in MPC's plugin list:** External Plugin Support is off. Turn it on at Menu → Preferences → Enhancements.
- **A plugin shows no screen or a black screen:** use **Image cache → Clear** in Settings, then APPLY.
- **The web page doesn't open:** check that Background server is on and your phone is on the same Wi-Fi.
- **An apply failed:** the status line says which plugin and why, and the plugin and settings were put back. The logs are `manager.log` and `apply.log` in `/tmp/openmpc-pm/`.
- **The catalog won't load:** installed plugins and local zips still work offline. Press **REFRESH** to try again.

When you ask for help, give your MPC model, MPC OS version and the Manager version from About. Ask in the [Discord](https://discord.gg/sRRysZSgu3) or the [Facebook group](https://www.facebook.com/groups/openmpc), or open an issue on [the Plugin Manager's GitHub](https://github.com/open-mpc/plugin-manager/issues).

## More

See also: [Install](install.html) · [FAQ](faq.html) · [Catalog](index.html)
