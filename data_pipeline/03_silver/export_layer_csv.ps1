<#
 export_layer_csv.ps1
 Exports every table of one lakehouse layer (schema) to CSV files, UTF-8 with BOM (the same writer as export_gold_csv.ps1).
 Nothing in the database is changed (it only runs SELECT).
 The layer is taken from the folder this script is in (Bronze or Silver), or given with -Schema.
     powershell -ExecutionPolicy Bypass -File .\export_layer_csv.ps1
     powershell -ExecutionPolicy Bypass -File .\export_layer_csv.ps1 -Schema silver -Server ".\SQLEXPRESS"
 Only some tables: add  -Only "met_objects","louvre_objects"  (names without .csv).
 Output: a folder "csv_export" next to the script with one CSV per table and manifest.csv
 (rows written, rows counted in the database, and a check that they agree).
 Run the SQL scripts of the layer first so that the tables exist. Write the output on D:, the Met tables are large.
#>
param(
    [string]$Schema   = "",
    [string]$Server   = ".",
    [string]$Database = "EgyptianLakehouse_v2",
    [string]$OutDir   = (Join-Path $PSScriptRoot "csv_export"),
    [string]$User     = "",
    [string]$Password = "",
    [string[]]$Only   = @()
)
$ErrorActionPreference = "Stop"
if ($Schema -eq "") {
    $leaf = (Split-Path $PSScriptRoot -Leaf).ToLower()
    if ($leaf -like "*bronze*") { $Schema = "bronze" } elseif ($leaf -like "*silver*") { $Schema = "silver" }
    else { throw "Give the layer with -Schema bronze or -Schema silver." }
}
if ($User -ne "") {
    $cs = "Server=$Server;Database=$Database;User ID=$User;Password=$Password;TrustServerCertificate=True;Connect Timeout=30"
} else {
    $cs = "Server=$Server;Database=$Database;Integrated Security=True;TrustServerCertificate=True;Connect Timeout=30"
}
Write-Host "Connecting to $Server / $Database (schema $Schema) ..."
$conn = New-Object System.Data.SqlClient.SqlConnection($cs)
$conn.Open()
$utf8Bom    = New-Object System.Text.UTF8Encoding($true)
$inv        = [System.Globalization.CultureInfo]::InvariantCulture
$quoteChars = [char[]]@(',', '"', "`r", "`n")
$manifest   = New-Object System.Collections.Generic.List[object]
New-Item -ItemType Directory -Force -Path $OutDir | Out-Null
try {
    $q = $conn.CreateCommand()
    $q.CommandText = "SELECT t.name FROM sys.tables t WHERE t.schema_id = SCHEMA_ID(@s) ORDER BY t.name"
    [void]$q.Parameters.AddWithValue("@s", $Schema)
    $tables = New-Object System.Collections.Generic.List[string]
    $r0 = $q.ExecuteReader()
    while ($r0.Read()) { $tables.Add($r0.GetString(0)) }
    $r0.Close()
    $Only = @($Only | ForEach-Object { $_ -split "," } | Where-Object { $_ -ne "" })
    if ($Only.Count -gt 0) { $keepT = New-Object System.Collections.Generic.List[string]; foreach ($t in $tables) { if ($Only -contains $t) { $keepT.Add($t) } }; $tables = $keepT }
    if ($tables.Count -eq 0) { throw "No tables in schema $Schema. Run the SQL scripts of the layer first." }

    foreach ($name in $tables) {
        $full = "[" + $Schema + "].[" + $name + "]"
        $path = Join-Path $OutDir ($name + ".csv")

        $cc = $conn.CreateCommand(); $cc.CommandText = "SELECT COUNT_BIG(*) FROM $full"; $cc.CommandTimeout = 600
        $expected = [int64]$cc.ExecuteScalar()

        $cmd = $conn.CreateCommand()
        $cmd.CommandText    = "SELECT * FROM $full"
        $cmd.CommandTimeout = 1800
        $reader = $cmd.ExecuteReader()
        $n  = $reader.FieldCount
        $sw = New-Object System.IO.StreamWriter($path, $false, $utf8Bom)
        $sw.NewLine = "`r`n"
        try {
            $names = New-Object string[] $n
            for ($i = 0; $i -lt $n; $i++) { $names[$i] = $reader.GetName($i) }
            $sw.WriteLine(($names -join ","))
            $vals  = New-Object object[] $n
            $cells = New-Object string[] $n
            $rows  = 0
            while ($reader.Read()) {
                [void]$reader.GetValues($vals)
                for ($i = 0; $i -lt $n; $i++) {
                    $v = $vals[$i]
                    if ($v -is [System.DBNull])  { $cells[$i] = "" }
                    elseif ($v -is [bool])       { if ($v) { $cells[$i] = "1" } else { $cells[$i] = "0" } }
                    elseif ($v -is [double])     { $cells[$i] = $v.ToString("R", $inv) }
                    elseif ($v -is [decimal])    { $cells[$i] = $v.ToString($inv) }
                    elseif ($v -is [string]) {
                        if ($v.IndexOfAny($quoteChars) -ge 0) { $cells[$i] = '"' + $v.Replace('"', '""') + '"' } else { $cells[$i] = $v }
                    }
                    elseif ($v -is [byte[]])     { $cells[$i] = "" }
                    else { $cells[$i] = [string]$v }
                }
                $sw.WriteLine(($cells -join ","))
                $rows++
            }
        }
        finally { $sw.Close(); $reader.Close() }

        $sizeKb = [math]::Round((Get-Item $path).Length / 1KB, 0)
        if ($rows -eq $expected) { $status = "OK" } else { $status = "CHECK (database has $expected)" }
        $manifest.Add([pscustomobject]@{ file = ($name + ".csv"); rows = $rows; columns = $n; size_kb = $sizeKb; status = $status })
        Write-Host ("  {0,-45} {1,10} rows  {2,3} columns  {3}" -f ($name + ".csv"), $rows, $n, $status)
    }
}
finally { $conn.Close() }
$manifest | Export-Csv -Path (Join-Path $OutDir "manifest.csv") -NoTypeInformation -Encoding UTF8
$bad = @($manifest | Where-Object { $_.status -ne "OK" }).Count
if ($bad -eq 0) { Write-Host "ALL $($manifest.Count) FILES OK -> $OutDir" -ForegroundColor Green }
else            { Write-Host "$bad file(s) need a look (see manifest.csv)" -ForegroundColor Yellow }
