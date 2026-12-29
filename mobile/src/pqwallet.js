// BIP86 + hybrid ML-DSA-65 address derived from the same 12 words.
import { ml_dsa65 } from "@noble/post-quantum/ml-dsa.js";
import { sha256, sha256d, privToPub, b2n, n2b } from "./alphacrypto";
import { hmac512, mnemonicToSeedAsync, readMnemonic, walletFromSeed } from "./hd";

const enc = (s) => new TextEncoder().encode(s);
const B32 = "qpzry9x8gf2tvdw0s3jn54khce6mua7l";
const N = 0xFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFEBAAEDCE6AF48A03BBFD25E8CD0364141n;
const modN = (a) => ((a % N) + N) % N;

function concat(...parts) {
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
function varint(n) {
  if (n < 0xfd) return Uint8Array.from([n]);
  return Uint8Array.from([0xfd, n & 255, n >> 8]);
}
function push(d) {
  if (d.length < 76) return concat(Uint8Array.from([d.length]), d);
  if (d.length < 256) return concat(Uint8Array.from([0x4c, d.length]), d);
  return concat(Uint8Array.from([0x4d, d.length & 255, (d.length >> 8) & 255]), d);
}
function tagged(tag, msg) {
  const th = sha256(enc(tag));
  return sha256(concat(th, th, msg));
}
function b32pm(v) {
  let c = 1;
  for (const d of v) {
    const c0 = c >> 25;
    c = ((c & 0x1ffffff) << 5) ^ d;
    for (let i = 0; i < 5; i++) if (c0 & (1 << i)) c ^= [0x3b6a57b2, 0x26508e6d, 0x1ea119fa, 0x3d4233dd, 0x2a1462b3][i];
  }
  return c;
}
function bech32m(ver, prog) {
  let a = 0, b = 0;
  const data = [ver];
  for (const v of prog) {
    a = (a << 8) | v; b += 8;
    while (b >= 5) { b -= 5; data.push((a >> b) & 31); }
  }
  if (b) data.push((a << (5 - b)) & 31);
  const hrp = [..."alpha"].map((c) => c.charCodeAt(0));
  const hrpd = hrp.map((c) => c >> 5).concat(0, hrp.map((c) => c & 31));
  const polymod = b32pm(hrpd.concat(data, [0, 0, 0, 0, 0, 0])) ^ 0x2bc830a3;
  const chk = [0, 1, 2, 3, 4, 5].map((i) => (polymod >> (5 * (5 - i))) & 31);
  return "alpha1" + data.concat(chk).map((x) => B32[x]).join("");
}
function child(k, index) {
  const hard = index >= 0x80000000;
  const data = hard
    ? concat(Uint8Array.from([0]), n2b(k.priv, 32), u32(index))
    : concat(privToPub(k.priv, true), u32(index));
  const I = hmac512(k.cc, data);
  return { priv: modN(b2n(I.slice(0, 32)) + k.priv), cc: I.slice(32) };
}
function master(seed) {
  const I = hmac512(enc("Bitcoin seed"), seed);
  return { priv: b2n(I.slice(0, 32)), cc: I.slice(32) };
}
function compactSign(msg32, priv) {
  let k, r, s;
  do {
    const rb = crypto.getRandomValues(new Uint8Array(32));
    k = (b2n(rb) % (N - 1n)) + 1n;
    r = b2n(privToPub(k, false).slice(1, 33)) % N;
  } while (r === 0n);
  s = (modN(b2n(msg32) + r * priv) * modN(pow(k, N - 2n))) % N;
  if (s > N / 2n) s = N - s;
  return concat(n2b(r, 32), n2b(s, 32));
}
function pow(base, exp) {
  let r = 1n, b = modN(base), e = exp;
  while (e > 0n) { if (e & 1n) r = modN(r * b); b = modN(b * b); e >>= 1n; }
  return r;
}

export async function hybridFromMnemonic(phrase, passphrase) {
  const mnemonic = readMnemonic(phrase);
  const seed = await mnemonicToSeedAsync(mnemonic, passphrase || "");
  const old = walletFromSeed(mnemonic, seed);
  let k = master(seed);
  for (const i of [0x80000056, 0x80000000, 0x80000000, 0, 0]) k = child(k, i);
  const secpPub = privToPub(k.priv, true);
  const pqSeed = sha256(concat(enc("ALPHA-MLDSA-65-v1"), seed));
  const pq = ml_dsa65.keygen(pqSeed);
  const commit = sha256d(concat(enc("ALPHAPQ1"), Uint8Array.from([0x20]), secpPub, pq.publicKey));
  return {
    ...old,
    taprootPriv: k.priv,
    taprootPub: secpPub,
    pqPk: pq.publicKey,
    pqSk: pq.secretKey,
    hybrid: bech32m(2, commit),
  };
}

function hexBytes(hex) {
  return Uint8Array.from((hex || "").match(/../g).map((h) => parseInt(h, 16)));
}
function bytesHex(b) {
  return [...b].map((x) => x.toString(16).padStart(2, "0")).join("");
}
function parseMinerLock(hex) {
  if (!hex || hex.length < 20) return null;
  const b = hexBytes(hex);
  let i = 0;
  const readPush = () => {
    if (i >= b.length) return null;
    const n = b[i++];
    if (n < 1 || n > 75 || i + n > b.length) return null;
    const data = b.slice(i, i + n);
    i += n;
    return data;
  };
  const unlockBytes = readPush();
  if (!unlockBytes || b[i++] !== 0xb1 || b[i++] !== 0x75) return null;
  const marker = readPush();
  if (!marker || b[i++] !== 0x75) return null;
  const tag = String.fromCharCode(...marker);
  if (tag !== "MLOC" && tag !== "MPOL") return null;
  let unlock = 0;
  for (let k = unlockBytes.length - 1; k >= 0; k--) unlock = (unlock << 8) | unlockBytes[k];
  if (i === b.length - 33 && b[i] === 32) {
    return { unlock, owner: b.slice(i + 1), custody: tag === "MPOL", quantum: true };
  }
  return null;
}
function lockScriptFor(unlock, owner, custody) {
  const n = [];
  let v = unlock;
  while (v > 0) { n.push(v & 255); v >>= 8; }
  if (!n.length) n.push(0);
  if (n[n.length - 1] & 0x80) n.push(0);
  const marker = custody ? [77, 80, 79, 76] : [77, 76, 79, 67];
  const out = [n.length, ...n, 0xb1, 0x75, marker.length, ...marker, 0x75];
  if (owner.length === 32) return Uint8Array.from([...out, 32, ...owner]);
  return Uint8Array.from([...out, 0x76, 0xa9, 20, ...owner, 0x88, 0xac]);
}

function sighashV1(ins, outs, idx) {
  const prev = concat(...ins.map((x) => concat(x.txid.slice().reverse(), u32(x.vout))));
  const amts = concat(...ins.map((x) => u64(x.amount)));
  const spks = concat(...ins.map((x) => concat(varint(x.spk.length), x.spk)));
  const seqs = concat(...ins.map((x) => u32(x.seq || 0xfffffffd)));
  const outb = concat(...outs.map((o) => concat(u64(o.value), varint(o.spk.length), o.spk)));
  let m = concat(
    Uint8Array.from([0x01]),
    Uint8Array.from([2, 0, 0, 0]),
    u32(ins.locktime || 0),
    sha256(prev), sha256(amts), sha256(spks), sha256(seqs), sha256(outb),
    Uint8Array.from([0]),
    u32(idx),
  );
  return tagged("TapSighash", concat(Uint8Array.from([0]), m));
}

const HYBRID_MAX_WEIGHT = 400000;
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

function signHybridTx(wallet, picked, outs, spk) {
  const ins = picked.map((u) => ({
    txid: Uint8Array.from(u.txid.match(/../g).map((h) => parseInt(h, 16))),
    vout: u.vout,
    amount: Math.round(u.amount * 1e8),
    spk: u.lockSpk || spk,
    seq: u.lockSpk ? 0xfffffffe : 0xfffffffd,
  }));
  ins.locktime = picked.locktime || 0;
  const wit = ins.map((_, i) => {
    const sigh = sighashV1(ins, outs, i);
    const ecdsa = compactSign(sigh, wallet.taprootPriv);
    const pq = ml_dsa65.sign(wallet.pqSk, sigh);
    return [concat(ecdsa, pq), concat(wallet.taprootPub, wallet.pqPk)];
  });
  const b = [2, 0, 0, 0, 0, 1, ...varint(ins.length)];
  for (const x of ins) b.push(...x.txid.slice().reverse(), ...u32(x.vout), 0, ...u32(x.seq || 0xfffffffd));
  b.push(...varint(outs.length));
  for (const o of outs) b.push(...u64(o.value), ...varint(o.spk.length), ...o.spk);
  for (const w of wit) b.push(2, ...push(w[0]), ...push(w[1]));
  b.push(...u32(picked.locktime || 0));
  if (hybridTxWeight(ins.length, outs.map((o) => o.spk)) > HYBRID_MAX_WEIGHT) {
    throw new Error("This send needs too many quantum coins in one transaction.");
  }
  return [...new Uint8Array(b)].map((x) => x.toString(16).padStart(2, "0")).join("");
}

export function buildHybridSends(utxos, wallet, destSpk, sats, tip, feeSats, spent) {
  const commit = sha256d(concat(enc("ALPHAPQ1"), Uint8Array.from([0x20]), wallet.taprootPub, wallet.pqPk));
  const spk = Uint8Array.from([0x52, 0x20, ...commit]);
  const hex = [...spk].map((b) => b.toString(16).padStart(2, "0")).join("");
  const skip = spent || new Set();
  const mine = (utxos || []).filter((u) => {
    const spkHex = (u.scriptPubKey || "").toLowerCase();
    if (spkHex === hex) return !(u.coinbase && (tip - u.height) < 100) && !skip.has(u.txid + ":" + u.vout);
    const lock = parseMinerLock(spkHex);
    return !!(lock && lock.quantum && bytesHex(lock.owner) === bytesHex(commit) && tip >= lock.unlock && !(u.coinbase && (tip - u.height) < 100) && !skip.has(u.txid + ":" + u.vout));
  }).map((u) => {
    const lock = parseMinerLock((u.scriptPubKey || "").toLowerCase());
    return lock ? { ...u, lockSpk: hexBytes(u.scriptPubKey), lock } : u;
  });
  mine.sort((a, b) => b.amount - a.amount);
  const fee = feeSats || 8000;
  const maxIn = maxHybridInputs(destSpk, spk);
  const pool = mine.slice();
  const raws = [];
  let remaining = sats;
  while (remaining > 0) {
    const picked = [];
    let sum = 0;
    while (pool.length && picked.length < maxIn && sum < remaining + fee) {
      const x = pool.shift();
      picked.push(x);
      sum += Math.round(x.amount * 1e8);
    }
    if (!picked.length || sum <= fee) throw new Error("insufficient mature funds on the quantum address");
    let pay = remaining;
    if (sum < remaining + fee) {
      pay = sum - fee;
      const left = remaining - pay;
      if (left > 0 && left < HYBRID_DUST) pay = remaining - HYBRID_DUST;
      if (pay < HYBRID_DUST) throw new Error("insufficient mature funds on the quantum address");
    }
    let change = sum - pay - fee;
    if (change > 0 && change < HYBRID_DUST) change = 0;
    const outs = [{ value: pay, spk: destSpk }];
    if (change > 0) outs.push({ value: change, spk });
    picked.locktime = picked.reduce((m, x) => x.lock ? Math.max(m, x.lock.unlock) : m, 0);
    if (picked.some((x) => x.lock && x.lock.custody)) {
      const unlock = tip + 1 + 131400 + 12;
      for (const o of outs) {
        if (o.spk && o.spk[0] === 0x6a) continue;
        let owner = null;
        if (o.spk && o.spk[0] === 0x52 && o.spk.length === 34) owner = o.spk.slice(2);
        else if (o.spk && o.spk[0] === 0x00 && o.spk.length === 22) owner = o.spk.slice(2);
        else if (o.spk && o.spk.length === 25 && o.spk[0] === 0x76 && o.spk[1] === 0xa9 && o.spk[2] === 20) owner = o.spk.slice(3, 23);
        if (!owner) throw new Error("locked mining coins can pay only a quantum address or a normal address");
        const same = owner.length === 32 && bytesHex(owner) === bytesHex(commit);
        o.spk = lockScriptFor(unlock, owner, same);
      }
    }
    raws.push(signHybridTx(wallet, picked, outs, spk));
    remaining -= pay;
  }
  return raws;
}

export function buildHybridSend(utxos, wallet, destSpk, sats, tip, feeSats) {
  const raws = buildHybridSends(utxos, wallet, destSpk, sats, tip, feeSats);
  if (raws.length !== 1) throw new Error("This send needs more than one transaction. Refresh and send again.");
  return raws[0];
}
