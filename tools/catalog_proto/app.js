/* Open MPC catalog prototype: shelves -> styles -> entries, one filter bar, evidence on cards.
   Reads browse.json (built by build.py) and the sprite sheets beside it. No network beyond its own files. */
{
/* Device mode: the Plugin Manager's web page on an MPC loads this same file from the site (docs: plugin-manager DESIGN.md, "device mode") after device.js
   has set window.PM_DEVICE and window.PMD. On the site both are undefined and nothing here changes. BASE is where browse.json, sheets/, guides/ and img/ are. */
const PMD = window.PMD || null, BASE = (window.PM_DEVICE && window.PM_DEVICE.site) || '', FEED = BASE ? BASE + 'feed/' : '../feed/';
const $ = s => document.querySelector(s);
const esc = s => String(s ?? '').replace(/[&<>"']/g, c => ({'&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;'}[c]));
const inline = s => {
  let h = esc(s).replace(/\*\*(.+?)\*\*/g, '<b>$1</b>').replace(/`([^`]+)`/g, '<code>$1</code>')
    .replace(/\[([^\]]+)\]\((https?:[^)\s]+)\)/g, '<a href="$2">$1</a>');
  return h.replace(/^([A-Z][\w'’ /-]{1,28}):\s/, '<b>$1:</b> ');
};
// Release notes: first paragraph as the lead, the rest as bullets, device lines as a tested box,
// lists and headings kept; past five items the rest folds under "Full release notes".
function notesHtml(text) {
  if (!text) return '<p class="note">No release notes for this version.</p>';
  const items = [], tests = [];
  const bullet = /^\s*([-*+]|\d+[.)])\s+/;
  for (const raw of text.replace(/\r/g, '').split('\n')) {
    const l = raw.trim();
    if (!l || /^-{3,}$/.test(l)) continue;
    if (/^#{1,6}\s/.test(l)) items.push({t: 'h', h: inline(l.replace(/^#+\s*/, ''))});
    else if (/^(device|tested|bench|verified)\b[^:]{0,30}:/i.test(l)) tests.push(inline(l.replace(/^[^:]+:\s*/, '')));
    else if (bullet.test(raw)) items.push({t: 'li', h: inline(l.replace(bullet, ''))});
    else items.push({t: 'p', h: inline(l)});
  }
  const out = [];
  items.forEach((it, i) => {
    if (it.t === 'h') out.push(`<h5>${it.h}</h5>`);
    else if (it.t === 'p' && i === 0) out.push(`<p class="nlead">${it.h}</p>`);
    else out.push(`<li>${it.h}</li>`);
  });
  // wrap runs of <li> in <ul>
  const html = arr => arr.join('').replace(/(<li>.*?<\/li>)+/gs, m => `<ul>${m}</ul>`);
  const head = out.slice(0, 5), rest = out.slice(5);
  return `<div class="notes">${html(head)}${rest.length ? `<details><summary>Full release notes (${rest.length} more)</summary>${html(rest)}</details>` : ''}` +
    tests.map(t => `<p class="ntest">${ICON.check}<span><b>Tested by the developer:</b> ${t}</span></p>`).join('') + '</div>';
}
// Title Case for headings: a capital on each word (each part of a hyphenated word), small words lower case unless first or last;
// letters already in capitals (MIDI, EQ, Gen2) stay as they are. Plugin and developer names are never passed through this.
const SMALL = /^(a|an|and|as|at|but|by|for|from|in|into|nor|of|on|or|per|the|to|vs|via|with|&)$/i;
const tc = s => String(s).split(' ').map((w, i, a) => i && i < a.length - 1 && SMALL.test(w) ? w.toLowerCase()
  : w.split(/([-\u2011/])/).map(p => p.charAt(0).toUpperCase() + p.slice(1)).join('')).join(' ');
const slug = s => String(s).toLowerCase().normalize('NFKD').replace(/[^a-z0-9]+/g, '-').replace(/^-|-$/g, '');
const store = {
  get(k, d) { try { return JSON.parse(localStorage.getItem('proto.' + k)) ?? d; } catch { return d; } },
  set(k, v) { try { localStorage.setItem('proto.' + k, JSON.stringify(v)); } catch {} }
};

const SHELVES = [
  {id: 'instrument', label: 'Instruments', art: 'keys', c: '#d63a30', desc: 'Synths, drum machines, samplers and players.'},
  {id: 'effect', label: 'Effects', art: 'ripples', c: '#e0a100', desc: 'Reverb, delay, drive, dynamics and more.'},
  {id: 'midi', label: 'MIDI', art: 'steps', c: '#2fae8f', desc: 'Sequencers, arps and generators that play other tracks.'},
  {id: 'addin', label: 'Addins', art: 'chain', c: '#3b82d6', desc: 'Preloaded libraries, MPC scripts and device patches: anything that extends MPC OS.'},
  {id: 'apps', label: 'Apps', art: 'screen', c: '#8b6fd6', desc: 'Apps that take the MPC app\u2019s place, started from the Launchers menu.', sys: true},
  {id: 'sounds', label: 'Sounds', art: 'sample', desc: 'Expansions, patterns, arps and chord progressions.', soon: true},
  {id: 'controllers', label: 'Controllers', art: 'pads', c: '#d6609a', desc: 'Controller mappings for MPC OS 3.11 and later, in Lua. Some come with a helper, and say so.', ctl: true}
];
const SOON_STYLES = {
  sounds: [['Drum kits', 'pads'], ['Loops', 'sample'], ['Patterns', 'steps'], ['Arp patterns', 'stairs'], ['Chord progressions', 'keys'], ['Plugin presets', 'knobs']],
  controllers: [['Novation', 'pads'], ['Ableton Push', 'pads'], ['Arturia', 'keys'], ['MIDI Control scenes', 'sliders']],
  apps: [['Launchers', 'screen'], ['MPC Sample apps', 'screen']]
};
const ART = {
  polysynth: 'saw', 'mono-bass': 'wave', wavetable: 'stack', fm: 'fm', 'macro-hybrid': 'knobs', 'physical-modeling': 'string',
  'keys-organ': 'keys', 'drum-machine': 'pads', 'sampler-rompler': 'sample', groovebox: 'steps', experimental: 'scatter',
  'dj-players': 'disc', utility: 'sliders', 'step-sequencer': 'steps', generative: 'scatter', 'arp-chord': 'stairs',
  reverb: 'ripples', delay: 'echo', modulation: 'fm', distortion: 'jagged', 'lofi-tape': 'tape', dynamics: 'meter',
  'filter-eq': 'eq', granular: 'scatter', 'pitch-vocal': 'stairs', 'glitch-performance': 'blocks', 'multi-fx': 'chain',
  mixing: 'sliders', audio: 'wave', control: 'knobs'
};
const STYLE_DESC = {
  polysynth: 'Chords and pads, many voices.', 'mono-bass': 'One voice, bass and leads.', wavetable: 'Scanned and morphing waves.',
  fm: 'Frequency modulation, from DX to new.', 'macro-hybrid': 'Many engines behind a few macros.', 'physical-modeling': 'Strings, tubes and struck things.',
  'keys-organ': 'Pianos, e-pianos and organs.', 'drum-machine': 'Kits and classic boxes.', 'sampler-rompler': 'Samples and ROM sounds.',
  groovebox: 'Sequencer and sounds in one.', experimental: 'Drones, modular, odd ideas.', 'dj-players': 'Decks and sample players.',
  utility: 'Tools that help the rest.', 'step-sequencer': 'Steps that drive other tracks.', generative: 'Patterns that write themselves.',
  'arp-chord': 'Arpeggios and chord tools.', reverb: 'Rooms, halls, plates and space.', delay: 'Echoes, tape and ping-pong.',
  modulation: 'Chorus, phaser, flanger, tremolo.', distortion: 'Drive, fuzz and saturation.', 'lofi-tape': 'Wear, wobble and crunch.',
  dynamics: 'Compressors, limiters, gates.', 'filter-eq': 'Filters and equalisers.', granular: 'Grains and clouds.',
  'pitch-vocal': 'Pitch, harmony and voice.', 'glitch-performance': 'Stutter, repeat, live tricks.', 'multi-fx': 'Several effects in one.',
  mixing: 'Mixing and mastering.', audio: 'Audio routing and I/O.', control: 'Control surfaces and mapping.'
};
const COLORS = ['#d63a30', '#e0a100', '#2e7d6b', '#3b6fb6', '#8a5bb8', '#c2577a', '#4a8f2f', '#c46a1d'];
const kindLabel = {instrument: 'Instrument', effect: 'Effect', midi: 'MIDI', addin: 'Addin'};
/* What a card's meta line says of the kind: an addin is a preloaded library that runs as root, a script is not. */
const cardKind = e => e.k === 'addin' ? 'Preloaded library, runs as root' : kindLabel[e.k];
const deviceLabel = {gen1: 'Gen1', gen2: 'Gen2', sample: 'MPC Sample'};

/* one drawing per style family: flat MPC-panel glyphs, accent in red */
function art(name) {
  const A = 'var(--accent)', G = 'currentColor';
  const d = {
    keys: `<rect x="10" y="20" width="100" height="44" rx="3" fill="none" stroke="${G}" stroke-width="3"/>${[0,1,2,3,4,5,6].map(i => `<line x1="${10 + i * 14.3}" y1="20" x2="${10 + i * 14.3}" y2="64" stroke="${G}" stroke-width="2"/>`).join('')}${[1,2,4,5,6].map(i => `<rect x="${10 + i * 14.3 - 4}" y="20" width="8" height="26" fill="${i === 4 ? A : G}"/>`).join('')}`,
    ripples: [34, 24, 14, 5].map((r, i) => `<circle cx="60" cy="42" r="${r}" fill="none" stroke="${i === 3 ? A : G}" stroke-width="${i === 3 ? 10 : 3}" opacity="${1 - i * .18}"/>`).join(''),
    steps: [0,1,2,3,4,5,6,7].map(i => `<rect x="${8 + i * 13.5}" y="${[30,44,30,22,44,30,16,44][i]}" width="10" height="10" rx="2" fill="${[0,3,6].includes(i) ? A : G}" opacity="${[1,.5,1,1,.5,1,1,.5][i]}"/>`).join('') + `<line x1="8" y1="66" x2="112" y2="66" stroke="${G}" stroke-width="3"/>`,
    chain: [0,1,2].map(i => `<rect x="${8 + i * 38}" y="28" width="28" height="28" rx="5" fill="${i === 1 ? A : 'none'}" stroke="${i === 1 ? A : G}" stroke-width="3"/>`).join('') + `<path d="M36 42h10M74 42h10" stroke="${G}" stroke-width="3"/>`,
    sample: Array.from({length: 26}, (_, i) => { const h = 6 + Math.abs(Math.sin(i * .9) * 30) * (1 - i / 34); return `<rect x="${8 + i * 4}" y="${42 - h / 2}" width="2.6" height="${h}" fill="${i > 18 ? A : G}"/>`; }).join(''),
    pads: [0,1,2,3,4,5,6,7,8,9,10,11,12,13,14,15].map(i => `<rect x="${24 + (i % 4) * 19}" y="${8 + Math.floor(i / 4) * 19}" width="15" height="15" rx="2" fill="${[2,5,11,12].includes(i) ? A : G}" opacity="${[2,5,11,12].includes(i) ? 1 : .85}"/>`).join(''),
    screen: `<rect x="22" y="12" width="76" height="52" rx="4" fill="none" stroke="${G}" stroke-width="3"/><rect x="30" y="20" width="26" height="16" rx="2" fill="${A}"/><rect x="62" y="20" width="28" height="16" rx="2" fill="${G}" opacity=".6"/><rect x="30" y="42" width="60" height="4" fill="${G}" opacity=".6"/><rect x="30" y="52" width="40" height="4" fill="${G}" opacity=".6"/>`,
    saw: `<path d="M8 60 L32 20 L32 60 L56 20 L56 60 L80 20 L80 60 L104 20 L104 60" fill="none" stroke="${G}" stroke-width="4" stroke-linejoin="round"/><path d="M80 60 L104 20" stroke="${A}" stroke-width="6"/>`,
    wave: `<path d="M8 42 C 22 6, 36 6, 50 42 S 78 78, 92 42 S 106 20, 112 30" fill="none" stroke="${G}" stroke-width="5"/><circle cx="50" cy="42" r="6" fill="${A}"/>`,
    stack: [0,1,2,3].map(i => `<path d="M10 ${58 - i * 10} C 30 ${30 - i * 10}, 50 ${70 - i * 10}, 70 ${46 - i * 10} S 100 ${36 - i * 10}, 110 ${46 - i * 10}" fill="none" stroke="${i === 3 ? A : G}" stroke-width="3" opacity="${.4 + i * .2}"/>`).join(''),
    fm: `<path d="M8 42 C 16 14, 24 14, 32 42 S 48 70, 56 42 S 72 14, 80 42 S 96 70, 112 42" fill="none" stroke="${G}" stroke-width="4"/><path d="M8 42 C 20 30, 32 30, 44 42 S 68 54, 80 42 S 104 30, 112 42" fill="none" stroke="${A}" stroke-width="3"/>`,
    knobs: [0,1,2].map(i => `<circle cx="${26 + i * 34}" cy="42" r="13" fill="none" stroke="${G}" stroke-width="3"/><line x1="${26 + i * 34}" y1="42" x2="${26 + i * 34 + [8, -6, 10][i]}" y2="${42 - [8, 10, -2][i]}" stroke="${i === 1 ? A : G}" stroke-width="4" stroke-linecap="round"/>`).join(''),
    string: [0,1,2,3,4].map(i => `<path d="M10 ${22 + i * 10} Q 60 ${22 + i * 10 + (i === 2 ? 14 : 0)} 110 ${22 + i * 10}" fill="none" stroke="${i === 2 ? A : G}" stroke-width="${i === 2 ? 4 : 2.5}"/>`).join(''),
    scatter: Array.from({length: 22}, (_, i) => `<circle cx="${14 + ((i * 37) % 92)}" cy="${16 + ((i * 23) % 52)}" r="${2 + (i % 4) * 1.6}" fill="${i % 5 === 0 ? A : G}" opacity="${.45 + (i % 3) * .25}"/>`).join(''),
    disc: `<circle cx="60" cy="42" r="32" fill="${G}"/><circle cx="60" cy="42" r="22" fill="none" stroke="var(--tile)" stroke-width="1.5"/><circle cx="60" cy="42" r="9" fill="${A}"/><circle cx="60" cy="42" r="2.5" fill="var(--tile)"/>`,
    sliders: [0,1,2,3].map(i => `<line x1="${24 + i * 24}" y1="12" x2="${24 + i * 24}" y2="70" stroke="${G}" stroke-width="3"/><rect x="${16 + i * 24}" y="${[46,22,36,54][i]}" width="16" height="9" rx="2" fill="${i === 1 ? A : G}"/>`).join(''),
    stairs: `<path d="M10 66 H30 V52 H50 V38 H70 V24 H90 V12 H110" fill="none" stroke="${G}" stroke-width="4"/>` + [0,1,2,3,4].map(i => `<circle cx="${20 + i * 20}" cy="${66 - i * 13.5}" r="4.5" fill="${i === 3 ? A : G}"/>`).join(''),
    echo: [0,1,2,3,4].map(i => `<circle cx="${18 + i * 22}" cy="42" r="${13 - i * 2.2}" fill="${i === 0 ? A : G}" opacity="${1 - i * .18}"/>`).join(''),
    jagged: `<path d="M8 42 L18 14 L26 64 L36 10 L46 70 L56 18 L64 62 L74 14 L84 66 L94 20 L102 58 L112 42" fill="none" stroke="${G}" stroke-width="4" stroke-linejoin="round"/><path d="M8 14 H112 M8 70 H112" stroke="${A}" stroke-width="3" stroke-dasharray="6 5"/>`,
    tape: `<circle cx="36" cy="40" r="18" fill="none" stroke="${G}" stroke-width="4"/><circle cx="84" cy="40" r="18" fill="none" stroke="${G}" stroke-width="4"/><circle cx="36" cy="40" r="6" fill="${A}"/><circle cx="84" cy="40" r="6" fill="${G}"/><path d="M36 58 H84" stroke="${G}" stroke-width="3"/><rect x="10" y="14" width="100" height="58" rx="6" fill="none" stroke="${G}" stroke-width="2" opacity=".5"/>`,
    meter: [0,1,2,3,4,5,6,7,8].map(i => `<rect x="${12 + i * 11}" y="${70 - [20,34,46,30,54,40,58,26,16][i]}" width="8" height="${[20,34,46,30,54,40,58,26,16][i]}" rx="1" fill="${i === 6 ? A : G}"/>`).join('') + `<line x1="8" y1="22" x2="112" y2="22" stroke="${A}" stroke-width="2" stroke-dasharray="4 4"/>`,
    eq: `<path d="M8 52 C 26 52, 30 20, 46 20 S 64 60, 78 54 S 98 40, 112 40" fill="none" stroke="${G}" stroke-width="4"/><circle cx="46" cy="20" r="6" fill="${A}"/><circle cx="78" cy="54" r="5" fill="${G}"/><line x1="8" y1="66" x2="112" y2="66" stroke="${G}" stroke-width="2" opacity=".5"/>`,
    blocks: [0,1,2,3,4,5,6].map(i => `<rect x="${10 + i * 15}" y="${[30,30,30,18,46,30,30][i]}" width="12" height="${[22,22,22,10,10,22,22][i]}" fill="${[3,4].includes(i) ? A : G}" opacity="${i > 4 ? .5 : 1}"/>`).join('')
  };
  return `<svg viewBox="0 0 120 84" aria-hidden="true">${d[name] || d.knobs}</svg>`;
}

const ICON = {
  check: '<svg viewBox="0 0 16 16"><path d="M3 8.5l3 3 7-7" fill="none" stroke="currentColor" stroke-width="2.2"/></svg>',
  down: '<svg viewBox="0 0 16 16"><path d="M8 2v9M4 7.5l4 4 4-4M3 14h10" fill="none" stroke="currentColor" stroke-width="1.8"/></svg>',
  heart: '<svg viewBox="0 0 16 16"><path d="M8 14s-5.5-3.4-5.5-7.2A3 3 0 0 1 8 4.6a3 3 0 0 1 5.5 2.2C13.5 10.6 8 14 8 14z" fill="none" stroke="currentColor" stroke-width="1.6"/></svg>',
  share: '<svg viewBox="0 0 24 24"><path d="M10 14a4 4 0 0 0 5.7 0l3-3a4 4 0 0 0-5.7-5.7l-1 1M14 10a4 4 0 0 0-5.7 0l-3 3a4 4 0 0 0 5.7 5.7l1-1" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round"/></svg>',
  code: '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M8 6l-6 6 6 6M16 6l6 6-6 6" fill="none" stroke="currentColor" stroke-width="2.4" stroke-linecap="round" stroke-linejoin="round"/></svg>',
  bm: '<svg viewBox="0 0 24 24"><path d="M6 3h12v18l-6-4-6 4z" fill="currentColor"/></svg>',
  bmo: '<svg viewBox="0 0 24 24"><path d="M6 3h12v18l-6-4-6 4z" fill="none" stroke="currentColor" stroke-width="2"/></svg>'
};

let toolSig = {};   // apps, companion apps and controller scripts, by id: what likes and reports need of them
const sigEntry = id => byId[id] || toolSig[id];
let D, E = [], byId = {}, colls = {}, styleLabel = {}, devs = [], today;
let bookmarks = new Set(store.get('bm', [])), follows = new Set(store.get('fd', []));
let devices = store.get('devices', ['gen1']);
const devLabel = () => devices.map(d => deviceLabel[d]).join(' + ');
const F0 = {kind: '', style: '', q: '', tags: [], dev: '', source: '', tested: '', sort: 'rec', spread: true, view: 'grid', exp: false};
let F = {...F0}, shown = 60, openMenu = '', devSort = 'rec';

const days = d => d ? Math.round((today - Date.parse(d)) / 864e5) : 9999;
const ago = d => { const n = days(d); return n <= 0 ? 'today' : n === 1 ? 'yesterday' : n < 31 ? n + ' d ago' : n < 365 ? Math.round(n / 30) + ' mo ago' : Math.round(n / 365) + ' y ago'; };
const kfmt = n => n >= 1000 ? (n / 1000).toFixed(n >= 10000 ? 0 : 1) + 'k' : String(n);
const gens = e => e.dev.includes('mpc-sample') ? ['sample'] : e.g2 ? ['gen1', 'gen2'] : ['gen1'];
const runsOn = (e, d) => d === 'sample' ? e.dev.includes('mpc-sample') : d === 'gen2' ? e.g2 && !e.dev.includes('mpc-sample') : !e.dev.includes('mpc-sample');
const fits = e => devices.some(d => runsOn(e, d));
const testedMine = e => devices.some(d => e.vo.includes(d));
function score(e) {
  if (e.tier === 'experimental') return -10;
  const g = gens(e), hit = g.filter(x => e.vo.includes(x)).length;
  const community = e.wfv + (e.wf - e.wfv) * 0.25 + e.lk * 0.2 + trend(e);
  return (e.ft ? 5 : 0) + (hit === g.length ? 3 : hit ? 1.5 : 0) + community;
}
// Trending: a Works for me report in the last 7 days counts 2.5, a like in the last 7 days 1; each capped at 6 people.
const trend = e => Math.min(e.rc, 6) * 2.5 + Math.min(e.rl || 0, 6);
/* Likes and Works for me are the community service's (docs/COMMUNITY_SIGNALS.md): the counts in browse.json are a snapshot, `me` is the signed-in person's own
   likes and reports, and likeDelta/reportDelta hold what this visit changed so the figures move without a reload. */
let me = null, liked = new Set(), likeDelta = {}, reportDelta = {};
const likes = e => Math.max(0, e.lk + (likeDelta[e.id] || 0));
const wfCount = e => e.wf + (reportDelta[e.id] || 0);
const hash = s => { let h = 2166136261; for (const c of s) h = Math.imul(h ^ c.charCodeAt(0), 16777619); return h >>> 0; };
const styleColor = st => COLORS[hash(st) % COLORS.length];

function thumb(e) {
  if (e && e.t < 0 && e.k === 'addin') return `<div class="th none glyph">${art('chain')}</div>`;   // like the scripts and patches beside it
  if (!e || e.t < 0) return '<div class="th none">No screenshot</div>';
  const T = D.thumb, s = Math.floor(e.t / T.per), i = e.t % T.per;
  const inSheet = Math.min(T.per, (D.entries.filter(x => x.t >= 0).length) - s * T.per);
  const rows = Math.ceil(inSheet / T.cols), c = i % T.cols, r = Math.floor(i / T.cols);
  return `<div class="th" style="background-image:url(${BASE}sheets/s${s}.jpg${PMD ? '' : '?v=' + encodeURIComponent(D.generated || '')});background-size:${T.cols * 100}% ${rows * 100}%;background-position:${c / (T.cols - 1) * 100}% ${rows > 1 ? r / (rows - 1) * 100 : 0}%"></div>`;
}

// A card's or the detail page's picture: the sheet's small thumbnail at once, the sharp WebP over it as it loads (as the classic page
// loaded each screenshot). The Manager's page has no such files and keeps the sheet.
function sharp(e) {
  const t = thumb(e);
  if (PMD || !e || e.t < 0) return t;
  return t.replace('></div>', `><img src="${BASE}shots/${esc(e.id)}.webp?v=${encodeURIComponent(D.generated || '')}" alt="Screenshot of ${esc(e.n)}" loading="lazy" decoding="async" onerror="this.remove()"></div>`);
}

function evidence(e, short) {
  const parts = [];
  const g = gens(e), tested = g.filter(x => e.vo.includes(x));
  if (tested.length) parts.push(`<i class="ok" title="Tested on a device by the developer">${ICON.check}Tested ${tested.map(x => deviceLabel[x]).join(' + ')}</i>`);
  else parts.push('<i title="No recorded device test for the newest release">Not tested</i>');
  if (e.wf) parts.push(`<i class="ok" title="People who report it working, all versions">${e.wf} working</i>`);
  if (likes(e)) parts.push(`<i class="lk" title="Likes">${ICON.heart}${likes(e)}</i>`);
  parts.push(`<i title="Newest release">Updated ${ago(e.up)}</i>`);
  if (!short && e.iss) parts.push(`<i title="Open issues on GitHub">${e.iss} open issue${e.iss > 1 ? 's' : ''}</i>`);
  if (e.cpu) parts.push(`<i class="${e.cpu === 'FAIL' ? 'warn' : ''}" title="CPU bench">CPU ${({PASS: 'light', WARN: 'medium', FAIL: 'heavy'})[e.cpu]}</i>`);
  if (e.bm.includes('screenshot') || e.bm.includes('skin')) parts.push('<i class="warn">Incomplete</i>');
  for (const f of flagNames(e)) parts.push(`<i class="warn" title="Found in the binary by the release check; not reviewed">${esc(f)}</i>`);
  parts.push(`<i title="Downloads, all versions">${ICON.down}${kfmt(e.dl)}</i>`);
  return `<div class="ev">${parts.join('')}</div>`;
}

// Share: the plugin's share page, p/<id>.html, carries the preview tags that Telegram, Slack and the like read (a #p- hash cannot).
const shareBtn = (id, name) => PMD ? '' : `<button class="shr" type="button" data-share="${esc(id)}" aria-label="Copy the link to ${esc(name)}" title="Copy link">${ICON.share}</button>`;
const bmBtn = (id, name) => `<button class="bmk" type="button" data-bm="${esc(id)}" aria-pressed="${bookmarks.has(id)}" aria-label="Bookmark${name ? ' ' + esc(name) : ''}">${bookmarks.has(id) ? ICON.bm : ICON.bmo}</button>`;

/* Source: the same labelled link at the foot of every card (outside the card's own link). A closed-source plugin has no code to show, so its link says Releases. */
const repoUrl = x => x && x.repo ? 'https://github.com/' + x.repo + (x.src === 'closed' ? '/releases' : '') : '';
const srcLink = (url, name, closed) => url ? `<a class="srcl" href="${esc(url)}" target="_blank" rel="noopener" aria-label="${closed ? 'Releases' : 'Source code'} of ${esc(name)}">${closed ? '' : ICON.code}${closed ? 'Releases' : 'Source code'} <span aria-hidden="true">↗</span></a>` : '';
const srcRow = (url, name, closed) => url ? `<div class="srcrow">${srcLink(url, name, closed)}</div>` : '';

// Closed source has its own purple, as on the classic page (.tag.closed): over the picture on a card, `inline` in rows, lists and the detail page.
const closedBadge = (e, inline) => e && e.src === 'closed' ? `<span class="badge closed${inline ? ' inline' : ''}" title="The code is private: nobody outside the developer can read or rebuild it">Closed source</span>` : '';
// The same words as docs/CLOSED_SOURCE.md, the classic page and device.js (tools/test_catalog_browse.py compares them).
const CLOSED_WARNING = 'The code of these plugins is private: nobody outside the developer can read or rebuild it. OpenMPC checks the file\'s checksum and the plugin\'s branding, and lists the risky system calls it finds, but has not reviewed what the plugin does. A plugin runs inside MPC with full access to the device and your projects. Only install plugins from developers you trust.';
const FLAG_LABELS = {'network': 'Uses the network', 'runs programs': 'Runs programs', 'changes the system': 'Changes the system', 'loads code at runtime': 'Loads code at runtime'};
const flagNames = e => (e.fl || []).map(f => FLAG_LABELS[f] || f);
const closedWarn = e => e.src !== 'closed' ? '' : `<details class="closedwarn"><summary>Private code, not reviewed. Only install from developers you trust.${e.fl && e.fl.length ? ` <b>${esc(flagNames(e).join(', '))}.</b>` : ''} <u>More</u></summary><p>${esc(CLOSED_WARNING)}</p>${PMD ? '' : '<p>Needs MPC OS 3.10.1 or later with External Plugin Support on.</p>'}</details>`;

function card(e) {
  return `<article class="card">${e.src === 'closed' ? closedBadge(e) : e.tier === 'experimental' ? '<span class="badge amber">Experimental</span>' : ''}
  <a href="#p-${esc(e.id)}">${sharp(e)}<div class="body"><h4 class="nm">${esc(e.n)}</h4><p class="by">by ${esc(e.a)}${PMD ? PMD.mark(e) : ''}</p>
  <p class="meta"><span class="dot" style="background:${styleColor(e.st)}"></span>${esc(styleLabel[e.k + ':' + e.st] || e.st)} · ${cardKind(e)}</p></div>${evidence(e, true)}</a>${srcRow(repoUrl(e), e.n, e.src === 'closed')}${shareBtn(e.id, e.n)}${bmBtn(e.id, e.n)}</article>`;
}
function collCard(c, members) {
  const lead = members.slice().sort((a, b) => score(b) - score(a) || b.dl - a.dl)[0];
  const dl = members.reduce((s, m) => s + m.dl, 0);
  const wf = members.reduce((s, m) => s + m.wf, 0), lk = members.reduce((s, m) => s + likes(m), 0);
  return `<article class="card coll stack"><a href="#c-${esc(c.id)}">${sharp(lead)}<div class="body"><h4 class="nm">${esc(c.title)}</h4><p class="by">by ${esc(c.author)}</p>
  <p class="meta"><span class="dot" style="background:var(--ink)"></span>Collection · ${members.length} of ${c.members.length} plugins</p></div>
  <div class="ev">${lead && lead.vo.length ? `<i class="ok">${ICON.check}Tested members</i>` : '<i>Not tested</i>'}${wf ? `<i class="ok">${wf} working</i>` : ''}${lk ? `<i class="lk">${ICON.heart}${lk}</i>` : ''}<i>Updated ${ago(c.updated)}</i><i>${ICON.down}${kfmt(dl)}</i></div></a>${srcRow(repoUrl({repo: c.repo, src: lead && lead.src}), c.title, lead && lead.src === 'closed')}</article>`;
}
function row(e) {
  return `<div class="row">${thumb(e)}<div><a class="nm" href="#p-${esc(e.id)}">${esc(e.n)}</a><div class="by">by ${esc(e.a)}${PMD ? PMD.mark(e) : ''}</div>${closedBadge(e, true)}${srcLink(repoUrl(e), e.n, e.src === 'closed')}</div>
  <div class="by hide">${esc(styleLabel[e.k + ':' + e.st] || e.st)} · ${cardKind(e)}</div><div class="hide">${evidence(e, true)}</div>${bmBtn(e.id, e.n)}</div>`;
}

/* filtering, sorting, author spreading */
function matchQ(e, q) {
  if (!q) return true;
  const hay = (e.n + ' ' + e.a + ' ' + e.sum + ' ' + e.tg.join(' ') + ' ' + (styleLabel[e.k + ':' + e.st] || '')).toLowerCase();
  return q.toLowerCase().split(/\s+/).every(w => hay.includes(w));
}
function filtered(f = F, ignore = '') {
  return E.filter(e => fits(e) && (f.exp || e.tier !== 'experimental') &&
    (ignore === 'kind' || !f.kind || e.k === f.kind) && (ignore === 'style' || !f.style || e.st === f.style) &&
    (ignore === 'dev' || !f.dev || e.a === f.dev) && (ignore === 'source' || !f.source || e.src === f.source) &&
    (ignore === 'tags' || f.tags.every(t => e.tg.includes(t))) &&
    (ignore === 'tested' || !f.tested || (f.tested === 'mine' ? testedMine(e) : e.vo.length)) && matchQ(e, f.q));
}
function sorted(list, sort) {
  const t = new Date(today).toDateString();
  const cmp = {
    rec: (a, b) => score(b) - score(a) || b.dl - a.dl,
    new: (a, b) => (b.ad || '').localeCompare(a.ad || '') || a.n.localeCompare(b.n),
    upd: (a, b) => (b.up || '').localeCompare(a.up || '') || a.n.localeCompare(b.n),
    dl: (a, b) => b.dl - a.dl,
    trend: (a, b) => trend(b) - trend(a) || score(b) - score(a),
    liked: (a, b) => likes(b) - likes(a) || b.dl - a.dl,
    working: (a, b) => b.wf - a.wf || likes(b) - likes(a),
    name: (a, b) => a.n.localeCompare(b.n),
    dev: (a, b) => a.a.localeCompare(b.a) || a.n.localeCompare(b.n),
    shuffle: (a, b) => hash(a.id + t) - hash(b.id + t)
  }[sort];
  return list.slice().sort(cmp);
}
// No more than two cards in a row from one developer: take the first card that keeps the rule.
function spread(list, key = x => x.a) {
  const q = list.slice(), out = [];
  while (q.length) {
    const a = out.at(-1), b = out.at(-2);
    let i = 0;
    if (a && b && key(a) === key(b)) { i = q.findIndex(x => key(x) !== key(a)); if (i < 0) i = 0; }
    out.push(q.splice(i, 1)[0]);
  }
  return out;
}
// Collections fold into one card unless the search words name a member.
function fold(list, f) {
  const out = [], seen = {};
  for (const e of list) {
    if (e.col && colls[e.col] && !f.q && !f.dev) {
      if (!seen[e.col]) { seen[e.col] = {c: colls[e.col], m: []}; out.push(seen[e.col]); }
      seen[e.col].m.push(e);
    } else out.push(e);
  }
  return out;
}

/* views */
function crumbs(items) {
  $('#crumbs').innerHTML = items.map((x, i) => i < items.length - 1 ? `<a href="#${x[1]}">${esc(x[0])}</a><span>/</span>` : `<span>${esc(x[0])}</span>`).join('');
}
/* Support: the funding goal (catalog/pages/support.json) as a pill on the Support guide and a card at the foot of the sidebar */
const money = v => D.support.currency + (Number.isInteger(v) ? v : v.toFixed(2));
function supportMode() {   // once the month's goal is met, the yearly goal takes over, as on the current site
  const s = D.support, y = s.yearly;
  return s.pct >= 100 && y && y.show ? {y: true, pct: y.pct, raised: y.raised, goal: y.goal, left: y.left, label: y.span} : {y: false, pct: s.pct, raised: s.raised, goal: s.goal, left: s.left, label: s.month};
}
function supportPill() {   // the chip beside Support on the current site's menu, as one slim row at the foot of the sidebar
  const el = $('#goal');
  if (!D.support) { el.hidden = true; return; }
  const m = supportMode();
  el.hidden = false;
  el.title = m.y ? `Monthly goal reached. Yearly goal (${m.label}): ${m.pct}% of running costs. Open the Support page.` : `${m.label}: ${m.pct}% of this month's running costs. Open the Support page.`;
  el.innerHTML = `<span class="gw">Support Open MPC</span><span class="gl"><b>${m.y ? '✓ Month · Year' : 'Month'} ${m.pct}%</b><small>${esc(money(m.left))} to go</small></span>`;
}
/* The download choice, as on the current site: one button when there is a single zip, otherwise a Download menu (MPC OS 3.10.1 or later first, then the older-OS builds by generation) */
function dlMenu(e) {
  if (PMD) return PMD.action(e);   // on an MPC: this MPC's Install / Update / Remove, not downloads
  const o = e.dl_opts || [];
  if (!o.length && e.src === 'closed') return e.repo ? `<a class="btn" href="https://github.com/${esc(e.repo)}/releases">Releases</a>` : '';   // no older-OS zip for these
  if (!o.length) return e.url ? `<a class="btn" href="${esc(e.url)}">Download zip</a>` : '';
  if (o.length === 1) return `<a class="btn" href="${esc(o[0].url)}" title="${esc(o[0].tip || '')}">Download zip</a>`;
  return `<details class="dlmenu"><summary class="btn">Download</summary><div class="dlpop">${o.map(x => `<a href="${esc(x.url)}" title="${esc(x.tip || '')}"><b>${esc(x.main)}</b>${x.sub ? `<small>${esc(x.sub)}</small>` : ''}</a>`).join('')}</div></details>`;
}
document.addEventListener('click', ev => document.querySelectorAll('details.dlmenu[open]').forEach(d => { if (!d.contains(ev.target)) d.open = false; }));
document.addEventListener('keydown', ev => { if (ev.key === 'Escape') document.querySelectorAll('details.dlmenu[open]').forEach(d => { d.open = false; }); });
function tipBtn(url, who) {
  return url ? `<a class="btn tipbtn" href="${esc(url)}" rel="noopener" title="Tip ${esc(who)} (opens their tip page)"><span aria-hidden="true">☕</span> Tip</a>` : '';
}
function nav(cur) {
  const n = k => k === 'apps' ? sysList().length : k === 'controllers' ? ctlTotal() : k === 'addin' ? addinTotal() : E.filter(e => e.k === k && fits(e) && e.tier !== 'experimental').length;
  const link = (h, label, extra = '') => `<a href="#${h}"${cur === h ? ' aria-current="page"' : ''}>${label}${extra}</a>`;
  $('#nav').innerHTML = (PMD ? PMD.nav(link) : '') + (PMD ? '<h2>Discover</h2>' : '<h2>Browse</h2>') + link('overview', 'Overview') +
    link('all', 'All Plugins', `<span class="n">${E.filter(e => fits(e) && e.tier !== 'experimental').length}</span>`) +
    SHELVES.map(s => link('shelf-' + s.id, s.label, s.soon ? '<span class="soon">3.11</span>' : `<span class="n">${n(s.id)}</span>`)).join('') +
    ((D.apps || []).length ? link('companion', 'Companion Apps', `<span class="n">${D.apps.length}</span>`) : '') +
    (!PMD && (D.listings || []).length ? link('other', 'Other Sources', `<span class="n">${D.listings.filter(listingFits).length}</span>`) : '') +
    '<h2>Community</h2>' + link('developers', 'Developers', `<span class="n">${devs.length}</span>`) + link('news', 'News') + link('forum', 'Forum') +
    (PMD ? '' : '<h2>Yours</h2>' + link('bookmarks', 'Bookmarks', `<span class="n">${bookmarks.size}</span>`) + link('saved', 'Saved Filters', `<span class="n">${store.get('saved', []).length}</span>`) + link('following', 'Following', `<span class="n">${follows.size + pfollows().length}</span>`) ) +
    '<h2>Guides</h2>' + (D.pages || []).map(g => link('guide-' + g.slug, esc(g.nav))).join('');
  supportPill();
}

/* Guides: the catalog's guide pages (catalog/pages/*.md) rendered by the nightly build into guides/<slug>.html and shown here, inside this layout.
   #guide-<slug> opens one, #guide-<slug>:<section> opens that section. Install's step-by-step guide and the drive writer are guides/guide.js. */
const guideCache = {};
async function guidePage(h) {
  const [slugPart, anchor] = h.slice(6).split(':'), slugId = 'guide-' + slugPart;
  crumbs([['Overview', 'overview']]);
  $('#view').innerHTML = '<p class="loading">Loading…</p>';
  let html;
  try {
    html = guideCache[slugPart] || (guideCache[slugPart] = await fetch(BASE + 'guides/' + encodeURIComponent(slugPart) + '.html').then(r => r.ok ? r.text() : Promise.reject(new Error(r.status))));
  } catch (err) { if (decodeURIComponent(location.hash.slice(1)).split(':')[0] === slugId) notFound(); return; }
  if (decodeURIComponent(location.hash.slice(1)).split(':')[0] !== slugId) return;   // moved on while it loaded
  $('#view').innerHTML = `<article class="doc">${BASE ? html.replace(/(src=")img\//g, '$1' + BASE + 'img/') : html}</article>`;
  const title = ($('#view h1') || {}).textContent || slugPart;
  crumbs(slugPart.startsWith('patch-') ? [['Overview', 'overview'], ['Addins', 'shelf-addin'], ['Device Patches', 'patches'], [title, slugId]] : [['Overview', 'overview'], [title, slugId]]);
  document.querySelectorAll('script[data-guide]').forEach(x => x.remove());
  if ($('#guide')) { const sc = document.createElement('script'); sc.src = BASE + 'guides/guide.js'; sc.dataset.guide = '1'; document.body.appendChild(sc); }
  const el = anchor ? document.getElementById(anchor) : null;
  if (el) { for (let n = el; n; n = n.parentElement) if (n.tagName === 'DETAILS') n.open = true; el.scrollIntoView(); }
}

/* One card for the apps (alternative OS) and the companion apps, built like a plugin card: picture, name, developer, one meta line, a short summary,
   the buttons, and everything else (flags, facts, checksum) folded under "Details". Downloads, likes and Works for me work as on a plugin (`toolSig`);
   on an MPC's page the counts show and the buttons do not. */
function appCard(o) {
  const det = [o.warn && o.warn.length ? `<div class="chips">${o.warn.map(w => `<span class="tagp warn">${esc(w)}</span>`).join('')}</div>` : '',
    o.rows && o.rows.length ? `<dl class="facts">${o.rows.map(([k, v]) => `<dt>${k}</dt><dd>${esc(v)}</dd>`).join('')}</dl>` : '', o.sha ? `<p class="sum">sha256 <code>${esc(o.sha)}</code></p>` : ''].filter(Boolean).join('');
  const flags = o.warn && o.warn.length ? `${o.warn.length} flag${o.warn.length === 1 ? '' : 's'} to read` : '';
  return `<article class="card appc">${o.shot ? `<a class="th" href="${esc(o.shot)}" aria-label="${esc(o.title)} screenshot"><img src="${esc(o.shot)}" alt="" loading="lazy"></a>` : '<div class="th none"></div>'}
    <div class="body"><h4 class="nm">${esc(o.title)}</h4><p class="by">by ${esc(o.author)}</p>
    <p class="meta"><span class="dot" style="background:${o.dot || 'var(--ink)'}"></span>${esc(o.kind)}${o.version ? ' · v' + esc(o.version) : ''}</p>
    <p class="asum">${esc(o.summary)}</p></div>
    <div class="ev"><i class="${o.tested ? 'ok' : ''}">${o.tested ? ICON.check + 'Tested ' + esc(o.tested) : 'Not tested'}</i>${sigFacts(o.id)}${flags ? `<i class="warnnote">${esc(flags)}</i>` : ''}${o.lic ? `<i>${esc(o.lic)}</i>` : ''}</div>
    <div class="abtns">${o.buttons.map((b, i) => `<a class="btn${i ? '' : ' primary'}" href="${esc(b[1])}" rel="noopener">${esc(b[0])}</a>`).join('')}${sigButtons(o.id)}</div>${srcRow(repoUrl(o), o.title)}
    ${det ? `<details class="adet"><summary>Details${flags ? ' and flags' : ''}</summary>${det}</details>` : ''}</article>`;
}
/* MPC scripts and device patches on the Addins shelf: the same card as a plugin (card()), with what they need to say folded into a page of their own
   (#script-<id>, #patch-<id>). An item is what scriptItem() and patchItem() make: `key` is its bookmark and share-page id. */
const itemPic = o => o.shot ? `<div class="th"><img src="${esc(o.shot)}" alt="Screenshot of ${esc(o.title)}" loading="lazy" decoding="async" onerror="this.remove()"></div>` : `<div class="th none glyph">${art((ADDIN_TYPES.find(t => t[0] === o.type) || [])[2])}</div>`;
const itemFacts = o => `<div class="ev">${o.facts.map(([t, c, tip]) => `<i class="${c}"${tip ? ` title="${esc(tip)}"` : ''}>${c === 'ok' ? ICON.check : ''}${esc(t)}</i>`).join('')}${o.sig ? sigFacts(o.sig) : ''}</div>`;
function itemCard(o) {
  return `<article class="card"><a href="#${esc(o.hash)}">${itemPic(o)}<div class="body"><h4 class="nm">${esc(o.title)}</h4><p class="by">by ${esc(o.author)}</p>
  <p class="meta"><span class="dot" style="background:${o.dot}"></span>${esc(o.kind)}</p></div>${itemFacts(o)}</a>${srcRow(o.src, o.title)}${shareBtn(o.key, o.title)}${bmBtn(o.key, o.title)}</article>`;
}
function itemPage(o) {
  if (!o) return notFound();
  const T = ADDIN_TYPES.find(x => x[0] === o.type), on = bookmarks.has(o.key);
  crumbs([['Overview', 'overview'], ['Addins', 'shelf-addin'], [o.type === 'patch' ? 'Device Patches' : T[1], o.type === 'patch' ? 'patches' : 'atype-' + o.type], [o.title, o.hash]]);
  $('#view').innerHTML = `<div class="detail"><div>
    <h1>${esc(o.title)}</h1><p class="lead">by ${esc(o.author)} · ${esc(o.kind)}${o.version ? ' · v' + esc(o.version) : ''}</p>
    ${o.shot ? `<div class="shot">${itemPic(o)}</div>` : ''}${o.note || ''}
    <p>${esc(o.summary)}</p>
    ${o.warn && o.warn.length ? `<div class="chips">${o.warn.map(w => `<span class="tagp warn">${esc(w)}</span>`).join('')}</div>` : ''}
  </div><div>
    <div class="acts"><div class="main">${o.buttons.map((b, i) => `<a class="btn${i ? '' : ' primary'}" href="${esc(b[1])}" rel="noopener">${esc(b[0])}</a>`).join('')}</div>
      <div class="sec">${srcBtn(o.src)}<button class="btn" type="button" data-bm="${esc(o.key)}" aria-pressed="${on}">${on ? 'Bookmarked' : 'Bookmark'}</button>${PMD ? '' : `<button class="btn" type="button" data-share="${esc(o.key)}">Copy link</button>`}</div></div>
    <div class="panel ev item"><h4>Details</h4>${itemFacts(o)}${o.sig && !PMD ? `<div class="rep">${sigButtons(o.sig)}</div>` : ''}
      <dl class="facts">${o.rows.map(([k, v]) => `<dt>${k}</dt><dd>${esc(v)}</dd>`).join('')}${o.sha ? `<dt>sha256</dt><dd><code>${esc(o.sha)}</code></dd>` : ''}</dl></div>
  </div></div>`;
}
const srcBtn = url => url ? `<a class="btn srcb" href="${esc(url)}" target="_blank" rel="noopener">${ICON.code} Source code <span aria-hidden="true">↗</span></a>` : '';
/* A script or patch by its bookmark and share-page id, whatever My Devices says: a shared link or a bookmark still opens it. */
function itemByKey(key) {
  const s = (D.controllers || []).find(x => x.kind === 'script' && x.id === key), p = key.startsWith('patch-') && (D.patches || []).find(x => 'patch-' + x.id === key);
  return s ? scriptItem(s) : p ? patchItem(p) : null;
}
/* What a card says of the community: working reports and downloads in its facts line, the like and Works for me buttons with the other buttons. */
function sigFacts(id) {
  const e = sigEntry(id);
  if (!e) return '';
  return `${wfCount(e) ? `<i class="ok" title="People who report it working, all versions">${wfCount(e)} working</i>` : ''}${PMD && likes(e) ? `<i class="lk" title="Likes">${ICON.heart}${likes(e)}</i>` : ''}${e.dl === undefined ? '' : `<i title="Downloads, all versions">${ICON.down}${kfmt(e.dl)}</i>`}`;
}
function sigButtons(id) {
  const e = sigEntry(id);
  if (!e || PMD) return '';
  return `<div class="asig"><button class="like" type="button" data-like="${esc(id)}" aria-pressed="${liked.has(id)}" aria-label="Like ${esc(e.n)}" title="Like">${ICON.heart}<span>${likes(e)}</span></button>${e.ver ? `<button class="btn" type="button" data-report="${esc(id)}">${myReports(id).length ? 'Reported ✓' : 'Works for me'}</button>` : ''}</div>`;
}
let appPlat = '';
function companion() {
  crumbs([['Overview', 'overview'], ['Companion Apps', 'companion']]);
  const names = D.platformNames || {}, apps = D.apps || [];
  const plats = Object.keys(names).filter(p => apps.some(a => a.platforms.includes(p)));
  const list = apps.filter(a => !appPlat || a.platforms.includes(appPlat));
  const card = a => appCard({id: a.id, repo: a.repo, title: a.title, author: a.author, shot: a.screenshot, kind: 'Companion app · ' + a.platforms.map(p => names[p] || p).join(', '), version: a.version, summary: a.summary, lic: a.license,
    tested: a.tested ? (a.tested.device.length > 26 ? a.tested.device.slice(0, 24) + '…' : a.tested.device) : '', dot: 'var(--accent)', rows: [a.needs ? ['Needs', a.needs.join(', ')] : null, a.tested ? ['Tested', `${a.tested.device}, ${a.tested.os}`] : null].filter(Boolean),
    buttons: [...(a.downloads.length ? a.downloads : [{label: 'Download from GitHub', url: a.release}]).slice(0, 1).map(f => [f.label, f.url]), ['Release page', a.release]]});
  $('#view').innerHTML = `<div class="head"><div><h1>Companion Apps</h1><p class="lead">Desktop and phone apps for use alongside a standalone MPC. They run on your computer or phone, not on the MPC, and are not installed by the Plugin Manager.</p></div></div>
    <div class="seg" role="group" aria-label="Platform"><button type="button" data-aplat="" aria-pressed="${!appPlat}">All</button>${plats.map(p => `<button type="button" data-aplat="${p}" aria-pressed="${appPlat === p}">${esc(names[p])}</button>`).join('')}</div>
    <div class="cgrid">${list.length ? list.map(card).join('') : '<p class="empty">No companion apps for this platform yet.</p>'}</div>
    <p class="note">Made an app for your computer or phone? <a href="workflow.html#a-desktop-tool-not-a-plugin">How to list it</a>.</p>`;
}
/* Device patches (catalog/patches.json): community patches that change the device itself, listed read-only; each has its own guide. They sit on the
   Addins shelf as its third type, under their own warning: a patch is run by hand, not installed by Plugin Manager. */
const patchSource = x => (x.script.url.match(/^https:\/\/raw\.githubusercontent\.com\/([^/]+\/[^/]+)\/(.+)$/) || []).slice(1).join('/blob/') || '';
const patchItem = x => ({key: 'patch-' + x.id, hash: 'patch-' + x.id, type: 'patch', title: x.title, author: x.author, kind: 'Device patch, run by hand', dot: 'var(--amber)', summary: x.summary, lic: x.license, src: patchSource(x) ? 'https://github.com/' + patchSource(x) : x.script.url,
  facts: [x.untested ? ['Untested', 'warn', 'Not yet run on a device by this project'] : null, [x.restarts ? 'MPC restarts' : 'No MPC restart', ''], [x.reversible ? 'Undo built in' : 'No undo', x.reversible ? '' : 'warn']].filter(Boolean),
  note: `<p class="warnbox">${PATCH_WARNING}</p>${x.untested ? '<p class="note"><b>Untested on a device by this project.</b> Testers wanted (issue #150).</p>' : ''}`,
  rows: [['Works on', x.os + (x.arch ? ` (${x.arch})` : '')], ['Changes', x.modifies.join(', ')], ['Backup', x.backup], ['MPC restart', x.restarts ? 'Yes' : 'No'], ['Undo', x.reversible ? 'Built in' : 'None'], ['Licence', x.license]],
  sha: x.script.sha256, buttons: [['Read the guide', '#guide-patch-' + x.id], ['Script file', x.script.url]]});
const PATCH_WARNING = '<b>Device patches are not for most people.</b> They change the device itself, for example Akai\'s own MPC program. Read each guide first, back up your projects, and use a patch at your own risk. Plugin Manager and the installer app only list these; you run one by hand over SSH with the script shown, whose checksum you can check.';
/* #patches: the Addins shelf, filtered to Device patch */
function patches() { addinsView('patch'); }
/* Other sources (catalog/listings/, `listings` in browse.json): closed-source or paid plugins their developers host and sell. Every card links
   out; there is no download or install, so the page is left off an MPC's own Plugin Manager page. Words as tools/site_listings.py. */
const OTHER_SUMMARY = 'Closed-source and paid plugins and launcher apps, hosted and sold by their developers.';
const APP_NOTE = 'Runs as root and can change more on the MPC than a plugin. OpenMPC has not checked it.';
const OTHER_BANNER = 'These listings link to the developer\'s own site. OpenMPC does not host, sell, install or review these files, and Plugin Manager and the installer never offer them. Purchases and support are between you and the developer.';
const SOURCE_LABELS = {closed: 'Closed source', 'source-available': 'Source available'};
const O0 = {kind: '', price: '', q: '', sort: ''};
let O = {...O0};
const isFree = l => l.price.trim().toLowerCase() === 'free';
const amount = l => { if (isFree(l)) return 0; const m = l.price.match(/\d+(?:[.,]\d+)?/); return m ? +m[0].replace(',', '.') : 1e9; };
const listingFits = l => { const d = l.devices || [], sampleOnly = d.length === 1 && d[0] === 'mpc-sample'; return devices.some(x => x === 'sample' ? d.includes('mpc-sample') : !sampleOnly); };
function listingCard(l) {
  const out = (url, label, cls) => `<a class="btn${cls}" href="${esc(url)}" rel="sponsored noopener noreferrer">${label}</a>`;
  return `<article class="card appc">${l.screenshot ? `<a class="th" href="${esc(l.shop_url)}" rel="noopener noreferrer" aria-label="${esc(l.name)} screenshot"><img src="${esc(l.screenshot)}" alt="" loading="lazy" referrerpolicy="no-referrer"></a>` : '<div class="th none"></div>'}
    <div class="body"><h4 class="nm">${esc(l.name)}</h4><p class="by">by ${esc(l.author)}</p>
    <p class="meta"><span class="dot" style="background:var(--ink)"></span>${esc(SOURCE_LABELS[l.source] || l.source)} · ${l.kind === 'app' ? 'Launcher app' : kindLabel[l.kind] || esc(l.kind)} · ${esc(l.price)}</p>
    <p class="asum">${esc(l.summary)}</p>${l.kind === 'app' ? `<p class="note">${APP_NOTE}</p>` : ''}</div>
    <div class="abtns">${out(l.shop_url, 'Visit developer\u2019s site \u2197', '')}${l.demo_url ? out(l.demo_url, 'Demo', '') : ''}</div>
    <details class="adet"><summary>Details</summary><p>${esc(l.summary)}</p><dl class="facts">${l.kind === 'app' ? '' : `<dt>Developer says it works on</dt><dd>${esc((l.devices || []).map(d => deviceLabel[d === 'mpc-sample' ? 'sample' : d] || d).join(', ') || 'not stated')}</dd>`}
    ${l.support ? `<dt>Support</dt><dd><a href="${esc(l.support.contact)}" rel="noopener noreferrer">contact</a>, answers within ${+l.support.response_days} days</dd>` : ''}<dt>Versions and updates</dt><dd>see the developer\u2019s site</dd></dl></details></article>`;
}
function otherList() {
  const q = O.q.trim().toLowerCase().split(/\s+/).filter(Boolean);
  const list = (D.listings || []).filter(l => listingFits(l) && (!O.kind || l.kind === O.kind) && (!O.price || (O.price === 'free') === isFree(l)) &&
    q.every(w => [l.name, l.author, l.summary, l.style || '', ...(l.tags || [])].join(' ').toLowerCase().includes(w)));
  const by = {name: (a, b) => a.name.localeCompare(b.name), dev: (a, b) => a.author.localeCompare(b.author) || a.name.localeCompare(b.name), price: (a, b) => amount(a) - amount(b) || a.name.localeCompare(b.name)}[O.sort];
  return by ? list.sort(by) : list;
}
function otherRows() {
  const list = otherList();
  $('#ocount').textContent = `${list.length} of ${(D.listings || []).filter(listingFits).length} listings`;
  $('#olist').innerHTML = list.length ? list.map(listingCard).join('') : '<p class="empty">No listings match.</p>';
}
function otherSources() {
  crumbs([['Overview', 'overview'], ['Other Sources', 'other']]);
  const seg = (key, label, items) => `<div class="seg" role="group" aria-label="${label}">${items.map(([v, l]) => `<button type="button" data-o${key}="${v}" aria-pressed="${O[key] === v}">${l}</button>`).join('')}</div>`;
  $('#view').innerHTML = `<div class="head"><div><h1>Other Sources</h1><p class="lead">${OTHER_SUMMARY}</p></div></div>
    <p class="warnbox">${esc(OTHER_BANNER)}</p>
    <div class="devtools"><input id="oq" type="search" placeholder="Name, developer or description" value="${esc(O.q)}" aria-label="Search other sources">
      <select id="osort" aria-label="Sort">${[['', 'As listed'], ['name', 'Name'], ['dev', 'Developer'], ['price', 'Price']].map(([v, l]) => `<option value="${v}"${O.sort === v ? ' selected' : ''}>${l}</option>`).join('')}</select>
      ${seg('kind', 'Kind', [['', 'All'], ['instrument', 'Instruments'], ['effect', 'Effects'], ['app', 'Apps']])}${seg('price', 'Price', [['', 'Free and paid'], ['free', 'Free'], ['paid', 'Paid']])}</div>
    <p class="count" id="ocount"></p><div class="cgrid" id="olist"></div>`;
  otherRows();
}
function overview() {
  crumbs([]);
  const live = E.filter(e => fits(e) && e.tier !== 'experimental');
  // New this week: one tile per developer for the whole week (a developer's days are not split into two tiles).
  const recent = live.filter(e => days(e.ad) <= 7).sort((a, b) => b.ad.localeCompare(a.ad));
  const drops = [], key = {};
  for (const e of recent) { const k = e.a; if (!key[k]) { key[k] = {a: e.a, d: e.ad, m: []}; drops.push(key[k]); } key[k].m.push(e); }
  drops.sort((a, b) => b.d.localeCompare(a.d) || b.m.length - a.m.length);
  const dropTile = g => g.m.length === 1 ? card(g.m[0]) :
    `<a class="drop" href="#dev-${esc(slug(g.a))}"><div class="mosaic">${g.m.slice(0, 4).map(thumb).join('')}</div><div class="body"><h4 class="nm">${esc(g.a)} added ${g.m.length}</h4><p>${esc([...new Set(g.m.map(x => kindLabel[x.k].toLowerCase() + 's'))].join(' and '))}, ${new Set(g.m.map(x => x.ad)).size > 1 ? 'latest ' + ago(g.d) : ago(g.d)}</p><p>${esc(g.m.slice(0, 3).map(x => x.n).join(', '))}${g.m.length > 3 ? ' …' : ''}</p></div></a>`;
  const picks = spread(sorted(live.filter(e => e.ft || (score(e) >= 3 && e.dl > 300)), 'rec')).slice(0, 10);
  const trending = spread(sorted(live.filter(e => e.rc || e.rl), 'trend')).slice(0, 10);
  const updated = spread(sorted(live.filter(e => days(e.up) <= 21 && e.up !== e.ad), 'upd')).slice(0, 12);
  $('#view').innerHTML = `${PMD ? PMD.home() : ''}<p class="kicker">Free, community‑provided features for MPC Standalone</p>
    <div class="pads"><a class="spad" href="#all" style="--c:#f1f0ec"><div class="top">${art('sliders')}<span class="c">${live.length}</span></div><div><b>All Plugins</b><p>Every kind in one list, with filters and sorts.</p></div></a>${SHELVES.map(s => shelfTile(s)).join('')}</div>
    ${(D.apps || []).length ? `<p class="strip"><b>Companion Apps</b> Desktop and phone apps that work alongside your MPC. <a href="#companion">See the ${D.apps.length}</a></p>` : ''}
    <h3>Picks <small>Featured, or the best evidence: device tests, Works for me and likes</small><a href="#all">See all</a></h3><div class="rail">${picks.map(card).join('')}</div>
    ${trending.length ? `<h3>Trending <small>Works for me reports and likes from the last 7 days; a report counts more than a like</small></h3><div class="rail">${trending.map(card).join('')}</div>` : ''}
    <h3>New This Week <small>${recent.length} plugins from ${drops.length} developers; each developer is one tile</small></h3><div class="rail">${drops.map(dropTile).join('')}</div>
    <h3>Recently Updated <small>At most two in a row from one developer</small></h3><div class="rail">${updated.map(card).join('')}</div>
    <h3>Starter Packs <small>Example packs, picked automatically for this prototype</small></h3><div class="tiles">${packs().map(p => `<a class="tile" href="#pack-${p.id}"><div class="art">${art(p.art)}</div><div class="cap"><b>${esc(p.title)}</b><span class="c">${p.m.length}</span><p>${esc(p.desc)}</p></div></a>`).join('')}</div>`;
}
function shelfTile(s) {
  const n = s.soon ? 0 : s.sys ? sysList().length : s.ctl ? ctlTotal() : s.id === 'addin' ? addinTotal() : E.filter(e => e.k === s.id && fits(e) && e.tier !== 'experimental').length;
  return `<a class="spad${s.soon ? ' off' : ''}" href="#shelf-${s.id}" style="${s.c ? '--c:' + s.c : ''}"><div class="top">${art(s.art)}<span class="c">${s.soon ? '3.11' : n}</span></div><div><b>${s.label}</b><p>${s.desc}</p></div></a>`;
}
function packs() {
  const live = sorted(E.filter(e => fits(e) && e.tier !== 'experimental'), 'rec');
  const pick = (pred, styles, n) => { const out = [], used = new Set(); for (const st of styles) { const e = live.find(x => x.st === st && pred(x) && !used.has(x.a)); if (e) { out.push(e); used.add(e.a); } } return out.slice(0, n); };
  return [
    {id: 'first-instruments', title: 'First Instruments', art: 'keys', desc: 'One well-tested instrument per style, each from a different developer.', m: pick(e => e.k === 'instrument', D.styles.instrument.map(s => s.id), 10)},
    {id: 'mix-basics', title: 'Mixing Basics', art: 'sliders', desc: 'Compressor, EQ, reverb, delay, saturation and a mastering tool.', m: pick(e => e.k === 'effect', ['dynamics', 'filter-eq', 'reverb', 'delay', 'distortion', 'mixing', 'lofi-tape', 'modulation'], 8)},
    {id: 'beat-kit', title: 'Beat Making', art: 'pads', desc: 'Drum machines, a sampler, a sequencer and lo-fi colour.', m: pick(e => true, ['drum-machine', 'sampler-rompler', 'groovebox', 'step-sequencer', 'lofi-tape', 'glitch-performance', 'dynamics'], 8)},
    {id: 'gen2-tested', title: 'Tested on Gen2', art: 'screen', desc: 'Every pick has a recorded Gen2 device test.', m: spread(live.filter(e => e.vo.includes('gen2'))).slice(0, 10)}
  ];
}

/* Apps: alternative OS (catalog/device_apps.json), apps that run on the device's own system and take the MPC app's place */
const sysFits = x => x.device === 'mpc-sample' ? devices.includes('sample') : devices.includes('gen1') || devices.includes('gen2');
const sysList = () => (D.systems || []).filter(sysFits);
/* Controllers: controller mappings (catalog/controllers.json, the default kind "controller") or with a helper (catalog/devices/):
   x.native is then 'library' or 'program', and x.builds has a zip per CPU. MPC scripts (kind "script") are not controller mappings:
   they are shown on the Addins shelf under Script, not here. Those are the Lua-only ones of catalog/controllers.json with that kind, and
   the ones with a helper whose entry says "controller": false. */
const ctlArch = {gen1: 'armv7', gen2: 'aarch64'}, ctlArchName = {armv7: 'Gen1 and Force', aarch64: 'Gen2'};
const ctlFits = x => ['gen1', 'gen2'].some(d => devices.includes(d) && (!x.builds || x.builds[ctlArch[d]]));
const ctlList = () => (D.controllers || []).filter(x => x.kind !== 'script' && ctlFits(x));
/* Preload addins tagged `controller` (e.g. one that brings a controller script and needs a library) are on this shelf too; they stay under
   Addins, and install from the same entry. */
const ctlAddins = () => addinPreload().filter(e => (e.tg || []).includes('controller'));
const ctlTotal = () => ctlList().length + ctlAddins().length;
const ctlKind = x => (x.kind === 'script' ? 'MPC script, ' : 'Controller script, ') + ({library: 'includes a native library', program: 'runs a program as root'}[x.native] || 'Lua only, sandboxed');
const ctlWarn = x => !x.native ? [] : [x.native === 'program' ? 'Runs a program as root' : 'Loads a native library into MPC, which runs as root',
  ...(x.flags || []).filter(f => f !== 'runs programs').map(f => FLAG_LABELS[f] || f)];
function ctlInfo(x) {
  const t = x.tested, i = x.install || {}, zips = ['gen1', 'gen2'].filter(d => devices.includes(d) && x.builds && x.builds[ctlArch[d]]).map(d => [ctlArch[d], x.builds[ctlArch[d]]]);   // only for My Devices
  const rows = [x.works_with ? ['Works with', x.works_with.join(', ')] : null, ['Needs', `MPC OS ${i.min_os || '3.11'} or later, with UNVERIFIED CONTROLLER SCRIPTS on`],
    x.models ? ['Made for', x.models.join(', ')] : null, t ? ['Tested', `${t.version || x.version}${t.by ? ' by ' + t.by : ''} on ${t.device}, MPC OS ${t.firmware}${t.controller ? ', with ' + t.controller : ''}, ${t.date}`] : null,
    ['Installs to', `Devices/${i.folder || ''} in MPC Documents (Force Documents on a Force)`], x.native ? ['Install', 'Plugin Manager 3.0.3 or later, or by hand: copy that folder from the zip and restart MPC, or run install.sh over SSH'] : null,
    ['Uninstall', x.native ? 'Remove it in the Plugin Manager (3.0.3 or later), run its uninstall.sh, or delete that folder and restart MPC' : 'Remove it in the Plugin Manager, or delete that folder']].filter(Boolean);
  return {id: x.id, repo: x.repo, title: x.title, author: x.author, shot: x.screenshot, kind: ctlKind(x), version: x.version, summary: x.summary, lic: x.license,
    tested: t ? t.device || t.version : '', dot: '#d6609a', warn: ctlWarn(x), rows, sha: x.builds ? zips.map(([a, f]) => `${f.sha256} (${ctlArchName[a]})`).join(' ') : x.download.sha256,
    buttons: [...(x.builds ? zips.map(([a, f]) => [`Download for ${ctlArchName[a]}`, f.url]) : [['Download', x.download.url]]), ...(x.docs ? [['Guide', x.docs]] : []), ['Release page', x.release]]};
}
const ctlCard = x => appCard(ctlInfo(x));   // the Controllers shelf
function scriptItem(x) {
  const o = ctlInfo(x);
  return {...o, key: x.id, hash: 'script-' + x.id, type: 'script', sig: x.id, src: repoUrl(x), rows: [...o.rows, ['Licence', x.license]],
    facts: [o.tested ? ['Tested ' + o.tested, 'ok', 'Tested on a device by the developer'] : ['Not tested', '', 'No recorded device test'], ...o.warn.slice(1).map(w => [w, 'warn', 'Found in the binary by the release check; not reviewed'])]};
}
function controllersShelf(s) {
  const all = (D.controllers || []).filter(x => x.kind !== 'script'), list = ctlList(), hidden = all.length - list.length;
  const cards = [...list.map(x => [x.title, ctlCard(x)]), ...ctlAddins().map(e => [e.n, card(e)])].sort((a, b) => a[0].localeCompare(b[0])).map(x => x[1]);
  $('#view').innerHTML = `<div class="head"><div><h1>${s.label}</h1><p class="lead">Controller mappings for MPC OS 3.11 and later: pads, faders and lights mapped to the MPC. (MPC scripts that are not controller mappings are on the <a href="#shelf-addin">Addins shelf</a>.) Install them from the Plugin Manager on the device, or download the zip and copy its folder into Devices. MPC skips them unless UNVERIFIED CONTROLLER SCRIPTS is on. A <b>Lua only</b> script runs in MPC's sandbox, with no files, network or programs. One that <b>includes a native library</b> or <b>runs a program</b> is not limited by it: that code runs as root, so read its flags first. Those need Plugin Manager 3.0.3 or later, or a copy by hand.</p></div></div>
    <div class="cgrid">${cards.length ? cards.join('') : `<p class="empty">No controller mappings for ${devLabel()} yet.</p>`}</div>
    ${hidden ? `<p class="note">${hidden} more for other devices. Change My Devices at the top to see ${hidden === 1 ? 'it' : 'them'}.</p>` : ''}
    <p class="note" id="submit-controller">Written a controller script? <a href="workflow.html#a-controller-script">How to list it</a>: package it, test it on an MPC running 3.11 or later, and open a pull request. A coding agent can do the checking and drafting for you.</p>`;
}
/* Addins: anything that extends MPC OS, of three types: Preload (catalog addin entries: libraries MPC loads at start through LD_PRELOAD,
   they run as root), Script (kind "script": scripts that work inside a project; Lua only ones in MPC's sandbox, or with a helper) and
   Device patch (catalog/patches.json, run by hand). The data stays where it is; the shelf works out the type from where the entry lives. */
const ADDIN_TYPES = [
  ['preload', 'Preload', 'chain', 'Libraries MPC loads into its process at start through LD_PRELOAD. They run as root, with full access to the device.'],
  ['script', 'Script', 'steps', "Scripts that work inside a project and map no MIDI controller. A Lua only one runs in MPC's sandbox, with no files, network or programs; one with a native library or a program is not limited by it, and its card says so."],
  ['patch', 'Device patch', 'jagged', 'Community patches that change the device itself; each has a guide and is run by hand.']
];
const addinPreload = () => E.filter(e => e.k === 'addin' && fits(e) && e.tier !== 'experimental');
const addinScripts = () => (D.controllers || []).filter(x => x.kind === 'script' && ctlFits(x));
const addinPatches = () => D.patches || [];
const addinCount = t => t === 'script' ? addinScripts().length : t === 'patch' ? addinPatches().length : addinPreload().length;
const addinTotal = () => addinCount('preload') + addinCount('script') + addinCount('patch');
/* The type tiles filter the one grid below them; the chosen one, tapped again, shows every type. */
function addinTypeTiles(on) {
  return `<div class="tiles mini">${ADDIN_TYPES.map(([id, label, artName]) => `<a class="tile" href="${on === id ? '#shelf-addin' : '#atype-' + id}"${on === id ? ' aria-current="true"' : ''}><div class="art">${art(artName)}</div><div class="cap"><b>${esc(label)}</b><span class="c">${addinCount(id)}</span></div></a>`).join('')}</div>`;
}
const ADDIN_NOTES = {
  preload: '<p class="note">Made a library MPC loads at start? <a href="https://github.com/open-mpc/mpc-vst-plugins/blob/main/docs/ADDINS.md">How to list an addin</a> (package it, test it on an MPC, and open a pull request).</p>',
  script: '<p class="note">Written a script that is not a controller mapping? <a href="workflow.html#a-controller-script">How to list it</a>: set <code>kind: "script"</code>, package it with <code>package_controller.py --kind script</code>, test it on an MPC running 3.11 or later, and open a pull request.</p>'
};
/* One grid of every type, or of type `t`: preload libraries and scripts together by name, then the patches under their warning. */
function addinsView(t) {
  const s = SHELVES.find(x => x.id === 'addin'), T = ADDIN_TYPES.find(x => x[0] === t);
  crumbs([['Overview', 'overview'], [s.label, 'shelf-addin'], ...(T ? [[t === 'patch' ? 'Device Patches' : T[1], t === 'patch' ? 'patches' : 'atype-' + t]] : [])]);
  const named = [...(!T || t === 'preload' ? addinPreload().map(e => [e.n, card(e)]) : []), ...(!T || t === 'script' ? addinScripts().map(x => [x.title, itemCard(scriptItem(x))]) : [])]
    .sort((a, b) => a[0].localeCompare(b[0])).map(x => x[1]);
  const pats = !T || t === 'patch' ? addinPatches() : [];
  const lead = T ? T[3] + (t === 'script' ? ' They install into Devices/ from the Plugin Manager (one with a helper needs 3.0.3 or later), or copy the folder there from the zip. MPC skips them unless UNVERIFIED CONTROLLER SCRIPTS is on.' : '')
    : 'Anything that extends MPC OS, in three types: <b>Preload</b>, libraries MPC loads into its process at start (they run as root); <b>Script</b>, scripts that work inside a project (some add a native library or a program that runs as root); and <b>Device patch</b>, community changes to the device itself. Tap a type to show only that one.';
  const hidden = t === 'script' ? (D.controllers || []).filter(x => x.kind === 'script').length - addinScripts().length : 0;
  const html = named.join('') + (pats.length ? `<p class="warnbox wide">${PATCH_WARNING}</p>` + pats.map(x => itemCard(patchItem(x))).join('') : '');
  $('#view').innerHTML = `<div class="head"><div><h1>${s.label}</h1><p class="lead">${lead}</p></div></div>
    ${addinTypeTiles(T ? t : '')}
    ${html ? `<div class="grid agrid">${html}</div>` : addinEmpty(t === 'script' ? 'MPC scripts' : t === 'preload' ? 'preload addins' : 'addins')}
    ${hidden ? `<p class="note">${hidden} more for other devices. Change My Devices at the top to see ${hidden === 1 ? 'it' : 'them'}.</p>` : ''}
    ${ADDIN_NOTES[t] || ''}`;
}
function addinsType(t) {
  if (!ADDIN_TYPES.some(x => x[0] === t)) return notFound();
  addinsView(t);
}
function appsShelf(s) {
  const all = D.systems || [], list = sysList(), hidden = all.length - list.length;
  const card = x => {
    const warn = [...(x.flags && x.flags.root ? ['Runs as root'] : []), ...(x.flags && x.flags.kernel_modules ? ['Loads kernel modules'] : []), ...(x.flags && x.flags.usb_gadget ? ['Changes the USB gadget'] : []),
      ...((x.flags && x.flags.network) || []).map(n => `Network service on port ${n.port} (${n.auth ? 'with auth' : 'no auth'}): ${n.purpose}`),
      ...(x.mpc_settings ? ['Changes MPC settings'] : [])];
    const t = x.tested;
    const rows = [x.models ? ['Runs on', x.models.join(', ')] : null, x.stock_firmware ? ['Stock firmware', x.stock_firmware.map(f => f.version).join(', ')] : x.install ? ['Needs', `MPC OS ${x.install.min_os} or later`] : null,
      t ? ['Tested', `${t.version} by ${t.by} on ${t.device ? t.device + ', ' : ''}${x.kind === 'tool' ? 'MPC OS' : 'stock'} ${t.firmware}, ${t.date}`] : null, x.boot_skip ? ['Skip at boot', x.boot_skip] : null, x.uninstall ? ['Uninstall', x.uninstall] : null,
      ['Writes outside its folder', x.writes_outside.join(', ') || 'nothing'], x.bundled_plugins ? ['Bundled plugins', x.bundled_plugins.map(b => `${b.id} ${b.version}`).join(', ')] : null,
      x.mpc_settings ? ['Changes MPC settings', x.mpc_settings.map(m => `${m.name}: ${m.purpose}`).join('; ')] : null,
      x.mpc_settings && x.mpc_settings_reviewed ? ['Settings reviewed', `${x.mpc_settings_reviewed.by}, ${x.mpc_settings_reviewed.date}`] : null,
      x.flags_reviewed && (x.flags && (x.flags.root || x.flags.kernel_modules || x.flags.usb_gadget || (x.flags.network || []).length)) ? ['Flags reviewed', `${x.flags_reviewed.by}, ${x.flags_reviewed.date}`] : null].filter(Boolean);
    return appCard({id: x.id, repo: x.repo, title: x.title, author: x.author, shot: x.screenshot, kind: x.device === 'mpc-sample' ? 'MPC Sample OS' : x.kind === 'tool' ? 'Launcher app' : 'Alternative OS', version: x.version, summary: x.summary, lic: x.license,
      tested: t ? t.device || t.version : '', dot: '#8a6bd6', warn, rows, sha: x.download.sha256,
      buttons: [['Download', x.download.url], ...(x.docs ? [['Install guide', x.docs]] : []), ['Release page', x.release]]});
  };
  $('#view').innerHTML = `<div class="head"><div><h1>${s.label}</h1><p class="lead">Apps for the device's own system, shown as MPC's launcher tiles. An alternative OS takes the MPC app's place while it runs; restart the MPC and the stock app is back. A launcher app runs beside it. The site installs none of them: each card shows the reviewed flags, what it writes and how to undo it before you download. The Plugin Manager installs the launcher apps (it checks the sha256 first).</p></div></div>
    <div class="cgrid">${list.length ? list.map(card).join('') : `<p class="empty">Nothing for ${devLabel()} yet.</p>`}</div>
    ${hidden ? `<p class="note">${hidden} more for other devices. Change My Devices at the top to see ${hidden === 1 ? 'it' : 'them'}.</p>` : ''}
    <p class="note">Made a launcher app, or an alternative OS? <a href="workflow.html#a-launcher-app">How to list a launcher app</a> (the Plugin Manager installs it) or <a href="workflow.html#an-alternative-os">an alternative OS</a> (listed with its warnings).</p>`;
}
function shelf(id) {
  const s = SHELVES.find(x => x.id === id);
  if (!s) return overview();
  crumbs([['Overview', 'overview'], [s.label, 'shelf-' + id]]);
  if (s.sys) return appsShelf(s);
  if (s.ctl) return controllersShelf(s);
  if (id === 'addin') return addinsView();
  if (s.soon) {
    $('#view').innerHTML = `<h1>${s.label}</h1><p class="lead">${s.desc} MPC OS 3.11 reads these in the formats of Akai's SDK; the catalog will list and install them like plugins. No entries yet.</p>
      <div class="tiles">${SOON_STYLES[id].map(([l, a]) => `<div class="tile off"><div class="art">${art(a)}</div><div class="cap"><b>${tc(l)}</b><span class="c">0</span></div></div>`).join('')}</div>
      <p class="note">The shelf shows how the new content kinds sit beside plugins. See the content-types plan for formats, install targets and trust tiers.</p>`;
    return;
  }
  if (F.kind !== id) F = {...F0, kind: id, view: F.view};
  const live = E.filter(e => e.k === id && fits(e) && e.tier !== 'experimental');
  const st = (D.styles[id] || []).map(x => ({...x, n: live.filter(e => e.st === x.id).length})).filter(x => x.n).sort((a, b) => b.n - a.n);
  const head = `<div class="head"><div><h1>${s.label}</h1><p class="lead">${live.length} for ${devLabel()} in ${st.length} styles. Jump to a style, or scroll through them all below.</p></div></div>
    <div class="tiles mini">${st.map(x => `<a class="tile" href="#style-${id}-${x.id}"><div class="art">${art(ART[x.id])}</div><div class="cap"><b>${esc(tc(x.label))}</b><span class="c">${x.n}</span></div></a>`).join('')}</div>
    <h2 class="all">All ${s.label}</h2>`;
  grid('', [['Overview', 'overview'], [s.label, 'shelf-' + id]], head);
}

function dropdown(name, label, value, options, searchable) {
  const on = value && value.length ? ' data-on' : '';
  const open = openMenu === name;
  return `<div class="dd"><button type="button" data-dd="${name}" aria-expanded="${open}"${on}>${esc(label)}</button>${open ? `<div class="menu" role="listbox">${searchable ? `<input type="search" id="dd-${name}" placeholder="Search ${esc(label.toLowerCase())}" autocomplete="off">` : ''}<div id="ddl-${name}">${options}</div></div>` : ''}</div>`;
}
function opts(name, items, cur) {
  return items.map(([v, l, n]) => `<button type="button" class="opt" data-set="${name}" data-v="${esc(v)}" aria-pressed="${Array.isArray(cur) ? cur.includes(v) : cur === v}">${esc(l)}${n != null ? `<span>${n}</span>` : ''}</button>`).join('');
}
/* MPC scripts live beside the controller scripts, not in E: a search lists them above the plugins. A filter they have no value for leaves them out. */
const scriptHits = () => !F.q || (F.kind && F.kind !== 'addin') || F.style || F.tags.length || F.source || F.tested ? []
  : addinScripts().filter(x => (!F.dev || x.author === F.dev) && matchQ({n: x.title, a: x.author, sum: x.summary, tg: [], k: 'addin', st: ''}, F.q));
function grid(title, crumb, head) {
  crumbs(crumb);
  const base = filtered();
  const count = (field, ign) => { const m = {}; for (const e of filtered(F, ign)) { for (const v of [].concat(e[field])) m[v] = (m[v] || 0) + 1; } return m; };
  const kinds = count('k', 'kind'), sts = count('st', 'style'), dv = count('a', 'dev'), tg = count('tg', 'tags'), srcs = count('src', 'source');
  const styleOpts = (F.kind ? D.styles[F.kind] : Object.entries(D.styles).flatMap(([k, v]) => v.map(s => ({...s, k}))))
    .filter((s, i, a) => sts[s.id] && a.findIndex(x => x.id === s.id) === i).map(s => [s.id, s.label, sts[s.id]]);
  const tagOpts = D.tagGroups.map(g => { const t = g.tags.filter(x => tg[x]).sort((a, b) => tg[b] - tg[a]); return t.length ? `<h4>${esc(tc(g.label))}</h4>` + opts('tags', t.map(x => [x, x, tg[x]]), F.tags) : ''; }).join('');
  const devOpts = Object.keys(dv).sort((a, b) => dv[b] - dv[a]).map(a => [a, a, dv[a]]);
  const SORTS = [['rec', 'Recommended'], ['trend', 'Trending'], ['working', 'Most Works for me'], ['liked', 'Most liked'], ['new', 'Newest'], ['upd', 'Recently updated'], ['dl', 'Most downloaded'], ['shuffle', 'Shuffle of the day'], ['name', 'Name'], ['dev', 'Developer']];
  let list = sorted(base, F.sort);
  if (F.spread && !['name', 'dev'].includes(F.sort)) list = spread(list);
  const items = fold(list, F);
  const onShelf = location.hash.slice(1) === 'shelf-' + F.kind || (location.hash === '#patches' && F.kind === 'addin');
  const pills = [F.kind && !onShelf && ['kind', kindLabel[F.kind]], F.style && ['style', styleOptLabel(F.style)], F.dev && ['dev', F.dev], F.source && ['source', F.source === 'closed' ? 'Closed source' : 'Open source'],
    F.tested && ['tested', F.tested === 'mine' ? 'Tested on ' + devLabel() : 'Tested on any device'], F.q && ['q', '“' + F.q + '”'], ...F.tags.map(t => ['tag:' + t, t])].filter(Boolean);
  const scripts = scriptHits();
  $('#view').innerHTML = `${head || `<div class="head"><div><h1>${esc(title)}</h1></div></div>`}
  <div class="bar fbar">
    ${dropdown('kind', F.kind ? kindLabel[F.kind] : 'Kind', F.kind, opts('kind', [['', 'All kinds'], ...['instrument', 'effect', 'midi', 'addin'].filter(k => kinds[k]).map(k => [k, kindLabel[k], kinds[k]])], F.kind))}
    ${dropdown('style', F.style ? styleOptLabel(F.style) : 'Style', F.style, opts('style', [['', 'All styles'], ...styleOpts], F.style))}
    ${dropdown('tags', F.tags.length ? 'Tags · ' + F.tags.length : 'Tags', F.tags, tagOpts, true)}
    ${dropdown('dev', F.dev || 'Developer', F.dev, opts('dev', [['', 'All developers'], ...devOpts], F.dev), true)}
    ${dropdown('tested', F.tested ? 'Tested' : 'Quality', F.tested, opts('tested', [['', 'Anything listed'], ['mine', 'Tested on my ' + devLabel()], ['any', 'Tested on any device']], F.tested))}
    ${dropdown('source', F.source ? (F.source === 'closed' ? 'Closed source' : 'Open source') : 'Source', F.source, opts('source', [['', 'Open and closed'], ['open', 'Open source', srcs.open], ['closed', 'Closed source', srcs.closed]], F.source))}
    <div class="right"><button class="ghost ftog" type="button" data-ftog>Filters${pills.length ? ' · ' + pills.length : ''}</button>${dropdown('sort', 'Sort: ' + SORTS.find(s => s[0] === F.sort)[1], '', opts('sort', SORTS, F.sort))}
    <div class="seg" role="group" aria-label="View"><button type="button" data-view="grid" aria-pressed="${F.view === 'grid'}">Grid</button><button type="button" data-view="list" aria-pressed="${F.view === 'list'}">List</button></div></div>
  </div>
  <div class="bar fchk"><label class="chk"><input type="checkbox" id="spread" ${F.spread ? 'checked' : ''}>Spread developers</label><label class="chk"><input type="checkbox" id="exp" ${F.exp ? 'checked' : ''}>Show experimental</label>
    <div class="right"><button class="ghost" type="button" id="save">Save this filter</button>${pills.length ? '<button class="ghost" type="button" id="clear">Clear all</button>' : ''}</div></div>
  ${pills.length ? `<div class="pills">${pills.map(([k, l]) => `<button class="pill" type="button" data-rm="${esc(k)}">${esc(l)}</button>`).join('')}</div>` : ''}
  ${scripts.length ? `<h2 class="all">Scripts <small>${scripts.length}</small></h2><div class="grid">${scripts.map(x => itemCard(scriptItem(x))).join('')}</div>` : ''}
  <p class="count">${base.length} plugins${items.length !== base.length ? `, shown as ${items.length} cards (collections fold into one)` : ''}</p>
  ${items.length ? (F.view === 'grid'
      ? `<div class="grid">${items.slice(0, shown).map(x => x.c ? collCard(x.c, x.m) : card(x)).join('')}</div>`
      : `<div class="list">${items.slice(0, shown).flatMap(x => x.c ? x.m : [x]).map(row).join('')}</div>`)
    : scripts.length ? '' : '<div class="empty">Nothing matches. Remove a filter, or turn on experimental entries.</div>'}
  ${items.length > shown ? `<button class="more" type="button" id="more">Show more (${items.length - shown} left)</button>` : ''}`;
  const inp = openMenu && document.getElementById('dd-' + openMenu);
  if (inp) { inp.focus(); inp.addEventListener('input', () => { const w = inp.value.toLowerCase(); for (const b of document.querySelectorAll('#ddl-' + openMenu + ' .opt')) b.hidden = !b.textContent.toLowerCase().includes(w); for (const h of document.querySelectorAll('#ddl-' + openMenu + ' h4')) { let n = h.nextElementSibling, any = false; while (n && n.tagName !== 'H4') { if (!n.hidden) any = true; n = n.nextElementSibling; } h.hidden = !any; } }); }
}
const styleOptLabel = id => (Object.values(D.styles).flat().find(s => s.id === id) || {}).label || id;

function plugin(id) {
  const e = byId[id];
  if (!e) return notFound();
  const s = SHELVES.find(x => x.id === e.k);
  crumbs([['Overview', 'overview'], [s.label, 'shelf-' + e.k], [tc(styleLabel[e.k + ':' + e.st] || e.st), `style-${e.k}-${e.st}`], [e.n, 'p-' + e.id]]);
  const g = gens(e), miss = e.bm.filter(b => b !== 'cpu-bench');
  const more = spread(sorted(E.filter(x => x.a === e.a && x.id !== e.id && x.tier !== 'experimental'), 'rec')).slice(0, 8);
  const similar = spread(sorted(E.filter(x => x.st === e.st && x.k === e.k && x.a !== e.a && fits(x) && x.tier !== 'experimental'), 'rec')).slice(0, 8);
  $('#view').innerHTML = `<div class="detail"><div>
    <h1>${esc(e.n)}</h1><p class="lead">by <a href="#dev-${esc(slug(e.a))}">${esc(e.a)}</a> · ${esc(styleLabel[e.k + ':' + e.st] || e.st)} ${kindLabel[e.k].toLowerCase()}${e.col && colls[e.col] ? ` · in <a href="#c-${esc(e.col)}">${esc(colls[e.col].title)}</a>` : ''}${e.src === 'closed' ? ' ' + closedBadge(e, true) : ''}</p>
    <div class="shot">${sharp(e)}</div>
    <p>${esc(e.sum)}</p>
    <div class="chips">${e.tg.map(t => `<button type="button" data-tag="${esc(t)}">${esc(t)}</button>`).join('')}</div>
    <h3>What's New in ${esc(e.ver)} <small>${esc(e.up || '')}, ${ago(e.up)}</small></h3>
    ${notesHtml(e.notes)}
    <details class="comm"><summary><h3>Community</h3></summary><div id="community"><p class="loading">Loading reports…</p></div></details>
    <h3>Versions and issues</h3><div id="ghsum"></div><div class="scroll"><table id="vtable"><thead><tr><th>Version</th><th>Released</th><th>Downloads</th><th>Working</th><th>Issues</th></tr></thead><tbody>${e.hist.map(h => `<tr data-v="${esc(h.v)}"><td>${esc(h.v)}</td><td>${esc(h.d || '')}</td><td>${kfmt(h.dl || 0)}</td><td class="wk"></td><td class="is"></td></tr>`).join('')}</tbody></table></div>
  </div><div>
    ${closedWarn(e)}<div class="acts"><div class="main">${PMD ? '' : `<button class="btn primary" type="button" data-install="${esc(e.id)}">Send to my MPC</button>`}${dlMenu(e)}</div>
      <div class="sec">${e.src === 'closed' ? '' : srcBtn(repoUrl(e))}${tipBtn(e.tip, e.a)}<button class="btn" type="button" data-bm="${esc(e.id)}" aria-pressed="${bookmarks.has(e.id)}">${bookmarks.has(e.id) ? 'Bookmarked' : 'Bookmark'}</button>${followBtn(e.id)}${PMD ? '' : `<button class="btn" type="button" data-share="${esc(e.id)}">Copy link</button>`}</div></div>
    <p class="note signnote">Follow adds new releases to your feed (sign in), or use <a href="${FEED}${esc(e.id)}.xml">this plugin's own feed</a> in any feed reader.</p>
    <div class="panel ev"><h4>Evidence</h4>
      <div class="sigs">
        <div><span class="k">Tested</span><span class="v">${g.map(x => e.vo.includes(x) ? `<b class="ok">${deviceLabel[x]} ✓</b>` : `<span class="no">${deviceLabel[x]}: not yet</span>`).join('')}</span></div>
        <div><span class="k">Works for me</span><span class="v">${wfCount(e) ? `<b class="ok">${wfCount(e)}</b> ${wfCount(e) === 1 ? 'person' : 'people'}` : '<span class="no">No reports yet</span>'}</span>${wfCount(e) ? `<span class="s">${e.wfv ? e.wfv + ' on ' + esc(e.ver) : 'none yet on ' + esc(e.ver)}</span>` : ''}</div>
        <div><span class="k">Likes</span><span class="v"><button class="like" type="button" data-like="${esc(e.id)}" aria-pressed="${liked.has(e.id)}">${ICON.heart}<span>${likes(e)}</span></button></span></div>
      </div>
      <div class="rep">${PMD ? PMD.report(e) : `<button class="btn" type="button" data-report="${esc(e.id)}">${myReports(e.id).length ? 'Reported ✓' : 'Works for me'}</button>`}<small>A community report, not hardware verification.</small></div>
      <details class="evmore"><summary>Details</summary><dl class="facts">
      <dt>Kept up</dt><dd>Updated ${ago(e.up)}, ${e.iss} open issue${e.iss === 1 ? '' : 's'}${e.arch ? ', repo archived' : ''}</dd>
      <dt>CPU</dt><dd>${e.cpu ? ({PASS: 'Light', WARN: 'Medium', FAIL: 'Heavy'})[e.cpu] + ' (bench)' : 'No bench figure yet'}</dd>
      <dt>Downloads</dt><dd>${e.dl.toLocaleString()} across all versions</dd>
      <dt>Builds</dt><dd>${e.g2 ? 'Gen1 and Gen2' : g.includes('sample') ? 'MPC Sample' : 'Gen1 only'}${e.min_os ? ', MPC OS ' + esc(e.min_os) + '+' : ''}</dd>
      <dt>Licence</dt><dd>${esc(e.lic)}${e.repo && e.src === 'closed' ? ` · <a href="${esc(repoUrl(e))}">releases</a>` : ''}</dd>
    </dl></details>${miss.length ? `<div class="improve"><h5>To improve this listing</h5><ul class="miss">${miss.map(b => `<li>${esc(D.bar[b] || b)}</li>`).join('')}</ul></div>` : ''}</div>
  </div></div>
  ${more.length ? `<h3>More from ${esc(e.a)}<a href="#dev-${esc(slug(e.a))}">All ${E.filter(x => x.a === e.a).length}</a></h3><div class="rail">${more.map(card).join('')}</div>` : ''}
  ${similar.length ? `<h3>Other ${esc(tc(styleLabel[e.k + ':' + e.st] || e.st))} Plugins</h3><div class="rail">${similar.map(card).join('')}</div>` : ''}`;
}

function developer(s) {
  const name = devs.find(d => slug(d.a) === s)?.a;
  if (!name) return notFound();
  crumbs([['Developers', 'developers'], [name, 'dev-' + s]]);
  const mine = E.filter(e => e.a === name), tested = mine.filter(e => e.vo.length).length;
  const cs = Object.values(colls).filter(c => c.author === name);
  const DS = [['rec', 'Recommended'], ['dl', 'Downloads'], ['working', 'Works for me'], ['liked', 'Likes'], ['new', 'Newest'], ['upd', 'Updated'], ['name', 'Name']];
  const loose = sorted(mine.filter(e => !e.col), devSort);
  const wf = mine.reduce((t, e) => t + e.wf, 0), lk = mine.reduce((t, e) => t + likes(e), 0);
  $('#view').innerHTML = `<div class="head"><div><h1>${esc(name)}</h1><p class="lead">${mine.length} plugins${cs.length ? ` in ${cs.length} collection${cs.length > 1 ? 's' : ''} and ${loose.length} on their own` : ''} · ${tested} tested · ${kfmt(mine.reduce((t, e) => t + e.dl, 0))} downloads · ${wf} Works for me · ${lk} likes</p></div>
    ${tipBtn((mine.find(e => e.tip) || {}).tip, name)}<button class="btn${follows.has(name) ? ' primary' : ''}" type="button" data-follow="${esc(name)}">${follows.has(name) ? 'Following' : 'Follow'}</button></div>
    ${cs.length ? `<h3>Collections</h3><div class="grid">${cs.map(c => collCard(c, E.filter(e => e.col === c.id))).join('')}</div>` : ''}
    <div class="head" style="margin-top:28px"><h3 style="margin:0">Plugins <small>${loose.length}</small></h3>
      <select class="devsel" data-devsortsel aria-label="Sort">${DS.map(([v, l]) => `<option value="${v}"${devSort === v ? ' selected' : ''}>${l}</option>`).join('')}</select><div class="seg devseg" role="group" aria-label="Sort">${DS.map(([v, l]) => `<button type="button" data-devsort="${v}" aria-pressed="${devSort === v}">${l}</button>`).join('')}</div></div>
    <div class="grid" style="margin-top:14px">${loose.map(card).join('')}</div>`;
}
function collection(id) {
  const c = colls[id];
  if (!c) return notFound();
  crumbs([['Developers', 'developers'], [c.author, 'dev-' + slug(c.author)], [c.title, 'c-' + id]]);
  const m = sorted(E.filter(e => e.col === id), 'name');
  $('#view').innerHTML = `<div class="head"><div><h1>${esc(c.title)}</h1><p class="lead">${esc(c.summary)}</p></div><div class="btns"><button class="btn primary" type="button" data-install="${esc(id)}">Send all ${m.length} to my MPC</button>${followAllBtn(id)}</div></div>
    <p class="note signnote">Updates: <b>Follow all</b> follows each of the ${m.length} plugins (needs a sign-in), or add <a href="${FEED}c/${esc(id)}.xml">this collection's feed</a> to any feed reader, no account.</p>
    ${['instrument', 'midi', 'effect', 'addin'].map(k => { const x = m.filter(e => e.k === k); return x.length ? `<h3>${SHELVES.find(s => s.id === k).label} <small>${x.length}</small></h3><div class="grid">${x.map(card).join('')}</div>` : ''; }).join('')}`;
}
function pack(id) {
  const p = packs().find(x => x.id === id);
  if (!p) return notFound();
  crumbs([['Overview', 'overview'], ['Starter Packs', 'overview'], [p.title, 'pack-' + id]]);
  $('#view').innerHTML = `<div class="head"><div><h1>${esc(p.title)}</h1><p class="lead">${esc(p.desc)}</p></div><button class="btn primary" type="button" data-install="${esc(id)}">Send all ${p.m.length} to my MPC</button></div>
    <p class="note">Example pack picked automatically from the catalog. Real packs would be curated JSON files in the registry.</p><div class="grid" style="margin-top:14px">${p.m.map(card).join('')}</div>`;
}
const DEVSORTS = [['n', 'Plugins', 'plugins'], ['dl', 'Downloads', 'downloads'], ['wf', 'Works for me', 'Works for me'], ['lk', 'Likes', 'likes'], ['t', 'Tested', 'tested'], ['ad', 'Newest', ''], ['a', 'Name', '']];
let devsSort = 'n', devsView = 'bars', devsQ = '', devsF = 'all';
const DEVFILTERS = [['all', 'Everyone'], ['active', 'Updated in the last 30 days'], ['tested', 'Has device-tested plugins']];
function devsData() {
  const [key, , unit] = DEVSORTS.find(x => x[0] === devsSort), q = devsQ.trim().toLowerCase();
  const list = devs.filter(d => (!q || d.a.toLowerCase().includes(q)) && (devsF === 'all' || (devsF === 'active' ? days(d.up) <= 30 : d.t > 0)))
    .sort((x, y) => key === 'a' ? x.a.localeCompare(y.a) : key === 'ad' ? y.ad.localeCompare(x.ad) : y[key] - x[key] || y.dl - x.dl);
  return {key, unit, list};
}
function devsRows() {
  const {key, unit, list} = devsData();
  if (!list.length) return '<p class="lead">No developer matches.</p>';
  if (devsView === 'bars') {
    const max = Math.max(1, ...list.map(d => typeof d[key] === 'number' ? d[key] : 0));
    const val = d => key === 'ad' ? `<b>${ago(d.ad)}</b>newest plugin` : key === 'a' ? `<b>${d.n}</b>plugins` : `<b>${key === 'dl' ? kfmt(d.dl) : d[key]}</b>${unit}`;
    return list.map(d => `<a class="devrow" href="#dev-${esc(slug(d.a))}"><div><b>${esc(d.a)}</b><br><small>${d.n} plugins · ${d.t} tested · ${kfmt(d.dl)} downloads · ${d.wf} working · ${d.lk} likes</small></div><div class="barw">${typeof d[key] === 'number' ? `<i style="width:${d[key] / max * 100}%"></i>` : ''}</div><div class="v">${val(d)}</div></a>`).join('');
  }
  return `<div class="devgrid">${list.map(d => `<article class="devcard"><a class="dvhead" href="#dev-${esc(slug(d.a))}"><b>${esc(d.a)}</b><small>${d.n} plugin${d.n === 1 ? '' : 's'} · last update ${ago(d.up)}</small></a>
    <div class="dvthumbs">${d.top.map(e => `<a href="#p-${esc(e.id)}" title="${esc(e.n)}">${thumb(e)}</a>`).join('')}</div>
    <dl class="dvstats"><div><dt>Downloads</dt><dd>${kfmt(d.dl)}</dd></div><div><dt>Works for me</dt><dd>${d.wf}</dd></div><div><dt>Likes</dt><dd>${d.lk}</dd></div></dl>
    <div class="dvtest" title="${d.t} of ${d.n} plugins tested on a device by the developer"><span><i style="width:${d.t / d.n * 100}%"></i></span>Tested ${d.t} of ${d.n}</div>
    <div class="dvfoot"><small>${d.g2 ? 'Gen2 ' + d.g2 : ''}${d.g2 && d.g1 ? ' · ' : ''}${d.g1 ? 'Gen1-only ' + d.g1 : ''}</small><button class="btn${follows.has(d.a) ? ' primary' : ''}" type="button" data-follow="${esc(d.a)}">${follows.has(d.a) ? 'Following' : 'Follow'}</button></div></article>`).join('')}</div>`;
}
function developers() {
  crumbs([['Developers', 'developers']]);
  const sum = k => devs.reduce((t, d) => t + d[k], 0);
  const stat = (v, l) => `<div><b>${v}</b><span>${l}</span></div>`;
  $('#view').innerHTML = `<div class="head"><div><h1>Developers</h1><p class="lead">${devs.length} people and teams publish to the catalog. Follow one to see their new plugins in your feed.</p></div></div>
    <div class="devtotals">${stat(devs.length, 'developers')}${stat(sum('n'), 'plugins')}${stat(sum('dl') >= 1e6 ? (sum('dl') / 1e6).toFixed(1) + 'M' : kfmt(sum('dl')), 'downloads')}${stat(sum('t'), 'tested on a device')}${stat(sum('wf'), 'Works for me')}${stat(sum('lk'), 'likes')}</div>
    <div class="devtools"><input id="devq" type="search" placeholder="Find a developer" value="${esc(devsQ)}" aria-label="Find a developer">
      <select id="devf" aria-label="Show">${DEVFILTERS.map(([v, l]) => `<option value="${v}"${devsF === v ? ' selected' : ''}>${l}</option>`).join('')}</select>
      <div class="seg" role="group" aria-label="View">${[['bars', 'Compare'], ['cards', 'Cards']].map(([v, l]) => `<button type="button" data-devsview="${v}" aria-pressed="${devsView === v}">${l}</button>`).join('')}</div></div>
    <div class="seg" role="group" aria-label="Sort developers" style="margin:4px 0 12px;display:inline-flex;flex-wrap:wrap">${DEVSORTS.map(([v, l]) => `<button type="button" data-devssort="${v}" aria-pressed="${devsSort === v}">${l}</button>`).join('')}</div>
    <div id="devlist">${devsRows()}</div>`;
}
function listPage(title, ids, emptyText) {
  const list = ids.map(i => byId[i] ? card(byId[i]) : (o => o && itemCard(o))(itemByKey(i))).filter(Boolean);
  $('#view').innerHTML = `<h1>${title}</h1>` + (list.length ? `<div class="grid" style="margin-top:20px">${list.join('')}</div>` : `<div class="empty">${emptyText}</div>`);
}
function saved() {
  crumbs([['Saved Filters', 'saved']]);
  const s = store.get('saved', []);
  $('#view').innerHTML = `<h1>Saved Filters</h1><p class="lead">Up to four sync to the Plugin Manager's saved-filter button when you are signed in.</p>` +
    (s.length ? `<div class="tiles">${s.map((x, i) => `<a class="tile" href="#all" data-load="${i}"><div class="cap"><b>${esc(x.name)}</b><span class="c">${filtered({...F0, ...x.f}).length}</span><p>${esc(x.desc)}</p></div></a>`).join('')}</div>`
      : '<div class="empty">No saved filters yet. Set some filters on any list and press “Save this filter”.</div>');
}
function planned(title, text) { crumbs([[title, '']]); $('#view').innerHTML = `<h1>${title}</h1><div class="empty">${text}</div>`; }
function notFound() { $('#view').innerHTML = '<h1>Not Found</h1><p class="lead"><a href="#overview">Back to the overview</a></p>'; }

function describe(f) {
  return [f.kind && kindLabel[f.kind], f.style && styleOptLabel(f.style), f.dev, f.tested && 'tested', f.source, f.q && '“' + f.q + '”', ...f.tags].filter(Boolean).join(' · ') || 'Everything';
}

// Day / Night: a stored choice wins; otherwise the device's (or the viewer's) dark-mode setting decides.
const isNight = () => { const m = document.documentElement.dataset.mode; if (m) return m === 'night';
  const t = document.documentElement.dataset.theme; return t ? t === 'dark' : matchMedia('(prefers-color-scheme: dark)').matches; };
function paintMode() {
  const n = isNight(), b = document.getElementById('mode');
  b.innerHTML = n ? '<svg viewBox="0 0 24 24" aria-hidden="true"><circle cx="12" cy="12" r="4.5" fill="currentColor"/><path d="M12 2v3M12 19v3M2 12h3M19 12h3M4.9 4.9l2.1 2.1M17 17l2.1 2.1M4.9 19.1L7 17M17 7l2.1-2.1" stroke="currentColor" stroke-width="2" stroke-linecap="round"/></svg>Day'
                  : '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M20 14.5A8 8 0 0 1 9.5 4a8 8 0 1 0 10.5 10.5z" fill="currentColor"/></svg>Night';
  b.setAttribute('aria-label', n ? 'Switch to day' : 'Switch to night');
}
{ const m = store.get('mode', ''); if (m) document.documentElement.dataset.mode = m; paintMode(); }
function syncDev() { for (const b of document.querySelectorAll('[data-devt]')) b.setAttribute('aria-pressed', devices.includes(b.dataset.devt)); }
/* Links made for the current site (#p=<id> from share pages and the Plugin Manager, #c=<id>, #tab=<section>, #q=<text>, #plat=sample) open the same thing here,
   so nothing that was shared breaks when this layout replaces it. Anything else with an = (a sign-in token, say) is left to the current site. */
const LEGACY_TABS = {instrument: 'shelf-instrument', effect: 'shelf-effect', midi: 'shelf-midi', addin: 'shelf-addin', devapps: 'shelf-apps', other: 'other', patches: 'patches', apps: 'companion', all: 'all'};
function legacyHash(raw) {
  if (!raw.includes('=')) return null;
  const q = {};
  for (const kv of raw.split('&')) { const i = kv.indexOf('='); if (i > 0) { try { q[kv.slice(0, i)] = decodeURIComponent(kv.slice(i + 1)); } catch (e) { /* skip */ } } }
  if (q.plat === 'sample' && devices.join() !== 'sample') { devices = ['sample']; store.set('devices', devices); syncDev(); }
  if (q.p && byId[q.p]) return 'p-' + q.p;
  if (q.p && itemByKey(q.p)) return itemByKey(q.p).hash;
  if (q.c && colls[q.c]) return 'c-' + q.c;
  if (q.q) { F = {...F0, q: q.q, view: F.view}; return 'all'; }
  if (q.tab && LEGACY_TABS[q.tab]) return LEGACY_TABS[q.tab];
  return null;
}
function route() {
  const legacy = legacyHash(decodeURIComponent(location.hash.slice(1)));
  if (legacy) history.replaceState(null, '', '#' + legacy);
  const h = decodeURIComponent(location.hash.slice(1)) || 'overview';
  document.body.classList.remove('open');
  openMenu = ''; shown = 60;
  nav(/^(guide-patch|script|patch)-/.test(h) || h === 'patches' || h.startsWith('atype-') ? 'shelf-addin' : h.startsWith('guide-') ? h.split(':')[0] : h.startsWith('style-') ? 'shelf-' + h.split('-')[1] : h.startsWith('p-') && byId[h.slice(2)] ? 'shelf-' + byId[h.slice(2)].k : h);
  if (h === 'overview') overview();
  else if (h.startsWith('shelf-')) shelf(h.slice(6));
  else if (h.startsWith('atype-')) addinsType(h.slice(6));
  else if (h.startsWith('style-')) {
    const [, k, ...rest] = h.split('-'); const st = rest.join('-');
    F = {...F0, kind: k, style: st, view: F.view};
    renderGrid();
  }
  else if (h === 'all') renderGrid();
  else if (h === 'other' && !PMD && (D.listings || []).length) otherSources();
  else if (h.startsWith('p-')) { plugin(h.slice(2)); if (byId[h.slice(2)]) loadCommunity(byId[h.slice(2)]); if (PMD && byId[h.slice(2)]) PMD.after(byId[h.slice(2)]); }
  else if (PMD && h.startsWith('mpc-')) { const pg = PMD.page(h.slice(4)); if (pg) { crumbs([['Overview', 'overview'], [pg.title, h]]); $('#view').innerHTML = pg.html; if (pg.after) pg.after(); } else notFound(); }
  else if (h.startsWith('script-')) itemPage(itemByKey(h.slice(7)));
  else if (h.startsWith('patch-')) itemPage(itemByKey(h));
  else if (h.startsWith('dev-')) developer(h.slice(4));
  else if (h.startsWith('c-')) collection(h.slice(2));
  else if (h.startsWith('pack-')) pack(h.slice(5));
  else if (h.startsWith('guide-')) guidePage(h);
  else if (h === 'companion') companion();
  else if (h === 'patches') patches();
  else if (h === 'developers') developers();
  else if (h === 'bookmarks') { crumbs([['Bookmarks', 'bookmarks']]); listPage('Bookmarks', [...bookmarks], 'Nothing bookmarked yet. Use the ribbon on any card.'); }
  else if (h === 'following') followingPage();
  else if (h === 'saved') saved();
  else if (h === 'news') newsPage();
  else if (h === 'forum') planned('Forum', 'GitHub Discussions on the open-mpc organisation, one category per shelf, linked from every plugin page. Discord stays the chat.');
  else notFound();
  window.scrollTo(0, 0);
}
function renderGrid() {
  const h = location.hash.slice(1);
  if (h.startsWith('shelf-') && F.kind === h.slice(6)) return shelf(h.slice(6));
  const title = F.style ? tc(styleOptLabel(F.style)) + (F.kind ? ' ' + SHELVES.find(s => s.id === F.kind).label : '') : F.kind ? 'All ' + SHELVES.find(s => s.id === F.kind).label : F.q ? 'Search' : 'All Plugins';
  const cr = [['Overview', 'overview']];
  if (F.kind) cr.push([SHELVES.find(s => s.id === F.kind).label, 'shelf-' + F.kind]);
  cr.push([F.style ? tc(styleOptLabel(F.style)) : F.q ? 'Search' : 'All', h || 'all']);
  grid(title, cr);
}

/* Community account: sign-in with Discord, Google or GitHub through the community service, then likes and Works for me reports. The token is the current site's
   (same key, same origin), so signing in on either shows on both; it is kept in this browser and sent to nothing but the service. Following plugins and the feed
   address stay on the current site for now. */
const SIG = 'https://openmpc-signals.open-mpc.workers.dev', TOKEN_KEY = 'openmpc-signals-token', LAST_KEY = 'openmpc-signals-last', PEND_KEY = 'openmpc-signals-pending';
const SIG_DEVICES = ['MPC Live', 'MPC Live II', 'MPC Live III', 'MPC One', 'MPC One+', 'MPC One G2', 'MPC X', 'MPC Key 37', 'MPC Key 61', 'MPC Key G2', 'MPC XL', 'Force', 'MPC Sample'];
const ls = (k, v) => { try { if (v === undefined) return localStorage.getItem(k); if (v === null) localStorage.removeItem(k); else localStorage.setItem(k, v); } catch (e) { /* private mode */ } return null; };
let sigToken = ls(TOKEN_KEY);
const myReports = id => me ? me.reports.filter(r => r.plugin_id === id) : [];
async function sigCall(method, path, body) {
  const h = {'content-type': 'application/json'}; if (sigToken) h.authorization = 'Bearer ' + sigToken;
  const r = await fetch(SIG + path, {method, headers: h, body: body === undefined ? undefined : JSON.stringify(body)});
  const t = await r.text(); let data = null; try { data = JSON.parse(t); } catch (e) { /* not JSON */ }
  return {status: r.status, data, token: r.headers.get('set-auth-token')};
}
const sigFailed = r => (r.data && r.data.error) || ('The sign-in service answered with an error (' + r.status + '). Nothing was changed; try again in a minute.');
let toastTimer = 0;
function say(t) {
  let el = $('#toast'); if (!el) { el = document.createElement('div'); el.id = 'toast'; el.setAttribute('role', 'status'); document.body.appendChild(el); }
  el.textContent = t; el.hidden = !t; clearTimeout(toastTimer); if (t) toastTimer = setTimeout(() => { el.hidden = true; }, 7000);
}
function paintAcct() {
  const el = $('#acct'); if (!el) return;
  el.innerHTML = me
    ? `<details class="dlmenu acct"><summary class="btn">${esc(me.user.name)}</summary><div class="dlpop"><a href="#following">Following and my feed</a><button type="button" data-sigout>Sign out</button><button type="button" data-sigdel>Delete my account</button></div></details>`
    : '<button id="signin" type="button">Sign in</button>';
}
const sigDlg = () => { let d = $('#sigdlg'); if (!d) { d = document.createElement('dialog'); d.id = 'sigdlg'; document.body.appendChild(d); d.addEventListener('click', ev => { if (ev.target === d) d.close(); }); } return d; };
function openDlg(html) { const d = sigDlg(); d.innerHTML = html; if (!d.open) d.showModal(); return d; }
function signInDialog() {
  openDlg(`<h2>Sign in</h2><ul class="points"><li>Report that a plugin works, and like it.</li><li>We keep your provider, its id and your email.</li><li>Browsing needs no account. <a href="#guide-support">Support</a>, <a href="#guide-workflow">release workflow</a>, <a href="#guide-privacy">privacy</a>.</li></ul>
    <div class="btns">${[['discord', 'Discord'], ['google', 'Google'], ['github', 'GitHub']].map(([p, l]) => `<button type="button" class="btn primary" data-sigprov="${p}">${l}</button>`).join('')}<button type="button" class="btn" data-sigclose>Cancel</button></div>`);
}
/* A normal navigation to the service, not a fetch: the OAuth state cookie has to be set while the browser is on the service's own site. */
const startSignIn = provider => { location.href = SIG + '/api/signin/start?provider=' + encodeURIComponent(provider) + '&return=' + encodeURIComponent(location.origin + location.pathname); };
function reportDialog(e, pre) {
  let last = {}; try { last = JSON.parse(ls(LAST_KEY) || '{}'); } catch (x) { /* none */ }
  const vers = (e.hist || []).map(h => h.v);
  const ver = pre && vers.includes(pre.version) ? pre.version : e.ver;
  const dev = pre && SIG_DEVICES.includes(pre.device) ? pre.device : last.device;
  const d = openDlg(`<h2>${esc(e.n)}: works on my device</h2><p class="note">A community report, not hardware verification. One report per plugin version, device and OS.</p>
    ${pre ? `<p class="note">Filled in by the Plugin Manager on your MPC${vers.includes(pre.version) ? '' : ` (its version ${esc(pre.version)} is not in the catalog: pick the one you have)`}. Check the MPC OS version, then send.</p>` : ''}
    <form id="sigform"><label>Version<select name="version">${vers.map(v => `<option value="${esc(v)}"${v === ver ? ' selected' : ''}>v${esc(v)}</option>`).join('')}</select></label>
    <label>Device<select name="device">${SIG_DEVICES.map(x => `<option${x === dev ? ' selected' : ''}>${esc(x)}</option>`).join('')}</select></label>
    <label>MPC OS<input name="os" required maxlength="32" placeholder="e.g. 3.9.1 or 3.10.1" value="${esc(last.os || '')}"></label>
    <div class="btns"><button type="submit" class="btn primary">Send report</button><button type="button" class="btn" data-sigclose>Cancel</button>${e.tool && myReports(e.id).length ? `<button type="button" class="btn" data-wdtool="${esc(e.id)}">Withdraw my report</button>` : ''}</div></form><p class="err" id="sigerr" role="alert"></p>`);
  d.dataset.plugin = e.id;
}
/* Following (docs/COMMUNITY_SIGNALS.md, "Update notifications"): a signed-in Follow on a plugin or a collection's plugins puts their new releases in one personal
   feed (a secret address any feed reader can read); the plugin's and collection's own public feeds need no account. Following a developer stays in this browser. */
const pfollows = () => (me && me.follows) || [];
const isFollowing = id => pfollows().includes(id);
const collMembers = cid => E.filter(e => e.col === cid).map(e => e.id);
const followBtn = id => `<button class="btn" type="button" data-pfollow="${esc(id)}" aria-pressed="${isFollowing(id)}" title="${isFollowing(id) ? 'New releases of this plugin are in your personal feed. Press to stop.' : 'Put new releases of this plugin in your personal feed.'}">${isFollowing(id) ? '<span aria-hidden="true">🔔</span> Following' : '<span aria-hidden="true">🔔</span> Follow'}</button>`;
const followAllBtn = cid => { const ids = collMembers(cid), all = ids.length && ids.every(isFollowing); return `<button class="btn" type="button" data-cfollow="${esc(cid)}" aria-pressed="${all}" title="${all ? 'You follow every plugin in this collection. Press to stop following them all.' : 'Follow every plugin in this collection.'}">${all ? '<span aria-hidden="true">🔔</span> Following all' : '<span aria-hidden="true">🔔</span> Follow all'}</button>`; };
async function setFollow(id, on) {
  const r = await sigCall(on ? 'POST' : 'DELETE', '/api/follow', {plugin: id});
  if (r.status !== 200) { say(sigFailed(r)); return false; }
  me.follows = pfollows().filter(x => x !== id);
  if (on) { me.follows.push(id); if (r.data && r.data.feedUrl) me.feedUrl = r.data.feedUrl; }
  return true;
}
async function togglePluginFollow(id) {
  if (!me) { signInDialog(); return; }
  const on = !isFollowing(id);
  if (await setFollow(id, on)) { if (on) say(`Following ${byId[id].n}. Your feed address is under Following.`); route(); }
}
async function toggleCollFollow(cid) {
  if (!me) { signInDialog(); return; }
  const ids = collMembers(cid), on = !ids.every(isFollowing);
  let ok = true;
  for (const id of ids.filter(x => isFollowing(x) !== on)) { if (!(ok = await setFollow(id, on))) break; }   // one small write per plugin, one after another
  if (ok) say(on ? `Following all ${ids.length} plugins of ${colls[cid].title}. Your feed address is under Following.` : `Stopped following the plugins of ${colls[cid].title}.`);
  route();
}
function followingPage() {
  crumbs([['Following', 'following']]);
  const f = pfollows().filter(id => byId[id]), devList = sorted(E.filter(e => follows.has(e.a)), 'upd');
  const feed = !me
    ? `<p>Follow plugins to hear about their new releases in one personal feed that any feed reader can read. <button class="btn primary" type="button" data-signin>Sign in</button> then press <b>Follow</b> on a plugin or a collection. No feed reader? Each plugin and collection also has its own public feed on its page.</p>`
    : f.length
      ? `<p>New releases of the plugins you follow appear in your personal feed. Add this address to a feed reader. Anyone who has the address can read your list of followed plugins, so keep it private; regenerate it to cancel the old one.</p>
         <label class="feedaddr">Your feed address<input id="feedaddr" readonly value="${esc(me.feedUrl || '')}"></label>
         <div class="btns"><button class="btn primary" type="button" data-copyfeed>Copy address</button><button class="btn" type="button" data-rotatefeed>Regenerate address</button></div><p class="note" id="feednote" role="status"></p>`
      : '<p>You are not following any plugins yet. Press <b>Follow</b> on a plugin or a collection to put its new releases in your personal feed.</p>';
  $('#view').innerHTML = `<div class="head"><div><h1>Following</h1><p class="lead">Plugins by your account, developers in this browser.</p></div></div>
    <div class="notes feedbox"><h3 style="margin-top:0">My feed</h3>${feed}</div>
    ${f.length ? `<h3>Plugins you follow <small>${f.length}</small></h3><ul class="mine">${sorted(f.map(id => byId[id]), 'name').map(e => `<li><a href="#p-${esc(e.id)}">${esc(e.n)}</a> <small>by ${esc(e.a)}</small> ${closedBadge(e, true)} <button type="button" class="linkbtn" data-pfollow="${esc(e.id)}">Unfollow</button></li>`).join('')}</ul>` : ''}
    <h3>Developers you follow <small>this browser only</small></h3>
    ${devList.length ? `<div class="grid">${devList.map(card).join('')}</div>` : '<div class="empty">Follow a developer from their page to see their releases here.</div>'}`;
}
async function toggleLike(id, btn) {
  if (!me) { signInDialog(); return; }
  const on = !liked.has(id), r = await sigCall(on ? 'POST' : 'DELETE', '/api/like', {plugin: id});
  if (r.status !== 200) { say(sigFailed(r)); return; }
  delete details[id];
  if (on) { liked.add(id); me.likes.push(id); likeDelta[id] = (likeDelta[id] || 0) + 1; } else { liked.delete(id); me.likes = me.likes.filter(x => x !== id); likeDelta[id] = (likeDelta[id] || 0) - 1; }
  for (const b of document.querySelectorAll(`[data-like="${CSS.escape(id)}"]`)) { b.setAttribute('aria-pressed', on); b.querySelector('span').textContent = likes(sigEntry(id)); }
}
document.addEventListener('click', async ev => {
  const t = ev.target.closest('button'); if (!t) return;
  const d = t.dataset;
  if (t.id === 'signin' || d.signin !== undefined) { signInDialog(); return; }
  if (d.sigclose !== undefined) { sigDlg().close(); return; }
  if (d.sigprov) { startSignIn(d.sigprov); return; }
  if (d.vi) { const row = t.closest('tr').nextElementSibling, on = row.hidden; row.hidden = !on; t.setAttribute('aria-expanded', on); return; }
  if (d.wd !== undefined) {
    const id = location.hash.slice(3), r = myReports(id)[+d.wd]; if (!r) return;
    const x = await sigCall('DELETE', '/api/working', {plugin: r.plugin_id, version: r.version, device: r.device, os: r.os});
    if (x.status !== 200) { say(sigFailed(x)); return; }
    me.reports = me.reports.filter(q => q !== r); if (!myReports(id).length) reportDelta[id] = (reportDelta[id] || 0) - 1;
    delete details[id]; route(); return;
  }
  if (d.wdtool) {   // an app or script has no page of its own to list reports on: all of this person's reports of it go
    for (const r of myReports(d.wdtool)) {
      const x = await sigCall('DELETE', '/api/working', {plugin: r.plugin_id, version: r.version, device: r.device, os: r.os});
      if (x.status !== 200) { $('#sigerr').textContent = sigFailed(x); return; }
    }
    me.reports = me.reports.filter(q => q.plugin_id !== d.wdtool); reportDelta[d.wdtool] = (reportDelta[d.wdtool] || 0) - 1;
    sigDlg().close(); say('Your report was withdrawn.'); route(); return;
  }
  if (d.pfollow) { togglePluginFollow(d.pfollow); return; }
  if (d.cfollow) { toggleCollFollow(d.cfollow); return; }
  if (d.copyfeed !== undefined) { const inp = $('#feedaddr'), done = () => { $('#feednote').textContent = 'Copied.'; }; if (navigator.clipboard && navigator.clipboard.writeText) navigator.clipboard.writeText(inp.value).then(done, () => inp.select()); else inp.select(); return; }
  if (d.rotatefeed !== undefined) { const r = await sigCall('POST', '/api/feed/rotate', {}); if (r.status !== 200 || !r.data) { $('#feednote').textContent = sigFailed(r); return; } me.feedUrl = r.data.feedUrl; $('#feedaddr').value = me.feedUrl; $('#feednote').textContent = 'New address made; the old one no longer works.'; return; }
  if (d.sigout !== undefined) { sigCall('POST', '/api/auth/sign-out', {}).catch(() => {}); sigToken = null; me = null; liked = new Set(); ls(TOKEN_KEY, null); paintAcct(); say('Signed out.'); route(); return; }
  if (d.sigdel !== undefined) {
    if (!confirm('Delete your account and every report and like it made? This cannot be undone.')) return;
    const r = await sigCall('DELETE', '/api/me', {confirm: 'delete my account'});
    if (r.status !== 200) { say(sigFailed(r)); return; }
    sigToken = null; me = null; liked = new Set(); ls(TOKEN_KEY, null); paintAcct(); say('Your account was deleted.'); route();
  }
});
document.addEventListener('submit', async ev => {
  if (ev.target.id !== 'sigform') return;
  ev.preventDefault();
  const f = ev.target, id = sigDlg().dataset.plugin, rep = {plugin: id, version: f.version.value, device: f.device.value, os: f.os.value.trim()};
  const r = await sigCall('POST', '/api/working', rep);
  if (r.status !== 200) { $('#sigerr').textContent = sigFailed(r); return; }
  ls(LAST_KEY, JSON.stringify({device: rep.device, os: rep.os}));
  const first = !myReports(id).length;
  me.reports.unshift({plugin_id: id, version: rep.version, device: rep.device, os: rep.os});
  if (r.data && r.data.created && first) reportDelta[id] = (reportDelta[id] || 0) + 1;
  delete details[id]; sigDlg().close(); say('Thanks, your report is in.'); route();
});
/* On load: finish a sign-in that just came back (#ott=), read a Plugin Manager prefill (#p=<id>&report=<version>&rdev=<device>), then load the person's own data.
   A prefill survives the sign-in round trip (the service returns to the bare page address) in PEND for 30 minutes. */
async function accountInit(raw) {   // raw: the hash as the page was opened, before route() rewrote a legacy one
  const g = k => { const m = raw.match(new RegExp('(?:^|&)' + k + '=([^&]*)')); try { return m ? decodeURIComponent(m[1]) : null; } catch (e) { return null; } };
  const ott = g('ott'), rp = g('report') !== null && g('p') ? {plugin: g('p'), version: g('report'), device: g('rdev') || ''} : null;
  let note = '';
  if (rp) ls(PEND_KEY, JSON.stringify({r: rp, t: Date.now()}));
  if (ott) {
    try { const r = await sigCall('POST', '/api/auth/one-time-token/verify', {token: ott}); if (r.status === 200 && r.token) { sigToken = r.token; ls(TOKEN_KEY, sigToken); note = 'You are signed in.'; } else note = 'Sign-in did not finish; try again.'; }
    catch (e) { note = 'Sign-in did not finish; try again.'; }
  } else if (/(^|&)signin=failed/.test(raw)) note = 'Sign-in did not finish; try again.';
  let pend = rp; if (!pend && ott) { try { const x = JSON.parse(ls(PEND_KEY) || 'null'); if (x && x.r && Date.now() - x.t < 1800000) pend = x.r; } catch (e) { /* none */ } }
  if (sigToken) {
    try { const r = await sigCall('GET', '/api/me'); if (r.status === 200 && r.data && r.data.user) { me = r.data; liked = new Set(me.likes); } else if (r.status === 401) { sigToken = null; ls(TOKEN_KEY, null); } } catch (e) { /* offline */ }
  }
  paintAcct();
  if (ott || /(^|&)signin=failed/.test(raw)) history.replaceState(null, '', location.pathname + location.search + (pend && sigEntry(pend.plugin) ? '#' + (byId[pend.plugin] ? 'p-' + pend.plugin : toolSig[pend.plugin].hash) : ''));
  if (note) say(note);
  if (me || note) route();
  const e = pend && sigEntry(pend.plugin);
  if (!e) { if (ott) ls(PEND_KEY, null); return; }
  if (me) { ls(PEND_KEY, null); reportDialog(e, pend); } else signInDialog();
}

/* The plugin page's Community section and version table (docs/COMMUNITY_SIGNALS.md): who reported it working (the service, anonymous), and the plugin repo's issues,
   read straight from GitHub in this browser with no token, on demand, cached for ten minutes. Both are optional: if either is down the page says so and works. */
const REPO_RE = /^[\w.-]+\/[\w.-]+$/, details = {};
const safeGh = u => /^https:\/\/github\.com\//.test(u) ? u : '#';
async function fetchDetail(id) {
  if (details[id]) return details[id];
  try { const r = await fetch(SIG + '/api/plugin?id=' + encodeURIComponent(id)); const d = r.ok ? await r.json() : null; if (d) details[id] = d; return d; } catch (e) { return null; }
}
/* Which version an issue belongs to: the newest known version its title or body names (the prefilled "Report an issue" text does), else the newest release
   that existed on the day it was opened ("by date", shown as such). */
function matchVersion(hist, issue) {
  const order = hist.map(h => h.v), text = String(issue.title || '') + ' ' + String(issue.body || '').slice(0, 2000), re = /v?(\d+\.\d+\.\d+(?:-[\w.]+)?)/g;
  let best = -1, m;
  while ((m = re.exec(text))) { const pre = text.charAt(m.index - 1), at = order.indexOf(m[1]); if (/[\d.]/.test(pre) || at < 0) continue; if (best < 0 || at < best) best = at; }
  if (best >= 0) return {v: order[best], by: 'text'};
  const d = String(issue.created_at || '').slice(0, 10);
  for (let k = 0; k < hist.length; k++) if ((hist[k].d || '') <= d) return {v: order[k], by: 'date'};
  return order.length ? {v: order[order.length - 1], by: 'date'} : {v: '', by: ''};
}
async function fetchGh(e) {
  if (!REPO_RE.test(e.repo || '')) return null;
  const key = 'openmpc-gh:v2:' + e.repo + '@' + e.ver;
  try { const hit = JSON.parse(sessionStorage.getItem(key) || 'null'); if (hit && Date.now() - hit.t < 600000) return hit.v; } catch (x) { /* none */ }
  const get = async path => { const r = await fetch('https://api.github.com/repos/' + e.repo + path, {headers: {accept: 'application/vnd.github+json'}}); if (!r.ok) throw new Error(r.status); return r.json(); };
  try {
    const info = await get(''), out = {has_issues: !!info.has_issues, has_discussions: !!info.has_discussions, issues: [], capped: false};
    if (out.has_issues) {   // open and closed together, newest first; GitHub's open_issues_count includes pull requests, so the counts come from this list
      const list = await get('/issues?state=all&per_page=50');
      out.capped = list.length >= 50;
      out.issues = list.filter(i => !i.pull_request).map(i => { const m = matchVersion(e.hist, i);
        return {n: i.number, title: String(i.title || ''), url: i.html_url, comments: i.comments || 0, date: String(i.created_at || '').slice(0, 10), closed: i.state === 'closed' ? String(i.closed_at || '').slice(0, 10) || 'closed' : '', v: m.v, by: m.by}; });
    }
    try { sessionStorage.setItem(key, JSON.stringify({t: Date.now(), v: out})); } catch (x) { /* full */ }
    return out;
  } catch (x) { return null; }
}
const issueCounts = list => list.reduce((o, i) => { o[i.closed ? 'closed' : 'open']++; return o; }, {open: 0, closed: 0});
const issueText = c => [c.open ? c.open + ' open' : '', c.closed ? c.closed + ' closed' : ''].filter(Boolean).join(' · ');
const openFirst = list => list.slice().sort((a, b) => (a.closed ? 1 : 0) - (b.closed ? 1 : 0));
const issueLi = i => `<li${i.closed ? ' class="closed"' : ''}><a href="${esc(safeGh(i.url))}" target="_blank" rel="noopener">${esc(i.title)}</a> <small>#${i.n} · ${i.closed ? 'closed ' + esc(i.closed) : 'open'} · ${i.comments} ${i.comments === 1 ? 'comment' : 'comments'} · opened ${esc(i.date)}${i.by === 'date' ? ' · <span title="The issue names no version, so it is placed under the newest release on the day it was opened.">placed by date</span>' : ''}</small></li>`;
const issueUrl = e => 'https://github.com/' + e.repo + '/issues/new?title=' + encodeURIComponent(e.n + ': ') + '&body=' + encodeURIComponent(`Plugin: ${e.n} ${e.ver}\nDevice:\nMPC OS:\n\n- [ ] It does not work (it does not load, crashes or makes no sound): tick only if so\n\nWhat happened:\n`);
function renderComm(e, d) {
  if (!d) return '<p class="note">Reports are not available right now.</p>';
  const mine = myReports(e.id);
  const sum = `<p><b>${d.working}</b> ${d.working === 1 ? 'person' : 'people'} reported working${d.versions[e.ver] ? ` · ${d.versions[e.ver]} on v${esc(e.ver)}` : ''} · ♥ ${d.likes}</p>`;
  return sum + (d.working ? '' : '<p class="note">No reports yet. Be the first to say it works on your device.</p>')
    + (d.devices.length ? `<table class="sigt"><caption>Reported on</caption>${d.devices.map(x => `<tr><td>${esc(x.device)}</td><td>OS ${esc(x.os)}</td><td>${x.n} ${x.n === 1 ? 'person' : 'people'}</td></tr>`).join('')}</table>` : '')
    + (d.recent.length ? `<table class="sigt"><caption>Latest reports</caption>${d.recent.map(x => `<tr><td>${esc(x.date)}</td><td>v${esc(x.version)}</td><td>${esc(x.device)}, OS ${esc(x.os)}</td></tr>`).join('')}</table>` : '')
    + (mine.length ? `<p class="note">Your reports:</p><ul class="mine">${mine.map((r, i) => `<li>v${esc(r.version)}, ${esc(r.device)}, OS ${esc(r.os)} <button type="button" class="linkbtn" data-wd="${i}">Withdraw</button></li>`).join('')}</ul>` : '')
    + `<p class="note">Community reports, not hardware verification. The Tested line above is the author's own record.</p>`;
}
function renderGh(e, g) {
  const all = 'https://github.com/' + e.repo + '/issues';
  const links = `<p class="btns"><a class="btn" href="${esc(issueUrl(e))}" target="_blank" rel="noopener">Report an issue</a> <a href="${esc(all)}" target="_blank" rel="noopener">All issues</a>${g && g.has_discussions ? ` <a href="https://github.com/${esc(e.repo)}/discussions" target="_blank" rel="noopener">Discussions</a>` : ''}</p>`;
  if (!g) return `<p class="note">Could not load issues from GitHub just now. <a href="${esc(all)}" target="_blank" rel="noopener">Open the issues page</a> or <a href="${esc(issueUrl(e))}" target="_blank" rel="noopener">report an issue</a>.</p>`;
  if (!g.has_issues) return `<p class="note">The author has turned Issues off for this repository. Ask in the <a href="https://discord.gg/sRRysZSgu3">Open MPC Discord</a> instead.</p>${g.has_discussions ? `<p><a href="https://github.com/${esc(e.repo)}/discussions" target="_blank" rel="noopener">Discussions on GitHub</a></p>` : ''}`;
  if (!g.issues.length) return '<p class="note">No issues yet.</p>' + links;
  const tot = issueCounts(g.issues), cap = g.capped ? ' <small>(the latest 50 issues and pull requests)</small>' : '';
  return `<p>${issueText(tot)} ${g.issues.length === 1 ? 'issue' : 'issues'} on GitHub, listed under each version below.${cap}</p>` + links;
}
async function loadCommunity(e) {
  const here = () => location.hash.slice(1) === 'p-' + e.id && $('#community');
  const [d, g] = await Promise.all([fetchDetail(e.id), fetchGh(e)]);
  if (!here()) return;   // moved on while it loaded
  $('#community').innerHTML = renderComm(e, d);
  $('#ghsum').innerHTML = renderGh(e, g);
  const groups = {}; for (const i of (g && g.issues) || []) (groups[i.v] ||= []).push(i);
  for (const tr of document.querySelectorAll('#vtable tbody tr[data-v]')) {
    const v = tr.dataset.v, list = groups[v] || [], c = issueCounts(list);
    tr.querySelector('.wk').textContent = d ? (d.versions[v] || 0) + ' working' : '';
    tr.querySelector('.is').innerHTML = list.length ? `<button type="button" class="linkbtn" data-vi="${esc(v)}" aria-expanded="false">${issueText(c)}</button>` : g && g.has_issues ? 'no issues' : '';
    if (list.length) tr.insertAdjacentHTML('afterend', `<tr class="vi" hidden><td colspan="5"><ul class="issues">${openFirst(list).map(issueLi).join('')}</ul></td></tr>`);
  }
}

/* events */
document.addEventListener('click', ev => {
  const t = ev.target.closest('button, a');
  if (!t) { if (openMenu) { openMenu = ''; renderGrid(); } return; }
  const d = t.dataset;
  if (d.share) {
    ev.preventDefault();
    const link = new URL('p/' + encodeURIComponent(d.share) + '.html', location.href).href, was = t.innerHTML, text = t.classList.contains('btn');
    const done = () => { t.innerHTML = text ? 'Link copied' : ICON.check; setTimeout(() => { t.innerHTML = was; }, 2000); };
    if (navigator.share && matchMedia('(pointer: coarse)').matches) navigator.share({title: byId[d.share] ? byId[d.share].n : (itemByKey(d.share) || {}).title, url: link}).catch(() => {});
    else if (navigator.clipboard && navigator.clipboard.writeText) navigator.clipboard.writeText(link).then(done, () => prompt('Copy this link', link));
    else prompt('Copy this link', link);
    return;
  }
  if (d.bm) { ev.preventDefault(); bookmarks.has(d.bm) ? bookmarks.delete(d.bm) : bookmarks.add(d.bm); store.set('bm', [...bookmarks]);
    const on = bookmarks.has(d.bm);
    for (const b of document.querySelectorAll(`[data-bm="${CSS.escape(d.bm)}"]`)) { b.setAttribute('aria-pressed', on); b.innerHTML = b.classList.contains('bmk') ? (on ? ICON.bm : ICON.bmo) : on ? 'Bookmarked' : 'Bookmark'; }
    nav(decodeURIComponent(location.hash.slice(1)) || 'overview'); return; }
  if (d.like) { toggleLike(d.like, t); return; }
  if (d.report) { if (!me) signInDialog(); else reportDialog(sigEntry(d.report)); return; }
  if (d.follow) { follows.has(d.follow) ? follows.delete(d.follow) : follows.add(d.follow); store.set('fd', [...follows]); route(); return; }
  if (d.okind !== undefined || d.oprice !== undefined) {
    const k = d.okind !== undefined ? 'kind' : 'price'; O[k] = d.okind ?? d.oprice;
    for (const b of t.parentElement.children) b.setAttribute('aria-pressed', b === t);
    otherRows(); return;
  }
  if (d.devsview) { devsView = d.devsview; developers(); return; }
  if (d.devssort) { devsSort = d.devssort; developers(); return; }
  if (d.aplat !== undefined) { appPlat = d.aplat; const y = scrollY; route(); scrollTo(0, y); return; }
  if (d.ftog !== undefined) { $('#view').classList.toggle('fopen'); return; }
  if (d.devsort) { devSort = d.devsort; const y = scrollY; route(); scrollTo(0, y); return; }
  if (d.devt) { const on = devices.includes(d.devt); if (on && devices.length === 1) return; devices = on ? devices.filter(x => x !== d.devt) : ['gen1', 'gen2', 'sample'].filter(x => x === d.devt || devices.includes(x)); store.set('devices', devices); syncDev(); const y = scrollY; if (location.hash.startsWith('#all')) renderGrid(); else route(); scrollTo(0, y); return; }
  if (d.install) { t.textContent = 'Sent to the Plugin Manager queue (prototype)'; return; }
  if (d.dd) { openMenu = openMenu === d.dd ? '' : d.dd; renderGrid(); return; }
  if (d.set) {
    const v = d.v;
    if (d.set === 'tags') F.tags = F.tags.includes(v) ? F.tags.filter(x => x !== v) : [...F.tags, v];
    else { F[d.set] = v; openMenu = ''; }
    if (d.set === 'kind') F.style = '';
    shown = 60;
    const h = location.hash.slice(1);
    if ((h.startsWith('shelf-') && F.kind !== h.slice(6)) || (h.startsWith('style-') && (d.set === 'kind' || d.set === 'style'))) history.replaceState(null, '', '#all');
    renderGrid(); return;
  }
  if (d.rm) { if (d.rm.startsWith('tag:')) F.tags = F.tags.filter(x => x !== d.rm.slice(4)); else F[d.rm] = '';
    const h = location.hash.slice(1);
    if ((h.startsWith('shelf-') && d.rm === 'kind') || (h.startsWith('style-') && (d.rm === 'kind' || d.rm === 'style'))) history.replaceState(null, '', '#all');
    renderGrid(); return; }
  if (d.view) { F.view = d.view; renderGrid(); return; }
  if (d.tag) { F = {...F0, tags: [d.tag]}; location.hash = 'all'; if (location.hash === '#all') renderGrid(); return; }
  if (d.kind) { F = {...F0, kind: d.kind}; }
  if (d.load) { F = {...F0, ...store.get('saved', [])[+d.load].f}; }
  if (t.id === 'more') { shown += 60; renderGrid(); return; }
  if (t.id === 'clear') { const h = location.hash.slice(1); F = {...F0, view: F.view, kind: h.startsWith('shelf-') ? h.slice(6) : ''}; if (h.startsWith('style-')) history.replaceState(null, '', '#all'); renderGrid(); return; }
  if (t.id === 'save') {
    const s = store.get('saved', []); const f = {kind: F.kind, style: F.style, q: F.q, tags: F.tags, dev: F.dev, source: F.source, tested: F.tested};
    s.unshift({name: describe(f), desc: 'Saved ' + new Date().toLocaleDateString(), f}); store.set('saved', s.slice(0, 8));
    t.textContent = 'Saved'; nav('all'); return;
  }
  if (t.id === 'mode') { const m = isNight() ? 'day' : 'night'; document.documentElement.dataset.mode = m; store.set('mode', m); paintMode(); return; }
  if (t.id === 'menu') { document.body.classList.toggle('open'); return; }
  if (t.getAttribute('href') === '#all' && location.hash === '#all' && !d.kind && !d.load) { F = {...F0, view: F.view}; renderGrid(); }
  else if (t.getAttribute('href') === '#all' && location.hash === '#all') renderGrid();
});
document.addEventListener('change', ev => {
  if (ev.target.id === 'osort') { O.sort = ev.target.value; otherRows(); }
  if (ev.target.id === 'spread') { F.spread = ev.target.checked; renderGrid(); }
  if (ev.target.id === 'devf') { devsF = ev.target.value; document.getElementById('devlist').innerHTML = devsRows(); }
  if (ev.target.id === 'exp') { F.exp = ev.target.checked; renderGrid(); }
  if (ev.target.matches('[data-devsortsel]')) { devSort = ev.target.value; const y = scrollY; route(); scrollTo(0, y); }
});
document.addEventListener('input', ev => { if (ev.target.id === 'oq') { O.q = ev.target.value; otherRows(); } });
document.addEventListener('input', ev => { if (ev.target.id === 'devq') { devsQ = ev.target.value; document.getElementById('devlist').innerHTML = devsRows(); } });
let qt;
$('#q').addEventListener('input', ev => {
  clearTimeout(qt);
  qt = setTimeout(() => { F = {...F0, q: ev.target.value.trim(), view: F.view}; shown = 60; if (location.hash !== '#all') history.replaceState(null, '', '#all'); nav('all'); renderGrid(); }, 160);
});
document.addEventListener('keydown', ev => {
  if (ev.key === '/' && !/input|textarea|select/i.test(document.activeElement.tagName)) { ev.preventDefault(); $('#q').focus(); }
  if (ev.key === 'Escape' && openMenu) { openMenu = ''; renderGrid(); }
});
/* ---- News: the Plugin Manager's GitHub releases (what Discord gets too) plus the hand-written items of news.json; a collapsed bar on the main page ---- */
const FB_URL = 'https://www.facebook.com/groups/openmpc', FB_UNTIL = '2027-02-28';   /* the Facebook group is promoted on the main page until this date */
let newsItems = null;
async function loadNews() {
  if (newsItems) return newsItems;
  let items = [];
  try { const j = await (await fetch('news.json', {cache: 'no-cache'})).json(); items = (j.items || []).map(i => ({date: i.date, title: i.title, text: i.text || '', body: i.body || null, url: i.url || ''})); } catch (e) {}
  try {
    let rel = null; const k = 'pmNews1';
    try { const c = JSON.parse(sessionStorage.getItem(k) || 'null'); if (c && Date.now() - c.t < 36e5) rel = c.r; } catch (e) {}
    if (!rel) { rel = await (await fetch('https://api.github.com/repos/open-mpc/plugin-manager/releases?per_page=12')).json(); try { sessionStorage.setItem(k, JSON.stringify({t: Date.now(), r: rel})); } catch (e) {} }
    for (const r of rel) {
      const tag = /^plugin-manager-(?:g2-v|app-v(?=(?:[3-9]|\d\d)\.))(.+)$/.exec(r.tag_name);   /* 2.x: the VST's tags; 3.0 on: the app's */
      if (r.draft || r.prerelease || !tag || items.some(i => i.url === r.html_url)) continue;   /* a release news.json already tells of */
      const body = String(r.body || '').split(/\n+/).map(x => x.replace(/^[#>*\-\s]+/, '').replace(/\*\*/g, '').trim()).filter(Boolean)[0] || '';
      const blurb = /^(what.?s new|changes|release notes?)\b.{0,24}$/i.test(body) ? '' : body;   /* a heading alone says nothing */
      items.push({date: r.published_at, title: 'Plugin Manager ' + tag[1], text: blurb.slice(0, 220), url: r.html_url});
    }
  } catch (e) {}
  newsItems = items.filter(i => i.date && i.title).sort((a, b) => String(b.date).localeCompare(String(a.date)));
  return newsItems;
}
const mdLite = t => esc(t).replace(/\*\*(.+?)\*\*/g, '<b>$1</b>').replace(/\[([^\]]+)\]\((https:\/\/[^)\s]+)\)/g, '<a href="$2" target="_blank" rel="noopener">$1</a>');   /* **bold** and [text](https://…) only */
const newsFull = i => `<li class="full"><h2>${esc(i.title)} <span class="when">${esc(ago(i.date))}</span></h2>${(i.body || [i.text]).map(x => `<p>${mdLite(x)}</p>`).join('')}${i.url ? `<p><a href="${esc(i.url)}" target="_blank" rel="noopener">Open the release</a></p>` : ''}</li>`;
const newsRow = i => `<li><a ${i.url ? `href="${esc(i.url)}" target="_blank" rel="noopener"` : ''}><b>${esc(i.title)}</b> <span class="when">${esc(ago(i.date))}</span></a>${i.text ? `<p>${esc(i.text)}</p>` : ''}</li>`;
async function newsBar() {
  const bar = $('#newsbar'), classic = $('#classicl');
  if (!bar || !classic) return;                       /* the main site only, not the preview or an MPC's own page */
  const items = await loadNews(), fb = Date.now() < Date.parse(FB_UNTIL);
  if (!items.length && !fb) return;
  const top = items.slice(0, 3);
  bar.innerHTML = `<details><summary><span class="nl">News</span>${top.length ? `<span class="nh">${top.map(i => esc(i.title)).slice(0, 2).join(' · ')}</span>` : ''}<span class="nc">${items.length || ''}</span></summary>` +
    `<ul>${top.map(newsRow).join('')}</ul><p class="nf"><a href="#news">All news</a> · <a href="classic.html">Use the classic layout</a></p></details>` +
    (fb ? `<a class="fbs" href="${FB_URL}" target="_blank" rel="noopener">Open MPC is on Facebook: join the group</a>` : '');
  newsShow();
}
function newsShow() { const bar = $('#newsbar'); if (bar && bar.innerHTML) bar.hidden = (decodeURIComponent(location.hash.slice(1)) || 'overview') !== 'overview'; }   /* the overview page only */
async function newsPage() {
  crumbs([['News', '']]);
  $('#view').innerHTML = '<h1>News</h1><p class="lead">Plugin Manager releases and announcements. Also on <a href="https://discord.gg/sRRysZSgu3">Discord</a> and the <a href="' + FB_URL + '">Facebook group</a>.</p><p class="loading">Loading…</p>';
  const items = await loadNews();
  $('#view').querySelector('.loading').outerHTML = items.length ? '<ul class="newslist">' + items.map(newsFull).join('') + '</ul>' : '<div class="empty">No news yet.</div>';
}

window.addEventListener('hashchange', () => { newsShow();  if (location.hash === '#all' && (F.q || F.kind || F.dev)) { nav('all'); renderGrid(); return; } if (!location.hash.startsWith('#all')) F = {...F0, view: F.view}; route(); });
addEventListener('claude:export', ev => ev.detail.setRows('#view', filtered().map(e => ({Name: e.n, Developer: e.a, Kind: kindLabel[e.k], Style: styleLabel[e.k + ':' + e.st] || e.st, Tested: e.vo.join(' ') || 'no', Updated: e.up, Downloads: e.dl}))));

fetch(BASE + 'browse.json').then(r => r.json()).then(data => {
  D = data; E = D.entries;
  today = Date.parse((D.generated || '').slice(0, 10)) || Date.now();
  for (const e of E) byId[e.id] = e;
  toolSig = {};
  for (const [list, hash] of [[D.apps, 'companion'], [D.systems, 'shelf-apps'], [D.controllers, 'shelf-controllers']]) {
    for (const x of list || []) if (!byId[x.id]) toolSig[x.id] = {id: x.id, n: x.title, ver: x.version || '', hist: x.version ? [{v: x.version}] : [], lk: x.lk || 0, wf: x.wf || 0, dl: x.dl, hash: x.kind === 'script' ? 'script-' + x.id : hash, tool: true};
  }
  for (const c of D.collections) colls[c.id] = c;
  for (const [k, v] of Object.entries(D.styles)) for (const s of v) styleLabel[k + ':' + s.id] = s.label;
  for (const e of E) if (e.k === 'midi') styleLabel['midi:' + e.st] = styleLabel['midi:' + e.st] || styleLabel['instrument:' + e.st] || e.st;
  const m = {};
  for (const e of E) { const d = m[e.a] ||= {a: e.a, n: 0, t: 0, dl: 0, wf: 0, lk: 0, ad: '', up: '', g1: 0, g2: 0, all: []}; d.n++; d.t += e.vo.length ? 1 : 0; d.dl += e.dl; d.wf += e.wf; d.lk += e.lk; if ((e.ad || '') > d.ad) d.ad = e.ad; if ((e.up || '') > d.up) d.up = e.up; e.g2 ? d.g2++ : d.g1++; d.all.push(e); }
  for (const d of Object.values(m)) { d.top = d.all.filter(e => e.t >= 0).sort((x, y) => score(y) - score(x) || y.dl - x.dl).slice(0, 3); delete d.all; }
  devs = Object.values(m).sort((a, b) => b.n - a.n || b.dl - a.dl);
  syncDev();
  if (PMD) PMD.attach({setDevices(l) { devices = l; syncDev(); }, rerender() { route(); }, entry: id => byId[id], thumb, closedBadge, notes: notesHtml, ago, about: e => (styleLabel[e.k + ':' + e.st] || e.st) + ' · ' + kindLabel[e.k]});
  $('#gen').textContent = new Date(today).toLocaleDateString(undefined, {day: 'numeric', month: 'short', year: 'numeric'});
  const boot = location.hash.slice(1);
  paintAcct();
  route();
  newsBar();
  accountInit(boot);
}).catch(err => { $('#view').innerHTML = '<p class="loading">Could not load the catalog index.</p>'; console.error(err); });
}

