// Same 12-word wallet as the website: BIP39 seed, BIP84 path
// m/84'/0'/0'/0/0, alpha1 bech32 address.
import { sha256, hash160, privToPub, b2n } from "./alphacrypto.js";
import { BIP39 } from "./bip39.js";

const MASK = (1n << 64n) - 1n;
const K512 = [
  0x428a2f98d728ae22n,0x7137449123ef65cdn,0xb5c0fbcfec4d3b2fn,0xe9b5dba58189dbbcn,
  0x3956c25bf348b538n,0x59f111f1b605d019n,0x923f82a4af194f9bn,0xab1c5ed5da6d8118n,
  0xd807aa98a3030242n,0x12835b0145706fben,0x243185be4ee4b28cn,0x550c7dc3d5ffb4e2n,
  0x72be5d74f27b896fn,0x80deb1fe3b1696b1n,0x9bdc06a725c71235n,0xc19bf174cf692694n,
  0xe49b69c19ef14ad2n,0xefbe4786384f25e3n,0x0fc19dc68b8cd5b5n,0x240ca1cc77ac9c65n,
  0x2de92c6f592b0275n,0x4a7484aa6ea6e483n,0x5cb0a9dcbd41fbd4n,0x76f988da831153b5n,
  0x983e5152ee66dfabn,0xa831c66d2db43210n,0xb00327c898fb213fn,0xbf597fc7beef0ee4n,
  0xc6e00bf33da88fc2n,0xd5a79147930aa725n,0x06ca6351e003826fn,0x142929670a0e6e70n,
  0x27b70a8546d22ffcn,0x2e1b21385c26c926n,0x4d2c6dfc5ac42aedn,0x53380d139d95b3dfn,
  0x650a73548baf63den,0x766a0abb3c77b2a8n,0x81c2c92e47edaee6n,0x92722c851482353bn,
  0xa2bfe8a14cf10364n,0xa81a664bbc423001n,0xc24b8b70d0f89791n,0xc76c51a30654be30n,
  0xd192e819d6ef5218n,0xd69906245565a910n,0xf40e35855771202an,0x106aa07032bbd1b8n,
  0x19a4c116b8d2d0c8n,0x1e376c085141ab53n,0x2748774cdf8eeb99n,0x34b0bcb5e19b48a8n,
  0x391c0cb3c5c95a63n,0x4ed8aa4ae3418acbn,0x5b9cca4f7763e373n,0x682e6ff3d6b2b8a3n,
  0x748f82ee5defb2fcn,0x78a5636f43172f60n,0x84c87814a1f0ab72n,0x8cc702081a6439ecn,
  0x90befffa23631e28n,0xa4506cebde82bde9n,0xbef9a3f7b2c67915n,0xc67178f2e372532bn,
  0xca273eceea26619cn,0xd186b8c721c0c207n,0xeada7dd6cde0eb1en,0xf57d4f7fee6ed178n,
  0x06f067aa72176fban,0x0a637dc5a2c898a6n,0x113f9804bef90daen,0x1b710b35131c471bn,
  0x28db77f523047d84n,0x32caab7b40c72493n,0x3c9ebe0a15c9bebcn,0x431d67c49c100d4cn,
  0x4cc5d4becb3e42b6n,0x597f299cfc657e2an,0x5fcb6fab3ad6faecn,0x6c44198c4a475817n,
];
const IV = [
  0x6a09e667f3bcc908n,0xbb67ae8584caa73bn,0x3c6ef372fe94f82bn,0xa54ff53a5f1d36f1n,
  0x510e527fade682d1n,0x9b05688c2b3e6c1fn,0x1f83d9abfb41bd6bn,0x5be0cd19137e2179n,
];
const rotr = (x, n) => ((x >> BigInt(n)) | (x << (64n - BigInt(n)))) & MASK;
const shr = (x, n) => x >> BigInt(n);

export function sha512(msg) {
  const bytes = msg instanceof Uint8Array ? msg : Uint8Array.from(msg);
  const bitLen = BigInt(bytes.length) * 8n;
  const zeros = (128 - ((bytes.length + 1 + 16) % 128)) % 128;
  const pad = new Uint8Array(bytes.length + 1 + zeros + 16);
  pad.set(bytes);
  pad[bytes.length] = 0x80;
  new DataView(pad.buffer).setBigUint64(pad.length - 8, bitLen);
  const H = IV.slice();
  const w = new Array(80);
  const dv = new DataView(pad.buffer);
  for (let p = 0; p < pad.length; p += 128) {
    for (let i = 0; i < 16; i++) w[i] = dv.getBigUint64(p + i * 8);
    for (let i = 16; i < 80; i++) {
      const s0 = rotr(w[i - 15], 1) ^ rotr(w[i - 15], 8) ^ shr(w[i - 15], 7);
      const s1 = rotr(w[i - 2], 19) ^ rotr(w[i - 2], 61) ^ shr(w[i - 2], 6);
      w[i] = (w[i - 16] + s0 + w[i - 7] + s1) & MASK;
    }
    let [a, b, c, d, e, f, g, h] = H;
    for (let i = 0; i < 80; i++) {
      const S1 = rotr(e, 14) ^ rotr(e, 18) ^ rotr(e, 41);
      const ch = (e & f) ^ ((~e) & MASK & g);
      const t1 = (h + S1 + ch + K512[i] + w[i]) & MASK;
      const S0 = rotr(a, 28) ^ rotr(a, 34) ^ rotr(a, 39);
      const maj = (a & b) ^ (a & c) ^ (b & c);
      const t2 = (S0 + maj) & MASK;
      h = g; g = f; f = e; e = (d + t1) & MASK; d = c; c = b; b = a; a = (t1 + t2) & MASK;
    }
    for (let i = 0; i < 8; i++) H[i] = (H[i] + [a, b, c, d, e, f, g, h][i]) & MASK;
  }
  const out = new Uint8Array(64);
  const od = new DataView(out.buffer);
  for (let i = 0; i < 8; i++) od.setBigUint64(i * 8, H[i]);
  return out;
}

function concat(a, b) {
  const o = new Uint8Array(a.length + b.length);
  o.set(a); o.set(b, a.length);
  return o;
}

export function hmac512(key, data) {
  let k = key instanceof Uint8Array ? key : Uint8Array.from(key);
  if (k.length > 128) k = sha512(k);
  const block = new Uint8Array(128);
  block.set(k);
  const inner = new Uint8Array(128);
  const outer = new Uint8Array(128);
  for (let i = 0; i < 128; i++) {
    inner[i] = block[i] ^ 0x36;
    outer[i] = block[i] ^ 0x5c;
  }
  return sha512(concat(outer, sha512(concat(inner, data))));
}

function pbkdf2(password, salt, iterations) {
  let u = hmac512(password, concat(salt, Uint8Array.from([0, 0, 0, 1])));
  const t = u.slice();
  for (let i = 1; i < iterations; i++) {
    u = hmac512(password, u);
    for (let j = 0; j < 64; j++) t[j] ^= u[j];
  }
  return t;
}

const enc = (s) => new TextEncoder().encode(s);
const WORD = new Map(BIP39.map((w, i) => [w, i]));

export function mnemonicToSeed(mnemonic, passphrase) {
  const pass = enc(mnemonic.normalize("NFKD"));
  const salt = enc(("mnemonic" + (passphrase || "")).normalize("NFKD"));
  return pbkdf2(pass, salt, 2048);
}

function hexToBytes(hex) {
  const out = new Uint8Array(hex.length / 2);
  for (let i = 0; i < out.length; i++) out[i] = parseInt(hex.slice(i * 2, i * 2 + 2), 16);
  return out;
}

export async function mnemonicToSeedAsync(mnemonic, passphrase) {
  const pass = String(mnemonic || "").normalize("NFKD");
  const salt = ("mnemonic" + (passphrase || "")).normalize("NFKD");
  try {
    const native = require("react-native").NativeModules.AlphaPbkdf;
    if (native && native.pbkdf2Sha512) {
      const hex = await native.pbkdf2Sha512(pass, salt, 2048);
      if (typeof hex === "string" && hex.length === 128) return hexToBytes(hex);
    }
  } catch (e) {}
  return mnemonicToSeed(pass, passphrase || "");
}

function checksumOk(words) {
  const bits = [];
  for (const w of words) {
    const v = WORD.get(w);
    for (let i = 10; i >= 0; i--) bits.push((v >> i) & 1);
  }
  const ent = new Uint8Array(16);
  for (let i = 0; i < 128; i++) ent[i >> 3] |= bits[i] << (7 - (i & 7));
  const expect = sha256(ent)[0] >> 4;
  let got = 0;
  for (let i = 0; i < 4; i++) got = (got << 1) | bits[128 + i];
  return expect === got;
}

export function newMnemonic() {
  const ent = crypto.getRandomValues(new Uint8Array(16));
  const cs = sha256(ent)[0] >> 4;
  const bits = [];
  const push = (v, n) => { for (let i = n - 1; i >= 0; i--) bits.push((v >> i) & 1); };
  for (const b of ent) push(b, 8);
  push(cs, 4);
  const words = [];
  for (let i = 0; i < 12; i++) {
    let v = 0;
    for (let j = 0; j < 11; j++) v = (v << 1) | bits[i * 11 + j];
    words.push(BIP39[v]);
  }
  return words.join(" ");
}

// Website wallet serializes the child index little-endian. BIP32 writes it
// big-endian, but the laptop address was created with the website code,
// so the phone must use the same bytes or the 12 words open a different address.
function u32(n) {
  return Uint8Array.from([n & 255, (n >>> 8) & 255, (n >>> 16) & 255, (n >>> 24) & 255]);
}
function n2b(n, len) {
  const a = new Uint8Array(len);
  for (let i = len - 1; i >= 0; i--) { a[i] = Number(n & 255n); n >>= 8n; }
  return a;
}
const N = 0xFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFEBAAEDCE6AF48A03BBFD25E8CD0364141n;
const modN = (a) => ((a % N) + N) % N;

function master(seed) {
  const I = hmac512(enc("Bitcoin seed"), seed);
  return { priv: b2n(I.slice(0, 32)), cc: I.slice(32) };
}
function child(k, index) {
  const hard = index >= 0x80000000;
  const data = hard
    ? concat(concat(Uint8Array.from([0]), n2b(k.priv, 32)), u32(index))
    : concat(privToPub(k.priv, true), u32(index));
  const I = hmac512(k.cc, data);
  return { priv: modN(b2n(I.slice(0, 32)) + k.priv), cc: I.slice(32) };
}

const B32 = "qpzry9x8gf2tvdw0s3jn54khce6mua7l";
function b32pm(v) {
  let c = 1;
  for (const d of v) {
    const c0 = c >> 25;
    c = ((c & 0x1ffffff) << 5) ^ d;
    for (let i = 0; i < 5; i++) if (c0 & (1 << i)) c ^= [0x3b6a57b2, 0x26508e6d, 0x1ea119fa, 0x3d4233dd, 0x2a1462b3][i];
  }
  return c;
}
function segwitAddr(pub) {
  const h = hash160(pub);
  let a = 0, b = 0;
  const o = [0];
  for (const v of h) {
    a = (a << 8) | v; b += 8;
    while (b >= 5) { b -= 5; o.push((a >> b) & 31); }
  }
  if (b) o.push((a << (5 - b)) & 31);
  const hrp = [..."alpha"].map((c) => c.charCodeAt(0));
  const hrpd = hrp.map((c) => c >> 5).concat(0, hrp.map((c) => c & 31));
  const polymod = b32pm(hrpd.concat(o, [0, 0, 0, 0, 0, 0])) ^ 1;
  const chk = [0, 1, 2, 3, 4, 5].map((i) => (polymod >> (5 * (5 - i))) & 31);
  return "alpha1" + o.concat(chk).map((x) => B32[x]).join("");
}

export function addrToSpk(address) {
  const s = address.trim().toLowerCase();
  const pos = s.lastIndexOf("1");
  if (pos < 1 || s.slice(0, pos) !== "alpha") throw new Error("Use the alpha1 address");
  const d = [...s.slice(pos + 1)].map((c) => B32.indexOf(c));
  if (d.some((x) => x < 0)) throw new Error("bad address");
  const hrp = [..."alpha"].map((c) => c.charCodeAt(0));
  const hrpd = hrp.map((c) => c >> 5).concat(0, hrp.map((c) => c & 31));
  const chk = b32pm(hrpd.concat(d));
  const d5 = d.slice(0, -6);
  const ver = d5[0];
  if (ver === 0) {
    if (chk !== 1) throw new Error("bad address checksum");
  } else if (chk !== 0x2bc830a3) throw new Error("bad address checksum");
  let acc = 0, bits = 0;
  const prog = [];
  for (const v of d5.slice(1)) {
    acc = (acc << 5) | v; bits += 5;
    if (bits >= 8) { bits -= 8; prog.push((acc >> bits) & 255); }
  }
  if (ver === 0) {
    if (prog.length !== 20) throw new Error("bad witness program");
    return Uint8Array.from([0x00, 0x14, ...prog]);
  }
  if ((ver === 1 || ver === 2) && prog.length === 32) {
    return Uint8Array.from([0x50 + ver, 0x20, ...prog]);
  }
  throw new Error("unsupported witness address");
}

export function normalizeMnemonic(phrase) {
  return String(phrase || "")
    .toLowerCase()
    .replace(/[^a-z\s]/g, " ")
    .trim()
    .split(/\s+/)
    .filter(Boolean)
    .join(" ");
}

export function readMnemonic(phrase) {
  const words = normalizeMnemonic(phrase).split(/\s+/).filter(Boolean);
  if (words.length !== 12 || words.some((w) => !WORD.has(w))) {
    throw new Error("Enter the 12 words from the wallet");
  }
  if (!checksumOk(words)) {
    throw new Error("These 12 words are not a valid wallet phrase");
  }
  return words.join(" ");
}

export function walletFromSeed(mnemonic, seed) {
  let k = master(seed);
  for (const i of [0x80000054, 0x80000000, 0x80000000, 0, 0]) k = child(k, i);
  const pub = privToPub(k.priv, true);
  return { mnemonic, priv: k.priv, pub, addr: segwitAddr(pub) };
}

export function walletFromMnemonic(phrase, passphrase) {
  const mnemonic = readMnemonic(phrase);
  const seed = mnemonicToSeed(mnemonic, passphrase || "");
  return walletFromSeed(mnemonic, seed);
}
