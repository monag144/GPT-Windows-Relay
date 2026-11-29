@echo off
rem PCE22 FORCE READ: isolated source and GUI acceptance only, NO production cutover.
setlocal EnableExtensions
for %%I in ("%~dp0..\..") do set "ROOT=%%~fI"
if /I not "%ROOT:~-5%"==" PR36" (
  echo PCE22_AUTO_READ=BLOCKED_NOT_ISOLATED_PR36
  exit /b 2
)
cd /d "%ROOT%" || exit /b 2
git diff --quiet || exit /b 2
git diff --cached --quiet || exit /b 2
git fetch --quiet origin feature/pce22-auto-read-20261128 || exit /b 2
git merge --ff-only FETCH_HEAD || exit /b 2
for /f "delims=" %%H in ('git rev-parse HEAD') do set "EXPECTED=%%H"
echo PCE22_AUTO_READ_HEAD=%EXPECTED%
python windows-relay\tools\qualify_auto_read_release.py --expected %EXPECTED%
if errorlevel 1 (
  echo PCE22_AUTO_READ=ACCEPTANCE_BLOCKED_NO_DEPLOYMENT
  exit /b 1
)
echo PCE22_AUTO_READ=QUALIFIED_NO_DEPLOYMENT
exit /b 0
