@echo off
title Alpha Validator Setup - MAINNET
cd /d "%~dp0"
setlocal EnableDelayedExpansion
set "CLI=alpha_cli.exe --chain main --datadir data-mainnet"
echo ============================================================
echo   ALPHA VALIDATOR SETUP - MAINNET
echo   Easy mode - just follow the prompts, no typing commands
echo ============================================================
echo.
echo This wizard will:
echo   1. Check your node is running
echo   2. Create your validator address
echo   3. Bond 100 ALPHA (after you send the coins)
echo   4. Bind your post-quantum key (required on mainnet)
echo.
pause
echo [1/5] Checking your node...
%CLI% getblockcount >nul 2>&1
if errorlevel 1 (
  echo.
  echo [X] Node not reachable.
  echo     Run START-NODE-MAINNET.bat first, wait until it
  echo     finishes syncing, then run this wizard again.
  pause
  exit /b 1
)
echo     [OK] Node is online.
echo.
echo [2/5] Creating your validator address...
set "VALADDR="
for /f "usebackq delims=" %%A in (`%CLI% getnewaddress 2^>nul`) do set "VALADDR=%%A"
if "%VALADDR%"=="" (
  echo [X] Could not create an address - is the node fully synced?
  pause
  exit /b 1
)
echo.
echo     ==================================================
echo       YOUR VALIDATOR ADDRESS:
echo       %VALADDR%
echo     ==================================================
echo.
echo >>> ACTION NEEDED <<<
echo   1. Open https://68.178.163.58.sslip.io/wallet.html
echo   2. Unlock your wallet
echo   3. SEND at least 105 ALPHA to the address above
echo   4. Wait ~10-20 minutes for ~100 confirmations
echo.
pause
echo [3/5] Bonding 100 ALPHA - locks your stake, registers you...
%CLI% posbond 100 "%VALADDR%" 1000
if errorlevel 1 (
  echo.
  echo [X] Bond failed - most likely your coins have not reached
  echo     100 confirmations yet. Wait a bit and run this wizard again.
  pause
  exit /b 1
)
echo     [OK] Bond transaction sent. Waiting for confirmation...
echo.
:waitbond
timeout /t 30 /nobreak >nul
%CLI% posinfo > "%TEMP%\alpha_posinfo.json" 2>nul
findstr /c:"\"validators\": 1" "%TEMP%\alpha_posinfo.json" >nul
if errorlevel 1 (
  echo     still confirming - waiting another 30s...
  goto waitbond
)
echo     [OK] You are now a registered validator!
echo.
echo [4/5] Binding your post-quantum key (REQUIRED on mainnet)...
%CLI% posregisterpq "%VALADDR%"
echo     [OK] PQ key bound - your votes will be quantum-secure.
echo.
echo [5/5] Setup complete!
echo.
echo NEXT STEPS:
echo   - Keep START-NODE-MAINNET.bat running 24/7 to earn rewards
echo   - Attest every ~720 blocks to earn your full share
echo   - Technical voting guide: https://68.178.163.58.sslip.io/validators.html
echo   - Check status anytime:
echo       alpha_cli.exe posinfo --chain main --datadir data-mainnet
echo.
pause
