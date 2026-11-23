# Security Risk Report — Alpha Blockchain (Phase 1 audit)

Scope: full repo inspection. **No external audit has been performed** — all
findings are from static review. Severity: C=critical, H=high, M=medium,
L=low. "Exploitability" is assessed for a public network + localhost RPC model.

---

## C-1. Plaintext secrets in working tree — CRITICAL
- `_vps.py` contains hardcoded SSH password `alphabetin@68.178.163.58`.
- `community_main.json` contains **5 WIF private keys** and the 3-of-5 reserve
  redeem script (i.e., the multisig that controls 25% of supply if funded).
- `_scan.b64` / `_scan_ausd.py` — scratch analysis scripts (no keys, but
  contain infrastructure paths/addresses).
- `.tmp_wallets/` — uninspected; treat as sensitive.
- Files are git-ignored (good) but sit in the repo dir → exposed via backups,
  sync tools, accidental force-add, or the VPS itself if this dir is deployed.
- **Action:** rotate VPS SSH creds; if community keys ever controlled value,
  rotate the reserve; delete scratch files; move to a secrets manager.

## H-1. Wallet seed/keys at rest in plaintext — HIGH
`alpha/wallet.py` writes `wallet.json` containing `hd_seed` (full HD seed) and
every `WalletKey` WIF **unencrypted by default**. Only `encrypt()` protects it,
and it's opt-in. A stolen datadir = total loss.
- Fix: never persist seed/keys unencrypted; encrypted-blob-only storage;
  optional watch-only wallets; M-3.

## H-2. Custom cryptography throughout — HIGH
Hand-rolled: secp256k1 (`crypto.py`), ECDSA+RFC6979, low-S, Schnorr
(`schnorr.py`), AES-256 (`aes.py`), RIPEMD-160, base58/bech32 — in Python, and
**duplicated in JS** (`website/wallet.html`, `mobile/src/alphacrypto.js`).
Unaudited, unvector-tested beyond a few KATs. Single bug = key compromise or
consensus split.
- Fix: RF-2 crypto backend → `coincurve`/`secp256k1`, `cryptography`,
  `argon2-cffi` (Python); `@noble/curves`,`@noble/hashes` (JS). Keep pure-Python
  only behind a dev flag.

## H-3. Reorg UTXO corruption — HIGH (consensus)
`alpha/blockchain.py` connect/disconnect mishandles outputs spent *within the
same block*: `applied_spent` restoration can resurrect spent outputs or drop
created ones after reorg → phantom UTXOs → inflation/double-spend surface.
- Fix: M-1 + dedicated reorg tests. **Blocker for mainnet.**

## H-4. P2P eclipse / amplification — HIGH
`node.py` requests `getdata` for headers **before PoW/continuity validation**;
no peer scoring/banning; no self-connect nonce check; `addr` handling can be
used to steer outbound connections. A resourceful attacker can eclipse a node
or amplify bandwidth.
- Fix: M-5.

## H-5. RPC `submitwork` CPU DoS — HIGH
`rpc.py::submitwork` verifies each nonce with Python SHA-256d and has **no
rate limit / batch cap** (alphaweb caps at 500 per HTTP call, but the RPC
method itself accepts arbitrary lists and is reachable by anything with the
cookie). Anyone with cookie access can peg a core.
- Fix: M-4 rate limits + max batch + optional share-verification offload.

## M-1. RPC method exposure — MEDIUM
`do_POST` dispatches any public method by name; sensitive methods
(`dumpprivkey`, `encryptwallet`, `generatetoaddress`, `stakedistribute`,
`ausd*`) share the same cookie credential as reads. `generatetoaddress` on
mainnet allows unlimited synchronous PoW grinding → node CPU DoS even for
authorized miners.
- Fix: method ACL tiers; restrict `generatetoaddress`/`getblocktemplate`
grinding to operator or add strict rate limit; consider separate "miner" cred.

## M-2. AUSD custodial stablecoin — MEDIUM (policy/security)
Operator-set price feed (`ausdsetprice`), hot-wallet mint/redeem, heuristic
sender attribution. Contradicts postponement; creates custody + oracle risk.
- Fix: R-1 gate/remove.

## M-3. Meta-protocol actor attribution & rollback — MEDIUM
`sender` = first input prevout script; co-signed txs can misattribute asset
ops; several `unapply` paths buggy (web3 NFT orders; escrow `_spk_of`→None).
Indexer divergence after reorgs → wrong balances shown to users/exchanges.
- Fix: M-7 + reorg-consistency harness. Label all indexed data non-consensus.

## M-4. Web/mobile key handling — MEDIUM
`website/wallet.html` (~1.4k lines) does secp256k1/ECDSA/tx-building in
browser JS with custom crypto; seed in browser storage. `mobile/` duplicates
custom crypto; WIF in SecureStore w/ plaintext AsyncStorage fallback.
- Fix: M-9; consider deprecating web wallet to watch-only + guide users to
  mobile/desktop wallet; never handle seed in plain web storage.

## M-5. O(n) RPC scans — MEDIUM (DoS)
`getrawtransaction`, `listreceivedbyaddress`, `listtransactions`,
`scantxoutset`, `addresshistory` fallback paths scan whole chain/UTXO set per
call. Localhost+cookie limits exposure, but alphaweb exposes some publicly
(`/api/address` does `scantxoutset` per request — rate-limited but still
heavy).
- Fix: txindex for spends; cached UTXO summaries; per-route tighter limits.

## M-6. HTTP bootstrap MITM — MEDIUM
`alphad.py` downloads `bootstrap.tar.gz` over **plain HTTP** from a hardcoded
IP → chain-state MITM on first sync.
- Fix: HTTPS + checksum/signature verification, or remove bootstrap.

## M-7. Web server header trust — MEDIUM
`alphaweb.py` trusts `X-Forwarded-For` unconditionally → rate-limit bypass if
exposed directly (not behind sanitizing proxy).
- Fix: trust XFF only from configured proxy IPs.

## L-1. Consensus nits — LOW
Schnorr script-path missing BIP341 leaf-version/BIP342 limits; PSBT
`prevout.n` crash; miner extranonce growth; parent-MTP deviation; missing
tx-count sanity caps; no chain-level supply assertion; `estimatesmartfee`
duplicate; `deriveaddresses` ignores range.

## L-2. Operational — LOW
No TLS on RPC (localhost model — document proxy requirement); unbounded JSON
body; verbose error strings; cookie compare non-constant-time; stratum lacks
vardiff/payout persistence; pool credits in-memory only.

## Positive observations
- Cookie auth + localhost bind is the correct baseline; REST endpoints are
  auth-gated; alphaweb rate limiting exists; static path traversal is guarded;
- Share verification is hash-based (not trusted-report) — sound design;
- Stratum requires a secret and caps sessions/rate;
- Faucet correctly refuses mainnet;
- Secrets are git-ignored (but present on disk — see C-1);
- No fabricated audit claims found in repo docs.

## Threat-model coverage required next (Phase 2 deliverables)
Consensus attacks, mining pool fraud, validator equivocation/slashing,
wallet theft/phishing, P2P eclipse/Sybil, RPC/authz bypass, DB injection,
website XSS/CSRF, supply-chain (deps/build), insider/admin abuse, DoS classes.
Each gets a `THREAT_MODEL_<component>.md` before implementation sign-off.
