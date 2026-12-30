#!/usr/bin/env bash
# Starts Docker Engine and NodeODM 3.6.2 inside WSL2 and keeps them running. Used on a Windows runner that
# cannot run Linux containers natively: WSL2 forwards 127.0.0.1:3000 to the Windows host, where the packaged
# app reaches the engine the same way it reaches Docker Desktop's. Run as root in an Ubuntu distribution.
# The engine port is published to the WSL network only; Windows reaches it through WSL2 localhost forwarding. This is
# not Docker Desktop, so a result from it names that difference.
set -euo pipefail
export DEBIAN_FRONTEND=noninteractive
apt-get update -qq
apt-get install -y -qq docker.io ffmpeg curl >/dev/null
(dockerd > /root/dockerd.log 2>&1 &)
for _ in $(seq 1 30); do docker info >/dev/null 2>&1 && break; sleep 2; done
docker info | grep -E "Server Version|Storage Driver|Kernel Version|Operating System"
docker pull opendronemap/nodeodm:3.6.2
docker run -d --name poseye-nodeodm -p 3000:3000 opendronemap/nodeodm:3.6.2
for _ in $(seq 1 60); do curl -sf http://127.0.0.1:3000/info && echo && break; sleep 3; done
# Keep the WSL session, and so the distribution and the engine, alive until the job ends.
sleep infinity
