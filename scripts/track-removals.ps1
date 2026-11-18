#Requires -Version 5.1
<#
.SYNOPSIS
    Compares the working tree against the pre-test baseline and reports
    exactly which lines were removed, then lets you restore them.

.DESCRIPTION
    Run with no arguments to generate REMOVED_CODE_REPORT.md (removed/modified
    lines with baseline line numbers, per file, plus restore commands).

    -Restore <path>   restore one file from the baseline
    -RestoreAll       restore every changed file from the baseline

    Fully offline. Baseline tag default: pre-test-baseline.

.EXAMPLE
    powershell -ExecutionPolicy Bypass -File scripts\track-removals.ps1
.EXAMPLE
    powershell -ExecutionPolicy Bypass -File scripts\track-removals.ps1 -Restore backend\views.py
.EXAMPLE
    powershell -ExecutionPolicy Bypass -File scripts\track-removals.ps1 -RestoreAll
#>
[CmdletBinding(DefaultParameterSetName = 'Report')]
param(
    [Parameter(ParameterSetName = 'Report')]
    [Parameter(ParameterSetName = 'RestoreOne')]
    [string]$Baseline = 'pre-test-baseline',

    [Parameter(ParameterSetName = 'Report')]
    [string]$OutFile = 'REMOVED_CODE_REPORT.md',

    [Parameter(ParameterSetName = 'RestoreOne', Mandatory = $true)]
    [string]$Restore,

    [Parameter(ParameterSetName = 'RestoreAll', Mandatory = $true)]
    [switch]$RestoreAll
)

$ErrorActionPreference = 'Stop'

# --- locate repo -------------------------------------------------------------
$repoRoot = git rev-parse --show-toplevel 2>$null
if (-not $repoRoot) { throw 'Not inside a git repository.' }
Set-Location -LiteralPath $repoRoot

# make git emit UTF-8 so non-ASCII source is not mangled
$prevEnc = [Console]::OutputEncoding
try { [Console]::OutputEncoding = [System.Text.Encoding]::UTF8 } catch { }

function Test-Baseline {
    git rev-parse --verify --quiet "$Baseline^{commit}" 2>$null | Out-Null
    return ($LASTEXITCODE -eq 0)
}

if (-not (Test-Baseline)) {
    [Console]::OutputEncoding = $prevEnc
    throw "Baseline '$Baseline' not found. Expected a tag/commit created before the test."
}

# --- restore modes -----------------------------------------------------------
if ($RestoreAll) {
    Write-Host "Restoring ALL changed files from '$Baseline' ..." -ForegroundColor Cyan
    git checkout $Baseline -- .
    if ($LASTEXITCODE -ne 0) { throw 'git checkout failed.' }
    Write-Host 'Done. Untracked files created during the test were left untouched:' -ForegroundColor Green
    $left = git status --porcelain | Where-Object { $_ -match '^\?\?' }
    if ($left) { $left | ForEach-Object { Write-Host "  $_" -ForegroundColor Yellow } }
    else { Write-Host '  (none)' }
    exit 0
}

if ($PSBoundParameters.ContainsKey('Restore')) {
    Write-Host "Restoring '$Restore' from '$Baseline' ..." -ForegroundColor Cyan
    git checkout $Baseline -- $Restore 2>&1 | Out-Null
    if ($LASTEXITCODE -ne 0) {
        [Console]::OutputEncoding = $prevEnc
        throw "Could not restore '$Restore'. Check the path exists in baseline '$Baseline'."
    }
    Write-Host "Restored: $Restore" -ForegroundColor Green
    git status --short -- $Restore
    exit 0
}

# --- report mode -------------------------------------------------------------
$diffRaw = & git --no-pager diff --no-color --no-renames -U3 $Baseline --
$diffLines = @()
if ($diffRaw) { $diffLines = (@($diffRaw) -join "`n") -split "`r?`n" }

$files = New-Object System.Collections.Generic.List[object]
$cur = $null
$inHunk = $false
$oldNo = 0
$newNo = 0

foreach ($line in $diffLines) {
    if ($line -match '^diff --git a/(.*) b/(.*)$') {
        $cur = [pscustomobject]@{
            Path    = $matches[2]
            Status  = 'MODIFIED'
            Binary  = $false
            Removed = 0
            Added   = 0
            Entries = New-Object System.Collections.Generic.List[object]
        }
        $files.Add($cur)
        $inHunk = $false
        continue
    }
    if ($null -eq $cur) { continue }

    if ($line -like 'deleted file mode*') { $cur.Status = 'DELETED'; continue }
    if ($line -like 'new file mode*')     { $cur.Status = 'ADDED';   continue }
    if ($line -like 'Binary files *')     { $cur.Binary = $true;     continue }

    if ($line -match '^@@ -(\d+)(?:,\d+)? \+(\d+)(?:,\d+)? @@') {
        $oldNo  = [int]$matches[1]
        $newNo  = [int]$matches[2]
        $inHunk = $true
        continue
    }
    if (-not $inHunk) { continue }          # skips ---/+++ headers
    if ($line -eq '\ No newline at end of file') { continue }
    if ($line.Length -eq 0) { continue }

    switch ($line[0]) {
        ' ' {
            $cur.Entries.Add(@{ Kind = 'CTX'; No = $oldNo; Text = $line.Substring(1) })
            $oldNo++; $newNo++
        }
        '-' {
            $cur.Entries.Add(@{ Kind = 'DEL'; No = $oldNo; Text = $line.Substring(1) })
            $oldNo++; $cur.Removed++
        }
        '+' {
            $cur.Entries.Add(@{ Kind = 'ADD'; No = $newNo; Text = $line.Substring(1) })
            $newNo++; $cur.Added++
        }
    }
}

# untracked files (created during the test; invisible to git diff)
$untracked = @(
    git status --porcelain |
        Where-Object { $_ -match '^\?\?' } |
        ForEach-Object { $_.Substring(3).Trim('"') }
)

# --- build report ------------------------------------------------------------
$commitLine = git log -1 --format='%h %s' $Baseline
$generated  = Get-Date -Format 'yyyy-MM-dd HH:mm'
$sb = New-Object System.Text.StringBuilder

[void]$sb.AppendLine('# Removed Code Report')
[void]$sb.AppendLine('')
[void]$sb.AppendLine("- Baseline: ``$Baseline`` ($commitLine)")
[void]$sb.AppendLine("- Generated: $generated")
[void]$sb.AppendLine("- Working tree: $repoRoot")
[void]$sb.AppendLine('')

$changed = @($files | Where-Object { $_.Status -ne 'ADDED' -or $_.Added -gt 0 })
$totalRemoved = ($files | Measure-Object -Property Removed -Sum).Sum
$totalAdded   = ($files | Measure-Object -Property Added -Sum).Sum
if ($null -eq $totalRemoved) { $totalRemoved = 0 }
if ($null -eq $totalAdded)   { $totalAdded = 0 }

if ($files.Count -eq 0 -and $untracked.Count -eq 0) {
    [void]$sb.AppendLine('**No changes detected.** The working tree matches the baseline.')
}
else {
    [void]$sb.AppendLine('## Summary')
    [void]$sb.AppendLine('')
    [void]$sb.AppendLine('| # | File | Status | Removed | Added |')
    [void]$sb.AppendLine('|---|------|--------|---------|-------|')
    $i = 0
    foreach ($f in $files) {
        $i++
        [void]$sb.AppendLine("| $i | ``$($f.Path)`` | $($f.Status) | $($f.Removed) | $($f.Added) |")
    }
    [void]$sb.AppendLine('')
    [void]$sb.AppendLine("**Totals:** $($files.Count) file(s) changed, $totalRemoved line(s) removed, $totalAdded line(s) added.")
    [void]$sb.AppendLine('')
    [void]$sb.AppendLine('---')
    [void]$sb.AppendLine('')
    [void]$sb.AppendLine('## Details')
    [void]$sb.AppendLine('')
    [void]$sb.AppendLine('Legend: line prefixed with ``-`` = baseline line removed (number = line in the ORIGINAL file),')
    [void]$sb.AppendLine('``+`` = line added during the test (number = line in the CURRENT file), no prefix = unchanged context.')
    [void]$sb.AppendLine('')

    $i = 0
    foreach ($f in $files) {
        $i++
        if ($f.Status -eq 'DELETED') {
            $head = "### $i. ``$($f.Path)`` - DELETED (whole file, $($f.Removed) lines)"
        }
        elseif ($f.Status -eq 'ADDED') {
            $head = "### $i. ``$($f.Path)`` - ADDED during test (not in baseline, $($f.Added) lines)"
        }
        else {
            $head = "### $i. ``$($f.Path)`` - MODIFIED ($($f.Removed) removed, $($f.Added) added)"
        }
        [void]$sb.AppendLine($head)
        [void]$sb.AppendLine('')

        if ($f.Binary) {
            [void]$sb.AppendLine('_Binary file changed - no line detail. Restore with the command below._')
            [void]$sb.AppendLine('')
        }
        elseif ($f.Entries.Count -eq 0) {
            [void]$sb.AppendLine('_File mode changed, content identical._')
            [void]$sb.AppendLine('')
        }
        else {
            [void]$sb.AppendLine('```diff')
            foreach ($e in $f.Entries) {
                switch ($e.Kind) {
                    'CTX' { [void]$sb.AppendLine(('   {0,4}  {1}' -f $e.No, $e.Text)) }
                    'DEL' { [void]$sb.AppendLine(('-  {0,4}  {1}' -f $e.No, $e.Text)) }
                    'ADD' { [void]$sb.AppendLine(('+  {0,4}  {1}' -f $e.No, $e.Text)) }
                }
            }
            [void]$sb.AppendLine('```')
            [void]$sb.AppendLine('')
        }

        if ($f.Status -eq 'ADDED') {
            [void]$sb.AppendLine("_This file did not exist in the baseline. Delete it manually if it should not be there._")
        }
        else {
            [void]$sb.AppendLine("**Restore this file:**")
            [void]$sb.AppendLine('')
            [void]$sb.AppendLine('```powershell')
            [void]$sb.AppendLine("git checkout $Baseline -- `"$($f.Path)`"")
            [void]$sb.AppendLine('```')
        }
        [void]$sb.AppendLine('')
    }
}

if ($untracked.Count -gt 0) {
    [void]$sb.AppendLine('---')
    [void]$sb.AppendLine('')
    [void]$sb.AppendLine('## Files created during test (untracked, not in baseline)')
    [void]$sb.AppendLine('')
    foreach ($u in $untracked) { [void]$sb.AppendLine("- ``$u``") }
    [void]$sb.AppendLine('')
}

[void]$sb.AppendLine('---')
[void]$sb.AppendLine('')
[void]$sb.AppendLine('## Restore commands')
[void]$sb.AppendLine('')
[void]$sb.AppendLine('```powershell')
[void]$sb.AppendLine('# one file')
[void]$sb.AppendLine("git checkout $Baseline -- `"path/to/file`"")
[void]$sb.AppendLine('# everything changed')
[void]$sb.AppendLine("git checkout $Baseline -- .")
[void]$sb.AppendLine('# or use this script:')
[void]$sb.AppendLine("powershell -ExecutionPolicy Bypass -File scripts\track-removals.ps1 -Restore path/to/file")
[void]$sb.AppendLine("powershell -ExecutionPolicy Bypass -File scripts\track-removals.ps1 -RestoreAll")
[void]$sb.AppendLine('```')

$outPath = if ([System.IO.Path]::IsPathRooted($OutFile)) { $OutFile } else { Join-Path $repoRoot $OutFile }
[System.IO.File]::WriteAllText($outPath, $sb.ToString(), (New-Object System.Text.UTF8Encoding($false)))

[Console]::OutputEncoding = $prevEnc

# --- console summary ---------------------------------------------------------
Write-Host ''
if ($files.Count -eq 0 -and $untracked.Count -eq 0) {
    Write-Host "No changes. Working tree matches '$Baseline'." -ForegroundColor Green
}
else {
    Write-Host "Changed files: $($files.Count) | Removed lines: $totalRemoved | Added lines: $totalAdded" -ForegroundColor Yellow
    foreach ($f in $files) {
        $color = switch ($f.Status) { 'DELETED' { 'Red' } 'ADDED' { 'Cyan' } default { 'Yellow' } }
        Write-Host ("  [{0,-8}] {1}  (-{2} +{3})" -f $f.Status, $f.Path, $f.Removed, $f.Added) -ForegroundColor $color
    }
    if ($untracked.Count -gt 0) {
        Write-Host "  [NEW     ] $($untracked.Count) untracked file(s) created during test" -ForegroundColor Cyan
        $untracked | ForEach-Object { Write-Host "             $_" -ForegroundColor Cyan }
    }
}
Write-Host ''
Write-Host "Report: $outPath" -ForegroundColor Green
Write-Host "Restore one file : powershell -ExecutionPolicy Bypass -File scripts\track-removals.ps1 -Restore <path>" -ForegroundColor DarkGray
Write-Host "Restore everything: powershell -ExecutionPolicy Bypass -File scripts\track-removals.ps1 -RestoreAll" -ForegroundColor DarkGray
Write-Host ''
