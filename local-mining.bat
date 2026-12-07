@echo off
REM ============================================================
REM  Alpha local mining — mainnet
REM  1) SSH tunnel 127.0.0.1:18335 -> VPS stratum :8335
REM  2) six single-thread stratum miners (6 CPU cores)
REM  Payout: alpha1qvlvwyvh2natw7ale4sawrn920fer4uae033qj9
REM  Secret read from stratum.secret (gitignored — never share)
REM ============================================================
cd /d "%~dp0"

REM --- stratum secret ---
set /p STRATUM_PASS=<stratum.secret
if "%STRATUM_PASS%"=="" (echo stratum.secret missing or empty & pause & exit /b 1)

REM --- tunnel (skip if already listening) ---
netstat -an | findstr "127.0.0.1:18335" | findstr LISTENING >nul
if errorlevel 1 (
  echo Starting SSH tunnel 127.0.0.1:18335 -^> VPS :8335 ...
  start "alpha-tunnel" /min ssh -N -L 18335:127.0.0.1:8335 -o ServerAliveInterval=30 -o ServerAliveCountMax=3 -o ExitOnForwardFailure=yes -o BatchMode=yes alphabetin@68.178.163.58
  timeout /t 3 /nobreak >nul
) else (
  echo Tunnel already running on 18335.
)

REM --- miners: 6 x 1 thread ---
for /l %%i in (1,1,6) do (
  start "alpha-miner-%%i" /min python -u stratum_miner.py --host 127.0.0.1 --port 18335 --address alpha1qvlvwyvh2natw7ale4sawrn920fer4uae033qj9 --password %STRATUM_PASS% --threads 1
)
echo Started 6 miners - each in its own minimized window.
echo Close those windows (or taskkill /f /im python.exe) to stop mining.
pause
