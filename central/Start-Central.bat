@echo off
setlocal
cd /d "%~dp0" || exit /b 1
if not exist ".venv\Scripts\python.exe" (
    py -3.14 -m venv .venv || goto fail
)
set "PY=.venv\Scripts\python.exe"
"%PY%" -c "import sys; assert sys.version_info[:2]==(3,14)" || goto fail
"%PY%" -c "from importlib.metadata import version; assert all(version(n)==v for n,v in (s.split('==') for s in open('requirements.txt').read().splitlines() if s))" 2>nul
if errorlevel 1 (
    "%PY%" -m pip install -r requirements.txt || goto fail
)
"%PY%" -m unittest discover -s tests -v || goto fail
"%PY%" run_central.py || goto fail
exit /b 0
:fail
echo Central stopped. Check the error above and verify Python 3.14 is installed.
pause
exit /b 1
