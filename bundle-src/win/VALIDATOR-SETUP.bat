@echo off
title Alpha Validator Setup - MAINNET
cd /d "%~dp0"
setlocal EnableDelayedExpansion
set "CLI=alpha_cli.exe --chain main --datadir data-mainnet"
set "ADDRFILE=%~dp0validator-address.txt"
echo ============================================================
echo   ALPHA VALIDATOR SETUP - MAINNET
echo ============================================================
echo.
echo WHAT A VALIDATOR IS
echo   The validator is this PC's node, not a website account.
echo   START-NODE-MAINNET.bat must stay open. That window is the
echo   validator process. This wizard only bonds from that node.
echo.
echo WHERE THE KEY IS
echo   The address below already has its private key inside
echo   this folder: data-mainnet\wallet.json
echo   There is no separate seed phrase unless you created one.
echo   Back up that wallet.json file, and write down the key once:
echo     alpha_cli.exe dumpprivkey YOUR_ADDRESS --chain main --datadir data-mainnet
echo   Anyone with that key or that file controls the stake.
echo.
echo COINS
echo   Only coins inside THIS node wallet can be bonded.
echo   Coins in the website wallet, or on another address, stay
echo   there until you send at least 105 ALPHA to the address below.
echo   You do have to transfer. The node cannot see coins it does
echo   not hold.
echo.
echo UNSTAKE LATER
echo   The bond locks for 1000 blocks after it confirms.
echo   After that height, on this same PC, with this same wallet:
echo     alpha_cli.exe poswithdraw "YOUR_ADDRESS" --chain main --datadir data-mainnet
echo   The coins come back to this address. Without wallet.json
echo   or the private key, you cannot withdraw.
echo.
echo This window stays open. Bonding starts by itself after
echo 105 ALPHA on the address below has 100 confirmations.
echo.
echo [1/5] Checking your node...
%CLI% getblockcount > "%TEMP%\alpha_height.txt" 2>"%TEMP%\alpha_cli_err.txt"
if errorlevel 1 (
  echo.
  echo [X] Node not reachable.
  type "%TEMP%\alpha_cli_err.txt"
  echo.
  echo Start START-NODE-MAINNET.bat in this same folder and leave
  echo that window open. Do not click inside it or press keys there.
  echo A click freezes the node. A second node window will exit.
  pause
  exit /b 1
)
set /p HEIGHT=<"%TEMP%\alpha_height.txt"
echo     [OK] Node is online. Height !HEIGHT!
echo     Leave the node window open until the height matches the
echo     block count on https://alphacoin.network/
echo.
echo [2/5] Validator address...
if exist "%ADDRFILE%" (
  set /p VALADDR=<"%ADDRFILE%"
) else (
  %CLI% getnewaddress > "%ADDRFILE%" 2>"%TEMP%\alpha_cli_err.txt"
  if errorlevel 1 (
    echo [X] Could not create an address.
    type "%TEMP%\alpha_cli_err.txt"
    pause
    exit /b 1
  )
  set /p VALADDR=<"%ADDRFILE%"
)
echo.
echo     ==================================================
echo       YOUR VALIDATOR ADDRESS:
echo       !VALADDR!
echo     ==================================================
echo.
echo Send at least 105 ALPHA to that address from your wallet:
echo   https://alphacoin.network/wallet.html
echo.
echo Waiting for 100 confirmations. This window checks every 30s.
echo Do not press a key. Ctrl+C stops the wizard only.
echo.
:waitbal
for /f "delims=" %%H in ('%CLI% getblockcount 2^>nul') do set "HEIGHT=%%H"
for /f "delims=" %%B in ('%CLI% getbalance 100 2^>nul') do set "BAL=%%B"
if "!BAL!"=="" set "BAL=0"
echo     height !HEIGHT!    confirmed balance !BAL! ALPHA    need 105
powershell -NoProfile -Command "try { if ([double]'!BAL!' -ge 105) { exit 0 } else { exit 1 } } catch { exit 1 }"
if errorlevel 1 (
  timeout /t 30 /nobreak >nul
  goto waitbal
)
for /f %%V in ('powershell -NoProfile -Command "$j = (& alpha_cli.exe posinfo --chain main --datadir data-mainnet | Out-String | ConvertFrom-Json); if ($j.validators -ne $null) { $j.validators } elseif ($j.result.validators -ne $null) { $j.result.validators } else { 0 }"') do set "BEFORE=%%V"
echo.
echo [3/5] Bonding 100 ALPHA...
%CLI% posbond 100 "!VALADDR!" 1000
if errorlevel 1 (
  echo [X] Bond was rejected. Waiting, then trying again.
  timeout /t 60 /nobreak >nul
  goto waitbal
)
echo     [OK] Bond sent. Waiting until the node sees your validator...
echo.
:waitbond
timeout /t 30 /nobreak >nul
for /f %%V in ('powershell -NoProfile -Command "$j = (& alpha_cli.exe posinfo --chain main --datadir data-mainnet | Out-String | ConvertFrom-Json); if ($j.validators -ne $null) { $j.validators } elseif ($j.result.validators -ne $null) { $j.result.validators } else { 0 }"') do set "NOW=%%V"
if "!NOW!"=="" set "NOW=0"
if !NOW! LEQ !BEFORE! (
  echo     still confirming...
  goto waitbond
)
echo     [OK] Validator is registered.
echo.
echo [4/5] Binding your post-quantum key...
%CLI% posregisterpq "!VALADDR!"
if errorlevel 1 (
  echo [X] PQ bind failed. Run this wizard again after the bond confirms.
  pause
  exit /b 1
)
echo     [OK] PQ key bound.
echo.
echo [5/5] Setup complete.
echo Keep START-NODE-MAINNET.bat open. Do not click inside that window.
echo Attest about every 720 blocks. Status: alpha_cli.exe posinfo --chain main --datadir data-mainnet
echo.
pause
