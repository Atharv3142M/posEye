# Frame overrides

A person can leave a kept frame out of the next run, with a reason. The original frame record is never changed.

## Design

- **Originals never change.** `frames.samples` is what the run decided. An override is a separate entry in the manifest's
  `overrides` list, keyed by the sample's `index`: `{index, action: "exclude", reason, at}`.
- **Only exclusion.** A dropped frame cannot be put back, because extraction deletes its picture. That is refused with the
  reason. Adding frames back needs the raw frames kept, which is a separate change.
- **The reason is required** (1 to 300 characters) and is stored with the override.
- **Outputs are marked out of date.** A run records the overrides it was made with (`overridesAtRun`). When the active
  overrides differ, the outputs are out of date until the project is processed again. The API reports this as
  `staleOutputs`, with the frames added and removed.
- **The engine input is one function.** `engine_frames(manifest)` gives the kept frames that go into a run, with the
  overrides applied. It is not yet used by the run path (see below).

## Routes

- `GET /jobs/{id}/overrides`: the overrides, `staleOutputs` (or null), and the number of frames a run would use.
- `POST /jobs/{id}/overrides` with `{index, reason}`: leave a kept frame out. Refused for frames the filter dropped.
- `DELETE /jobs/{id}/overrides/{index}`: put the frame back.

Only projects in the ready state accept these. Every change is saved in `project_manifest.json` in the project folder.

## Not done yet

- The run path does not use `engine_frames` yet. Until it does, an override is recorded and shown but has no effect on the
  engine. The change that wires it in changes what goes to the engine, so it stays unmerged until the v1.1 beta is cut.
- No viewer control. Overrides are set through the API only.
- Processing again from the app does not yet record `overridesAtRun`.
