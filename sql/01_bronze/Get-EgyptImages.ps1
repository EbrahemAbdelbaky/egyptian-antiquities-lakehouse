<#
  Get-EgyptImages.ps1
  Downloads the open-access images listed in a jobs CSV (columns: museum, object_key, object_id, image_url).
    * cleveland rows already carry image_url
    * met rows have an empty image_url: the script asks the Met Collection API for primaryImageSmall
      (or primaryImage with -MetSize original)
  Safe to run again: files that are already on disk are not downloaded twice.
  Every run writes a COMPLETE log CSV (one row per job) that is later loaded into SQL Server.

  TEST FIRST:
    powershell -ExecutionPolicy Bypass -File D:\data\bronze\Get-EgyptImages.ps1 -JobsCsv D:\data\bronze\image_jobs.csv -Only met -Limit 20
    powershell -ExecutionPolicy Bypass -File D:\data\bronze\Get-EgyptImages.ps1 -JobsCsv D:\data\bronze\image_jobs.csv -Only cleveland -Limit 20
  THEN THE REAL RUN (no -Only, no -Limit):
    powershell -ExecutionPolicy Bypass -File D:\data\bronze\Get-EgyptImages.ps1 -JobsCsv D:\data\bronze\image_jobs.csv
#>
param(
    [Parameter(Mandatory = $true)][string]$JobsCsv,
    [string]$OutDir = "D:\data\bronze\images",
    [string]$LogCsv = "D:\data\bronze\image_log.csv",
    [ValidateSet("small", "original")][string]$MetSize = "small",
    [string]$Only = "",
    [int]$Limit = 0,
    [double]$DelaySeconds = 0.1
)

$ErrorActionPreference = "Stop"
$ProgressPreference = "SilentlyContinue"      # the progress bar makes Invoke-WebRequest very slow
[Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12
$ua = "EgyptianHeritageStudentProject/1.0 (university data mining project)"

if (-not (Test-Path -LiteralPath $JobsCsv)) { throw "Jobs file not found: $JobsCsv" }
# The jobs file may be comma- or TAB-separated (SSMS gives either), with or without a first line of column names.
$cols  = @("museum", "object_key", "object_id", "image_url")
$first = [string](Get-Content -LiteralPath $JobsCsv -TotalCount 1 -Encoding UTF8)
$delim = ","
if ($first.Contains("`t")) { $delim = "`t" }
if ($first.TrimStart([char]0xFEFF).Trim().ToLower().StartsWith("museum")) {
    $jobs = @(Import-Csv -LiteralPath $JobsCsv -Delimiter $delim -Encoding UTF8)
}
else {
    $jobs = @(Import-Csv -LiteralPath $JobsCsv -Delimiter $delim -Header $cols -Encoding UTF8)
}
if ($jobs.Count -eq 0) { throw "The jobs file has no rows." }
foreach ($col in $cols) {
    if (-not ($jobs[0].PSObject.Properties.Name -contains $col)) {
        throw ("Missing column '" + $col + "' in the jobs file. Found: " + ($jobs[0].PSObject.Properties.Name -join ", "))
    }
}
Write-Host ("Jobs read: {0}   (separator: {1})" -f $jobs.Count, $(if ($delim -eq "`t") { "TAB" } else { "comma" }))
if ($Only -ne "") { $jobs = @($jobs | Where-Object { ([string]$_.museum).Trim().ToLower() -eq $Only.ToLower() }) }
if ($Limit -gt 0) { $jobs = @($jobs | Select-Object -First $Limit) }
if ($jobs.Count -eq 0) { throw "No jobs left after -Only / -Limit." }

foreach ($m in @($jobs | ForEach-Object { ([string]$_.museum).Trim().ToLower() } | Select-Object -Unique)) {
    New-Item -ItemType Directory -Force -Path (Join-Path $OutDir $m) | Out-Null
}
if (Test-Path -LiteralPath $LogCsv) { Remove-Item -LiteralPath $LogCsv -Force }

function Invoke-Retry([scriptblock]$Action, [int]$Tries = 3) {
    for ($i = 1; $i -le $Tries; $i++) {
        try { return (& $Action) }
        catch {
            if ($i -eq $Tries) { throw }
            Start-Sleep -Seconds (2 * $i)
        }
    }
}

$n = 0
$total = $jobs.Count
$counts = @{}
foreach ($j in $jobs) {
    $n++
    $museum = ([string]$j.museum).Trim().ToLower()
    $key    = ([string]$j.object_key).Trim()
    $url    = ([string]$j.image_url).Trim()
    $status = ""; $bytes = 0; $local = ""; $detail = ""
    try {
        if ($url -eq "" -and $museum -eq "met") {
            $api = Invoke-Retry { Invoke-RestMethod -Uri ("https://collectionapi.metmuseum.org/public/collection/v1/objects/" + ([string]$j.object_id).Trim()) -UserAgent $ua -TimeoutSec 60 }
            if ($MetSize -eq "original") { $url = [string]$api.primaryImage } else { $url = [string]$api.primaryImageSmall }
            Start-Sleep -Milliseconds 50      # the Met asks for at most 80 requests per second
        }
        if ($url -eq "") {
            $status = "no_image"
        }
        else {
            $ext = [IO.Path]::GetExtension(($url -split "\?")[0])
            if ($ext -eq "") { $ext = ".jpg" }
            $safe = ($key -replace "[^0-9A-Za-z_\-]", "_")
            $local = Join-Path (Join-Path $OutDir $museum) ($safe + $ext)
            if ((Test-Path -LiteralPath $local) -and ((Get-Item -LiteralPath $local).Length -gt 0)) {
                $status = "already_downloaded"
            }
            else {
                Invoke-Retry { Invoke-WebRequest -Uri $url -OutFile $local -UserAgent $ua -TimeoutSec 120 -UseBasicParsing | Out-Null }
                $status = "downloaded"
                Start-Sleep -Milliseconds ([int]($DelaySeconds * 1000))
            }
            $bytes = (Get-Item -LiteralPath $local).Length
        }
    }
    catch {
        $status = "error"
        $detail = ([string]$_.Exception.Message) -replace "[\r\n]+", " "
        if ($local -ne "" -and (Test-Path -LiteralPath $local) -and ((Get-Item -LiteralPath $local).Length -eq 0)) {
            Remove-Item -LiteralPath $local -Force
        }
    }

    if ($counts.ContainsKey($status)) { $counts[$status]++ } else { $counts[$status] = 1 }
    [pscustomobject]@{
        museum     = $museum
        object_key = $key
        object_id  = ([string]$j.object_id).Trim()
        image_url  = $url
        local_path = $local
        status     = $status
        bytes      = $bytes
        detail     = $detail
        logged_at  = (Get-Date).ToString("s")
    } | Export-Csv -LiteralPath $LogCsv -Append -NoTypeInformation -Encoding UTF8

    if (($n % 100) -eq 0 -or $n -eq $total) { Write-Host ("{0} / {1}   last status: {2}" -f $n, $total, $status) }
}

Write-Host ""
Write-Host "Finished. Counts by status:"
$counts.GetEnumerator() | Sort-Object Name | ForEach-Object { Write-Host ("  {0,-20} {1}" -f $_.Name, $_.Value) }
Write-Host ("Log file: " + $LogCsv)
