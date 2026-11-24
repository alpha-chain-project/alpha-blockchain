# Audit Readiness — Alpha Blockchain (Phase 15 prep)

**Status: NOT audited.** This document scopes what an independent auditor
should review. No security audit has been performed; nothing here claims
otherwise. Mainnet launch remains blocked until a real audit completes.

## Scope for external audit

### Consensus-critical (highest priority)
- `alpha/blockchain.py` — `_connect_block`, `_disconnect_block`, reorg
  (`_activate`/`_find_fork`), difficulty retarget, coinbase/subsidy/fee
  checks, supply cap, witness commitment, **bond-seizure rule**,
  `finality_guard` integration.
- `alpha/block.py`, `alpha/transaction.py`, `alpha/script.py` — serialization,
  sighash (legacy + segwit + taproot paths), script interpreter (incl.
  CLTV/CSV), merkle/witness commitments.
- `alpha/pos.py` — validator registry, POSBOND positions, attestations,
  quorum/finality, committee sampling, delegation, equivocation
  slashing, reward claims (OP_CLAIM), key rotation (OP_ROTATE),
  journal/undo correctness, `pool_share`, `bond_pkh` inheritance.
- `alpha/constants.py` — all network params, emission schedule,
  `last_issuance_height` truncation.

### Crypto
- `alpha/crypto.py` — secp256k1 ops; `cryptography`-backed verify path +
  fallback. **Custom ECDSA verify fallback still needs audit** — plan is
  to require the audited backend and remove fallback before mainnet.
- `alpha/schnorr.py`, `alpha/aes.py` — taproot sighash, wallet encryption.

### Network / API
- `alpha/net.py`, `alpha/node.py` — P2P framing, peer limits, banning,
  message handling, self-connect rejection.
- `alpha/mempool.py` — acceptance policy: RBF, package limits
  (25 ancestors/descendants, 101k WU), 50k capacity + lowest-feerate
  ancestor-safe eviction.
- `alpha/rpc.py` — auth (fail-closed), method ACL, cookie handling.
- `alpha/stratum.py`, `alpha/pool.py` — share verification, payouts,
  persistence.

### Wallet / keys
- `alpha/wallet.py`, `alpha/psbt.py`, `website/assets/wallet-*.js` —
  key generation, encryption, signing, browser wallet.

## Known limitations to disclose to auditors

1. PoS is a finality layer, not PoS block production — PoW mines all
   blocks; validators only checkpoint-finalize.
2. Bond seizure pays the pool at bond *unlock* (CLTV delay), not
   instantly — instant seizure needs a script-level slash flag (6e).
3. Reward claims are on-chain (OP_CLAIM): pool-funded, signature- and
   balance-checked, journaled for reorg. Honest limit: the pool UTXO is
   plain P2PKH so the pool key co-signs claims — distribution is atomic
   and auditable, not fully trustless (no covenant script exists).
4. Committee sampling exists (`pos_committee_size`) but is OFF on all
   networks; quorum math with committees needs adversarial review.
5. Custom-crypto fallbacks (secp256k1 verify, AES) remain as backup —
   audited-library-only mode is the mainnet requirement.
6. Long-range recovery — policy now SPECIFIED (see §LRP below); fresh
   nodes must not trust pos.json snapshots without checkpoint
   verification.
7. Delegation and key rotation (OP_ROTATE) are implemented; an
   unbonding-withdrawal queue beyond CLTV expiry is NOT implemented.
8. P2P eclipse/Sybil resistance is partial (rate limits + bans, no
   AS-map or peer diversity scoring yet).

## §LRP — Long-range recovery policy (specified)

Threat: an attacker feeds a fresh node an alternate chain with forged
finalized checkpoints, then the node rejects the honest chain.

Rules for node operators and implementers:

1. **Full sync from genesis is the only trustless path.** PoW + script
   validation makes forged history computationally infeasible; PoS
   finality on top only strengthens it.
2. **Snapshot/bootstrap sync** (`BOOTSTRAP_URL`, datadir copy) is a
   *trusted-source* convenience, NOT trustless. After loading a
   snapshot the node MUST verify `pos.json` finalized checkpoints
   against at least two independent peers (`posfinality` /
   `getblockchaininfo` comparison) before relying on finality for
   wallet or exchange decisions.
3. `pos.json` is journaled state, not consensus — it is rebuilt by
   replaying blocks on startup. A tampered pos.json cannot create
   invalid blocks; worst case it misleads local reporting until the
   next finalized checkpoint corrects it.
4. Exchanges/custodians SHOULD wait for N confirmations AND require
   the checkpoint to appear in finalized set from ≥2 peers before
   crediting deposits.
5. Hardcoded checkpoint lists (Bitcoin-style) are a future hardening
   option if snapshot sync becomes the default path.

## Test inventory (all passing — 120 tests, 1 skip)

- `test_consensus.py` — subsidy/issuance/retarget/multisig/money rules
- `test_reorg.py` — UTXO reorg correctness, exact 21M emission
- `test_adversarial.py` — mutated blocks: overpay, bad PoW, timestamps,
  dup txid, double-spend, immature coinbase, BIP34, negative outputs,
  supply cap, supply tracking
- `test_pos.py` — registry, bonds (POSBOND), votes, quorum, finality
  guard, equivocation, committed votes + reorg-void, committee,
  delegation, bond seizure (owner/thief/pool/pre-post slash, mixed
  spends), reward split enforcement, confiscation accounting,
  reward claims (valid/exceeds/unfunded/wrong-dest/bad-sig/slashed/
  reorg-restore), key rotation (weight/rewards/delegation transfer,
  bad-sig/existing/slashed rejection, reorg restore)
- `test_pool.py`, `test_wallet_encryption.py`, others — pool shares,
  wallet crypto round-trips

## Pre-audit checklist

- [ ] Secrets rotated (`_vps.py`, `community_main.json`, `.tmp_wallets/`,
      VPS SSH password — all user actions, still pending)
- [x] `testnet_pool.key` gitignored (`*.key` in .gitignore; file never committed)
- [x] Testnet deployed with `validator_pool_spk` active — VPS node live
      at `68.178.163.58:20333` (P2P) + stratum `:20335`, systemd-managed
- [x] Reproducible build / pinned deps — `requirements.txt` pins
      `cryptography==50.0.2` (only runtime dep; stdlib otherwise)
- [x] Fuzzing pass — `tools/fuzz.py`: 100k iters × 4 surfaces (tx/block
      deserializers, script engine, PoS payloads, P2P framing), clean
- [x] Adversarial consensus suite — `tests/test_adversarial.py` (11 cases)
- [x] Performance baseline — `tools/bench.py` +
      `PERFORMANCE_BENCHMARK_REPORT.md` (real measurements only)

## Auditor quickstart

```bash
pip install -r requirements.txt   # cryptography==50.0.2 (only dep)
python -m unittest discover -s tests   # 120 tests, ~45 s
python tools/fuzz.py --iters 20000     # quick fuzz smoke
python tools/bench.py                  # perf baseline
python alphad.py --chain regtest --datadir ./data-audit --rpcport 18499
```

Key entry points: `alphad.py` (daemon), `alpha/node.py` (P2P+hooks),
`alpha/rpc.py` (JSON-RPC), `alphaweb.py` (explorer UI). Consensus
rules live in `alpha/blockchain.py::_connect_block` (3-phase:
resolve → parallel script-verify → accounting) with PoS hooks in
`alpha/pos.py::PosDB.apply_block` (journaled, reorg-safe).
