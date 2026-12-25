# Push-ToGitHub.ps1
# Usage (PowerShell):
#   .\Push-ToGitHub.ps1 -RepoUrl https://github.com/YOUR_USER/YOUR_REPO.git
#   Run it inside the unzipped repository folder (default), or pass -ProjectDir.
#   Add -Force only if you really want to overwrite the remote branch (deletes its old history).
param(
    [Parameter(Mandatory = $true)][string]$RepoUrl,
    [string]$ProjectDir = (Get-Location).Path,
    [string]$Branch = "final",
    [switch]$Force
)

$ErrorActionPreference = "Stop"
$MaxMB = 90   # GitHub rejects files over 100 MB

if (-not (Get-Command git -ErrorAction SilentlyContinue)) { throw "git is not installed. Install Git for Windows first." }
if (-not (Test-Path $ProjectDir)) { throw "Folder not found: $ProjectDir" }
Set-Location $ProjectDir

# 1) .gitignore: data, model weights, photos, videos, databases, secrets
$ignore = @"
# data and models (too large, and museum photos/data have their own licenses)
*.npz
*.npy
*.pt
*.pth
*.safetensors
*.gguf
*.bin
*.onnx
*.mdf
*.ldf
*.bak
*.parquet
*.jpg
*.jpeg
*.mp4
*.mov
01 Raw Datasets/
Exhibition/
gemma_index/
assistant_heads_out_backup/
# python / node
__pycache__/
*.pyc
.venv/
venv/
node_modules/
# secrets
.env
*.pem
*.key
*secret*
*token*
*credentials*
"@
if (-not (Test-Path ".gitignore")) { Set-Content -Path ".gitignore" -Value $ignore -Encoding UTF8; Write-Host "Created .gitignore" }

# 2) repo
if (-not (Test-Path ".git")) { git init | Out-Null }
$remotes = git remote
if ($remotes -contains "origin") { git remote set-url origin $RepoUrl } else { git remote add origin $RepoUrl }
git checkout -B $Branch
git add -A

# 3) safety checks on what is about to be uploaded
$staged = git diff --cached --name-only
$big = @()
foreach ($f in $staged) {
    if (Test-Path -LiteralPath $f) {
        $len = (Get-Item -LiteralPath $f).Length
        if ($len -gt ($MaxMB * 1MB)) { $big += "$f  ($([math]::Round($len/1MB)) MB)" }
    }
}
$secret = $staged | Where-Object { $_ -match '(^|/)\.env$|id_rsa|\.pem$|\.key$|secret|token|credential' }
if ($big.Count -gt 0) {
    git reset | Out-Null
    Write-Host "STOPPED: files over $MaxMB MB. Add them to .gitignore and run again:" -ForegroundColor Red
    $big | ForEach-Object { Write-Host "  $_" }
    exit 1
}
if ($secret) {
    git reset | Out-Null
    Write-Host "STOPPED: files that look like secrets:" -ForegroundColor Red
    $secret | ForEach-Object { Write-Host "  $_" }
    exit 1
}
Write-Host ("Files to upload: {0}" -f @($staged).Count)
$answer = Read-Host "Type YES to commit and push to $RepoUrl (branch $Branch)"
if ($answer -ne "YES") { git reset | Out-Null; Write-Host "Cancelled."; exit 0 }

# 4) commit and push
git commit -m "Final version of the Egyptian Antiquities Provenance Lakehouse and Ma'at assistant"
if ($Force) { git push -u origin $Branch --force } else { git push -u origin $Branch }
Write-Host "Done. On GitHub: Settings > Branches > set '$Branch' as the default branch." -ForegroundColor Green
