/* Alpha Blockchain — shared site helpers + nav (new design system) */
const api = p => fetch('/api/' + p, {cache: 'no-store'}).then(r => {
  if (!r.ok) throw new Error('api ' + r.status);
  return r.json();
});
const el = id => document.getElementById(id);
const esc = s => String(s ?? '').replace(/[&<>"']/g,
  c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const short = h => h ? h.slice(0, 10) + '…' + h.slice(-8) : '—';
const fmt = n => Number(n).toLocaleString('en-US', { maximumFractionDigits: 8 });
const fmtHash = h => { h = Number(h);
  if (!isFinite(h) || h <= 0) return '—';
  const units = ['H/s','kH/s','MH/s','GH/s','TH/s','PH/s'];
  let u = 0; while (h >= 1000 && u < units.length - 1) { h /= 1000; u++; }
  return (h >= 100 ? Math.round(h) : h.toFixed(h >= 1 ? 2 : 4)) + ' ' + units[u]; };
const time = t => new Date(t * 1000).toLocaleString();
const ago = t => { const s = Math.max(0, Date.now() / 1000 - t);
  if (s < 60) return Math.floor(s) + 's ago';
  if (s < 3600) return Math.floor(s / 60) + 'm ago';
  if (s < 86400) return Math.floor(s / 3600) + 'h ago';
  return Math.floor(s / 86400) + 'd ago'; };

/* inline stroke icons (lucide-style, 24x24 viewBox) */
const ICONS = {
  home:'<path d="M3 10.5 12 3l9 7.5"/><path d="M5 9.5V20a1 1 0 0 0 1 1h4v-6h4v6h4a1 1 0 0 0 1-1V9.5"/>',
  trade:'<path d="M3 17l6-6 4 4 8-8"/><path d="M15 7h6v6"/>',
  expl:'<path d="M12 2 3 7v10l9 5 9-5V7z"/><path d="M3 7l9 5 9-5"/><path d="M12 12v10"/>',
  wallet:'<path d="M20 7H5a2 2 0 0 1 0-4h13v4"/><path d="M3 7v12a2 2 0 0 0 2 2h15V7"/><path d="M16 13.5h3"/>',
  mine:'<path d="M13 2 4.5 13.5H11L9.5 22 19 10h-6.5z"/>',
  coin:'<circle cx="12" cy="12" r="9"/><path d="M12 7l4.5 9h-9z"/>',
  tech:'<rect x="4" y="4" width="16" height="16" rx="2"/><rect x="9" y="9" width="6" height="6"/><path d="M9 1v3M15 1v3M9 20v3M15 20v3M1 9h3M1 15h3M20 9h3M20 15h3"/>',
  arch:'<path d="M12 2 2 7l10 5 10-5z"/><path d="M2 12l10 5 10-5"/><path d="M2 17l10 5 10-5"/>',
  tok:'<path d="M4 20V10M10 20V4M16 20v-8M22 20H2"/>',
  wp:'<path d="M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8z"/><path d="M14 2v6h6"/><path d="M16 13H8M16 17H8M10 9H8"/>',
  rm:'<path d="M3 6l6-3 6 3 6-3v15l-6 3-6-3-6 3z"/><path d="M9 3v15M15 6v15"/>',
  dev:'<path d="M16 18l6-6-6-6"/><path d="M8 6l-6 6 6 6"/>',
  api:'<path d="M8 4c-2 0-3 1-3 3v3c0 1-1 2-2 2 1 0 2 1 2 2v3c0 2 1 3 3 3"/><path d="M16 4c2 0 3 1 3 3v3c0 1 1 2 2 2-1 0-2 1-2 2v3c0 2-1 3-3 3"/>',
  val:'<path d="M12 2l8 4v6c0 5-3.5 8.5-8 10-4.5-1.5-8-5-8-10V6z"/><path d="M9 12l2 2 4-4"/>',
  dl:'<path d="M12 3v12"/><path d="M7 10l5 5 5-5"/><path d="M4 21h16"/>',
  dash:'<rect x="3" y="3" width="7" height="9"/><rect x="14" y="3" width="7" height="5"/><rect x="14" y="12" width="7" height="9"/><rect x="3" y="16" width="7" height="5"/>',
  mmine:'<circle cx="12" cy="12" r="9"/><path d="M3 12h18"/><path d="M12 3a14 14 0 0 1 0 18 14 14 0 0 1 0-18z"/>',
  dex:'<path d="M7 16V4"/><path d="M7 4 3 8"/><path d="M7 4l4 4"/><path d="M17 8v12"/><path d="M17 20l4-4"/><path d="M17 20l-4-4"/>',
  tokens:'<path d="M20.6 13.4 13.4 20.6a2 2 0 0 1-2.8 0L3 13V3h10l7.6 7.6a2 2 0 0 1 0 2.8z"/><circle cx="7.5" cy="7.5" r="1.2"/>',
  eco:'<circle cx="6" cy="12" r="2.5"/><circle cx="17" cy="6" r="2.5"/><circle cx="17" cy="18" r="2.5"/><path d="M8.2 10.8l6.6-3.6M8.2 13.2l6.6 3.6"/>',
  sec:'<path d="M12 2l8 4v6c0 5-3.5 8.5-8 10-4.5-1.5-8-5-8-10V6z"/>',
  about:'<circle cx="12" cy="8" r="4"/><path d="M4 21c0-4 3.5-6 8-6s8 2 8 6"/>',
  news:'<path d="M4 5h13v14H4z"/><path d="M17 8h3v11h-3"/><path d="M7 9h7M7 13h7"/>',
  comm:'<circle cx="9" cy="8" r="3.5"/><path d="M2.5 20c0-3.5 3-5.5 6.5-5.5s6.5 2 6.5 5.5"/><path d="M16 4.5a3.5 3.5 0 0 1 0 7"/><path d="M17.5 14.8c2.3.6 4 2.2 4 5.2"/>',
  contact:'<rect x="3" y="5" width="18" height="14" rx="2"/><path d="M3 7l9 6 9-6"/>',
};
const ic = k => `<svg class="ni" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">${ICONS[k] || ''}</svg>`;

/* top nav = daily actions; everything else grouped under "More" */
const NAV = [
  ['index.html','Home','home','home'],
  ['coin.html','ALPHA Coin','coin','coin'],
  ['explorer.html','Explorer','expl','expl'],
  ['wallet.html','Wallet','wallet','wallet'],
  ['trade.html','Trade','trade','trade'],
  ['mining.html','Mining','mine','mine'],
  ['community.html','Community','comm','comm'],
];
const MORE = [
  ['Token & Learn', [
    ['technology.html','Technology','tech','tech'],
    ['architecture.html','Architecture','arch','arch'],
    ['tokenomics.html','Tokenomics','tok','tok'],
    ['whitepaper.html','Whitepaper','wp','wp'],
    ['roadmap.html','Roadmap','rm','rm'],
  ]],
  ['Build', [
    ['developers.html','Developers','dev','dev'],
    ['api.html','API','api','api'],
    ['validators.html','Validators','val','val'],
    ['downloads.html','Downloads','dl','dl'],
    ['dashboard.html','Node Dashboard','dash','dash'],
  ]],
  ['Network', [
    ['mine.html','Browser mining','mmine','mmine'],
    ['dex.html','DEX','dex','dex'],
    ['tokens.html','Tokens','tokens','tokens'],
    ['ecosystem.html','Ecosystem','eco','eco'],
  ]],
  ['Company', [
    ['security.html','Security','sec','sec'],
    ['about.html','About','about','about'],
    ['news.html','News','news','news'],
    ['contact.html','Contact','contact','contact'],
  ]],
];

function nav(active) {
  const links = NAV.map(([h,t,k,ico]) =>
    `<a class="nl${k===active?' active':''}" href="${h}">${ic(ico)}<span>${t}</span></a>`).join('');
  const moreFlat = MORE.flatMap(g => g[1]);
  const moreActive = moreFlat.some(([, , k]) => k === active);
  const more = MORE.map(([g, items]) =>
    `<div class="ng">${g}</div>` +
    items.map(([h,t,k,ico]) =>
      `<a${k===active?' class="active"':''} href="${h}">${ic(ico)}<span>${t}</span></a>`).join('')
  ).join('');
  const n = document.querySelector('nav.top') || document.querySelector('nav');
  if (!n) return;
  n.classList.add('top');
  n.innerHTML = `
    <div class="wrap">
      <a class="brand" href="index.html"><img src="assets/logo-mark.svg" alt="Alpha Blockchain" width="34" height="34">Alpha</a>
      <button class="burger" id="burger" aria-label="Open menu" aria-expanded="false" aria-controls="nl-links">☰</button>
      <span class="netchip" id="netchip">mainnet</span>
      <div class="nl-links" id="nl-links">
        ${links}
        <details class="navmore${moreActive ? ' hasactive' : ''}"><summary>${ic('dash')}<span>More</span></summary><div class="navdrop">${more}</div></details>
        <a class="btn btn-primary btn-sm navcta" href="wallet.html">Open Wallet</a>
      </div>
    </div>`;
  const b = el('burger');
  const close = () => {
    n.classList.remove('open');
    if (b) b.setAttribute('aria-expanded', 'false');
    const d = n.querySelector('.navmore');
    if (d) d.removeAttribute('open');
  };
  if (b) b.onclick = () => {
    const open = n.classList.toggle('open');
    b.setAttribute('aria-expanded', String(open));
  };
  n.querySelectorAll('.nl-links a').forEach(a =>
    a.addEventListener('click', close));
  // "More" dropdown closes on any click outside it — <details> alone only
  // toggles when the summary itself is clicked again
  document.addEventListener('click', e => {
    const d = n.querySelector('.navmore');
    if (d && d.open && !d.contains(e.target)) d.removeAttribute('open');
  });
  document.addEventListener('keydown', e => {
    if (e.key === 'Escape') close();
  });
  const paintNetchip = s => {
    const c = el('netchip');
    if (c) {
      c.textContent = s.chain + " · " + fmt(s.height);
      c.title = s.chain + " network · block " + fmt(s.height);
    }
  };
  const pollNetchip = () => api('stats').then(paintNetchip).catch(() => {});
  api('stats').then(s => {
    paintNetchip(s);
    // test networks must be unmistakable — coins have no value
    if (s.chain && s.chain !== 'main' && !window.__netBanner) {
      window.__netBanner = true;
      const b = document.createElement('div');
      b.style.cssText = 'position:fixed;top:0;left:0;right:0;z-index:9999;' +
        'background:#7a4a00;color:#fff;text-align:center;font:600 13px/1.4 ' +
        'system-ui;padding:8px 12px';
      b.textContent = `TEST NETWORK (${s.chain}) — coins shown here have ` +
        `NO value. Public mainnet is https://alphacoin.network`;
      document.body.prepend(b);
      document.body.style.paddingTop = '34px';
    }
  }).catch(() => { const c = el('netchip'); if (c) c.textContent = 'node offline'; });
  setInterval(pollNetchip, 30000);
}

function footer() {
  if (document.querySelector('footer.site')) return;
  const f = document.createElement('footer');
  f.className = 'site';
  f.innerHTML = `
    <div class="wrap">
      <div class="fl">
        <a href="index.html">Home</a><a href="about.html">About</a>
        <a href="technology.html">Technology</a><a href="architecture.html">Architecture</a>
        <a href="coin.html">ALPHA Coin</a><a href="tokenomics.html">Tokenomics</a>
        <a href="whitepaper.html">Whitepaper</a><a href="roadmap.html">Roadmap</a>
        <a href="explorer.html">Explorer</a><a href="wallet.html">Wallet</a>
        <a href="trade.html">Trade</a>
        <a href="mining.html">Mining</a><a href="mine.html">Browser mining</a>
        <a href="validators.html">Validators</a><a href="developers.html">Developers</a>
        <a href="api.html">API</a><a href="security.html">Security</a>
        <a href="tokens.html">Tokens</a><a href="dex.html">DEX</a>
        <a href="ecosystem.html">Ecosystem</a><a href="downloads.html">Downloads</a>
        <a href="dashboard.html">Dashboard</a><a href="news.html">News</a>
        <a href="community.html">Community</a><a href="contact.html">Contact</a>
      </div>
      <div>Alpha Blockchain — security-first hybrid PoW + PoS · exactly 21,000,000 ALPHA</div>
      <div style="margin-top:6px">© ${new Date().getFullYear()} Alpha Blockchain</div>
    </div>`;
  document.body.appendChild(f);
}

function paintStats(targetId, s) {
  const box = el(targetId);
  if (!box || !s) return;
  const pos = s.pos_enabled === true ? 'live' :
              s.pos_enabled === false ? 'off' : '—';
  box.innerHTML = `
    <div class="stat"><b>${fmt(s.height)}</b><span>Height</span></div>
    <div class="stat"><b>${fmt(s.supply)} α</b><span>Supply</span></div>
    <div class="stat"><b>${fmt(s.difficulty)}</b><span>Difficulty</span></div>
    <div class="stat"><b>${fmtHash(s.hashrate)}</b><span>Hashrate</span></div>
    <div class="stat"><b>${fmt(s.mempool)}</b><span>Mempool</span></div>
    <div class="stat"><b>${fmt(s.connections)}</b><span>Peers</span></div>
    <div class="stat"><b>${pos}</b><span>PoS</span></div>
    <div class="stat"><b>${s.chain}</b><span>Network</span></div>`;
}

async function loadStats(targetId) {
  const box = el(targetId);
  if (!box) return;
  try {
    const cached = sessionStorage.getItem('alpha_stats');
    if (cached) {
      const s = JSON.parse(cached);
      // A stored 0 is usually a reconnect gap. Don't paint it — the
      // next response below is the live count.
      if (s && s.connections) paintStats(targetId, s);
    }
  } catch (e) {}
  try {
    const s = await api('stats');
    try { sessionStorage.setItem('alpha_stats', JSON.stringify(s)); } catch (e) {}
    paintStats(targetId, s);
    setTimeout(() => loadStats(targetId), 15000);
  } catch (e) {
    if (!box.querySelector('.stat')) {
      box.innerHTML = '<div class="note">Network data unavailable — ' +
        'the node may be restarting. Retrying automatically.</div>';
    }
    setTimeout(() => loadStats(targetId), 30000);
  }
}

/* ---- PWA: installable app shell (manifest + meta + service worker) ---- */
(function pwa() {
  const head = document.head;
  try {
    if (!document.querySelector('link[rel="manifest"]')) {
      const l = document.createElement('link');
      l.rel = 'manifest'; l.href = '/manifest.json';
      head.appendChild(l);
    }
    const metas = [
      ['name', 'mobile-web-app-capable', 'content', 'yes'],
      ['name', 'apple-mobile-web-app-capable', 'content', 'yes'],
      ['name', 'apple-mobile-web-app-status-bar-style', 'content', 'black-translucent'],
      ['name', 'apple-mobile-web-app-title', 'content', 'Alpha'],
      ['name', 'theme-color', 'content', '#07090f'],
    ];
    metas.forEach(([k1, k2, k3, v]) => {
      if (!document.querySelector(`meta[${k1}="${k2}"]`)) {
        const m = document.createElement('meta');
        m.setAttribute(k1, k2); m.setAttribute(k3, v);
        head.appendChild(m);
      }
    });
    if (!document.querySelector('link[rel="apple-touch-icon"]')) {
      const a = document.createElement('link');
      a.rel = 'apple-touch-icon'; a.href = '/assets/apple-touch-icon.png';
      head.appendChild(a);
    }
    if ('serviceWorker' in navigator) {
      addEventListener('load', () => {
        navigator.serviceWorker.register('/sw.js').catch(() => {});
      });
    }
    pwaInstall();
  } catch (e) {}
})();

/* ---- PWA install button: shows only while the app is NOT installed ---- */
function pwaInstall() {
  try {
    const standalone = () =>
      matchMedia('(display-mode: standalone)').matches ||
      navigator.standalone === true;
    if (standalone()) return;                       // already installed → no prompt

    const css = document.createElement('style');
    css.textContent =
      '#pwa-install{position:fixed;left:50%;bottom:14px;transform:translateX(-50%);' +
      'z-index:9999;padding:10px 18px;border-radius:999px;border:1px solid var(--line,#2a3550);' +
      'background:var(--card,#101623);color:var(--text,#e8ecf4);font:600 13px/1 system-ui,sans-serif;' +
      'box-shadow:0 6px 24px rgba(0,0,0,.45);cursor:pointer;display:none;' +
      'align-items:center;gap:8px;max-width:calc(100vw - 24px)}' +
      '#pwa-install:hover{border-color:var(--accent,#5ee6ff)}' +
      '#pwa-install .pwa-x{border:0;background:none;color:var(--dim,#8b96ad);cursor:pointer;' +
      'font-size:15px;padding:0 2px;line-height:1}' +
      '#pwa-ios{position:fixed;inset:0;z-index:10000;background:rgba(4,6,12,.72);' +
      'display:none;align-items:center;justify-content:center;padding:20px}' +
      '#pwa-ios .box{background:var(--card,#101623);border:1px solid var(--line,#2a3550);' +
      'border-radius:14px;max-width:360px;padding:20px;color:var(--text,#e8ecf4);font:14px/1.6 system-ui,sans-serif}' +
      '#pwa-ios b{color:var(--accent,#5ee6ff)}' +
      '#pwa-ios .x{float:right;border:0;background:none;color:var(--dim,#8b96ad);font-size:18px;cursor:pointer}';
    document.head.appendChild(css);

    const wrap = document.createElement('div');
    wrap.innerHTML =
      '<button id="pwa-install" type="button">⬇ Install Alpha App</button>' +
      '<div id="pwa-ios"><div class="box"><button class="x" id="pwa-ios-x" type="button">✕</button>' +
      '<b>Install Alpha App</b><br><br>' +
      '1. Tap the <b>Share</b> button (square with ↑) in Safari<br>' +
      '2. Choose <b>“Add to Home Screen”</b><br>' +
      '3. Tap <b>Add</b> — the app opens fullscreen, no browser bar</div></div>';
    document.body.appendChild(wrap);
    const btn = document.getElementById('pwa-install');
    const iosHint = document.getElementById('pwa-ios');
    document.getElementById('pwa-ios-x').onclick = () => { iosHint.style.display = 'none'; };

    let dismissed = false;
    try { dismissed = localStorage.getItem('alpha_pwa_dismiss') === '1'; } catch (e) {}
    const show = () => { if (!dismissed) btn.style.display = 'flex'; };

    // Android / desktop Chrome: real install prompt
    let installEvt = null;
    window.addEventListener('beforeinstallprompt', e => {
      e.preventDefault();
      installEvt = e;
      show();
    });
    window.addEventListener('appinstalled', () => {
      installEvt = null;
      btn.style.display = 'none';
    });

    btn.onclick = () => {
      if (installEvt) {
        installEvt.prompt();
        installEvt.userChoice.finally(() => { installEvt = null; });
      } else {
        iosHint.style.display = 'flex';      // iOS Safari path
      }
    };
    // small ✕ to dismiss for a while
    const x = document.createElement('button');
    x.className = 'pwa-x'; x.type = 'button'; x.textContent = '✕';
    x.title = 'Not now';
    x.onclick = () => {
      btn.style.display = 'none';
      try { localStorage.setItem('alpha_pwa_dismiss', '1'); } catch (e) {}
    };
    btn.appendChild(x);

    // iOS Safari never fires beforeinstallprompt → show the button right away
    const isIOS = /iPad|iPhone|iPod/.test(navigator.userAgent) ||
      (navigator.platform === 'MacIntel' && navigator.maxTouchPoints > 1);
    if (isIOS) show();
  } catch (e) {}
}
