@echo off
rem PCE22 fast resume. REUSE existing PR36; no worktree creation or deletion.
rem Check only AUTO READ unit/real-window acceptance, then switch the singleton.
setlocal EnableExtensions
for %%I in ("%~dp0..\\..") do set "ROOT=%%~fI"
if /I not "%ROOT:~-5%"==" PR36" (
  echo PCE22_RESUME=NOT_PR36_WORKTREE
  exit /b 2
)
cd /d "%ROOT%" || exit /b 2
git rev-parse --is-inside-work-tree >nul 2>nul || (
  echo PCE22_RESUME=EXISTING_DIRECTORY_IS_NOT_A_GIT_WORKTREE
  exit /b 2
)
git diff --quiet || exit /b 2
git diff --cached --quiet || exit /b 2
git fetch --quiet origin feature/pce22-auto-read-20261128 || exit /b 2
git merge --ff-only FETCH_HEAD || exit /b 2
for /f "delims=" %%H in ('git rev-parse HEAD') do set "EXPECTED=%%H"
echo PCE22_RESUME_SOURCE=%EXPECTED%
python -m py_compile windows-relay\desktop_native_relay.py windows-relay\hud.py windows-relay\tests\test_auto_read.py windows-relay\tools\qualify_auto_read_gui.py
if errorlevel 1 (echo PCE22_RESUME=PYTHON_COMPILE_FAILED_NO_RESTART & exit /b 1)
python -m unittest discover -s windows-relay/tests -p test_auto_read.py
if errorlevel 1 (echo PCE22_RESUME=UNIT_FAILED_NO_RESTART & exit /b 1)
python windows-relay\tools\qualify_auto_read_gui.py
if errorlevel 1 (echo PCE22_RESUME=AUTO_READ_GUI_FAILED_NO_RESTART & exit /b 1)
powershell.exe -NoProfile -ExecutionPolicy Bypass -File "windows-relay\tools\Activate-AutoRead-Fast-PR36.ps1" -ExpectedCommit %EXPECTED%
if errorlevel 1 (echo PCE22_RESUME=ACTIVATION_FAILED_REVIEW_RECEIPT & exit /b 1)
python windows-relay\desktop_native_relay.py status
if errorlevel 1 (echo PCE22_RESUME=STATUS_FAILED & exit /b 1)
echo PCE22_RESUME=ACTIVE_AUTO_READ_OFF_AUTO_SEND_OFF
exit /b 0
