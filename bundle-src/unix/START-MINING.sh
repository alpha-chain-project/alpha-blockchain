#!/usr/bin/env bash
# Alpha Miner - MAINNET. Extract, then run this file.
cd "$(dirname "$0")"
echo "============================================"
echo "  ALPHA MINER"
echo "  Extract this folder, then run this file"
echo "============================================"
echo
echo "1. Address that receives coins"
echo "2. How many CPU threads to use"
echo "3. Node starts, then mining starts"
echo
echo "Get a free address: https://alphacoin.network/wallet.html"
echo
read -rp "Paste your ALPHA address (alpha1...): " ADDR
if [ -z "$ADDR" ]; then echo "[X] No address. Nothing was started."; exit 1; fi

CORES="$(getconf _NPROCESSORS_ONLN 2>/dev/null || nproc 2>/dev/null || echo 2)"
HALF=$((CORES / 2)); [ "$HALF" -lt 1 ] && HALF=1
echo
echo "This PC has $CORES logical processors."
echo "More threads mine faster and make the PC hotter."
read -rp "How many threads? Press Enter for $HALF: " THREADS
THREADS="${THREADS:-$HALF}"
case "$THREADS" in
  ''|*[!0-9]*) THREADS="$HALF" ;;
esac
[ "$THREADS" -lt 1 ] && THREADS=1
[ "$THREADS" -gt "$CORES" ] && THREADS="$CORES"
echo "Mining with $THREADS thread(s) to $ADDR"
echo

BIN=./alphad; [ -f ./alphad.exe ] && BIN=./alphad.exe
echo "[1/2] Starting the node (log: node.log)..."
"$BIN" --chain main --datadir data-mainnet > node.log 2>&1 &
sleep 20

MBIN=./mine_alpha; [ -f ./mine_alpha.exe ] && MBIN=./mine_alpha.exe
echo "[2/2] Mining. Press Ctrl+C to stop."
"$MBIN" --rpcport 8332 --datadir data-mainnet --address "$ADDR" --threads "$THREADS"
