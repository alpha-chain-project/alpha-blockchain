# Mainnet validator pool

The pool script is set on mainnet. The 5% subsidy / 20% fee split does **not** apply to blocks before height **210240** (292 × 720). Those blocks paid the miner 100% and stay valid.

| | |
|---|---|
| Address | `1MhJ4VsCgwtQ41VCwZmhNt4pDwiHU65agf` |
| scriptPubKey | `76a914e301653720c1bf5668f4105a2a6aba6708fde42688ac` |
| First paying height | 210240 |
| Spend key | `mainnet_pool.key` in the repo root (gitignored WIF) |

From 210240 on, a coinbase that does not pay the pool script is rejected. The miner and both public seeds have to be running this code before that height. An old miner will build a block the upgraded nodes reject, and the chain will stall at the activation block until the miner is upgraded.

Reward claims spend a pool output and still need this key to co-sign. The key is not in git. Copy `mainnet_pool.key` onto the machine that will sign claims, and keep a backup offline. Losing it freezes the pool balance; it does not let anyone else mint coins.
