@echo off
title Alpha Miner - MAINNET
cd /d "%~dp0"
echo ============================================
echo   Alpha Blockchain Miner - MAINNET
echo ============================================
echo Rewards go to YOUR Alpha address. Get one free at:
echo   https://68.178.163.58.sslip.io/wallet.html
echo.
set /p ADDR=Paste your ALPHA payout address (alpha1...):
if "%ADDR%"=="" ( echo [X] No address - cancelled. & pause & exit /b 1 )
echo.
echo [1/2] Starting your node in a separate window...
start "Alpha Node - KEEP THIS OPEN" cmd /k "alphad.exe --chain main --datadir data-mainnet"
echo     Waiting 20 seconds for the node to start...
timeout /t 20 /nobreak >nul
echo.
echo [2/2] Starting miner - rewards go to: %ADDR%
echo Press Ctrl+C in THIS window to stop mining.
echo ============================================
mine_alpha.exe --rpcport 8332 --datadir data-mainnet --address %ADDR% --threads 0
pause
