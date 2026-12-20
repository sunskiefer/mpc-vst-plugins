/* Device mode for the Plugin Manager's web page (docs: open-mpc/plugin-manager DESIGN.md, "The web page as the catalog site's device mode").
   The Manager's shell sets window.PM_DEVICE = {api, site, model, arch, version} and writes device/page.html, which loads this file before app.js.
   app.js calls window.PMD: mark(e) and action(e) for the cards and plugin pages, nav(link) for the sidebar, attach(app) once the index is loaded.
   Phase 1 is read only: it shows what is installed here and what has an update; changes still go through the built-in page (../classic). */
(() => {
  const P = window.PM_DEVICE;
  if (!P) return;
  const esc = s => String(s ?? '').replace(/[&<>"']/g, c => ({'&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;'}[c]));
  let S = null, by = {}, app = null, sig = '', timer = 0;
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
      S = await r.json();
      by = {}; for (const p of S.plugins) by[p.id] = p;
      if (S.busy || S.apply || S.downloading) wait = 2000;
      const s = S.plugins.map(p => p.id + p.state + p.installed + p.latest).join('|') + S.status;
      if (s !== sig) { sig = s; if (app) { app.rerender(); } }
    } catch (e) { /* the MPC went away (restart for an apply): keep trying */ }
    timer = setTimeout(poll, wait);
  }
  window.PMD = {
    mark(e) { const p = by[e.id], t = p && text(p); return t ? ` <span class="pmmark ${t[1]}">${esc(t[0])}</span>` : ''; },
    action(e) {
      const p = by[e.id], t = p && text(p);
      return `<span class="pmact">${t ? `<span class="pmmark ${t[1]}">${esc(t[0])}</span>` : p ? '<span class="pmmark">Not installed</span>' : '<span class="pmmark">No download for this MPC</span>'}</span>` +
        `<a class="btn" href="classic" title="This preview only shows what is installed. Install, update and remove are on the built-in page.">Install on the built-in page</a>`;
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
