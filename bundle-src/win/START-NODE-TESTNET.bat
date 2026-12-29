@echo off
title Alpha Blockchain Node - TESTNET
cd /d "%~dp0"
alphad.exe --chain test --datadir data-testnet --port 20333 --rpcport 20332
pause
