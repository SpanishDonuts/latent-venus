@echo off
chcp 65001 >nul
setlocal EnableExtensions

rem ---------------------------------------------------------------------------
rem  S9 one-click tool launcher (pure ASCII on purpose).
rem  cmd.exe mis-parses UTF-8 multi-byte lines inside .bat files, which silently
rem  drops menu entries. All Chinese UI therefore lives in tools\s9_tool.py.
rem ---------------------------------------------------------------------------

set "PYTHONIOENCODING=utf-8"
set "ROOT=%~dp0"
if "%ROOT:~-1%"=="\" set "ROOT=%ROOT:~0,-1%"
set "BASE_DIR=%ROOT%\01_state8_base"
set "TOOL=%BASE_DIR%\tools\s9_tool.py"

if not exist "%TOOL%" (
    echo [ERROR] tool not found: "%TOOL%"
    exit /b 1
)

set "PY_EXE="
set "PY_ARG="

where python >nul 2>nul
if not errorlevel 1 (
    python -V >nul 2>nul
    if not errorlevel 1 (
        set "PY_EXE=python"
        goto :check_deps
    )
)

where py >nul 2>nul
if not errorlevel 1 (
    py -3 -V >nul 2>nul
    if not errorlevel 1 (
        set "PY_EXE=py"
        set "PY_ARG=-3"
        goto :check_deps
    )
)

if exist "C:\Program Files\Python314\python.exe" (
    set "PY_EXE=C:\Program Files\Python314\python.exe"
    goto :check_deps
)

echo [ERROR] Python 3 interpreter not found.
echo         Install Python 3, then run: pip install pyserial capstone keystone-engine
exit /b 1

:check_deps
"%PY_EXE%" %PY_ARG% -X utf8 -c "import serial, capstone, keystone" >nul 2>nul
if errorlevel 1 (
    echo [ERROR] missing Python dependencies ^(pyserial, capstone, keystone-engine^).
    echo         Run: "%PY_EXE%" %PY_ARG% -m pip install pyserial capstone keystone-engine
    exit /b 1
)

"%PY_EXE%" %PY_ARG% -X utf8 "%TOOL%" %*
set "RC=%ERRORLEVEL%"
endlocal & exit /b %RC%
