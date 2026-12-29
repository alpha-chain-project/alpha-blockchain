# EVM evaluation — decision

Alpha does not add an EVM.

The live chain is a Bitcoin-derived UTXO ledger: script, witness, Taproot, and the PoS finality layer in `alpha/pos.py`. An EVM would be a second execution engine with its own state root, gas schedule, and a new consensus surface on a chain that is already producing mainnet blocks.

Contracts people ask about (tokens, DEX, escrow) are implemented as script and OP_RETURN modules (`alpha/tokens.py`, `alpha/dex.py`, `alpha/amm.py`, `alpha/escrow.py`), not as bytecode. That keeps one validation path.

Revisit only if a future upgrade can ship the EVM behind an activation height the way PoW-v2 and the validator pool were shipped, with vectors and a stated state-root rule. Until that design exists, "no EVM" is the decision.
