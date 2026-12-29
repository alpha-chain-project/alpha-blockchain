// Normalize /api/address history into one row per transaction.
export function formatWhen(ts) {
  const n = Number(ts);
  if (!n) return "—";
  const ms = n < 1e12 ? n * 1000 : n;
  const d = new Date(ms);
  if (Number.isNaN(d.getTime())) return "—";
  const pad = (v) => String(v).padStart(2, "0");
  return pad(d.getDate()) + "/" + pad(d.getMonth() + 1) + "/" + d.getFullYear()
    + "  " + pad(d.getHours()) + ":" + pad(d.getMinutes());
}

export function mergeHistory(lists) {
  const map = new Map();
  for (const list of lists) {
    for (const t of list || []) {
      if (!t || !t.txid) continue;
      const cur = map.get(t.txid) || {
        txid: t.txid,
        height: t.height || 0,
        time: t.time || 0,
        received: 0,
        sent: false,
      };
      if (t.height) cur.height = t.height;
      if (t.time) cur.time = t.time;
      if (t.sent) cur.sent = true;
      if (t.amount != null) cur.received += Number(t.amount) || 0;
      map.set(t.txid, cur);
    }
  }
  return [...map.values()]
    .map((t) => ({
      ...t,
      kind: t.sent ? "Sent" : "Received",
      amountText: t.sent
        ? (t.received > 0 ? "Change " + t.received.toFixed(4) : "Sent")
        : "+" + Number(t.received || 0).toFixed(4),
    }))
    .sort((a, b) => (b.height - a.height) || (b.time - a.time));
}

export async function loadWalletHistory(api, key) {
  if (!key) return [];
  const addrs = [key.hybrid, key.addr].filter(Boolean);
  const lists = await Promise.all(addrs.map(async (addr) => {
    try {
      const data = await api.address(addr);
      return (data && data.transactions) || [];
    } catch (e) {
      return [];
    }
  }));
  return mergeHistory(lists);
}
