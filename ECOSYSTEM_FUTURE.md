# Ecosystem Future — Alpha Blockchain

Post-mainnet product and growth roadmap. Everything below is **planned, not
built** — items move here only after they land with tests. Base-layer status
lives in `DEVELOPMENT_ROADMAP.md`; this document covers what gets built
*on top of* a live chain.

---

## 1. Already shipped (context — do not rebuild)

Consensus: PoW mining (getwork/stratum/GBT+longpoll), UTXO, Script,
SegWit/Taproot, exact-21M emission, PoS finality (POSBOND bonds, committee,
in-block votes, delegation, rewards, OP_CLAIM, OP_ROTATE, slashing).

Meta-protocols (OP_RETURN indexers, deterministic): ALP tokens, DEX
orderbook, AMM, escrow, loans, CLTV staking, NFT, domains, DID/identity,
verifiable credentials, KYC, business registry, supply chain, certificates,
oracles, AI agents, games, RWA, invoices/payments, market data/OHLCV,
atomic swaps, faucet (testnet), payments receipts.

Clients: web wallet (BIP39/44, PSBT, QR), explorer, mining UI + browser
miner, node dashboard, mobile (Expo, in review), CLI.

---

## 2. Tier 1 — products on existing modules (near-term)

| # | Product | Basis | Why |
|---|---|---|---|
| 1 | **Governance layer** | OP_RETURN votes + pos-style finality | On-chain parameter/proposal/tally — required for credible decentralization claims |
| 2 | **Vesting contracts** | CLTV timelocks (consensus) | Team/investor/airdrop vesting — universal need |
| 3 | **Streaming & subscription payments** | escrow + timelock | Creator subs, SaaS billing, salary streams |
| 4 | **Savings circles (chit fund)** | multisig + CLTV | Rotating payouts — large underserved market |
| 5 | **Prediction markets** | escrow + oracle resolution | Elections, prices — oracles already exist |
| 6 | **Merchant plugins** | `paymenturi` + invoices + receipts | WooCommerce/Shopify/QR POS — adoption driver |
| 7 | **WhatsApp/SMS payment bot** | `tools/alpha_tg_bot.py` pattern | UPI-style UX for feature-phone markets |
| 8 | **Multisig wallet UI** | `multisig_setup.py` | Community treasuries, family funds, DAOs |

## 3. Tier 2 — medium engineering (weeks each)

- **Light/SPV wallet** — merkle proofs exist; Electrum-style API + mobile light client
- **Hosted indexer/GraphQL** — public query API for dApps (market data base exists)
- **Watch-only mode + address book/labels** — txindex has full history
- **Hardware wallet (Ledger)** — PSBT implemented; needs vendor integration
- **Desktop wallet** (Electron wrapper) and **browser extension**
- **On-chain referrals/affiliate** — `tools/referral_engine.py` is the base
- **Fee-bump/RBF UX** — mempool supports RBF; needs RPC + UI
- **Airdrop distributor** — vesting + multisig
- **Tax/report export** — txindex data is complete
- **Public rate-limited RPC endpoints** — for external developers
- **Faucet v2** — captcha/PoW-gated, per-IP + per-address limits (v1 shipped)

## 4. Tier 3 — strategic, large scope (months; decide explicitly)

| Project | Note |
|---|---|
| **Payment channels (Lightning-style)** | Micropayments — biggest missing crypto primitive; eltoo/LN clone is month-scale |
| **Cross-chain bridge** | Deferred — wrapped assets / federated peg |
| **Stablecoin** | Postponed — algorithmic or fiat-backed, post-audit |
| **DePIN** (bandwidth/VPN/compute sharing) | Token rewards for shared resources |
| **Shielded pool (zk)** | Privacy — very large crypto lift; governance-sensitive |
| **Custom contract VM** | No-EVM decision pending; WASM/custom VM is year-scale |
| **Sidechains/L2** | Federated peg or merge-mined children |

## 5. Go-to-market (parallel track — not code)

- Public testnet soak + monitoring (Phase 14 remainder)
- Bug bounty program (HackerOne/Immunefi) once audit lands
- Regional documentation (Hindi first) + community channels (launch pending)
- Validator recruitment — onboarding path live on `validators.html`
- Merchant pilot program — 3–5 real merchants on testnet→mainnet
- Developer grants + hackathons once public RPC is stable
- Status page + incident comms runbook

## 6. Explicit non-goals (for now)

- No EVM compatibility (decision pending — revisit post-audit)
- No anonymous/shielded transactions before governance decides
- No fiat on-ramps without licensed partner
- No community token premine/reserve — user decision: emissions only
