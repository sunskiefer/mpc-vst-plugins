/* Install page guide: the desktop installer's questions (model, MPC OS), then the steps for this MPC with the download it needs.
   Runs only on a page with the guide block (catalog_md "::: guide"). Everything it says is also in the page below it. */
(function () {
  var root = document.getElementById("guide");
  if (!root) return;
  var REL = "https://github.com/open-mpc/mpc-vst-plugins/releases";
  var PM = "https://github.com/open-mpc/plugin-manager/releases/download/plugin-manager-g2-v2.3.1/OpenMPC-Plugin-Manager-2.3.1-";
  var PMSDK = "https://github.com/open-mpc/plugin-manager/releases/download/plugin-manager-g2-v2.3.1/Plugin-Manager-G2-2.3.1-mpc-sdk.zip";   /* one zip for every MPC on MPC OS 3.10.1+; used when the site publishes it (dl/downloads.json "pm-sdk") */
  var HERE = "on your computer", MPC = "on the MPC";
  var GROUPS = [["Gen1", 1, ["MPC Live / Live II", "MPC One / One+", "MPC X / X SE", "MPC Key 61 / Key 37", "Akai Force"]],
                ["Gen2", 2, ["MPC Live III", "MPC One G2", "MPC Key G2", "MPC XL"]]];
  var S = {}, hist = [];

  function el(tag, cls, text) { var e = document.createElement(tag); if (cls) e.className = cls; if (text) e.textContent = text; return e; }
  function link(text, href, cls) { var a = el("a", cls, text); a.href = href; return a; }
  function opt(title, sub, fn) {
    var b = el("button", "gopt"); b.type = "button";
    var s = el("span"); s.appendChild(el("b", null, title)); if (sub) s.appendChild(el("small", null, sub));
    b.appendChild(s); b.onclick = function () { hist.push(JSON.stringify(S)); fn(); draw(); }; return b;
  }
  function computer() {
    var u = navigator.userAgent;
    if (/Windows/.test(u)) return ["Windows", "-windows.zip"];
    if (/Mac OS X/.test(u)) return ["Mac", "-mac-apple-silicon.tar.gz (Apple chip) or -mac-intel.tar.gz (Intel)"];
    if (/Linux/.test(u) && !/Android/.test(u)) return ["Linux", "-linux.tar.gz"];
    return null;
  }
  function parts(li, p) { (typeof p === "string" ? [p] : p).forEach(function (x) { li.appendChild(typeof x === "string" ? document.createTextNode(x) : x); }); }
  function plan(list) {   /* [[text or parts, where, what happens next], ...] as the installer's numbered steps */
    var ol = el("ol", "gplan");
    list.forEach(function (s) { var li = el("li"), sp = el("span"); parts(sp, s[0]); if (s[2]) sp.appendChild(el("em", "gthen", s[2])); li.appendChild(sp); if (s[1]) li.appendChild(el("small", null, s[1])); ol.appendChild(li); });
    return ol;
  }
  function card(step, of, q, sub) {
    var c = el("section", "gcard"), dots = el("div", "gdots");
    for (var i = 1; i <= of; i++) dots.appendChild(el("i", i <= step ? "on" : null));
    c.appendChild(dots); c.appendChild(el("h2", "gq", q)); if (sub) c.appendChild(el("p", "gsub", sub));
    return c;
  }
  function nav(c) {
    var n = el("div", "gnav");
    if (hist.length) { var b = el("button", "gback", "Back"); b.type = "button"; b.onclick = function () { S = JSON.parse(hist.pop()); draw(); }; n.appendChild(b); }
    if (S.model) n.appendChild(el("span", "gfor", S.model + (S.os ? " · MPC OS " + (S.os === "new" ? "3.10.1 or later" : S.os === "2x" ? "2.x" : "3.0 to 3.9.1") : "")));
    c.appendChild(n);
  }
  function installer(c, why) {
    var b = el("div", "gdl"), k = computer();
    b.appendChild(link("Download the desktop installer app", REL + "/latest", "gbtn"));
    var p = el("p", "gsub", why + " " + (k ? "For " + k[0] + ", get the file ending in " + k[1] + ". " : "") + "Unpack it and double-click mpc-installer. ");
    p.appendChild(link("How to start it", "#the-desktop-installer-app")); b.appendChild(p); c.appendChild(b);
  }

  var EASY = /*EASY_PIN*/null;
  var DL = null;   /* dl/downloads.json: the files this site publishes (tools/site_downloads.py); none on a local preview */
  /* The write box: with a file on this site, one button (choose the drive; the page downloads and writes). Otherwise, or as a
     fallback, choose a zip you downloaded, then the drive. run(file, root, progress) resolves to the message to show. */
  function writer(c, title, dl, zipName, hint, run) {
    var box = el("div", "gwrite");
    box.appendChild(el("b", null, title));
    if (typeof DriveWrite === "undefined" || !DriveWrite.supported()) {
      var brave = navigator.brave && typeof navigator.brave.isBrave === "function";
      var m = el("p", "gsub", brave ? "Brave turns this off. To use it, open " : "Writing from this page needs Chrome or Edge on a computer. Use one of the ways below instead.");
      if (brave) { m.appendChild(el("code", null, "brave://flags/#file-system-access-api")); m.appendChild(document.createTextNode(", set it to Enabled and relaunch Brave. Or use one of the ways below.")); }
      box.appendChild(m);
      c.appendChild(box); return;
    }
    var st = el("p", "gstatus");
    function go(getFile, btns) {
      DriveWrite.pick().then(function (root) {
        btns.forEach(function (b) { b.disabled = true; });
        st.className = "gstatus"; st.textContent = "Getting the files…";
        return getFile(function (d, n) { st.textContent = "Downloading: " + Math.round(d / 1048576) + (n ? " of " + Math.round(n / 1048576) : "") + " MB"; }).then(function (file) {
          st.textContent = "Writing to " + root.name + "…";
          return run(file, root, function (d, n) { st.textContent = "Writing to " + root.name + ": " + d + " of " + n + " files"; });
        }).then(function (msg) { st.className = "gstatus ok"; st.textContent = msg + " Eject the drive before you unplug it."; });
      }).catch(function (e) {
        if (e && e.name === "AbortError") return;
        st.className = "gstatus bad"; st.textContent = (e && e.message) || String(e);
      }).then(function () { btns.forEach(function (b) { b.disabled = b.dataset.need === "file" && !f; }); });
    }
    var f = null, row = el("div", "gwrow"), all = [];
    box.appendChild(el("p", "gsub", hint));
    if (dl) {
      var one = el("button", "gbtn", "Choose the drive and write"); one.type = "button"; all.push(one);
      one.onclick = function () { go(function (p) { return DriveWrite.download(dl.path, p); }, all); };
      row.appendChild(one); box.appendChild(row);
    }
    var inp = el("input"); inp.type = "file"; inp.accept = ".zip"; inp.hidden = true;
    var pz = el("button", "gback", "1. Choose the downloaded " + zipName), pd = el("button", dl ? "gback" : "gbtn", "2. Choose the drive and write");
    pz.type = pd.type = "button"; pd.disabled = true; pd.dataset.need = "file"; all.push(pd);
    inp.onchange = function () { f = inp.files[0] || null; pd.disabled = !f; st.className = "gstatus"; st.textContent = f ? "Zip: " + f.name : ""; };
    pz.onclick = function () { inp.click(); };
    pd.onclick = function () { go(function () { return Promise.resolve(f); }, all); };
    var r2 = el("div", "gwrow"); r2.appendChild(pz); r2.appendChild(pd); r2.appendChild(inp);
    if (dl) { var fb = el("details", "gothers"); fb.appendChild(el("summary", null, "Or use a zip you downloaded")); fb.appendChild(r2); box.appendChild(fb); }
    else box.appendChild(r2);
    box.appendChild(st); c.appendChild(box);
  }

  function draw() {
    root.textContent = "";
    var c;
    if (!S.model) {
      c = card(1, 3, "Which MPC do you have?", "A couple of questions, then the steps for your MPC.");
      GROUPS.forEach(function (g) {
        c.appendChild(el("div", "ggrp", g[0]));
        var m = el("div", "gmodels");
        g[2].forEach(function (name) { m.appendChild(opt(name, "", function () { S.model = name; S.gen = g[1]; S.force = /Force/.test(name); })); });
        c.appendChild(m);
      });
    } else if (!S.os) {
      c = card(2, 3, "Which MPC OS is on it?", "On the MPC: Menu > Preferences > Info shows the version.");
      var o = el("div", "gopts");
      o.appendChild(opt("3.10.1 or later", "Preferences has an Enhancements page", function () { S.os = "new"; }));
      o.appendChild(opt("3.0 to 3.9.1", "", function () { S.os = "old"; }));
      o.appendChild(opt("2.x", "", function () { S.os = "2x"; }));
      c.appendChild(o);
    } else if (S.os === "2x") {
      c = card(3, 3, "MPC OS 2.x: install over SSH", "The Plugin Manager and its stick need MPC OS 3.x. On 2.x you install plugins over SSH (root SSH access to the MPC).");
      c.appendChild(plan([["In the catalog, pick plugins whose card says MPC OS: 2.x and 3.x", HERE, "Plugins made only for 3.x don't show their screen on 2.x."],
        ["Install them with the desktop installer app over Wi-Fi: choose 2.x, then Connect with the MPC's IP address and pick plugins", HERE, "It warns you before installing a plugin made only for 3.x. MPC restarts once."]]));
      installer(c, "The desktop installer app installs over SSH.");
      var x2 = el("p", "gsub", "Or update the MPC to MPC OS 3.x first, or install by hand: ");
      x2.appendChild(link("MPC OS 2.x", "#mpc-os-2-x")); c.appendChild(x2);
    } else if (S.os === "new") {
      var g = S.gen === 2 ? "Gen2" : "Gen1";
      c = card(3, 3, "Put the Plugin Manager on your MPC", "Once it is on a track, you install everything else from its screen, or from your phone or computer.");
      c.appendChild(plan([["Menu > Preferences > Enhancements: tick Enable Enhancements and External Plugin Support, accept the warning, wait a few seconds, then restart", MPC, "MPC now looks for plugins in folders called VST2 Plugins."],
        [["Download ", (DL && DL["pm-sdk"]) ? link("Plugin-Manager-G2-2.3.1-mpc-sdk.zip", PMSDK) : link("OpenMPC-Plugin-Manager-2.3.1-" + g + ".zip", PM + g + ".zip"), " and unzip it", " (or let this page write it for you, below)"], HERE, "You get one folder, OpenMPC - VST - Plugin Manager."],
        ["Copy that whole folder into a VST2 Plugins folder on the MPC. Pick a way below", HERE, "MPC lists it in its plugin browser. On a stick or card that is as soon as you plug it in."],
        ["Press Menu, add a new Plugin track, tap its plugin slot and browse to External VST Plugins > OpenMPC > Plugin Manager", MPC, "Its screen lists the catalog. Install from there, or open the web address on its status line on your phone or computer (same Wi-Fi)."]]));
      var pdl = DL && (DL["pm-sdk"] || DL["pm-gen" + S.gen]);   /* the SDK zip holds both builds; else this generation's folder zip */
      writer(c, "Write it to a USB stick from this page (Chrome or Edge)", pdl, "Plugin Manager zip",
        "Plug in a USB stick or SD card, or connect the MPC in Controller Mode, then choose that drive. This page puts the folder in VST2 Plugins on it.",
        function (file, root, prog) { return DriveWrite.folderZip(file, root, prog, file.fromSite ? pdl.sha256 : null).then(function (folder) {
          return "Done: VST2 Plugins/" + folder + " is on " + root.name + ". Plug it into the MPC (no restart needed; it shows up within a few seconds), or after Controller Mode tap Standalone. Then do step 4."; }); });
      c.appendChild(el("p", "gsub", "Or copy it yourself:"));
      [["Over Wi-Fi", "Developer mode on", [["Turn on Developer mode and note the MPC's IP address", MPC, "Your computer can now open the MPC's files over Wi-Fi."],
          ["Connect with a file app (WinSCP, Cyberduck, FileZilla) as root, no password", HERE],
          [["Copy the folder into ", el("code", null, S.gen === 2 ? "/nvme/VST2 Plugins/" : "/sdcard/VST2 Plugins/"), ", then restart the MPC"], HERE, "After the restart, MPC lists the Plugin Manager in its plugin browser."]], "#a-over-wi-fi-developer-mode"],
       ["With a USB cable", "Controller Mode", /Live III|XL/.test(S.model) ? [   /* only these mount their internal drives (Akai's support articles) */
          ["Connect the MPC to your computer with a USB cable", MPC],
          ["Menu, the computer icon: Controller Mode", MPC, "Two drives appear on your computer: MPC User (the MPC's internal drive) and MPC Content. On Windows they appear only once Akai's MPC USB driver is installed (from akaipro.com)."],
          ["Copy the folder into VST2 Plugins on the MPC User drive, eject it, then tap Standalone on the MPC and confirm", HERE, "If the Plugin Manager isn't in the plugin browser yet, restart the MPC: the internal drive is read at start-up."]]
        : [["Put an SD card or USB drive in the MPC and connect the MPC to your computer", MPC, "This MPC's internal drive doesn't show on a computer, only a card or drive in it."],
          ["Menu, the computer icon: Controller Mode", MPC, "The card or drive appears on your computer like a USB stick."],
          ["Copy the folder into VST2 Plugins on it, eject it, then tap Standalone on the MPC and confirm", HERE, "MPC finds the Plugin Manager on it. Leave the card or drive in."]], "#b-with-a-usb-cable-controller-mode"],
       ["With a USB stick or SD card", "", [["Make a folder called VST2 Plugins on the stick or card and copy the folder into it", HERE],
          ["Plug it into the MPC", MPC, "No restart needed: the Plugin Manager shows up in the plugin browser within a few seconds. Leave it in: the plugin runs from there. Don't unplug it while a track uses the Plugin Manager: the plugin stops and its screen goes black until you plug it back in."]], "#c-with-a-usb-stick-or-sd-card"]].forEach(function (w) {
        var d = el("details", "gway"), s = el("summary"); s.appendChild(el("b", null, w[0])); if (w[1]) s.appendChild(el("small", null, " (" + w[1] + ")"));
        d.appendChild(s); d.appendChild(plan(w[2]));
        var m = el("p", "gsub"); m.appendChild(link("More detail", w[3])); d.appendChild(m); c.appendChild(d);
      });
      if (S.gen === 2) {   /* the Plugin Manager App: the same Manager as a MENU tile, no track (a catalog addin, Gen2 only for now) */
        var ap = el("details", "gothers"); ap.appendChild(el("summary", null, "Want it as an app in MENU instead of a plugin on a track?"));
        ap.appendChild(el("p", "gsub", "The Plugin Manager App is the same Manager as a Plugin Manager tile in MENU, full screen, with no track needed. It is an add-in that patches MPC while it loads (it checks the exact MPC build first and changes nothing on any other), so it is a bigger step than the plugin, which changes nothing in MPC OS."));
        ap.appendChild(plan([["First do the steps above, so the Plugin Manager plugin is on a track", MPC],
          ["In the Plugin Manager's list, set the filter to ADDINS and install Plugin Manager App", MPC, "It also installs Addin Restore, so the app comes back after a restart. MPC restarts once."],
          ["Press Menu and tap the Plugin Manager tile", MPC, "To remove the app, use REMOVE on its card. Not yet available for Gen1 MPCs and the Force."]]));
        c.appendChild(ap);
      }
      var a = el("details", "gothers"); a.appendChild(el("summary", null, "Rather use the desktop app?"));
      installer(a, "It can write the stick for you, or install over Wi-Fi with Developer mode."); c.appendChild(a);
    } else {
      c = card(3, 3, "Plugin Manager stick", "A stick that installs the Plugin Manager: you confirm one prompt and MPC restarts with it.");
      if (EASY) {
        if (!(DL && DL["pm-stick"])) { var dl = el("div", "gdl"); dl.appendChild(link("Download the Plugin Manager stick zip (" + EASY.version + ")", EASY.url, "gbtn")); c.appendChild(dl); }
        writer(c, "Write the stick from this page (Chrome or Edge)", DL && DL["pm-stick"], "stick zip", "Use an empty, freshly formatted USB stick, then choose it.",
          function (file, root, prog) { return DriveWrite.stickZip(file, root, EASY, prog).then(function (n) { return "Done: the stick is ready (" + n + " files). Now do step 1 below."; }); });
        c.appendChild(plan([["Save your project, plug the stick into the MPC and choose Open on the prompt", MPC, "The stick installs the Plugin Manager and MPC restarts by itself. You can then unplug the stick."],
          ["Create a new Plugin track, tap its plugin slot and choose OpenMPC Plugin Manager from the plugin list", MPC, "Its screen lists the catalog. Install from there, or open the web address on its status line on your phone or computer (same Wi-Fi)."]]));
        var o2 = el("details", "gothers"); o2.appendChild(el("summary", null, "Other browser, or rather use the desktop app?"));
        installer(o2, "The desktop installer app makes the same stick."); c.appendChild(o2);
      }
      else installer(c, "On 3.9.1 or earlier the desktop installer app makes the stick.");
      if (!EASY) c.appendChild(plan([["Start the app, choose 3.9.1 or earlier and follow it to Plugin Manager stick. Write it to an empty USB stick", HERE],
        ["Save your project, plug the stick into the MPC and choose Open on the prompt", MPC, "The stick installs the Plugin Manager and MPC restarts by itself. You can then unplug the stick."],
        ["Create a new Plugin track, tap its plugin slot and choose OpenMPC Plugin Manager from the plugin list", MPC, "Its screen lists the catalog. Install from there, or open the web address on its status line on your phone or computer (same Wi-Fi)."]]));
      var adv = el("p", "gsub", "With root SSH the same app also installs over Wi-Fi, removes plugins, and manages backups and patches: ");
      adv.appendChild(link("details", "#installing-over-wi-fi-with-the-app-mpc-os-3-9-1-or-earlier")); c.appendChild(adv);
    }
    nav(c); root.appendChild(c);
  }
  root.hidden = false;
  draw();
  if (typeof fetch === "function") fetch("dl/downloads.json", { cache: "no-cache" }).then(function (r) { return r.ok ? r.json() : null; })
    .then(function (d) { if (d) { DL = d; draw(); } }).catch(function () {});
})();
