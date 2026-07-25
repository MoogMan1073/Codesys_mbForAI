@echo off
REM Copy the help pages worth sending back into .\samples, ready to zip.
REM
REM   collect_samples.bat "C:\ProgramData\CODESYS\Offline Help\en"
REM
REM Any extra arguments are passed straight through, e.g.
REM   collect_samples.bat "C:\ProgramData\CODESYS\Offline Help\en" --zip
REM   collect_samples.bat "%HELP%" --corpus output\sample --max-per-area 40
REM
REM The logic lives in collect_samples.py so it is covered by the test suite;
REM this wrapper only finds a Python to run it with.

setlocal
set SCRIPT=%~dp0collect_samples.py

if "%~1"=="" (
    echo Usage: collect_samples.bat "C:\path\to\CODESYS Help" [options]
    exit /b 2
)

where python >nul 2>nul
if %ERRORLEVEL%==0 (
    python "%SCRIPT%" %*
    exit /b %ERRORLEVEL%
)

where py >nul 2>nul
if %ERRORLEVEL%==0 (
    py -3 "%SCRIPT%" %*
    exit /b %ERRORLEVEL%
)

echo ERROR: no Python found on PATH. Install Python 3, or run:
echo     python collect_samples.py "%~1"
exit /b 3
