# PowerShell entry point for paths containing spaces or shell metacharacters.
param()
$ErrorActionPreference = 'Stop'
$dotnet = Join-Path $PSScriptRoot '.dotnet\dotnet.exe'
$dll = Join-Path $PSScriptRoot 'app\XtalRefine.dll'
if (!(Test-Path -LiteralPath $dotnet -PathType Leaf) -or !(Test-Path -LiteralPath $dll -PathType Leaf)) {
    throw 'Missing runtime or application. Extract the entire Windows zip first.'
}
& $dotnet $dll @args
exit $LASTEXITCODE
