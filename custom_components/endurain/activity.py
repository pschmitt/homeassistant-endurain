"""Helpers for Endurain activity entities."""

from __future__ import annotations

from collections.abc import Mapping
from datetime import date, timedelta
from typing import Any

# Endurain v0.21+ sends activity types as string keys (see GET /activities/types).
ACTIVITY_TYPE_NAMES: dict[str, str] = {
    "run": "Run",
    "ride": "Ride",
    "swim": "Swim",
    "walk": "Walk",
    "hike": "Hike",
    "workout": "Workout",
    "snow_shoeing": "Snowshoeing",
    "stand_up_paddling": "Stand Up Paddling",
    "surf": "Surfing",
    "other": "Other",
}


def activity_name(activity: Mapping[str, Any]) -> str | None:
    """Return the human-readable activity name."""
    value = activity.get("name")
    return str(value) if value else None


def activity_type_name(activity: Mapping[str, Any]) -> str | None:
    """Return the normalized activity type name."""
    activity_type = activity.get("activity_type")
    if isinstance(activity_type, str) and activity_type:
        return ACTIVITY_TYPE_NAMES.get(activity_type, activity_type.replace("_", " ").title())
    return None


def activity_primary_timestamp(activity: Mapping[str, Any]) -> str | None:
    """Return the most useful activity timestamp."""
    for key in (
        "start_time_tz_applied",
        "start_time",
        "created_at_tz_applied",
        "created_at",
    ):
        value = activity.get(key)
        if isinstance(value, str) and value:
            return value
    return None


def activity_distance_km(activity: Mapping[str, Any]) -> float | None:
    """Return the activity distance in kilometers."""
    value = activity.get("distance")
    if isinstance(value, int | float):
        return round(float(value) / 1000, 2)
    return None


def activity_url(base_url: str, activity: Mapping[str, Any]) -> str | None:
    """Return the frontend URL for an activity."""
    activity_id = activity.get("id")
    if not isinstance(activity_id, str) or not activity_id:
        return None
    return f"{base_url.rstrip('/')}/activity/{activity_id}"


def activity_duration_seconds(activity: Mapping[str, Any]) -> float | None:
    """Return the best-known duration in seconds."""
    for key in ("total_timer_time", "total_elapsed_time"):
        value = activity.get(key)
        if isinstance(value, int | float):
            return float(value)
    return None


def activity_extra_attributes(activity: Mapping[str, Any]) -> dict[str, Any]:
    """Return activity attributes enriched with friendly derived fields."""
    attrs = dict(activity)
    attrs["activity_type_name"] = activity_type_name(activity)
    attrs["distance_km"] = activity_distance_km(activity)
    duration = activity_duration_seconds(activity)
    attrs["duration_seconds"] = round(duration, 2) if duration is not None else None
    attrs["duration_hours"] = round(duration / 3600, 2) if duration is not None else None
    attrs["primary_timestamp"] = activity_primary_timestamp(activity)
    if isinstance(activity.get("average_speed"), int | float):
        attrs["average_speed_kmh"] = round(float(activity["average_speed"]) * 3.6, 2)
    if isinstance(activity.get("max_speed"), int | float):
        attrs["max_speed_kmh"] = round(float(activity["max_speed"]) * 3.6, 2)
    if isinstance(activity.get("pace"), int | float) and float(activity["pace"]) > 0:
        # pace is stored as s/m (seconds per metre); convert to min/km
        pace_min_per_km = float(activity["pace"]) * 1000 / 60
        attrs["pace_min_per_km"] = round(pace_min_per_km, 2)
        mins = int(pace_min_per_km)
        secs = int(round((pace_min_per_km - mins) * 60))
        attrs["pace_formatted"] = f"{mins}:{secs:02d} /km"
    location = " ".join(
        str(value)
        for value in (activity.get("city"), activity.get("town"), activity.get("country"))
        if value
    )
    attrs["location"] = location or None
    return attrs


def extract_route_points(streams: list[dict[str, Any]] | None) -> list[tuple[float, float]]:
    """Extract latitude/longitude points from activity streams."""
    if not streams:
        return []

    route_points: list[tuple[float, float]] = []
    for stream in streams:
        if not isinstance(stream, Mapping):
            continue
        waypoints = stream.get("stream_waypoints")
        if not isinstance(waypoints, list):
            continue
        current_points: list[tuple[float, float]] = []
        for waypoint in waypoints:
            point = _extract_point(waypoint)
            if point is not None:
                current_points.append(point)
        if len(current_points) > len(route_points):
            route_points = current_points

    return route_points


def extract_lap_route_points(laps: list[dict[str, Any]] | None) -> list[tuple[float, float]]:
    """Extract route points from lap boundaries."""
    if not laps:
        return []

    points: list[tuple[float, float]] = []
    for lap in laps:
        if not isinstance(lap, Mapping):
            continue
        start = _extract_point(lap)
        end = _extract_lap_end_point(lap)
        if start is not None and (not points or points[-1] != start):
            points.append(start)
        if end is not None and (not points or points[-1] != end):
            points.append(end)
    return points


def _extract_point(waypoint: Any) -> tuple[float, float] | None:
    """Extract a route point from a waypoint payload."""
    if not isinstance(waypoint, Mapping):
        return None

    candidates = (
        ("latitude", "longitude"),
        ("lat", "lng"),
        ("lat", "lon"),
        ("start_position_lat", "start_position_long"),
        ("position_lat", "position_long"),
    )
    for lat_key, lon_key in candidates:
        lat = waypoint.get(lat_key)
        lon = waypoint.get(lon_key)
        if isinstance(lat, int | float) and isinstance(lon, int | float):
            return float(lat), float(lon)

    for nested_key in ("point", "position", "location"):
        nested = waypoint.get(nested_key)
        if nested is waypoint:
            continue
        point = _extract_point(nested)
        if point is not None:
            return point

    return None


def _extract_lap_end_point(waypoint: Any) -> tuple[float, float] | None:
    """Extract a lap end point."""
    if not isinstance(waypoint, Mapping):
        return None
    lat = waypoint.get("end_position_lat")
    lon = waypoint.get("end_position_long")
    if isinstance(lat, int | float) and isinstance(lon, int | float):
        return float(lat), float(lon)
    return None


# Many runs (e.g. imported from Mi Fitness) are typed "workout"; the distance
# threshold keeps short gym workouts out.
RUN_TYPES = frozenset({"run", "trail_run", "virtual_run", "workout"})
STREAK_MIN_KM = 12.0
STREAK_RUNS_PER_WEEK = 3


def run_streak(
    activities: list[Mapping[str, Any]],
    today: date,
    min_km: float = STREAK_MIN_KM,
    per_week: int = STREAK_RUNS_PER_WEEK,
) -> dict[str, Any]:
    """Compute the weekly run streak (Mon-Sun weeks).

    A week is kept when the running balance of qualifying runs since the streak
    start is at least ``per_week`` per elapsed week, so extra runs done in
    advance cover a lighter week later and a missed run may be made up later.
    The current, unfinished week never breaks the streak; it only counts once
    the balance already covers it.
    """
    counts: dict[date, int] = {}
    ignored: list[dict[str, Any]] = []
    for activity in activities:
        distance = activity_distance_km(activity) or 0.0
        if activity.get("activity_type") not in RUN_TYPES:
            if distance >= min_km:
                ignored.append(
                    {
                        "date": (activity_primary_timestamp(activity) or "")[:10],
                        "type": activity.get("activity_type"),
                        "km": distance,
                    }
                )
            continue
        timestamp = activity_primary_timestamp(activity)
        if distance < min_km or not timestamp:
            continue
        try:
            day = date.fromisoformat(timestamp[:10])
        except ValueError:
            continue
        monday = day - timedelta(days=day.weekday())
        counts[monday] = counts.get(monday, 0) + 1

    current_week = today - timedelta(days=today.weekday())
    this_week_runs = counts.get(current_week, 0)
    result: dict[str, Any] = {
        "weeks": 0,
        "since": None,
        "runs": 0,
        "required": 0,
        "spare": 0,
        "this_week_runs": this_week_runs,
        "this_week_needed": per_week,
        "at_risk": False,
        "history": [],
        "ignored": sorted(ignored, key=lambda i: i["date"], reverse=True)[:15],
    }
    if not counts:
        return result

    first_week = min(counts)
    weeks: list[date] = []
    cursor = first_week
    while cursor <= current_week:
        weeks.append(cursor)
        cursor += timedelta(days=7)
    deltas = [counts.get(week, 0) - per_week for week in weeks]

    def valid_from(start: int, end: int) -> bool:
        balance = 0
        for delta in deltas[start : end + 1]:
            balance += delta
            if balance < 0:
                return False
        return True

    # The current week only counts once the balance already covers it.
    end = len(weeks) - 1
    if not _any_valid(deltas, end):
        end -= 1
    if end < 0:
        return result

    start = next((i for i in range(end + 1) if valid_from(i, end)), None)
    if start is None:
        return result

    balance = sum(deltas[start : end + 1])
    result["weeks"] = end - start + 1
    result["since"] = weeks[start].isoformat()
    result["runs"] = sum(counts.get(w, 0) for w in weeks[start : end + 1])
    result["required"] = per_week * result["weeks"]
    result["spare"] = balance
    if end < len(weeks) - 1:
        # Current week still open: how many more runs are needed to keep it.
        carried = balance
        result["this_week_needed"] = max(0, per_week - carried - this_week_runs)
        result["at_risk"] = result["this_week_needed"] > 0
    else:
        result["this_week_needed"] = 0
    result["history"] = [
        {"week": week.isoformat(), "runs": counts.get(week, 0)} for week in weeks[-12:]
    ]
    return result


def _any_valid(deltas: list[int], end: int) -> bool:
    """Return whether some streak start is valid through week index ``end``."""
    return any(
        all(sum(deltas[start : k + 1]) >= 0 for k in range(start, end + 1))
        for start in range(end + 1)
    )
