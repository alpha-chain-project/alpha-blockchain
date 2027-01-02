# PROJECT_AUDIT.md — ALPHA Blockchain

**Audit date:** 2026-12-16 · **Auditor:** Devin (read-only) · **Chain:** mainnet live
**Repo:** github.com/alpha-chain-project/alpha-blockchain · **Site:** alphacoin.network
**Live state at audit:** height 204,754 · supply 2,047,540 ALPHA · difficulty 25.20 · hashrate ~281 kH/s · peers 2 · mempool 0

Legend: ✅ verified · 🟡 implemented-unverified/partial · 📄 docs-only · ❌ missing · ⚠️ risky

---

## 1. Repository structure (actual, verified)

| Path | Contents | LOC/files |
|---|---|---|
| `alpha/` | 40-module core library | ~16.7k LOC Python |
| `alphad.py` | daemon entry: bootstrap, seeds, stratum flag, prune | 217 |
| `alphaweb.py` | static site + REST API proxy, rate limits, stats cache | 759 |
| `alpha/rpc.py` | 214 JSON-RPC methods, cookie auth, ThreadingHTTPServer | ~3k |
| `alpha/node.py` | peer mgmt, addrman, keepalive, persistent seeds | ~1.5k |
| `alpha/blockchain.py` | UTXO set, chainstate, blocks.dat load/store, reorg | ~1.2k |
| `alpha/block.py`, `transaction.py`, `script.py`, `crypto.py` | serialization, scripts, secp256k1 | ~2k |
| `alpha/constants.py` | ChainParams: MAINNET/TESTNET/REGTEST/PRIVATE + schedules | ~330 |
| `alpha/pos.py` | PoS finality: registry, bonds, votes, claims, rotate, slash | ~1k |
| `alpha/pqc.py` | ML-DSA/SLH-DSA + hybrid ECDSA‖ML-DSA | ~140 |
| `alpha/{tokens,dex,amm,nft,identity,ai,web3,enterprise,escrow,market,staking,descriptors,psbt,atomicswap,filters,merkleproof,bip32,bip39,bech32,base58,aes,schnorr,tor,addrman,mempool,miner,pool,stratum,txindex,wallet,utils}.py` | feature modules | rest |
| `stratum_miner.py` | stratum client (solo+pool, multiprocess, hardened) | ~330 |
| `pool_miner.py` | getwork pool client | — |
| `mine_alpha.py` | solo RPC miner | — |
| `alpha_cli.py`, `alpha_wallet_gen.py`, `multisig_setup.py` | operator/validator tooling | — |
| `website/` | 24 HTML pages + `js/` (miner worker, wallet crypto) + `downloads/` | static |
| `mobile/` | Expo RN 0.74 app: wallet, mining svc, api/bip39/hd/store | Android APK live |
| `tests/` | 19 files, **212 tests**, unittest | green |
| `tools/` | fuzz(100k×4 surfaces), bench, emission_sim, TG bot, pos_claim | — |
| `docs/` | API_VERSIONING, DEX_ARCHITECTURE, EVM_DECISION, MAINNET_POOL, PUBLIC_API_REVIEW, SUPPLY_AUDIT, USECASES, WALLET_INTEGRATION, CODESIGNING | — |
| `bundle-src/` | win/unix launcher scripts + READMEs | — |
| `.github/workflows/` | `release.yml` (raw bins), `release-build.yml` (4-OS bundles) | — |
| `LICENSE` `LICENSE-APACHE` `LICENSE-CC0` | MIT OR Apache-2.0 code, CC0 docs | ✅ |

GitHub org has exactly **one repo** (this one). Dependabot flags 69 vulns (CI/action deps — triage needed, no runtime impact proven).

## 2. Feature classification

### Consensus / chain
| Feature | Status | Evidence |
|---|---|---|
| PoW-v2 (SHA3-256∘SHA256d) | ✅ verified | `pow_v2_height=1`; live block 204754 version=0x60000000 ≥ 0x40000000 |
| 720-block retarget, 4× clamp | ✅ verified | live diff 25.20 moved per rule; retarget math reproduced in audit |
| Height-aware schedules (spacing/resets/limit) | ✅ verified | `constants.py` MAINNET; full-chain replay in tests |
| Exact 21M emission | ✅ verified | `last_issuance_height=10,334,400`; `test_mainnet_total_issuance_exactly_21m` |
| Coinbase maturity 100 | ✅ | constant + tests |
| PoS finality layer | 🟡 code-verified, **not yet active on mainnet** | `pos_enabled=True` but `pos_pool_activation_height=210240` > tip 204,754 — see CONSENSUS_AUDIT |
| PQ signatures (ML-DSA/SLH-DSA/hybrid) | 🟡 implemented, optional dep | `pqc.py`; `pqcrypto` pkg; `pos_require_pq=True` set for mainnet |
| Reorg protection | ✅ | chainwork activation + pos finality guard |

### Networking / mining
| Feature | Status | Evidence |
|---|---|---|
| P2P protocol, addrman, feeler | ✅ | `net.py`, `addrman.py`, tests |
| Outbound-peer resilience (no bans, redial, keepalive) | ✅ verified live | peers=2 stable post-fix |
| Stratum server (:8335, secret, vardiff) | ✅ verified live | poolinfo credits flowing |
| Pool accounting/reorg-safe payouts | ✅ | `pool.py` + `test_pool.py` |
| Browser mining (WebWorker) | ✅ live on site | `website/js/miner*.js`, `/api/minework` |
| Mobile mining (Android bg service) | ✅ APK live | `mobile/src/mineService.js` |
| PC stratum miner | ✅ hardened | `stratum_miner.py` a7cb4f3 |

### Wallet / API / web
| Feature | Status |
|---|---|
| Node wallet (BIP39/BIP32, Argon2id, AES-256-GCM, PQ keys) | ✅ `wallet.py` + tests |
| Web wallet (browser-only, PBKDF2-310k) | ✅ live wallet.html |
| Mobile wallet (same seed as web) | ✅ Android live |
| JSON-RPC 214 methods, cookie auth, localhost | ✅ verified |
| REST API ~60 routes, rate limits, filtered scantxoutset | ✅ verified (perf fix 148b2bb) |
| Explorer/website 24 pages | ✅ live |
| txindex (SQLite addr history) | ✅ live |

### dApp surface (all deterministic OP_RETURN/state replay)
tokens ✅ · DEX orderbook ✅ · AMM x·y=k ✅ · NFT ✅ · domains ✅ · escrows ✅ · loans ✅ · invoices ✅ · KYC/identity ✅ · oracles ✅ · agents ✅ · games ✅ · faucet ✅ · RWA certs ✅ · staking/delegation ✅ · atomicswap ✅ · multisig ✅ · PSBT ✅ — **implemented; usage ≈ 0 on mainnet (pre-adoption)**.

## 3. Top-line verdict

**Working production L1** with unusual breadth (full dApp surface) but **minimal network distribution** (2 seeds, ~281 kH/s, 2 peers). Code quality high: 212 tests, adversarial suite, fuzz harness, honest docstrings ("honest scope" comments). Main risks are *operational* (single-VPS mining, no monitoring/backups) and *economic* (tiny hashrate), not correctness.
