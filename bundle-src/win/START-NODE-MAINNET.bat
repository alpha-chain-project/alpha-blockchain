@echo off
title Alpha Blockchain Node - MAINNET
cd /d "%~dp0"
REM A mouse click in this window freezes the node (QuickEdit). Turn it off.
powershell -NoProfile -Command "Add-Type -Name A -Namespace C -MemberDefinition '[DllImport(\"kernel32.dll\")] public static extern System.IntPtr GetStdHandle(int n); [DllImport(\"kernel32.dll\")] public static extern bool GetConsoleMode(System.IntPtr h, out uint m); [DllImport(\"kernel32.dll\")] public static extern bool SetConsoleMode(System.IntPtr h, uint m);'; $h=[C.A]::GetStdHandle(-10); $m=0; [void][C.A]::GetConsoleMode($h,[ref]$m); $m=($m -band (-bnot 64)) -bor 128; [void][C.A]::SetConsoleMode($h,$m)" >nul 2>&1
echo ============================================
echo   Alpha Blockchain Node - MAINNET
echo ============================================
echo Keep this window open. Do not click in it and do not press keys.
echo A click pauses the node. Closing this window stops the validator.
echo.
netstat -ano | findstr "127.0.0.1:8332" | findstr "LISTENING" >nul
if not errorlevel 1 (
  echo This node is already running in another window.
  echo Leave that window open. Pressing a key here only closes this check.
  pause
  exit /b 0
)
echo First run downloads a chain snapshot, then loads it.
echo Leave this window open. That can take several minutes.
echo.
alphad.exe --chain main --datadir data-mainnet
echo.
echo Node stopped. The lines above say why.
echo This window closes only after you press a key.
pause
