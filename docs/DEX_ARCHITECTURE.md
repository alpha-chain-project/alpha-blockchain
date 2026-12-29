# DEX architecture

The on-chain DEX is an order book plus an AMM, both sitting on the same UTXO chain. Neither one is an EVM contract.

- Orders and trades are transactions the node indexes in `alpha/dex.py`. The public reads are `GET /api/markets`, `/api/trades`, and `/api/ohlcv`, which proxy the RPC methods `dexmarkets`, `dextrades`, and `dexohlcv`.
- AMM liquidity is `alpha/amm.py`: a deposit of both sides mints LP shares; swaps move the pool. This is a separate module from the order book.
- Tokens themselves are the token layer (`alpha/tokens.py`), not ERC-20. A market pairs those token ids.
- Fills that land in a block are subject to the same reorg rules as any other transaction. A reorg disconnects the block and the index is expected to follow the chain's undo path. There is not yet a separate indexer reorg harness that replays a DEX book across a fork; that item stays open.
- The website page `website/dex.html` is a reader of those public endpoints. It does not custody keys and it does not match orders in the browser.
