# 1.0.1 publish bundle (not published; nothing tagged)

- Release branch: release/1.0. PR 110 (fixes and minimal FFmpeg) merged as 3f666ef. PR 155 (ffprobe.exe dropped) merged as 0a08cc1. PR 156 (version set to 1.0.1) merged as d4d2c31.
- The version change matters: the earlier 1.0.1 run 52405166123 built an installer named v1.0.0. That run is superseded and must not be published.
- Content check: 0a08cc1 and 49473fa (the PR 155 head, run 52405166123) have the same git tree (c1f69c2). d4d2c31 is 0a08cc1 plus only the version fields (PR 156, six files), so its tree is the one built by run 52407117829 (head d85d538).
- CI run to use: 52407117829, run on PR head d85d538 (the script takes that head as -HeadSha). The release commit is d4d2c31, which has the same tree as d85d538. Success on d85d538: desktop installer, pipeline and orchestrator tests on Windows, FFmpeg minimal build.
- Artifacts (GitHub digests): posEye-Windows-Installer-v1.0.1 sha256:b7211d6f…265b5454; ffmpeg-minimal sha256:1e1ed6fc…0924b23.
- ffmpeg.exe in this build: acc015ac…f7afd. The run compiled FFmpeg from source (cache not found), so this is a second independent build that gives the same ffmpeg.exe hash as CI run 52398599599.
- Owner's PC: run fetch-verify-release.ps1 (see its header). It checks the run, the artifact digests, the ffmpeg.exe inside the installer against BUILD-INFO, the absence of ffprobe.exe, and the FFmpeg signature when gpg is present, then writes the installer hash to SHA256SUMS.txt. It stops on any mismatch and does not publish. Then run verify-release.ps1 on a test install with -InstalledDir.
- The fetch-verify-release.ps1 script has NOT been run on Windows. Its first real run is on the owner's PC.
- FFmpeg signature: not verified here; gpg is the owner's check (key FCF986EA15E6E293A5644F10B4322F04D67658D8).
- Prerelease: no. 1.0.1 is a patch and becomes "latest" when published, as the coordinator asked. Publishing needs Atharv's yes.
- Do not change the 1.0.0 release, its tag, or its files. The 1.0.0 page's FFmpeg text is in ../1.0.0-page-ffmpeg-text.md.
