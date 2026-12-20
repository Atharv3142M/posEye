# posEye: growth and contributor plan

**Positioning:** Turn the drone clip and telemetry you already have into a georeferenced 3D site model on your Windows PC. Processing stays local after setup. Win on reliable import, understandable results and easy recovery, not exclusivity: [Agisoft Metashape documents video import](https://www.agisoft.com/pdf/metashape-pro_2_3_en.pdf), while [PIX4Dmatic](https://www.pix4d.com/product/pix4dmatic-large-scale-photogrammetry-software) already serves large local reconstruction jobs.

## Develop in measured stages

| Stage | Build | Evidence required to advance |
| --- | --- | --- |
| 1.0 stable | Local-first Windows, standard video/SRT workflow, dependable viewer/exports and signed packaging. | Gates in [release plan](RELEASE_PLAN_1.0.md); five named pilots, at least four independently export once. |
| 1.0.x / 1.1 | Patch feedback; add capture/input checks, camera fixtures, performance budgets and versioned job manifests. Improve job persistence based on reported failures. | At least three pilot users return within 30 days; document machine/runtime/export sizes and most frequent plain-language failures. |
| Next opt-in beta | A trusted-LAN processing worker with one pinned engine adapter, explicit consent for transfers and local fallback. Evaluate repeat flights/site history before generalizing it. | Recurring jobs that exceed desktop resources, validated retry/cancellation, measured CPU/RAM/disk and throughput, security and license review. |
| Hosted only if justified | Queues with idempotent jobs, bounded retries, per-worker resource budgets and backpressure, resumable uploads, retention/deletion and delivery of completed outputs. Explore paid team deployment or managed processing only with demonstrated demand. | Compare worker-hours/cloud cost with willingness to pay; have a viable support path and documented data terms. Leave city-scale workloads, arbitrary plugins, extra engines, and splats out of stable. |

Keep the engine replaceable without building several engines today. Define adapter operations: supported capabilities, health, submit, status, cancel, collect. Persist a versioned manifest: source fingerprints, frame sample/retention, telemetry provenance, CRS and altitude reference, exact engine/image and effective preset/options, quality kind, checkpoints if present, export inventory, errors. Do not automatically send footage, GPS, usernames, file paths or raw logs. For reports, start with opt-in aggregates or a manually reviewed log excerpt.

## Recruit collaborators without depending on one person

- Confirm a primary and backup each for release/Windows setup, renderer, geospatial fixtures/accuracy and docs/community. A backup independently runs a release or smoke once. Protect main with required checks and review; volunteers submit focused PRs, maintainers own decisions/releases. Use [GitHub community files](https://docs.github.com/en/communities/setting-up-your-project-for-healthy-contributions) and document escalation and review expectations.
- Keep the existing CONTRIBUTING guide. Add a fast lane: desktop static/fixture UI, unit tests or docs work without Docker; reserve full ODM workloads for named release runs. Keep a small, redistributable fixture locally and link large datasets with credit. Document one clean dev install and keep test commands current without hard-coded totals.
- Seed three first issues: contrast + keyboard screenshot baseline; two SRT parser fixtures with source and expected result; installer troubleshooting guide checked by a second person. Label good-first-issue only when a maintainer can review it. Larger tasks: project recovery, manifest schema, independent check dataset. Bugs include exact version, platform, expected/actual and sanitized logs. Keep public tests synthetic/authorized only.
- Weekly 30-minute triage review; target two working days for first review during launch. Post small changes and calls for contributors; keep acceptance clear enough a new contributor can finish without a maintainer's private files.

## Launch sequence

1. **Prepare proof:** Publish a reproducible, authorized capture → model example. Include input pair, attribution, actual reconstructed model, 45–60 second walkthrough, runtime/hardware, output formats and limitations. Starter download, supported OS and Troubleshooting should fit on one page. Always distinguish Site demo from application output.
2. **Private qualification:** Invite three GIS/civil lab users and two operators to use the same install pack and bring their own permitted capture. Observe install → import → first export without coaching, then collect top failures. Measure first-session setup/export rate and time-to-first-export, report sample size, and log failures rather than views or stars.
3. **Public after the gate:** Publish the release and a short LinkedIn demo with one sample and contributor link; share to relevant drone/GIS/ODM groups only after checking rules. Ask for one exact contribution (camera sample, reproducible setup issue or docs fix). Do not spend on ads before first-export activation is consistently usable.
4. **30-day check:** Look for at least three repeat users from the pilot, their main repeated use case, maintainer response times and common failure categories. Continue local workflow improvements if usage does not justify remote compute. Pitch institutions on repeatable visual site documentation; don't promise survey-grade performance, automatic accuracy on every flight or cloud scaling before evidence.

Draft launch line for use after qualification: “posEye turns a drone video and its GPS sidecar into a 3D site model on Windows. Here’s the actual input and export so you can run the same example yourself.” An external post, contributor invitation or paid campaign is a separate action, not implied by this plan.
