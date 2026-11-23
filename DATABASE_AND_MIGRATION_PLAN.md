# Database & Migration Plan — Alpha Blockchain

## 1. Current storage inventory

| Store | File/location | Engine | Contents | Notes |
|---|---|---|---|---|
| Chain blocks | `<datadir>/chain/blocks.dat` | custom append-log (u32 len + block) | all blocks | `load_chain`/`save_chain` rewrites file — **O(chain) rewrite on shutdown**; prune support exists |
| UTXO set | in-memory `Blockchain.utxo` (+ snapshot hooks) | dict | all unspent outputs | Rebuilt by replay; `load_utxo_snapshot` trusts base hash w/o proof |
| Block index | in-memory `chain.index` | dict | headers/entries | Rebuilt on load |
| Tx index | `<datadir>/txindex.db` (via `txindex.py`) | SQLite | addr→tx history | **Outputs-only backfill** — spent inputs unresolvable historically |
| Meta-protocol DBs | per-product SQLite (tokens/dex/amm/escrow/web3/ai/enterprise/staking/ausd) | SQLite | indexed OP_RETURN state | Journals for undo; several buggy `unapply` paths |
| Wallet | `<datadir>/wallet.json` | JSON | keys/seed (plaintext unless encrypted) | See WS-1 |
| RPC cookie | `<datadir>/.cookie` | text | auth | 0600 attempted |
| Pool/getwork state | memory only | — | shares, work templates | Lost on restart (MS-2) |
| Stratum sessions/jobs | memory | — | miner sessions | Ephemeral OK |
| Support tickets | `~/alpha-data/support.db` or `SUPPORT_DB` | SQLite | web form submissions | Outside datadir |
| Mobile | device SecureStore/AsyncStorage | — | WIF | See WS-9 |

## 2. Issues found

1. **blocks.dat rewrite-on-save** — `save_chain` rewrites the whole file;
   at scale this is slow and risky (crash mid-write). Migrate to append-only
   writes + periodic compaction, or leveldb-style store.
2. **UTXO snapshot trust** — `load_utxo_snapshot` must verify the snapshot
   against a finalized checkpoint (ties into L2) or be removed/disabled.
3. **txindex incomplete history** — fix by indexing spends at connect time
   (record prevout→spending tx) so outgoing history is complete; backfill
   script for existing chains.
4. **Indexer rollback bugs** — journals must be transactional per block;
   add reorg-consistency harness; schema-version every DB.
5. **Wallet plaintext** — encrypted-only storage (WS-1); consider SQLite or
   keeping JSON but only ciphertext + MAC.
6. **Pool state volatility** — persist shares/payouts (SQLite) so restarts
   don't lose miner credits.
7. **No backups/DR** — define snapshot/backup procedure (chain + indexes +
   wallet), restore drill, and document RPO/RTO.
8. ** secrets in DB/env** — support.db, referral db, bot db contain PII-ish
   tickets; env secrets documented; move to secret manager.

## 3. Target schema changes (Phase 4+)

- `schema_version` table in every SQLite DB; migrations run at open.
- txindex: add `spends` table `(spent_txid, spent_vout, spending_txid, height)`
  populated during `_connect_block`; backfill optional.
- indexers: unify journal format `(height, txid, op, payload)` in a single
  `journal` table per DB for deterministic revert; commit per block.
- pool: `shares(workid, addr, nonces_count, accepted)` + `payouts(addr,
  amount_sats, status, height)` tables.
- wallet: `wallet.json` v2 = `{version, cipher, kdf, iv, ciphertext, mac}`;
  watch-only mode = addresses+labels only.
- Add `features` table/config for per-network gating (AUSD off, etc.).

## 4. Migration strategy

- All changes are **backward-compatible reads**: old DBs open read-only,
  migrate on first write or via `alpha_cli migratedb`.
- blocks.dat: keep format (length-prefixed blocks) — it's append-friendly;
  just stop full-rewrite saves (append + fsync; rebuild index on load).
- No destructive migration without backup; every migration has a tested
  rollback path.
- Mainnet/regtest/testnet datadirs stay separate; new params → **new chain**,
  so no in-place consensus migration needed (fresh datadir).

## 5. Backup & recovery (to document in Phase 14)

- Backup set: `wallet.json` (encrypted), `chain/` (or assumeutxo snapshot +
  recent blocks), all `*.db`, config. Never back up `.cookie`.
- Recovery: restore files → node replays/indexes → verify chainwork tip +
  finalized checkpoint (L2) before serving.
- Test: quarterly restore drill; document in `docs/OPERATIONS.md`.

## 6. Open questions

- Keep custom blocks.dat format or adopt an embedded KV (e.g., LevelDB via
  `plyvel` — adds native dep; or pure-Python `shelve`/SQLite blocks index)?
- Single SQLite file per product vs. one `alpha.db` with tables — prefer
  separate files (isolation, independent rebuild).
- Retention policy for txindex/meta-protocol history (full vs. pruned index).
