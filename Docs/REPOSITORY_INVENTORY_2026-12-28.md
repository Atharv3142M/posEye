# Repository inventory, 2026-12-28

**Source SHA:** `fddc602ba7cfbd4584386d8eb25953c996fe9aa5` (main, merge of PR #52). CI run 52311340665 on this SHA: success.
**Scope:** 296 tracked files, 36 remote branches, 0 open pull requests, 6 open issues (#13, #15, #16, #18, #19, #53), 11 tags (v0.1.0 to v0.1.9, v1.0.0).
**Method:** `git fetch`, `git branch -r`, ancestry with `git merge-base --is-ancestor` against `origin/main`, PR lookup by head branch with `gh api`. Nothing was deleted or pushed to any branch in this inventory.

## Remote branches

"Ahead" counts commits on the branch that are not on main. "Behind" counts commits on main that the branch lacks. Every branch whose PR is closed and merged is a safe deletion candidate only after the maintainer confirms (see the policy note below).

| Branch | Tip | Tip date | Ahead / behind main | Ancestor of main | PR | Class and risk |
|---|---|---|---|---|---|---|
| `main` | fddc602b | 2026-12-28 | 0 / 0 | n/a | none | Default. Keep. |
| `website` | eaae79dd | 2026-12-27 | 25 / 118 | no | none | Live website deployment branch. Keep. Merging PR 46 publishes the site; owner decision only. |
| `claude/website-pass5` | 1e3bd176 | 2026-12-28 | 23 / 118 | no | #46 closed | Website work, unmerged. Keep and ask owner. |
| `claude/website-pass4` | 22ec32ad | 2026-12-27 | 19 / 118 | no | #41 closed | Website work, unmerged. Keep and ask owner. |
| `claude/website-pass3` | 2811d4ab | 2026-12-27 | 17 / 118 | no | #40 closed | Website work, unmerged. Keep and ask owner. |
| `claude/website-visual` | e4ebf321 | 2026-12-27 | 16 / 118 | no | #39 closed | Website work, unmerged. Keep and ask owner. |
| `claude/website-motion` | 7ac97f6f | 2026-12-27 | 15 / 118 | no | #38 closed | Website work, unmerged. Keep and ask owner. |
| `claude/website-production` | 816db5b3 | 2026-12-27 | 14 / 118 | no | #37 closed | Website work, unmerged. Keep and ask owner. |
| `claude/website-design` | cea44fd2 | 2026-12-27 | 13 / 118 | no | #36 closed | Website work, unmerged. Keep and ask owner. |
| `claude/website-polish` | 99e279f0 | 2026-12-27 | 8 / 118 | no | #35 closed | Website work, unmerged. Keep and ask owner. |
| `claude/website-gplv3-licence` | 8b66654e | 2026-12-27 | 7 / 118 | no | #30 closed | Website work, unmerged. Keep and ask owner. |
| `claude/website-seo-meta` | 21b3cf66 | 2026-12-27 | 7 / 118 | no | #33 closed | Website work, unmerged. Keep and ask owner. |
| `claude/project-thread-4o4xam` | b10b430d | 2026-12-27 | 1 / 67 | no | #24 closed | Closed unmerged PR. Ambiguous. Keep for review. |
| `claude/project-thread-c8bzyi` | db44aa10 | 2026-12-27 | 1 / 68 | no | #23 closed | Closed unmerged PR (project manifest reproduce/compare). Keep for review. |
| `claude/project-thread-cvtw5w` | 0de42335 | 2026-12-18 | 1 / 113 | no | #8 closed | Old closed unmerged PR. Keep for review. |
| `claude/project-thread-em62yp` | 4d5704ca | 2026-12-27 | 1 / 71 | no | #21 closed | Closed unmerged PR. Keep for review. |
| `claude/project-thread-re4qk1` | febcfa3c | 2026-12-27 | 1 / 64 | no | #25 closed | Closed unmerged PR (resume/queue; the feature is in main by other work). Keep for review. |
| `claude/project-thread-tz1524` | 633b80bb | 2026-12-27 | 1 / 69 | no | #22 closed | Closed unmerged PR. Keep for review. |
| `diag/electron-sandbox` | 5c1514d8 | 2026-12-23 | 1 / 87 | no | none | Diagnostic branch with no PR. Keep for review. |
| `claude/progressive-cloud` | a330712e | 2026-12-27 | 0 / 36 | yes | #43 closed | Merged. Safe candidate. |
| `claude/clip-planes` | 227c254c | 2026-12-27 | 0 / 30 | yes | #45 closed | Merged. Safe candidate. |
| `claude/height-camera-docs-1798375873` | a42ff256 | 2026-12-27 | 0 / 1 | yes | #52 closed | Merged. Safe candidate. |
| `claude/project-thread-79ilje` | 8e2efd80 | 2026-12-27 | 0 / 17 | yes | #26 closed | Merged. Safe candidate. |
| `claude/project-thread-aricqu` | 081897ec | 2026-12-27 | 0 / 43 | yes | #34 closed | Merged. Safe candidate. |
| `claude/project-thread-d2wcgv` | 94167e58 | 2026-12-27 | 0 / 56 | yes | #28 closed | Merged. Safe candidate. |
| `claude/project-thread-f20n9j` | 5c9b5c2a | 2026-12-27 | 0 / 10 | yes | #49 closed | Merged. Safe candidate. |
| `claude/project-thread-f20n9j-camera-check` | 42923845 | 2026-12-27 | 0 / 4 | yes | #51 closed | Merged. Safe candidate. |
| `claude/project-thread-f20n9j-fixes` | fd0090c2 | 2026-12-27 | 0 / 6 | yes | #50 closed | Merged. Safe candidate. |
| `claude/project-thread-kt40fd` | 4a566f35 | 2026-12-27 | 0 / 18 | yes | #47 closed | Merged. Safe candidate. |
| `claude/project-thread-lr8jdn` | 2b249ae0 | 2026-12-27 | 0 / 35 | yes | #44 closed | Merged. Safe candidate. |
| `claude/project-thread-r34hgr` | b9273b62 | 2026-12-27 | 0 / 44 | yes | #32 closed | Merged. Safe candidate. |
| `claude/project-thread-v26ws5` | 1c9e195e | 2026-12-27 | 0 / 60 | yes | #27 closed | Merged. Safe candidate. |
| `claude/project-thread-y52bxc` | dea72559 | 2026-12-27 | 0 / 54 | yes | #29 closed | Merged. Safe candidate. |
| `claude/project-thread-z0hnsl` | cd941d6d | 2026-12-27 | 0 / 47 | yes | #31 closed | Merged. Safe candidate. |
| `claude/release-1-0-0` | 4f10baaf | 2026-12-27 | 0 / 74 | yes | #48 closed | Release branch, merged. Keep until the release process is confirmed. Do not delete release branches. |
| `fix/1.0-first-launch` | f834caea | 2026-12-27 | 0 / 76 | yes | #12 closed | Merged fix branch. Safe candidate after owner review. |

## Deletion policy

No branch was deleted. The mandate allows deleting confirmed merged scratch branches only if an explicit repository policy authorizes it. No such policy was found in CONTRIBUTING.md or the repository settings reviewed here. The 14 merged branches above are therefore listed as candidates for the owner to approve in one batch. The `claude/release-1-0-0` and `fix/1.0-first-launch` branches should be kept until the owner confirms they are not needed for reproducing 1.0.0.

Closed PRs with unmerged commits (`claude/project-thread-*` with one commit ahead, and `diag/electron-sandbox`) may hold work that never reached main. Each needs an owner decision before deletion.

## Tags and release assets

| Tag | Release | Pre-release | Assets |
|---|---|---|---|
| v1.0.0 | published 2026-12-27 | no | `posEye.Setup.1.0.0.exe` (SHA-256 `521dcc70ae8dd67c9b8cd9961fe2602fe8f5dfd2f4ad762f354171876b22b9a6`), `SHA256SUMS.txt` |
| v0.1.9 to v0.1.0 | published | yes | Installers as recorded in their release notes |

Versions 0.1.8.1, 0.2.0 and 1.0.0-rc.1 have no tag and no release. Do not create them without the owner.

## Tracked files that need a decision

| Path | Why it is tracked | Action |
|---|---|---|
| `apps/desktop/tests/fixtures/box_draco.glb` | Required by the Draco integration test. `.gitignore` allows it on purpose. | Keep. |
| `apps/orchestrator/tests/fixtures/history/run-{a,b}/odm/odm_dem/dsm.tif` | Test fixtures for site-history comparison. Tracked despite `*.tif` in `.gitignore`. Size is small. | Keep. Document the exception in `.gitignore`. Done in this change set. |
| `apps/desktop/public/draco/*` | Offline decoders shipped in the app (about 1.4 MB). | Keep. |
| `posEye.png` at root and `apps/desktop/src/renderer/public/posEye.png` | Duplicate logo (260 KB each). | Decide later; not changed here. |
| `Docs/screenshots/**` | Evidence screenshots for releases. | Keep. |

No secret pattern (AWS key, GitHub token, Slack token, private key block, generic API key) was found in tracked files.
