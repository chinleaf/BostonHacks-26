# Production deploy (B6b)

Decisions (humans, 2026-11-21): production runs on **Mohamed's Mac**, reachable from phones
through a **Cloudflare quick tunnel** (HTTPS, works on cellular). Secrets are **generated on
the host** and never shared over chat. `MBTA_API_KEY` is provided by hand. The **dev-handle
login (`/auth/dev`) is enabled** in production: anyone with the URL can sign in as any handle,
which is accepted for the demo. **A stops their standalone logger live** when production
starts writing.

Production is one process: the API with the embedded feed consumer as the only writer of
`car_observations` (`FEED_EMBEDDED=1 FEED_WRITE=1`), against its own TimescaleDB
(compose project `tdex-prod`, volume `tdex_pg_prod`, `127.0.0.1:5433`). It never touches a
dev database on 5432 and never reads the repo-root `.env`.

## Files

| File | Does |
| --- | --- |
| `env.example` | Template for `deploy/.env` (gitignored by the root `.env` rule) |
| `init_env.sh` | Creates `deploy/.env` with a fresh `JWT_SECRET` and DB password; prints neither |
| `docker-compose.prod.yml` | The prod database: own project, volume and localhost-only port |
| `run.sh` | Starts the prod DB, applies migrations, runs uvicorn on `127.0.0.1:$PORT` |
| `tunnel.sh` | Cloudflare quick tunnel to the API; prints the public `https://…trycloudflare.com` URL |
| `verify.sh` | B6 live checks, read where the data lands (DB rows and `/me`) |

## One-time setup (macOS)

```sh
brew install python@3.12 cloudflared      # plus Docker Desktop, running
git clone https://github.com/chinleaf/BostonHacks-26.git tdex-prod && cd tdex-prod
git switch main && git pull
make install                               # backend/.venv with python3.12
chmod +x deploy/*.sh
deploy/init_env.sh                         # writes deploy/.env, prints no secrets
open -e deploy/.env                        # paste MBTA_API_KEY; APPLE_BUNDLE_ID optional
```

Use a separate clone (as above) so production keeps running while you work on `wl/c-ios-catch`
in your usual one. Never commit, print, screenshot or paste `deploy/.env`.

## Start

Two terminals, both in the prod clone:

```sh
caffeinate -i deploy/run.sh                # terminal 1: DB + migrations + API (keeps the Mac awake)
deploy/tunnel.sh                           # terminal 2: prints the public https URL
```

Then:

1. **Logger handoff.** As soon as `run.sh` prints the API line, tell A to stop their standalone
   logger (`make run-logger`). Both running for a moment is harmless (`ON CONFLICT DO NOTHING`);
   neither running loses data.
2. Give C the tunnel URL for the app's base URL. The URL changes whenever `tunnel.sh`
   restarts.

## Live verification (B6, with C5)

1. A phone on a real train catches a car, signed in with a dev handle, and gets accepted.
2. Check it where it landed, in the prod clone:

   ```sh
   deploy/verify.sh <that_handle>
   ```

   It must show: newest `car_observations` row under 60 s old (the embedded writer took over),
   the catch row with `verdict = accepted` and its ledger rows (`catch=…,discovery=…`), and
   `GET /me` coins equal to that user's ledger sum. It exits non-zero on any failure.

Don't use `GET /health` as proof yet: on `main` it is still B1's stub and always reports
`snapshot_age_s: 0`.

## Stop and restart

- Stop: Ctrl-C both terminals. The DB keeps running (`restart: unless-stopped`); data lives in
  the `tdex_pg_prod` volume.
- Restart: the same two commands. `run.sh` re-applies nothing that is already applied.
- After a restart, tell A first if their logger should cover the gap, and give C the new URL.
- Deleting the volume deletes production data: that is a human decision (CLAUDE.md).
