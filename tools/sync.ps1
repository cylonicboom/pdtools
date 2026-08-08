#!/usr/bin/env pwsh
# subtree wrapper driven by ../subtrees.toml. Detects nested manifests
# (subtrees.toml under a subtree's own prefix); use -Recurse to descend.
# usage:
#   tools/sync.ps1 list
#   tools/sync.ps1 status
#   tools/sync.ps1 pull  (-Prefix <name> | -All) [-Recurse]
#   tools/sync.ps1 push  (-Prefix <name> | -All) [-Recurse] [-Yes]

[CmdletBinding()]
param(
    [Parameter(Position = 0)]
    [ValidateSet('list', 'status', 'pull', 'push')]
    [string]$Command = 'list',

    [string]$Prefix,
    [switch]$All,
    [switch]$Yes,
    [switch]$Recurse
)

$ErrorActionPreference = 'Stop'
$RepoRoot = (Resolve-Path (Join-Path $PSScriptRoot '..')).Path
$RootManifest = Join-Path $RepoRoot 'subtrees.toml'

if (-not (Test-Path $RootManifest)) {
    throw "manifest not found: $RootManifest"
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

# Walk the manifest tree: for each entry in $ManifestPath, yield it augmented
# with FullPrefix (composed path from repo root) and Depth, then descend into
# any subtrees.toml under it.
function Get-SubtreeTree {
    param(
        [string]$ManifestPath,
        [string]$ParentPrefix = '',
        [int]$Depth = 0
    )
    $out = [System.Collections.Generic.List[hashtable]]::new()
    if (-not (Test-Path $ManifestPath)) { return $out }
    foreach ($r in Read-SubtreeManifest -Path $ManifestPath) {
        $full = if ($ParentPrefix) { "$ParentPrefix/$($r.prefix)" } else { $r.prefix }
        $entry = @{
            prefix     = $r.prefix
            remote     = $r.remote
            branch     = $r.branch
            notes      = $r.notes
            FullPrefix = $full
            Depth      = $Depth
        }
        $out.Add($entry)
        $childManifest = Join-Path $RepoRoot (Join-Path $full 'subtrees.toml')
        if (Test-Path $childManifest) {
            foreach ($c in Get-SubtreeTree -ManifestPath $childManifest -ParentPrefix $full -Depth ($Depth + 1)) {
                $out.Add($c)
            }
        }
    }
    return $out
}

function Get-AllSubtrees {
    return Get-SubtreeTree -ManifestPath $RootManifest
}

function Get-SubtreeByName {
    param([string]$Wanted)
    $trim = $Wanted.TrimEnd('/')
    $all = Get-AllSubtrees
    $exact = @($all | Where-Object { $_.FullPrefix -eq $trim })
    if ($exact.Count -eq 1) { return $exact[0] }
    $bare = @($all | Where-Object { $_.prefix -eq $trim })
    if ($bare.Count -eq 1) { return $bare[0] }
    if ($bare.Count -gt 1) {
        $names = ($bare | ForEach-Object { $_.FullPrefix }) -join ', '
        throw "prefix '$Wanted' is ambiguous; matches: $names"
    }
    throw "no subtree '$Wanted' in manifest tree"
}

function Get-DescendantsOf {
    param([hashtable]$Entry)
    $root = $Entry.FullPrefix
    return @(Get-AllSubtrees | Where-Object {
        $_.FullPrefix -ne $root -and $_.FullPrefix.StartsWith("$root/")
    })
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
    $rows = Get-AllSubtrees
    "{0,-40} {1,-20} {2}" -f 'prefix (nested indented)', 'branch', 'remote' | Write-Host
    "{0,-40} {1,-20} {2}" -f ('-' * 40), ('-' * 20), ('-' * 40) | Write-Host
    foreach ($r in $rows) {
        $p = (('  ' * $r.Depth) + $r.FullPrefix).PadRight(40)
        "{0} {1,-20} {2}" -f $p, $r.branch, $r.remote | Write-Host
    }
}

function Cmd-Status {
    $rows = Get-AllSubtrees
    "{0,-40} {1,-20} {2}" -f 'prefix', 'branch', 'upstream HEAD' | Write-Host
    "{0,-40} {1,-20} {2}" -f ('-' * 40), ('-' * 20), ('-' * 40) | Write-Host
    foreach ($r in $rows) {
        $head = (& git ls-remote --heads $r.remote $r.branch 2>$null | Select-Object -First 1)
        if ($head) { $head = ($head -split '\s+')[0].Substring(0, 12) } else { $head = '(unreachable)' }
        $p = (('  ' * $r.Depth) + $r.FullPrefix).PadRight(40)
        "{0} {1,-20} {2}" -f $p, $r.branch, $head | Write-Host
    }
}

# Resolve the list of subtrees a command should operate on.
# For push, pass -Reverse to get innermost-first ordering.
function Resolve-TargetList {
    param(
        [switch]$AllFlag,
        [string]$PrefixArg,
        [switch]$RecurseFlag,
        [switch]$Reverse
    )
    if ($AllFlag) {
        if ($RecurseFlag) {
            $list = @(Get-AllSubtrees)
        } else {
            $list = @(Get-AllSubtrees | Where-Object { $_.Depth -eq 0 })
        }
    }
    elseif ($PrefixArg) {
        $entry = Get-SubtreeByName -Wanted $PrefixArg
        $list = @($entry)
        if ($RecurseFlag) {
            $list += Get-DescendantsOf -Entry $entry
        }
    }
    else {
        throw "specify -Prefix <name> or -All"
    }
    if ($Reverse -and $list.Count -gt 1) {
        [array]::Reverse($list)
    }
    return , $list
}

function Cmd-Pull {
    Assert-CleanTree
    $rows = Resolve-TargetList -AllFlag:$All -PrefixArg $Prefix -RecurseFlag:$Recurse
    foreach ($r in $rows) {
        Write-Host "==== pull $($r.FullPrefix) <- $($r.remote) $($r.branch) ====" -ForegroundColor Cyan
        Invoke-Git @('subtree', 'pull', "--prefix=$($r.FullPrefix)/", $r.remote, $r.branch, '--squash')
    }
}

function Cmd-Push {
    # Reverse only matters when recursing: innermost-first ordering.
    $rows = Resolve-TargetList -AllFlag:$All -PrefixArg $Prefix -RecurseFlag:$Recurse -Reverse:$Recurse

    Write-Host "about to push the following umbrella changes upstream (in order):" -ForegroundColor Yellow
    foreach ($r in $rows) {
        Write-Host ("  {0,-40} -> {1} {2}" -f $r.FullPrefix, $r.remote, $r.branch)
    }

    if (-not $Recurse) {
        $selected = @{}
        foreach ($r in $rows) { $selected[$r.FullPrefix] = $true }
        $skipped = [System.Collections.Generic.List[string]]::new()
        foreach ($r in $rows) {
            foreach ($d in Get-DescendantsOf -Entry $r) {
                if (-not $selected.ContainsKey($d.FullPrefix)) {
                    $skipped.Add($d.FullPrefix)
                }
            }
        }
        if ($skipped.Count -gt 0) {
            Write-Host ""
            Write-Host "note: nested subtrees NOT included in this push:" -ForegroundColor Yellow
            foreach ($s in $skipped) { Write-Host "    $s" }
            Write-Host "push them first (or re-run with -Recurse) to keep their upstreams in sync."
        }
    }

    if (-not $Yes) {
        $ans = Read-Host "type 'yes' to proceed"
        if ($ans -ne 'yes') { throw "aborted" }
    }

    foreach ($r in $rows) {
        Write-Host "==== push $($r.FullPrefix) -> $($r.remote) $($r.branch) ====" -ForegroundColor Cyan
        Invoke-Git @('subtree', 'push', "--prefix=$($r.FullPrefix)/", $r.remote, $r.branch)
    }
}

switch ($Command) {
    'list'   { Cmd-List }
    'status' { Cmd-Status }
    'pull'   { Cmd-Pull }
    'push'   { Cmd-Push }
}
