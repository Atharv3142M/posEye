FFmpeg in posEye: licence, exact build and source
=================================================

This folder is packaged in the installer as resources\ffmpeg-notices\.

Component    ffmpeg.exe (resources\ffmpeg.exe)
Version      FFmpeg 9.1 (build string 9.1-essentials_build-www.gyan.dev)
Build        gyan.dev "essentials" static Windows x64 build, from
             https://www.gyan.dev/ffmpeg/builds/packages/ffmpeg-9.1-essentials_build.zip
SHA-256      ED8F66CB877087A96F5BBB40A2944F0E764F2AD8870D5CB647360D912E62BC07  (ffmpeg.exe)
Licence      GNU General Public License, version 3 or later. The build is configured with
             --enable-gpl and --enable-version3, so the LGPL alone does not apply.
             The full licence text is COPYING.GPLv3 in this folder. It is the same GPLv3
             text as posEye's LICENSE.txt.
Configuration  ffmpeg-buildconf.txt in this folder. The release build writes it from the
             ffmpeg.exe it ships, with `ffmpeg -version`, `-buildconf` and `-L`.

Source
------
The FFmpeg source for this build is FFmpeg at commit 74e4393595:
https://github.com/FFmpeg/FFmpeg/commit/74e4393595

The corresponding source for each release is attached to that release, beside the installer,
as the FFmpeg source archive named in the release notes. Its SHA-256 is listed in the release's
SHA256SUMS.txt. You can also ask for the source by writing to the posEye project.

Libraries enabled in this build
-------------------------------
The GPL-licensed libraries linked into this build are: libx264, libx265, libxvid, libvidstab,
Rubber Band (librubberband), and the AviSynth interface (avisynth). The source of each counts as
part of the corresponding source for this build.
The full list is in ffmpeg-buildconf.txt. Each library's licence is to be confirmed from its own
source before a release (see Docs/FFMPEG_SOURCE_GAP.md).
