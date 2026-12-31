/* ALPHA/USDT trade desk — Buy/Sell only. USDT deposits & withdrawals
   live in the Wallet page. Requires the on-device Alpha wallet. */
let MIN_SWAP = 0.01;           // from market snapshot — effectively no minimum
const TICK_MS = 1200;          // live bundle poll — stays under rate limit
let side = "buy";
let ordertype = "market";      // market | limit
let fees = null;
let market = null;
let pending = null;
let poll = null;
let tf = "1h";
let ctype = "candles";
let wallet = null;             // {alpha, bsc} once detected
let walletBusy = false;
let viewOff = 0;               // candles hidden off the right edge (pan)
let viewSpan = 0;              // visible candle count (0 = all)

async function tradeGet(path) {
  const r = await fetch("/api/" + path, { cache: "no-store" });
  const j = await r.json();
  if (!r.ok || j.error) throw new Error(j.error || "request failed");
  return j;
}
async function tradePost(path, body) {
  const r = await fetch("/api/" + path, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  });
  const j = await r.json();
  if (!r.ok || j.error) throw new Error(j.error || "request failed");
  return j;
}

function $(id) { return document.getElementById(id); }
function fmtUsdt(n) {
  return Number(n || 0).toLocaleString("en-US",
    { minimumFractionDigits: 2, maximumFractionDigits: 2 });
}
function fmtAlpha(n) {
  return Number(n || 0).toLocaleString("en-US",
    { maximumFractionDigits: 4 });
}
function fmtPrice(n) {
  return "$" + Number(n || 0).toLocaleString("en-US",
    { minimumFractionDigits: 2, maximumFractionDigits: 6 });
}
function setMsg(text, bad) {
  $("msg").textContent = text || "";
  $("msg").className = "note-sm " + (bad ? "errbox" : "");
}

/* ---------------- chart ---------------- */
/* default live-view span: fit candles at ~7px each so phones stay readable */
function chartAutoSpan(n, w) {
  return Math.max(24, Math.min(n, Math.floor(((w || 720) - 32) / 7)));
}

function drawChart(allCandles) {
  const c = $("chart");
  const ctx = c.getContext("2d");
  const dpr = window.devicePixelRatio || 1;
  const boxW = Math.max(320, c.clientWidth || 720);
  const boxH = Math.max(200, c.clientHeight || 280);
  if (c.width !== Math.round(boxW * dpr) || c.height !== Math.round(boxH * dpr)) {
    c.width = Math.round(boxW * dpr);
    c.height = Math.round(boxH * dpr);
  }
  ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
  const w = boxW, h = boxH;
  ctx.clearRect(0, 0, w, h);
  if (!allCandles || !allCandles.length) return;
  // pan/zoom window: viewOff candles back from the live edge, viewSpan wide.
  // Default (live) view auto-fits so each candle gets ~7px — readable on
  // phones instead of squeezing all history into a sliver.
  const nAll = allCandles.length;
  const span = Math.max(8, Math.min(viewSpan || chartAutoSpan(nAll, w), nAll));
  const off = Math.max(0, Math.min(viewOff, nAll - span));
  const candles = allCandles.slice(nAll - span - off, nAll - off);
  const highs = candles.map(x => x.h);
  const lows = candles.map(x => x.l);
  const live = Number(window.__lastPrice) || 0;
  let max = Math.max(...highs, 0.10, live);
  let min = Math.min(...lows, 0.10, live || Infinity);
  if (min === Infinity) min = Math.max(0, max - 0.01);
  if (max === min) { max += 0.0001; min = Math.max(0, min - 0.0001); }
  const pad = 16;
  const y = v => pad + (max - v) / (max - min) * (h - pad * 2);
  const cw = (w - pad * 2) / candles.length;
  if (ctype === "candles") {
    candles.forEach((k, i) => {
      const x = pad + i * cw + cw / 2;
      const up = k.c >= k.o;
      ctx.strokeStyle = up ? "#34e0a1" : "#ff5d6c";
      ctx.fillStyle = ctx.strokeStyle;
      ctx.beginPath();
      ctx.moveTo(x, y(k.h));
      ctx.lineTo(x, y(k.l));
      ctx.stroke();
      const top = y(Math.max(k.o, k.c));
      const bot = y(Math.min(k.o, k.c));
      ctx.fillRect(x - Math.max(2, cw * 0.3), top, Math.max(4, cw * 0.6), Math.max(1, bot - top));
    });
  } else {
    const pts = candles.map((k, i) => [pad + i * cw + cw / 2, y(k.c)]);
    const up = (candles[candles.length - 1].c || 0) >= (candles[0].o || 0);
    const col = up ? "#34e0a1" : "#ff5d6c";
    if (ctype === "area") {
      const g = ctx.createLinearGradient(0, pad, 0, h - pad);
      g.addColorStop(0, up ? "rgba(52,224,161,.28)" : "rgba(255,93,108,.28)");
      g.addColorStop(1, "rgba(0,0,0,0)");
      ctx.beginPath();
      ctx.moveTo(pts[0][0], h - pad);
      pts.forEach(p => ctx.lineTo(p[0], p[1]));
      ctx.lineTo(pts[pts.length - 1][0], h - pad);
      ctx.closePath();
      ctx.fillStyle = g;
      ctx.fill();
    }
    ctx.strokeStyle = col;
    ctx.lineWidth = 2;
    ctx.lineJoin = "round";
    ctx.beginPath();
    pts.forEach((p, i) => i ? ctx.lineTo(p[0], p[1]) : ctx.moveTo(p[0], p[1]));
    ctx.stroke();
    ctx.lineWidth = 1;
    const lp = pts[pts.length - 1];
    ctx.fillStyle = col;
    ctx.beginPath();
    ctx.arc(lp[0], lp[1], 3.5, 0, Math.PI * 2);
    ctx.fill();
  }
  if (live > 0 && live >= min && live <= max) {
    ctx.strokeStyle = "#f0b429";
    ctx.setLineDash([5, 4]);
    ctx.beginPath();
    ctx.moveTo(pad, y(live));
    ctx.lineTo(w - pad, y(live));
    ctx.stroke();
    ctx.setLineDash([]);
    ctx.fillStyle = "#f0b429";
    ctx.font = "11px monospace";
    ctx.fillText(fmtPrice(live), pad + 4, y(live) - 4);
  }
  paintNav();
}

/* ---------------- activity feed ---------------- */
const KIND_LABEL = { buy: "Buy", sell: "Sell", deposit: "Deposit", withdraw: "Withdraw" };
const KIND_CLS = { buy: "bid", sell: "ask", deposit: "", withdraw: "" };
function renderActivity(items) {
  const rows = ['<tr><th>Time</th><th>Type</th><th>Address</th><th>Amount</th><th>Status</th></tr>'];
  (items || []).slice(0, 30).forEach(t => {
    const d = new Date(t.ts * 1000);
    const tm = d.toLocaleDateString("en-GB") + " " +
      d.toLocaleTimeString("en-GB", { hour12: false });
    const kind = KIND_LABEL[t.kind] || t.kind;
    const amt = t.kind === "buy" || t.kind === "sell"
      ? fmtUsdt(t.usdt) + " USDT"
      : fmtUsdt(t.usdt) + " USDT";
    const sub = t.kind === "buy" ? fmtAlpha(t.alpha) + " ALPHA"
      : t.kind === "sell" ? "→ " + fmtUsdt(t.usdt) + " USDT"
      : "";
    rows.push(`<tr><td>${tm}</td><td class="${KIND_CLS[t.kind] || ""}">${kind}</td>` +
      `<td class="note-sm">${t.addr || ""}${sub ? " · " + sub : ""}</td>` +
      `<td>${amt}</td><td class="note-sm">${t.status}</td></tr>`);
  });
  if (rows.length === 1) rows.push('<tr><td colspan="5" class="note-sm">No activity yet — be the first.</td></tr>');
  $("activity").innerHTML = rows.join("");
}

/* ---------------- my orders ---------------- */
const SIDE_CLS = { buy: "bid", sell: "ask" };
function _ordTime(ts) {
  const d = new Date((ts || 0) * 1000);
  return d.toLocaleDateString("en-GB") + " " +
    d.toLocaleTimeString("en-GB", { hour12: false });
}
let _myOrdersAt = 0;
async function loadMyOrders(force) {
  const tb = $("myorders"), hint = $("myordershint");
  if (!tb) return;
  // the tick polls every ~1.2s — orders don't need that rate and the API
  // rate-limits; refresh at most every 8s (or on demand)
  if (!force && Date.now() - _myOrdersAt < 8000) return;
  _myOrdersAt = Date.now();
  const acct = acct0() || (wallet ? wallet.alpha : "");
  if (!acct) {
    tb.innerHTML = '<tr><td colspan="6" class="note-sm">Connect your wallet to see your orders.</td></tr>';
    if (hint) hint.textContent = "Connect your wallet to see your buy and sell orders — every order is listed here automatically.";
    return;
  }
  try {
    const d = await tradeGet("trade/orders?account=" + encodeURIComponent(acct) + "&limit=100");
    const orders = d.orders || [];
    const head = '<tr><th>Time</th><th>Side</th><th>Pay</th><th>Get</th><th>Price</th><th>Status</th></tr>';
    if (!orders.length) {
      tb.innerHTML = head + '<tr><td colspan="6" class="note-sm">No orders yet — buys and sells will appear here automatically.</td></tr>';
      if (hint) hint.textContent = "Your buy and sell orders for " + acct.slice(0, 14) + "…";
      return;
    }
    const body = orders.map(o => {
      const isBuy = o.side === "buy";
      const pay = isBuy ? fmtUsdt(o.pay_amount || o.usdt) + " USDT"
                        : fmtAlpha(o.pay_amount || o.alpha) + " ALPHA";
      const get = isBuy ? fmtAlpha(o.alpha) + " ALPHA"
                        : fmtUsdt(o.usdt) + " USDT";
      const px = o.price ? "$" + Number(o.price).toFixed(4) : "—";
      const st = (o.status || "") + (o.error ? " · " + o.error : "");
      const tx = o.payout_txid
        ? ` <a class="note-sm" href="explorer.html#tx/${o.payout_txid}" style="color:var(--accent,#5ee6ff)">tx</a>` : "";
      return `<tr><td>${_ordTime(o.created)}</td>` +
        `<td class="${SIDE_CLS[o.side] || ""}">${isBuy ? "BUY" : "SELL"}</td>` +
        `<td>${pay}</td><td>${get}</td><td>${px}</td>` +
        `<td class="note-sm">${st}${tx}</td></tr>`;
    }).join("");
    tb.innerHTML = head + body;
    if (hint) hint.textContent = orders.length + " order" + (orders.length === 1 ? "" : "s") +
      " · newest first — buys and sells settle automatically.";
  } catch (e) {
    tb.innerHTML = '<tr><td colspan="6" class="note-sm">Could not load orders — retrying…</td></tr>';
  }
}

function renderFees() {
  const box = $("feebox");
  if (!box) return;
  if (!fees) { box.textContent = "BSC fee estimate unavailable."; return; }
  const usd = fees.fee_usd != null ? ` (~$${Number(fees.fee_usd).toFixed(4)})` : "";
  box.className = "note-sm " + (fees.high ? "fee-high" : "fee-low");
  box.textContent = `${fees.note} Estimated fee: ${Number(fees.fee_bnb).toFixed(8)} BNB${usd} at ${Number(fees.gas_price_gwei).toFixed(2)} gwei.`;
}

/* ---------------- balances ---------------- */
let lastAlphaBal = null;      // null = not fetched yet — shows "—" not "0"
let usdtBalAcct = "";         // account __usdtBal belongs to
let bscUsdtBal = 0;           // real BEP-20 USDT in the wallet's BSC address
let gasSponsorMin = 0.01;     // from market snapshot — min deposit for gas sponsorship
async function refreshAlphaBal() {
  const acct = $("alpha").value.trim();
  if (!acct || !wallet) { lastAlphaBal = null; paintBal(); return; }
  try {
    const a = await fetch("/api/address/" + encodeURIComponent(acct), { cache: "no-store" }).then(r => r.json());
    lastAlphaBal = Number(a.balance) || 0;
  } catch (e) {}
  paintBal();
}
/* real USDT sitting in the wallet's own BSC address — the balance users
   actually deposited from Binance/exchange */
async function refreshBscUsdt() {
  const bb = $("bscusdt");
  if (!wallet || !wallet.bsc) { bscUsdtBal = 0; if (bb) bb.textContent = "—"; return; }
  try {
    if (typeof evmUsdtBalance !== "function") return;
    bscUsdtBal = await evmUsdtBalance(wallet.bsc);
  } catch (e) {}
  paintBal();
}
function paintBal() {
  const acct = $("alpha").value.trim();
  // balances only show for the connected wallet's account — a typed-in
  // address that is not the wallet gets "—", never a mismatched pair
  const show = !!(wallet && acct);
  const usdt = usdtBalAcct === acct ? (window.__usdtBal || 0) : 0;
  const ub = $("usdtbal"), ab = $("alphabal"), bb = $("bscusdt");
  const uw = $("usdtbalwrap");
  // the platform trade balance only matters once it holds funds — a
  // zero row just confuses (the BSC wallet balance above is the real one)
  if (uw) uw.style.display = usdt > 0 ? "" : "none";
  if (bb) bb.textContent = (wallet && wallet.bsc)
    ? fmtUsdt(bscUsdtBal) + " USDT" : "—";
  if (ub) ub.textContent = show ? fmtUsdt(usdt) + " USDT" : "—";
  if (ab) ab.textContent = (show && lastAlphaBal != null)
    ? fmtAlpha(lastAlphaBal) + " ALPHA" : "—";
  const av = $("swapavail");
  if (av) av.textContent = show
    ? (side === "buy"
        ? "Available: " + fmtUsdt(bscUsdtBal) + " USDT in BSC wallet" +
          (usdt > 0 ? " · " + fmtUsdt(usdt) + " USDT platform balance" : "")
        : (lastAlphaBal != null
            ? "Available: " + fmtAlpha(lastAlphaBal) + " ALPHA in wallet"
            : "Available: — ALPHA in wallet"))
    : "";
}

/* ---------------- live bundle ---------------- */
async function loadTick() {
  // balance + activity are scoped to the address in the field (which the
  // wallet fills with its own address) — never a stale wallet value
  const acct = ($("alpha").value || "").trim() || (wallet ? wallet.alpha : "");
  const j = await tradeGet("trade/tick?interval=" + tf + "&limit=120" +
    (acct ? "&account=" + encodeURIComponent(acct) : ""));
  market = j.market;
  if (j.market && j.market.gas_sponsor_min_usdt)
    gasSponsorMin = Number(j.market.gas_sponsor_min_usdt) || 0.01;
  if (j.market && j.market.min_swap_usdt)
    MIN_SWAP = Number(j.market.min_swap_usdt) || 0.01;
  window.__lastPrice = Number(market.price) || 0;
  const pxEl = $("px");
  const newPx = Number(market.price) || 0;
  pxEl.textContent = fmtPrice(market.price);
  if (window.__prevPx && newPx !== window.__prevPx) {
    pxEl.style.color = newPx > window.__prevPx
      ? "var(--finality,#34e0a1)" : "var(--danger,#ff5d6c)";
    setTimeout(() => { pxEl.style.color = ""; }, 1200);
  }
  window.__prevPx = newPx;
  const fb = Number(market.fee_bps || 0) / 100;
  const feeEl = $("feenote");
  if (feeEl) feeEl.textContent = fb > 0
    ? `Trading fee ${fb}% (paid in ALPHA).`
    : "No trading fee.";
  if (j.balance) {
    window.__usdtBal = Number(j.balance.usdt) || 0;
    usdtBalAcct = acct;
    paintBal();
  }
  window.__lastCandles = j.candles;
  drawChart(j.candles);
  const u = $("chartupd");
  if (u) u.textContent = "Updated " + new Date().toLocaleTimeString();
  renderActivity(j.activity || j.trades);
  loadMyOrders().catch(() => {});
  // order statuses move faster than the 8s list refresh — keep the
  // in-flight order's own poll untouched (watch()), this is display only
}

/* ---------------- wallet gate ---------------- */
const SIDE_HINT = {
  buy: "USDT leaves your BSC wallet (platform covers gas) — ALPHA is sent to your wallet address. Limit buy fills when price drops to your limit.",
  sell: "ALPHA is sent to the treasury address — USDT is paid straight to your BSC wallet. Limit sell fills when price rises to your limit.",
};
function setWallet(w) {
  wallet = w || null;
  const hint = $("wallethint");
  const btn = $("previewbtn");
  const ws = $("wstate");
  if (wallet) {
    const set = (id, v) => { const e = $(id); if (e && !e.value) e.value = v; };
    set("alpha", wallet.alpha);
    if (ws) ws.innerHTML = `<span class="note-sm" style="color:var(--finality,#34e0a1)">✓ Connected · ` +
      `<span class="mono">${wallet.alpha.slice(0, 12)}…${wallet.alpha.slice(-4)}</span> ` +
      `<a href="wallet.html" style="color:var(--accent,#5ee6ff)">change</a></span>`;
    if (hint) { hint.textContent = "🔗 Wallet connected — orders will use this ALPHA address. USDT side uses your BSC address: " + wallet.bsc.slice(0, 10) + "…"; hint.classList.remove("hidden"); }
    if (btn) btn.disabled = false;
    refreshAlphaBal();
    refreshBscUsdt();
    loadMyOrders(true).catch(() => {});
    $("alpha").dispatchEvent(new Event("change"));
  } else {
    if (ws) ws.innerHTML = `<a class="note-sm" href="wallet.html" style="color:var(--accent,#5ee6ff)">🔓 Connect wallet →</a>`;
    if (hint) { hint.textContent = "🔒 Connect your Alpha wallet to trade — orders need a wallet on this device. Buy spends USDT from your BSC wallet; sell pays USDT back to it."; hint.classList.remove("hidden"); }
    if (btn) btn.disabled = true;
    window.__usdtBal = 0; usdtBalAcct = ""; lastAlphaBal = null;
    bscUsdtBal = 0;
    const a = $("alpha"); if (a) a.value = "";
    paintBal();
  }
  const sh = $("sidehint");
  if (sh) sh.textContent = SIDE_HINT[side];
}

async function detectWallet() {
  const load = s => new Promise(res => { const j = document.createElement("script");
    j.src = s; j.onload = res; j.onerror = res; document.head.appendChild(j); });
  try {
    await load("assets/evm.js?v=9");
    if (typeof evmAddrFromStoredWallet !== "function") { setWallet(null); return; }
    const w = await evmAddrFromStoredWallet();
    setWallet(w);
  } catch (e) { setWallet(null); }
}

/* ---------------- order type / validate ---------------- */
function setOrderType(t) {
  ordertype = t;
  document.querySelectorAll("#otypbtns button").forEach(b =>
    b.classList.toggle("on", b.dataset.ot === t));
  $("limitrow").classList.toggle("hidden", t !== "limit");
  const lbl = $("limitlbl");
  if (lbl) lbl.textContent = side === "buy"
    ? "Buy limit price (USD per ALPHA) — fills when price drops to or below this"
    : "Sell limit price (USD per ALPHA) — fills when price rises to or above this";
  quoteNow();
}

function validate() {
  if (!wallet) throw new Error("Connect your Alpha wallet first — open the Wallet page, then return here.");
  const alpha = $("alpha").value.trim();
  if (!alpha) throw new Error("Enter your ALPHA address. Keys stay in your wallet.");
  const amt = Number($("swapamt").value);
  if (side === "buy") {
    if (!(amt >= MIN_SWAP)) throw new Error("Minimum swap is " + fmtUsdt(MIN_SWAP) + " USDT.");
    // balance sufficiency is decided in preview() — a market buy can also
    // be funded automatically from the wallet's BSC USDT (gas sponsored)
  } else if (!(amt > 0)) {
    throw new Error("Enter an ALPHA amount.");
  } else if (lastAlphaBal != null && acct0() && amt > lastAlphaBal + 1e-9) {
    throw new Error("Not enough ALPHA in your wallet — you have " +
      fmtAlpha(lastAlphaBal) + " ALPHA.");
  }
  const body = { alpha_address: alpha, amount: String($("swapamt").value) };
  if (ordertype === "limit") {
    const lp = Number($("limitpx").value);
    if (!(lp > 0)) throw new Error("Enter a valid limit price (USD).");
    body.limit_price = String($("limitpx").value.trim());
  }
  return body;
}
function acct0() { return ($("alpha").value || "").trim(); }
function curUsdtBal() {
  return usdtBalAcct === acct0() ? (window.__usdtBal || 0) : 0;
}
/* USDT the BSC wallet can actually fund a swap with — kept a cent below
   the balance so the unique deposit tail always fits */
function walletUsableUsdt() {
  if (!wallet || !wallet.bsc) return 0;
  return Math.max(0, Math.floor(bscUsdtBal * 10000) / 10000 - 0.01);
}

async function preview() {
  setMsg("");
  $("result").classList.add("hidden");
  try {
    const body = validate();
    const q = await tradeGet("trade/quote?side=" + side + "&amount=" + encodeURIComponent(body.amount));
    // market buy funding: trade balance first, else auto-swap from the
    // wallet's own BSC USDT (platform sponsors the BSC gas)
    let mode = "direct";
    if (side === "buy" && ordertype === "market") {
      const amtN = Number(body.amount);
      if (amtN > curUsdtBal() + 1e-9) {
        if (wallet && wallet.bsc && bscUsdtBal + 1e-9 >= amtN &&
            amtN >= gasSponsorMin) {
          mode = "autoswap";
        } else {
          const why = (wallet && wallet.bsc && bscUsdtBal + 1e-9 >= amtN)
            ? "swaps under " + fmtUsdt(gasSponsorMin) +
              " USDT can't be gas-sponsored — deposit from an exchange instead (no BNB needed)"
            : "top up your BSC wallet USDT (no BNB needed — platform covers gas), or use Wallet → Deposit";
          throw new Error("Not enough USDT — BSC wallet " +
            fmtUsdt(bscUsdtBal) +
            (curUsdtBal() > 0 ? " · platform balance " + fmtUsdt(curUsdtBal()) : "") +
            ". " + why);
        }
      }
    }
    pending = { mode, path: side === "buy" ? "trade/buy" : "trade/sell", body: side === "buy"
      ? { alpha_address: body.alpha_address, usdt: body.amount,
          limit_price: body.limit_price }
      : { alpha_address: body.alpha_address, amount: body.amount, alpha_amount: body.amount,
          limit_price: body.limit_price,
          bsc_address: (wallet && wallet.bsc) || "" } };
    const isLim = ordertype === "limit";
    $("swapquote").textContent = side === "buy"
      ? (isLim
        ? ("Limit buy " + body.amount + " USDT — est. up to " + q.alpha + " ALPHA if filled at ~$" + $("limitpx").value)
        : ("You receive " + q.alpha + " ALPHA" + (q.fee_alpha ? " (incl. " + q.fee_alpha + " ALPHA fee)" : "")))
      : (isLim
        ? ("Limit sell " + body.amount + " ALPHA — est. " + q.usdt + "+ USDT if filled at ~$" + $("limitpx").value)
        : ("You receive " + q.usdt + " USDT" + (q.fee_alpha ? " (" + q.fee_alpha + " ALPHA fee)" : "")));
    const lpTxt = isLim ? " Limit price: $" + $("limitpx").value + "." : "";
    $("confirmtxt").textContent = mode === "autoswap"
      ? (`Auto-swap ${body.amount} USDT → ~${q.alpha} ALPHA: we will send exactly ` +
         `${body.amount} USDT from your BSC wallet to the platform (the platform covers ` +
         `the BSC gas — no BNB needed) and buy ALPHA straight to your wallet address. ` +
         `Nothing is left over — takes ~1 minute.`)
      : side === "buy"
      ? (`${isLim ? "Limit buy" : "Buy"}: spend ${q.usdt} USDT → receive ~${q.alpha} ALPHA${isLim ? " when price ≤ $" + $("limitpx").value : " at ~$" + q.price}. ALPHA is sent to your wallet address. USDT is held until the order fills or expires.`)
      : (`${isLim ? "Limit sell" : "Sell"}: send ${q.alpha} ALPHA → receive ~${q.usdt} USDT${isLim ? " when price ≥ $" + $("limitpx").value : " at ~$" + q.price}.${lpTxt} USDT is paid directly to your BSC wallet address once the ALPHA deposit confirms.`);
    $("confirm").classList.remove("hidden");
  } catch (e) {
    setMsg(e.message, true);
  }
}

function explorer(order) {
  const hash = order.payout_txid || order.txhash;
  if (!hash) return "";
  if (String(hash).startsWith("0x"))
    return ` <a href="https://bscscan.com/tx/${hash}" target="_blank" rel="noopener">BSC tx</a>`;
  return ` <a href="explorer.html#tx/${hash}">ALPHA tx</a>`;
}

async function confirm() {
  if (!pending) return;
  $("confirmbtn").disabled = true;
  try {
    if (pending.mode === "autoswap") { await autoSwap(); return; }
    const order = await tradePost(pending.path, pending.body);
    $("confirm").classList.add("hidden");
    $("result").classList.remove("hidden");
    const isSell = order.side === "sell";
    const payHtml = order.pay_to
      ? `<div class="note-sm">${isSell ? "Sending" : "Send"} ${order.pay_amount} ` +
        `${order.pay_asset} to:<br>` +
        `<span class="mono" style="word-break:break-all">${order.pay_to}</span> ` +
        `<button class="btn btn-ghost" id="copypay" type="button" style="padding:2px 8px;font-size:12px">⧉ Copy</button></div>`
      : "";
    $("result").innerHTML = `<div class="okbox">Order ${order.id} is ${order.status}.</div>` + payHtml +
      `<div class="note-sm" id="ordstat">Waiting for settlement…</div>`;
    const cp = $("copypay");
    if (cp) cp.onclick = () => {
      navigator.clipboard && navigator.clipboard.writeText(order.pay_to);
      cp.textContent = "Copied ✓";
    };
    /* sells are fully automatic: the order Confirm above was the approval,
       so broadcast the ALPHA deposit straight from the connected wallet —
       no second manual send. Falls back to manual instructions on error. */
    if (isSell && typeof send === "function") {
      const st = $("ordstat");
      try {
        st.textContent = "Preparing secure send…";
        // funds usually sit on the quantum-hybrid address — derive its
        // keys once so send() routes through the ML-DSA path
        if (window.HD && !window.HD.hybrid && window.alphaShowUpgrade)
          await window.alphaShowUpgrade();
        st.textContent = `Sending ${order.pay_amount} ALPHA to the treasury…`;
        const txids = await send({ to: order.pay_to, amt: Number(order.pay_amount),
                     confirm: true, headless: true });
        if (!txids) {
          st.textContent = "Send cancelled — the order stays open; send " +
            "manually from Wallet or cancel the order.";
        } else {
          st.textContent = "✓ ALPHA sent — waiting for block confirmation…";
        }
      } catch (e) {
        st.innerHTML = `Auto-send failed: ${e.message} — send ` +
          `${order.pay_amount} ALPHA manually from Wallet → Send ALPHA ` +
          `to the address above before the order expires.`;
      }
    }
    watch(order.id);
    loadTick().catch(() => {});
  } catch (e) {
    $("result").classList.remove("hidden");
    $("result").innerHTML = `<div class="errbox">${e.message}</div>`;
  } finally {
    $("confirmbtn").disabled = false;
  }
}

/* ---------------- one-click swap: wallet BSC USDT -> ALPHA ----------------
   The user never needs BNB: the platform watches the open deposit order
   and tops up a little BNB to their address so the USDT send has gas. */
async function waitBnbGas(addr) {
  // a USDT send costs ~9e-6 BNB at BSC's 0.05 gwei floor — a tiny top-up
  // covers it 100x over; just wait until the wallet has a little gas
  let want = 0.00003;
  try {
    const gp = BigInt(await bscRpc("eth_gasPrice", []));
    const est = Number(gp > 50000000n ? gp : 50000000n) * 90000 * 3 / 1e18;
    if (est > want) want = est;
  } catch (e) {}
  const t0 = Date.now();
  while (Date.now() - t0 < 120000) {
    try {
      if (await evmBnbBalance(addr) >= want) return;
    } catch (e) {}
    await new Promise(r => setTimeout(r, 3000));
  }
  throw new Error("gas sponsorship is delayed — the deposit order stays open; try again in a minute");
}
async function waitTransferPaid(id) {
  const t0 = Date.now();
  while (Date.now() - t0 < 300000) {
    let o = null;
    try { o = await tradeGet("trade/order/" + id); } catch (e) {}
    if (o) {
      if (o.status === "paid") return;
      if (["expired", "review", "cancelled"].includes(o.status))
        throw new Error("deposit " + o.status + (o.error ? " — " + o.error : ""));
    }
    await new Promise(r => setTimeout(r, 3000));
  }
  throw new Error("deposit is still confirming on BSC — check back in a few minutes; the buy runs once it lands");
}
async function autoSwap() {
  const acct = acct0();
  const amt = Number(String(pending.body.usdt));
  const res = $("result");
  res.classList.remove("hidden");
  $("confirm").classList.add("hidden");
  const step = t => {
    res.innerHTML = `<div class="note-sm">${t}</div>`;
  };
  try {
    step("① Preparing — checking your wallet key…");
    const signer = await evmTradeSigner();
    if (!signer) throw new Error("wallet key unavailable — open the Wallet page once on this device");
    if (wallet.bsc && signer.addr.toLowerCase() !== wallet.bsc.toLowerCase())
      throw new Error("BSC address mismatch — reopen the Wallet page so it re-syncs");
    await refreshBscUsdt();
    // auto-swap deposits carry the EXACT buy amount — the sender's BSC
    // address identifies the order, so nothing is left over in the trade
    // balance afterwards
    // floor to cents — toFixed() can round UP past the real BSC balance
    // (10.9265 → "10.93") and the USDT transfer would revert on-chain
    const buyAmt = Math.floor(amt * 100) / 100;
    if (bscUsdtBal + 1e-9 < buyAmt)
      throw new Error("BSC wallet has " + fmtUsdt(bscUsdtBal) +
        " USDT but this buy needs " + fmtUsdt(buyAmt) +
        " — top up the wallet or use a smaller amount");
    step("② Creating deposit order…");
    const dep = await tradePost("trade/deposit", {
      alpha_address: acct, bsc_address: wallet.bsc,
      usdt: buyAmt.toFixed(2), for_swap: true });
    step("③ Waiting for gas — the platform is topping up BNB for your address (you never need BNB)…");
    await waitBnbGas(wallet.bsc);
    step(`④ Sending ${dep.pay_amount} USDT from your BSC wallet to the platform…`);
    const txh = await evmSendUsdt(dep.pay_to, dep.pay_amount, signer);
    step(`⑤ Deposit sent — confirming on BSC… <a href="https://bscscan.com/tx/${txh}" target="_blank" rel="noopener">view tx</a>`);
    await waitTransferPaid(dep.id);
    step("⑥ Deposit confirmed — buying ALPHA…");
    // the settler auto-buys for_swap deposits server-side — if it already
    // created the buy, reuse that order instead of double-buying
    let order = null;
    try {
      const depO = await tradeGet("trade/order/" + dep.id);
      if (depO && depO.buy_id)
        order = await tradeGet("trade/order/" + depO.buy_id);
    } catch (e) {}
    if (!order)
      order = await tradePost("trade/buy", {
        alpha_address: acct, usdt: buyAmt.toFixed(2) });
    res.innerHTML = `<div class="okbox">Swap done — order ${order.id} is ${order.status}.</div>` +
      `<div class="note-sm">USDT left your BSC wallet for the platform; ALPHA is sent to ` +
      `<span class="mono">${acct.slice(0, 14)}…</span> once the buy settles.</div>` +
      `<div class="note-sm" id="ordstat">Waiting for settlement…</div>`;
    watch(order.id);
    loadTick().catch(() => {});
    refreshBscUsdt();
  } catch (e) {
    res.innerHTML = `<div class="errbox">${e.message}</div>` +
      `<div class="note-sm">If a deposit order was created it stays open — you can also send ` +
      `the exact amount manually from Wallet → Deposit USDT.</div>`;
  }
}

function watch(id) {
  if (poll) clearInterval(poll);
  poll = setInterval(async () => {
    try {
      const order = await tradeGet("trade/order/" + id);
      const el = $("ordstat");
      if (!el) return;
      const canCancel = order.status === "open" && !order.txhash;
      el.innerHTML = `Status: ${order.status}` + explorer(order) +
        (order.error ? " · " + order.error : "") +
        (canCancel ? ` <button class="btn btn-ghost" id="ordcancel" ` +
          `type="button" style="padding:2px 10px;font-size:12px">` +
          `✕ Cancel order</button>` : "");
      const cb = $("ordcancel");
      if (cb) cb.onclick = async () => {
        cb.disabled = true;
        try {
          await tradePost("trade/cancel",
            { id: order.id, alpha_address: order.alpha_address });
          el.innerHTML = "Order cancelled — nothing was sent, no funds " +
            "were moved.";
          clearInterval(poll); poll = null;
          refreshAlphaBal(); refreshBscUsdt();
        } catch (e) {
          cb.disabled = false;
          el.innerHTML += ` <span class="note-sm">(${e.message})</span>`;
        }
      };
      if (["paid", "expired", "review", "cancelled"].includes(order.status)) {
        clearInterval(poll);
        poll = null;
        if (order.status === "paid") {
          // tell the user exactly where the proceeds went, then refresh
          // both wallet balances right away — no waiting for the timers
          el.innerHTML = (order.side === "sell"
            ? "✓ Filled — USDT payout is being sent to your BSC wallet. "
            : "✓ Filled — ALPHA is being sent to your wallet. ") +
            explorer(order);
          refreshAlphaBal();
          refreshBscUsdt();
        }
        loadTick().catch(() => {});
      }
    } catch (e) {}
  }, 3000);
}

/* ---------------- wiring ---------------- */
document.querySelectorAll("#otypbtns button").forEach(b => b.onclick = () => setOrderType(b.dataset.ot));
document.querySelectorAll("#sidebtns button").forEach(b => b.onclick = () => {
  side = b.dataset.side;
  document.querySelectorAll("#sidebtns button").forEach(x => x.classList.toggle("on", x.dataset.side === side));
  $("swaplbl").textContent = side === "buy" ? "You pay (USDT)" : "You sell (ALPHA)";
  const sh = $("sidehint");
  if (sh) sh.textContent = SIDE_HINT[side];
  const ll = $("limitlbl");
  if (ll && ordertype === "limit") ll.textContent = side === "buy"
    ? "Buy limit price (USD per ALPHA) — fills when price drops to or below this"
    : "Sell limit price (USD per ALPHA) — fills when price rises to or above this";
  $("swapamt").value = side === "buy" ? "10" : "100";
  paintBal();
  quoteNow();
});
document.querySelectorAll("#tfbtns button").forEach(b => b.onclick = () => {
  tf = b.dataset.tf;
  document.querySelectorAll("#tfbtns button").forEach(x => x.classList.toggle("on", x === b));
  loadTick().catch(() => {});   // instant switch — one call, chart redraws now
});
document.querySelectorAll("#typebtns button").forEach(b => b.onclick = () => {
  ctype = b.dataset.ct;
  document.querySelectorAll("#typebtns button").forEach(x => x.classList.toggle("on", x === b));
  if (window.__lastCandles) drawChart(window.__lastCandles);
});
$("previewbtn").onclick = preview;
$("confirmbtn").onclick = confirm;
$("cancelbtn").onclick = () => $("confirm").classList.add("hidden");
/* fullscreen — native API where available, CSS fallback for iOS Safari */
let fsFallback = false;
function fsNativeActive() {
  return !!(document.fullscreenElement || document.webkitFullscreenElement);
}
function fsExit() {
  if (fsNativeActive()) {
    const ex = document.exitFullscreen || document.webkitExitFullscreen;
    if (ex) ex.call(document);
  } else if (fsFallback) {
    fsFallback = false;
    $("chartcard").classList.remove("is-fs");
    document.body.classList.remove("fs-lock");
    $("fsbtn").textContent = "⛶";
    $("fsbtn").title = "Fullscreen";
  }
}
$("fsbtn").onclick = () => {
  if (fsNativeActive() || fsFallback) { fsExit(); return; }
  const el = $("chartcard");
  const req = el.requestFullscreen || el.webkitRequestFullscreen;
  if (req) {
    try {
      const p = req.call(el);
      if (p && p.catch) p.catch(() => enterFsFallback());
      else setTimeout(() => { if (!fsNativeActive()) enterFsFallback(); }, 400);
    } catch (e) {
      enterFsFallback();
    }
  } else {
    enterFsFallback();
  }
};
function enterFsFallback() {
  fsFallback = true;
  $("chartcard").classList.add("is-fs");
  document.body.classList.add("fs-lock");
  $("fsbtn").textContent = "✕";
  $("fsbtn").title = "Exit fullscreen";
  if (window.__lastCandles) drawChart(window.__lastCandles);
}
["fullscreenchange", "webkitfullscreenchange"].forEach(ev =>
  document.addEventListener(ev, () => {
    if (market) loadTick().catch(() => {});
  }));
window.addEventListener("resize", () => {
  if (window.__lastCandles) drawChart(window.__lastCandles);
});
if (window.ResizeObserver) {
  new ResizeObserver(() => {
    if (window.__lastCandles) drawChart(window.__lastCandles);
  }).observe($("chart"));
}

document.addEventListener("keydown", (e) => {
  if (e.key === "Escape" && fsFallback) fsExit();
});

/* chart pan (drag) + pinch/wheel zoom + ‹ › nav + double-click/double-tap reset */
(function () {
  const cv = $("chart");
  const pts = new Map();       // active pointers: id -> {x,y}
  let drag = null;             // single-pointer pan state
  let pinch = null;            // two-pointer zoom state
  let lastTap = 0;
  cv.style.cursor = "grab";
  cv.style.touchAction = "none";   // chart owns all gestures (pan + pinch), like TradingView

  function nCandles() { return window.__lastCandles ? window.__lastCandles.length : 0; }
  function curSpan() {
    const n = nCandles();
    return Math.max(8, Math.min(viewSpan || chartAutoSpan(n, cv.clientWidth || 720), n));
  }
  function candlesPx() {
    const n = nCandles();
    const w = cv.clientWidth || 720;
    return (w - 32) / curSpan();   // plot px per candle
  }
  function redraw() { if (window.__lastCandles) drawChart(window.__lastCandles); paintNav(); }
  function pDist(a, b) { return Math.hypot(a.x - b.x, a.y - b.y); }

  function zoomBy(factor) {
    // factor > 1 zooms in (fewer candles), < 1 zooms out
    const n = nCandles();
    if (!n) return;
    const s0 = curSpan();
    const s1 = Math.max(8, Math.min(Math.round(s0 / factor), n));
    const centre = n - viewOff - s0 / 2;      // candle index at window centre
    viewSpan = s1;
    viewOff = Math.max(0, Math.min(n - s1, Math.round(n - centre - s1 / 2)));
    redraw();
  }

  cv.addEventListener("pointerdown", (e) => {
    cv.setPointerCapture && cv.setPointerCapture(e.pointerId);
    pts.set(e.pointerId, { x: e.clientX, y: e.clientY });
    if (pts.size === 1) {
      drag = { lx: e.clientX, ly: e.clientY, moved: false };
      cv.style.cursor = "grabbing";
    } else if (pts.size === 2) {
      const [a, b] = [...pts.values()];
      pinch = { d: pDist(a, b), span: curSpan(), off: viewOff };
      drag = null;
      cv.style.cursor = "default";
    } else {
      pinch = null;
      drag = null;
    }
  });

  cv.addEventListener("pointermove", (e) => {
    if (!pts.has(e.pointerId)) return;
    pts.set(e.pointerId, { x: e.clientX, y: e.clientY });
    const n = nCandles();
    if (pinch && pts.size >= 2) {
      const [a, b] = [...pts.values()];
      const d = pDist(a, b);
      if (pinch.d > 0 && d > 0 && n) {
        const s1 = Math.max(8, Math.min(Math.round(pinch.span * pinch.d / d), n));
        const centre = n - pinch.off - pinch.span / 2;
        viewSpan = s1;
        viewOff = Math.max(0, Math.min(n - s1, Math.round(n - centre - s1 / 2)));
        redraw();
      }
      return;
    }
    if (drag && pts.size === 1) {
      const dx = e.clientX - drag.lx;
      const dy = e.clientY - drag.ly;
      drag.lx = e.clientX; drag.ly = e.clientY;
      if (Math.abs(dx) > 3 || Math.abs(dy) > 3) drag.moved = true;
      if (drag.moved && n) {
        const step = Math.max(1, Math.round(-dx / candlesPx()));
        viewOff = Math.max(0, Math.min(n - 8, viewOff + step));
        redraw();
      }
    }
  });

  function endPointer(e) {
    pts.delete(e.pointerId);
    if (pts.size < 2) pinch = null;
    if (pts.size === 0) {
      if (drag && !drag.moved) {
        // double-tap resets to live view
        const now = Date.now();
        if (now - lastTap < 350) { viewOff = 0; viewSpan = 0; redraw(); lastTap = 0; }
        else lastTap = now;
      }
      drag = null;
      cv.style.cursor = "grab";
    } else if (pts.size === 1) {
      // remaining finger continues as a pan drag
      const [p] = [...pts.values()];
      drag = { lx: p.x, ly: p.y, moved: false };
    }
  }
  cv.addEventListener("pointerup", endPointer);
  cv.addEventListener("pointercancel", endPointer);

  cv.addEventListener("wheel", (e) => {
    e.preventDefault();
    zoomBy(e.deltaY > 0 ? 1 / 1.25 : 1.25);
  }, { passive: false });

  cv.addEventListener("dblclick", () => { viewOff = 0; viewSpan = 0; redraw(); });

  const zi = $("zoomin"), zo = $("zoomout");
  if (zi) zi.onclick = () => zoomBy(1.6);
  if (zo) zo.onclick = () => zoomBy(1 / 1.6);
})();

/* history nav — circular ‹ › buttons + LIVE reset under the chart */
function navInfo() {
  const n = window.__lastCandles ? window.__lastCandles.length : 0;
  const w = $("chart") ? $("chart").clientWidth || 720 : 720;
  const span = Math.max(8, Math.min(viewSpan || chartAutoSpan(n, w), n));
  const off = Math.max(0, Math.min(viewOff, n - span));
  return { n, span, off, maxOff: Math.max(0, n - span) };
}
function paintNav() {
  const { off, maxOff } = navInfo();
  const lo = $("navolder"), nw = $("navnewer"), lv = $("navlive"), hint = $("navhint");
  if (lo) lo.disabled = !(off < maxOff);
  if (nw) nw.disabled = !(off > 0);
  if (lv) lv.disabled = !(off > 0);
  if (hint) hint.textContent = off > 0
    ? "Browsing history — drag or tap › for live" : "";
}
$("navolder") && ($("navolder").onclick = () => {
  const { span, maxOff } = navInfo();
  viewOff = Math.min(maxOff, viewOff + Math.max(5, span));
  if (window.__lastCandles) drawChart(window.__lastCandles);
  paintNav();
});
$("navnewer") && ($("navnewer").onclick = () => {
  const { span } = navInfo();
  viewOff = Math.max(0, viewOff - Math.max(5, span));
  if (window.__lastCandles) drawChart(window.__lastCandles);
  paintNav();
});
$("navlive") && ($("navlive").onclick = () => {
  viewOff = 0; viewSpan = 0;
  if (window.__lastCandles) drawChart(window.__lastCandles);
  paintNav();
});
$("alpha").addEventListener("change", () => { refreshAlphaBal(); quoteNow(); });

/* percent chips — fill the amount with a share of what's spendable:
   buy  → the larger single funding source (trade balance or BSC wallet,
          since a buy can't split across both)
   sell → the ALPHA balance in the connected wallet */
// selling the literal entire balance can never work — the ALPHA deposit
// tx itself needs a small network fee on top, so MAX leaves a buffer
const SELL_FEE_BUFFER = 0.01;
function spendBase() {
  return side === "buy"
    ? Math.max(0, curUsdtBal(), walletUsableUsdt())
    : Math.max(0, lastAlphaBal - SELL_FEE_BUFFER);
}
document.querySelectorAll("#swapchips .qchip").forEach(b => b.onclick = () => {
  const inp = $("swapamt");
  if (!inp) return;
  const v = spendBase() * (Number(b.dataset.pct) || 100) / 100;
  inp.value = side === "buy"
    ? (Math.floor(v * 100) / 100).toFixed(2)
    : (Math.floor(v * 1e8) / 1e8).toFixed(8).replace(/0+$/, "").replace(/\.$/, "");
  inp.dispatchEvent(new Event("input"));
});

let quoteTimer = null;
function quoteNow() {
  clearTimeout(quoteTimer);
  quoteTimer = setTimeout(async () => {
    try {
      const q = await tradeGet("trade/quote?side=" + side + "&amount=" + encodeURIComponent($("swapamt").value || "0"));
      const isLim = ordertype === "limit";
      const lp = ($("limitpx").value || "").trim();
      $("swapquote").textContent = side === "buy"
        ? (isLim && lp
          ? ("Limit buy — est. up to " + q.alpha + " ALPHA at ≤ $" + lp)
          : ("You receive " + q.alpha + " ALPHA" + (q.fee_alpha ? " (incl. " + q.fee_alpha + " ALPHA fee)" : "")))
        : (isLim && lp
          ? ("Limit sell — est. " + q.usdt + "+ USDT at ≥ $" + lp)
          : ("You receive " + q.usdt + " USDT" + (q.fee_alpha ? " (" + q.fee_alpha + " ALPHA fee)" : "")));
      const warn = $("swapwarn");
      if (warn) {
        const amt = Number($("swapamt").value) || 0;
        const acct = acct0();
        const tradeBal = curUsdtBal();
        const walletCovers = wallet && wallet.bsc &&
          bscUsdtBal + 1e-9 >= amt && amt >= gasSponsorMin;
        if (side === "buy" && amt > tradeBal + 1e-9 && !walletCovers) {
          warn.innerHTML = `⚠ Not enough USDT — BSC wallet ` +
            `${fmtUsdt(bscUsdtBal)}` +
            (tradeBal > 0 ? ` · platform balance ${fmtUsdt(tradeBal)}` : "") +
            `. <a href="wallet.html" style="color:var(--accent,#5ee6ff)">Deposit USDT in Wallet →</a>`;
        } else if (side === "buy" && amt > tradeBal + 1e-9) {
          warn.textContent = `ℹ This buy will auto-deposit ` +
            `${fmtUsdt(amt)} USDT from your BSC wallet (platform covers gas).`;
        } else if (side === "sell" && acct && amt > lastAlphaBal + 1e-9) {
          warn.textContent = `⚠ Not enough ALPHA in your wallet — you have ` +
            `${fmtAlpha(lastAlphaBal)} ALPHA. Sell only what your wallet holds.`;
        } else if (side === "sell" && acct && amt > 0 &&
                   amt > lastAlphaBal - SELL_FEE_BUFFER - 1e-9) {
          warn.textContent = `⚠ Selling your entire balance can't work — the ` +
            `ALPHA send needs a small network fee on top. Tap MAX or leave ` +
            `~${SELL_FEE_BUFFER} ALPHA in the wallet.`;
        } else warn.textContent = "";
      }
      setMsg("");
    } catch (e) {
      $("swapquote").textContent = e.message;
    }
  }, 250);
}
$("swapamt").addEventListener("input", quoteNow);
$("limitpx") && $("limitpx").addEventListener("input", quoteNow);

(async function boot() {
  // wallet gate first — buttons stay disabled until detected
  $("previewbtn").disabled = true;
  detectWallet();
  // re-check occasionally in case the wallet is created in another tab
  setInterval(() => { if (!wallet && !walletBusy) detectWallet(); }, 15000);
  try { fees = await tradeGet("trade/fees"); } catch (e) { fees = null; }
  renderFees();
  try { await loadTick(); } catch (e) { setMsg("Market data unavailable: " + e.message, true); }
  setInterval(() => loadTick().catch(() => {}), TICK_MS);
  setInterval(async () => {
    try { fees = await tradeGet("trade/fees"); renderFees(); } catch (e) {}
  }, 30000);
  setInterval(refreshAlphaBal, 12000);
  refreshBscUsdt();
  setInterval(refreshBscUsdt, 12000);
})();
