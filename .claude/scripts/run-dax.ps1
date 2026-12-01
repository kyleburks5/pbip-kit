# Read-only: run the DAX query in a file against the open Desktop model (ADOMD client shipped with Desktop).
# Usage: run-dax.ps1 -File <query.dax> [-Port <port>] [-ProcessId <PBIDesktop pid>]
#   v1.13.2: no port needed: pbik finds the open Desktop's port from its running processes and fails at once when
#   Desktop is closed (never a remembered port: that is a closed Desktop's). Two Desktops open: pass -ProcessId.
# Every run asks pbik whether a query may run here (privacy mode, data class, the live lock). When queries may only see
# the made-up model, the open model must carry the PBIK_Synthetic mark, or nothing runs.
param([Parameter(Mandatory)][string]$File, [int]$Port = 0, [int]$ProcessId = 0)
$ErrorActionPreference = 'Stop'
[Console]::OutputEncoding = [Text.Encoding]::UTF8  # callers decode UTF-8
$root = Resolve-Path (Join-Path $PSScriptRoot '..\..')
$pbik = Join-Path $root 'tools\pbik\pbik.py'
$py = (Get-Command python -ErrorAction SilentlyContinue)
if (-not $py) { $py = (Get-Command py -ErrorAction SilentlyContinue) }
if (-not $py) { Write-Output "ERROR: Python isn't on PATH, so the safety check can't run and no query ran"; exit 1 }
$why = & $py.Source $pbik project class --guard dax --root $root 2>&1 | Out-String
if ($LASTEXITCODE -ne 0) { Write-Output ("ERROR: " + $why.Trim()); exit 1 }
$madeUpOnly = $why -match 'made-up model only'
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
