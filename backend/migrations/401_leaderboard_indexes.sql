-- 401_leaderboard_indexes.sql (D3): per-user, time-bounded scans for /leaderboard and /me
-- ranks. Never edit after it is applied.
create index if not exists coin_ledger_user_ts on coin_ledger (user_id, ts);
create index if not exists catches_user_server_ts_accepted on catches (user_id, server_ts)
  where verdict = 'accepted';
