# Read-only: run the DAX query in a file against the open Desktop model (ADOMD client shipped with Desktop).
# Usage: run-dax.ps1 -File <query.dax> [-Port <port>] [-ProcessId <PBIDesktop pid>] [-Root <project folder>]
#   v1.13.2: no port needed: pbik finds the open Desktop's port from its running processes and fails at once when
#   Desktop is closed (never a remembered port: that is a closed Desktop's). Two Desktops open: pass -ProcessId.
# Every run asks pbik whether a query may run here (privacy mode, data class, the live lock). When queries may only see
# the made-up model, the open model must carry the PBIK_Synthetic mark, or nothing runs.
#
# The known-number check (v1.13.3): run-dax.ps1 -Measure "[Revenue]" -Known <number> -Name <plain name>
#   the one thing the live lock allows: one measure reference (pbik checks it is nothing else), read and compared
#   here; the real value is shown only in a window on the person's screen, and the only line printed is
#   "VERDICT: matches" or "VERDICT: about X% off". No value is ever printed, logged or written to a file.
param([string]$File = '', [int]$Port = 0, [int]$ProcessId = 0, [string]$Root = '', [string]$Measure = '',
      [double]$Known = [double]::NaN, [string]$Name = '')
$ErrorActionPreference = 'Stop'
[Console]::OutputEncoding = [Text.Encoding]::UTF8  # callers decode UTF-8
$kit = Resolve-Path (Join-Path $PSScriptRoot '..\..')
$pbik = Join-Path $kit 'tools\pbik\pbik.py'
# the project whose rules apply: -Root, else the current folder when it is a project (a linked project has no copy of
# this script), else the kit folder this script sits in (a copied project)
if ($Root) { $proj = $Root }
elseif (Test-Path (Join-Path (Get-Location) 'design\specs\project.json')) { $proj = (Get-Location).Path }
else { $proj = $kit }
$py = (Get-Command python -ErrorAction SilentlyContinue)
if (-not $py) { $py = (Get-Command py -ErrorAction SilentlyContinue) }
if (-not $py) { Write-Output "ERROR: Python isn't on PATH, so the safety check can't run and no query ran"; exit 1 }
$knownMode = [bool]$Measure
if ($knownMode -and [double]::IsNaN($Known)) { Write-Output "ERROR: the number check needs -Known"; exit 1 }
if (-not $knownMode -and -not $File) { Write-Output "ERROR: give -File <query.dax>"; exit 1 }
if ($knownMode) {
    $why = & $py.Source $pbik project class --guard known-number --measure $Measure --root $proj 2>&1 | Out-String
} else {
    $why = & $py.Source $pbik project class --guard dax --root $proj 2>&1 | Out-String
}
if ($LASTEXITCODE -ne 0) { Write-Output ("ERROR: " + $why.Trim()); exit 1 }
$madeUpOnly = (-not $knownMode) -and ($why -match 'made-up model only')
if ($Port -le 0) {
    $pargs = @($pbik, 'desktop', 'port')
    if ($ProcessId -gt 0) { $pargs += @('--pid', "$ProcessId") }
    $found = & $py.Source @pargs 2>&1 | Out-String
    if ($LASTEXITCODE -ne 0) { Write-Output ("ERROR: " + ($found.Trim() -replace '^pbik: ', '')); exit 1 }
    $Port = [int]($found.Trim())
}
$sep = ' ' + [char]0xA6 + ' '  # the file is read as ANSI by PowerShell 5.1, so no literal non-ASCII here
$procs = @(Get-Process PBIDesktop -ErrorAction SilentlyContinue)
if ($procs.Count -eq 0) { Write-Output "ERROR: Open the report in Desktop first: Power BI Desktop isn't running"; exit 1 }
$exe = $procs[0].Path
if ($ProcessId -gt 0) { $exe = ($procs | Where-Object { $_.Id -eq $ProcessId } | Select-Object -First 1).Path; if (-not $exe) { $exe = $procs[0].Path } }
try { Add-Type -Path (Join-Path (Split-Path $exe) 'Microsoft.PowerBI.AdomdClient.dll') } catch [System.Reflection.ReflectionTypeLoadException] { }  # v1.13.1: Desktop 2.160 loads only the client types
$conn = New-Object Microsoft.AnalysisServices.AdomdClient.AdomdConnection "Data Source=localhost:$Port"
$conn.Open()
try {
    if ($knownMode) {
        $cmd = $conn.CreateCommand(); $cmd.CommandTimeout = 300
        $cmd.CommandText = "EVALUATE ROW ( ""v"", $Measure )"
        $r = $cmd.ExecuteReader(); $got = $r.Read(); $raw = if ($got) { $r.GetValue(0) } else { $null }; $r.Close()
        if ($null -eq $raw) { Write-Output "ERROR: the live model gave no number for it"; exit 1 }
        $actual = [double]$raw
        if ($Known -eq 0) { $verdict = if ([math]::Abs($actual) -lt 1e-9) { 'matches' } else { "doesn't match (you said 0)" } }
        else {
            $off = [math]::Abs($actual - $Known) / [math]::Abs($Known)
            if ($off -le 0.005) { $verdict = 'matches' }
            else {
                $pct = if ($off -ge 0.1) { [math]::Round($off * 100) } else { [math]::Round($off * 100, 1) }
                $verdict = "about $pct% off"
            }
        }
        # the real value, on the person's screen only
        Add-Type -AssemblyName System.Windows.Forms
        $label = if ($Name) { $Name } else { $Measure }
        $msg = "$label`n`nThe live report shows: {0:N2}`nYou said: {1:N2}`n`nResult: $verdict.`n`nOnly you see these numbers: the chat is told only the result." -f $actual, $Known
        [void][System.Windows.Forms.MessageBox]::Show($msg, 'Check the number', 'OK', 'Information')
        $actual = $null; $raw = $null
        Write-Output "VERDICT: $verdict"
        exit 0
    }
    if ($madeUpOnly) {
        # the open model must be a pbik made-up model (annotation PBIK_Synthetic on the model)
        $chk = $conn.CreateCommand()
        $chk.CommandText = "SELECT [Name] FROM `$SYSTEM.TMSCHEMA_ANNOTATIONS WHERE [Name] = 'PBIK_Synthetic'"
        $cr = $chk.ExecuteReader(); $isMadeUp = $cr.Read(); $cr.Close()
        if (-not $isMadeUp) {
            Write-Output "ERROR: the model open in Desktop isn't the made-up model, and this project's queries may only see made-up data: no query ran"
            exit 1
        }
    }
    $cmd = $conn.CreateCommand(); $cmd.CommandText = [IO.File]::ReadAllText($File); $cmd.CommandTimeout = 300
    $r = $cmd.ExecuteReader()
    while ($r.Read()) {
        $vals = for ($i = 0; $i -lt $r.FieldCount; $i++) { $v = $r.GetValue($i); if ($null -eq $v) { '(blank)' } else { "$v" } }
        Write-Output ($vals -join $sep)
        Write-Output '----'
    }
    $r.Close()
} catch { Write-Output "ERROR: $($_.Exception.Message)" } finally { $conn.Close() }
