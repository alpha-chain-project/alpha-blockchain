"""Alpha mining pool — proportional share accounting + payouts.

Solo getwork/submitwork pays the full block reward to whoever finds the
block. Pool mode instead pays the coinbase to a pool payout address and
credits each miner a pro-rata share of every pool-mined block, based on
the verified "shares" (hashes meeting an easier pool target) they submitted
for that round.

State lives in <datadir>/pool_state.json:

    {
      "payout": "alpha1...",          # coinbase destination (operator wallet)
      "round_shares": {"alpha1..": n},# shares since last pool block
      "credits": {"alpha1..": [{"sats": int, "vest": int}]},
      "paid_total": int
    }

Credits vest at find_height + COINBASE_MATURITY (the reward itself is a
coinbase output, so it cannot be spent before maturity — same rule as
Bitcoin). A maintainer thread pays out matured credits automatically.
"""

import json
import os

from . import constants

# Pool share target = block target * POOL_SHARE_MULT  (easier => more shares)
# ~1e6 gives a typical ~300 kH/s browser miner a share every ~10-30s at
# current difficulty — visible decimal earnings without enabling spam
# (every share is still hash-verified server-side).
POOL_SHARE_MULT = 1_000_000
# Don't let the share target get trivially easy on low-difficulty chains
_POOL_TARGET_CAP = 1 << 255


class Pool:
    def __init__(self, node, data_dir: str | None = None):
        self.node = node
        self.path = (os.path.join(data_dir, "pool_state.json")
                     if data_dir else None)
        self.payout = None
        self.round_shares: dict = {}
        self.credits: dict = {}          # addr -> [{"sats","vest"}]
        self.paid_total = 0
        # reorg safety: height -> {"shares": {...}, "credits": [(addr,sats,vest)]}
        # credited by on_block(); reversed by unapply_block() on disconnect
        self.journal: dict = {}
        self._load()

    # -- persistence ---------------------------------------------------------
    def _load(self):
        if not self.path or not os.path.exists(self.path):
            return
        try:
            d = json.load(open(self.path))
            self.payout = d.get("payout")
            self.round_shares = d.get("round_shares", {})
            self.credits = d.get("credits", {})
            self.paid_total = d.get("paid_total", 0)
        except Exception:
            pass

    def save(self):
        if not self.path:
            return
        try:
            tmp = self.path + ".tmp"
            with open(tmp, "w") as f:
                json.dump({"payout": self.payout,
                           "round_shares": self.round_shares,
                           "credits": self.credits,
                           "paid_total": self.paid_total}, f)
            os.replace(tmp, self.path)
        except Exception:
            pass

    # -- payout address --------------------------------------------------------
    def payout_address(self) -> str:
        """The address pool coinbase rewards pay to. Lazily created from the
        node wallet on first use; operator can override via set_payout.

        A locked wallet cannot mint a new key. Use an address it already
        owns so browser/phone pool shares can still be credited. Spending
        those coins later still needs the wallet unlocked.
        """
        if self.payout:
            return self.payout
        wallet = self.node.wallet
        try:
            addr = wallet.new_address("bech32")
        except Exception:
            hrp = self.node.params.bech32_hrp + "1"
            owned = [a for a in wallet.addresses() if a.startswith(hrp)]
            if not owned:
                raise
            addr = owned[0]
        self.payout = addr
        self.save()
        return addr

    def set_payout(self, address: str):
        self.payout = address
        self.save()

    # -- shares ---------------------------------------------------------------
    def add_share(self, address: str):
        self.round_shares[address] = self.round_shares.get(address, 0) + 1
        self.save()

    def pool_target(self, bits: int) -> int:
        """Integer share target for a block template with these bits."""
        from .blockchain import compact_to_target
        return min(compact_to_target(bits) * POOL_SHARE_MULT,
                   _POOL_TARGET_CAP)

    # -- reward distribution ---------------------------------------------------
    def on_block(self, height: int, reward_sats: int):
        """A pool-mined block confirmed: split reward_sats pro-rata over the
        shares accumulated this round, then reset the round.
        Journals everything so a later reorg can reverse the credits."""
        shares = self.round_shares
        self.round_shares = {}
        self.save()
        total = sum(shares.values())
        if total <= 0 or reward_sats <= 0:
            return {}
        vest = height + constants.COINBASE_MATURITY
        payout = {}
        remaining = reward_sats
        credited = []
        # largest-remainder style: floor each, give dust remainder to the
        # biggest shareholder so the total always equals reward_sats
        items = sorted(shares.items(), key=lambda kv: -kv[1])
        for i, (addr, n) in enumerate(items):
            if i == len(items) - 1:
                sats = remaining
            else:
                sats = reward_sats * n // total
                remaining -= sats
            if sats <= 0:
                continue
            entry = {"sats": sats, "vest": vest}
            self.credits.setdefault(addr, []).append(entry)
            credited.append((addr, sats, vest))
            payout[addr] = sats
        self.journal[height] = {"shares": shares, "credits": credited}
        self.save()
        return payout

    def unapply_block(self, height: int):
        """Reverse credits issued by on_block() when `height` disconnects
        in a reorg. Restores the round's shares so they count again."""
        j = self.journal.pop(height, None)
        if j is None:
            return
        for addr, sats, vest in j["credits"]:
            ents = self.credits.get(addr, [])
            # remove exactly one matching credit entry
            for i, e in enumerate(ents):
                if e["sats"] == sats and e["vest"] == vest:
                    ents.pop(i)
                    break
            if not ents:
                self.credits.pop(addr, None)
        # restore the round shares that were consumed by this block
        for addr, n in j["shares"].items():
            self.round_shares[addr] = self.round_shares.get(addr, 0) + n
        self.save()

    # -- payouts ---------------------------------------------------------------
    def due_payouts(self, chain) -> list:
        """Send matured credits. Returns list of txid_hex sent."""
        height = chain.height
        sent = []
        for addr, entries in list(self.credits.items()):
            keep = []
            for e in entries:
                if e["vest"] > height:
                    keep.append(e)
                    continue
                if e["sats"] < 546:    # dust — nothing to send
                    self.paid_total += e["sats"]
                    continue
                try:
                    tx = self.node.wallet.create_transaction(
                        chain, [(addr, e["sats"])], fee_rate=1)
                    self.node.submit_tx(tx)
                    self.paid_total += e["sats"]
                    sent.append(tx.txid_hex())
                except Exception:
                    keep.append(e)      # insufficient funds etc — retry later
            self.credits[addr] = keep
            if not keep:
                del self.credits[addr]
        if sent:
            self.save()
        return sent

    def prune(self):
        """Drop empty credit entries."""
        self.credits = {a: v for a, v in self.credits.items() if v}

    # -- info ------------------------------------------------------------------
    def info(self, address: str | None = None) -> dict:
        h = self.node.chain.height
        entries = ([(address, self.credits.get(address, []))]
                   if address else list(self.credits.items()))
        pending = vested = 0
        for _, ents in entries:
            for e in ents:
                pending += e["sats"]
                if e["vest"] <= h:
                    vested += e["sats"]
        return {
            "payout_address": self.payout,
            "round_shares_total": sum(self.round_shares.values()),
            "miners_in_round": len(self.round_shares),
            "pending_sats": pending,
            "pending_alpha": pending / 1e8,
            "vested_sats": vested,
            "vested_alpha": vested / 1e8,
            "paid_total_sats": self.paid_total,
            "share_mult": POOL_SHARE_MULT,
        }
