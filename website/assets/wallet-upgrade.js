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

function sighashV1(ins, outs, idx) {
  const prev = cat(ins.map((x) => cat([x.txid.slice().reverse(), u32(x.vout)])));
  const amts = cat(ins.map((x) => u64(x.amount)));
  const spks = cat(ins.map((x) => cat([Uint8Array.from(varint(x.spk.length)), x.spk])));
  const seqs = cat(ins.map(() => u32(0xfffffffd)));
  const outb = cat(outs.map((o) => cat([u64(o.value), Uint8Array.from(varint(o.spk.length)), o.spk])));
  const m = cat([
    Uint8Array.from([0x01, 2, 0, 0, 0]),
    u32(0),
    sha256(prev), sha256(amts), sha256(spks), sha256(seqs), sha256(outb),
    Uint8Array.from([0]),
    u32(idx),
  ]);
  return tagged("TapSighash", cat([Uint8Array.from([0]), m]));
}

async function hybridSend(to, sats, fee) {
  const w = window.HD.hybrid;
  const u = await (await fetch("/api/utxos/" + w.addr)).json();
  const tip = u.height || 0;
  const hex = b2hex(w.spk);
  const mine = (u.utxos || []).filter((x) => (x.scriptPubKey || "").toLowerCase() === hex && !(x.coinbase && (tip - x.height) < 100));
  mine.sort((a, b) => b.amount - a.amount);
  const picked = [];
  let sum = 0;
  for (const x of mine) {
    picked.push(x);
    sum += Math.round(x.amount * 1e8);
    if (sum >= sats + fee) break;
  }
  if (sum < sats + fee) throw new Error("not enough mature coins on the quantum address");
  let change = sum - sats - fee;
  if (change > 0 && change < 546) change = 0;
  const dest = anyAddrToSpk(to);
  const outs = [{ value: sats, spk: dest }];
  if (change > 0) outs.push({ value: change, spk: w.spk });
  const ins = picked.map((x) => ({
    txid: hexToB(x.txid), vout: x.vout, amount: Math.round(x.amount * 1e8), spk: w.spk,
  }));
  const wit = ins.map((_, i) => {
    const sigh = sighashV1(ins, outs, i);
    return [cat([compactSign(sigh, w.priv), ml_dsa65.sign(w.pqSk, sigh)]), cat([w.pub, w.pqPk])];
  });
  const b = [2, 0, 0, 0, 0, 1, ...varint(ins.length)];
  for (const x of ins) b.push(...x.txid.slice().reverse(), ...u32(x.vout), 0, ...u32(0xfffffffd));
  b.push(...varint(outs.length));
  for (const o of outs) b.push(...u64(o.value), ...varint(o.spk.length), ...o.spk);
  for (const item of wit) b.push(2, ...push(item[0]), ...push(item[1]));
  b.push(0, 0, 0, 0);
  return b2hex(new Uint8Array(b));
}

window.alphaShowUpgrade = async function () {
  const HD = window.HD;
  if (!HD) return;
  try {
    HD.hybrid = await deriveHybrid();
  } catch (e) {
    console.warn("hybrid wallet", e);
    return;
  }
  const box = document.getElementById("myaddr");
  if (box && HD.hybrid) {
    box.innerHTML =
      "<div style='font-size:11px;color:var(--dim);letter-spacing:.5px'>QUANTUM ADDRESS · HYBRID ML-DSA + BIP86</div>" +
      "<b style='color:var(--gold);font-size:15px;word-break:break-all'>" + HD.hybrid.addr + "</b>" +
      "<div style='font-size:11px;color:var(--dim);margin-top:8px'>Previous address, still spendable</div>" +
      "<div style='word-break:break-all'>" + (HD.addrs[0] || window.ADDR2) + "</div>";
    drawQR(HD.hybrid.addr);
    window.ADDR2 = HD.hybrid.addr;
  }
  window.refresh();
};

window.alphaMoveOld = async function () {
  const st = document.getElementById("sendstatus");
  try {
    const HD = window.HD;
    if (!HD || !HD.hybrid) throw new Error("open the 12-word wallet first");
    const b = await (await fetch("/api/balances?addrs=" + encodeURIComponent(HD.addrs.join(",")))).json();
    let bal = 0;
    for (const ad of HD.addrs) bal += (b[ad] && b[ad].balance) || 0;
    const fee = 0.00001;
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
window.send = async function (o) {
  o = o || {};
  const HD = window.HD;
  if (!HD || !HD.hybrid) return _send(o);
  const st = o.st || document.getElementById("sendstatus");
  const to = o.to !== undefined ? o.to : document.getElementById("toaddr").value.trim();
  const amt = o.amt !== undefined ? o.amt : parseFloat(document.getElementById("amount").value);
  try {
    const sats = Math.round(amt * 1e8);
    const old = await (await fetch("/api/balances?addrs=" + encodeURIComponent(HD.addrs.join(",")))).json();
    let oldBal = 0;
    for (const ad of HD.addrs) oldBal += (old[ad] && old[ad].balance) || 0;
    if (oldBal * 1e8 >= sats + 1000) return hdSend(o);
    st.textContent = "signing with the quantum key…";
    const raw = await hybridSend(to, sats, 8000);
    const r = await (await fetch("/api/broadcast", {
      method: "POST",
      headers: { "content-type": "application/x-www-form-urlencoded" },
      body: "hex=" + raw,
    })).json();
    if (r.error) throw new Error(typeof r.error === "string" ? r.error : "broadcast failed");
    st.textContent = "sent";
    setTimeout(refresh, 4000);
  } catch (e) {
    st.textContent = e.message;
  }
};

const _refresh = window.refresh;
window.refresh = async function () {
  await _refresh();
  const HD = window.HD;
  if (!HD || !HD.hybrid) return;
  try {
    const b = await (await fetch("/api/balances?addrs=" + encodeURIComponent(HD.hybrid.addr))).json();
    const extra = (b[HD.hybrid.addr] && b[HD.hybrid.addr].balance) || 0;
    const el = document.getElementById("bal");
    const cur = parseFloat(el.textContent) || 0;
    el.textContent = (cur + extra).toFixed(4);
  } catch (e) {}
};

const _copy = window.copyAddr;
if (window.HD) window.alphaShowUpgrade();

window.copyAddr = function () {
  if (window.HD && window.HD.hybrid) {
    navigator.clipboard.writeText(window.HD.hybrid.addr);
    return;
  }
  if (_copy) _copy();
};
