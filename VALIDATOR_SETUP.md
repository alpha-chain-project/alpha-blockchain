# Alpha Validator Setup — Mainnet (self-custody)

Run a bonded PoS validator on the Alpha mainnet **without sharing your
private key with anyone** — including the operator. All commands run on
the VPS node itself; the RPC port is localhost-only.

PoS is enabled on mainnet. Checkpoint interval: **720 blocks**
(~24 h at the 120 s target). Minimum bond: **100 ALPHA**.

## 0. Prerequisites

- Mainnet node running (`alpha-mainnet.service` on the VPS)
- Your ALPHA in the browser wallet (coinbase outputs must have
  **>100 confirmations** before they are spendable — check the explorer)

## 1. Get your WIF (never share it)

Browser wallet → your address → **Show WIF** → copy the `K/L/5…` string.
This is the private key — anyone holding it controls the coins.

## 2. SSH into the VPS

```bash
ssh alphabetin@68.178.163.58
```

## 3. Import the key into the node wallet

```bash
COOKIE=$(cat ~/alpha-v2-data-main/.cookie)
curl -s -u "$COOKIE" -H 'content-type: application/json' \
  -d '{"jsonrpc":"2.0","id":1,"method":"importprivkey","params":["PASTE_WIF_HERE"]}' \
  http://127.0.0.1:8332/
```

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

Checkpoints land every 720 blocks. A cron job can attest automatically:

```bash
crontab -e
# every 10 min:
*/10 * * * * /home/alphabetin/alpha-v2/scripts/posvote-cron.sh
```

(A small wrapper script that runs the step-6 commands; ask for it if you
want me to add `scripts/posvote-cron.sh` to the repo.)

## Notes

- **Bond owner = your address** — slashable if you equivocate (sign two
  different checkpoints at the same height). Vote honestly.
- Bond unlocks after the `blocks` parameter — withdrawal then returns
  funds to your address.
- Rewards: with no pool spk configured on mainnet, 100% of subsidy goes
  to miners; the PoS reward split activates when `validator_pool_spk`
  is set (post-audit decision).
- Never paste your WIF anywhere except the VPS `importprivkey` call.
