<#
  Merge-LouvreExports.ps1
  Takes every  louvre_part_*.csv  (the "Export .csv" files from collections.louvre.fr, ';' separated),
  puts them into ONE file  louvre_objects.csv  (',' separated, so our Bronze loader can read it),
  and removes records that appear in more than one part (same ARK = same Louvre record).
  Values are not changed. It only reads the part files and writes the one output file.

  RUN (open a NEW PowerShell window, do not use the one that is downloading images):
    powershell -ExecutionPolicy Bypass -File D:\data\bronze\Merge-LouvreExports.ps1
#>
param(
    [string]$Folder    = "D:\data\bronze",
    [string]$OutFile   = "D:\data\bronze\louvre_objects.csv",
    [int]   $ExportCap = 5000
)
$ErrorActionPreference = "Stop"

$files = @(Get-ChildItem -LiteralPath $Folder -Filter "louvre_part_*.csv" | Sort-Object Name)
if ($files.Count -eq 0) { throw "No louvre_part_*.csv files found in $Folder" }

$seen   = New-Object 'System.Collections.Generic.HashSet[string]'
$all    = New-Object 'System.Collections.Generic.List[object]'
$report = New-Object 'System.Collections.Generic.List[object]'
$firstNames = $null

foreach ($f in $files) {
    $rows = @(Import-Csv -LiteralPath $f.FullName -Delimiter ";" -Encoding UTF8)
    if ($rows.Count -eq 0) {
        $report.Add([pscustomobject]@{ file = $f.Name; rows = 0; new_rows = 0; note = "EMPTY FILE" })
        continue
    }
    $names = ($rows[0].PSObject.Properties.Name) -join " | "
    if ($null -eq $firstNames) { $firstNames = $names }
    if ($names -ne $firstNames) {
        throw ("The columns of " + $f.Name + " differ from the first file.`nFirst : " + $firstNames + "`nThis  : " + $names)
    }
    if (-not ($rows[0].PSObject.Properties.Name -contains "ARK")) { throw ("No ARK column in " + $f.Name) }

    $new = 0
    foreach ($r in $rows) {
        $key = ([string]$r.ARK).Trim()
        if ($key -ne "" -and $seen.Add($key)) { $all.Add($r); $new++ }
    }
    $note = ""
    if ($rows.Count -ge $ExportCap) { $note = "hit the export limit of $ExportCap (expected for big categories)" }
    $report.Add([pscustomobject]@{ file = $f.Name; rows = $rows.Count; new_rows = $new; note = $note })
}

$all | Export-Csv -LiteralPath $OutFile -NoTypeInformation -Delimiter "," -Encoding UTF8

Write-Host ""
($report | Format-Table -AutoSize | Out-String).TrimEnd() | Write-Host
Write-Host ""
$sum = ($report | Measure-Object -Property rows -Sum).Sum
Write-Host ("Rows read in all parts : {0}" -f $sum)
Write-Host ("Unique records written : {0}" -f $all.Count)
Write-Host ("Duplicates removed     : {0}" -f ($sum - $all.Count))
Write-Host ("Output file            : {0}" -f $OutFile)
Write-Host ("Columns                : {0}" -f $firstNames)
