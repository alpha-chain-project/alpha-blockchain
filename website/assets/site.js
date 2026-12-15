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

const NAV = [
  ['index.html','Home','home'],
  ['technology.html','Technology','tech'],
  ['coin.html','ALPHA Coin','coin'],
  ['explorer.html','Explorer','expl'],
  ['wallet.html','Wallet','wallet'],
  ['mining.html','Mining','mine'],
  ['developers.html','Developers','dev'],
  ['roadmap.html','Roadmap','rm'],
];
const MORE = [
  ['architecture.html','Architecture','arch'],
  ['tokenomics.html','Tokenomics','tok'],
  ['mining.html#browser-miner','Browser mining','mmine'],
  ['validators.html','Validators','val'],
  ['api.html','API','api'],
  ['whitepaper.html','Whitepaper','wp'],
  ['security.html','Security','sec'],
  ['tokens.html','Tokens','tokens'],
  ['dex.html','DEX','dex'],
  ['ecosystem.html','Ecosystem','eco'],
  ['downloads.html','Downloads','dl'],
  ['dashboard.html','Node Dashboard','dash'],
  ['news.html','News','news'],
  ['about.html','About','about'],
  ['community.html','Community','comm'],
  ['contact.html','Contact','contact'],
];

function nav(active) {
  const links = NAV.map(([h,t,k]) =>
    `<a class="nl${k===active?' active':''}" href="${h}">${t}</a>`).join('');
  const moreActive = MORE.some(([, , k]) => k === active);
  const more = MORE.map(([h,t,k]) =>
    `<a${k===active?' class="active"':''} href="${h}">${t}</a>`).join('');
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
        <details class="navmore${moreActive ? ' hasactive' : ''}"><summary>More</summary><div class="navdrop">${more}</div></details>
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
        <a href="index.html">Home</a><a href="technology.html">Technology</a>
        <a href="tokenomics.html">Tokenomics</a><a href="mining.html#browser-miner">Browser mining</a>
        <a href="validators.html">Validators</a><a href="explorer.html">Explorer</a>
        <a href="wallet.html">Wallet</a><a href="developers.html">Developers</a>
        <a href="api.html">API</a><a href="whitepaper.html">Whitepaper</a>
        <a href="roadmap.html">Roadmap</a><a href="security.html">Security</a>
        <a href="tokens.html">Tokens</a><a href="dex.html">DEX</a>
        <a href="downloads.html">Downloads</a><a href="dashboard.html">Dashboard</a>
        <a href="architecture.html">Architecture</a>
      </div>
      <div>Alpha Blockchain — security-first hybrid PoW + PoS · exactly 21,000,000 ALPHA</div>
      <div style="margin-top:6px">© ${new Date().getFullYear()} Alpha Blockchain ·
        <a href="community.html">Community</a></div>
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
