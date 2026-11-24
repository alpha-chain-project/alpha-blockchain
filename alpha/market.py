"""Market data — on-chain trade index + OHLCV candles.

Trades come from two deterministic sources:

  * DEX order-book fills  (alpha/dex.py)  — token sold for ALPHA
  * AMM constant-product swaps (alpha/amm.py) — token↔token

Every trade is normalized to ``base_amount`` / ``quote_amount`` raw
units so price = quote/base regardless of direction. Records are keyed
by block height so reorg unapply is a simple pop; a bounded per-source
trade history keeps memory flat on busy chains.

This indexer is *derived data* — it is NOT consensus. Every node can
recompute it identically from the chain, and RPC/API consumers should
treat it as informational only.
"""

from .utils import hash_to_hex

MAX_TRADES_PER_SOURCE = 100_000      # bounded history per source
INTERVALS = {
    "1m": 60, "5m": 300, "15m": 900, "30m": 1800,
    "1h": 3600, "4h": 14400, "1d": 86400,
}


class TradeLog:
    """Chronological, height-keyed trade index (reorg-safe)."""

    def __init__(self):
        # height -> [trade, ...]  (intra-block order preserved)
        self.by_height: dict[int, list] = {}
        self.counts = {"dex": 0, "amm": 0}

    # -- recording ---------------------------------------------------------
    def add(self, source: str, height: int, ts: int, txid: bytes,
            market: str, base_amount: int, quote_amount: int,
            extra: dict | None = None) -> None:
        trade = {
            "source": source, "height": height, "ts": ts,
            "txid": txid, "market": market,
            "base_amount": base_amount, "quote_amount": quote_amount,
        }
        if extra:
            trade.update(extra)
        self.by_height.setdefault(height, []).append(trade)
        self.counts[source] = self.counts.get(source, 0) + 1
        self._enforce_cap(source)

    def add_dex_fill(self, height, ts, txid, token_id, amount, price,
                     buyer, seller) -> None:
        """DEX fill: `amount` tokens sold at `price` alphasats each."""
        self.add(
            "dex", height, ts, txid,
            market=f"{hash_to_hex(token_id)}/ALPHA",
            base_amount=amount,
            quote_amount=amount * price,          # alphasats of ALPHA
            extra={"price_alphasats": price,
                   "buyer": buyer.hex() if isinstance(buyer, bytes) else buyer,
                   "seller": seller.hex() if isinstance(seller, bytes) else seller})

    def add_amm_swap(self, height, ts, txid, ta, tb, tin, amt_in, amt_out,
                     trader) -> None:
        """AMM swap normalized so base=ta-side, quote=tb-side.

        ta/tb are the pool's sorted token ids; tin is what the trader paid.
        """
        if tin == ta:
            base_amt, quote_amt = amt_out, amt_in    # paid ta, got tb
        else:
            base_amt, quote_amt = amt_in, amt_out   # paid tb, got ta
        self.add(
            "amm", height, ts, txid,
            market=f"{hash_to_hex(ta)}/{hash_to_hex(tb)}",
            base_amount=base_amt, quote_amount=quote_amt,
            extra={"trader": trader.hex() if isinstance(trader, bytes) else trader,
                   "token_in": hash_to_hex(tin)})

    # -- reorg handling ------------------------------------------------------
    def remove_height(self, height: int, source: str) -> None:
        """Drop one source's trades at a height (called from unapply)."""
        trades = self.by_height.get(height)
        if not trades:
            return
        kept = [t for t in trades if t["source"] != source]
        removed = len(trades) - len(kept)
        self.counts[source] = max(0, self.counts.get(source, 0) - removed)
        if kept:
            self.by_height[height] = kept
        else:
            self.by_height.pop(height, None)

    def clear_source(self, source: str) -> None:
        """Drop ALL of a source's trades (called before index rebuild)."""
        for h in list(self.by_height):
            trades = self.by_height[h]
            kept = [t for t in trades if t["source"] != source]
            if len(kept) != len(trades):
                self.counts[source] = max(
                    0, self.counts.get(source, 0) - (len(trades) - len(kept)))
                if kept:
                    self.by_height[h] = kept
                else:
                    self.by_height.pop(h, None)

    def _enforce_cap(self, source: str) -> None:
        """Bounded history: evict oldest heights once over the cap."""
        if self.counts.get(source, 0) <= MAX_TRADES_PER_SOURCE:
            return
        # drop the earliest heights containing this source's trades
        for h in sorted(self.by_height):
            if self.counts.get(source, 0) <= MAX_TRADES_PER_SOURCE:
                break
            trades = self.by_height[h]
            kept = [t for t in trades if t["source"] != source]
            self.counts[source] -= len(trades) - len(kept)
            if kept:
                self.by_height[h] = kept
            else:
                self.by_height.pop(h, None)

    # -- queries -------------------------------------------------------------
    def iter_trades(self, market: str | None = None,
                    source: str | None = None, limit: int = 500):
        """Newest-first trade listing."""
        out = []
        for h in sorted(self.by_height, reverse=True):
            for t in reversed(self.by_height[h]):
                if market and t["market"] != market:
                    continue
                if source and t["source"] != source:
                    continue
                out.append(t)
                if len(out) >= limit:
                    return out
        return out

    def markets(self) -> list:
        """Per-market summary: count, volume, last price."""
        agg = {}
        for h in sorted(self.by_height):
            for t in self.by_height[h]:
                m = agg.setdefault(t["market"], {
                    "market": t["market"], "trades": 0,
                    "base_volume": 0, "quote_volume": 0,
                    "last_ts": 0, "last_price": None})
                m["trades"] += 1
                m["base_volume"] += t["base_amount"]
                m["quote_volume"] += t["quote_amount"]
                m["last_ts"] = t["ts"]
                if t["base_amount"]:
                    m["last_price"] = t["quote_amount"] / t["base_amount"]
        return sorted(agg.values(), key=lambda m: -m["trades"])

    # -- OHLCV -----------------------------------------------------------------
    @staticmethod
    def _price(t) -> float:
        return t["quote_amount"] / t["base_amount"] if t["base_amount"] else 0.0

    def candles(self, market: str, interval: int,
                limit: int = 200) -> list:
        """Build OHLCV candles for one market over `interval` seconds.

        Buckets are aligned to unix-epoch boundaries (deterministic).
        Returns oldest->newest, at most `limit` candles.
        """
        buckets = {}
        for h in sorted(self.by_height):
            for t in self.by_height[h]:
                if t["market"] != market:
                    continue
                b = t["ts"] // interval
                c = buckets.get(b)
                price = self._price(t)
                if c is None:
                    buckets[b] = {
                        "t": b * interval, "open": price, "high": price,
                        "low": price, "close": price,
                        "base_volume": t["base_amount"],
                        "quote_volume": t["quote_amount"],
                        "trades": 1}
                else:
                    c["high"] = max(c["high"], price)
                    c["low"] = min(c["low"], price)
                    c["close"] = price
                    c["base_volume"] += t["base_amount"]
                    c["quote_volume"] += t["quote_amount"]
                    c["trades"] += 1
        out = [buckets[b] for b in sorted(buckets)][-limit:]
        return out


def interval_seconds(name_or_secs) -> int:
    """Accept '1m'/'5m'/'1h'/'1d' or a raw seconds integer."""
    if isinstance(name_or_secs, str):
        key = name_or_secs.strip().lower()
        if key in INTERVALS:
            return INTERVALS[key]
        try:
            return int(key)
        except ValueError:
            raise ValueError(f"unknown interval {name_or_secs!r}")
    return int(name_or_secs)
