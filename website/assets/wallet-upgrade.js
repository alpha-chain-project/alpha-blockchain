import { ml_dsa65 } from "./vendor/post-quantum/ml-dsa.js";

const sha256 = (...a) => window.sha256(...a);
const sha256d = (...a) => window.sha256d(...a);
const privToPub = (...a) => window.privToPub(...a);
const b2n = (...a) => window.b2n(...a);
const n2b = (...a) => window.n2b(...a);
const b2hex = (...a) => window.b2hex(...a);
const hexToB = (...a) => window.hexToB(...a);
const bip32Master = (...a) => window.bip32Master(...a);
const ckd = (...a) => window.ckd(...a);
const drawQR = (...a) => window.drawQR(...a);
const hdSend = (...a) => window.hdSend(...a);
const anyAddrToSpk = (...a) => window.anyAddrToSpk(...a);
const varint = (...a) => window.varint(...a);
const push = (...a) => window.push(...a);
const b32pm = (...a) => window.b32pm(...a);
const B32 = window.B32;
const refresh = (...a) => window.refresh(...a);

const te = new TextEncoder();
const N = 0xFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFEBAAEDCE6AF48A03BBFD25E8CD0364141n;
const modN = (a) => ((a % N) + N) % N;

function cat(parts) {
  const n = parts.reduce((s, p) => s + p.length, 0);
  const o = new Uint8Array(n);
  let i = 0;
  for (const p of parts) { o.set(p, i); i += p.length; }
  return o;
}
function u32(n) { return Uint8Array.from([n & 255, (n >>> 8) & 255, (n >>> 16) & 255, (n >>> 24) & 255]); }
function u64(n) {
  const o = new Uint8Array(8);
  let v = BigInt(n);
  for (let i = 0; i < 8; i++) { o[i] = Number(v & 255n); v >>= 8n; }
  return o;
}
function tagged(tag, msg) {
  const th = sha256(te.encode(tag));
  return sha256(cat([th, th, msg]));
}
function b32m(ver, prog) {
  let a = 0, b = 0;
  const data = [ver];
  for (const v of prog) {
    a = (a << 8) | v; b += 8;
    while (b >= 5) { b -= 5; data.push((a >> b) & 31); }
  }
  if (b) data.push((a << (5 - b)) & 31);
  const hrp = "alpha";
  const hrpd = [...hrp].map((c) => c.charCodeAt(0) >> 5).concat(0, [...hrp].map((c) => c.charCodeAt(0) & 31));
  const polymod = b32pm(hrpd.concat(data, [0, 0, 0, 0, 0, 0])) ^ 0x2bc830a3;
  const chk = [0, 1, 2, 3, 4, 5].map((i) => (polymod >> (5 * (5 - i))) & 31);
  return "alpha1" + data.concat(chk).map((x) => B32[x]).join("");
}
function pow(base, exp) {
  let r = 1n, b = modN(base), e = exp;
  while (e > 0n) { if (e & 1n) r = modN(r * b); b = modN(b * b); e >>= 1n; }
  return r;
}
function compactSign(msg32, priv) {
  let k, r, s;
  do {
    const rb = crypto.getRandomValues(new Uint8Array(32));
    k = (b2n(rb) % (N - 1n)) + 1n;
    r = b2n(privToPub(k, false).slice(1, 33)) % N;
  } while (r === 0n);
  s = modN(modN(b2n(msg32) + r * priv) * pow(k, N - 2n));
  if (s > N / 2n) s = N - s;
  return cat([n2b(r, 32), n2b(s, 32)]);
}

async function deriveHybrid() {
  const HD = window.HD;
  if (!HD || !HD.seed) return null;
  const seed = hexToB(HD.seed);
  let k = await bip32Master(seed);
  for (const i of [0x80000056, 0x80000000, 0x80000000, 0, 0]) k = await ckd(k, i);
  const secpPub = privToPub(k.priv, true);
  const pqSeed = sha256(cat([te.encode("ALPHA-MLDSA-65-v1"), seed]));
  const pq = ml_dsa65.keygen(pqSeed);
  const commit = sha256d(cat([te.encode("ALPHAPQ1"), Uint8Array.from([0x20]), secpPub, pq.publicKey]));
  return {
    priv: k.priv, pub: secpPub, pqPk: pq.publicKey, pqSk: pq.secretKey,
    addr: b32m(2, commit), spk: Uint8Array.from([0x52, 0x20, ...commit]),
  };
}

function sighashV1(ins, outs, idx, locktime) {
  const prev = cat(ins.map((x) => cat([x.txid.slice().reverse(), u32(x.vout)])));
  const amts = cat(ins.map((x) => u64(x.amount)));
  const spks = cat(ins.map((x) => cat([Uint8Array.from(varint(x.spk.length)), x.spk])));
  const seqs = cat(ins.map((x) => u32(x.seq || 0xfffffffd)));
  const outb = cat(outs.map((o) => cat([u64(o.value), Uint8Array.from(varint(o.spk.length)), o.spk])));
  const m = cat([
    Uint8Array.from([0x01, 2, 0, 0, 0]),
    u32(locktime || 0),
    sha256(prev), sha256(amts), sha256(spks), sha256(seqs), sha256(outb),
    Uint8Array.from([0]),
    u32(idx),
  ]);
  return tagged("TapSighash", cat([Uint8Array.from([0]), m]));
}

/* Mempool standardness is MAX_TX_WEIGHT (400000). Hybrid ML-DSA inputs
   are large, so a send that needs more coins than one transaction can
   carry is split into independent transactions. Those chunks confirm
   together in the next blocks. */
const HYBRID_MAX_WEIGHT = 400000;
const HYBRID_FEE = 8000;
const HYBRID_DUST = 546;
const HYBRID_SIG_LEN = 64 + 3309;
const HYBRID_KEYS_LEN = 33 + 1952;

function compactSizeLen(n) {
  if (n < 0xfd) return 1;
  if (n <= 0xffff) return 3;
  if (n <= 0xffffffff) return 5;
  return 9;
}
function pushLen(n) {
  if (n < 76) return 1 + n;
  if (n < 256) return 2 + n;
  return 3 + n;
}
function hybridTxWeight(nin, outSpks) {
  let base = 4 + compactSizeLen(nin) + nin * 41 + compactSizeLen(outSpks.length) + 4;
  for (const spk of outSpks) base += 8 + compactSizeLen(spk.length) + spk.length;
  let wit = 2;
  for (let i = 0; i < nin; i++) wit += 1 + pushLen(HYBRID_SIG_LEN) + pushLen(HYBRID_KEYS_LEN);
  return base * 3 + (base + wit);
}
function maxHybridInputs(destSpk, selfSpk) {
  let n = 1;
  while (hybridTxWeight(n + 1, [destSpk, selfSpk]) <= HYBRID_MAX_WEIGHT) n++;
  return n;
}
async function walletApi(url) {
  let last = "";
  for (let a = 0; a < 6; a++) {
    const resp = await fetch(url);
    let j = {};
    try { j = await resp.json(); } catch (e) {}
    const limited = resp.status === 429 || (j && j.error && String(j.error).includes("rate limited"));
    if (limited) {
      last = (j && j.error) || "rate limited";
      await new Promise((s) => setTimeout(s, 800 * (a + 1)));
      continue;
    }
    if (!resp.ok || (j && j.error && !j.utxos && !j.txids && j.balance === undefined))
      throw new Error((j && j.error) || ("API " + resp.status));
    return j;
  }
  throw new Error(last || "rate limited");
}
async function mempoolSpentOutpoints() {
  const spent = new Set();
  try {
    const mp = await walletApi("/api/mempool");
    if (Array.isArray(mp.spent)) {
      for (const id of mp.spent) if (id) spent.add(id);
      return spent;
    }
    const ids = mp.txids || [];
    for (let i = 0; i < ids.length; i += 8) {
      const batch = ids.slice(i, i + 8);
      const rows = await Promise.all(batch.map((tid) => walletApi("/api/tx/" + tid).catch(() => null)));
      for (const t of rows) {
        for (const vin of (t && t.vin) || []) if (vin.txid) spent.add(vin.txid + ":" + vin.vout);
      }
    }
  } catch (e) {}
  return spent;
}
async function broadcastHybrid(raw) {
  let r = null;
  const started = Date.now();
  for (let a = 0; a < 40; a++) {
    const resp = await fetch("/api/broadcast", {
      method: "POST",
      headers: { "content-type": "application/x-www-form-urlencoded" },
      body: "hex=" + raw,
    });
    r = await resp.json();
    const limited = resp.status === 429 || (r && r.error && String(r.error).includes("rate limited"));
    if (limited && Date.now() - started < 120000) {
      await new Promise((s) => setTimeout(s, Math.min(8000, 1200 * (a + 1))));
      continue;
    }
    break;
  }
  return r;
}
function signHybridTx(w, picked, outs, locktime) {
  const ins = picked.map((x) => ({
    txid: hexToB(x.txid), vout: x.vout, amount: Math.round(x.amount * 1e8),
    spk: x.lockSpk || w.spk, seq: x.lockSpk ? 0xfffffffe : 0xfffffffd,
  }));
  const wit = ins.map((_, i) => {
    const sigh = sighashV1(ins, outs, i, locktime || 0);
    return [cat([compactSign(sigh, w.priv), ml_dsa65.sign(w.pqSk, sigh)]), cat([w.pub, w.pqPk])];
  });
  const b = [2, 0, 0, 0, 0, 1, ...varint(ins.length)];
  for (const x of ins) b.push(...x.txid.slice().reverse(), ...u32(x.vout), 0, ...u32(x.seq));
  b.push(...varint(outs.length));
  for (const o of outs) b.push(...u64(o.value), ...varint(o.spk.length), ...o.spk);
  for (const item of wit) b.push(2, ...push(item[0]), ...push(item[1]));
  b.push(...u32(locktime || 0));
  const raw = new Uint8Array(b);
  const weight = hybridTxWeight(ins.length, outs.map((o) => o.spk));
  if (weight > HYBRID_MAX_WEIGHT) throw new Error("ancestor package too large");
  return b2hex(raw);
}
function planHybridSends(mine, destSpk, selfSpk, sats, fee) {
  const maxIn = maxHybridInputs(destSpk, selfSpk);
  const pool = mine.slice();
  const plan = [];
  let remaining = sats;
  while (remaining > 0) {
    const picked = [];
    let sum = 0;
    while (pool.length && picked.length < maxIn && sum < remaining + fee) {
      const x = pool.shift();
      picked.push(x);
      sum += Math.round(x.amount * 1e8);
    }
    if (!picked.length || sum <= fee) throw new Error("not enough mature coins on the quantum address");
    let pay = remaining;
    if (sum < remaining + fee) {
      pay = sum - fee;
      const left = remaining - pay;
      if (left > 0 && left < HYBRID_DUST) pay = remaining - HYBRID_DUST;
      if (pay < HYBRID_DUST) throw new Error("not enough mature coins on the quantum address");
    }
    let change = sum - pay - fee;
    if (change > 0 && change < HYBRID_DUST) change = 0;
    const outs = [{ value: pay, spk: destSpk }];
    if (change > 0) outs.push({ value: change, spk: selfSpk });
    if (hybridTxWeight(picked.length, outs.map((o) => o.spk)) > HYBRID_MAX_WEIGHT)
      throw new Error("ancestor package too large");
    plan.push({ picked, outs, pay });
    remaining -= pay;
  }
  return plan;
}
async function hybridSendRaws(to, sats, fee, onRaw) {
  const w = window.HD.hybrid;
  const u = await walletApi("/api/utxos/" + w.addr);
  const tip = u.height || 0;
  const hex = b2hex(w.spk);
  const spent = await mempoolSpentOutpoints();
  const commit = b2hex(w.spk.slice(2));
  const mine = (u.utxos || []).filter((x) => {
    const spk = (x.scriptPubKey || "").toLowerCase();
    if (spk === hex) return !(x.coinbase && (tip - x.height) < 100) && !spent.has(x.txid + ":" + x.vout);
    const lock = window.parseMinerLock ? window.parseMinerLock(spk) : null;
    return !!(lock && lock.quantum && b2hex(lock.owner) === commit && tip >= lock.unlock && !(x.coinbase && (tip - x.height) < 100) && !spent.has(x.txid + ":" + x.vout));
  }).map((x) => {
    const lock = window.parseMinerLock ? window.parseMinerLock(x.scriptPubKey || "") : null;
    return lock ? { ...x, lockSpk: hexToB(x.scriptPubKey), lock } : x;
  });
  mine.sort((a, b) => b.amount - a.amount);
  const dest = anyAddrToSpk(to);
  const plan = planHybridSends(mine, dest, w.spk, sats, fee);
  const locktime = mine.reduce((m, x) => x.lock ? Math.max(m, x.lock.unlock) : m, 0);
  if (mine.some((x) => x.lock && x.lock.custody)) {
    const info = await (await fetch("/api/locked?addrs=" + encodeURIComponent(w.addr))).json();
    const blocks = Number(info && info.lock_blocks) || 131400;
    const unlock = tip + 1 + blocks + 12;
    for (const step of plan) {
      for (const o of step.outs) {
        if (o.spk && o.spk[0] === 0x6a) continue;
        const owner = window.payoutOwner ? window.payoutOwner(o.spk) : null;
        if (!owner) throw new Error("locked mining coins can pay only a quantum address or a normal address");
        const same = owner.length === 32 && b2hex(owner) === commit;
        o.spk = window.lockScriptFor(unlock, owner, same);
      }
    }
  }
  const raws = [];
  for (let i = 0; i < plan.length; i++) {
    if (onRaw) await onRaw(null, i, plan.length, "signing");
    const raw = signHybridTx(w, plan[i].picked, plan[i].outs, locktime);
    raws.push(raw);
    if (onRaw) await onRaw(raw, i, plan.length, "broadcast");
  }
  return raws;
}
function hybridSendError(e) {
  const m = String((e && e.message) || e || "");
  if (m.includes("ancestor package too large") || m.includes("tx too large"))
    return "This send needs too many quantum coins in one transaction. Refresh the wallet and send again.";
  if (m.includes("rate limited"))
    return "The node asked the wallet to slow down. Wait a few seconds and send again.";
  if (m.includes("replacement fee must exceed"))
    return "Previous send is still unconfirmed. Wait for that transaction to confirm, then try again.";
  if (m.includes("already in mempool"))
    return "This transaction was already broadcast. Wait for confirmation.";
  return m;
}

let _upgradeBusy = false;
window.alphaShowUpgrade = async function () {
  const HD = window.HD;
  if (!HD) return;
  if (_upgradeBusy) return;
  _upgradeBusy = true;
  try {
    HD.hybrid = await deriveHybrid();
    const box = document.getElementById("myaddr");
    if (box && HD.hybrid) {
      window.ADDR2 = HD.hybrid.addr;
      window.alphaRenderAddrs();
      drawQR(HD.hybrid.addr);
    }
    if (document.getElementById("setup")) await window.refresh();
  } catch (e) {
    console.warn("hybrid wallet", e);
    if (document.getElementById("setup")) await window.refresh();
  } finally {
    _upgradeBusy = false;
  }
};

window.alphaMoveOld = async function () {
  const st = document.getElementById("sendstatus");
  try {
    const HD = window.HD;
    if (!HD || !HD.hybrid) throw new Error("open the 12-word wallet first");
    const b = await (await fetch("/api/balances?addrs=" + encodeURIComponent(HD.addrs.join(",")))).json();
    let bal = 0;
    for (const ad of HD.addrs) bal += (b[ad] && b[ad].balance) || 0;
    const fee = bal > 0.01 ? 0.001 : 0.00001;
    const amt = Math.max(0, bal - fee);
    if (amt <= 0) throw new Error("no coins on the previous address");
    document.getElementById("toaddr").value = HD.hybrid.addr;
    document.getElementById("amount").value = String(amt);
    await hdSend({ to: HD.hybrid.addr, amt, st });
  } catch (e) {
    if (st) st.textContent = e.message;
  }
};

const _send = window.send;
let _hybridSendBusy = false;
window.send = async function (o) {
  o = o || {};
  const HD = window.HD;
  if (!HD || !HD.hybrid) return _send(o);
  const st = o.st || document.getElementById("sendstatus") || { textContent: "", innerHTML: "" };
  const to = o.to !== undefined ? o.to : document.getElementById("toaddr").value.trim();
  const amt = o.amt !== undefined ? o.amt : parseFloat(document.getElementById("amount").value);
  if (_hybridSendBusy) {
    if (st) st.textContent = "send already in progress…";
    return;
  }
  _hybridSendBusy = true;
  const btn = document.getElementById("sendbtn");
  if (btn) {
    btn.disabled = true;
    btn.textContent = "Sending…";
  }
  if (st) st.textContent = "Preparing send…";
  await new Promise((resolve) => requestAnimationFrame(() => setTimeout(resolve, 0)));
  try {
    const sats = Math.round(amt * 1e8);
    if (!amt || amt <= 0) throw new Error("enter amount");
    // explicit per-send review (trade desk auto-sell passes confirm:true);
    // _confirmed also stops the inner hdSend/send paths double-asking
    if (o.confirm === true && !o._confirmed) {
      const ok = confirm("Confirm send\n\nTo:      " + to + "\nAmount:  " + amt + " ALPHA\n\nBroadcast this transaction?");
      if (!ok) { if (st) st.textContent = "Cancelled."; return null; }
      o._confirmed = true;
    }
    if (st) st.textContent = "Checking balances…";
    const old = await walletApi("/api/balances?addrs=" + encodeURIComponent(HD.addrs.join(",")));
    let oldBal = 0;
    for (const ad of HD.addrs) oldBal += (old[ad] && old[ad].balance) || 0;
    if (oldBal * 1e8 >= sats + 1000) return hdSend(o);
    if (st) st.textContent = "Reading quantum coins…";
    const txids = [];
    await hybridSendRaws(to, sats, HYBRID_FEE, async (raw, i, n, phase) => {
      if (!raw) {
        if (st) st.textContent = n > 1 ? ("Signing " + (i + 1) + " of " + n + "…") : "Signing with the quantum key…";
        await new Promise((resolve) => setTimeout(resolve, 0));
        return;
      }
      if (st) st.textContent = n > 1 ? ("Broadcasting " + (i + 1) + " of " + n + "…") : "Broadcasting…";
      const r = await broadcastHybrid(raw);
      if (!r || r.error) throw new Error(r && typeof r.error === "string" ? r.error : "broadcast failed");
      const txid = (r.result || r).toString();
      txids.push(txid);
      if (window.rememberBroadcast) window.rememberBroadcast(txid, amt / n);
    });
    st.innerHTML = '<span style="color:var(--green)">'
      + (txids.length > 1 ? ("Sent in " + txids.length + " transactions. ") : "Sent. ")
      + "Waiting for the next block.</span>";
    if (!o.headless) {
      if (window.watchPending) window.watchPending();
      refresh({ quiet: true });
    }
    return txids;
  } catch (e) {
    if (o.headless) throw e;
    st.textContent = hybridSendError(e);
  } finally {
    _hybridSendBusy = false;
    if (btn) {
      btn.disabled = false;
      btn.textContent = "Send";
    }
  }
};

window.alphaRenderAddrs = function (bmap) {
  const HD = window.HD;
  const box = document.getElementById("myaddr");
  if (!box || !HD || !HD.hybrid) return;
  const prev = (HD.addrs && HD.addrs[0]) || "";
  const quantum = HD.hybrid.addr;
  const row = (addr) => {
    if (!bmap || !addr) return null;
    return bmap[addr] || bmap[addr.toLowerCase()] || null;
  };
  const q = row(quantum);
  const p = row(prev);
  const qBal = q ? Number(q.balance) || 0 : null;
  const pBal = p ? Number(p.balance) || 0 : null;
  const showPrev = !!prev && prev !== quantum && (pBal !== null && pBal > 0);
  box.innerHTML =
    "<div style='font-size:11px;color:var(--dim);letter-spacing:.5px'>QUANTUM ADDRESS · HYBRID ML-DSA + BIP86</div>" +
    "<b style='color:var(--gold);font-size:15px;word-break:break-all'>" + quantum + "</b>" +
    "<div style='margin-top:6px;color:var(--green,#34e0a1)'>" +
    (qBal === null ? "Balance loading…" : qBal.toFixed(4) + " ALPHA") +
    "</div>" +
    (showPrev
      ? ("<div style='font-size:11px;color:var(--dim);margin-top:12px'>Previous address, still spendable</div>" +
         "<div style='word-break:break-all'>" + prev + "</div>" +
         "<div style='margin-top:6px;color:var(--green,#34e0a1)'>" +
         (pBal === null ? "Balance loading…" : pBal.toFixed(4) + " ALPHA") +
         "</div>")
      : "");
  const move = document.getElementById("moveoldbtn");
  const note = document.getElementById("addrnote");
  if (move) move.style.display = showPrev ? "" : "none";
  if (note) note.style.display = showPrev ? "" : "none";
  const prevfold = document.getElementById("prevfold");
  if (prevfold) prevfold.style.display = showPrev ? "" : "none";
};

if (window.HD && !window.HD.hybrid) window.alphaShowUpgrade();
