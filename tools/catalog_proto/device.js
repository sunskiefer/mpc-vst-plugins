/* Device mode for the Plugin Manager's web page (docs: open-mpc/plugin-manager DESIGN.md, "The web page as the catalog site's device mode").
   The Manager's shell sets window.PM_DEVICE = {api, site, model, arch, version} and writes device/page.html, which loads this file before app.js.
   app.js calls window.PMD: mark(e) and action(e) for the cards and plugin pages, nav(link) for the sidebar, attach(app) once the index is loaded.
   Manage and Discover: the sidebar's "Manage" group is this MPC (Updates first), "Discover" is the catalog's shelves. Phase 3 adds the pages of this MPC (#mpc-installed, -updates, -locations, -patches, -settings) and the plugin's own files (ROMs) panel.
   Phase 2: Install, Update, Remove and Cancel queue changes through the Manager's own API (POST with X-PM: 1, as the built-in page does); the bar at the
   bottom applies them (MPC restarts) and shows the step while it runs. The built-in page (../classic) stays as the fallback. */
(() => {
  const P = window.PM_DEVICE;
  if (!P) return;
  const esc = s => String(s ?? '').replace(/[&<>"']/g, c => ({'&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;'}[c]));
  const H = {'X-PM': '1'};   // the Manager refuses a change without it; another web site cannot send it
  let S = null, by = {}, app = null, sig = '', timer = 0, restarting = false, lastErr = '', fails = 0;
  const gens = () => /sample/.test(P.model || '') ? ['sample'] : P.arch === 'aarch64' ? ['gen2'] : ['gen1'];
  const text = p => {
    const st = p.state;
    if (st === 'q_install') return ['Queued to install', 'q'];
    if (st === 'q_update') return ['Queued to update', 'q'];
    if (st === 'q_remove') return ['Queued to remove', 'q'];
    if (st === 'update') return ['Update ' + (p.latest || ''), 'up'];
    if (p.installed) return ['Installed ' + p.installed, 'ok'];
    return null;
  };
  const counts = () => { const l = S ? S.plugins : []; return {n: l.filter(p => p.installed).length, up: l.filter(p => p.state === 'update' || p.state === 'q_update').length}; };
  async function poll() {
    clearTimeout(timer);
    let wait = 15000;
    try {
      const r = await fetch((P.api || '') + 'api/state', {cache: 'no-store', signal: AbortSignal.timeout(10000)});
      S = await r.json(); fails = 0; restarting = restarting && !!(S.busy || S.queued);
      by = {}; for (const p of S.plugins) by[p.id] = p;
      if (S.busy || S.apply || S.downloading || S.ready) wait = 2000;
      const s = S.plugins.map(p => p.id + p.state + p.installed + p.latest).join('|') + S.busy;
      if (s !== sig) { sig = s; if (app) { app.rerender(); } }
      bar();
    } catch (e) { wait = 3000; if (++fails >= 4 || restarting) bar(true); }   // one missed answer is normal while the MPC is busy: say nothing until it keeps happening   // the MPC went away (restart for an apply): keep trying
    timer = setTimeout(poll, wait);
  }
  const busy = () => S && (S.busy == 2 || S.busy == 3);
  async function post(path) {
    try {
      const r = await fetch((P.api || '') + path, {method: 'POST', headers: H});
      if (!r.ok) { lastErr = (await r.text()).trim(); alert(lastErr); }
    } catch (e) { /* the MPC may be restarting */ }
    clearTimeout(timer); poll();
  }
  const CLOSED = 'Closed-source plugins\n\nThe code of these plugins is private: nobody outside the developer can read or rebuild it. OpenMPC checks the file\'s checksum and the plugin\'s branding, and lists the risky system calls it finds, but has not reviewed what the plugin does. A plugin runs inside MPC with full access to the device and your projects. Only install plugins from developers you trust.\n\nInstall it?';
  const q = id => encodeURIComponent(id);
  document.addEventListener('click', ev => {
    const b = ev.target.closest('[data-pmd]'); if (!b) return;
    const id = b.dataset.id, p = by[id], what = b.dataset.pmd;
    if (what === 'install' && p && p.closed && p.state === 'install') { if (confirm(CLOSED)) post('api/queue?id=' + q(id) + '&do=install&accept=closed'); }
    else if (what === 'apply') {
      if (S && S.ready && !confirm('MPC will stop, apply the changes and start again. Save your project first. Continue?')) return;
      restarting = !!(S && S.ready); post('api/apply');
    } else post('api/queue?id=' + q(id) + '&do=' + what);
  });
  let barEl = null;
  function bar(down) {
    if (!barEl) { barEl = document.createElement('div'); barEl.id = 'pmbar'; document.body.appendChild(barEl); }
    let t = '', btn = '';
    if (down) t = restarting ? 'MPC is restarting to apply. This page reconnects by itself once the Plugin Manager is open on a track again.' : 'The MPC is not answering. Open the Plugin Manager on a track (or check the Wi-Fi); this page keeps trying.';
    else if (S.apply) {   // MPC is stopped while apply.sh runs: step, of, act, id, version
      const [n, of, act, id, ver] = S.apply.split('\t'), p = by[id], name = p ? p.name : id;
      const w = act == 'install' ? `Installing ${name} ${ver}` : act == 'remove' ? `Removing ${name}` : id == 'enh-on' ? 'Turning External Plugin Support on' : act == 'register' ? `Registering ${name}` : act == 'theme' ? 'Switching the theme' : act == 'move' ? 'Moving plugins to VST2 Plugins' : act == 'start' ? 'Starting MPC' : 'Working';
      t = `${w} (step ${n} of ${of}). Don't switch the MPC off; it starts again by itself when this is done.`;
    } else if (S.problem) t = S.problem;
    else if (S.queued || S.ready) {
      t = busy() ? 'Working…' : S.ready ? 'Ready. MPC will restart to apply.' : `${S.queued} change${S.queued == 1 ? '' : 's'} queued`;
      btn = `<button class="btn primary" type="button" data-pmd="apply" ${busy() ? 'disabled' : ''}>${S.ready ? 'Restart MPC and apply' : 'Apply'}</button>`;
    } else if (S.status_kind == 2) t = S.status;
    barEl.hidden = !t; barEl.className = down || S.problem || (S.status_kind == 2 && !S.queued) ? 'err' : '';
    barEl.innerHTML = `<span>${esc(t)}</span>${btn}`;
  }
  const btn = (cls, what, id, label, dis) => `<button class="btn ${cls}" type="button" data-pmd="${what}" data-id="${esc(id)}" ${dis ? 'disabled' : ''}>${label}</button>`;
  /* ---- the pages of this MPC */
  const card = (title, sub, tag, body, acts) => `<article class="pmcard"><header><div><h3>${title}</h3>${sub ? `<div class="by">${sub}</div>` : ''}</div>${tag || ''}</header>${body || ''}<div class="btns">${acts || ''}</div></article>`;
  const nameOf = p => `<a href="#p-${esc(p.id)}">${esc(p.name)}</a>`;
  /* One of this MPC's plugins: the catalog's picture and text for it beside what the Manager says is installed. A plugin the catalog does not list has neither. */
  const mine = p => {
    const e = app && app.entry(p.id), t = text(p) || ['Not installed', ''];
    const newer = p.installed && p.latest && p.latest !== p.installed;
    const ver = (newer ? `${esc(p.installed)} → <b>${esc(p.latest)}</b>` : esc(p.installed || p.latest)) + (e && e.up ? ` · ${newer ? 'released' : 'last release'} ${app.ago(e.up)}` : '');
    const acts = (p.state === 'update' ? btn('primary', 'install', p.id, 'Update', busy()) : '') +
      (p.state === 'installed' || p.state === 'update' ? btn('', 'remove', p.id, 'Remove', busy()) : /^q_/.test(p.state) ? btn('', 'cancel', p.id, 'Queued: cancel', busy()) : '') +
      (p.files && p.installed ? `<a href="#p-${esc(p.id)}">Add or check its files</a>` : '');
    return `<article class="pmcard pmmine"><a class="pmth" href="#p-${esc(p.id)}" tabindex="-1" aria-hidden="true">${app ? app.thumb(e) : ''}</a><div class="pmbody">
      <header><div><h3>${nameOf(p)}</h3><div class="by">by ${esc(p.author)}${e ? ' · ' + esc(app.about(e)) : ''}</div>${app ? app.closedBadge(e, true) : ''}</div><span class="pmmark ${t[1]}">${esc(t[0])}</span></header>
      ${e && e.sum ? `<p class="pmsum">${esc(e.sum)}</p>` : ''}<p class="by">${ver}</p>
      ${newer && e && e.notes && e.ver === p.latest ? `<details><summary>What's new in ${esc(p.latest)}</summary>${app.notes(e.notes)}</details>` : ''}<div class="btns">${acts}</div></div></article>`;
  };
  const grid = () => { try { return localStorage.getItem('pmview') === 'grid'; } catch (e) { return false; } };
  const views = () => `<div class="pmview" role="group" aria-label="View">${[['list', 'List'], ['grid', 'Grid']].map(v => `<button type="button" data-pmview="${v[0]}" aria-pressed="${(v[0] === 'grid') === grid()}">${v[1]}</button>`).join('')}</div>`;
  const list = (ps, empty) => ps.length ? views() + `<div class="${grid() ? 'pmgrid' : 'pmlist'}">${ps.map(mine).join('')}</div>` : `<p class="lead">${empty}</p>`;
  document.addEventListener('click', ev => { const b = ev.target.closest('[data-pmview]'); if (!b) return; try { localStorage.setItem('pmview', b.dataset.pmview); } catch (e) { /* private mode: not kept */ } if (app) app.rerender(); });
  const act = (what, attrs, label, cls, dis) => `<button class="btn ${cls || ''}" type="button" data-pmx="${what}" ${attrs} ${dis ? 'disabled' : ''}>${label}</button>`;
  const PAGES = {
    installed: ['Installed', kind => {
      const KINDS = [['', 'All'], ['instrument', 'Instruments'], ['effect', 'Effects'], ['midi', 'MIDI'], ['addin', 'Addins']];   // sounds and controllers join here when the Manager installs them (DESIGN.md)
      const mine = S.plugins.filter(p => p.installed || p.state === 'q_remove'), kindOf = p => { const e = app && app.entry(p.id); return e ? e.k : p.kind; };
      const shown = mine.filter(p => !kind || kindOf(p) === kind);
      return `<h1>Installed</h1><p class="lead">On this MPC.</p><div class="pmfilter">${KINDS.filter(k => !k[0] || mine.some(p => kindOf(p) === k[0])).map(k => `<a href="#mpc-installed${k[0] ? ':' + k[0] : ''}" aria-current="${(kind || '') === k[0]}">${k[1]} <small>${k[0] ? mine.filter(p => kindOf(p) === k[0]).length : mine.length}</small></a>`).join('')}</div>` + list(shown, 'Nothing installed here.');
    }],
    updates: ['Updates', () => { const u = S.plugins.filter(p => p.state === 'update' || p.state === 'q_update');
      return `<h1>Updates</h1><p class="lead">${u.length ? `${u.length} plugin${u.length == 1 ? '' : 's'} can be updated.` : 'Everything is up to date.'}</p>` +
        (u.some(p => p.state === 'update') ? `<div class="btns">${act('updateall', '', 'Update all', 'primary', busy())}</div>` : '') + list(u, ''); }],
    locations: ['Locations', () => {
      const rows = S.locations.map(r => card(esc(r.name), esc(r.info), `<span class="pmmark ${r.usable ? 'ok' : ''}">${r.usable ? 'Usable' : r.candidate ? 'Not listed' : 'Not usable'}</span>`, `<p>${esc(r.state)}</p>`,
        (r.default ? '<span class="pmmark ok">Default</span>' : r.k >= 0 ? act('default', `data-k="${r.k}"`, 'Make default', '', busy()) : '') +
        (r.candidate || r.queued ? act('register', `data-path="${esc(r.path)}"`, r.queued ? 'Queued: cancel' : 'Register', r.queued ? '' : 'primary', busy()) : '')));
      return '<h1>Locations</h1><p class="lead">The drives MPC lists (and drives it does not list yet: Register queues them, and Apply writes them and restarts MPC, as for a plugin).</p>' +
        (rows.join('') || '<p class="lead">MPC lists no Synths folder.</p>') + (S.regok ? '' : '<p class="lead">This MPC has no location list to register in.</p>');
    }],
    patches: ['Patches', () => '<h1>Patches</h1><p class="lead">Changes to MPC itself. Check changes nothing. Apply and Undo are only requests: a tap on the MPC screen (its PATCHES page) confirms them, so nothing on the network can change the MPC by itself.</p>' +
      (S.patches.map(p => card(esc(p.title), '', `<span class="pmmark ${p.state == 'stock' || p.state == 'patched' ? 'ok' : ''}">${esc(p.archok ? p.state : 'other device')}</span>`,
        `<p>${esc(p.summary)}</p>${p.reason ? `<p class="by">${esc(p.reason)}</p>` : ''}${p.restarts ? '<p class="by">Restarts MPC: save your project first. This page reconnects when MPC is back.</p>' : ''}${p.also ? `<p class="by">Apply also installs ${esc(p.also)}, so it stays after a reboot.</p>` : ''}`,
        (p.archok ? act('patch', `data-id="${esc(p.id)}" data-do="check"`, p.state == 'unchecked' ? 'Check' : 'Check again') : '') +
        (p.pending ? '<span class="pmmark q">Waiting for a tap on the MPC screen</span>' + act('patch', `data-id="${esc(p.id)}" data-do="cancel"`, 'Cancel') : p.offer ? act('patch', `data-id="${esc(p.id)}" data-do="${p.offer == 2 ? 'undo' : 'apply'}"`, p.offer == 2 ? 'Ask to undo' : 'Ask to apply', 'primary') : ''))).join('') || '<p class="lead">No patch list yet (needs the network).</p>')],
    settings: ['Settings', () => { const th = S.thumbs || {}, d = busy(); let h = '<h1>Settings</h1>';
      if (S.targets.length > 1) h += card('Install new plugins to', esc(S.disk), '', `<select data-pmx="target" ${d ? 'disabled' : ''}>${S.targets.map((t, k) => `<option value="${k}" ${k == S.tsel ? 'selected' : ''}>${esc(t.name)}</option>`).join('')}</select>`);
      if (S.enhoff) h += card('External Plugin Support is off', 'MPC lists no plugins until it is on.', '', '<p>This turns it back on (and the Enhancements switch it needs); MPC restarts when you apply.</p>', act('enh', `data-on="${S.reenable ? 0 : 1}"`, S.reenable ? 'Queued: cancel' : 'Turn on', S.reenable ? '' : 'primary', d));
      if (S.move) h += card(`${S.move} plugins need moving`, 'So MPC OS 3.10.1 lists them.', '', '<p>Your projects and ROMs are kept.</p>', act('migrate', `data-on="${S.migrate ? 0 : 1}"`, S.migrate ? 'Queued: cancel' : 'Move', S.migrate ? '' : 'primary', d));
      if (th.offer) h += card('Thumbnails for the MPC screen', `${th.new} new picture${th.new == 1 ? '' : 's'} waiting.`, '', '<p>They show on the MPC after Apply restarts it. This page always shows the catalog\'s live pictures.</p>', act('thumbs', `data-on="${th.queued ? 0 : 1}"`, th.queued ? 'Queued: cancel' : 'Get', th.queued ? '' : 'primary', d));
      h += card('Catalog', 'Re-check for new and updated plugins.', '', '', act('refresh', '', 'Sync', '', d));
      return h + '<p class="lead">Day and Night, the catalog mirror, channel and the background server are set on the MPC itself (SETTINGS).</p>'; }],
  };
  document.addEventListener('click', ev => {
    const b = ev.target.closest('button[data-pmx]'); if (!b) return;
    const w = b.dataset.pmx, d = b.dataset;
    if (w === 'updateall') (async () => { for (const p of S.plugins.filter(x => x.state === 'update')) await post('api/queue?id=' + q(p.id) + '&do=install'); })();
    else if (w === 'default') post('api/default?k=' + d.k);
    else if (w === 'register') post('api/register?path=' + q(d.path));
    else if (w === 'patch') post('api/patch?id=' + q(d.id) + '&do=' + d.do);
    else if (w === 'enh') post('api/enhancements?on=' + d.on);
    else if (w === 'migrate') post('api/migrate?on=' + d.on);
    else if (w === 'thumbs') post('api/thumbs?on=' + d.on);
    else if (w === 'refresh') post('api/refresh');
  });
  document.addEventListener('change', ev => { const t = ev.target; if (t.matches && t.matches('select[data-pmx=target]')) post('api/target?k=' + t.value); });

  /* ---- the plugin's own files (ROMs): the rules come from its mpc-plugin.json user_files, checked here before anything is copied (the built-in page's, ported) */
  const DEVICES = ['MPC Live', 'MPC Live II', 'MPC Live III', 'MPC One', 'MPC One+', 'MPC One G2', 'MPC X', 'MPC Key 37', 'MPC Key 61', 'MPC Key G2', 'MPC XL', 'Force', 'MPC Sample'];
  const G = {};
  const hasExt = (n, ex) => { const e = n.slice(n.lastIndexOf('.')).toLowerCase(); return ex.some(x => x.toLowerCase() == e); };
  const enc = x => new TextEncoder().encode(x);
  function findBytes(d, t, from = 0) { outer: for (let i = from; i <= d.length - t.length; i++) { for (let j = 0; j < t.length; j++) if (d[i + j] != t[j]) continue outer; return i; } return -1; }
  function fileVersion(d, sig) {
    const i = findBytes(d, enc(sig)); if (i < 0) return null;
    const o = d.indexOf(91, i + sig.length); if (o < 0) return null;
    const c = d.indexOf(93, o + 1); if (c < 0 || c - o - 1 > 64) return null;
    return new TextDecoder().decode(d.slice(o + 1, c)).toLowerCase();
  }
  const hexBytes = h => /^([0-9a-fA-F]{2})+$/.test(h) ? new Uint8Array(h.match(/../g).map(x => parseInt(x, 16))) : enc('\0not hex\0');
  function nameProblem(r, name) {
    const low = name.toLowerCase();
    if (r.names && r.names.length && !r.names.some(n => n.toLowerCase() == low)) return `${r.label} must be named ${r.names.join(' or ')}`;
    if (r.name_contains && !low.includes(r.name_contains.toLowerCase())) return `the name of ${(r.label || '').toLowerCase()} must contain ${r.name_contains}: rename the file`;
    return '';
  }
  function validate(g, name, d) {   // -> {status: ok|maybe|bad|ignored, label, message}
    let first = '', matched = false;
    for (const r of g.rules) {
      if (!hasExt(name, r.ext || [])) continue;
      matched = true;
      const n = d.length, lab = (r.label || '').toLowerCase();
      let why = '', label = r.label;
      if (r.size > 0 && n != r.size) why = `the size is ${n} bytes, ${lab} needs exactly ${r.size}`;
      else if ((r.size_min > 0 && n < r.size_min) || (r.size_max > 0 && n > r.size_max)) why = `the size is ${n} bytes, ${lab} is ${r.size_min} to ${r.size_max}`;
      else if ((r.header && findBytes(d.subarray(0, r.header.length), enc(r.header)) != 0) || (r.header_hex && findBytes(d.subarray(0, r.header_hex.length / 2), hexBytes(r.header_hex)) != 0)) why = 'this is not the right kind of file for ' + lab;
      if (!why) why = nameProblem(r, name);
      if (!why && r.signature) {
        const v = fileVersion(d, r.signature);
        if (v == null) why = 'this does not look like ' + lab + ' (its identification text is missing)';
        else if (r.versions && r.versions.length) { const m = r.versions.find(c => v.startsWith(c.prefix.toLowerCase())); if (m) label = m.label; else why = `its version "${v}" is not one the plugin supports`; }
      }
      if (why) { first = first || why; continue; }
      return r.unverified ? {status: 'maybe', label, message: r.note || '', saveAs: r.save_as} : {status: 'ok', label, saveAs: r.save_as};
    }
    return matched ? {status: 'bad', message: first} : {status: 'ignored', message: 'not a file type this plugin uses'};
  }
  function storedNote(g, f) {
    const r = g.rules.filter(x => hasExt(f.name, x.ext || []));
    if (!r.length) return ' <span class="bad">not a file this plugin uses</span>';
    if (r.every(x => x.save_as) && !r.some(x => x.save_as.toLowerCase() == f.name.toLowerCase())) return ` <span class="bad">the plugin loads it only as ${esc(r.map(x => x.save_as).join(' or '))}: delete it and add it again</span>`;
    return r.some(x => (x.size && x.size == f.size) || (!x.size && (!x.size_min || f.size >= x.size_min) && (!x.size_max || f.size <= x.size_max))) ? ' <span class="ok">✓</span>' : ' <span class="bad">wrong size</span>';
  }
  const okName = n => /^[A-Za-z0-9][A-Za-z0-9 ._()+,'&-]{0,150}$/.test(n);
  const api = (path, id, g, name) => (P.api || '') + `api/${path}?id=${q(id)}&path=${q(g.path)}` + (name === undefined ? '' : `&name=${q(name)}`);
  async function filesPanel(id, init, results) {
    const host = document.getElementById('pmfiles') || (() => { const d = document.createElement('section'); d.id = 'pmfiles'; document.getElementById('view').appendChild(d); return d; })();
    if (!G[id]) {
      const r = await fetch((P.api || '') + 'api/manifest?id=' + q(id));
      if (!r.ok) { if (!init) alert(await r.text()); return; }
      G[id] = (await r.json()).user_files || [];
    }
    if (!G[id].length) return;
    let h = `<h3>Your files</h3>`;
    for (const [k, g] of G[id].entries()) {
      const r = await fetch(api('ls', id, g)); const have = r.ok ? await r.json() : [];
      h += `<h4>${esc(g.label || g.path)}</h4>${g.description ? `<p class="by">${esc(g.description)}</p>` : ''}<ul class="pmfiles">` +
        (have.map(f => `<li><span>${esc(f.name)} <small>${f.size} bytes</small>${storedNote(g, f)}</span><button class="btn" type="button" data-pmf="del" data-id="${esc(id)}" data-k="${k}" data-n="${esc(f.name)}">Delete</button></li>`).join('') || '<li><span class="by">No files yet.</span></li>') +
        `</ul><input type="file" multiple data-pmf="add" data-id="${esc(id)}" data-k="${k}">${g.hint ? `<p class="by">${esc(g.hint)}</p>` : ''}${results && results[k] ? '<ul>' + results[k] + '</ul>' : ''}`;
    }
    if (location.hash.slice(1) !== 'p-' + id) return;   // moved on while it loaded
    host.innerHTML = h + '<p class="by">Files are checked in this browser, then copied into the plugin\'s folder on the MPC.</p>';
  }
  document.addEventListener('click', async ev => {
    const b = ev.target.closest('button[data-pmf=del]'); if (!b) return;
    const id = b.dataset.id, g = G[id][+b.dataset.k];
    if (!confirm('Delete ' + b.dataset.n + ' from the MPC?')) return;
    const r = await fetch(api('delfile', id, g, b.dataset.n), {method: 'POST', headers: H});
    if (!r.ok) alert(await r.text());
    filesPanel(id);
  });
  document.addEventListener('change', async ev => {
    const inp = ev.target; if (!inp.matches || !inp.matches('input[data-pmf=add]')) return;
    const id = inp.dataset.id, k = +inp.dataset.k, g = G[id][k], out = [];
    for (const f of inp.files) {
      const d = new Uint8Array(await f.arrayBuffer());
      const v = okName(f.name) ? validate(g, f.name, d) : {status: 'bad', message: "rename the file: only letters, digits, spaces and ._()+,'&- can be used"};
      if (v.status == 'ok' || v.status == 'maybe') {
        const as = v.saveAs || f.name;   // the plugin loads it by its save_as name, whatever it is called here
        const r = await fetch(api('file', id, g, as), {method: 'PUT', headers: H, body: d});
        if (!r.ok) { v.status = 'bad'; v.message = 'not copied: ' + (await r.text()); } else if (as != f.name) v.label = (v.label || '') + ', saved as ' + as;
      }
      out.push(`<li><span class="${v.status == 'ok' ? 'ok' : v.status == 'bad' ? 'bad' : ''}">${esc(f.name)}: ${v.status == 'ok' ? 'copied (' + esc(v.label) + ')' : v.status == 'maybe' ? 'copied, looks right' + (v.message ? ' (' + esc(v.message) + ')' : '') : esc(v.message)}</span></li>`);
    }
    const res = {}; res[k] = out.join(''); filesPanel(id, false, res);
  });

  window.PMD = {
    mark(e) { const p = by[e.id], t = p && text(p); return t ? ` <span class="pmmark ${t[1]}">${esc(t[0])}</span>` : ''; },
    action(e) {
      const p = by[e.id], t = p && text(p);
      if (!p) return `<span class="pmact"><span class="pmmark">${S ? 'No download for this MPC' : 'Waiting for the MPC…'}</span></span>`;
      const d = busy();
      let h = `<span class="pmact">${t ? `<span class="pmmark ${t[1]}">${esc(t[0])}</span>` : '<span class="pmmark">Not installed</span>'}</span>`;
      if (p.state === 'install') h += btn('primary', 'install', p.id, 'Install', d);
      else if (p.state === 'update') h += btn('primary', 'install', p.id, 'Update', d) + btn('', 'remove', p.id, 'Remove', d);
      else if (p.state === 'installed') h += btn('', 'remove', p.id, 'Remove', d);
      else if (/^q_/.test(p.state)) h += btn('', 'cancel', p.id, 'Queued: cancel', d);
      return h;
    },
    nav(link) {
      const c = counts();
      return `<h2>Manage</h2><p class="pmnote">${esc(P.model || 'MPC')} · Manager ${esc(P.version || '')}</p>` +
        link('mpc-updates', 'Updates', c.up ? `<span class="n up">${c.up}</span>` : '<span class="n">0</span>') + link('mpc-installed', 'Installed', `<span class="n">${c.n}</span>`) +
        link('mpc-locations', 'Locations') + link('mpc-patches', 'Patches') + link('mpc-settings', 'Settings') + '<a href="classic">Built-in page</a>';
    },
    home() {   // the top of Overview: what waits on this MPC, so Updates is not out of sight on the Discover side
      const c = counts();
      return c.up ? `<a class="pmhome" href="#mpc-updates"><b>${c.up} update${c.up == 1 ? '' : 's'} waiting</b> on this MPC. Review and apply.</a>` : '';
    },
    page(name) { const [n0, kind] = name.split(':'); name = n0; return PAGES[name] && S ? {title: PAGES[name][0], html: PAGES[name][1](kind), after: PAGES[name][2]} : name in PAGES ? {title: PAGES[name][0], html: '<p class="loading">Waiting for the MPC…</p>'} : null; },
    report(e) {   // reports are taken only from the site's own pages (the service refuses an MPC's address): link there with the plugin, version and device filled in
      const p = by[e.id]; if (!p || !p.installed) return '<small>Install it to report that it works.</small>';
      const slug = d => String(d || '').toLowerCase().replace(/\+/g, '-plus').replace(/ /g, '-');
      const dev = DEVICES.find(d => slug(d) == slug(P.model)) || '';
      return `<a class="btn" href="${esc(P.site)}#p=${q(e.id)}&report=${q(p.installed)}&rdev=${q(dev)}" target="_blank" rel="noopener">Works for me</a> <small>Opens the catalog site with this plugin, its version and this MPC filled in.</small>`;
    },
    after(e) { const p = by[e.id]; if (p && p.files > 0) filesPanel(e.id, true); },
    attach(a) { app = a; app.setDevices(gens()); document.body.classList.add('device'); if (S) app.rerender(); },   // the first answer may have come before the index did
  };
  poll();
})();
