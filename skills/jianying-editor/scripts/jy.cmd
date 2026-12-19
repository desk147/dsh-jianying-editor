@echo off
setlocal
set PYTHONUTF8=1
set PYTHONIOENCODING=utf-8
rem Prefer a self-contained runtime inside the package, then a sibling runtime.
rem JY_SKILL_PYTHON can point at any Python executable with the requirements installed.
set "PY=%~dp0..\..\..\runtime\venv\Scripts\python.exe"
if defined JY_SKILL_PYTHON set "PY=%JY_SKILL_PYTHON%"
if not exist "%PY%" set "PY=%~dp0..\..\..\..\runtime\venv\Scripts\python.exe"
if not exist "%PY%" (
  echo Jianying editor skill runtime not found. Create runtime\venv in the package or set JY_SKILL_PYTHON. 1>&2
  exit /b 1
)
"%PY%" "%~dp0jy.py" %*
