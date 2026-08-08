# pd-fojo-v.4-share shell activation. Idempotent; safe to re-source.
# Usage: . .\activate.ps1   (then `deactivate-fojo` to restore)

$root = (Resolve-Path $PSScriptRoot).Path

if ($env:FOJO_ROOT -eq $root) {
    Write-Host "fojo env already active at $root"
    return
}

$script:_FOJO_OLD_PATH      = $env:PATH
$script:_FOJO_OLD_PD        = $env:PD
$script:_FOJO_OLD_PD_ROMFILE = $env:PD_ROMFILE
$script:_FOJO_OLD_FOJO_ROOT = $env:FOJO_ROOT

$sep = [System.IO.Path]::PathSeparator
$bins = @(
    (Join-Path $root 'docker-caroll/bin'),
    (Join-Path $root 'docker-caroll/pdtools/bin')
)
foreach ($b in $bins) {
    if (-not ($env:PATH -split [Regex]::Escape($sep) | Where-Object { $_ -eq $b })) {
        $env:PATH = "$b$sep$env:PATH"
    }
}

$env:FOJO_ROOT  = $root
$env:PD         = Join-Path $root 'pd-fojo'
$env:PD_ROMFILE = Join-Path $root 'pd-fojo-v.4.0-basedir/pd.ntsc-final.z64'

function global:deactivate-fojo {
    $env:PATH       = $script:_FOJO_OLD_PATH
    $env:PD         = $script:_FOJO_OLD_PD
    $env:PD_ROMFILE = $script:_FOJO_OLD_PD_ROMFILE
    $env:FOJO_ROOT  = $script:_FOJO_OLD_FOJO_ROOT
    Remove-Item Function:\deactivate-fojo
    Write-Host "fojo env deactivated"
}

Write-Host "fojo env active"
Write-Host "  FOJO_ROOT   = $env:FOJO_ROOT"
Write-Host "  PD          = $env:PD"
Write-Host "  PD_ROMFILE  = $env:PD_ROMFILE"
Write-Host "  PATH        = (prepended docker-caroll/bin and docker-caroll/pdtools/bin)"
Write-Host "run  deactivate-fojo  to restore"
