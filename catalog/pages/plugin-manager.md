---
title: Plugin Manager
nav: Plugin Manager
order: 10
summary: How to use the Plugin Manager once it is installed - browsing, installing and updating, the web page, settings, thumbnails, drives, your own files, patches and fixing problems.
---

This is the manual for the **OpenMPC Plugin Manager**: the plugin that installs, updates and removes catalog plugins on your MPC or Force. To put it on your MPC in the first place, use the [Install page](install.html). Quick answers are in the [FAQ](faq.html).

## The idea in one minute
1. You **queue** changes (Install, Update, Remove) on the MPC's screen, on the web page, or both. Nothing happens yet.
2. You press **APPLY** and read the summary.
3. MPC **restarts once** and the changes are made while it is stopped. The new plugins are under **External VST Plugins**, grouped by maker.

If anything fails, the plugin folder and `MPC.settings` are put back as they were and the status line says why. Your projects and your own files are never touched by a removal.

> Save your project before you press APPLY. MPC restarts.

## Opening it
- **As a plugin:** add a Plugin track and choose **External VST Plugins → OpenMPC → Plugin Manager**. It needs a network connection for the catalog.
- **From MENU (the Plugin Manager app):** on MPC OS 3.10.1 and 3.11.0, Gen2 models, the optional **Plugin Manager app** adds a tile to MENU that opens the same screen full size, with no track needed. Install it from the Manager's own add-ins list; it also installs Addin Restore so it comes back after a reboot.
- **From a phone or computer:** the [web page](#the-web-page), below.

The strip at the top shows **ONLINE** or **OFFLINE** (the catalog) and a **storage readout** for the drive new plugins go to.

## Finding plugins
The Manager has three main tabs:

| Tab | What it lists |
|---|---|
| **Discover** | Catalog plugins you have not installed. |
| **Installed** | Everything installed, including plugins you copied by hand. |
| **Updates** | Installed plugins that have a newer catalog version, with a count. |

Each card shows a thumbnail, the version, a **Stable** or **Beta** badge, a *High CPU* warning when the catalog measured one, and **Tested: your device** when someone ran it on that hardware. Five cards fit a page; use the arrows at the bottom, or Q-Link 2.

![The details page of a plugin: version, size, downloads, CPU, where it was tested, tags and an Install button](img/pm-details.png)

**Tap a card** for its details page: what it does, what is new, size, downloads, CPU rating, and its tags. Tap a tag to find similar plugins.

### Search, filter and sort
Tap the search box for the on-screen keyboard. It matches the name, the developer, the style and the tags, and follows the current tab, filter and sort. **DONE** shows all the matches; the **×** clears it.

![The on-screen keyboard with a search for "reverb": the first matches above, "19 matches" below](img/pm-search.png)

- **Filter:** All, Instruments, Effects, Addins.
- **Source:** All, Open or Closed. Closed-source plugins are listed beside open ones with a **CLOSED SOURCE** badge, and ask for confirmation every time you install one.
- **Sort:** Updated, Newest, Most downloaded, Name.
- **A to Z:** a letter keeps only plugins whose name starts with it; `#` is digits and symbols.

**Q-Links:** on the plugin list, **Q-Link 1** moves a selection over the cards (two ticks per card) and **Q-Link 2** turns pages. The data wheel is not wired up yet.

## Installing, updating and removing
- **INSTALL** on a card (or on its details page) queues it. Queue as many as you like.
- **UPDATE** queues an update; **UPDATE ALL** queues every one on the Updates tab. An update is only offered when the catalog's version is newer than yours, so a newer build you installed by hand is left alone.
- **REINSTALL** and **REMOVE** are in the card's **⋮** menu.
- A queued item shows on its card and in the APPLY summary.
- **APPLY** (bottom right) shows exactly what will be done and where, then restarts MPC. Updates stay where the plugin already is.

When APPLY finishes and MPC is back, the status line reports the result, for example *Last apply: 2 done*. While MPC is stopped, its screen shows the step in progress ("Installing …, step 2 of 5") instead of going dark; don't switch the MPC off then. If the power does go, the next start finishes or undoes that step.

### Where plugins go
New installs go to the first usable drive, internal first. If more than one can take plugins (the internal drive and an SD card or USB stick, say), the readout at the top right shows the drive's name and a ▾. Tap it for **INSTALL TO**, with each drive's free space. The restart prompt also has a **CHANGE** button, and the place you confirm is remembered for next time.

![The restart prompt: "Install to" a drive, with a CHANGE button](img/pm-install-location.png)

On MPC OS 3.10.1 and later, plugins go into a folder named **`VST2 Plugins`** on the drive (the only folder 3.10.1 lists), and **External Plugin Support** must be on (Menu → Preferences → Enhancements). Plugins you had from before 3.10.1 show a single **Move N plugins to VST2 Plugins** item on APPLY: it copies them with their ROMs, presets and settings, and deletes nothing.

If a drive is full, a removal is never refused for lack of room (it is how you make room), and the banner says **Drive full** in plain words.

### Plugins that need your own files
A plugin marked **Needs your own ROM** has a **Your files** button on the [web page](#the-web-page). Upload the ROM there: the page checks each file against the plugin's rules and puts it in the folder the plugin looks in.

### A plugin you downloaded yourself
For a plugin that is not in the catalog, or a beta someone sent you: put its package zip (`…-mpc-armv7.zip` for Gen1 and Force, `…-mpc-aarch64.zip` for Gen2, not the "Source code" zip) in a folder called **`local-plugins`** next to your plugins' drive, for example `/nvme/local-plugins/`. Reopen the Manager or press REFRESH, and it appears as a card marked **local zip**, with its own checksum shown. Install it as usual. This works with no network. Nothing vouches for a local zip, so compare the checksum with the page you got it from.

## The web page
While the Plugin Manager is on a track, it serves a web page on your network. Its address is at the bottom of the plugin list ("On your phone or computer: `http://…:8790`") and on the **SETTINGS** tab. Open it on any phone or computer on the same Wi-Fi.

![The Plugin Manager's status line on the MPC, with the web address under the plugin count](img/310-manager-address-line.png)

The page is a bigger view of the same Manager and **shares its queue**: what you queue on the page appears on the MPC and the other way round, and APPLY on either runs the same apply. It also adds:

- **Discover, Installed and Updates**, with the same search, type sections, style filter and sort, and a **Source** filter for closed-source plugins.
- **Screenshots, badges, downloads** and a details view on each card, read straight from the catalog site, so the pictures are always the latest.
- **Progress:** download progress, the step MPC is on during an apply, and "Last apply: N done" when MPC is back, without refreshing.
- **Sync:** re-checks the catalog without a restart. Use it to see plugins released since you started.
- **Your files:** upload ROMs for plugins that need them.
- **Locations:** the drives MPC lists, and drives it does not list yet. **MAKE DEFAULT** chooses where new plugins go; **REGISTER** adds a drive's `Synths` folder to the list (queued, written by APPLY).
- **Patches:** **CHECK** shows a patch's state. **APPLY / UNDO** only *ask*; you confirm with one tap on the MPC's PATCHES page, so nothing on the network can change the MPC by itself.
- **Works for me:** an installed plugin's card links to the catalog with the plugin, its version and your MPC filled in, so you can report that it works.
- **Light or dark:** it follows your browser until you press the **Theme** button, then remembers your choice.
- **Turn External Plugin Support back on:** if it is off, MPC lists no plugins. The page says so and offers **Turn on**, which APPLY does first.

![The Plugin Manager's web page on a phone: Discover, Installed and Updates tabs over the catalog cards](img/310-web-page-phone.webp)

> The web page has no password: anyone on your network can use it while it is on. Other web sites open in your browser cannot control it, and each change needs the page's own header. On a network you don't trust, turn it off in SETTINGS.

### Always on: the background server
Normally the page is served only while the Plugin Manager is on a track. Switch on **Background Server** in SETTINGS and it runs whenever the MPC is powered on, with no track and no plugin loaded, so you can install from your phone at any time. Turn it off and the daemon and its boot hook are removed. If the Plugin Manager app is installed, the app runs the server instead and SETTINGS says so.

## Settings
Open the **SETTINGS** tab (along the bottom, next to PLUGINS, LOCATIONS, PATCHES and ABOUT). Each row has a button on the right.

| Row | What it does |
|---|---|
| **THEME** | Light or dark. MPC keeps skins in memory, so a change shows after the next restart. The choice survives restarts and the Manager's own updates. |
| **BETA PLUGINS** | **Shown** or **Hidden**. Hidden removes beta releases from Discover. Plugins you have installed always show. |
| **WEB PAGE** | **On** or **Off**: serve the page while the plugin is loaded. The address is shown beside it. Takes effect at the next restart. |
| **BACKGROUND SERVER** | Keep the web page on all the time, started at boot. See above. |
| **IMAGE CACHE** | Shows how full MPC's skin cache is. When it fills up, parts of skins draw black. **Clear** empties it at the next APPLY (it can only be emptied while MPC is stopped). |
| **THUMBNAILS** | Pictures for plugins added to the catalog since this release. See below. |

The other bottom tabs:
- **LOCATIONS:** one card per drive: what it is, free space, whether MPC lists it and whether plugins can go there, with **MAKE DEFAULT**, **REGISTER** and **RESCAN**.
- **PATCHES:** device patches from the catalog, such as the 16-pad drum layout. APPLY and UNDO ask first, and tell you when MPC will restart.
- **ABOUT:** the running version, this MPC's model, CPU type and MPC OS, and whether the catalog is online.

## Thumbnails
Card pictures are baked into the Plugin Manager's skin when a release is built, because MPC reads a skin's pictures from files, not from the internet. A plugin added to the catalog *after* your version was released would show its **initials** instead of a picture.

To fix that without waiting for a release, the catalog publishes a **thumbnail pack** every week. In **SETTINGS → THUMBNAILS**:
1. The row says how many are waiting (**52 NEW**), **UPDATED**, **UP TO DATE** or **OFFLINE**.
2. Press **GET** (or **Get** on the web page). The row changes to *on APPLY*.
3. Press **APPLY**. The pictures are put into the Plugin Manager's skins while MPC is stopped, and show after the restart, in the plugin and in the Plugin Manager app. Each skin is checked whole first and kept as it was if anything doesn't match.

The web page always shows the catalog's live pictures and needs no pack. Only *new* plugins get a picture this way: a changed screenshot for an existing one waits for the next release.

## When something looks wrong
- **No plugins in the MPC's list at all (3.10.1+):** External Plugin Support is off. Turn it on at Menu → Preferences → Enhancements, or use **Turn on** on the web page.
- **A plugin shows no screen or a black screen:** MPC's image cache may be full. Use **IMAGE CACHE → Clear** in SETTINGS and APPLY.
- **A red banner says nothing can take plugins:** the Manager lists every drive and the reason each was refused in `/tmp/openmpc-pm/device.txt`.
- **The web page doesn't open:** check the address on the status line and that your phone is on the same Wi-Fi. It is served only while the Plugin Manager is on a track, unless Background Server is on. After APPLY restarts MPC it returns when the project reopens.
- **An apply failed:** the status line says which plugin and why, and the plugin and settings were put back. The logs are `manager.log` and `apply.sh`'s `apply.log` in `/tmp/openmpc-pm/`.
- **The catalog won't load:** the Manager retries by itself; the installed list and local zips still work offline. Press **Sync** on the web page to try now.

When you ask for help, give your MPC model, MPC OS version and the Manager version from ABOUT, and attach `device.txt`. Ask in the community or open an issue on [the Plugin Manager's GitHub](https://github.com/open-mpc/plugin-manager/issues).

See also: [Install](install.html) · [FAQ](faq.html) · [Catalog](index.html)
