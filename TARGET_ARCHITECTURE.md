# Target Architecture — Alpha Blockchain

Design target for the hybrid PoW + PoS ecosystem. Built **on top of** the
existing codebase: the Bitcoin-derived L1 core is kept and hardened; new layers
are added around it. Nothing below is implemented yet unless marked *(exists)*.

---

## Layer diagram

```
┌─────────────────────────────────────────────────────────────────┐
│ L4  PRODUCTS                                                     │
│  Wallet · Explorer · Mining · Validator · DEX · Payments ·      │
│  Developer Platform · (future: NFT/Identity/Enterprise)         │
├─────────────────────────────────────────────────────────────────┤
│ L3  EXECUTION / INDEXING                                         │
│  Mempool · parallel sig-verify · tx scheduling · UTXO cache ·    │
│  deterministic app-layer indexers (OP_RETURN meta-protocols)    │
├─────────────────────────────────────────────────────────────────┤
│ L2  PoS FINALITY  (NEW)                                          │
│  Validator registry · stake · committee selection · votes ·      │
│  finalized checkpoints · slashing · unbonding · fork-choice glue │
├─────────────────────────────────────────────────────────────────┤
│ L1  PoW CHAIN  (exists — hardened)                               │
│  Blocks/headers · SHA-256d · UTXO · Script (P2PKH/P2SH/SegWit/   │
│  Taproot) · fees · subsidy schedule · retarget · reorgs         │
├─────────────────────────────────────────────────────────────────┤
│ L0  NETWORK  (exists — hardened)                                 │
│  P2P framing · addr/headers-first · compact blocks · tx relay · │
│  peer scoring/banning · eclipse resistance · pruning · SPV · Tor │
└─────────────────────────────────────────────────────────────────┘
```

Hard rule (from spec): **consensus code is deterministic, integer-only,
isolated from website/UI, and covered by test vectors.** App-layer indexers
are explicitly non-consensus and must be labeled as such everywhere.

---

## L0 — P2P network *(exists, needs hardening)*

Keep: 24-byte framing, version/verack, headers-first, `getdata`/`inv`,
compact blocks (`cmpct`/`blocktxn`), bloom filters, ping/pong, Tor SOCKS +
control, UDP LAN discovery.

Add/change:
- **Header acceptance rule:** a header is only "known-good" after PoW +
  continuity + (eventually) finality checks pass; `getdata` only for accepted
  headers. *(Fixes current getdata-on-unverified-header amplification.)*
- **Peer reputation:** misbehavior score per peer (invalid messages, stale
  data, banned-pattern) → disconnect + exponential temp ban; per-IP and
  per-/16 connection limits; outbound diversity (max % peers per AS/geo).
- **Self-connection check:** compare version nonce.
- **Eclipse resistance:** prefer outbound to seeds; limit inbound fraction;
  anchor periodic connections to hardcoded seeds; add `-connect`/`-addnode`
  semantics; consider block-relay relay network later (FUTURE).
- **Partition recovery:** on prolonged isolation, allow operator-assisted
  "reconsider" via finalized checkpoint (L2) rather than pure most-work.
- **Pruning:** keep UTXO + recent block window; document prune depth; RPC
  methods that need history must degrade gracefully.
- **Transport:** plaintext today (Bitcoin-compatible). BIP324 v2 transport =
  FUTURE after base hardening.
- **SPV:** keep merkle proofs + BIP158 filters; add `gettxoutproof`-style
  batch proofs later.

## L1 — PoW chain *(exists, hardened per KEEP_MODIFY_REMOVE M-1/M-2)*

Keep: UTXO model, Script consensus, SegWit v0 + Taproot, chainwork fork
choice, checkpoints (re-generated for new params), coinbase maturity, fee
market, compact block relay.

Change:
- **Emission schedule:** configurable per network. Candidate testnet params
  (10 ALPHA subsidy, 120 s, halving 1,051,200, retarget 720) — *must be
  simulated to prove the schedule sums to ≤ 21,000,000 exactly* before
  activation. Add hard consensus assertion: cumulative issued ≤ MAX_MONEY.
- **Reward split:** coinbase carries two outputs — miner share + validator
  pool share (proposed 95/5 subsidy, 80/20 fees). The validator output pays a
  **deterministic, verifiable** script controlled by the L2 reward contract
  (or a fixed protocol address whose spend path is governed by finalized
  state). No admin key can redirect it.
- **Genesis:** new Alpha-specific genesis (message/time/nonce) per network.
- **Checkpoints:** regenerate for the new schedule; keep checkpoint list
  versioned in `constants.py`.
- **Performance hooks (L3):** expose per-block sig-verification batching
  hooks; keep validation single-threaded-deterministic by default, parallel
  only as a *verification accelerator* whose result must equal serial
  execution (test-enforced).

## L2 — PoS finality *(NEW — the core missing piece)*

### Goals
Finality for checkpoints so PoW reorgs cannot silently undo finalized state;
validator incentives funded **only** from the 21M allocation (the 5% subsidy +
20% fee share), never new issuance.

### Components (new package `alpha/pos/`)

1. **Validator registry (on-chain via consensus extension or app-layer +
   finality binding).**
   - `register`: bond ALPHA into a staking output (extend CLTV-style bond or
     new `OP_CHECKSTAKED` semantics — decide in design phase).
   - Identity = secp256k1 validator pubkey + optional payout/script key
     (separate keys; rotation supported).
   - Minimum bond, unbonding delay (e.g., 2 weeks), max validators.
   - Slashable offenses committed to chain (evidence = conflicting signed
     votes, objectively verifiable).

2. **Deterministic committee selection.**
   - Seed = finalized checkpoint hash + validator set version.
   - Weighted by effective stake (bond minus slashing/penalty state).
   - Rotation epoch (e.g., every N blocks or per finalized checkpoint).
   - Selection algorithm must be integer-only and identical on all nodes.

3. **Voting / attestation.**
   - Validators sign `(network_id, checkpoint_height, block_hash,
     validator_set_id, epoch)` with domain-separated Schnorr.
   - Votes are gossiped P2P (new message types) and/or submitted in blocks.
   - 2/3 of committee voting power required to finalize a checkpoint.

4. **Finality rule.**
   - A checkpoint is finalized when ≥2/3 stake votes for it.
   - **Fork choice:** most-work chain still selects the PoW tip for *new*
     blocks, but any PoW block/branch conflicting with a finalized checkpoint
     is **invalid**, not merely less-work. Implemented as a consensus check:
     `connect_block` rejects chains that contradict finalized checkpoints.
   - Long-range protection: finality only counts votes from the committee
     that was active *at that height* (set-version binding) + weak-subjectivity
     checkpoint in client config for fresh sync.

5. **Rewards.**
   - Per-finalized-checkpoint reward pool = accumulated 5% subsidy share +
     20% fee share since last checkpoint.
   - Distributed pro-rata to voters who voted for the finalized checkpoint
     (non-voters get nothing — liveness incentive).
   - Payout via deterministic script anyone can verify; rewards are UTXOs —
     no minting beyond schedule.

6. **Slashing.**
   - Evidence: two distinct valid votes from same validator for same
     `(height, set_id)` with different block hashes (equivocation).
   - `submit_slash_evidence` tx → slash bond (e.g., 50% burned to fee pool /
     50% to reporter + remaining unbonded).
   - Inactivity: missed-finality counters → reduced rewards → eventual
     ejected from set after threshold (no slash unless provable).

7. **Unbonding / withdrawal.**
   - Unbond request → delay period → withdrawable UTXO.
   - Prevents last-second exit around slashing.

8. **Safety edge cases (must be specified + tested):**
   - **Validator quorum loss:** if <2/3 online, finality stalls but PoW chain
     continues; define safe mode (longer unbonding, alert) — never auto-mint.
   - **Partition:** two partitions each with <2/3 cannot finalize conflicting
     checkpoints; the >2/3 side wins. Document recovery.
   - **Conflicting finalized checkpoints:** by construction impossible if
     quorum honest; if it happens (bug/attack), chain halts for that branch —
     fail-safe, manual recovery procedure required.
   - **Bootstrap:** new nodes need a finalized checkpoint (weak subjectivity)
     or long sync; document.

### Relationship to existing code
- `alpha/staking.py` CLTV lock stays as a *product* (time-locked yield) but is
  **not** the PoS bond — new `alpha/pos/stake.py` defines the consensus bond.
- Validator rewards ride the coinbase split in `miner.py`/`blockchain.py`.

## L3 — High-performance execution *(exists partially, expand)*

Keep: weight-based block/mempool limits, sigops accounting.

Add (Phase 8, after profiling — no fabricated numbers):
- Parallel transaction **verification** (sig checks) with deterministic
  merge; execution/UTXO-apply stays serial (UTXO conflicts make parallel
  apply unsafe without conflict detection).
- Conflict detection: group mempool txs by touched outpoints → parallel
  verify, serial accept in dependency order.
- UTXO cache (per-tx view) to avoid repeated disk hits; batch DB writes.
- Fee estimator improvements; package (ancestor) relay policy.
- **EVM:** evaluation only — attaching EVM to UTXO chain requires state
  commitment, settlement atomicity, fee accounting, reorg semantics. Treat
  as separate design doc; default = no EVM.

## L4 — Products *(exists as indexers/pages; harden)*

Wallet, Explorer, Mining, Validator (new UI for L2), DEX, Payments, Dev
Platform — all consume L1–L3 via RPC/REST. Meta-protocol indexers remain
non-consensus; each gets schema versioning, reorg-consistency tests, and
clear "indexed data — verify on-chain" labeling.

## Cross-cutting

- **Secrets:** env/secret-manager only; no plaintext at rest; wallet seed
  encrypted or hardware-backed.
- **Auditability:** every consensus rule change ships with vectors; every
  indexer ships with reorg tests; CHANGELOG + breaking-change notes.
- **Failure posture:** fail closed (reject) on ambiguity in consensus;
  fail safe (freeze, alert) on finality anomalies.
