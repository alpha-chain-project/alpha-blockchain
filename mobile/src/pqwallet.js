// BIP86 + hybrid ML-DSA-65 address derived from the same 12 words.
import { ml_dsa65 } from "@noble/post-quantum/ml-dsa.js";
import { sha256, sha256d, privToPub, b2n, n2b } from "./alphacrypto";
import { hmac512, mnemonicToSeed, walletFromMnemonic } from "./hd";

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

export function hybridFromMnemonic(phrase, passphrase) {
  const old = walletFromMnemonic(phrase, passphrase);
  const seed = mnemonicToSeed(old.mnemonic, passphrase || "");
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

function sighashV1(ins, outs, idx) {
  const prev = concat(...ins.map((x) => concat(x.txid.slice().reverse(), u32(x.vout))));
  const amts = concat(...ins.map((x) => u64(x.amount)));
  const spks = concat(...ins.map((x) => concat(varint(x.spk.length), x.spk)));
  const seqs = concat(...ins.map(() => u32(0xfffffffd)));
  const outb = concat(...outs.map((o) => concat(u64(o.value), varint(o.spk.length), o.spk)));
  let m = concat(
    Uint8Array.from([0x01]),
    Uint8Array.from([2, 0, 0, 0]),
    u32(0),
    sha256(prev), sha256(amts), sha256(spks), sha256(seqs), sha256(outb),
    Uint8Array.from([0]),
    u32(idx),
  );
  return tagged("TapSighash", concat(Uint8Array.from([0]), m));
}

export function buildHybridSend(utxos, wallet, destSpk, sats, tip, feeSats) {
  const commit = sha256d(concat(enc("ALPHAPQ1"), Uint8Array.from([0x20]), wallet.taprootPub, wallet.pqPk));
  const spk = Uint8Array.from([0x52, 0x20, ...commit]);
  const hex = [...spk].map((b) => b.toString(16).padStart(2, "0")).join("");
  const mine = (utxos || []).filter((u) => (u.scriptPubKey || "").toLowerCase() === hex && !(u.coinbase && (tip - u.height) < 100));
  mine.sort((a, b) => b.amount - a.amount);
  const fee = feeSats || 4000;
  const picked = [];
  let sum = 0;
  for (const u of mine) {
    picked.push(u);
    sum += Math.round(u.amount * 1e8);
    if (sum >= sats + fee) break;
  }
  if (sum < sats + fee) throw new Error("insufficient mature funds on the quantum address");
  let change = sum - sats - fee;
  if (change > 0 && change < 546) change = 0;
  const outs = [{ value: sats, spk: destSpk }];
  if (change > 0) outs.push({ value: change, spk });
  const ins = picked.map((u) => ({
    txid: Uint8Array.from(u.txid.match(/../g).map((h) => parseInt(h, 16))),
    vout: u.vout,
    amount: Math.round(u.amount * 1e8),
    spk,
  }));
  const wit = ins.map((_, i) => {
    const sigh = sighashV1(ins, outs, i);
    const ecdsa = compactSign(sigh, wallet.taprootPriv);
    const pq = ml_dsa65.sign(wallet.pqSk, sigh);
    return [concat(ecdsa, pq), concat(wallet.taprootPub, wallet.pqPk)];
  });
  const b = [2, 0, 0, 0, 0, 1, ...varint(ins.length)];
  for (const x of ins) b.push(...x.txid.slice().reverse(), ...u32(x.vout), 0, ...u32(0xfffffffd));
  b.push(...varint(outs.length));
  for (const o of outs) b.push(...u64(o.value), ...varint(o.spk.length), ...o.spk);
  for (const w of wit) b.push(2, ...push(w[0]), ...push(w[1]));
  b.push(0, 0, 0, 0);
  return [...new Uint8Array(b)].map((x) => x.toString(16).padStart(2, "0")).join("");
}
