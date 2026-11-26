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

## 6. Cast attestations (posvote)

Validators attest checkpoints. With one validator your vote carries the
full bond weight; a 2/3 quorum finalizes the checkpoint.

```bash
H=$(curl -s -u "$COOKIE" -H 'content-type: application/json' \
  -d '{"jsonrpc":"2.0","id":1,"method":"getblockcount","params":[]}' \
  http://127.0.0.1:8332/ | python3 -c 'import json,sys;print(json.load(sys.stdin)["result"])')
BH=$(curl -s -u "$COOKIE" -H 'content-type: application/json' \
  -d "{\"jsonrpc\":\"2.0\",\"id\":1,\"method\":\"getblockhash\",\"params\":[$H]}" \
  http://127.0.0.1:8332/ | python3 -c 'import json,sys;print(json.load(sys.stdin)["result"])')
curl -s -u "$COOKIE" -H 'content-type: application/json' \
  -d "{\"jsonrpc\":\"2.0\",\"id\":1,\"method\":\"posvote\",\"params\":[$H,\"$BH\",\"YOUR_ALPHA1_ADDRESS\"]}" \
  http://127.0.0.1:8332/
```

Check status any time:

```bash
# validators + quorum
curl -s -u "$COOKIE" -H 'content-type: application/json' \
  -d '{"jsonrpc":"2.0","id":1,"method":"posvalidators","params":[]}' http://127.0.0.1:8332/
# finalized checkpoints
curl -s -u "$COOKIE" -H 'content-type: application/json' \
  -d '{"jsonrpc":"2.0","id":1,"method":"posfinality","params":[]}' http://127.0.0.1:8332/
```

## 7. Keep voting (automation)

Checkpoints land every 720 blocks. A cron job can attest automatically —
`posvote-cron.sh` works on any node: set `ALPHA_DATADIR` to your datadir
and `VALIDATOR_ADDRESS` to your `alpha1…` address:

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
- Bond unlocks after the `blocks` parameter — withdrawal then returns
  funds to your address.
- Rewards: with no pool spk configured on mainnet, 100% of subsidy goes
  to miners; the PoS reward split activates when `validator_pool_spk`
  is set (post-audit decision).
- Never paste your WIF anywhere except the VPS `importprivkey` call.
