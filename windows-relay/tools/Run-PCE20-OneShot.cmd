@echo off
rem One invocation: clean PR34 pull, offline tests, isolated Notepad++ GUI,
rem then controlled activation. Never use GitHub Actions or the main tree.
setlocal EnableExtensions
for %%I in ("%~dp0..\..") do set "ROOT=%%~fI"
if /I not "%ROOT:~-5%"==" PR34" (
  echo PCE20_ONESHOT=BLOCKED_NOT_ISOLATED_PR34
  exit /b 2
)
cd /d "%ROOT%" || exit /b 2
rem Suspend Auto Send BEFORE tests, including on detached HEAD, so the
rem previously queued diagnostic cannot be inserted into an unrelated app.
python windows-relay\desktop_native_relay.py auto-send-off
if errorlevel 1 (
  echo PCE20_ONESHOT=BLOCKED_CANNOT_PAUSE_AUTO_SEND
  exit /b 2
)
rem PR34 was intentionally created as a detached worktree. Accept HEAD,
rem but never operate from an unrelated named branch.
set "BRANCH="
for /f "delims=" %%B in ('git rev-parse --abbrev-ref HEAD') do set "BRANCH=%%B"
if /I not "%BRANCH%"=="HEAD" if /I not "%BRANCH%"=="fix/pce20-single-send-no-duplicate-20261122" (
  echo PCE20_ONESHOT=BLOCKED_WRONG_BRANCH
  exit /b 2
)
git diff --quiet || (echo PCE20_ONESHOT=BLOCKED_DIRTY_TRACKED_WORKTREE & exit /b 2)
git diff --cached --quiet || (echo PCE20_ONESHOT=BLOCKED_STAGED_CHANGES & exit /b 2)
git fetch --quiet origin fix/pce20-single-send-no-duplicate-20261122 || exit /b 2
git merge --ff-only FETCH_HEAD || exit /b 2
for /f "delims=" %%H in ('git rev-parse HEAD') do set "EXPECTED=%%H"
echo PCE20_ONESHOT_HEAD=%EXPECTED%
python windows-relay\tools\qualify_pr34_from_relay.py --expected %EXPECTED%
if errorlevel 1 (
  echo PCE20_ONESHOT=BLOCKED_OFFLINE_QUALIFICATION
  exit /b 1
)
rem Suspend unattended delivery while the isolated GUI fixture owns focus.
python windows-relay\desktop_native_relay.py auto-send-off
if errorlevel 1 exit /b 1
python windows-relay\tools\qualify_notepadpp_gui.py
if errorlevel 1 (
  echo PCE20_ONESHOT=BLOCKED_NOTEPADPP_GUI
  echo AUTO_SEND=OFF_NO_PRODUCTION_RESTART
  exit /b 1
)
rem Confirm the exact queued live test exists BEFORE changing the running engine.
python windows-relay\tools\qualify_live_native_force.py --preflight
if errorlevel 1 (
  echo PCE20_ONESHOT=BLOCKED_LIVE_TEST_PACKET_NOT_READY
  echo AUTO_SEND=OFF_NO_PRODUCTION_RESTART
  exit /b 1
)
rem Auto Send stays OFF until the live isolated-editor test proves delivery.
powershell.exe -NoProfile -ExecutionPolicy Bypass -File "windows-relay\tools\Activate-UniversalCourier-PR34.ps1" -ExpectedCommit %EXPECTED%
if errorlevel 1 (
  echo PCE20_ONESHOT=ACTIVATION_FAILED_NO_BLIND_RETRY
  exit /b 1
)
python windows-relay\tools\qualify_live_native_force.py
if errorlevel 1 (
  echo PCE20_ONESHOT=ACTIVATED_BUT_LIVE_NATIVE_FAILED
  python windows-relay\desktop_native_relay.py status
  exit /b 1
)
python windows-relay\desktop_native_relay.py status
echo PCE20_ONESHOT=COMPLETE_SEE_LIVE_NATIVE_RECEIPT
exit /b 0
