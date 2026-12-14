// api.js — public Alpha Blockchain API (no keys server-side)
const BASES = [
  "https://alphacoin.network/api",
  "http://68.178.163.58/api",
];

async function get(path) {
  let last = new Error("api unreachable");
  for (let i = 0; i < BASES.length; i++) {
    try {
      const r = await fetch(BASES[i] + "/" + path);
      const text = await r.text();
      let j;
      try { j = JSON.parse(text); }
      catch (e) { throw new Error("bad response"); }
      if (!r.ok && j && j.error == null) throw new Error("http " + r.status);
      return j;
    } catch (e) {
      last = e;
    }
  }
  throw last;
}

const enc = s => encodeURIComponent(s);

export const api = {
  stats:      ()          => get("stats"),
  utxos:      (addr)      => get("utxos/" + enc(addr)),
  address:    (addr)      => get("address/" + enc(addr)),
  stakes:     ()          => get("stakes"),
  stakeinfo:  ()          => get("stakeinfo"),
  minework:   (addr, pool) => get(`minework?address=${enc(addr)}${pool ? "&pool=1" : ""}`),
  submitwork: (wid, nonce)=> get(`submitwork?workid=${enc(wid)}&nonce=${nonce}`),
  submitshares:(wid, nonces)=> get(`submitwork?workid=${enc(wid)}&nonces=${nonces.join(",")}`),
  poolinfo:   (addr)      => get("poolinfo?address=" + enc(addr)),
  broadcast:  (hex)       => get("broadcast?hex=" + hex),
  balances:   (addr)      => get("balances?addrs=" + enc(addr)),
};
