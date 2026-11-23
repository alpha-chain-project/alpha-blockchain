# Existing Features Inventory

Every feature found in the repository, classified per the audit taxonomy.
Legend: **KEEP** = working/useful/compatible · **IMPROVE** = useful, needs work ·
**REFACTOR** = needs restructuring · **REMOVE** = redundant/insecure/broken ·
**FUTURE** = planned later phase.

Status column reflects *observed* state from code inspection — nothing here is
claimed as externally audited or performance-tested.

---

## A. Consensus / protocol core

| Feature | Files | Class | Notes |
|---|---|---|---|
| Block header (80B, Bitcoin wire) | `alpha/block.py` | KEEP | Correct serialization, PoW check, merkle (dup-last-leaf) |
| Merkle root / witness merkle | `alpha/block.py` | KEEP | BIP141 commitment handling present |
| Transaction serialization (legacy+segwit) | `alpha/transaction.py` | KEEP | BIP144, weight, BIP341 sighash incl. SIGHASH_SINGLE bug compat |
| Script interpreter (P2PKH/P2SH/P2WPKH/P2WSH/P2TR/CLTV/CSV/multisig/OP_RETURN) | `alpha/script.py` (~2k lines) | KEEP+IMPROVE | Faithful port; needs Bitcoin Core script test vectors run against it |
| UTXO set + connect/disconnect + reorg | `alpha/blockchain.py` | **REFACTOR** | Intra-block-spend undo bug (see KEEP_MODIFY_REMOVE R-1) |
| Checkpoints | `alpha/constants.py` + `blockchain.py` | KEEP | Mainnet checkpoints to height 3000 only — must extend or remove for new chain params |
| Subsidy/halving (`get_subsidy`, `subsidy`) | `alpha/constants.py`, `blockchain.py` | REFACTOR | Hardcoded Bitcoin schedule; needs new emission schedule + hard cap assertion |
| Difficulty retarget (2016/14d, clamp 4×) | `alpha/utils.py`, `blockchain.py` | REFACTOR | Parametrize per network; spec proposes 720-block interval |
| Median-time-past | `alpha/blockchain.py` | KEEP+FIX | MTP computed over active chain; current-block-inclusive use in `_connect_block` deviates from Bitcoin |
| BIP34 height in coinbase | `alpha/miner.py`, `blockchain.py` | KEEP | Enabled height ≥1 |
| Witness commitment | `alpha/block.py`, `miner.py` | KEEP | BIP141 present |
| Coinbase maturity (100) | `alpha/blockchain.py`, `constants.py` | KEEP | Matches spec |
| Future-time tolerance (2h) | `alpha/blockchain.py` | KEEP | |
| `MAX_MONEY` per-tx checks | `alpha/blockchain.py` | KEEP+ADD | Add chain-level supply invariant |
| Genesis block | `alpha/blockchain.py::make_genesis_block` | REFACTOR | Reuses Bitcoin's Times headline — must be replaced for Alpha identity |
| Serialization fuzz-safety | all `deserialize` | IMPROVE | Mostly bounds-checked; needs dedicated fuzz pass |

## B. Crypto primitives

| Feature | Files | Class | Notes |
|---|---|---|---|
| secp256k1 point math | `alpha/crypto.py` | REFACTOR→replace | Pure Python, custom; keep for reference, move to `coincurve`/`secp256k1` lib |
| RFC6979 ECDSA + low-S | `alpha/crypto.py` | REFACTOR→replace | Deterministic, low-S enforced; needs lib swap + vector tests |
| Schnorr (BIP340) | `alpha/schnorr.py` | REFACTOR→replace | Verify path gaps (leaf version/resource limits) |
| AES-256 (custom) | `alpha/aes.py` | REFACTOR→replace | FIPS-197 vector test exists; no MAC; replace with `cryptography` lib |
| SHA-256d / RIPEMD-160 / hash160 | `alpha/hash.py`, `ripemd160.py`, `utils.py` | KEEP(stdlib ok) | hashlib-backed; RIPEMD needs OpenSSL legacy provider check on some platforms |
| Base58Check / Bech32 | `alpha/base58.py`, `bech32.py` | KEEP | Address HRP `alpha` mainnet — correct |
| BIP32 derivation | `alpha/bip32.py` | KEEP+IMPROVE | Verify against BIP32 test vectors; add change chain |

## C. Wallet

| Feature | Files | Class | Notes |
|---|---|---|---|
| Key types P2PKH/P2WPKH/P2TR | `alpha/wallet.py` | KEEP | |
| Wallet encryption AES-256-CBC | `alpha/wallet.py`, `aes.py` | IMPROVE | KDF is custom (not Core-compatible despite comment); no MAC; see S2 |
| HD wallet (BIP32) | `wallet.py`, `bip32.py` | IMPROVE | External chain only; `hd_seed` stored plaintext when unencrypted |
| BIP39 mnemonic | `seed_from_mnemonic` helper only | FUTURE→IMPROVE | No wordlist in repo; `website/bip39.js` empty |
| WIF import/export | `wallet.py` | KEEP | |
| Message signing (Bitcoin compact) | `wallet.py` | KEEP | Domain prefix "Alpha Signed Message" |
| `create_transaction` (coin selection, change, fee est.) | `wallet.py` | IMPROVE | Scans **entire UTXO set** per call — O(UTXO); fee heuristic crude |
| PSBT create/sign/finalize/combine | `psbt.py` | REFACTOR | `prevout.n` bug; multisig partial-sig finalize untested |
| Descriptors | `alpha/descriptors.py` | KEEP+IMPROVE | `deriveaddresses` ignores range — returns same address ×N (bug) |
| `list_unspent`/`balance` | `wallet.py` | IMPROVE | Full UTXO scan; needs owned-script index |
| Wallet RPC surface | `rpc.py` | IMPROVE | Cookie-only; needs method scoping + rate limits |
| Web wallet (browser) | `website/wallet.html` | REFACTOR | Custom JS crypto, browser-stored seed — highest-risk component |
| Mobile wallet (Expo) | `mobile/` | IMPROVE | SecureStore w/ AsyncStorage fallback; custom JS crypto; WIF-only (no seed UX) |

## D. Mempool / mining / relay

| Feature | Files | Class | Notes |
|---|---|---|---|
| Mempool (fee-sorted, RBF/CPFP basic) | `alpha/mempool.py` | IMPROVE | Descendant calc O(n²); no ancestor packages/mining; feerate via float |
| Block template | `alpha/miner.py` | KEEP+FIX | Extranonce growth bug; witness commitment; BIP34 |
| `mine_block` PoW grind | `alpha/miner.py` | KEEP+FIX | See extranonce issue |
| Difficulty/retarget | `alpha/utils.py` | REFACTOR | Parametrize |
| getwork/submitwork (solo+pool) | `rpc.py`, `pool.py` | IMPROVE | Hash-verified shares (good); no submitwork rate limit (S5); in-memory credits |
| Stratum server v1 | `alpha/stratum.py`, `stratum_miner.py` | KEEP+IMPROVE | Auth secret required, session caps, rate limit; no vardiff; solo payout in coinbase |
| getblocktemplate/submitblock | `rpc.py` | KEEP+IMPROVE | Works; no longpoll; GBT fidelity gaps |
| Compact blocks / blocktxn | `net.py`, `node.py` | KEEP | Reconstruction from mempool; None-tx edge case |
| Tx relay (inv/getdata/tx) | `net.py`, `node.py` | KEEP | |
| Bloom filters (BIP37) | `alpha/filters.py` | KEEP | |
| GCS compact filters (BIP158-like) | `alpha/filters.py` | KEEP+TEST | Verify vs BIP158 vectors |
| SPV merkle proofs | `alpha/merkleproof.py` | KEEP+TEST | |
| `scantxoutset` | `rpc.py` | IMPROVE | O(UTXO) per call; used heavily by alphaweb |

## E. P2P network

| Feature | Files | Class | Notes |
|---|---|---|---|
| 24-byte framing, magic per net | `alpha/net.py` | KEEP | Mainnet magic `0xD9B4BEF9` |
| Handshake/version/verack | `net.py`, `node.py` | KEEP | No self-connection nonce check — add |
| Headers-first sync | `node.py` | KEEP+FIX | Accepts headers w/o PoW/continuity check before getdata — fix |
| addr/gaddr relay + seeding | `node.py`, `constants.py` | IMPROVE | Seeds hardcoded (IP + DNS); add peer scoring/banning, addr diversity |
| Ping/pong, sendheaders | `net.py`, `node.py` | KEEP | Node never initiates ping — check keepalive |
| Tor (SOCKS5 + control/onion) | `alpha/tor.py`, `net.py` | KEEP | Control-port auth present |
| LAN/UDP discovery | `node.py` | IMPROVE | Unauthenticated beacons — acceptable on LAN, document |
| Peer banning/reputation | — | FUTURE | Does not exist — required by spec |
| Eclipse/Sybil resistance | — | FUTURE | Does not exist — required by spec |
| Pruning | `blockchain.py`, `alphad.py` | KEEP | UTXO-set prune exists; block files? verify depth |

## F. Meta-protocols (OP_RETURN indexers — non-consensus)

| Feature | Files | Class | Notes |
|---|---|---|---|
| ALP token registry (issue/send/mint/burn) | `alpha/tokens.py` | IMPROVE | Virtual balances; issuer=first-non-OP_RETURN-output (spoofable display); actor=first-input |
| DEX order book | `alpha/dex.py` | IMPROVE | Deterministic; rollback journaled |
| AMM pools | `alpha/amm.py` | IMPROVE | |
| Escrow/lending/invoices | `alpha/escrow.py` | IMPROVE | `_spk_of` can return None → credit to None key; SEIZE uses height-as-time semantics trap |
| Identity/DID/credentials | `alpha/identity.py` | IMPROVE | Revocation handling needs tests |
| Web3 (NFT/domains/games) | `alpha/web3.py` | REFACTOR | NFT order `unapply` restore is buggy (price/seller corrupted) |
| AI oracles/agents | `alpha/ai.py` | IMPROVE | Data is publisher-attested, not verified — must be labeled as claims |
| Enterprise (supply-chain/certs/biz) | `alpha/enterprise.py` | IMPROVE | cert_by_hash overwrite collision |
| "Staking" (CLTV lock-yield) | `alpha/staking.py` | REFACTOR→FUTURE | Not PoS; keep as time-lock product or fold into new staking design |
| AUSD stablecoin | `alpha/ausd.py`, `rpc.py`, `website/ausd.html` | **REMOVE/FUTURE** | Operator-custodied; conflicts with postponement; see S8 |
| Atomic swaps (HTLC) | `alpha/atomicswap.py`, `rpc.py` | KEEP+TEST | Secret/locktime script correct; needs cross-chain test vectors |
| Payments/receipts | `alpha/payments.py` | IMPROVE | paid-by-script-sum heuristic fragile |

All indexers share: deterministic apply/unapply on connect/disconnect; several
rollback paths have best-effort or buggy restores → **reorg-consistency test
suite required** before these are advertised as reliable.

## G. RPC / APIs / web backend

| Feature | Files | Class | Notes |
|---|---|---|---|
| JSON-RPC 2.0 server (~150 methods) | `alpha/rpc.py` | IMPROVE | Cookie auth OK; needs TLS story for remote, method ACL, rate limits, indexing |
| REST `/rest/*` endpoints | `rpc.py` | KEEP | Auth-gated |
| `alpha_cli.py` | root | KEEP | Cookie-aware CLI |
| `alphaweb.py` API proxy + static host | `alphaweb.py` | IMPROVE | Rate limiter good; XFF trusted blindly; static path traversal guarded correctly |
| Public web APIs (~30 routes) | `alphaweb.py` | KEEP+IMPROVE | All read-only proxies; add cache/ETag |
| Support ticket endpoint | `alphaweb.py` | IMPROVE | SQLite write per request; Telegram notify optional |
| Browser mining API (`minework`/`submitwork`) | `alphaweb.py`, `rpc.py` | IMPROVE | Public, rate-limited, hash-verified — keep, add share-dedup persistence |

## H. Website

| Feature | Files | Class | Notes |
|---|---|---|---|
| Static site (15 pages) | `website/*.html` | REFACTOR | Full redesign mandated; content/API reuse only |
| Design system (dark+gold, "3D coin" CSS) | `website/style.css`, `logo.svg`, `coin.svg` | REMOVE | Old theme must not be carried over |
| SEO basics (canonical/OG/JSON-LD/sitemap/robots) | `website/*.html`, `sitemap.xml`, `robots.txt` | KEEP+FIX | Canonical points at raw IP; needs domain + per-page metadata map |
| Web wallet | `website/wallet.html` | REFACTOR | Custom crypto; replace with hardened build or deprecate to "watch-only + export" |
| Mining page | `website/mine.html` | KEEP(content) | Browser miner via getwork — keep concept, restyle |
| Service worker `sw.js` | `website/sw.js` | REVIEW | Check caching of authenticated/API responses |
| `t.js`, `bip39.js` (empty) | `website/` | REVIEW | Empty/possibly dead assets |

## I. Mobile

| Feature | Files | Class | Notes |
|---|---|---|---|
| Expo app (wallet/stake/mine tabs) | `mobile/` | IMPROVE | Custom JS crypto duplicated; WIF import only; add seed/BIP39, tx review screen |
| `alphacrypto.js` | `mobile/src/` | REFACTOR | Pure-JS BigInt secp256k1 — replace with audited lib (e.g. `@noble/curves`) |
| `store.js` key persistence | `mobile/src/` | IMPROVE | SecureStore primary, AsyncStorage fallback — make fallback explicit-warning |
| `node_modules/` present locally | `mobile/` | KEEP(ignored) | Git-ignored; do not commit |

## J. Ops / tooling / docs

| Feature | Files | Class | Notes |
|---|---|---|---|
| `alphad.py` daemon (bootstrap, prune, Tor, cookie) | root | KEEP+FIX | Bootstrap downloads tarball over **HTTP** — MITM risk; verify/replace |
| `deploy_vps.sh`, `aws_deploy.sh`, `deploy_restart.sh` | root | IMPROVE | Functional; add health checks, secrets via env, firewall docs |
| GitHub release workflow (PyInstaller, signing) | `.github/workflows/release.yml` | KEEP | Optional Azure signing path documented in `docs/CODESIGNING.md` |
| Telegram bot | `tools/alpha_tg_bot.py` | FUTURE/REMOVE | Marketing/community tool; secrets via env (good); not consensus |
| Price oracle | `tools/price_oracle.py` | FUTURE | Depends on postponed AUSD; admin-set fallback price |
| Referral engine | `tools/referral_engine.py` | REMOVE/FUTURE | Pays from hot wallet via RPC — centralized liability; do not ship at launch |
| `community_setup.py` + `community_main.json` | root | REMOVE(secret-handling) | Generator fine; **output JSON contains live WIFs — delete & rotate** |
| `docs/` (CODESIGNING, USECASES) | `docs/` | KEEP+expand | Needs install/ops/security docs |
| `README.md` | root | REFACTOR | Claims "faithful Bitcoin reimplementation" — accurate; update for new economics/branding |
| Tests (7 files) | `tests/` | IMPROVE | Good start; add reorg/meta-protocol vectors, script vectors, fuzz |
