# Validator Security Report — Alpha Blockchain (Phase 1 audit)

## Current state: PoS validators DO NOT EXIST

`alpha/staking.py` is **not** proof-of-stake. It is a CLTV time-lock "lock and
earn" indexer: users lock ALPHA in `<n> CLTV DROP DUP HASH160 <pkh>
EQUALVERIFY CHECKSIG` outputs; rewards are paid voluntarily by a funder via
`stakedistribute` (pro-rata on locked size, paid from the caller's wallet).
Its own docstring states it is "a yield layer, not consensus."

Therefore **every validator-security requirement in the spec is currently
unmet** — there is no registry, no stake-weighted committee, no voting, no
finality, no slashing, no unbonding, no equivocation evidence format.

What exists that is reusable:
- CLTV lock primitive (consensus-enforced timelock) — can host a bond output.
- Schnorr signatures (BIP340) — usable for vote signatures once leaf/version
  checks are fixed (M-1).
- P2P message plumbing — votes need new message types.
- Coinbase reward plumbing — validator share (5% subsidy + 20% fees) needs a
  deterministic payee.
- Indexer/journal pattern — for vote/slash event indexing (non-consensus
  mirror only; consensus state must live in the chain/Utxo set or a
  deterministic commitment).

## Threat model (to be specified in Phase 2, implemented Phase 6)

| Threat | Required defense |
|---|---|
| Fake stake / double-counted bond | Bond = real UTXO consumed by staking output; set selection reads chain state, not claims |
| Duplicate votes / replay | Vote = Schnorr sig over `(chain_id, height, checkpoint_hash, set_id, epoch)`; dedup by `(validator_id, height)`; set_id binding prevents cross-epoch replay |
| Double-sign / equivocation | Two conflicting finalized votes = slashable evidence; `submit_slash_evidence` verifies both sigs on-chain |
| Forged signatures | BIP340 verify against registered validator pubkey; domain separation prefix |
| Manipulated validator set | Deterministic selection from finalized state; set version increments only via finalized transition |
| Fake validator identity | Registration binds secp256k1 key to bond UTXO; optional identity proof |
| Reward multiplication | Rewards computed from finalized checkpoint state only; pro-rata over verified votes; integer math; per-checkpoint cap = allocated pool |
| Unauthorized withdrawal | Unbonding delay + bond UTXO timelock; withdrawal key separate from vote key |
| Conflicting finality | 2/3 quorum + fork-choice rule (finalized checkpoint immutable); halt-on-conflict fail-safe |
| Long-range attack | Committee-at-height binding + weak-subjectivity checkpoint for bootstrap |
| Quorum loss | Defined safe mode: finality stalls, PoW continues, no auto-mint, operator alert |
| Key compromise | Vote key ≠ withdrawal key; rotation; slashing window limits damage |

## Design decisions required before implementation (Phase 2/6)

1. **Where does validator state live?** Options: (a) consensus extension —
   new tx types/opcodes touching UTXO set (heavier, fully trustless); (b)
   app-layer indexer + a small consensus "finality commitment" output in
   coinbase (lighter, but finality itself must still be consensus-enforced
   to satisfy "reorg can't revert finalized checkpoints"). **Recommendation:**
   minimal consensus extension for bonds/votes/finality; indexers only for UX.
2. **Bond script:** extend CLTV pattern or new opcode; must be unspendable
   except via unbond/slash paths.
3. **Vote transport:** new P2P message vs. votes-in-blocks vs. both
   (gossip + on-chain inclusion for finality).
4. **Reward distribution:** coinbase validator output → deterministic
   per-checkpoint reward UTXO tree vs. pull-claims.
5. **Parameters:** min bond, committee size, epoch length, quorum (2/3),
   unbonding delay, slash fraction, inactivity thresholds — all simulated.

## Reward-accounting correctness requirements

- Validator pool share is part of the 21M schedule — no separate mint.
- Per-checkpoint reward ≤ allocated share; distribution integer-exact;
  remainder rule defined; test property: `sum(distributions) == pool`.
- Non-voters and wrong-voters get zero; equivocators get zero + slash.
- Supply audit: total issued (miner + validator shares) ≤ 21,000,000 ALPHA at
  every height — consensus-enforced, not assumed.

## Status update — Phase 6c/6d landed (2026-11-25)

Implemented in `alpha/pos.py` + `alpha/blockchain.py` (97 tests passing):

- Validator registry (OP_RETURN), **POSBOND consensus bonds** (bare-CLTV,
  slashable — distinct from the non-consensus STK product).
- Domain-separated ECDSA attestations; gossip + **committed in-block
  POSV payloads** (reorg-journaled).
- Stake-weighted 2/3 checkpoint quorum; `finality_guard` blocks reorgs
  below finalized checkpoints.
- Equivocation → permanent slash + `confiscated_sats` accounting.
- **Bond seizure (consensus)**: bond spends may only pay owner p2pkh/
  p2wpkh, or `validator_pool_spk` when the owner is slashed. Theft and
  mixed-owner spends rejected. Seizure effective at bond unlock (CLTV);
  instant seizure is Phase 6e.
- **Reward split (consensus)**: coinbase must pay 5% subsidy + 20% fees
  to `validator_pool_spk` when configured — set on TESTNET
  (`testnet_pool.key`, gitignored); OFF on mainnet until launch decision.
- Committee sampling (`pos_committee_size`, deterministic
  sha256(pubkey‖parent-hash)); OFF everywhere pending review.
- Inactivity tracking + unbonding-delay weight exclusion.

## Verdict

The layer now exists and is adversarially tested, but remains a
**prototype**: no delegation, no on-chain reward distribution, no
instant seizure, committee unreviewed, long-range policy unspecified.
An independent audit (Phase 15, see AUDIT_READINESS.md) is mandatory
before mainnet; the CLTV staking product is still not consensus staking.
