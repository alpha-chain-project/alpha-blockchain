# Ops Runbook — Alpha Blockchain (draft, pre-testnet)

## Secrets rotation (REQUIRED before any public deploy)

Local files containing live secrets — **rotate, then remove**:

| File | Secret | Action |
|---|---|---|
| `_vps.py` | VPS SSH password | change VPS password; move creds to env/secret manager; delete file |
| `community_main.json` | 5 member WIF keys + 3-of-5 redeem script | sweep funds to new keys; regenerate; delete file |
| `data-*/​.cookie`, `stratum.secret` | RPC cookie / stratum auth | auto-managed; never commit |
| `.tmp_wallets/` | test wallet JSONs | inspect; delete if unused |

Rule: `git status` must never show these — verify `.gitignore` covers them
(they are currently ignored; keep it that way).

## Node operations

```bash
# regtest dev node
python alphad.py --chain regtest --datadir ./data-regtest --rpcport 18443

# hardened RPC (no key-export/generate methods)
python alphad.py --chain test --datadir ./data-test --no-sensitive-rpc

# with stratum mining
python alphad.py --chain regtest --stratum --strataport 8335
```

- RPC auth = `.cookie` in datadir (auto-generated). `alphaweb` reads it
  automatically. Never expose RPC port publicly without a reverse proxy
  + auth.
- Stratum requires `ALPHA_STRATUM_SECRET` env or `<datadir>/stratum.secret`.

## Backup / restore

- Critical state: `<datadir>/blocks.dat`, `wallet.json`,
  `pool_state.json`, `pos.json`, `.cookie`, `stratum.secret`.
- Backup = file copy while node stopped (or `cp` of small JSONs live;
  blocks.dat is append-only — safe to copy live, tail may truncate).
- **Drill verified 2026-11-25**: mined 105 regtest blocks to a temp
  datadir, copied the dir, reloaded via `Blockchain(data_dir=...)` —
  height, total_supply and UTXO count all matched exactly.

## Validator pool (testnet)

- `TESTNET.validator_pool_spk` is set — every testnet coinbase must pay
  5% subsidy + 20% fees to it (consensus-enforced).
- Pool key WIF: `testnet_pool.key` (gitignored, TESTNET ONLY — rotate
  before mainnet; a fresh mainnet pool keypair must be generated at
  launch and its spk set in MAINNET params).
- Distribution to validators is an ops process for now: sweep pool UTXOs
  per the published allocation policy. On-chain distribution is Phase 6e.

## Monitoring (TODO Phase 14)

- `getblockchaininfo` height advancing at ~120 s/block (mainnet params)
- `posinfo` finalized tip advancing each checkpoint interval
- disk usage of blocks.dat; mempool size (`getmempoolinfo`)
- peer count (`getpeerinfo`/`getconnectioncount`)

## Incident response (draft)

1. Consensus bug suspected → stop node, preserve datadir, do NOT delete.
2. Key compromise → rotate cookie (delete `.cookie`, restart), sweep
   wallet funds to fresh keys.
3. Chain split → check finalized checkpoints (`posfinality`); nodes must
   not reorg below finalized height (enforced by `finality_guard`).
