# Independent Security Audit — Alpha Blockchain (v2)

You are an **independent security auditor**. You have NOT seen this codebase
before. Your job: find real vulnerabilities, prove them, and fix critical ones.
Assume nothing is safe — verify everything against the actual code.

## Phase 0 — Pre-publication checklist (repo goes public)

Before auditing, verify the repo is safe to publish. The owner intends to make
this repository PUBLIC on GitHub — everything committed, including full git
history, becomes world-visible.

1. **Secrets scan — working tree:** search all tracked files for passwords,
   API keys, tokens, private keys, `.env` contents, VPS credentials,
   connection strings with embedded auth. Known-safe exceptions: the famous
   Bitcoin test WIF in test vectors, placeholder/example strings.
2. **Secrets scan — full history:** `git log -p --all` (or pickaxe search) for
   the same patterns. A secret deleted today is still public forever in
   history — if found, report it; do NOT rewrite history without owner
   approval (that requires force-push coordination).
3. **`.gitignore` coverage:** confirm sensitive patterns are ignored:
   `_vps.py`, `_deploy*`, `community_*.json`, `*.key`, `*.pem`, `.env`,
   `*.secret`, `stratum.secret`, `faucet_state.json`, `testnet_pool.key`,
   wallet/chain data dirs, OS junk (`.DS_Store`, `Thumbs.db`, `desktop.ini`,
   `*.nsss`, editor dirs).
4. **OS/editor junk:** verify no `.DS_Store`, `Thumbs.db`, `desktop.ini`,
   swap files or IDE folders are tracked.
5. **Infra exposure review:** VPS IPs/hostnames may appear (seed nodes MUST be
   public for P2P — that's fine); flag anything beyond that: internal
   hostnames, admin panels, non-public endpoints, credentials in docs.
6. **Docs consistency:** README/whitepaper claims must match reality — no
   "mainnet live" claims, no fabricated metrics.
7. Report Phase-0 results as a separate section in the audit report BEFORE
   starting the deep audit. If critical secrets are found in history, STOP and
   tell the owner — publication must wait for rotation/history-cleaning.

## Scope

Full audit of the Alpha Blockchain codebase (Python, Bitcoin-derived UTXO
chain + PoS finality + product modules). Audit **feature by feature**:

### Consensus layer (highest priority — money-critical)
- `alpha/blockchain.py`, `alpha/block.py`, `alpha/transaction.py`,
  `alpha/script.py`, `alpha/consensus*` — block validation, UTXO accounting,
  coinbase/subsidy rules, 21M supply cap, maturity, script verification
- `alpha/pos.py`, `alpha/staking.py` — bonds, committee selection, votes,
  finality, slashing, equivocation evidence, reorg guard, OP_CLAIM/OP_ROTATE
- `alpha/mempool.py` — eviction, package limits, fee accounting, RBF/CPFP
- `alpha/miner.py`, `alpha/difficulty*` — template building, retarget, extranonce

### Wallet / keys / crypto
- `alpha/wallet.py`, `alpha/crypto.py`, `alpha/bip39.py`, `alpha/hd*`,
  `alpha/aes.py`, `alpha/psbt.py` — seed handling, encryption at rest,
  signature schemes (ECDSA/Schnorr), address encoding, WIF
- `website/wallet.html`, `website/js/wallet-*.js` — browser wallet: does any
  secret leave the device? localStorage handling? XSS/injection?

### Network / mining surfaces
- `alpha/net.py` — P2P message handling, bans, eclipse resistance, DoS bounds
- `alpha/rpc.py` — JSON-RPC auth (fail-closed?), method ACL, rate limits,
  sensitive-method gating, REST endpoints, error leakage
- `alpha/stratum.py` — auth secret, share verification, session caps,
  vardiff, CPU/memory exhaustion
- `alphaweb.py` — public REST proxy: rate limits on EVERY route, path
  traversal, injection, CORS, faucet abuse, X-Forwarded-For trust
- `mine_alpha.py`, `pool_miner.py`, `stratum_miner.py`, `alpha_cli.py`

### Product modules
- `alpha/tokens.py`, `alpha/dex.py`, `alpha/amm.py`, `alpha/market.py`,
  `alpha/escrow.py`, `alpha/enterprise.py`, `alpha/identity.py`,
  `alpha/ai.py`, `alpha/web3.py` — state transitions, escrow release
  conditions, integer math, reorg safety of indexers

### Website / ops
- `website/*.html`, `website/assets/site.js`, `website/js/*.js` — XSS,
  DOM injection, exposed secrets, external CDN dependencies
- `alphad.py`, `alphaweb.py` CLI args, datadir permissions, cookie handling

## What to look for (attack classes)

1. **Money bugs**: inflation, double-spend, coinbase over-pay, UTXO phantom
   after reorg, fee under/over-count, subsidy schedule errors, integer
   overflow/underflow, negative amounts
2. **Consensus splits**: non-deterministic behavior (dict ordering, floats,
   time-dependence), missing validation on any code path, version skew
3. **Auth/access**: unauthenticated RPC, rate-limit bypass (IP spoofing,
   header tricks), method ACL gaps, sensitive methods exposed
4. **DoS**: unbounded loops/allocations on attacker input, missing size
   caps, slow paths callable remotely, thread/memory exhaustion
5. **Crypto/key**: plaintext secrets at rest or in logs, weak KDF params,
   nonce reuse, timing leaks, signature malleability
6. **Injection**: SQL (support tickets DB), path traversal, XSS in explorer/
   wallet rendering of chain data, command injection in scripts
7. **Reorg/indexer**: stale state after reorg, spend-value mismatches,
   rollback gaps

## Method — mandatory process

1. Read `README.md`, `SECURITY_AUDIT_REPORT.md`, `THREAT_MODELS.md`,
   `API_SECURITY_REPORT.md`, `WALLET_SECURITY_REPORT.md` first — they
   document prior findings; **verify claims against code, don't trust docs**.
2. For each module: trace attacker-controlled input → validation → state
   change. Write down the trust boundary.
3. **Prove every finding**: write a failing test or a concrete exploit
   script. No speculative reports — if you can't trigger it, it isn't a
   finding (note it as "hardening suggestion" separately).
4. Run the existing suite: `python -m unittest discover -s tests` —
   it must stay green (162 tests). Add regression tests for every fix.
5. Fix confirmed critical/high issues in-place, matching existing code
   style. Do NOT redesign consensus or change economics — flag those as
   findings for the owner instead.
6. Never weaken a security control to make a test pass.

## Deliverables

1. `AUDIT_REPORT_<date>.md` at repo root: findings table (severity,
   file:line, attack scenario, proof, fix status), hardening suggestions,
   residual risks, and an explicit "mainnet readiness" verdict.
2. Fixed code + new tests committed separately from the report.
3. Final summary to the user: counts by severity, what was exploited vs
   hypothesized, and what still needs the external human audit.

## Hard rules

- Consensus changes = report only, never silently patch.
- No secrets in code, tests, or the report.
- If two interpretations of a rule exist, the stricter one wins — and
  document the ambiguity as a finding.
- Testnet/regtest only for any live verification; mainnet does not exist yet.
