# EXISTING_ARCHITECTURE.md — ALPHA Blockchain

Verified against repo + running systems (2026-12-16). Diagrams are logical, not to scale.

## 1. System context

```
                         ┌─────────────── PUBLIC INTERNET ───────────────┐
   Browsers/phones ─────►│ alphacoin.network :443 (nginx → alphaweb :8090)│
   Miners (stratum) ────►│ VPS :8335 stratum (secret auth)                │
   P2P nodes ───────────►│ VPS :8333 ◄──────────────► AWS :8333 (seed2)  │
                         └──────────────────────────────────────────────┘
```

## 2. Node internals (`alphad.py` → `alpha/node.py`)

```
alphad.py
 ├─ _maybe_bootstrap()      # downloads bootstrap.tar.gz snapshot if fresh datadir
 ├─ Node(params, datadir)   # loads chain, mempool, indexes, feature DBs
 │   ├─ Blockchain          # UTXO set + blocks.dat replay + reorg/activation
 │   ├─ Mempool             # ancestor/descendant limits, CPFP package feerate
 │   ├─ TxIndex (SQLite)    # address history
 │   ├─ AddrManager         # peer discovery, feeler, prefix diversity
 │   ├─ Peer threads        # per-connection protocol state machines
 │   ├─ PosDB / Pool / TokenDB / DexDB / AmmDB / IdentityDB / Web3DB /
 │   │  AiDB / EntDB / EscrowDB / StakeDB / TradeLog   # feature state,
 │   │  all rebuilt deterministically by block replay
 │   └─ _keepalive_loop     # ping peers, redial seeds, sweep stale handshakes
 ├─ RPC server             # 127.0.0.1:8332, cookie Basic-auth, 214 methods
 ├─ Stratum server         # :8335 (optional --stratum), solo+pool modes
 └─ optional LAN discovery, Tor onion, --prune N
```

## 3. Block & state pipeline

```
P2P block/tx ─► net.py (framing, caps, rate limits)
            ─► node.on_message ─► Blockchain.add_block / Mempool.accept
                 ├─ check_pow (PoW-v2 digest vs height-aware bits)
                 ├─ next_work_required (spacing/resets/limit schedules)
                 ├─ script verification, UTXO spend, maturity, weight/sigops
                 ├─ feature ops replay (tokens/DEX/AMM/PoS/claims…)
                 └─ _activate (chainwork) → connect → txindex/pos/pool journals
reorg: disconnect branch → unapply journals → activate heavier branch;
       pos finality guard rejects reorg across finalized checkpoint
```

## 4. Mining dataflow

```
StratumMiner (PC) ──TCP/JSON──► alpha/stratum.py
   mining.authorize(addr[@pool], secret) → session + job loop
   mining.notify(job: prev, coinb1/2, branch, version, bits, ntime)
   mining.submit → reconstruct header → check_pow →
       solo: submit_block (full block, 100% reward)
       pool: share credit (vardiff target) → pool_state.json pro-rata;
             block win → coinbase pays pool addr, maintainer pays vested credits
```

Browser/mobile miners use `/api/minework` + `/api/submitwork` (same template path via RPC).

## 5. Web/API tier

```
alphaweb.py (ThreadingHTTP)
 ├─ static ./website/* (24 pages)
 └─ /api/* → RPCMethods proxy, per-route rate buckets,
     stats cache w/ live getconnectioncount refresh,
     scantxoutset address/scriptPubKey filter + cap + decode cache
```

Wallet flows stay client-side: web wallet signs in browser; node wallet on host; never keys→server.

## 6. Persistence layout (`<datadir>/`)

```
chain/blocks.dat     append-only length-prefixed blocks (corrupt-tail tolerant)
txindex.db           SQLite addr→tx
stratum.secret       stratum auth (gitignored)
.cookie              RPC Basic-auth credential (bitcoind-style)
pool_state.json      shares/credits/vesting
pos.json, wallet.json, prune.json, feature DBs
```

## 7. Deployment units (verified live)

| Host | Unit | Role |
|---|---|---|
| VPS | alpha-mainnet.service | node :8333/:8332, stratum :8335, datadir alpha-mainnet-data |
| VPS | alpha-mainnet-miner.service | stratum_miner 1 thread → payout alpha1qvlv… |
| VPS | alpha-validator.service | node :8343/:8342 → connect 127.0.0.1:8333 (validator datadir) |
| VPS | alphaweb-v2.service | site+API :8090 behind nginx :443 |
| AWS | alpha-seed2.service | node :8333/:8332, --connect VPS:8333 |
| AWS | alphaweb-seed2.service | site+API :8090 behind nginx :443 (failover conf) |

## 8. Trust boundaries

- RPC: localhost + cookie — not exposed publicly ✅
- Stratum: public :8335 but secret-gated ✅
- Web/API: public, read-mostly + rate-limited; wallet ops are client-signed ✅
- Validator keys: local `wallet.json`/datadir only — never uploaded ✅
- P2P: unauthenticated by design (consensus validates everything) ✅
