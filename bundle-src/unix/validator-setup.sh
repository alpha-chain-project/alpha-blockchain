#!/usr/bin/env bash
# Alpha Validator Setup - MAINNET (easy mode)
cd "$(dirname "$0")"
CLI_BIN=./alpha_cli; [ -f ./alpha_cli.exe ] && CLI_BIN=./alpha_cli.exe
CLI="$CLI_BIN --chain main --datadir data-mainnet"

echo "============================================================"
echo "  ALPHA VALIDATOR SETUP - MAINNET"
echo "  Easy mode - just follow the prompts"
echo "============================================================"
echo
echo "This wizard will:"
echo "  1. Check your node is running"
echo "  2. Create your validator address"
echo "  3. Bond 100 ALPHA (after you send the coins)"
echo "  4. Bind your post-quantum key (required on mainnet)"
echo
read -rp "Press ENTER to start..."

echo
echo "[1/5] Checking your node..."
if ! $CLI getblockcount >/dev/null 2>&1; then
  echo "[X] Node not reachable."
  echo "    Run the START-NODE script first, wait until it"
  echo "    finishes syncing, then run this wizard again."
  exit 1
fi
echo "    [OK] Node is online."

echo
echo "[2/5] Creating your validator address..."
VALADDR=$($CLI getnewaddress 2>/dev/null | tail -1)
if [ -z "$VALADDR" ]; then
  echo "[X] Could not create an address - is the node fully synced?"
  exit 1
fi

echo
echo "    =================================================="
echo "      YOUR VALIDATOR ADDRESS:"
echo "      $VALADDR"
echo "    =================================================="
echo
echo ">>> ACTION NEEDED <<<"
echo "  1. Open https://alphacoin.network/wallet.html"
echo "  2. Unlock your wallet"
echo "  3. SEND at least 105 ALPHA to the address above"
echo "  4. Wait ~10-20 minutes for ~100 confirmations"
echo
read -rp "Press ENTER when you have sent the coins and they have confirmed..."

BEFORE=$($CLI posinfo 2>/dev/null | python3 -c 'import json,sys; print(json.load(sys.stdin).get("validators",0))' 2>/dev/null || echo 0)

echo
echo "[3/5] Bonding 100 ALPHA - locks your stake, registers you..."
if ! $CLI posbond 100 "$VALADDR" 1000; then
  echo
  echo "[X] Bond failed - most likely your coins have not reached"
  echo "    100 confirmations yet. Wait a bit and run this again."
  exit 1
fi
echo "    [OK] Bond transaction sent. Waiting for confirmation..."
echo
echo "    (checking every 30s - this can take a few minutes)"
until [ "$($CLI posinfo 2>/dev/null | python3 -c 'import json,sys; print(json.load(sys.stdin).get("validators",0))' 2>/dev/null || echo 0)" -gt "$BEFORE" ]; do
  sleep 30
done
echo "    [OK] You are now a registered validator!"

echo
echo "[4/5] Binding your post-quantum key (REQUIRED on mainnet)..."
$CLI posregisterpq "$VALADDR"
echo "    [OK] PQ key bound - your votes will be quantum-secure."

echo
echo "[5/5] Setup complete!"
echo
echo "NEXT STEPS:"
echo "  - Keep the node running 24/7 to earn rewards"
echo "  - Attest every ~720 blocks to earn your full share"
echo "  - Technical voting guide: https://alphacoin.network/validators.html"
echo "  - Check status anytime:"
echo "      ./alpha_cli posinfo --chain main --datadir data-mainnet"
echo
