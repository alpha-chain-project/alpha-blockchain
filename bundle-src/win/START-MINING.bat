@echo off
title Alpha Miner - MAINNET
cd /d "%~dp0"
setlocal EnableDelayedExpansion
echo ============================================
echo   ALPHA MINER
echo   Download, extract, double-click this file
echo ============================================
echo.
echo This file does four things:
echo   1. Asks for the address that should receive coins
echo   2. Asks how many CPU threads to use
echo   3. Opens the node in a second window
echo   4. Starts mining
echo.
echo Keep both windows open. Closing this window stops mining.
echo Get a free address: https://alphacoin.network/wallet.html
echo.
set /p ADDR=Paste your ALPHA address (alpha1...):
if "%ADDR%"=="" (
  echo [X] No address. Nothing was started.
  pause
  exit /b 1
)
echo.
echo This PC has %NUMBER_OF_PROCESSORS% logical processors.
echo More threads mine faster and make the PC hotter.
echo The graphics card is used too, when its hash matches the node.
echo Press Enter to use every processor on this PC.
set /p THREADS=How many threads? Press Enter for %NUMBER_OF_PROCESSORS%:
if "%THREADS%"=="" set "THREADS=%NUMBER_OF_PROCESSORS%"
set /a THREADS=%THREADS% 2>nul
if %THREADS% LSS 1 set THREADS=1
if %THREADS% GTR %NUMBER_OF_PROCESSORS% set THREADS=%NUMBER_OF_PROCESSORS%
echo.
echo Mining with %THREADS% thread(s) to %ADDR%
echo.
echo [1/2] Node window...
netstat -ano | findstr "127.0.0.1:8332" | findstr "LISTENING" >nul
if errorlevel 1 (
  start "Alpha Node - KEEP THIS OPEN" cmd /k "alphad.exe --chain main --datadir data-mainnet"
  echo     First start downloads the chain and can take several minutes.
  echo     Waiting until the node is ready...
  set /a WAITED=0
  :waitnode
  netstat -ano | findstr "127.0.0.1:8332" | findstr "LISTENING" >nul
  if not errorlevel 1 goto nodeready
  timeout /t 5 /nobreak >nul
  set /a WAITED+=5
  echo     Still starting the node... !WAITED! seconds
  if !WAITED! GEQ 600 (
    echo [X] The node did not open. Leave the node window open and read the lines in it.
    pause
    exit /b 1
  )
  goto waitnode
  :nodeready
  echo     Node is ready.
) else (
  echo     A node is already running. This miner will use it.
)
tasklist /FI "IMAGENAME eq mine_alpha.exe" | find /I "mine_alpha.exe" >nul
if not errorlevel 1 (
  echo A miner is already running. Close that window first.
  pause
  exit /b 1
)
echo [2/2] Mining. Press Ctrl+C here to stop.
echo ============================================
mine_alpha.exe --rpcport 8332 --datadir data-mainnet --address %ADDR% --threads %THREADS%
echo.
echo Miner stopped.
pause
