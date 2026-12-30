#!/usr/bin/env bash
# CI helper for hosted Windows runners: Docker Engine inside WSL2 Ubuntu, reachable from Windows as
# tcp://127.0.0.1:2375 (WSL2 forwards loopback). This is not Docker Desktop; results that depend on it say so.
# Usage: wsl-docker-engine.sh install | start | stop | cut | restore | image-absent
set -uo pipefail
export DEBIAN_FRONTEND=noninteractive
IMAGE=opendronemap/nodeodm:3.6.2
case "${1:-}" in
  install)
    apt-get update -qq && apt-get install -y -qq docker.io iptables curl >/dev/null
    ;;
  start)
    # Keeps dockerd and this WSL session alive until the job ends (the sleep at the end of this case).
    (dockerd -H unix:///var/run/docker.sock -H tcp://127.0.0.1:2375 > /root/dockerd.log 2>&1 &)
    for _ in $(seq 1 40); do docker -H tcp://127.0.0.1:2375 info >/dev/null 2>&1 && break; sleep 2; done
    docker -H tcp://127.0.0.1:2375 info --format 'Engine {{.ServerVersion}} {{.OSType}} {{.OperatingSystem}}'
    sleep infinity
    ;;
  stop)
    pkill dockerd; sleep 3; true
    ;;
  cut)
    # Drops new outbound HTTPS from this distribution, so an image pull stalls or fails.
    iptables -I OUTPUT -p tcp --dport 443 -j DROP && echo "network cut: outbound 443 dropped"
    ;;
  restore)
    while iptables -D OUTPUT -p tcp --dport 443 -j DROP 2>/dev/null; do :; done
    echo "network restored"
    ;;
  image-absent)
    docker -H tcp://127.0.0.1:2375 rmi -f "$IMAGE" >/dev/null 2>&1; docker -H tcp://127.0.0.1:2375 images --format '{{.Repository}}:{{.Tag}}' | grep -c nodeodm || true
    ;;
  *) echo "usage: $0 install|start|stop|cut|restore|image-absent"; exit 2 ;;
esac
