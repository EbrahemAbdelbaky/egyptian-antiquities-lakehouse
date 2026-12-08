<#
 export_gold_csv.ps1
 Exports the Gold layer to CSV files (UTF-8 with BOM, so Excel shows the French accents correctly):
   1_gold_layer_datasets\   the 8 Gold tables, one CSV each
   2_flattened_gold_dataset\gold_flat_artifact.csv   the flattened dataset (view gold.v_flat_artifact, made by G08_flat_dataset.sql)
   manifest.csv             one line per file: rows, columns, size, and a check against the expected row count
 It also zips the result next to the folder (gold_csv.zip).
 Nothing in the database is changed (it only runs SELECT).

 Run G08_flat_dataset.sql in SSMS first (it makes the flat view), then:
     powershell -ExecutionPolicy Bypass -File .\export_gold_csv.ps1
 Another server name, e.g. a named instance:
     powershell -ExecutionPolicy Bypass -File .\export_gold_csv.ps1 -Server ".\SQLEXPRESS"
 SQL login instead of Windows login:
     powershell -ExecutionPolicy Bypass -File .\export_gold_csv.ps1 -User sa -Password "..."
 It takes about 1 to 3 minutes (the flat file has 69,250 rows and about 50 columns).
#>
param(
    [string]$Server   = ".",
    [string]$Database = "EgyptianLakehouse_v2",
    [string]$OutDir   = (Join-Path $PSScriptRoot "gold_csv"),
    [string]$User     = "",
    [string]$Password = ""
)
$ErrorActionPreference = "Stop"

$items = @(
    @{ Folder = "1_gold_layer_datasets";      File = "dim_museum";          Sql = "SELECT * FROM gold.dim_museum ORDER BY museum_key";                                   Expected = 3 },
    @{ Folder = "1_gold_layer_datasets";      File = "dim_era";             Sql = "SELECT * FROM gold.dim_era ORDER BY sort_order";                                      Expected = 14 },
    @{ Folder = "1_gold_layer_datasets";      File = "dim_site";            Sql = "SELECT * FROM gold.dim_site ORDER BY site_key";                                       Expected = 1057 },
    @{ Folder = "1_gold_layer_datasets";      File = "dim_ruler";           Sql = "SELECT * FROM gold.dim_ruler ORDER BY ruler_key";                                     Expected = 221 },
    @{ Folder = "1_gold_layer_datasets";      File = "map_reign_to_ruler";  Sql = "SELECT * FROM gold.map_reign_to_ruler ORDER BY museum_key, reign_text";               Expected = 789 },
    @{ Folder = "1_gold_layer_datasets";      File = "ruler_name_variant";  Sql = "SELECT * FROM gold.ruler_name_variant ORDER BY ruler_key, museum_key, name_text";      Expected = 355 },
    @{ Folder = "1_gold_layer_datasets";      File = "fact_artifact";       Sql = "SELECT * FROM gold.fact_artifact ORDER BY artifact_key";                              Expected = 69250 },
    @{ Folder = "1_gold_layer_datasets";      File = "ml_dataset";          Sql = "SELECT * FROM gold.ml_dataset ORDER BY artifact_key";                                 Expected = 28159 },
    @{ Folder = "2_flattened_gold_dataset";   File = "gold_flat_artifact";  Sql = "SELECT * FROM gold.v_flat_artifact ORDER BY artifact_key";                           Expected = 69250 }
)

if ($User -ne "") {
    $cs = "Server=$Server;Database=$Database;User ID=$User;Password=$Password;TrustServerCertificate=True;Connect Timeout=30"
} else {
    $cs = "Server=$Server;Database=$Database;Integrated Security=True;TrustServerCertificate=True;Connect Timeout=30"
}

Write-Host "Connecting to $Server / $Database ..."
$conn = New-Object System.Data.SqlClient.SqlConnection($cs)
$conn.Open()

$utf8Bom    = New-Object System.Text.UTF8Encoding($true)
$inv        = [System.Globalization.CultureInfo]::InvariantCulture
$quoteChars = [char[]]@(',', '"', "`r", "`n")
$manifest   = New-Object System.Collections.Generic.List[object]

try {
    $chk = $conn.CreateCommand()
    $chk.CommandText = "SELECT OBJECT_ID(N'gold.v_flat_artifact', N'V')"
    $found = $chk.ExecuteScalar()
    if ($found -is [System.DBNull] -or $null -eq $found) {
        throw "The view gold.v_flat_artifact does not exist. Run G08_flat_dataset.sql in SSMS first."
    }

    foreach ($it in $items) {
        $dir = Join-Path $OutDir $it.Folder
        New-Item -ItemType Directory -Force -Path $dir | Out-Null
        $path = Join-Path $dir ($it.File + ".csv")

        $cmd = $conn.CreateCommand()
        $cmd.CommandText    = $it.Sql
        $cmd.CommandTimeout = 600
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
                    else { $cells[$i] = [string]$v }
                }
                $sw.WriteLine(($cells -join ","))
                $rows++
            }
        }
        finally {
            $sw.Close()
            $reader.Close()
        }

        $sizeKb = [math]::Round((Get-Item $path).Length / 1KB, 0)
        if ($rows -eq $it.Expected) { $status = "OK" } else { $status = "CHECK (expected " + $it.Expected + ")" }
        $manifest.Add([pscustomobject]@{
            file    = ($it.Folder + "\" + $it.File + ".csv")
            rows    = $rows
            columns = $n
            size_kb = $sizeKb
            status  = $status
        })
        Write-Host ("  {0,-55} {1,8} rows  {2,3} columns  {3}" -f ($it.Folder + "\" + $it.File + ".csv"), $rows, $n, $status)
    }
}
finally {
    $conn.Close()
}

$manifest | Export-Csv -Path (Join-Path $OutDir "manifest.csv") -NoTypeInformation -Encoding UTF8

try {
    $zip = $OutDir.TrimEnd('\') + ".zip"
    if (Test-Path $zip) { Remove-Item $zip -Force }
    Compress-Archive -Path (Join-Path $OutDir "*") -DestinationPath $zip -Force
    Write-Host "Zip: $zip"
} catch {
    Write-Host "Could not make the zip (the CSV files are fine): $($_.Exception.Message)"
}

$bad = @($manifest | Where-Object { $_.status -ne "OK" }).Count
if ($bad -eq 0) { Write-Host "ALL $($manifest.Count) FILES OK -> $OutDir" -ForegroundColor Green }
else            { Write-Host "$bad file(s) need a look (see manifest.csv)" -ForegroundColor Yellow }
