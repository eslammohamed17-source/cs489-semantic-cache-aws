#!/usr/bin/env bash
# Installs the draw.io desktop app on the EC2 worker so jobs/make_drawio.py can export the AWS
# architecture diagram (architecture_aws.drawio) to PNG headlessly (under Xvfb). Idempotent.
set -euo pipefail
export DEBIAN_FRONTEND=noninteractive
# Electron needs libasound.so.2, which Ubuntu 24.04 ships as libasound2t64 (not pulled in by the .deb)
sudo -E apt-get install -y -q libasound2t64 2>/dev/null || sudo -E apt-get install -y -q libasound2 || true
command -v drawio >/dev/null && { echo "draw.io already installed"; exit 0; }
sudo -E apt-get update -y -q
sudo -E apt-get install -y -q xvfb jq curl
url="$(curl -fsSL https://api.github.com/repos/jgraph/drawio-desktop/releases/latest \
  | jq -r '.assets[].browser_download_url' | grep -E 'drawio-amd64-.*\.deb$' | head -n1)"
echo "downloading $url"
curl -fsSL -o /tmp/drawio.deb "$url"
sudo -E apt-get install -y -q /tmp/drawio.deb
command -v drawio && echo "draw.io installed"
