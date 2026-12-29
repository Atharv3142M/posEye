# 1.1.0-beta.1 publish bundle (not published; nothing tagged)

- Candidate: main at 5e5d7f3 (PR 152 merged; main is frozen for the beta).
- CI: run 52398375436 (main, all jobs success).
- Installer: posEye.Setup.1.1.0-beta.1.exe from CI run 52398375436 (artifact posEye-Windows-Installer-v1.1.0-beta.1, GitHub digest sha256:746fb394…52cd5). Not yet downloaded here. On the owner's PC run fetch-verify-release.ps1 (see its header). It checks the run, the artifact digests, ffmpeg.exe inside the installer against BUILD-INFO (acc015ac…f7afd), the absence of ffprobe.exe, and the FFmpeg signature when gpg is present, then writes the installer hash into SHA256SUMS.txt. It stops on any mismatch and publishes nothing. Then run verify-release.ps1 on a test install.
- The fetch script has NOT been run on Windows yet.
- Prerelease: yes. Mark as pre-release, not latest, when published.
- FFmpeg and zlib sources in sources/. The FFmpeg release signature must be checked on the owner's PC (key FCF986EA15E6E293A5644F10B4322F04D67658D8).
- The release page must link the FFmpeg source, zlib source and build script before publishing (see the notes' FFmpeg source item).
- No change to 1.0.0 or its files.
