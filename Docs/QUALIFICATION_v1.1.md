# posEye 1.1: qualification of the combined work

26 December 2026. Tests the stacked pull requests #21 to #25 together, plus the fixes made here. The gates for 1.0 are in [RELEASE_PLAN_1.0.md](RELEASE_PLAN_1.0.md).

**Decision: not ready to publish.** 1.0.0 comes first and still has open gates. The 1.1 work passed what could be tested here, after five faults were fixed. What is missing is in the last section.

## Acceptance

| Requirement | Result | Evidence |
| --- | --- | --- |
| Tests | Pass | Windows CI, Python and desktop |
| Real flights | Pass at Fast, on short clips | Two flights, below. Balanced was tested in [#22](https://github.com/Atharv3142M/posEye/pull/22) |
| Better than the baseline | Pass for Path5 at Balanced, with one exception | Frame filter, below |
| Older projects still work | Pass | Older projects, below |
| Speed | Preparation unchanged, reconstruction 20% to 45% longer | Speed, below |
| Packaged Windows app | Pass with a stand-in engine | CI installs the app, ends it in mid-job, presses Resume and checks both records |
| Beta published | Not done | Waits for 1.0.0 and the owner |

## Faults found and fixed

1. **Fast projects with control points did not report how well they fit them**, and called their scale ordinary GPS. The engine works this out with its report, which Fast leaves out.
2. **Phantom 4 RTK flights lost every position** when the drone wrote `RTK(...)` instead of `GPS(...)`.
3. **Deleting a stopped project left its work running in the engine**, ahead of the next project.
4. **`NODEODM_URL` was ignored by projects**, although Troubleshooting gives it as the way around a busy port 3000.
5. **A project whose engine address had changed could not be resumed**: it kept asking the old address. Now it sends its frames to the new one.

Each has a test. For 1 to 4 the test failed before the fix; 5 is part of the test for 4.

## Real flights

From source on Linux, 4 CPU cores, 16 GB, NodeODM 3.6.2, Fast. "Killed" means the service was ended with SIGKILL.

| Flight | What was done | Result |
| --- | --- | --- |
| First 20 s of [Path5](https://zenodo.org/records/17990832), 4K, 30 GPS entries a second | Two projects started; killed with one in the engine and one waiting; both resumed | Both finished in order with 48 of 48 frames placed. The first continued the same engine task |
| The same 20 s clip, NodeODM 3.6.2 in its Docker container on a Linux cloud VM (4 cores, 15 GB), Medium, then two projects at Fast | Medium: killed with SIGKILL at 38% in the engine, then resumed. Fast: two queued, first killed in the engine, both resumed | Medium: finished, 48 of 48 placed, and the resume sent no new engine task. Fast: both finished in order; the second sent its own task only after the first ended. Run on main 56bcc99 |
| First 60 s of [a Phantom 4 RTK flight](https://zenodo.org/records/23249633), 4K, one GPS entry a second, nine surveyed targets | Paused for control points, killed, exported 6 points through the tagger's service, submitted, killed in the engine, resumed | Finished, 32 of 32 frames placed, record holds the hash and counts of the control file |
| The same, with **Run again** | Same control file, after fix 1 | Fit to the 6 points: 0.14 m RMS. The comparison found the inputs and frames the same and named the changed engine option |

The two identical Path5 projects gave models of 72,000 and 28,000 triangles. Fast is not repeatable on that flight ([benchmark](../scripts/benchmark/README.md)).

**Three targets were kept out of the control file** and compared with their survey afterwards, by triangulating them from the solved cameras. The error was 0.39 m in the first run and 0.37 m in the second (3D RMS; largest 0.5 m). This is one flight over about 10 m of lawn at the lowest quality. It is not an accuracy claim for posEye. The targets were marked by image tracking from the publisher's marks in the first frame and checked by eye in two later frames.

## Frame filter

Path5 at 3 fps, full 64 s, prepared again with the combined code:

| | 1.0.0-rc.1 | #22 | Combined |
| --- | --- | --- | --- |
| Frames kept, all with GPS | 96 of 192 | 166 of 193 | 166 of 193 |
| Preparation time | 57 s | 58 s | 57 s |
| Peak memory, Python and FFmpeg | 249 and 504 MB | 244 and 504 MB | 244 and 506 MB |

The 166 pictures are identical to those of #22. Their positions differ by up to 1.3 m, because positions are now interpolated (#24). So the cameras were solved three more times at Balanced: all 166 aligned each time, 1.5 m RMSE and at most 4.8 m from GPS (a path counts as wrong above 6 m). No full Balanced model was made from the combined code.

The results of #22 against the old filter, at Balanced:

- **Better:** holes in the map fell from 2.0% to 0.2%. Camera error against GPS was 1.4 to 1.7 m, before 1.8 to 2.1 m, in the runs that went right.
- **Not proven:** fewer badly bent paths (0 of 8, before 2 of 9) can still be chance. The slow orbit showed no gain.
- **Exception:** the rule set beforehand was that the new map covers no less of the same ground. It lacks 12%. The old map is folded where most of that is, so #22 accepted it. The owner may judge otherwise.

## Older projects

Projects were made with the code of 0.1.9, 0.2.0 and 1.0.0-rc.1, using a recorded engine result, and opened with the combined code.

- Finished projects open and export, and their model and archive files are unchanged. Run again works; the comparison says "not recorded" for what the old version never stored.
- Projects stopped while waiting or processing open as interrupted and offer only a new start.
- A project paused for control points in 0.2.0 or rc.1 still accepts its file and finishes.
- Going back: finished 1.1 projects open in 0.1.9 and rc.1, and keep their records when opened in 1.1 again. Unfinished ones were not tried.

## Speed

Preparation takes as long as before (table above). Opening a folder of four or five projects took about one second, with the engine working beside it. The engine's peak memory on the 20 s clips at Fast was 3.3 GB. More frames make reconstruction 20% to 45% longer (#22).

## Still open

| Gap | What it needs |
| --- | --- |
| Resume and queue in the packaged Windows app with the real engine | Passes on a GitHub Windows runner (`resume-real-engine-windows.yml`): the 1.1.0-beta.1 installer, NodeODM 3.6.2 in Docker Engine inside WSL2, two Path5 projects. Still needs one run on a Windows 11 PC with Docker Desktop, which is the route users have |
| Two projects at once | Not offered. The engine runs one task at a time by default. Needs a measurement at Balanced on a PC with 32 GB or more |
| Warning when solved cameras are far from GPS | Development. Without it, Fast can deliver a bent model of Path5 that looks finished |
| Autel | A full recording with its video and a clear licence ([issue 18](https://github.com/Atharv3142M/posEye/issues/18)) |
| Mavic Air 2, Air 2S and Mavic Pro telemetry with video | One flight of each with its SRT. Only the telemetry files were tested |
| Accuracy | More flights with surveyed points kept out of the control file, at Balanced |
| Beta | 1.0.0 released, then the owner's go-ahead |

## Packaged run on a Windows PC with Docker (open)

Not run yet. It needs a Windows 11 PC with Docker Desktop. Only the owner's PC may be used. Steps:

1. Install the 1.1.0-beta.1 installer from its release page and check its SHA-256 against `SHA256SUMS.txt`. Start Docker Desktop and wait until it reports running.
2. Start posEye. Wait for **Engine ready**. Create project A from a 20 s clip with its SRT, at Fast.
3. When A reaches the reconstruction stage (about 40%), end the app from Task Manager (not the window), with its engine task running.
4. Reopen posEye. Find A in the list and press **Resume**. Create project B from the same clip at Fast, and while A is still running, press **Start** on B.
5. Let both finish.

**Pass when all of these hold:**
- After step 4, A resumes at the engine stage (its record shows `from: engine`), with no second upload. The engine task list in Docker's NodeODM shows one task for A, not two.
- A ends ready with every frame placed, and its record lists the resume.
- B waits in the queue (status `queued`) while A runs. B sends its own engine task only after A ends.
- B ends ready with its record and a model.
- No error is shown in the app, and the app log has no traceback.

Record the Windows, Docker Desktop and NodeODM versions, the installer SHA-256 and the result of each step in `Docs/RELEASE_PLAN_1.0.md` or issue 13.

A failure in step 4 is a bug: keep the project folder and the app log, and do not run the steps again until it is fixed.

## Packaged app with a real engine on a GitHub Windows runner

`.github/workflows/resume-real-engine-windows.yml` runs `scripts/smoke-resume-real.cjs` on `windows-2025`. It installs the published 1.1.0-beta.1 installer (SHA-256 checked), cuts the first 20 s of Path5, and does the packaged resume and queue flow: the first project is killed in the engine, the app restarts, both projects resume and finish, and the engine gets one task for each project. The records show the resume from the engine step.

Route differences from a user's PC, so a result here names them:
- The engine is Docker Engine 29 in Ubuntu on WSL2 (`scripts/start-nodeodm-wsl.sh`), not Docker Desktop. The image is the same, `opendronemap/nodeodm:3.6.2`.
- The runner is Windows Server 2025, not Windows 11.
- The engine port is published inside WSL only; Windows reaches it through WSL2 localhost forwarding. Nothing is exposed to a public address.
- The job takes about 25 minutes, most of it in the engine.

## First launch with Docker Engine in WSL2 (issue 13, hosted runner)

`.github/workflows/first-launch-wsl.yml` (manual run only) runs posEye 1.0.1, the current stable, on `windows-2025`, with Docker Engine 29.1.3 in Ubuntu on WSL2 (`scripts/wsl-docker-engine.sh`), not Docker Desktop. It checks the installer SHA-256 against the release `SHA256SUMS.txt`. `scripts/first-launch-wsl.cjs` drives the app and writes every status change to a log, kept as an artifact.

Run: https://github.com/Atharv3142M/posEye/actions/runs/52750806626 (test branch `claude/project-thread-mgtx75`, before this file was added).

| Item | Result |
|---|---|
| Launch with the NodeODM image absent and Docker running, one launch | Pass: Engine ready about a minute after launch. The app pulled `opendronemap/nodeodm:3.6.2` (0.80 GB) and reported version 3.6.2. |
| Network cut during the image download | Pass: `nodeodm_offline`, with "Check the internet connection, then select Retry setup; finished parts are kept." |
| Network restored, Retry setup in the same window | Pass: pull, start and wait to Engine ready, without a restart. |
| Windows, WSL and Docker versions; installer SHA-256 | Windows Server 2025 build 26100; WSL 2; Docker Engine 29.1.3 (Linux). The installer matched the release `SHA256SUMS.txt`. |
| Docker Desktop installed but closed, then started by the app | Not tested: hosted runners cannot run Docker Desktop. |

Route differences from a user's PC, so a result here names them:
- Docker Engine in WSL2, not Docker Desktop. The image is the same.
- Windows Server 2025 x64 VM, not a Windows 11 client.
- Smart App Control and SmartScreen are not covered for a normal user.
- No clean consumer profile, and no cancel at each setup step on Windows.

Issue 13 stays open until a Windows 11 PC with Docker Desktop, installed and closed, runs the same steps.
