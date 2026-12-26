# Alpha Blockchain

A security-first hybrid **Proof-of-Work + Proof-of-Stake** blockchain written
in pure Python — UTXO model, SHA-256d mining, Script engine, SegWit/Taproot
support, token/DEX/payments layers, and a full web stack (node, explorer,
wallet, REST + JSON-RPC APIs).

**Exactly 21,000,000 ALPHA — ever.** Emission, subsidy, halving and the supply
cap are enforced by consensus on every block.

> **Status: mainnet is live** at [alphacoin.network](https://alphacoin.network).
> The public chain is what you use. This repository is the published source.
> Code changes to this repository are made only by the maintainer. Anyone can
> read the code and build their own software against the live chain, the same
> way applications use Bitcoin. The public API is
> `https://alphacoin.network/api` (guide: `website/api.html`).

## Welcome

Questions about the wallet, mining, nodes, validators, or the public API
belong in [GitHub Discussions](https://github.com/alpha-chain-project/alpha-blockchain/discussions).
Official announcements stay on the
[Telegram channel](https://t.me/alpha_blockchain_official).
Never post a seed phrase, private key, wallet password, or WIF.
Pull requests are not merged.

## Use the live chain

- **API.** `https://alphacoin.network/api` — chain data, addresses, and mining work. No repository write access is required.
- **Wallet and browser mining.** [alphacoin.network/wallet.html](https://alphacoin.network/wallet.html) and [alphacoin.network/mining.html](https://alphacoin.network/mining.html).
- **Android app.** [alphacoin.network/downloads/alpha-android.apk](https://alphacoin.network/downloads/alpha-android.apk) — wallet, pool mining, and a Devices tab for monitoring paired Node Agents.
- **Node Agent.** `agent/` — desktop control panel (Windows/macOS/Linux) that runs and monitors the node, miner, validator and web service independently, with a token-authenticated device API the Android app pairs with.
- **Do not open pull requests.** This tree is maintained by one editor. Forks are not merged back.

## Local development

These commands are for the maintainer's own machine. The public network is the live chain above. Other people build applications against the API; they do not run or edit this project.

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

## Node Agent

`agent/` is the Universal Node Agent — one desktop window that manages the
Full Node, Mining Engine, Validator and Website/API modules independently
(start/stop/restart, live metrics, real logs) in two modes:

- **remote** — drives the production VPS systemd services over SSH
- **local** — spawns `alphad.py` / `stratum_miner.py` / validator / `alphaweb.py`
  as local processes with auto-restart

It also serves a token-authenticated HTTP API (`:8787`) that the Android
app's **Devices** tab pairs with to monitor and control the same modules
from a phone. Validator keys always stay on the server.

```bash
cd agent
pip install -r requirements.txt
python alpha_agent.py
```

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
tests/            212 tests incl. Bitcoin known-answer vectors + fuzz harness
tools/            benchmarks, fuzzing, emission sim, wallet vectors
mobile/           Expo wallet app (wallet, mining, device tracker)
agent/            Universal Node Agent: desktop control panel + device API
docs/             integration guides, use cases, wallet vectors
docs/audit/       read-only mainnet audit reports (9 documents)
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

This project uses multiple open-source licenses:

- **Source code** (`alpha/`, `alphad.py`, `alphaweb.py`, `stratum_miner.py`,
  `pool_miner.py`, `mine_alpha.py`, tools and scripts): dual-licensed under
  **MIT** (`LICENSE`) **or** **Apache License 2.0** (`LICENSE-APACHE`) —
  you may choose either license.
- **Documentation and website content** (`README.md`, `website/`,
  `docs/`, whitepaper and other `.md`/`.html` prose): **CC0 1.0 Universal**
  (`LICENSE-CC0`) — public domain dedication.

You may copy, modify, merge, publish, distribute, sublicense, and/or sell
copies of the software under the terms of either the MIT or Apache-2.0
license, at your option.
