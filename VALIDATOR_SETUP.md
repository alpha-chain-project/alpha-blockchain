# Alpha Validator Setup — Mainnet (self-custody)

Run a bonded PoS validator on the Alpha mainnet **without sharing your
private key with anyone** — including the operator.

**Two ways to run the commands:**

- **Self-hosted (recommended for public validators):** run your own node
  (`python alphad.py --chain main --datadir ./data-mainnet`) and issue the
  RPC calls against *your* node. RPC is localhost-only, so this is the only
  option unless you are the node operator.
- **Operator path (the project VPS):** the commands below were written for
  the VPS node (`~/alpha-v2-data-main`, RPC on `127.0.0.1:8332`). Only use
  this if you operate that node.

PoS is enabled on mainnet. Checkpoint interval: **720 blocks**
(~24 h at the 120 s target). Minimum bond: **100 ALPHA**.

## 0. Prerequisites

**Self-hosted path — install the node first:**

```bash
# 1. get the code (either way)
git clone https://github.com/alpha-chain-project/alpha-blockchain.git
# …or download https://github.com/alpha-chain-project/alpha-blockchain/archive/refs/heads/master.zip and extract

cd alpha-blockchain

# 2. dependencies (Python 3.9+ required; only external package is cryptography)
pip install -r requirements.txt

# 3. start the node — first run auto-downloads a chain snapshot (bootstrap)
python alphad.py --chain main --datadir ./data-mainnet
```

Leave it running; wait until its height matches the public explorer. RPC is
on `127.0.0.1:8332` with cookie auth at `./data-mainnet/.cookie`.

**Then you need:**

- A synced mainnet node — your own (above), or the VPS node (`alpha-mainnet.service`)
- ≥ 100 ALPHA spendable on that node's wallet (coinbase outputs need
  **>100 confirmations** before they are spendable — check the explorer)

## 1. Get your WIF (never share it)

Browser wallet → your address → **Show WIF** → copy the `K/L/5…` string.
This is the private key — anyone holding it controls the coins.

## 2. Get shell access to your node

**Self-hosted:** you are already on the machine running `alphad.py`.

**VPS (operator only):**

```bash
ssh alphabetin@68.178.163.58
```

## 3. Import the key into the node wallet

Set `COOKIE` to your node's cookie file first — `./data-mainnet/.cookie`
for a self-hosted node, `~/alpha-v2-data-main/.cookie` on the VPS:

```bash
COOKIE=$(cat ./data-mainnet/.cookie)   # adjust path for your datadir
curl -s -u "$COOKIE" -H 'content-type: application/json' \
  -d '{"jsonrpc":"2.0","id":1,"method":"importprivkey","params":["PASTE_WIF_HERE"]}' \
  http://127.0.0.1:8332/
```

(If your node uses a different `--rpcport`, replace `8332` accordingly.)

Expected result: `{"result":"alpha1…","error":null}` — the returned
address must match your wallet address.

> ⚠️ The WIF will sit in `~/.bash_history`. After importing, run
> `history -c` (or prefix the command with a space and keep
> `HISTCONTROL=ignorespace`).

## 4. Verify the wallet sees your funds

```bash
curl -s -u "$COOKIE" -H 'content-type: application/json' \
  -d '{"jsonrpc":"2.0","id":1,"method":"getwalletinfo","params":[]}' \
  http://127.0.0.1:8332/
```

`balance` should show your spendable ALPHA (mature UTXOs only).

## 5. Bond 100 ALPHA (registers the validator automatically)

```bash
curl -s -u "$COOKIE" -H 'content-type: application/json' \
  -d '{"jsonrpc":"2.0","id":1,"method":"posbond","params":[100,"YOUR_ALPHA1_ADDRESS",1000]}' \
  http://127.0.0.1:8332/
```

- `100` — bond amount in ALPHA (min is 100)
- `YOUR_ALPHA1_ADDRESS` — your `alpha1…` address
- `1000` — blocks until the bond unlocks (~33 h at 120 s blocks)

The transaction carries the POSBOND output + register payload — your
validator pubkey is registered on-chain in the same tx. Wait ~1 block,
then verify:

```bash
curl -s -u "$COOKIE" -H 'content-type: application/json' \
  -d '{"jsonrpc":"2.0","id":1,"method":"posinfo","params":[]}' \
  http://127.0.0.1:8332/
```

`validators` should be `1`.

### Top up — stake more later

To increase your bond, just run `posbond` again — each bond is a separate
POSBOND position and your eligible weight adds up. You do **not** need to
re-register (your pubkey is already on-chain):

```bash
curl -s -u "$COOKIE" -H 'content-type: application/json' \
  -d '{"jsonrpc":"2.0","id":1,"method":"posbond","params":[500,"YOUR_ALPHA1_ADDRESS",1000]}' \
  http://127.0.0.1:8332/
# bonded weight is now 600 ALPHA (100 + 500) if the first bond was 100
```

### Withdraw your bond

After the unlock height passes, sweep every matured position back to your
address (no signature needed — consensus enforces owner-only payouts):

```bash
curl -s -u "$COOKIE" -H 'content-type: application/json' \
  -d '{"jsonrpc":"2.0","id":1,"method":"poswithdraw","params":["YOUR_ALPHA1_ADDRESS"]}' \
  http://127.0.0.1:8332/
# omit the address to sweep ALL matured positions (one tx per owner)
```

## 5b. Delegate instead of validating (no votes, still earn)

Bond your ALPHA to a registered validator — your stake boosts their voting
weight and you earn **80% of the rewards attributable to your delegated
bond** (operator keeps 20%). You keep withdrawal rights; rewards pay to
your bond-owner address via OP_CLAIMD.

```bash
curl -s -u "$COOKIE" -H 'content-type: application/json' \
  -d '{"jsonrpc":"2.0","id":1,"method":"posbond","params":[250,"YOUR_ALPHA1_ADDRESS",1000,"VALIDATOR_ALPHA1_ADDRESS"]}' \
  http://127.0.0.1:8332/
```

- `VALIDATOR_ALPHA1_ADDRESS` — the validator's bond address (must be a
  registered validator; resolved on-chain — you don't need their keys)
- Top-up works identically: run the same command again
- Withdraw with `poswithdraw "YOUR_ALPHA1_ADDRESS"` after unlock
- **Risk:** delegated bonds are slashed if the validator equivocates —
  you share the operator's misbehavior risk. Pick established validators.

## 5c. Bind the post-quantum key (REQUIRED on mainnet)

Mainnet accepts **only hybrid post-quantum attestations**
(`pos_require_pq = true`). A bonded validator still **cannot vote**
until an ML-DSA-65 key is bound to its pubkey. Run this **after** the
bond transaction has ~1 confirmation:

```bash
curl -s -u "$COOKIE" -H 'content-type: application/json' \
  -d '{"jsonrpc":"2.0","id":1,"method":"posregisterpq","params":["YOUR_ALPHA1_ADDRESS"]}' \
  http://127.0.0.1:8332/
```

- Generates a fresh PQ keypair **inside the node wallet** and publishes
  the binding (OP_REGISTER_PQ) — the secret never leaves the node.
- Wait ~1 confirmation, then `posvote` works.
- Each call binds a **new** key — only repeat if you intend to rotate.
- If you skip this, `posvote` fails with *"validator has no PQ key
  bound — run posregisterpq first"*.

## 6. Cast attestations (posvote)

Validators attest checkpoints. With one validator your vote carries the
full bond weight; a 2/3 quorum finalizes the checkpoint.

A vote is accepted only on a checkpoint height (mainnet: a multiple of
720). Use the latest checkpoint, not the current tip:

```bash
H=$(curl -s -u "$COOKIE" -H 'content-type: application/json' \
  -d '{"jsonrpc":"2.0","id":1,"method":"getblockcount","params":[]}' \
  http://127.0.0.1:8332/ | python3 -c 'import json,sys;print(json.load(sys.stdin)["result"])')
CKPT=$((H - H % 720))
BH=$(curl -s -u "$COOKIE" -H 'content-type: application/json' \
  -d "{\"jsonrpc\":\"2.0\",\"id\":1,\"method\":\"getblockhash\",\"params\":[$CKPT]}" \
  http://127.0.0.1:8332/ | python3 -c 'import json,sys;print(json.load(sys.stdin)["result"])')
curl -s -u "$COOKIE" -H 'content-type: application/json' \
  -d "{\"jsonrpc\":\"2.0\",\"id\":1,\"method\":\"posvote\",\"params\":[$CKPT,\"$BH\",\"YOUR_ALPHA1_ADDRESS\"]}" \
  http://127.0.0.1:8332/
```

Check status any time:

```bash
# validators + quorum (PQ binding shows under each validator's "pq")
curl -s -u "$COOKIE" -H 'content-type: application/json' \
  -d '{"jsonrpc":"2.0","id":1,"method":"posvalidators","params":[]}' http://127.0.0.1:8332/
# finalized checkpoints
curl -s -u "$COOKIE" -H 'content-type: application/json' \
  -d '{"jsonrpc":"2.0","id":1,"method":"posfinality","params":[]}' http://127.0.0.1:8332/
```

## 7. Keep voting (automation)

Checkpoints land every 720 blocks. A cron job can attest automatically —
`posvote-cron.sh` works on any node: set `ALPHA_DATADIR` to your datadir,
`ALPHA_RPCPORT` to the node RPC port, and `VALIDATOR_ADDRESS` to your
`alpha1…` address. It attests the latest checkpoint still inside the
vote window:

```bash
export ALPHA_DATADIR=./data-mainnet
export VALIDATOR_ADDRESS=alpha1…
crontab -e
# every 10 min:
*/10 * * * * /path/to/alpha-blockchain/scripts/posvote-cron.sh
```

## Notes

- **Bond owner = your address** — slashable if you equivocate (sign two
  different checkpoints at the same height). Vote honestly.
- Bond unlocks after the `blocks` parameter — `poswithdraw` returns
  funds to your address once matured.
- Rewards: mainnet pool script is set (`1MhJ4VsCgwtQ41VCwZmhNt4pDwiHU65agf`).
  Blocks before height 210240 pay the miner 100%. From 210240 the coinbase
  pays 5% of subsidy and 20% of fees to the pool. Delegated-weight rewards
  split 80% delegator (OP_CLAIMD) / 20% operator (`pos_delegator_share_bps`).
  See `docs/MAINNET_POOL.md`.
- Never paste your WIF anywhere except the VPS `importprivkey` call.
