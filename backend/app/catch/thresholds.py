"""Anti-cheat thresholds for verify(). Named constants only.

B7 tunes these values from logged rejects (a human decision); nothing else changes here.
"""

from datetime import timedelta

FEED_MAX_AGE_S = 60.0                     # snapshot older than this -> FEED_STALE (60.0 passes)
RUNNING_LOOKBACK = timedelta(minutes=10)  # car must be observed this recently -> else NOT_RUNNING
FIX_MAX_AGE = timedelta(minutes=10)       # GPS fix older than this -> STALE_LOCATION (10:00 passes)
FIX_MAX_FUTURE = timedelta(seconds=60)    # added: client clock skew allowance for future fixes
WINDOW_BEFORE_FIX = timedelta(minutes=3)  # proximity window starts this long before fix_ts
RADIUS_M = 400.0                          # base match radius
ACCURACY_MULT = 2.0                       # radius widens to 2x accuracy, capped at 2x RADIUS_M
STATION_HOPS = 1                          # station rule: neighbors within this many stops
RIDE_WINDOW = timedelta(minutes=20)       # one ride, one catch (SAME_TRAIN / DUPLICATE / TOO_FAST)
MAX_SPEED_MPS = 30.0                      # faster than this between fixes -> TOO_FAST
