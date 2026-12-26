"""Extract event observations from supported JMA earthquake bulletins.

A JMA bulletin is not itself an earthquake. This parser uses Head/EventID to
associate multiple publications with the same event and retains the bulletin
ID separately for provenance. Unsupported bulletin types are left archived
but are not coerced into earthquake records.
"""

from __future__ import annotations

from datetime import datetime, timezone
import hashlib
import math
import re
from typing import Any
import xml.etree.ElementTree as ET

PARSER_VERSION = 3
SUPPORTED_CODES = {"VXSE52", "VXSE53", "VXSE61"}
COORDINATE_RE = re.compile(
    r"^([+-]\d{1,2}(?:\.\d+)?)([+-]\d{1,3}(?:\.\d+)?)([+-]\d+(?:\.\d+)?|[+-]/|/)/?$"
)
MESSAGE_CODE_RE = re.compile(r"_([A-Z]{4}\d{2})_\d{6}\.xml$")


def _local_name(tag: str) -> str:
    return tag.rsplit("}", 1)[-1]


def _child(parent: ET.Element | None, name: str) -> ET.Element | None:
    if parent is None:
        return None
    for node in parent:
        if _local_name(node.tag) == name:
            return node
    return None


def _text(parent: ET.Element | None, name: str) -> str:
    node = _child(parent, name)
    return (node.text or "").strip() if node is not None else ""


def _message_type_code(
    info_kind: ET.Element | None,
    *,
    source_url: str,
    source_message_id: str,
) -> str:
    """Read legacy nested codes or extract the code from a JMA XML filename.

    Current JMA bulletins commonly store a descriptive string in Head/InfoKind;
    the operational data-kind code is encoded in the published XML filename.
    """
    nested_code = _text(info_kind, "Code")
    if nested_code:
        return nested_code

    raw_info_kind = (info_kind.text or "").strip() if info_kind is not None else ""
    if re.fullmatch(r"[A-Z]{4}\d{2}", raw_info_kind):
        return raw_info_kind

    for candidate in (source_url, source_message_id):
        filename = candidate.split("?", 1)[0].rsplit("/", 1)[-1]
        match = MESSAGE_CODE_RE.search(filename)
        if match:
            return match.group(1)
    return ""


def _parse_datetime(value: str) -> str | None:
    if not value:
        return None
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None
    if parsed.tzinfo is None:
        return None
    return parsed.astimezone(timezone.utc).isoformat().replace("+00:00", "Z")


def parse_coordinate(value: str) -> dict[str, float | str | None]:
    """Parse an ISO 6709 latitude/longitude/depth tuple used by JMA."""
    match = COORDINATE_RE.fullmatch(value.strip())
    if not match:
        return {
            "latitude": None,
            "longitude": None,
            "depth_km": None,
            "coordinate_raw": value,
        }

    latitude = float(match.group(1))
    longitude = float(match.group(2))
    depth_raw = match.group(3)
    if not -90 <= latitude <= 90 or not -180 <= longitude <= 180:
        return {
            "latitude": None,
            "longitude": None,
            "depth_km": None,
            "coordinate_raw": value,
        }

    depth_km: float | None = None
    if depth_raw not in {"/", "-/", "+/"}:
        depth_m = float(depth_raw)
        if math.isfinite(depth_m):
            # ISO 6709 encodes depth as a negative altitude below the surface.
            depth_km = abs(depth_m) / 1000.0

    return {
        "latitude": latitude,
        "longitude": longitude,
        "depth_km": depth_km,
        "coordinate_raw": value,
    }


def _parse_magnitude(node: ET.Element | None) -> tuple[float | None, str | None, str | None]:
    if node is None:
        return None, None, None

    raw_value = (node.text or "").strip()
    magnitude_type = node.attrib.get("type")
    condition = node.attrib.get("condition")
    if condition or not raw_value or raw_value.lower() == "nan":
        return None, magnitude_type, condition

    try:
        magnitude = float(raw_value)
    except ValueError:
        return None, magnitude_type, condition
    if not math.isfinite(magnitude):
        return None, magnitude_type, condition
    return magnitude, magnitude_type, condition


def parse_jma_bulletin(
    content: bytes,
    *,
    source_message_id: str,
    source_url: str = "",
    bulletin_title: str = "",
    retrieved_at_utc: str = "",
) -> dict[str, Any]:
    """Parse event observations from a JMA bulletin.

    Returns parser metadata plus zero or more observations. A cancellation is
    represented as an observation with status='cancelled' and no hypocenter.
    """
    if b"<!DOCTYPE" in content.upper() or b"<!ENTITY" in content.upper():
        raise ValueError("DTD and entity declarations are not accepted")

    try:
        root = ET.fromstring(content)
    except ET.ParseError as exc:
        raise ValueError(f"JMA bulletin is not valid XML: {exc}") from exc

    if _local_name(root.tag) != "Report":
        raise ValueError("JMA bulletin root is not Report")

    control = _child(root, "Control")
    head = _child(root, "Head")
    body = _child(root, "Body")
    info_kind = _child(head, "InfoKind")
    code = _message_type_code(
        info_kind,
        source_url=source_url,
        source_message_id=source_message_id,
    )

    result: dict[str, Any] = {
        "parser_version": PARSER_VERSION,
        "message_type_code": code,
        "bulletin_title": bulletin_title or _text(head, "Title") or _text(control, "Title"),
        "observations": [],
    }

    if code not in SUPPORTED_CODES:
        result["parse_status"] = "unsupported_message_type"
        return result

    earthquake_id = _text(head, "EventID")
    info_type = _text(head, "InfoType")
    report_time = _parse_datetime(_text(head, "ReportDateTime"))
    target_time = _parse_datetime(_text(head, "TargetDateTime"))

    if not earthquake_id:
        result["parse_status"] = "missing_event_id"
        return result

    common = {
        "source": "JMA",
        "earthquake_id": earthquake_id,
        "source_message_id": source_message_id,
        "source_url": source_url,
        "message_type_code": code,
        "bulletin_title": result["bulletin_title"],
        "info_type": info_type,
        "report_time_utc": report_time,
        "target_time_utc": target_time,
        "retrieved_at_utc": retrieved_at_utc,
    }

    if info_type == "取消":
        observation = {
            **common,
            "observation_id": hashlib.sha256(
                f"{source_message_id}\0cancel".encode("utf-8")
            ).hexdigest(),
            "observation_index": 0,
            "status": "cancelled",
            "origin_time_utc": None,
            "place": None,
            "latitude": None,
            "longitude": None,
            "depth_km": None,
            "coordinate_raw": None,
            "magnitude": None,
            "magnitude_type": None,
            "magnitude_condition": None,
        }
        result["observations"] = [observation]
        result["parse_status"] = "cancelled"
        return result

    if body is None:
        result["parse_status"] = "missing_body"
        return result

    earthquakes = [
        node for node in body
        if _local_name(node.tag) == "Earthquake"
    ]
    observations: list[dict[str, Any]] = []

    for index, earthquake in enumerate(earthquakes):
        origin_time = _parse_datetime(_text(earthquake, "OriginTime"))
        hypocenter = _child(earthquake, "Hypocenter")
        area = _child(hypocenter, "Area")
        place = _text(area, "Name") or None
        coordinate_node = _child(area, "Coordinate")
        coordinate_text = (
            (coordinate_node.text or "").strip()
            if coordinate_node is not None else ""
        )
        coordinates = parse_coordinate(coordinate_text)
        magnitude_node = _child(earthquake, "Magnitude")
        magnitude, magnitude_type, magnitude_condition = _parse_magnitude(magnitude_node)

        observation_id = hashlib.sha256(
            f"{source_message_id}\0{earthquake_id}\0{index}".encode("utf-8")
        ).hexdigest()
        observations.append({
            **common,
            "observation_id": observation_id,
            "observation_index": index,
            "status": "published",
            "origin_time_utc": origin_time,
            "place": place,
            **coordinates,
            "magnitude": magnitude,
            "magnitude_type": magnitude_type,
            "magnitude_condition": magnitude_condition,
        })

    result["observations"] = observations
    result["parse_status"] = "parsed" if observations else "no_event_data"
    return result
