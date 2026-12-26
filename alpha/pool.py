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
      "paid_total": int,
      "journal": {...},               # reorg reversal data
      "payouts": [...],               # successful payout tx history
      "last_payout_error": str|null,
      "last_payout_time": int|null
    }

Credits vest at find_height + COINBASE_MATURITY (the reward itself is a
coinbase output, so it cannot be spent before maturity — same rule as
Bitcoin). A maintainer thread pays out matured credits automatically.
"""

import json
import os
import threading
import time

from . import constants

# Pool share target = block target * POOL_SHARE_MULT  (easier => more shares)
# ~1e6 gives a typical ~300 kH/s browser miner a share every ~10-30s at
# current difficulty — visible decimal earnings without enabling spam
# (every share is still hash-verified server-side).
POOL_SHARE_MULT = 1_000_000
# Don't let the share target get trivially easy on low-difficulty chains
_POOL_TARGET_CAP = 1 << 255
# P2WPKH dust threshold. Matured credits below this stay on the books
# until they accumulate into a spendable output.
DUST_SATS = 546
# Optional operator secret for unattended payouts. Never logged.
_PASSPHRASE_ENV = "ALPHA_POOL_WALLET_PASSPHRASE"
_UNLOCK_SECONDS = 180


class Pool:
    def __init__(self, node, data_dir: str | None = None):
        self.node = node
        self.path = (os.path.join(data_dir, "pool_state.json")
                     if data_dir else None)
        self.log_path = (os.path.join(data_dir, "pool_payouts.log")
                         if data_dir else None)
        self.payout = None
        self.round_shares: dict = {}
        self.credits: dict = {}          # addr -> [{"sats","vest"}]
        self.paid_total = 0
        # reorg safety: height -> {"shares": {...}, "credits": [(addr,sats,vest)]}
        # credited by on_block(); reversed by unapply_block() on disconnect
        self.journal: dict = {}
        self.payouts: list = []
        self.last_payout_error = None
        self.last_payout_time = None
        self._pay_lock = threading.Lock()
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
            raw_journal = d.get("journal") or {}
            self.journal = {int(k): v for k, v in raw_journal.items()}
            self.payouts = d.get("payouts") or []
            self.last_payout_error = d.get("last_payout_error")
            self.last_payout_time = d.get("last_payout_time")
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
                           "paid_total": self.paid_total,
                           "journal": self.journal,
                           "payouts": self.payouts[-500:],
                           "last_payout_error": self.last_payout_error,
                           "last_payout_time": self.last_payout_time}, f)
            os.replace(tmp, self.path)
        except Exception:
            pass

    def _log(self, message: str):
        line = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()) + " " + message
        print("pool: " + message, flush=True)
        if not self.log_path:
            return
        try:
            with open(self.log_path, "a") as f:
                f.write(line + "\n")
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
        from . import minerlock
        params = getattr(getattr(self.node, "chain", None), "params", None)
        if params is not None and minerlock.active(params, height):
            # Pool coinbase stays locked for six months, so credits wait too.
            vest = height + minerlock.lock_blocks(params)
        else:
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
    def _wallet_locked(self) -> bool:
        wallet = getattr(self.node, "wallet", None)
        if wallet is None:
            return True
        try:
            return bool(wallet.is_encrypted() and wallet.is_locked())
        except Exception:
            return True

    def _unlock_for_payout(self) -> bool:
        """Unlock from the operator env var when the wallet is locked.

        Returns True if this call unlocked the wallet and must relock it.
        """
        wallet = self.node.wallet
        if not self._wallet_locked():
            return False
        passphrase = os.environ.get(_PASSPHRASE_ENV, "")
        if not passphrase:
            raise RuntimeError("wallet locked")
        wallet.unlock(passphrase, _UNLOCK_SECONDS)
        return True

    def due_payouts(self, chain) -> list:
        """Send matured credits. Returns list of txid_hex sent.

        Matured credits for the same miner are batched into one payment.
        A locked wallet leaves every credit in place and records the error
        so the operator can see why users have not been paid.
        """
        with self._pay_lock:
            return self._due_payouts(chain)

    def _due_payouts(self, chain) -> list:
        height = chain.height
        sent = []
        unlocked_here = False
        try:
            unlocked_here = self._unlock_for_payout()
        except Exception as e:
            self.last_payout_error = str(e)[:200]
            self.save()
            if self.credits:
                self._log("payout skipped: " + self.last_payout_error)
            return []

        try:
            # One transaction for every matured miner. A second transaction
            # in the same call would try to spend the same confirmed coins
            # again, because change is not confirmed yet.
            batch = []
            for addr, entries in list(self.credits.items()):
                matured = [e for e in entries if e["vest"] <= height]
                waiting = [e for e in entries if e["vest"] > height]
                total = sum(int(e["sats"]) for e in matured)
                if total <= 0:
                    continue
                if total < DUST_SATS:
                    self.credits[addr] = matured + waiting
                    continue
                batch.append((addr, total, waiting))
            if not batch:
                return sent
            kwargs = {"fee_rate": 1}
            from . import minerlock
            from . import script as _script
            pay_height = height + 1
            outputs = [(addr, total) for addr, total, _waiting in batch]
            params = getattr(chain, "params", None)
            if params is not None and minerlock.active(params, pay_height):
                unlock = minerlock.unlock_height(pay_height, chain.params) + 12
                locked = []
                for addr, total, _waiting in batch:
                    pkh = minerlock.owner_from_payout_script(
                        _script.script_for_address(addr, chain.params))
                    if pkh is None:
                        raise ValueError("pool payout address cannot be locked")
                    locked.append((minerlock.lock_spk(unlock, pkh), total))
                locked.append((
                    _script.script_op_return(minerlock.payout_payload(unlock)),
                    0))
                outputs = locked
                if self.payout:
                    pool_pkh = minerlock.owner_from_payout_script(
                        _script.script_for_address(self.payout, chain.params))
                    if pool_pkh is None:
                        raise ValueError("pool change address cannot be locked")
                    kwargs["change_script"] = minerlock.custody_spk(
                        unlock, pool_pkh)
            elif self.payout:
                kwargs["change_address"] = self.payout
            try:
                tx = self.node.wallet.create_transaction(
                    chain, outputs, **kwargs)
                self.node.submit_tx(tx)
            except Exception as e:
                self.last_payout_error = str(e)[:200]
                self._log("payout failed: " + self.last_payout_error)
                self.save()
                return []
            txid = tx.txid_hex()
            now = int(time.time())
            for addr, total, waiting in batch:
                self.paid_total += total
                self.payouts.append({
                    "time": now,
                    "height": height,
                    "address": addr,
                    "sats": total,
                    "txid": txid,
                })
                if waiting:
                    self.credits[addr] = waiting
                else:
                    self.credits.pop(addr, None)
                self._log(
                    f"paid {total / 1e8:.8f} ALPHA to {addr} txid={txid}")
            sent.append(txid)
            self.last_payout_error = None
            self.last_payout_time = now
            self.save()
            return sent
        finally:
            if unlocked_here:
                try:
                    self.node.wallet.lock()
                except Exception:
                    pass

    def prune(self):
        """Drop empty credit entries."""
        self.credits = {a: v for a, v in self.credits.items() if v}

    # -- info ------------------------------------------------------------------
    def info(self, address: str | None = None) -> dict:
        h = self.node.chain.height
        entries = ([(address, self.credits.get(address, []))]
                   if address else list(self.credits.items()))
        pending = vested = 0
        miners_owed = 0
        for addr, ents in entries:
            if ents:
                miners_owed += 1
            for e in ents:
                pending += e["sats"]
                if e["vest"] <= h:
                    vested += e["sats"]
        locked = self._wallet_locked()
        return {
            "payout_address": self.payout,
            "round_shares_total": sum(self.round_shares.values()),
            "miners_in_round": len(self.round_shares),
            "pending_sats": pending,
            "pending_alpha": pending / 1e8,
            "vested_sats": vested,
            "vested_alpha": vested / 1e8,
            "paid_total_sats": self.paid_total,
            "paid_total_alpha": self.paid_total / 1e8,
            "share_mult": POOL_SHARE_MULT,
            "maturity_blocks": constants.COINBASE_MATURITY,
            "miners_owed": miners_owed if address is None else (1 if pending else 0),
            "wallet_locked": locked,
            "payout_ready": (not locked) and vested >= DUST_SATS,
            "last_payout_error": self.last_payout_error,
            "last_payout_time": self.last_payout_time,
            "recent_payouts": list(self.payouts[-10:]),
        }
