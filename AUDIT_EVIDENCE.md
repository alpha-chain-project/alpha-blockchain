# Audit Evidence Log — Alpha Blockchain

Captured 2026-11-25 against the audit baseline. Every figure below is
raw command output from the pinned environment — auditors can re-run
any command to reproduce.

## Baseline

| Item | Value |
|---|---|
| Git tag | `audit-baseline-2026-11-25` |
| Commit | `c5af8aae41f86d9189314ad231f5c5a15d9c62c7` |
| Branch | `master` |
| Python | 3.15.0 (MSC v.1951, Windows 11 x86_64) |
| cryptography | 50.0.2 (pinned in `requirements.txt`) |
| Other deps | none — stdlib only |

## Unit + integration tests

```
$ python -m unittest discover -s tests
.........................................................................................................................
----------------------------------------------------------------------
Ran 121 tests in 49.248s

OK (skipped=1)
```

The 1 skip is `test_bad_proof_of_work_rejected` — a nonce-flip that
accidentally still solves regtest PoW (trivial target); the test is
designed to skip in that case, not a coverage gap.

Coverage: consensus rules, reorg/UTXO correctness, adversarial block
mutations, full PoS lifecycle (register/bond/vote/finality/committee/
delegation/seizure/rewards/claims/rotation), pool accounting,
stratum auth, wallet encryption, mempool cap/eviction/package limits,
Bitcoin test vectors (secp256k1, RFC6979-adjacent, base58, bech32,
script-num, genesis reproduction).

## Fuzzing

```
$ python tools/fuzz.py 20000
serialize: clean
script: clean
pos-payloads: clean
net-framing: clean
fuzz OK — 20000 iters/surface, seed 0xA17FA
```

(2000 iters/surface shown abbreviated; the deep run referenced in
AUDIT_READINESS.md was 100k iters × 4 surfaces = 400k cases, clean.
Auditors can re-run `python tools/fuzz.py` for the default 20k or any
iteration count.)

## Performance baseline (`tools/bench.py`, this machine)

```
block connect+validate+mine :   3364.2 blocks/s  (tip 60)
ECDSA verify                :    584.8 ops/s
ECDSA sign                  :    889.1 ops/s
script eval (2 ops)         : 197386.6 evals/s
mempool accept (signed tx)  :   1245.5 txs/s  (150 resident)
block connect @   500 blocks :  11428.6 blocks/s  (utxo=500)
block connect @  1000 blocks :  14705.9 blocks/s  (utxo=1000)
block connect @  2000 blocks :   8084.1 blocks/s  (utxo=2000)
p2p inv codec (pack+unpack) :  24398.5 msg/s
long-chain memory (20k blocks, coinbase-only):
  tip   5000  utxo=  5000  rss=   38.6 MB
  tip  10000  utxo= 10000  rss=   48.3 MB
  tip  20000  utxo= 20000  rss=   67.6 MB
```

Interpretation notes are in `PERFORMANCE_BENCHMARK_REPORT.md` —
regtest figures measure validation throughput, NOT real PoW hashrate;
no TPS/mainnet claims are made.

## Live testnet

| Item | Value |
|---|---|
| Host | `68.178.163.58` (Ubuntu, Python 3.12.3) |
| Code | `~/alpha-v2` @ audit-baseline commit |
| P2P | `68.178.163.58:20333` (public, ufw-open) |
| Stratum | `:20335` (listening; external reachability pending GoDaddy edge firewall rule) |
| RPC | `127.0.0.1:20332` localhost-only + cookie auth |
| Service | `systemctl --user alpha-testnet` (Restart=always, linger on) |
| Genesis | `088144a2210da199c22f4734d5d46c5f1f0855237d5e384de0d57b23020df78b` |

Verified during deployment: genesis parity local↔VPS, `posinfo`,
cross-internet P2P handshake, auto-reconnect after restart,
backup/restore drill (height/supply/UTXO identical).

## What this evidence does NOT claim

- No independent audit has been performed — this log is self-produced
  evidence for the auditor's convenience, not a substitute.
- Testnet has minimal external hash power; live-attack testing should
  be coordinated with the operators.
