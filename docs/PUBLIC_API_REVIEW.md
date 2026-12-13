# Public HTTP API review

Scope: `alphaweb.py` route allowlist. This is an internal review of the code, not a third-party pentest.

What is exposed: read-only chain data (`stats`, `blocks`, `block`, `tx`, `txs`, `mempool`, `search`, `address`, `balances`, `utxos`, `tokens`, `pos`, `peers`), market reads (`markets`, `trades`, `ohlcv`), `version`, and three write-ish public actions: `broadcast` (`sendrawtransaction`), `minework`/`submitwork`, and the support-ticket insert.

What is not exposed: the handler does not forward arbitrary RPC method names. Wallet methods (`dumpprivkey`, `sendtoaddress`, wallet passphrases) are not on this allowlist. Those stay on the authenticated localhost RPC.

Controls already in the handler:

- Per-IP, per-route rate limit. The bucket is the route class, not the full path, so `/api/address/<each>` cannot mint a new bucket.
- POST body capped at 1 MiB.
- `X-Forwarded-For` is trusted only when the socket peer is loopback.

Accepted public risk: `broadcast` and `minework` are unauthenticated on purpose (anyone may relay a signed tx or request work). They are rate-limited. The support form writes a local sqlite file; message length is capped.

Not closed by this review: an external firm test of the same surface, and load numbers under a public flood. Those stay open on the roadmap.
