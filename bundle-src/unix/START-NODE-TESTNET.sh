#!/usr/bin/env bash
# Alpha Blockchain Node - TESTNET (test coins have NO value)
cd "$(dirname "$0")"
BIN=./alphad; [ -f ./alphad.exe ] && BIN=./alphad.exe
"$BIN" --chain test --datadir data-testnet --port 20333 --rpcport 20332
