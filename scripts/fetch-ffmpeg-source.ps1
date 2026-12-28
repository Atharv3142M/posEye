# Download the FFmpeg 9.1 source archive and check it before use.
# 1. SHA-256 must match the pinned value.
# 2. The detached signature must verify against the FFmpeg release signing key, and that key's
#    fingerprint must match the one published on https://ffmpeg.org/download.html (pinned here).
# Verified 2026-12-28: the archive's signature is good for FCF986EA15E6E293A5644F10B4322F04D67658D8.
param([string]$Destination = "release")

$url = "https://ffmpeg.org/releases/ffmpeg-9.1.tar.xz"
$sig = "https://ffmpeg.org/releases/ffmpeg-9.1.tar.xz.asc"
$keyUrl = "https://ffmpeg.org/ffmpeg-devel.asc"
$sha = "1A4D394AE63D190A526CD052EB4415C156B5C5E2DF37EFAB41A7DE0B8FDE2433"
$keyFpr = "FCF986EA15E6E293A5644F10B4322F04D67658D8"

New-Item -ItemType Directory -Force -Path $Destination | Out-Null
$archive = Join-Path $Destination "ffmpeg-9.1.tar.xz"
$asc = "$archive.asc"
# gpg (Git for Windows) reads paths with forward slashes; backslashes fail with "General error".
$keyFile = (Join-Path $env:RUNNER_TEMP "ffmpeg-devel.asc") -replace '\\', '/'
$gnupg = (Join-Path $env:RUNNER_TEMP "gnupg-ffmpeg") -replace '\\', '/'
New-Item -ItemType Directory -Force -Path $gnupg | Out-Null
$archive = $archive -replace '\\', '/'
$asc = $asc -replace '\\', '/'

Invoke-WebRequest -Uri $url -OutFile $archive -UseBasicParsing
Invoke-WebRequest -Uri $sig -OutFile $asc -UseBasicParsing
Invoke-WebRequest -Uri $keyUrl -OutFile $keyFile -UseBasicParsing

$actual = (Get-FileHash -Path $archive -Algorithm SHA256).Hash
if ($actual -ne $sha) {
  Remove-Item $archive -Force
  throw "FFmpeg source archive SHA-256 is $actual, expected $sha"
}

$env:GNUPGHOME = $gnupg
gpg --batch --import $keyFile
if ($LASTEXITCODE -ne 0) { throw "Could not import the FFmpeg release key" }
$fpr = (gpg --batch --with-colons --fingerprint | Select-String -Pattern '^fpr' | Select-Object -First 1).Line.Split(':')[9]
if ($fpr -ne $keyFpr) { throw "FFmpeg release key fingerprint is $fpr, expected $keyFpr" }
gpg --batch --verify $asc $archive
if ($LASTEXITCODE -ne 0) { throw "FFmpeg source archive signature does not verify" }
Write-Host "FFmpeg 9.1 source archive verified: SHA-256 $actual, signed by $keyFpr"
