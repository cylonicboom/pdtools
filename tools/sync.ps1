#!/usr/bin/env pwsh
# subtree wrapper driven by ../subtrees.toml
# usage:
#   tools/sync.ps1 list
#   tools/sync.ps1 status
#   tools/sync.ps1 pull [-Prefix <name>] [-All]
#   tools/sync.ps1 push -Prefix <name> [-Yes]

[CmdletBinding()]
param(
    [Parameter(Position = 0)]
    [ValidateSet('list', 'status', 'pull', 'push')]
    [string]$Command = 'list',

    [string]$Prefix,
    [switch]$All,
    [switch]$Yes
)

$ErrorActionPreference = 'Stop'
$RepoRoot = (Resolve-Path (Join-Path $PSScriptRoot '..')).Path
$Manifest = Join-Path $RepoRoot 'subtrees.toml'

if (-not (Test-Path $Manifest)) {
    throw "manifest not found: $Manifest"
}

# minimal TOML parser for our schema (array of [[subtree]] tables with string fields)
function Read-SubtreeManifest {
    param([string]$Path)
    $entries = [System.Collections.Generic.List[hashtable]]::new()
    $current = $null
    foreach ($raw in Get-Content -LiteralPath $Path) {
        $line = $raw.Trim()
        if ($line -eq '' -or $line.StartsWith('#')) { continue }
        if ($line -eq '[[subtree]]') {
            if ($null -ne $current) { $entries.Add($current) }
            $current = @{}
            continue
        }
        if ($null -eq $current) { continue }
        if ($line -match '^(?<k>[A-Za-z_][A-Za-z0-9_]*)\s*=\s*"(?<v>.*)"\s*$') {
            $current[$Matches.k] = $Matches.v
        }
    }
    if ($null -ne $current) { $entries.Add($current) }
    return $entries
}

function Get-Subtree {
    param([string]$WantPrefix)
    $rows = Read-SubtreeManifest -Path $Manifest
    $match = $rows | Where-Object { $_.prefix -eq $WantPrefix }
    if (-not $match) { throw "no subtree '$WantPrefix' in $Manifest" }
    return $match
}

function Invoke-Git {
    param([string[]]$GitArgs)
    Push-Location $RepoRoot
    try {
        & git @GitArgs
        if ($LASTEXITCODE -ne 0) {
            throw "git $($GitArgs -join ' ') failed with exit code $LASTEXITCODE"
        }
    }
    finally {
        Pop-Location
    }
}

function Assert-CleanTree {
    Push-Location $RepoRoot
    try {
        $dirty = (& git status --porcelain)
        if ($LASTEXITCODE -ne 0) { throw "git status failed" }
        if ($dirty) {
            throw "working tree has uncommitted changes; commit or stash first"
        }
    }
    finally {
        Pop-Location
    }
}

function Cmd-List {
    $rows = Read-SubtreeManifest -Path $Manifest
    "{0,-28} {1,-20} {2}" -f 'prefix', 'branch', 'remote' | Write-Host
    "{0,-28} {1,-20} {2}" -f ('-' * 28), ('-' * 20), ('-' * 40) | Write-Host
    foreach ($r in $rows) {
        "{0,-28} {1,-20} {2}" -f $r.prefix, $r.branch, $r.remote | Write-Host
    }
}

function Cmd-Status {
    $rows = Read-SubtreeManifest -Path $Manifest
    "{0,-28} {1,-20} {2}" -f 'prefix', 'branch', 'upstream HEAD' | Write-Host
    "{0,-28} {1,-20} {2}" -f ('-' * 28), ('-' * 20), ('-' * 40) | Write-Host
    foreach ($r in $rows) {
        $head = (& git ls-remote --heads $r.remote $r.branch 2>$null | Select-Object -First 1)
        if ($head) { $head = ($head -split '\s+')[0].Substring(0, 12) } else { $head = '(unreachable)' }
        "{0,-28} {1,-20} {2}" -f $r.prefix, $r.branch, $head | Write-Host
    }
}

function Cmd-Pull {
    Assert-CleanTree
    if ($All) {
        $rows = Read-SubtreeManifest -Path $Manifest
    }
    elseif ($Prefix) {
        $rows = @( Get-Subtree -WantPrefix $Prefix )
    }
    else {
        throw "specify -Prefix <name> or -All"
    }
    foreach ($r in $rows) {
        Write-Host "==== pull $($r.prefix) <- $($r.remote) $($r.branch) ====" -ForegroundColor Cyan
        Invoke-Git @('subtree', 'pull', "--prefix=$($r.prefix)/", $r.remote, $r.branch, '--squash')
    }
}

function Cmd-Push {
    if (-not $Prefix) { throw "specify -Prefix <name>" }
    $r = Get-Subtree -WantPrefix $Prefix
    Write-Host "about to push umbrella changes for '$Prefix' upstream:" -ForegroundColor Yellow
    Write-Host "  remote = $($r.remote)"
    Write-Host "  branch = $($r.branch)"
    if (-not $Yes) {
        $ans = Read-Host "type 'yes' to proceed"
        if ($ans -ne 'yes') { throw "aborted" }
    }
    Invoke-Git @('subtree', 'push', "--prefix=$($r.prefix)/", $r.remote, $r.branch)
}

switch ($Command) {
    'list'   { Cmd-List }
    'status' { Cmd-Status }
    'pull'   { Cmd-Pull }
    'push'   { Cmd-Push }
}
