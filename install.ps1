# TeamMARS install / update on Windows 10/11. Safe to run again; it keeps your settings.
#
#   In PowerShell (not as admin; it asks once for the firewall):
#     irm https://raw.githubusercontent.com/prashaantsharma07/ISDC-27/main/install.ps1 | iex
#   or, from a clone:
#     powershell -ExecutionPolicy Bypass -File install.ps1
#
# Options (environment variables): TEAMMARS_REPO (git URL), TEAMMARS_BRANCH (default main),
# TEAMMARS_DIR (default %USERPROFILE%\ISDC-27).
#
# What it does: git + uv (Python manager) if missing -> clone/update the repo -> a small Python 3.12
# for the teammars command -> `teammars install all` (the Ground Station and Vision Python environments) ->
# Telemetry from the newest telemetry-v* release, if there is one -> firewall ports -> Start menu icon
# "TeamMARS" -> `teammars check`.
$ErrorActionPreference = "Stop"
$Repo   = if ($env:TEAMMARS_REPO)   { $env:TEAMMARS_REPO }   else { "https://github.com/prashaantsharma07/ISDC-27.git" }
$Branch = if ($env:TEAMMARS_BRANCH) { $env:TEAMMARS_BRANCH } else { "main" }
$Dir    = if ($env:TEAMMARS_DIR)    { $env:TEAMMARS_DIR }    else { Join-Path $HOME "ISDC-27" }
Remove-Item Env:PYTHONPATH -ErrorAction SilentlyContinue

function Step($t) { Write-Host ""; Write-Host "== $t" -ForegroundColor Magenta }
function Refresh-Path {
  $env:Path = [Environment]::GetEnvironmentVariable("Path", "Machine") + ";" +
              [Environment]::GetEnvironmentVariable("Path", "User") + ";" + (Join-Path $HOME ".local\bin")
}
function Need($exe) { return -not (Get-Command $exe -ErrorAction SilentlyContinue) }

Step "1. tools (git, uv)"
Refresh-Path
if (Need git) {
  if (Need winget) { throw "git is missing and winget is not available: install Git from https://git-scm.com, then run this again" }
  winget install --id Git.Git -e --source winget --accept-package-agreements --accept-source-agreements
  Refresh-Path
}
if (Need uv) {
  powershell -NoProfile -ExecutionPolicy ByPass -c "irm https://astral.sh/uv/install.ps1 | iex"
  Refresh-Path
}
git --version; uv --version

Step "2. code ($Dir, branch $Branch)"
if (-not (Test-Path (Join-Path $Dir ".git"))) { git clone $Repo $Dir }
git -C $Dir fetch origin $Branch
git -C $Dir checkout $Branch
git -C $Dir pull --ff-only origin $Branch

Step "3. Python for the teammars command"
$Tools = Join-Path $Dir ".teammars"
$Py = Join-Path $Tools "Scripts\python.exe"
if (-not (Test-Path $Py)) { uv venv --python 3.12 $Tools }
uv pip install --python $Py -q psutil pyserial
$TM = Join-Path $Dir "teammars.cmd"

Step "4. apps (Ground Station + Vision; large download the first time)"
& $TM install all --no-firewall
if ($LASTEXITCODE -ne 0) { throw "teammars install failed (see above)" }
# the four start-at-login entries of the old Ground Station are gone for good
Remove-Item (Join-Path ([Environment]::GetFolderPath("Startup")) "isdc_*.bat") -ErrorAction SilentlyContinue

Step "5. Telemetry (QGroundControl build for Windows)"
$TelDir = Join-Path $env:LOCALAPPDATA "TeamMARS\Telemetry"
try {
  $owner = ($Repo -replace '\.git$','' -split 'github.com[/:]')[1]
  $rels = Invoke-RestMethod "https://api.github.com/repos/$owner/releases" -Headers @{ "User-Agent" = "teammars-installer" }
  $asset = $rels | Where-Object { $_.tag_name -like "telemetry-v*" } | ForEach-Object { $_.assets } |
           Where-Object { $_.name -like "*windows*installer.exe" } | Select-Object -First 1
  if ($asset) {
    $exe = Join-Path $env:TEMP $asset.name
    Invoke-WebRequest $asset.browser_download_url -OutFile $exe
    Start-Process -FilePath $exe -ArgumentList "/S", "/D=$TelDir" -Wait
    Write-Host "Telemetry installed in $TelDir"
  } else {
    Write-Host "No telemetry-v* release yet: Telemetry skipped (stock QGroundControl works meanwhile)." -ForegroundColor Yellow
  }
} catch { Write-Host "Telemetry skipped: $_" -ForegroundColor Yellow }

Step "6. firewall (Windows asks once for admin)"
try {
  Start-Process -FilePath "cmd.exe" -ArgumentList "/c", "`"$TM`" firewall & timeout /t 4" -Verb RunAs -Wait
} catch { Write-Host "firewall skipped (admin refused): other laptops may not reach this one. Run  teammars firewall  as admin later." -ForegroundColor Yellow }

Step "7. check"
& $TM check
Write-Host ""
Write-Host "Done. Open 'TeamMARS' from the Start menu, or run:  $TM launcher" -ForegroundColor Green
Write-Host "USB radio: CH340 radios may need the WCH driver; FTDI and CP210x install by themselves."
