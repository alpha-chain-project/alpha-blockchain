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
  quorum/finality, committee sampling, equivocation slashing,
  journal/undo correctness, `pool_share`.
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
6. Long-range attack / checkpoint-sync policy for fresh nodes is
   unspecified.
7. Delegation is implemented (delegate gets weight + slash risk,
   funder keeps funds); validator key rotation and an unbonding-
   withdrawal queue beyond CLTV expiry are NOT implemented.
8. P2P eclipse/Sybil resistance is partial (rate limits + bans, no
   AS-map or peer diversity scoring yet).

## Test inventory (all passing — 97 tests, 1 skip)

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
  reorg-restore)
- `test_pool.py`, `test_wallet_encryption.py`, others — pool shares,
  wallet crypto round-trips

## Pre-audit checklist (must be true before engaging auditor)

- [ ] Secrets rotated (`_vps.py`, `community_main.json`, `.tmp_wallets/`)
- [ ] `testnet_pool.key` confirmed gitignored (done: `*.key` in .gitignore)
- [ ] Testnet deployed with `validator_pool_spk` active (params set;
      deploy pending)
- [ ] Reproducible build / pinned deps documented
- [ ] Fuzzing pass on script interpreter + P2P framing (not yet done)
