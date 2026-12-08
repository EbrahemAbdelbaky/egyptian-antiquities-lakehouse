# Cleanup-Project.ps1  -  tidy the project WITHOUT deleting anything.
#
# Default = DRY RUN: prints what it would move and why. Nothing is touched.
#   & D:\gold_app\Cleanup-Project.ps1
# To really move:               & D:\gold_app\Cleanup-Project.ps1 -Apply
#
# What it does when -Apply is used
#   * moves each item into D:\gold_app\_to_review\  (stale / not needed)  or  D:\gold_app\_archive\  (old versions kept for rollback)
#   * writes  D:\gold_app\_to_review\MOVED_LOG.csv   (what went where)
#   * writes  D:\gold_app\_to_review\UNDO.ps1        (one command puts everything back)
# It never deletes, never overwrites (a target that already exists is skipped), and it does not touch
#   D:\data\bronze\images, images_extra, louvre_photos, Fetch-LouvrePhotos.py, Run-LouvreDownload.bat,
#   Export-LouvreList.*, any embeddings folder, D:\data\gate, the Gold CSV folders, or any .py that a command of ours uses.
# Close the Viewer and the Explorer first (a file in use cannot be moved; it is reported and skipped).

param([switch]$Apply)

$root    = 'D:\gold_app'
$review  = Join-Path $root '_to_review'
$archive = Join-Path $root '_archive'

function New-Entry($src, $dst, $why) { [pscustomobject]@{ Src = $src; Dst = $dst; Why = $why } }

$items = @(
  # ---- stale / not needed  ->  _to_review -------------------------------------------------------------------------
  New-Entry 'D:\gold_app\gold_explorer_src.zip'                      "$review\gold_app\gold_explorer_src.zip"                      'old zip of the Explorer source; the live folder gold_explorer is newer'
  New-Entry 'D:\gold_app\Tutor.before_viewer.py'                     "$review\gold_app\Tutor.before_viewer.py"                     'old Tutor from before the Viewer; superseded by Tutor.py (v14 copy is in the archive)'
  New-Entry 'D:\gold_app\finetune_out\clip_l14_finetuned.pt'         "$review\gold_app\finetune_out\clip_l14_finetuned.pt"         '305 MB weights of the fine-tuning that did not help; the report, scores and log stay in finetune_out'
  New-Entry 'D:\gold_app\export\cleveland_probe.json'                "$review\gold_app\export\cleveland_probe.json"                'output of an early SQL probe (D8-D13); nothing reads it'
  New-Entry 'D:\gold_app\export\d11_probe.json'                      "$review\gold_app\export\d11_probe.json"                      'output of an early SQL probe; nothing reads it'
  New-Entry 'D:\gold_app\export\d12_lookup.json'                     "$review\gold_app\export\d12_lookup.json"                     'output of an early SQL probe; nothing reads it'
  New-Entry 'D:\gold_app\export\d13_site_dry_run.json'               "$review\gold_app\export\d13_site_dry_run.json"               'output of an early SQL dry run; nothing reads it'
  New-Entry 'D:\gold_app\export\improvement_probe.json'              "$review\gold_app\export\improvement_probe.json"              'output of an early SQL probe; nothing reads it'
  New-Entry 'D:\gold_app\export\ruler_lookup.json'                   "$review\gold_app\export\ruler_lookup.json"                   'output of an early SQL probe; nothing reads it'
  New-Entry 'D:\gold_app\export\ruler_lookup_after.json'             "$review\gold_app\export\ruler_lookup_after.json"             'output of an early SQL probe; nothing reads it'
  New-Entry 'D:\gold_app\gold_explorer\.dart_tool\chrome-device'     "$review\gold_app\gold_explorer\chrome-device"                'a Chrome profile (history, logins, cookies) that Flutter made; private, regenerable, must never reach GitHub'
  New-Entry 'D:\data\bronze\check_env_report.txt'                    "$review\bronze\check_env_report.txt"                         'report from an old run on Python 3.9 (says torch is missing); misleading now'
  New-Entry 'D:\data\bronze\Run-GateData-Test.bat'                   "$review\bronze\Run-GateData-Test.bat"                        'launcher of the 10 percent test download; the gate data is complete'
  # ---- old versions kept for rollback  ->  _archive ---------------------------------------------------------------
  New-Entry 'D:\gold_app\viewer\_backup_v11'                         "$archive\viewer_backup_v11"                                  'old Viewer, kept for rollback'
  New-Entry 'D:\gold_app\viewer\_backup_v13'                         "$archive\viewer_backup_v13"                                  'old Viewer, kept for rollback'
  New-Entry 'D:\gold_app\viewer\_backup_v14'                         "$archive\viewer_backup_v14_older"                            'old Viewer + gate files; renamed because a second folder has the same name'
  New-Entry 'D:\gold_app\viewer_backup_v14'                          "$archive\viewer_backup_v14_before_v15"                       'the files that APPLY_v15 replaced; renamed because a second folder has the same name'
)

# ---- look at every item --------------------------------------------------------------------------------------------
$rows = foreach ($i in $items) {
  if (Test-Path -LiteralPath $i.Src) {
    $p = Get-Item -LiteralPath $i.Src -Force
    if ($p.PSIsContainer) {
      $sum = (Get-ChildItem -LiteralPath $i.Src -Recurse -File -Force -ErrorAction SilentlyContinue | Measure-Object -Property Length -Sum).Sum
    } else { $sum = $p.Length }
    if (-not $sum) { $sum = 0 }
    $st = 'found'
  } else { $sum = 0; $st = 'absent' }
  [pscustomobject]@{ Status = $st; MB = [math]::Round($sum / 1MB, 2); Src = $i.Src; Dst = $i.Dst; Why = $i.Why }
}

$found = @($rows | Where-Object { $_.Status -eq 'found' })
Write-Host ''
Write-Host ('{0} items found, {1} already absent.  Total {2} MB.' -f $found.Count, ($rows.Count - $found.Count), [math]::Round((($found | Measure-Object -Property MB -Sum).Sum), 1))
$found | Format-Table MB, Src, Why -AutoSize -Wrap
if (-not $Apply) {
  Write-Host 'DRY RUN: nothing was moved.  To move these items run the same command with  -Apply' -ForegroundColor Yellow
  return
}

# ---- move ----------------------------------------------------------------------------------------------------------
New-Item -ItemType Directory -Force -Path $review, $archive | Out-Null
$log  = @()
$undo = @('# UNDO: puts every moved item back where it was', '$ErrorActionPreference = "Continue"')
foreach ($r in $found) {
  if (Test-Path -LiteralPath $r.Dst) { Write-Host ('SKIP (target exists): ' + $r.Dst) -ForegroundColor Yellow; continue }
  New-Item -ItemType Directory -Force -Path (Split-Path -Path $r.Dst -Parent) | Out-Null
  try {
    Move-Item -LiteralPath $r.Src -Destination $r.Dst -Force -ErrorAction Stop
    $log  += [pscustomobject]@{ moved_at = (Get-Date -Format s); MB = $r.MB; from = $r.Src; to = $r.Dst; why = $r.Why }
    $undo += ('Move-Item -LiteralPath ''{0}'' -Destination ''{1}''' -f $r.Dst, $r.Src)
    Write-Host ('moved: ' + $r.Src)
  } catch {
    Write-Host ('FAILED (in use?): ' + $r.Src + '  -  ' + $_.Exception.Message) -ForegroundColor Red
  }
}
$log  | Export-Csv -LiteralPath (Join-Path $review 'MOVED_LOG.csv') -NoTypeInformation -Encoding UTF8
$undo | Set-Content -LiteralPath (Join-Path $review 'UNDO.ps1') -Encoding UTF8
Write-Host ''
Write-Host ('Done. {0} items moved.  Log: {1}\MOVED_LOG.csv   Undo: {1}\UNDO.ps1' -f $log.Count, $review) -ForegroundColor Green
