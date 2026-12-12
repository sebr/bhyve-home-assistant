"""Next watering worked out from timer programs for Gen 2 timers (#453)."""

from datetime import datetime
from typing import Any
from zoneinfo import ZoneInfo

import pytest

from custom_components.bhyve.util import next_program_start, next_watering

BNE = ZoneInfo("Australia/Brisbane")
# Saturday 12 Dec 2026, 20:00 in Brisbane
NOW = datetime(2026, 12, 12, 20, 0, tzinfo=BNE)


def program(
    letter: str = "a", start: str = "18:00", device_id: str = "dev", **extra: Any
) -> dict:
    """Return an enabled daily program, with any fields overridden."""
    return {
        "device_id": device_id,
        "program": letter,
        "enabled": True,
        "start_times": [start],
        "frequency": {"type": "days", "days": [0, 1, 2, 3, 4, 5, 6]},
        **extra,
    }


def at(day: int, hour: int, minute: int = 0) -> datetime:
    """Return a Brisbane time in December 2026."""
    return datetime(2026, 12, day, hour, minute, tzinfo=BNE)


def test_later_today_beats_tomorrow() -> None:
    """Later today beats tomorrow."""
    nxt = next_program_start([program(start="21:30")], BNE, NOW)
    assert nxt == (at(12, 21, 30), ["a"])


def test_start_already_passed_today_rolls_to_tomorrow() -> None:
    """Start already passed today rolls to tomorrow."""
    assert next_program_start([program(start="18:00")], BNE, NOW) == (at(13, 18), ["a"])


def test_days_count_from_sunday_zero() -> None:
    """Days count from sunday zero."""
    # Sunday 13 Dec is 0, Monday 14 Dec is 1.
    p = program(frequency={"type": "days", "days": [1]})
    assert next_program_start([p], BNE, NOW) == (at(14, 18), ["a"])


def test_issue_453_example() -> None:
    """Ran Friday 22:00; program on days 4,0,2,5,1 next runs Sunday 22:00."""
    p = program("b", "22:00", frequency={"type": "days", "days": [4, 0, 2, 5, 1]})
    after_friday_run = datetime(2026, 12, 11, 22, 30, tzinfo=BNE)
    assert next_program_start([p], BNE, after_friday_run) == (at(13, 22), ["b"])


@pytest.mark.parametrize(("kind", "day"), [("odd", 13), ("even", 14)])
def test_odd_and_even_days(kind: str, day: int) -> None:
    """Odd and even days."""
    p = program(frequency={"type": kind})
    assert next_program_start([p], BNE, NOW) == (at(day, 18), ["a"])


def test_interval_counts_from_the_utc_date_of_its_start() -> None:
    """Matches Orbit's own next_start_time for a real HT25 in Brisbane."""
    p = program(
        start="18:30",
        frequency={
            "type": "interval",
            "interval": 2,
            "interval_start_time": "2025-09-01T14:00:00.000Z",
        },
    )
    assert next_program_start([p], BNE, NOW) == (at(13, 18, 30), ["a"])


def test_seasonal_programs_that_recur_across_new_year() -> None:
    """A real XD-4 (HT34A): summer programs daily, winter ones out of season."""
    season = {"program_recurs_annually": True}
    summer = {
        **season,
        "program_start_date": "2026-11-01T00:00:00.000Z",
        "program_end_date": "2027-03-31T00:00:00.000Z",
    }
    winter = {
        **season,
        "program_start_date": "2026-04-01T00:00:00.000Z",
        "program_end_date": "2026-10-31T00:00:00.000Z",
    }
    programs = [
        program("a", "18:00", **summer),
        program("b", "18:15", **summer),
        program("c", "17:00", frequency={"type": "even"}, **winter),
    ]
    assert next_program_start(programs, BNE, NOW) == (at(13, 18), ["a"])
    june = datetime(2026, 6, 1, 20, 0, tzinfo=BNE)
    assert next_program_start(programs, BNE, june) == (
        datetime(2026, 6, 2, 17, 0, tzinfo=BNE),
        ["c"],
    )


def test_one_off_season_that_has_ended_never_runs() -> None:
    """One off season that has ended never runs."""
    p = program(
        program_start_date="2026-01-01T00:00:00.000Z",
        program_end_date="2026-02-01T00:00:00.000Z",
    )
    assert next_program_start([p], BNE, NOW) is None


def test_programs_starting_together_are_all_listed() -> None:
    """Programs starting together are all listed."""
    nxt = next_program_start([program("b"), program("a")], BNE, NOW)
    assert nxt == (at(13, 18), ["a", "b"])


def test_unknown_frequency_is_ignored() -> None:
    """Unknown frequency is ignored."""
    p = program(frequency={"type": "smart"})
    assert next_program_start([p], BNE, NOW) is None


def gen2(status: dict) -> dict:
    """Return a Gen 2 timer with the given status."""
    return {
        "id": "dev",
        "timezone": {"timezone_id": "Australia/Brisbane"},
        "status": {"run_mode": "auto", **status},
    }


@pytest.mark.freeze_time("2026-12-12T10:00:00+00:00")
class TestNextWatering:
    """Orbit's value when it is believable, else the programs."""

    def test_uses_orbit_value_when_in_the_future(self) -> None:
        """Uses orbit value when in the future."""
        device = gen2(
            {
                "next_start_time": "2026-12-14T06:00:00+10:00",
                "next_start_programs": ["z"],
            }
        )
        nxt = next_watering(device, [program()])
        assert nxt is not None
        assert nxt[0] == at(14, 6)
        assert nxt[1] == ["z"]

    @pytest.mark.parametrize(
        "status",
        [{"next_start_time": "2026-03-09T19:00:00+10:00"}, {}],
        ids=["stale", "absent"],
    )
    def test_falls_back_to_programs(self, status: dict) -> None:
        """Falls back to programs."""
        nxt = next_watering(gen2(status), [program(start="19:00")])
        assert nxt is not None
        assert nxt[0] == at(13, 19)
        assert nxt[1] == ["a"]

    def test_rain_delay_hides_it(self) -> None:
        """Rain delay hides it."""
        assert next_watering(gen2({"rain_delay": 24}), [program()]) is None

    def test_device_off_does_not_compute(self) -> None:
        """Device off does not compute."""
        assert next_watering(gen2({"run_mode": "off"}), [program()]) is None

    @pytest.mark.parametrize(
        "extra",
        [{"enabled": False}, {"is_smart_program": True}, {"device_id": "other"}],
        ids=["disabled", "smart", "other_device"],
    )
    def test_ignores_programs_that_do_not_apply(self, extra: dict) -> None:
        """Ignores programs that do not apply."""
        assert next_watering(gen2({}), [program(**extra)]) is None
