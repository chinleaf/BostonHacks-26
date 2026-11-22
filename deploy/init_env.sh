#!/usr/bin/env bash
# Create deploy/.env from deploy/env.example with a fresh JWT_SECRET and PROD_DB_PASSWORD.
# Prints no secret values, and refuses to overwrite an existing deploy/.env.
set -euo pipefail
cd "$(dirname "$0")"

if [ -e .env ]; then
  echo "deploy/.env already exists; not overwriting it" >&2
  exit 1
fi

umask 077
python3 - <<'PY'
import secrets
from pathlib import Path

out = []
for line in Path("env.example").read_text(encoding="utf-8").splitlines():
    if line in ("JWT_SECRET=", "PROD_DB_PASSWORD="):
        line += secrets.token_urlsafe(48)
    out.append(line)
Path(".env").write_text("\n".join(out) + "\n", encoding="utf-8", newline="\n")
PY
chmod 600 .env

echo "wrote deploy/.env (mode 600) with a fresh JWT_SECRET and PROD_DB_PASSWORD"
echo "next: open deploy/.env in an editor and paste MBTA_API_KEY (APPLE_BUNDLE_ID is optional)"
