# fetch-verify-release.ps1
# Run on the owner's PC, signed in to GitHub with gh as the owner. It downloads the installer from one
# CI run, checks it, and writes its hash to SHA256SUMS.txt. It stops on any mismatch.
# It does NOT publish anything.
#
# Usage (PowerShell 7 or Windows PowerShell 5.1):
#   pwsh -File fetch-verify-release.ps1 -Version 1.1.0-beta.1 -RunId 52398375436 -HeadSha 5e5d7f354e3c33a3bfd3accef7841ef9abaff630
# Requires: gh (signed in), 7-Zip (7z.exe on PATH or in C:\Program Files\7-Zip), optional gpg.
param(
  [Parameter(Mandatory=$true)][string]$Version,
  [Parameter(Mandatory=$true)][string]$RunId,
  [Parameter(Mandatory=$true)][string]$HeadSha,
  [string]$Repo = "Atharv3142M/posEye",
  [string]$WorkDir = (Join-Path $env:TEMP ("posEye-verify-" + $Version))
)
$ErrorActionPreference = "Stop"
$bundle = Split-Path -Parent $MyInvocation.MyCommand.Path
function Stop-Check($msg) { Write-Host "STOP: $msg" -ForegroundColor Red; exit 1 }
function Ok($msg) { Write-Host "OK    $msg" -ForegroundColor Green }
function Note($msg) { Write-Host "NOTE  $msg" -ForegroundColor Yellow }

# 0. Who is running this (login name only, no token)
if ($env:GITHUB_ACTIONS -eq "true") {
  $login = "github-actions (CI token)"
} else {
  $login = gh api user --jq .login 2>$null
  if (-not $login) { Stop-Check "gh is not signed in. Run: gh auth login" }
}
Ok "signed in to GitHub as $login"

# 1. The run must be a successful run of the commit we expect
$run = gh api "repos/$Repo/actions/runs/$RunId" | ConvertFrom-Json
if ($run.conclusion -ne "success") { Stop-Check "run $RunId conclusion is '$($run.conclusion)', not success" }
if ($run.head_sha -ne $HeadSha) { Stop-Check "run $RunId built $($run.head_sha), not the expected $HeadSha" }
Ok "run $RunId succeeded and built $($run.head_sha) (event: $($run.event), branch: $($run.head_branch))"

# 2. Artifacts and the digests GitHub recorded for them
$arts = (gh api "repos/$Repo/actions/runs/$RunId/artifacts" | ConvertFrom-Json).artifacts
$instName = "posEye-Windows-Installer-v$Version"
$inst = $arts | Where-Object { $_.name -eq $instName }
$ffart = $arts | Where-Object { $_.name -eq "ffmpeg-minimal" }
if (-not $inst) { Stop-Check "no artifact named $instName in run $RunId" }
if (-not $ffart) { Stop-Check "no ffmpeg-minimal artifact in run $RunId" }
if ($inst.expired -or $ffart.expired) { Stop-Check "an artifact has expired" }
Ok "artifacts found: $instName ($($inst.digest)), ffmpeg-minimal ($($ffart.digest))"

# 3. Download into a fresh folder
if (Test-Path $WorkDir) { Stop-Check "$WorkDir already exists; remove it or pass -WorkDir" }
New-Item -ItemType Directory -Path $WorkDir | Out-Null
$dl = Join-Path $WorkDir "download"; New-Item -ItemType Directory -Path $dl | Out-Null
gh run download $RunId --repo $Repo -n $instName -D (Join-Path $dl "inst")
gh run download $RunId --repo $Repo -n "ffmpeg-minimal" -D (Join-Path $dl "ff")
if ($LASTEXITCODE -ne 0) { Stop-Check "gh run download failed" }

# 4. The downloaded content must match the digest GitHub recorded (artifact digests are of the zip)
function Zip-Of($name) {
  # The artifact's own zip, fetched through the API. cmd keeps the bytes intact (PowerShell's pipeline would not).
  $id = ($arts | Where-Object { $_.name -eq $name }).id
  $out = Join-Path $WorkDir ("$name.zip")
  # A job with a timeout: a hung download must stop the run, not wait forever. One retry.
  for ($try = 1; $try -le 2; $try++) {
    if (Test-Path $out) { Remove-Item $out -Force }
    $job = Start-Job -ScriptBlock { param($repo, $id, $out) cmd /c "gh api repos/$repo/actions/artifacts/$id/zip > `"$out`"" } -ArgumentList $Repo, $id, $out
    $done = Wait-Job $job -Timeout 300
    if ($done) { Receive-Job $job | Out-Null }
    Remove-Job $job -Force
    if ($done -and (Test-Path $out) -and (Get-Item $out).Length -gt 0) { return $out }
    Write-Host "NOTE  zip download of $name try $try failed or timed out; retrying once" -ForegroundColor Yellow
  }
  Stop-Check "could not download the zip of $name (empty or timed out twice)"
}
$instZip = Zip-Of $instName
$ffZip = Zip-Of "ffmpeg-minimal"
foreach ($pair in @(@($instZip,$inst.digest,$instName), @($ffZip,$ffart.digest,"ffmpeg-minimal"))) {
  $got = "sha256:" + (Get-FileHash $pair[0] -Algorithm SHA256).Hash.ToLower()
  if ($got -ne $pair[1]) { Stop-Check "artifact $($pair[2]) digest $got does not match GitHub's $($pair[1])" }
  Ok "artifact $($pair[2]) matches its GitHub digest"
}

# 5. The FFmpeg that the build recorded
$buildInfo = Get-ChildItem (Join-Path $dl "ff") -Recurse -Filter BUILD-INFO.txt | Select-Object -First 1
if (-not $buildInfo) { Stop-Check "BUILD-INFO.txt not in the ffmpeg-minimal artifact" }
$recFf = (Select-String -Path $buildInfo.FullName -Pattern '^ffmpeg.exe SHA-256: (\w+)').Matches[0].Groups[1].Value.ToLower()
Ok "build recorded ffmpeg.exe SHA-256 $recFf"

# 6. Open the installer (NSIS, unpacked with 7-Zip; nothing is installed)
$inst_exe = Get-ChildItem (Join-Path $dl "inst") -Recurse -Filter "posEye.Setup*.exe" | Select-Object -First 1
if (-not $inst_exe) { Stop-Check "installer exe not found in the artifact" }
$sevenZ = (Get-Command 7z -ErrorAction SilentlyContinue).Source
if (-not $sevenZ) { $sevenZ = "C:\Program Files\7-Zip\7z.exe" }
if (-not (Test-Path $sevenZ)) { Stop-Check "7-Zip not found. Install 7-Zip to check the installer contents" }
$unpack = Join-Path $WorkDir "unpacked"
& $sevenZ x -y "-o$unpack" $inst_exe.FullName | Out-Null
# electron-builder NSIS keeps the app payload in a nested .7z (app-64.7z); unpack those too
$nested = @(Get-ChildItem $unpack -Recurse -Filter *.7z)
foreach ($n in $nested) {
  $sub = Join-Path $unpack ("nested-" + $n.BaseName)
  & $sevenZ x -y "-o$sub" $n.FullName | Out-Null
}
$roots = @($unpack)
$ffInInst = Get-ChildItem $unpack -Recurse -Filter ffmpeg.exe -ErrorAction SilentlyContinue | Select-Object -First 1
if (-not $ffInInst) {
  # Fall back to a silent install into a scratch folder (nothing is installed on this machine)
  $inst_dir = Join-Path $WorkDir "installed"
  Start-Process -FilePath $inst_exe.FullName -ArgumentList @("/S", "/D=$inst_dir") -Wait
  $roots += $inst_dir
  $ffInInst = Get-ChildItem $inst_dir -Recurse -Filter ffmpeg.exe -ErrorAction SilentlyContinue | Select-Object -First 1
}
if (-not $ffInInst) { Stop-Check "ffmpeg.exe not found in the installer or in a silent install" }
$ffHash = (Get-FileHash $ffInInst.FullName -Algorithm SHA256).Hash.ToLower()
if ($ffHash -ne $recFf) { Stop-Check "ffmpeg.exe in the installer is $ffHash, the build recorded $recFf" }
Ok "ffmpeg.exe inside the installer matches the build log"
$probe = $roots | ForEach-Object { Get-ChildItem $_ -Recurse -Filter ffprobe.exe -ErrorAction SilentlyContinue }
if ($probe) { Stop-Check "ffprobe.exe is inside the installer, but it should not be" }
Ok "no ffprobe.exe inside the installer"

# 7. FFmpeg source signature (gpg, if present)
$asc = Join-Path $bundle "sources/ffmpeg-9.1.tar.xz.asc"; $src = Join-Path $bundle "sources/ffmpeg-9.1.tar.xz"
if (-not (Get-Command gpg -ErrorAction SilentlyContinue)) { Note "FFmpeg signature NOT checked: gpg is not installed" }
elseif (-not (Test-Path $asc) -or -not (Test-Path $src)) { Note "FFmpeg signature NOT checked: source or .asc missing from the bundle" }
else {
  $key = "FCF986EA15E6E293A5644F10B4322F04D67658D8"
  gpg --list-keys $key 2>$null | Out-Null
  if ($LASTEXITCODE -ne 0) { gpg --recv-keys $key 2>$null | Out-Null }
  gpg --verify $asc $src 2>&1 | Tee-Object -Variable gpgOut | Out-Null
  if ($LASTEXITCODE -ne 0) { Stop-Check "FFmpeg source signature does not verify against $key" }
  Ok "FFmpeg source signature verifies against key $key"
}

# 8. Write the installer hash into the bundle's SHA256SUMS.txt (stop on any mismatch)
$instHash = (Get-FileHash $inst_exe.FullName -Algorithm SHA256).Hash.ToLower()
$sums = Join-Path $bundle "SHA256SUMS.txt"
$lines = Get-Content $sums
$new = @(); $done = $false
foreach ($l in $lines) {
  if ($l -match "posEye\.Setup\.$([regex]::Escape($Version))\.exe" -or $l -match "^UNKNOWN\s+posEye\.Setup") {
    if ($l -match "^UNKNOWN") { $new += "$instHash  $($inst_exe.Name)  (CI run $RunId, commit $HeadSha, checked by fetch-verify-release.ps1)"; $done = $true; continue }
    if ($l.Split(" ")[0] -ne $instHash) { Stop-Check "SHA256SUMS.txt already has a different hash for the installer" }
    $done = $true
  }
  $new += $l
}
if (-not $done) { Stop-Check "no installer line in SHA256SUMS.txt to write to" }
Set-Content -Path $sums -Value $new -Encoding utf8
Ok "installer SHA-256 $instHash written to SHA256SUMS.txt"

Write-Host ""
Write-Host "Installer: $($inst_exe.FullName)"
Write-Host "Next (not done by this script): install on a test machine, then run verify-release.ps1 with -InstalledDir. Publishing needs Atharv's yes."
