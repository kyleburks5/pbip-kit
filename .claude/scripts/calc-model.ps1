# Calculate-only recalculation of the open Desktop model (reads no data source; CLAUDE.md: always allowed).
# Fills calculated tables and columns so Desktop doesn't show "calculated objects need to be manually refreshed".
# Usage: calc-model.ps1 -Port <port>   (pbik desktop calculate finds the port; it runs this only on the kit's own
# made-up model)
param([Parameter(Mandatory)][int]$Port)
$ErrorActionPreference = 'Stop'
[Console]::OutputEncoding = [Text.Encoding]::UTF8
$exe = (Get-Process PBIDesktop | Select-Object -First 1).Path
try { Add-Type -Path (Join-Path (Split-Path $exe) 'Microsoft.PowerBI.AdomdClient.dll') } catch [System.Reflection.ReflectionTypeLoadException] { }  # some types need assemblies Desktop loads itself; the client types load
$conn = New-Object Microsoft.AnalysisServices.AdomdClient.AdomdConnection "Data Source=localhost:$Port"
$conn.Open()
try {
    $cmd = $conn.CreateCommand()
    $cmd.CommandText = 'SELECT [CATALOG_NAME] FROM $SYSTEM.DBSCHEMA_CATALOGS'
    $r = $cmd.ExecuteReader(); $db = $null
    while ($r.Read()) { if (-not $db) { $db = [string]$r.GetValue(0) } }
    $r.Close()
    if (-not $db) { Write-Output 'ERROR: no model in Desktop'; exit 1 }
    $cmd = $conn.CreateCommand(); $cmd.CommandTimeout = 300
    $cmd.CommandText = (@{ refresh = @{ type = 'calculate'; objects = @(@{ database = $db }) } } | ConvertTo-Json -Depth 5 -Compress)
    [void]$cmd.ExecuteNonQuery()
    Write-Output 'calculated'
} catch { Write-Output "ERROR: $($_.Exception.Message)"; exit 1 } finally { $conn.Close() }
