@echo off
rem PCE21 FORCE READ: isolated source and GUI acceptance only, NO production cutover.
setlocal EnableExtensions
for %%I in ("%~dp0..\..") do set "ROOT=%%~fI"
if /I not "%ROOT:~-5%"==" PR35" (
  echo PCE21_FORCE_READ=BLOCKED_NOT_ISOLATED_PR35
  exit /b 2
)
cd /d "%ROOT%" || exit /b 2
git diff --quiet || exit /b 2
git diff --cached --quiet || exit /b 2
git fetch --quiet origin feature/pce21-hud-force-read-20261128 || exit /b 2
git merge --ff-only FETCH_HEAD || exit /b 2
for /f "delims=" %%H in ('git rev-parse HEAD') do set "EXPECTED=%%H"
echo PCE21_FORCE_READ_HEAD=%EXPECTED%
python windows-relay\tools\qualify_force_read_release.py --expected %EXPECTED%
if errorlevel 1 (
  echo PCE21_FORCE_READ=ACCEPTANCE_BLOCKED_NO_DEPLOYMENT
  exit /b 1
)
echo PCE21_FORCE_READ=QUALIFIED_NO_DEPLOYMENT
exit /b 0
