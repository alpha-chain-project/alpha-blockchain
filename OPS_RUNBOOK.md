# Ops Runbook — Alpha Blockchain

## Local testnet deployment (verified 2026-11-25)

Two-node local testnet was deployed and verified:

```bash
python alphad.py --chain test --datadir ./data-test --nobootstrap   # p2p :18333 rpc :18332
python alphad.py --chain test --datadir ./data-test2 --port 18334 --rpcport 18342 --nobootstrap
```

Verified live:

- `getblockchaininfo`: chain=test, genesis `088144a2…`, cookie RPC auth OK
- `getnewaddress`/`getwalletinfo`: wallet auto-created, bech32 `alphat1…` addresses
- P2P: LAN auto-discovery connected both nodes; `getpeerinfo` shows
  handshake=true both directions, subver `/Alpha:0.1.0/`
- `posinfo`: PoS enabled on testnet (checkpoint_interval=100,
  min_bond=100 ALPHA, unbonding=100 blocks, pool spk live)
- Backup/restore drill on `data-test`: datadir copied while stopped,
  restarted on restored dir → identical genesis/height, PoS state loads

**Honest limitation — block production:** testnet PoW is real
(`pow_limit_bits=0x1D00FFFF`, ~4.3e9 expected hashes/block). Pure-Python
miner measures ~0.28 MH/s → ~4 h/block CPU-only. Production hashing
must come from external miners via `--stratum` (vardiff + share
verification implemented) or GPU/ASIC ports. Regtest remains the
functional-test network.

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
- Reward accounting is on-chain (Phase 6e): pool inflow per finalized
  checkpoint is journaled and distributed pro-rata to attesting
  validators in `pos.json`. Actual payout transactions remain an ops
  process (Phase 6f: on-chain claims).

## Monitoring

Poll these RPC methods (cookie auth):

- `getblockchaininfo` — height advancing at target spacing; on testnet
  expect stalls until external hash power connects via stratum
- `posinfo` — finalized checkpoint tip, `pool_inflow_sats`,
  `rewards_total_sats`, `inactive_validators`, `slashed`
- `getmempoolinfo`, `getpeerinfo`/`getconnectioncount` — mempool + peers
- disk usage of `blocks.dat`; `wallet.json`/`pos.json` backup freshness

## Incident response (draft)

1. Consensus bug suspected → stop node, preserve datadir, do NOT delete.
2. Key compromise → rotate cookie (delete `.cookie`, restart), sweep
   wallet funds to fresh keys.
3. Chain split → check finalized checkpoints (`posfinality`); nodes must
   not reorg below finalized height (enforced by `finality_guard`).
