"""Utility functions for the BHyve integration."""

from collections.abc import Iterable
from datetime import date, datetime, time, timedelta, tzinfo

from homeassistant.config_entries import ConfigEntry
from homeassistant.util import dt

from .const import CONF_DEVICES, DEVICE_BRIDGE, MODE_OFF

# Orbit returns ~2106-02-07 (epoch max) as a sentinel for "nothing scheduled".
# Treat any timestamp from this year on as that sentinel.
_NEXT_WATERING_SENTINEL_YEAR = 2100
# How far ahead to look for a program's next start; covers seasonal programs.
_SCHEDULE_LOOKAHEAD_DAYS = 366


def rain_delay_active(status: dict) -> bool:
    """Return True when the device status has a rain delay in force."""
    return (status.get("rain_delay") or 0) > 0


def next_watering_time(status: dict) -> datetime | None:
    """
    Return the device's next watering time, or None when it is known to be wrong.

    Orbit only refreshes next_start_time on the 5-minute poll, and does not
    always clear it, so hide it when (#430):
    - a rain delay is active, since Orbit won't water through it;
    - it is Orbit's "nothing scheduled" sentinel;
    - it is in the past, e.g. the skipped run just after a rain delay ends.
    """
    if rain_delay_active(status):
        return None

    next_start = orbit_time_to_local_time(status.get("next_start_time"))
    if next_start is None or next_start.year >= _NEXT_WATERING_SENTINEL_YEAR:
        return None
    if next_start <= dt.now():
        return None
    return next_start


def next_watering(
    device: dict, programs: Iterable[dict]
) -> tuple[datetime, list[str]] | None:
    """
    Return the device's next watering time and the programs that start then.

    Uses Orbit's next_start_time when it is believable (see next_watering_time).
    Gen 2 timers (e.g. HT25G2, HT34A/XD) leave next_start_time stale or absent
    and the B-hyve app works it out from the programs, so when Orbit's value is
    missing or in the past, compute it from the device's enabled programs (#453).
    """
    status = device.get("status") or {}
    if rain_delay_active(status):
        return None

    reported = next_watering_time(status)
    if reported is not None:
        return reported, list(status.get("next_start_programs") or [])

    if status.get("run_mode") == MODE_OFF:
        return None
    device_programs = [
        p
        for p in programs
        if p.get("device_id") == device.get("id")
        and p.get("enabled")
        and not p.get("is_smart_program")
    ]
    return next_program_start(device_programs, _device_tz(device), dt.now())


def next_program_start(
    programs: Iterable[dict], tz: tzinfo, now: datetime
) -> tuple[datetime, list[str]] | None:
    """Return the first start after `now` across `programs`, with their letters."""
    programs = list(programs)
    today = now.astimezone(tz).date()
    for offset in range(_SCHEDULE_LOOKAHEAD_DAYS + 1):
        day = today + timedelta(days=offset)
        starts: dict[datetime, list[str]] = {}
        for program in programs:
            if not _program_runs_on(program, day):
                continue
            for start in program.get("start_times") or []:
                at = _at(day, start, tz)
                if at is not None and at > now:
                    starts.setdefault(at, []).append(program.get("program", ""))
        if starts:
            first = min(starts)
            return dt.as_local(first), sorted(starts[first])
    return None


def _device_tz(device: dict) -> tzinfo:
    tz_id = (device.get("timezone") or {}).get("timezone_id")
    return (dt.get_time_zone(tz_id) if tz_id else None) or dt.get_default_time_zone()


def _at(day: date, hhmm: str, tz: tzinfo) -> datetime | None:
    try:
        hour, minute = (int(x) for x in hhmm.split(":")[:2])
        return datetime.combine(day, time(hour, minute), tzinfo=tz)
    except (ValueError, AttributeError):
        return None


def _orbit_date(value: str | None) -> date | None:
    """
    Return the calendar date Orbit means by a program date or interval start.

    Orbit counts these by their UTC date: an interval program whose
    interval_start_time is 2025-09-01T14:00Z (midnight 2 Sep in Brisbane)
    waters on the days Orbit's own next_start_time reports when counted from
    1 Sep, not 2 Sep.
    """
    parsed = dt.parse_datetime(value) if value else None
    if parsed is None:
        return None
    return dt.as_utc(parsed).date()


def _in_season(program: dict, day: date) -> bool:
    start = _orbit_date(program.get("program_start_date"))
    end = _orbit_date(program.get("program_end_date"))
    if start is None and end is None:
        return True
    if program.get("program_recurs_annually") and start and end:
        md, s, e = (day.month, day.day), (start.month, start.day), (end.month, end.day)
        return s <= md <= e if s <= e else (md >= s or md <= e)
    return (start is None or day >= start) and (end is None or day <= end)


def _program_runs_on(program: dict, day: date) -> bool:
    if not _in_season(program, day):
        return False
    freq = program.get("frequency") or {}
    kind = freq.get("type")
    if kind == "days":
        # Orbit numbers days from Sunday = 0.
        return (day.weekday() + 1) % 7 in (freq.get("days") or [])
    if kind in ("odd", "even"):
        return day.day % 2 == (1 if kind == "odd" else 0)
    if kind == "interval":
        return _interval_runs_on(freq, day)
    return False


def _interval_runs_on(freq: dict, day: date) -> bool:
    interval = freq.get("interval") or 0
    first = _orbit_date(freq.get("interval_start_time"))
    if interval < 1 or first is None or day < first:
        return False
    return (day - first).days % interval == 0


def orbit_time_to_local_time(timestamp: str | None) -> datetime | None:
    """Convert the Orbit API timestamp to local time."""
    if timestamp is not None:
        parsed = dt.parse_datetime(timestamp)
        if parsed is not None:
            return dt.as_local(parsed)
    return None


def orbit_timestamp_now() -> str:
    """Return the current UTC time in the format Orbit expects in commands."""
    return dt.utcnow().strftime("%Y-%m-%dT%H:%M:%SZ")


def filter_configured_devices(entry: ConfigEntry, all_devices: list) -> list:
    """
    Filter the device list to those that are enabled in options.

    Bridge devices are always included since they are not user-selectable
    but are needed to register the hub in Home Assistant.
    """
    configured_devices = entry.options.get(CONF_DEVICES, [])
    filtered_devices = [
        d
        for d in all_devices
        if str(d["id"]) in configured_devices or d.get("type") == DEVICE_BRIDGE
    ]

    # Ensure that all devices have a name
    for device in filtered_devices:
        if device.get("name") is None:
            device["name"] = "Unknown Device"

    return filtered_devices
