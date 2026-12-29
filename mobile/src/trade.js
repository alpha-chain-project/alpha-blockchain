// trade.js — ALPHA/USDT desk API client for the mobile app.
// Same public endpoints the website trade desk uses.
const BASES = [
  "https://alphacoin.network",
];

async function req(method, path, body) {
  let last = new Error("trade api unreachable");
  for (const base of BASES) {
    try {
      const ctrl = typeof AbortController !== "undefined" ? new AbortController() : null;
      const timer = ctrl ? setTimeout(() => ctrl.abort(), 20000) : null;
      try {
        const r = await fetch(base + "/api/" + path, {
          method,
          signal: ctrl ? ctrl.signal : undefined,
          headers: body ? { "Content-Type": "application/json" } : undefined,
          body: body ? JSON.stringify(body) : undefined,
        });
        const text = await r.text();
        let j = null;
        try { j = JSON.parse(text); } catch (_) { /* non-JSON body */ }
        if (!r.ok) {
          throw new Error((j && j.error) || ("server error " + r.status));
        }
        if (!j || typeof j !== "object") {
          throw new Error("unexpected response from server");
        }
        if (j.error) throw new Error(j.error);
        return j;
      } finally {
        if (timer) clearTimeout(timer);
      }
    } catch (e) {
      last = e;
    }
  }
  throw last;
}

const get = (p) => req("GET", p);
const post = (p, b) => req("POST", p, b);

export const tradeApi = {
  tick: (interval = "1m", account) =>
    get("trade/tick?interval=" + interval + "&limit=150" +
        (account ? "&account=" + encodeURIComponent(account) : "")),
  quote: (side, amount) =>
    get("trade/quote?side=" + side + "&amount=" + encodeURIComponent(amount)),
  balance: (account) => get("trade/balance?account=" + encodeURIComponent(account)),
  address: (addr) => get("address/" + encodeURIComponent(addr)),
  buy: (body) => post("trade/buy", body),
  sell: (body) => post("trade/sell", body),
  order: (id) => get("trade/order/" + id),
};
