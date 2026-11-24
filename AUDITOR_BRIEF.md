# Alpha Blockchain — Security Audit Engagement Brief

**Prepared:** 2026-11-24 · **Codebase:** `alpha-blockchain` (private repo,
local git `master`, HEAD `5d94db6`) · **Language:** Python 3.12+

> This brief is for prospective security auditors. It describes scope,
> architecture, prior testing, and known limitations honestly. **No
> audit has been performed yet — mainnet launch is blocked until one
> completes.**

---

## 1. What Alpha is

A hybrid **PoW + PoS** blockchain:

- **PoW** (SHA256d, Bitcoin-style difficulty retarget) produces all blocks.
- **PoS** is a *finality layer*: bonded validators attest to checkpoint
  blocks; ≥2/3 of eligible bonded stake finalizes them, and finalized
  checkpoints cannot be reorged (`finality_guard`).
- Exact supply cap: **21,000,000 ALPHA** (consensus-enforced, including
  fee-burn-aware issuance truncation).
- Full node (`alphad`), JSON-RPC, P2P, stratum mining server, explorer
  web UI, HD wallet with optional AES encryption, token/DEX/AMM layers.

Intended launch sequence: public **testnet** (live) → audit → mainnet.

## 2. Audit scope (priority order)

### Tier 1 — consensus-critical
| File | Why |
|---|---|
| `alpha/blockchain.py` | `_connect_block` (3-phase: resolve → parallel script-verify → accounting), reorg/`_activate`, difficulty, coinbase/subsidy/fee checks, supply cap, witness commitment, bond-seizure rule, reward-claim rule (`_check_pos_claims`), `finality_guard` |
| `alpha/block.py`, `alpha/transaction.py` | serialization, txid/wtxid, sighash (legacy/segwit/taproot) |
| `alpha/script.py` | script interpreter: P2PKH/P2WPKH/P2SH/multisig/CLTV/CSV/OP_RETURN, sigops accounting |
| `alpha/pos.py` | PosDB: registry, POSBOND positions, attestations, 2/3 quorum, committee sampling, delegation, slashing, reward claims (OP_CLAIM), key rotation (OP_ROTATE), journal/undo, `pos.json` persistence |
| `alpha/constants.py` | all network params, emission schedule, `last_issuance_height` |

### Tier 2 — crypto & wallet
- `alpha/crypto.py` — secp256k1; `cryptography`-backed verify path +
  **pure-Python fallback still present** (mainnet plan: audited-backend-only)
- `alpha/schnorr.py`, `alpha/aes.py` — taproot sighash, wallet encryption
- `alpha/wallet.py`, `alpha/psbt.py`, `website/assets/wallet-*.js` —
  key generation, encryption, signing, browser wallet

### Tier 3 — network / API / mining
- `alpha/net.py`, `alpha/node.py` — P2P framing, peer limits, banning,
  self-connect rejection
- `alpha/mempool.py` — acceptance policy: RBF, 25/25/101kWU package
  limits, 50k cap + lowest-feerate ancestor-safe eviction
- `alpha/rpc.py` — cookie auth (fail-closed), method ACL tiers,
  `--no-sensitive-rpc`
- `alpha/stratum.py`, `alpha/pool.py` — share verification, payouts,
  persistence

## 3. Economics & parameters under review

- Subsidy 10 ALPHA/block, 120 s target, halving every 1,051,200 blocks,
  hard cap via `last_issuance_height` truncation.
- PoS: `pos_checkpoint_interval`, `pos_min_bond`, `pos_finality_window`,
  `pos_unbonding_delay`, committee sampling (`pos_committee_size`, OFF),
  reward split 5% subsidy + 20% fees to `validator_pool_spk`.
- Networks: `MAINNET` (PoS disabled), `TESTNET` (PoS live, pool spk
  set), `REGTEST`.

## 4. Prior testing (evidence, not a substitute for audit)

Raw command output for all of the below is in `AUDIT_EVIDENCE.md`,
captured at the pinned baseline tag `audit-baseline-2026-11-25`.
Outreach workflow + firm shortlist: `AUDITOR_OUTREACH.md`.

- **121 unit/integration tests** — `python -m unittest discover -s tests`
  (consensus, reorg, adversarial mutations, PoS incl. claims/rotation,
  pool, wallet encryption, mempool cap/eviction/package limits).
- **Fuzzing** — `tools/fuzz.py`: 100k iterations × 4 surfaces
  (deserializers, script engine, PoS payloads, P2P framing) — clean.
- **Adversarial suite** — `tests/test_adversarial.py`: overpaid coinbase,
  bad PoW, MTP violations, dup txid, double-spend, immature coinbase,
  BIP34, negative outputs, supply-cap, supply-tracking.
- **Benchmarks** — `tools/bench.py`, `PERFORMANCE_BENCHMARK_REPORT.md`
  (real measurements; ~628 ECDSA verify/s, ~881 sign/s, ~1,264 mempool
  accepts/s, ~2,900 regtest blocks/s).
- **Live testnet** — `68.178.163.58:20333` (P2P), `:20335` (stratum),
  RPC localhost-only; systemd-managed; backup/restore drill passed.

## 5. Known limitations (disclosed honestly)

1. PoS finalizes checkpoints only — **PoW produces all blocks**.
2. Bond seizure pays pool at bond *unlock* (CLTV delay); **instant
   seizure is impossible** under bare-CLTV bond scripts.
3. Reward claims (OP_CLAIM) are pool-funded/audited on-chain, but pool
   UTXO is plain P2PKH → **pool key co-signs claims** (not trustless).
4. Committee sampling implemented but **OFF** on all networks.
5. **Custom-crypto fallbacks remain** (secp256k1 verify, AES) — mainnet
   requires audited-backend-only mode.
6. Long-range recovery: policy specified (`AUDIT_READINESS.md §LRP`) —
   genesis sync trustless; snapshot sync needs checkpoint verification.
7. No unbonding-withdrawal queue beyond CLTV expiry.
8. P2P eclipse/Sybil resistance partial (rate limits + bans; no AS-map).

## 6. Environments

- **Testnet (live):** `68.178.163.58` — P2P `:20333`, stratum `:20335`,
  RPC `127.0.0.1:20332` (localhost only, cookie auth). Genesis
  `088144a2…`. Testnet has real PoW — external hash power via stratum.
- **Regtest:** trivial PoW, full PoS exercised in tests.
- **Mainnet:** params defined, **launch blocked pending this audit**;
  `validator_pool_spk` undecided.

## 7. Access & reproduction

```bash
git clone <repo> && cd alpha-blockchain
pip install -r requirements.txt        # cryptography==50.0.2 only
python -m unittest discover -s tests   # 121 tests, ~50 s
python tools/fuzz.py --iters 20000     # fuzz smoke
python alphad.py --chain regtest --datadir ./data-audit --rpcport 18499
```

Entry points: `alphad.py` → `alpha/node.py` (P2P, hooks) →
`alpha/blockchain.py` (consensus) + `alpha/pos.py` (PoS) +
`alpha/rpc.py` (API) + `alphaweb.py` (explorer).

## 8. Deliverables requested

1. Findings report (severity-ranked, with reproduction).
2. Consensus/cryptoeconomic review of PoS finality, slashing,
   reward-claim, and rotation paths.
3. Sign-off or conditions for mainnet launch.

## 9. Contacts / handling

- Secrets rotation is a known pending ops task — **no live secrets are
  in the repo**; VPS credentials were shared out-of-band and must be
  rotated before public announcement.
- Source access: private repo, grant read access to auditor.
- Questions: project maintainer (via repo owner).
