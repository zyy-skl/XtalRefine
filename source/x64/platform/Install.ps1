param([string]$Destination)
$ErrorActionPreference = 'Stop'
if ($args.Count -ne 0) { throw 'Usage: .\Install.ps1 [-Destination NEW_DIRECTORY]' }
$launcher = Join-Path $PSScriptRoot 'xtr.ps1'
if ($Destination) {
    & $launcher --install $Destination
} else {
    & $launcher --install
}
exit $LASTEXITCODE
