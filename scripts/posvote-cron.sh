#!/usr/bin/env bash
# posvote-cron.sh — attest the current checkpoint as a registered
# validator. Run from cron on the VPS (see VALIDATOR_SETUP.md §7).
# Set VALIDATOR_ADDRESS to your alpha1… address once.
set -uo pipefail

DATADIR="${ALPHA_DATADIR:-$HOME/alpha-v2-data-main}"
RPCPORT="${ALPHA_RPCPORT:-8332}"
RPC="http://127.0.0.1:${RPCPORT}/"
VALIDATOR_ADDRESS="${VALIDATOR_ADDRESS:?set VALIDATOR_ADDRESS=alpha1...}"
COOKIE=$(cat "$DATADIR/.cookie")

rpc() { curl -s -m10 -u "$COOKIE" -H 'content-type: application/json' \
  -d "{\"jsonrpc\":\"2.0\",\"id\":1,\"method\":\"$1\",\"params\":$2}" "$RPC"; }

H=$(rpc getblockcount '[]' | python3 -c 'import json,sys;print(json.load(sys.stdin)["result"])' 2>/dev/null) || exit 0
BH=$(rpc getblockhash "[$H]" | python3 -c 'import json,sys;print(json.load(sys.stdin)["result"])' 2>/dev/null) || exit 0
INTERVAL=$(rpc posinfo '[]' | python3 -c 'import json,sys;print(json.load(sys.stdin)["result"].get("checkpoint_interval") or 720)' 2>/dev/null) || INTERVAL=720

# Attest the latest checkpoint still inside the finality window.
# A 10-minute cron will miss the exact checkpoint height, so do not
# require the tip itself to be divisible by the interval.
CKPT=$((H - (H % INTERVAL)))
[ "$CKPT" -gt 0 ] || exit 0
BH=$(rpc getblockhash "[$CKPT]" | python3 -c 'import json,sys;print(json.load(sys.stdin)["result"])' 2>/dev/null) || exit 0

rpc posvote "[$CKPT,\"$BH\",\"$VALIDATOR_ADDRESS\"]"
