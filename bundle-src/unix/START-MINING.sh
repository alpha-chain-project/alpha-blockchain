#!/usr/bin/env bash
# Alpha Miner - MAINNET (easy mode)
cd "$(dirname "$0")"
echo "============================================"
echo "  Alpha Blockchain Miner - MAINNET"
echo "============================================"
echo "Rewards go to YOUR Alpha address. Get one free at:"
echo "  https://68.178.163.58.sslip.io/wallet.html"
echo
read -rp "Paste your ALPHA payout address (alpha1...): " ADDR
if [ -z "$ADDR" ]; then echo "[X] No address - cancelled."; exit 1; fi

echo
echo "[1/2] Starting your node in the background..."
BIN=./alphad; [ -f ./alphad.exe ] && BIN=./alphad.exe
"$BIN" --chain main --datadir data-mainnet > node.log 2>&1 &
echo "    Node started (log: node.log). Waiting 20 seconds..."
sleep 20

echo
echo "[2/2] Starting miner - rewards go to: $ADDR"
echo "Press Ctrl+C to stop mining (node keeps running)."
MBIN=./mine_alpha; [ -f ./mine_alpha.exe ] && MBIN=./mine_alpha.exe
"$MBIN" --rpcport 8332 --datadir data-mainnet --address "$ADDR" --threads 0
