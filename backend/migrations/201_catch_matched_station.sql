-- B9: accepted catches store the player's nearest station in station_id (when the fix is
-- within the radius and that station serves the car's line); the train's matched station is
-- kept here for analysis. Nullable, no backfill: existing rows keep their station_id as is.
alter table catches add column matched_station_id text;
