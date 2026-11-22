-- B8: station context for UNKNOWN_CAR, NOT_RUNNING and TOO_FAR rejects (contract/api.md, E1).
-- Stored, not recomputed, so a retried idempotency key returns a byte-identical body.
-- Nullable, no default, no backfill: older rows simply return without the two fields.
alter table catches
  add column nearest_station_id text,
  add column train_here boolean;
