// api.js — public Alpha Blockchain API (no keys server-side)
const BASES = [
  "https://alphacoin.network/api",
  "http://68.178.163.58/api",
];

async function get(path) {
  return request(path, null);
}

async function request(path, body) {
  let last = new Error("api unreachable");
  for (let i = 0; i < BASES.length; i++) {
    const ctrl = typeof AbortController !== "undefined" ? new AbortController() : null;
    const timer = ctrl ? setTimeout(() => ctrl.abort(), 30000) : null;
    try {
      const opts = { signal: ctrl ? ctrl.signal : undefined };
      if (body != null) {
        opts.method = "POST";
        opts.headers = { "content-type": "application/x-www-form-urlencoded" };
        opts.body = body;
      }
      const r = await fetch(BASES[i] + "/" + path, opts);
      const text = await r.text();
      let j;
      try { j = JSON.parse(text); }
      catch (e) { throw new Error("bad response"); }
      if (!r.ok && j && j.error == null) throw new Error("http " + r.status);
      return j;
    } catch (e) {
      last = e && e.name === "AbortError" ? new Error("network timeout") : e;
    } finally {
      if (timer) clearTimeout(timer);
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
  broadcast:  (hex)       => request("broadcast", "hex=" + hex),
  balances:   (addr)      => get("balances?addrs=" + enc(addr)),
  locked:     (addr)      => get("locked?addrs=" + enc(addr)),
  mempool:    ()          => get("mempool"),
  tx:         (txid)      => get("tx/" + enc(txid)),
};
