#!/usr/bin/env bash
# Alpha Blockchain Node - MAINNET
cd "$(dirname "$0")"
echo "============================================"
echo "  Alpha Blockchain Node - MAINNET"
echo "============================================"
echo "First run downloads a chain snapshot automatically."
echo "Keep this terminal open - the node must stay online."
echo "Your data is saved in ./data-mainnet"
echo
BIN=./alphad; [ -f ./alphad.exe ] && BIN=./alphad.exe
"$BIN" --chain main --datadir data-mainnet
