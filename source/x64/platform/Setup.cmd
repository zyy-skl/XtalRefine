@echo off
setlocal DisableDelayedExpansion
call "%~dp0Install.cmd"
set "result=%errorlevel%"
echo.
if not "%result%"=="0" echo See README.md for help with GPU or cuBLAS setup.
pause
exit /b %result%
