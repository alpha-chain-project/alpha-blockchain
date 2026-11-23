/* Alpha Blockchain — shared site helpers + nav (new design system) */
const api = p => fetch('/api/' + p).then(r => r.json());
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
  ['architecture.html','Architecture','arch'],
  ['coin.html','ALPHA Coin','coin'],
  ['tokenomics.html','Tokenomics','tok'],
  ['mining.html','Mining','mine'],
  ['validators.html','Validators','val'],
  ['explorer.html','Explorer','expl'],
  ['wallet.html','Wallet','wallet'],
  ['developers.html','Developers','dev'],
  ['api.html','API','api'],
  ['whitepaper.html','Whitepaper','wp'],
  ['roadmap.html','Roadmap','rm'],
  ['security.html','Security','sec'],
];
const MORE = [
  ['tokens.html','Tokens'],
  ['dex.html','DEX'],
  ['ecosystem.html','Ecosystem'],
  ['downloads.html','Downloads'],
  ['news.html','News'],
  ['about.html','About'],
  ['community.html','Community'],
  ['contact.html','Contact'],
];

function nav(active) {
  const links = NAV.map(([h,t,k]) =>
    `<a class="nl${k===active?' active':''}" href="${h}">${t}</a>`).join('');
  const more = MORE.map(([h,t]) => `<a href="${h}">${t}</a>`).join('') +
    `<a href="https://t.me/alpha_blockchain_official" target="_blank" rel="noopener">Telegram</a>` +
    `<a href="https://discord.gg/p89Z2SsCeg" target="_blank" rel="noopener">Discord</a>`;
  const n = document.querySelector('nav.top') || document.querySelector('nav');
  if (!n) return;
  n.classList.add('top');
  n.innerHTML = `
    <div class="wrap">
      <a class="brand" href="index.html"><img src="assets/logo-mark.svg" alt="Alpha">Alpha</a>
      <button class="burger" id="burger" aria-label="menu">☰</button>
      <div class="nl-links" id="nl-links" style="display:contents">
        ${links}
        <details class="navmore"><summary>More ▾</summary><div class="navdrop">${more}</div></details>
      </div>
      <span class="netchip" id="netchip">…</span>
    </div>`;
  const b = el('burger');
  if (b) b.onclick = () => n.classList.toggle('open');
  api('stats').then(s => {
    const c = el('netchip');
    if (c) c.textContent = `● ${s.chain} · ${fmt(s.height)} blocks`;
  }).catch(() => { const c = el('netchip'); if (c) c.textContent = 'node offline'; });
}

function footer() {
  if (document.querySelector('footer.site')) return;
  const f = document.createElement('footer');
  f.className = 'site';
  f.innerHTML = `
    <div class="wrap">
      <div class="fl">
        <a href="index.html">Home</a><a href="technology.html">Technology</a>
        <a href="tokenomics.html">Tokenomics</a><a href="mining.html">Mining</a>
        <a href="validators.html">Validators</a><a href="explorer.html">Explorer</a>
        <a href="wallet.html">Wallet</a><a href="developers.html">Developers</a>
        <a href="api.html">API</a><a href="whitepaper.html">Whitepaper</a>
        <a href="roadmap.html">Roadmap</a><a href="security.html">Security</a>
      </div>
      <div>Alpha Blockchain — security-first hybrid PoW + PoS · exactly 21,000,000 ALPHA</div>
      <div style="margin-top:6px">© ${new Date().getFullYear()} Alpha Blockchain ·
        <a href="https://t.me/alpha_blockchain_official" target="_blank" rel="noopener">Telegram</a> ·
        <a href="https://discord.gg/p89Z2SsCeg" target="_blank" rel="noopener">Discord</a> ·
        <a href="https://www.reddit.com/r/alphablockchain/" target="_blank" rel="noopener">Reddit</a></div>
    </div>`;
  document.body.appendChild(f);
}

async function loadStats(targetId) {
  try {
    const s = await api('stats');
    el(targetId).innerHTML = `
      <div class="stat"><div class="k">Height</div><b>${fmt(s.height)}</b></div>
      <div class="stat"><div class="k">Supply</div><b>${fmt(s.supply)} α</b></div>
      <div class="stat"><div class="k">Difficulty</div><b>${fmt(s.difficulty)}</b></div>
      <div class="stat"><div class="k">Hashrate</div><b>${fmtHash(s.hashrate)}</b></div>
      <div class="stat"><div class="k">Mempool</div><b>${fmt(s.mempool)}</b></div>
      <div class="stat"><div class="k">Peers</div><b>${fmt(s.connections)}</b></div>
      <div class="stat"><div class="k">Network</div><b>${s.chain}</b></div>`;
  } catch (e) {
    el(targetId).innerHTML = '<div class="note">node offline — start alphad then alphaweb</div>';
  }
}
