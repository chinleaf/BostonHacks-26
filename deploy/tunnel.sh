#!/usr/bin/env bash
# Public HTTPS URL for the production API: a Cloudflare quick tunnel to 127.0.0.1:$PORT.
# No account needed. cloudflared prints the https://<random>.trycloudflare.com URL; the URL
# changes every time this restarts, so tell C the new one.
set -euo pipefail
if ! command -v cloudflared >/dev/null; then
  echo "cloudflared is not installed: brew install cloudflared" >&2
  exit 1
fi
exec cloudflared tunnel --no-autoupdate --url "http://127.0.0.1:${PORT:-8000}"
