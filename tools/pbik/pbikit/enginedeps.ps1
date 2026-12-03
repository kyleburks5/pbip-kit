# v1.13.7: the exact dependencies of a model, read from the Power BI engine with no data.
# Usage: enginedeps.ps1 -Port <engine port> -Tmsl <file.json> -Name <PBIK_Deps_...> -Out <file.json> [-Exe <PBIDesktop.exe>]
# The TMSL file (written by pbik, enginedeps.py) holds a copy of the model's definition with every table empty: no data
# source, no partition that can refresh, no connection. It is created as a separate, temporary database on the open
# Desktop's engine, recalculated (Calculate only: nothing is read), asked for its dependencies (INFO.CALCDEPENDENCY,
# else the DISCOVER_CALC_DEPENDENCY view) and deleted. The person's own open model is never touched: every command
# names the temporary database, whose name must start with PBIK_Deps_.
param([int]$Port, [string]$Tmsl, [string]$Name, [string]$Out, [string]$Exe = '')
$ErrorActionPreference = 'Stop'
[Console]::OutputEncoding = [Text.Encoding]::UTF8
if ($Name -notlike 'PBIK_Deps_*') { Write-Output 'ERROR: the temporary database name must start with PBIK_Deps_'; exit 1 }
if (-not $Exe) {
    $p = @(Get-Process PBIDesktop -ErrorAction SilentlyContinue | Select-Object -First 1)
    if ($p.Count -eq 0) { Write-Output 'ERROR: Power BI Desktop is not running'; exit 3 }
    $Exe = $p[0].Path
}
try { Add-Type -Path (Join-Path (Split-Path $Exe) 'Microsoft.PowerBI.AdomdClient.dll') } catch [System.Reflection.ReflectionTypeLoadException] { }
$res = @{ method = 'engine'; rows = @(); notes = @(); version = '' }
$conn = New-Object Microsoft.AnalysisServices.AdomdClient.AdomdConnection "Data Source=localhost:$Port"
$conn.Open()
$res.version = [string]$conn.ServerVersion
# Only next to a model Desktop holds locally: an engine with no database of its own (a live-connected report, whose
# model is published elsewhere) is refused, exit 4, and pbik reads the DAX text instead. Nothing is created.
$own = @($conn.GetSchemaDataSet('DBSCHEMA_CATALOGS', $null).Tables[0].Rows | ForEach-Object { [string]$_['CATALOG_NAME'] } | Where-Object { $_ -notlike 'PBIK_Deps_*' })
if ($own.Count -eq 0) { $conn.Close(); Write-Output 'REFUSED: the open report has no local model (live-connected); nothing was created'; exit 4 }
$made = $false
function Invoke-Tmsl([string]$text) { $c = $conn.CreateCommand(); $c.CommandTimeout = 120; $c.CommandText = $text; [void]$c.ExecuteNonQuery() }
try {
    Invoke-Tmsl ([IO.File]::ReadAllText($Tmsl))
    $made = $true
    try { Invoke-Tmsl ('{"refresh":{"type":"calculate","objects":[{"database":"' + $Name + '"}]}}') }
    catch { $res.notes += ('calculate: ' + $_.Exception.Message.Split("`n")[0]) }
    $conn.ChangeDatabase($Name)
    $cols = 'OBJECT_TYPE', 'TABLE', 'OBJECT', 'REFERENCED_OBJECT_TYPE', 'REFERENCED_TABLE', 'REFERENCED_OBJECT'
    $read = $null
    foreach ($q in @('EVALUATE INFO.CALCDEPENDENCY ( )',
                     'SELECT [OBJECT_TYPE],[TABLE],[OBJECT],[REFERENCED_OBJECT_TYPE],[REFERENCED_TABLE],[REFERENCED_OBJECT] FROM $SYSTEM.DISCOVER_CALC_DEPENDENCY')) {
        try {
            $cmd = $conn.CreateCommand(); $cmd.CommandTimeout = 120; $cmd.CommandText = $q
            $r = $cmd.ExecuteReader()
            $idx = @{}
            for ($i = 0; $i -lt $r.FieldCount; $i++) { $n = $r.GetName($i) -replace '^\[|\]$', ''; $idx[$n] = $i }
            $rows = New-Object System.Collections.ArrayList
            while ($r.Read()) {
                $row = @{}
                foreach ($k in $cols) { if ($idx.ContainsKey($k)) { $v = $r.GetValue($idx[$k]); $row[$k] = if ($v -is [DBNull]) { '' } else { [string]$v } } }
                [void]$rows.Add($row)
            }
            $r.Close()
            $res.rows = $rows; $read = $q; break
        } catch { $res.notes += ('query: ' + $_.Exception.Message.Split("`n")[0]) }
    }
    # objects the engine couldn't resolve (their dependency rows may be partial): read from the text instead
    $res.errors = @()
    foreach ($q in @('SELECT [Name],[State],[ErrorMessage] FROM $SYSTEM.TMSCHEMA_MEASURES',
                     'SELECT [ExplicitName],[State],[ErrorMessage] FROM $SYSTEM.TMSCHEMA_COLUMNS')) {
        try {
            $cmd = $conn.CreateCommand(); $cmd.CommandTimeout = 60; $cmd.CommandText = $q
            $r = $cmd.ExecuteReader()
            while ($r.Read()) { if ([string]$r.GetValue(1) -ne '1') { $res.errors += [string]$r.GetValue(0); $res.notes += ('error: ' + [string]$r.GetValue(0) + ': ' + ([string]$r.GetValue(2)).Split("`n")[0]) } }
            $r.Close()
        } catch { $res.notes += ('state: ' + $_.Exception.Message.Split("`n")[0]) }
    }
    if (-not $read) { $res.method = 'none' }
    elseif ($read -like 'SELECT*') { $res.method = 'engine-dmv'; $res.notes += 'INFO.CALCDEPENDENCY is not available on this engine: read the DISCOVER_CALC_DEPENDENCY view instead' }
} finally {
    if ($made) {
        try { $conn.ChangeDatabase($Name) } catch { }
        try { Invoke-Tmsl ('{"delete":{"object":{"database":"' + $Name + '"}}}') } catch { $res.notes += ('delete: ' + $_.Exception.Message.Split("`n")[0]) }
    }
    $conn.Close()
}
[IO.File]::WriteAllText($Out, ($res | ConvertTo-Json -Depth 5 -Compress), (New-Object Text.UTF8Encoding $false))
Write-Output "OK $($res.method) $($res.rows.Count)"
