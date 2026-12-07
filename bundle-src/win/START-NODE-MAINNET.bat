@echo off
title Alpha Blockchain Node - MAINNET
cd /d "%~dp0"
echo ============================================
echo   Alpha Blockchain Node - MAINNET
echo ============================================
echo First run downloads a chain snapshot automatically.
echo Keep this window open - the node must stay online.
echo.
alphad.exe --chain main --datadir data-mainnet
pause
