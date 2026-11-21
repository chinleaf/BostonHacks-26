from datetime import UTC, date, datetime

import pytest

from app.core.servicetime import TZ, service_date, service_day_start, week_start


def ny(*args: int) -> datetime:
    return datetime(*args, tzinfo=TZ)


def test_before_three_am_is_previous_service_day():
    assert service_date(ny(2026, 11, 22, 2, 50)) == date(2026, 11, 21)


def test_three_am_starts_new_service_day():
    assert service_date(ny(2026, 11, 22, 3, 0)) == date(2026, 11, 22)


def test_utc_input_converts():
    assert service_date(datetime(2026, 11, 22, 7, 50, tzinfo=UTC)) == date(2026, 11, 21)
    assert service_date(datetime(2026, 11, 22, 8, 0, tzinfo=UTC)) == date(2026, 11, 22)


def test_service_day_start():
    start = service_day_start(datetime(2026, 11, 21, 17, 2, 14, tzinfo=UTC))
    assert start == ny(2026, 11, 21, 3, 0)
    assert start.astimezone(UTC) == datetime(2026, 11, 21, 8, 0, tzinfo=UTC)


def test_week_start_sunday_night_is_previous_monday():
    assert week_start(ny(2026, 11, 22, 23, 0)) == ny(2026, 11, 16, 3, 0)


def test_week_start_monday_boundary():
    assert week_start(ny(2026, 11, 23, 2, 59)) == ny(2026, 11, 16, 3, 0)
    assert week_start(ny(2026, 11, 23, 3, 0)) == ny(2026, 11, 23, 3, 0)


def test_week_start_is_aware():
    assert week_start(ny(2026, 11, 22, 23, 0)).tzinfo is not None


@pytest.mark.parametrize("fn", [service_date, service_day_start, week_start])
def test_naive_raises(fn):
    with pytest.raises(ValueError):
        fn(datetime(2026, 11, 22, 2, 50))
