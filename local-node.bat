@echo off
REM ============================================================
REM  Alpha local node — mainnet
REM  Syncs with the public network via 68.178.163.58
REM  RPC: 127.0.0.1:8332 (cookie auth in data-mainnet-local\.cookie)
REM ============================================================
cd /d "%~dp0"
title Alpha Node (mainnet)
python alphad.py --chain main --connect 68.178.163.58 --datadir "data-mainnet-local" --port 8333 --rpcport 8332
pause
