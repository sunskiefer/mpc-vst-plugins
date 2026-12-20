/* Device mode for the Plugin Manager's web page (docs: open-mpc/plugin-manager DESIGN.md, "The web page as the catalog site's device mode").
   The Manager's shell sets window.PM_DEVICE = {api, site, model, arch, version} and writes device/page.html, which loads this file before app.js.
   app.js calls window.PMD: mark(e) and action(e) for the cards and plugin pages, nav(link) for the sidebar, attach(app) once the index is loaded.
   Phase 2: Install, Update, Remove and Cancel queue changes through the Manager's own API (POST with X-PM: 1, as the built-in page does); the bar at the
   bottom applies them (MPC restarts) and shows the step while it runs. Installed, Updates, Locations, Patches and Settings are still on the built-in page (../classic). */
(() => {
  const P = window.PM_DEVICE;
  if (!P) return;
  const esc = s => String(s ?? '').replace(/[&<>"']/g, c => ({'&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;'}[c]));
  const H = {'X-PM': '1'};   // the Manager refuses a change without it; another web site cannot send it
  let S = null, by = {}, app = null, sig = '', timer = 0, restarting = false, lastErr = '';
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
      const r = await fetch((P.api || '') + 'api/state', {cache: 'no-store'});
      S = await r.json(); restarting = restarting && !!(S.busy || S.queued);
      by = {}; for (const p of S.plugins) by[p.id] = p;
      if (S.busy || S.apply || S.downloading || S.ready) wait = 2000;
      const s = S.plugins.map(p => p.id + p.state + p.installed + p.latest).join('|') + S.busy;
      if (s !== sig) { sig = s; if (app) { app.rerender(); } }
      bar();
    } catch (e) { wait = 3000; bar(true); }   // the MPC went away (restart for an apply): keep trying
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
  const CLOSED = 'Closed-source plugins\n\nThe code of these plugins is private: nobody outside the developer can read or rebuild it. OpenMPC checks the file\'s checksum, what it asks the system for and its branding, but not what it does. A plugin runs inside MPC with full access to the device and your projects. Only install plugins from developers you trust.\n\nInstall it?';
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
      return `<h2>This MPC</h2><p class="pmnote">${esc(P.model || 'MPC')} · Manager ${esc(P.version || '')}<br>${c.n} installed${c.up ? `, <b>${c.up} with an update</b>` : ''}</p>` +
        `<a href="classic">Built-in page</a>`;
    },
    attach(a) { app = a; app.setDevices(gens()); document.body.classList.add('device'); if (S) app.rerender(); },   // the first answer may have come before the index did
  };
  poll();
})();
