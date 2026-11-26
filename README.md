# Alpha Blockchain

A security-first hybrid **Proof-of-Work + Proof-of-Stake** blockchain written
in pure Python — UTXO model, SHA-256d mining, Script engine, SegWit/Taproot
support, token/DEX/payments layers, and a full web stack (node, explorer,
wallet, REST + JSON-RPC APIs).

**Exactly 21,000,000 ALPHA — ever.** Emission, subsidy, halving and the supply
cap are enforced by consensus on every block.

> **Status: pre-launch.** Mainnet is not live yet — it launches only after the
> independent security audit (Phase 15). Test networks (testnet/regtest) are
> public for development. See `DEVELOPMENT_ROADMAP.md` for honest per-phase
> status.

## Run from source

```bash
pip install -r requirements.txt     # cryptography (audited crypto backend)

# local regtest chain (trivial PoW, for development)
python alphad.py --chain regtest --datadir ./data --rpcport 18443 --port 18444

# CLI (like bitcoin-cli)
python alpha_cli.py getnewaddress bech32
python alpha_cli.py generatetoaddress 101 <address>
python alpha_cli.py getbalance
python alpha_cli.py sendtoaddress <address> 1.5
python alpha_cli.py getblockchaininfo

# public testnet node
python alphad.py --chain test --datadir ./data-test --rpcport 20332 --port 20333
```

Networks: `--chain main` (mainnet params — do not use pre-launch),
`--chain test` (public testnet), `--chain regtest` (instant-difficulty local
chain). RPC uses bitcoind-style `.cookie` auth and fails closed.

## Mining

```bash
python mine_alpha.py --address alpha1… --threads 8     # solo miner
python pool_miner.py --address alpha1…                  # getwork pool miner
python stratum_miner.py --address alpha1… --pool        # stratum (solo or pool shares)
```

The node also exposes `getwork`/`submitwork`, `getblocktemplate` (with
`longpoll`), and `submitblock` JSON-RPC for external miners. Browser mining is
available on the mining page (regtest/testnet).

## Repository layout

```
alpha/            core node: chain, mempool, miner, wallet, net, rpc, pos,
                  stratum, pool, txindex, addrman + product modules
                  (tokens, dex, amm, escrow, staking, payments, identity,
                  web3, ai, enterprise, market)
alphad.py         daemon entry point
alpha_cli.py      CLI client
alphaweb.py       website + explorer + public REST API
website/          23-page site: explorer, wallet, mining, API docs, …
tests/            162 tests incl. Bitcoin known-answer vectors + fuzz harness
tools/            benchmarks, fuzzing, emission sim, wallet vectors
mobile/           Expo wallet app
docs/             integration guides, use cases, wallet vectors
brand/            SVG logo system, tokens, renders
pkg/              node+miner bundles for end users
```

## Documentation

- `DEVELOPMENT_ROADMAP.md` — 15-phase plan with honest status
- `CHANGELOG.md` — per-phase change log
- `SECURITY_AUDIT_REPORT.md` — master security index (all component reports)
- `API_SECURITY_REPORT.md` — RPC/REST/stratum security posture
- `AUDIT_READINESS.md` + `AUDITOR_BRIEF.md` — Phase 15 external-audit scope
- `OPS_RUNBOOK.md` — deploy, backup/restore, ops procedures
- `website/api.html` — full public API guide (served with the site)

## Tests

```bash
python -m unittest discover -s tests
```

Includes Bitcoin known-answer vectors (genesis block reproduction, address/
WIF/bech32 vectors), consensus attack tests, reorg tests, pool/stratum tests,
PoS finality/slashing tests, and a deterministic fuzz harness
(`tools/fuzz.py` — 100k iterations × 4 surfaces).

## License

See `LICENSE`.
