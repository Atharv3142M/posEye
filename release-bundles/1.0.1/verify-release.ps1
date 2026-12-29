# Run on Atharv's PC before publishing. Checks the bundle, the installer and the installed FFmpeg.
# Usage: pwsh -File verify-release.ps1 -Installer C:\path\posEye.Setup.1.0.1.exe [-InstalledDir "C:\Program Files\posEye"]
param(
  [Parameter(Mandatory=$true)][string]$Installer,
  [string]$InstalledDir = ""
)
$ErrorActionPreference = "Stop"
$bundle = Split-Path -Parent $MyInvocation.MyCommand.Path
$fail = 0
function Check($label, $actual, $expected) {
  if ($expected -eq "UNKNOWN" -or -not $expected) { Write-Host "NOT CHECKED  $label (no expected hash in SHA256SUMS.txt yet)"; $script:fail++; return }
  if ($actual.ToLower() -eq $expected.ToLower()) { Write-Host "OK           $label" } else { Write-Host "MISMATCH     $label  expected $expected  got $actual"; $script:fail++ }
}
$lines = Get-Content (Join-Path $bundle "SHA256SUMS.txt") | Where-Object { $_ -and -not $_.StartsWith("#") }
foreach ($l in $lines) {
  $parts = $l -split '\s+', 3
  $expected = $parts[0]; $name = $parts[1]
  if ($name -like "*.exe" -and $name -notlike "posEye*") { continue }   # ffmpeg.exe is checked against the installed copy below
  if ($name -like "posEye*") { continue }
  $path = Join-Path $bundle $name
  if (Test-Path $path) { Check $name (Get-FileHash $path -Algorithm SHA256).Hash $expected } else { Write-Host "MISSING      $name"; $fail++ }
}
Check "installer" (Get-FileHash $Installer -Algorithm SHA256).Hash ((($lines | Where-Object { $_ -like "*posEye.Setup*" }) -split '\s+')[0])
if ($InstalledDir) {
  $ff = Join-Path $InstalledDir "resources\ffmpeg.exe"
  if (Test-Path $ff) { Check "installed ffmpeg.exe" (Get-FileHash $ff -Algorithm SHA256).Hash "acc015ac336b2c37246b4be54eb1b61a0d97b01d4678d4834f9abf61290f7afd" } else { Write-Host "MISSING      installed ffmpeg.exe"; $fail++ }
  if (Test-Path (Join-Path $InstalledDir "resources\ffprobe.exe")) { Write-Host "UNEXPECTED   ffprobe.exe is in the installed app"; $fail++ } else { Write-Host "OK           no ffprobe.exe in the installed app" }
}
if ($fail -gt 0) { Write-Host "$fail check(s) failed or not yet filled in. Do not publish."; exit 1 }
Write-Host "All checks passed."
