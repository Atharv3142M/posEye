#!/usr/bin/env bash
# Run the pinned NodeODM engine on a folder of geotagged images, with the prevention-test options.
# usage: run_engine.sh <dataset dir with images/> <work dir> [extra engine args...]
set -euo pipefail
IMAGE="opendronemap/nodeodm@sha256:fcd99eb23d8db194a7d1dc95f029f518283b3d6be32dd64422395f4e7af56720"
data="$1"; work="$2"; shift 2
rm -rf "$work"; mkdir -p "$work/odm/code"
cp -r "$data/images" "$work/odm/code/images"
args=(--end-with odm_report --feature-quality high --pc-quality low --skip-3dmodel --fast-orthophoto --orthophoto-resolution 10 "$@")
start=$(date +%s)
set +e
docker run --rm -v "$work/odm:/datasets" --entrypoint bash "$IMAGE" -c 'bash /code/run.sh --project-path /datasets code "$@"' - "${args[@]}" > "$work/engine.log" 2>&1
code=$?
set -e
echo "exit=$code seconds=$(( $(date +%s) - start ))" | tee "$work/status.txt"
