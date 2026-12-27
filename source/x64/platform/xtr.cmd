@echo off
setlocal DisableDelayedExpansion
set "DOTNET_ROOT=%~dp0.dotnet"
set "DOTNET_NOLOGO=1"
set "DOTNET_CLI_TELEMETRY_OPTOUT=1"
if not exist "%DOTNET_ROOT%\dotnet.exe" (
  echo Missing .NET runtime. Extract the entire Windows zip before running. 1>&2
  exit /b 2
)
"%DOTNET_ROOT%\dotnet.exe" "%~dp0app\XtalRefine.dll" %*
exit /b %errorlevel%
