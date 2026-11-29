@echo off
rem PCE21.3 explicit preview cutover: qualify exact PR35 HEAD, then switch native runtime.
rem Production repository remains untouched; Auto Send stays OFF.
setlocal EnableExtensions
for %%I in ("%~dp0..\..") do set "ROOT=%%~fI"
if /I not "%ROOT:~-5%"==" PR35" (
  echo PCE21_LIVE=BLOCKED_NOT_ISOLATED_PR35
  exit /b 2
)
cd /d "%ROOT%" || exit /b 2
git diff --quiet || exit /b 2
git diff --cached --quiet || exit /b 2
call "windows-relay\tools\Run-PCE21-ForceRead-Qual.cmd"
if errorlevel 1 (
  echo PCE21_LIVE=BLOCKED_ACCEPTANCE_NO_RESTART
  exit /b 1
)
for /f "delims=" %%H in ('git rev-parse HEAD') do set "EXPECTED=%%H"
echo PCE21_LIVE_QUALIFIED_HEAD=%EXPECTED%
powershell.exe -NoProfile -ExecutionPolicy Bypass -File "windows-relay\tools\Activate-ForceRead-PR35.ps1" -ExpectedCommit %EXPECTED%
if errorlevel 1 (
  echo PCE21_LIVE=ACTIVATION_FAILED_REVIEW_STATE_BEFORE_RETRY
  exit /b 1
)
python windows-relay\desktop_native_relay.py status
if errorlevel 1 (
  echo PCE21_LIVE=STATUS_UNVERIFIED
  exit /b 1
)
echo PCE21_LIVE=PREVIEW_ACTIVE_AUTO_SEND_OFF
exit /b 0
