"""Map the dataset's surveyed GCP observations onto posEye's extracted frames.

Each extracted frame is matched to its source still by image content (smallest mean absolute
difference of 64x43 greyscale thumbnails), and the dataset's pixel marks are scaled by the
video scale factor. Writes tags.json: the CRS header, points and observations the operator
would enter in the tagger.
"""
import json, sys
from pathlib import Path
import cv2
import numpy as np

stills_dir, frames_dir, gcp_file, out = map(Path, sys.argv[1:5])
SCALE = 0.5


def thumb(p):
    return cv2.resize(cv2.imread(str(p), cv2.IMREAD_GRAYSCALE), (64, 43), interpolation=cv2.INTER_AREA).astype(np.float32)


stills = {p.name: thumb(p) for p in sorted(stills_dir.glob("MAX_*.JPG"))}
mapping, worst = {}, 0.0
for f in sorted(frames_dir.glob("image_*.jpg")):
    t = thumb(f)
    scores = sorted((float(np.abs(t - s).mean()), n) for n, s in stills.items())
    mapping[f.name] = scores[0][1]
    worst = max(worst, scores[0][0])
    assert scores[1][0] > 3 * scores[0][0] + 1, f"ambiguous match for {f.name}: {scores[:2]}"
inverse = {v: k for k, v in mapping.items()}
assert len(inverse) == len(mapping), "two frames matched one still"

lines = gcp_file.read_text().splitlines()
points, obs = {}, []
for ln in lines[1:]:
    x, y, z, px, py, img, name = ln.split()[:7]
    if img not in inverse:
        continue
    pid = f"gcp{name}"
    points[pid] = {"id": pid, "x": float(x), "y": float(y), "z": float(z)}
    obs.append({"pointId": pid, "frame": inverse[img], "px": round(float(px) * SCALE, 2), "py": round(float(py) * SCALE, 2)})
json.dump({"crsHeader": lines[0].strip(), "points": list(points.values()), "observations": obs, "frameToStill": mapping},
          out.open("w"), indent=1)
print(f"{len(mapping)} frames mapped (worst MAD {worst:.2f}); {len(points)} points, {len(obs)} observations")
