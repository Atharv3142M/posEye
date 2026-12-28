"""The trace names the inputs, kept frames, settings, engine and outputs that made the result, by hash."""
from __future__ import annotations

from orchestrator import manifest


def test_the_trace_lists_what_was_used_and_each_output():
    m = {
        "inputs": {"video": {"sha256": "v" * 64}, "telemetry": {"sha256": "t" * 64}},
        "frames": {"counts": {"kept": 2}, "samples": [{"outcome": "kept", "sha256": "a"}, {"outcome": "kept", "sha256": "b"},
                                                     {"outcome": "blurred", "sha256": "c"}]},
        "settings": {"preset": "default"},
        "engine": {"engineVersion": "3.6.2", "image": {"digests": ["sha256:1"]}, "requestedOptions": [], "acceptedOptions": []},
        "outputs": [{"name": "model.glb", "sha256": "m" * 64}, {"name": "all.zip", "sha256": "z" * 64}],
    }
    t = manifest.trace(m)
    assert t["inputs"]["video"] == "v" * 64 and t["inputs"]["groundControl"] == "none"
    assert t["keptFrames"] == 2 and t["engineVersion"] == "3.6.2" and t["settings"] == {"preset": "default"}
    assert t["outputs"] == {"model.glb": "m" * 64}  # all.zip is left out, as the comparison leaves it out


def test_a_manifest_without_outputs_has_an_empty_trace():
    t = manifest.trace({})
    assert t["keptFrames"] == 0 and t["outputs"] == {}
