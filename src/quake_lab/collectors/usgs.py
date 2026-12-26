"""Download and normalize earthquake events from the USGS FDSN service."""

from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone
from typing import Any
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import Request, urlopen

BASE_URL = "https://earthquake.usgs.gov/fdsnws/event/1/query"
USER_AGENT = "QUAKE-LAB/0.1 (research prototype; https://github.com/yh192168/QUAKE-LAB)"
JAPAN_BOUNDS = {
    "minlatitude": 20,
    "maxlatitude": 50,
    "minlongitude": 120,
    "maxlongitude": 155,
}


def build_query_url(
    *,
    days: int = 30,
    region: str = "japan",
    min_magnitude: float | None = None,
    end: datetime | None = None,
) -> str:
    """Build a USGS query URL. The Japan rectangle is a broad filter only."""
    if days < 1:
        raise ValueError("days must be at least 1")
    if region not in {"japan", "global"}:
        raise ValueError("region must be 'japan' or 'global'")

    end_time = end or datetime.now(timezone.utc)
    if end_time.tzinfo is None:
        raise ValueError("end must be timezone-aware")
    end_time = end_time.astimezone(timezone.utc)
    start_time = end_time - timedelta(days=days)

    params: dict[str, str | int | float] = {
        "format": "geojson",
        "starttime": start_time.isoformat().replace("+00:00", "Z"),
        "endtime": end_time.isoformat().replace("+00:00", "Z"),
        "orderby": "time-asc",
        "limit": 20000,
    }
    if region == "japan":
        params.update(JAPAN_BOUNDS)
    if min_magnitude is not None:
        params["minmagnitude"] = min_magnitude
    return f"{BASE_URL}?{urlencode(params)}"


def fetch_geojson(url: str, *, timeout: int = 30) -> dict[str, Any]:
    """Fetch and validate one GeoJSON FeatureCollection."""
    request = Request(url, headers={"User-Agent": USER_AGENT, "Accept": "application/json"})
    try:
        with urlopen(request, timeout=timeout) as response:
            payload = json.loads(response.read().decode("utf-8"))
    except (HTTPError, URLError, TimeoutError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise RuntimeError(f"USGS request failed: {exc}") from exc

    if not isinstance(payload, dict) or payload.get("type") != "FeatureCollection":
        raise RuntimeError("USGS response was not a GeoJSON FeatureCollection")
    if not isinstance(payload.get("features"), list):
        raise RuntimeError("USGS response has no valid features array")
    return payload


def normalize_feature(feature: dict[str, Any]) -> dict[str, Any]:
    """Convert one USGS GeoJSON feature to the stable project event schema."""
    event_id = feature.get("id")
    properties = feature.get("properties") or {}
    geometry = feature.get("geometry") or {}
    coordinates = geometry.get("coordinates")

    if not event_id:
        raise ValueError("feature is missing its event id")
    if not isinstance(coordinates, list) or len(coordinates) < 3:
        raise ValueError(f"event {event_id} has invalid coordinates")

    event_time_ms = properties.get("time")
    if not isinstance(event_time_ms, (int, float)):
        raise ValueError(f"event {event_id} has invalid origin time")

    time_utc = datetime.fromtimestamp(
        event_time_ms / 1000, tz=timezone.utc
    ).isoformat().replace("+00:00", "Z")

    updated_ms = properties.get("updated")
    updated_utc = ""
    if isinstance(updated_ms, (int, float)):
        updated_utc = datetime.fromtimestamp(
            updated_ms / 1000, tz=timezone.utc
        ).isoformat().replace("+00:00", "Z")

    return {
        "event_id": str(event_id),
        "source": "USGS",
        "time_utc": time_utc,
        "latitude": coordinates[1],
        "longitude": coordinates[0],
        "depth_km": coordinates[2],
        "magnitude": properties.get("mag"),
        "magnitude_type": properties.get("magType") or "",
        "place": properties.get("place") or "",
        "event_type": properties.get("type") or "",
        "status": properties.get("status") or "",
        "updated_utc": updated_utc,
        "event_url": properties.get("url") or "",
    }


def normalize_features(payload: dict[str, Any]) -> list[dict[str, Any]]:
    """Normalize all features; malformed records fail visibly."""
    features = payload.get("features")
    if not isinstance(features, list):
        raise ValueError("payload must contain a features list")
    return [normalize_feature(feature) for feature in features]
