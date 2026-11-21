"""Apply backend/migrations/*.sql in filename order, recording each in schema_migrations.

Usage: python scripts/migrate.py [--database-url URL]

Defaults to env DATABASE_URL. Each file runs in its own transaction together with its
schema_migrations insert. Applied files are never re-applied or edited. Does not import app.
"""

from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path

import psycopg

MIGRATIONS_DIR = Path(__file__).resolve().parents[1] / "backend" / "migrations"

CREATE_TRACKING = """
create table if not exists schema_migrations (
  filename   text primary key,
  applied_at timestamptz not null default now()
)
"""


def migrate(database_url: str, migrations_dir: Path = MIGRATIONS_DIR) -> list[str]:
    """Apply pending migrations. Returns the filenames applied in this run."""
    files = sorted(p for p in migrations_dir.glob("*.sql") if p.is_file())
    applied_now: list[str] = []
    with psycopg.connect(database_url, autocommit=True) as conn:
        conn.execute(CREATE_TRACKING)
        recorded = {row[0] for row in conn.execute("select filename from schema_migrations")}
        on_disk = {p.name for p in files}
        for missing in sorted(recorded - on_disk):
            print(f"warning: {missing} is recorded as applied but missing on disk", file=sys.stderr)
        for path in files:
            if path.name in recorded:
                print(f"skip {path.name}")
                continue
            sql = path.read_text(encoding="utf-8")
            with conn.transaction():
                conn.execute(sql)
                conn.execute(
                    "insert into schema_migrations (filename) values (%s)", (path.name,)
                )
            print(f"applied {path.name}")
            applied_now.append(path.name)
    return applied_now


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--database-url", default=os.environ.get("DATABASE_URL"))
    args = parser.parse_args(argv)
    if not args.database_url:
        print("migrate: set DATABASE_URL or pass --database-url", file=sys.stderr)
        return 2
    migrate(args.database_url)
    return 0


if __name__ == "__main__":
    sys.exit(main())
