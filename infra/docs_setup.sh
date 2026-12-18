#!/usr/bin/env bash
# Idempotent: tools the VM needs to build the report and the slide deck
# (LibreOffice for PDF rendering, poppler for page previews, metric-compatible fonts, Node + pptxgenjs).
set -euo pipefail
APP=/opt/semcache
need=()
command -v soffice >/dev/null || need+=(libreoffice-writer-nogui libreoffice-impress-nogui)
command -v pdftoppm >/dev/null || need+=(poppler-utils)
command -v node >/dev/null || need+=(nodejs npm)
dpkg -s fonts-crosextra-carlito >/dev/null 2>&1 || need+=(fonts-crosextra-carlito fonts-crosextra-caladea)
if [ ${#need[@]} -gt 0 ]; then
  sudo DEBIAN_FRONTEND=noninteractive apt-get update -y -q
  sudo DEBIAN_FRONTEND=noninteractive apt-get install -y -q --no-install-recommends "${need[@]}"
fi
mkdir -p "$APP/tools/node"
if [ ! -d "$APP/tools/node/node_modules/pptxgenjs" ]; then
  (cd "$APP/tools/node" && npm init -y >/dev/null && npm install --silent pptxgenjs@3)
fi
echo "docs tools ready: $(soffice --version 2>/dev/null | head -n1); node $(node --version)"
