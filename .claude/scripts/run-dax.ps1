# Read-only: run the DAX query in a file against the open Desktop model (ADOMD client shipped with Desktop).
# Usage: run-dax.ps1 -File <query.dax> -Port <port>   (port: wireframe_data.py --port auto finds it, or the
# modeling MCP ListLocalInstances; no default: a remembered port is a closed Desktop's)
param([Parameter(Mandatory)][string]$File, [Parameter(Mandatory)][int]$Port)
$ErrorActionPreference = 'Stop'
[Console]::OutputEncoding = [Text.Encoding]::UTF8  # callers decode UTF-8
# Restricted projects (design/specs/project.json dataClass): pbik decides whether a DAX query may run
$root = Resolve-Path (Join-Path $PSScriptRoot '..\..')
$proj = Join-Path $root 'design\specs\project.json'
if ((Test-Path $proj) -and ((Get-Content $proj -Raw) -match '"dataClass"\s*:\s*"restricted"')) {
    $why = & python (Join-Path $root 'tools\pbik\pbik.py') project class --guard dax --root $root
    if ($LASTEXITCODE -ne 0) { Write-Output "ERROR: $why"; exit 1 }
}
$sep = ' ' + [char]0xA6 + ' '  # the file is read as ANSI by PowerShell 5.1, so no literal non-ASCII here
$exe = (Get-Process PBIDesktop | Select-Object -First 1).Path
try { Add-Type -Path (Join-Path (Split-Path $exe) 'Microsoft.PowerBI.AdomdClient.dll') } catch [System.Reflection.ReflectionTypeLoadException] { }  # v1.13.1: Desktop 2.160 loads only the client types
$conn = New-Object Microsoft.AnalysisServices.AdomdClient.AdomdConnection "Data Source=localhost:$Port"
$conn.Open()
try {
    $cmd = $conn.CreateCommand(); $cmd.CommandText = [IO.File]::ReadAllText($File); $cmd.CommandTimeout = 300
    $r = $cmd.ExecuteReader()
    while ($r.Read()) {
        $vals = for ($i = 0; $i -lt $r.FieldCount; $i++) { $v = $r.GetValue($i); if ($null -eq $v) { '(blank)' } else { "$v" } }
        Write-Output ($vals -join $sep)
        Write-Output '----'
    }
    $r.Close()
} catch { Write-Output "ERROR: $($_.Exception.Message)" } finally { $conn.Close() }
