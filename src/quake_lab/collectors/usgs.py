"""Download and normalize earthquake events from the USGS FDSN service."""

from __future__ import annotations

import json
import math
from datetime import datetime, timedelta, timezone
from typing import Any
from urllib.error import HTTPError, URLError
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit
from urllib.request import Request, urlopen

BASE_URL = "https://earthquake.usgs.gov/fdsnws/event/1/query"
USER_AGENT = "QUAKE-LAB/0.3 (research prototype; https://github.com/yh192168/QUAKE-LAB)"
MAX_PAGE_SIZE = 20000
MAX_RESPONSE_BYTES = 64 * 1024 * 1024
JAPAN_BOUNDS = {
    "minlatitude": 20,
    "maxlatitude": 50,
    "minlongitude": 120,
    "maxlongitude": 155,
}


def build_query_url_range(
    *,
    start: datetime,
    end: datetime,
    region: str = "japan",
    min_magnitude: float | None = None,
) -> str:
    """Build a USGS query URL for an explicit, bounded historical interval."""
    if start.tzinfo is None or end.tzinfo is None:
        raise ValueError("start and end must be timezone-aware")
    if region not in {"japan", "global"}:
        raise ValueError("region must be 'japan' or 'global'")
    if min_magnitude is not None and (
        isinstance(min_magnitude, bool) or not math.isfinite(min_magnitude)
    ):
        raise ValueError("min_magnitude must be finite")
    start_time = start.astimezone(timezone.utc)
    end_time = end.astimezone(timezone.utc)
    if end_time <= start_time:
        raise ValueError("end must be after start")

    params: dict[str, str | int | float] = {
        "format": "geojson",
        "starttime": start_time.isoformat().replace("+00:00", "Z"),
        "endtime": end_time.isoformat().replace("+00:00", "Z"),
        "eventtype": "earthquake",
        "orderby": "time-asc",
        "limit": MAX_PAGE_SIZE,
        "offset": 1,
    }
    if region == "japan":
        params.update(JAPAN_BOUNDS)
    if min_magnitude is not None:
        params["minmagnitude"] = min_magnitude
    return f"{BASE_URL}?{urlencode(params)}"


def build_query_url(
    *,
    days: int = 30,
    region: str = "japan",
    min_magnitude: float | None = None,
    end: datetime | None = None,
) -> str:
    """Build a rolling USGS query URL. The Japan rectangle is a broad filter only."""
    if isinstance(days, bool) or days < 1:
        raise ValueError("days must be at least 1")
    end_time = end or datetime.now(timezone.utc)
    if end_time.tzinfo is None:
        raise ValueError("end must be timezone-aware")
    end_time = end_time.astimezone(timezone.utc)
    return build_query_url_range(
        start=end_time - timedelta(days=days),
        end=end_time,
        region=region,
        min_magnitude=min_magnitude,
    )

def fetch_geojson(url: str, *, timeout: int = 30) -> dict[str, Any]:
    """Fetch and validate one GeoJSON FeatureCollection."""
    request = Request(url, headers={"User-Agent": USER_AGENT, "Accept": "application/json"})
    try:
        with urlopen(request, timeout=timeout) as response:
            payload_bytes = response.read(MAX_RESPONSE_BYTES + 1)
        if len(payload_bytes) > MAX_RESPONSE_BYTES:
            raise RuntimeError(f"USGS response exceeds the {MAX_RESPONSE_BYTES}-byte safety limit")
        payload = json.loads(payload_bytes.decode("utf-8"))
    except (HTTPError, URLError, TimeoutError, OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise RuntimeError(f"USGS request failed: {exc}") from exc

    if not isinstance(payload, dict) or payload.get("type") != "FeatureCollection":
        raise RuntimeError("USGS response was not a GeoJSON FeatureCollection")
    if not isinstance(payload.get("features"), list):
        raise RuntimeError("USGS response has no valid features array")
    return payload


def fetch_geojson_pages(
    url: str,
    *,
    timeout: int = 30,
    page_size: int = MAX_PAGE_SIZE,
    max_pages: int = 10000,
) -> dict[str, Any]:
    """Fetch all matching events using USGS's 1-based offset pagination."""
    if not 1 <= page_size <= MAX_PAGE_SIZE:
        raise ValueError(f"page_size must be between 1 and {MAX_PAGE_SIZE}")
    if max_pages < 1:
        raise ValueError("max_pages must be at least 1")

    parts = urlsplit(url)
    params = dict(parse_qsl(parts.query, keep_blank_values=True))
    try:
        offset = int(params.get("offset", "1"))
    except ValueError as exc:
        raise ValueError("query URL offset must be an integer") from exc
    if offset < 1:
        raise ValueError("query URL offset must be at least 1")

    params["limit"] = str(page_size)
    first_payload: dict[str, Any] | None = None
    features_by_id: dict[str, dict[str, Any]] = {}
    anonymous_features: list[dict[str, Any]] = []
    pages_fetched = 0
    reported_total: int | None = None

    while pages_fetched < max_pages:
        params["offset"] = str(offset)
        page_url = urlunsplit((parts.scheme, parts.netloc, parts.path, urlencode(params), parts.fragment))
        payload = fetch_geojson(page_url, timeout=timeout)
        if first_payload is None:
            first_payload = payload

        page_features = payload["features"]
        pages_fetched += 1

        metadata = payload.get("metadata") or {}
        raw_count = metadata.get("count")
        if raw_count is not None:
            try:
                reported_total = int(raw_count)
            except (TypeError, ValueError):
                reported_total = None

        for feature in page_features:
            feature_id = feature.get("id") if isinstance(feature, dict) else None
            if feature_id:
                features_by_id[str(feature_id)] = feature
            else:
                anonymous_features.append(feature)

        # The catalog-reported count is informative, but do not use it as a
        # termination condition: it can be stale while the catalog is updated.
        # A short or empty final page is the only reliable stop signal here.
        if not page_features or len(page_features) < page_size:
            break
        offset += len(page_features)
    else:
        raise RuntimeError(f"USGS pagination stopped at the safety limit of {max_pages} pages")

    if first_payload is None:
        raise RuntimeError("USGS pagination returned no response")

    combined = {
        **first_payload,
        "features": sorted(
            [*features_by_id.values(), *anonymous_features],
            key=lambda item: (
                (item.get("properties") or {}).get("time") or 0,
                str(item.get("id") or ""),
            ),
        ),
    }
    metadata = dict(combined.get("metadata") or {})
    metadata["quake_lab_pagination"] = {
        "pages_fetched": pages_fetched,
        "page_size": page_size,
        "reported_total": reported_total,
        "unique_event_ids": len(features_by_id),
        "events_without_id": len(anonymous_features),
        "completed_with_short_page": True,
    }
    combined["metadata"] = metadata
    return combined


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

    longitude, latitude, depth_km = coordinates[:3]
    for name, value in (
        ("longitude", longitude),
        ("latitude", latitude),
        ("depth_km", depth_km),
    ):
        if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
            raise ValueError(f"event {event_id} has invalid {name}")
    if not -180 <= longitude <= 180:
        raise ValueError(f"event {event_id} has out-of-range longitude")
    if not -90 <= latitude <= 90:
        raise ValueError(f"event {event_id} has out-of-range latitude")

    event_time_ms = properties.get("time")
    if (
        isinstance(event_time_ms, bool)
        or not isinstance(event_time_ms, (int, float))
        or not math.isfinite(event_time_ms)
    ):
        raise ValueError(f"event {event_id} has invalid origin time")

    try:
        time_utc = datetime.fromtimestamp(
            event_time_ms / 1000, tz=timezone.utc
        ).isoformat().replace("+00:00", "Z")
    except (OverflowError, OSError, ValueError) as exc:
        raise ValueError(f"event {event_id} has an out-of-range origin time") from exc

    updated_ms = properties.get("updated")
    updated_utc = ""
    if (
        not isinstance(updated_ms, bool)
        and isinstance(updated_ms, (int, float))
        and math.isfinite(updated_ms)
    ):
        try:
            updated_utc = datetime.fromtimestamp(
                updated_ms / 1000, tz=timezone.utc
            ).isoformat().replace("+00:00", "Z")
        except (OverflowError, OSError, ValueError):
            updated_utc = ""

    magnitude = properties.get("mag")
    if magnitude is not None:
        if isinstance(magnitude, bool) or not isinstance(magnitude, (int, float)):
            raise ValueError(f"event {event_id} has invalid magnitude")
        if not math.isfinite(magnitude):
            raise ValueError(f"event {event_id} has invalid magnitude")

    return {
        "event_id": str(event_id),
        "source": "USGS",
        "time_utc": time_utc,
        "latitude": latitude,
        "longitude": longitude,
        "depth_km": depth_km,
        "magnitude": magnitude,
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
