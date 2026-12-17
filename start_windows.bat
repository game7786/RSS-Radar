@echo off
cd /d "%~dp0"
where py >nul 2>&1
if not errorlevel 1 (
  py -3 -c "import sys;sys.exit(sys.version_info < (3,9))" >nul 2>&1
  if not errorlevel 1 (
    py -3 radar.py --open %*
    goto :end
  )
)
where python >nul 2>&1
if not errorlevel 1 (
  python -c "import sys;sys.exit(sys.version_info < (3,9))" >nul 2>&1
  if not errorlevel 1 (
    python radar.py --open %*
    goto :end
  )
)
echo Python 3.9+ is required. Install it and select "Add Python to PATH".
:end
pause
