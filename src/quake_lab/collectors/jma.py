"""Archive unique JMA Atom bulletins and extract supported earthquake observations."""

from __future__ import annotations

import hashlib
import json
import os
import tempfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from urllib.error import HTTPError, URLError
from urllib.parse import urljoin, urlparse
from urllib.request import Request, urlopen
import xml.etree.ElementTree as ET

from quake_lab.collectors.jma_events import PARSER_VERSION, parse_jma_bulletin

FEEDS = {
    "high-frequency": "https://www.data.jma.go.jp/developer/xml/feed/eqvol.xml",
    "long-term": "https://www.data.jma.go.jp/developer/xml/feed/eqvol_l.xml",
}
USER_AGENT = "QUAKE-LAB/0.4 (research archive; https://github.com/yh192168/QUAKE-LAB)"
MAX_FEED_BYTES = 10 * 1024 * 1024
MAX_MESSAGE_BYTES = 20 * 1024 * 1024


def _local_name(tag: str) -> str:
    """Return an XML local name without its namespace."""
    return tag.rsplit("}", 1)[-1]


def _child_text(element: ET.Element, name: str) -> str:
    for child in element:
        if _local_name(child.tag) == name:
            return (child.text or "").strip()
    return ""


def _validate_jma_url(url: str) -> str:
    parsed = urlparse(url)
    host = (parsed.hostname or "").lower()
    allowed = host == "xml.kishou.go.jp" or host.endswith(".jma.go.jp")
    if parsed.scheme != "https" or not allowed:
        raise ValueError(f"refusing non-JMA or non-HTTPS bulletin URL: {url}")
    return url


def parse_atom_feed(content: bytes, *, feed_url: str) -> list[dict[str, str]]:
    """Parse Atom entries while preserving the feed's opaque message IDs."""
    if b"<!DOCTYPE" in content.upper() or b"<!ENTITY" in content.upper():
        raise ValueError("DTD and entity declarations are not accepted")
    try:
        root = ET.fromstring(content)
    except ET.ParseError as exc:
        raise ValueError(f"JMA Atom feed is not valid XML: {exc}") from exc

    if _local_name(root.tag) != "feed":
        raise ValueError("JMA response root is not an Atom feed")

    entries: list[dict[str, str]] = []
    for element in root:
        if _local_name(element.tag) != "entry":
            continue

        message_id = _child_text(element, "id")
        title = _child_text(element, "title")
        updated = _child_text(element, "updated")
        href = ""
        for child in element:
            if _local_name(child.tag) != "link":
                continue
            rel = child.attrib.get("rel", "alternate")
            if rel in {"alternate", ""} and child.attrib.get("href"):
                href = child.attrib["href"]
                break

        if not message_id:
            raise ValueError("JMA Atom entry is missing its id")
        if not href:
            raise ValueError(f"JMA Atom entry {message_id!r} has no alternate link")

        bulletin_url = _validate_jma_url(urljoin(feed_url, href))
        entries.append({
            "message_id": message_id,
            "title": title,
            "updated": updated,
            "url": bulletin_url,
        })

    return entries


def fetch_bytes(url: str, *, timeout: int = 30, max_bytes: int = MAX_MESSAGE_BYTES) -> bytes:
    """Download a bounded response from an explicitly selected JMA endpoint."""
    _validate_jma_url(url)
    request = Request(
        url,
        headers={
            "User-Agent": USER_AGENT,
            "Accept": "application/atom+xml, application/xml, text/xml",
        },
    )
    try:
        with urlopen(request, timeout=timeout) as response:
            length = response.headers.get("Content-Length")
            if length and int(length) > max_bytes:
                raise RuntimeError(f"JMA response exceeds the {max_bytes}-byte safety limit")
            payload = response.read(max_bytes + 1)
    except (HTTPError, URLError, TimeoutError, OSError, ValueError) as exc:
        raise RuntimeError(f"JMA request failed for {url}: {exc}") from exc

    if len(payload) > max_bytes:
        raise RuntimeError(f"JMA response exceeds the {max_bytes}-byte safety limit")
    return payload


def _message_filename(message_id: str) -> str:
    return hashlib.sha256(message_id.encode("utf-8")).hexdigest() + ".xml"


def _atomic_write(path: Path, content: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, temporary_name = tempfile.mkstemp(prefix=f".{path.name}.", dir=path.parent)
    try:
        with os.fdopen(fd, "wb") as handle:
            handle.write(content)
        os.replace(temporary_name, path)
    except Exception:
        try:
            os.unlink(temporary_name)
        except FileNotFoundError:
            pass
        raise


def _load_index(path: Path) -> dict[str, Any]:
    if not path.exists():
        return {"schema_version": 1, "source": "JMA", "messages": [], "runs": []}
    with path.open("r", encoding="utf-8") as handle:
        index = json.load(handle)
    if not isinstance(index, dict) or not isinstance(index.get("messages"), list):
        raise ValueError(f"JMA index at {path} has an unsupported structure")
    index.setdefault("runs", [])
    return index


def _load_observations(path: Path) -> dict[str, Any]:
    if not path.exists():
        return {"schema_version": 1, "source": "JMA", "observations": []}
    with path.open("r", encoding="utf-8") as handle:
        data = json.load(handle)
    if not isinstance(data, dict) or not isinstance(data.get("observations"), list):
        raise ValueError(f"JMA event observation archive at {path} has an unsupported structure")
    return data


def _resolve_message_path(record: dict[str, Any], messages_dir: Path) -> Path:
    stored = Path(str(record.get("local_path") or ""))
    if stored.is_file():
        return stored
    fallback = messages_dir / _message_filename(str(record.get("message_id") or ""))
    if fallback.is_file():
        return fallback
    raise FileNotFoundError(f"archived XML file is missing for message {record.get('message_id')!r}")


def collect_feed(
    *,
    feed: str = "long-term",
    data_dir: Path = Path("data/raw/jma"),
    timeout: int = 30,
    max_items: int | None = None,
) -> dict[str, Any]:
    """Archive new bulletins and parse unprocessed messages into event observations.

    Original bulletin XML is retained verbatim. Message IDs deduplicate bulletin
    downloads; Head/EventID separately associates successive bulletins with a
    physical earthquake. Unsupported bulletins are archived but not coerced into
    earthquake records. Old archive entries are reparsed when the parser version
    changes, without downloading their source XML again.
    """
    if feed not in FEEDS:
        raise ValueError("feed must be 'long-term' or 'high-frequency'")
    if timeout < 1:
        raise ValueError("timeout must be at least 1")
    if max_items is not None and max_items < 1:
        raise ValueError("max_items must be at least 1 when specified")

    started = datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")
    feed_url = FEEDS[feed]
    feed_content = fetch_bytes(feed_url, timeout=timeout, max_bytes=MAX_FEED_BYTES)
    entries = parse_atom_feed(feed_content, feed_url=feed_url)

    # De-duplicate repeated IDs inside the feed itself while preserving order.
    unique: dict[str, dict[str, str]] = {}
    for entry in entries:
        unique.setdefault(entry["message_id"], entry)
    selected = list(unique.values())
    if max_items is not None:
        selected = selected[:max_items]

    index_path = data_dir / "index.json"
    observations_path = data_dir / "event_observations.json"
    messages_dir = data_dir / "messages"
    index = _load_index(index_path)
    observations_archive = _load_observations(observations_path)
    known = {item.get("message_id"): item for item in index["messages"]}
    observations_by_id = {
        item.get("observation_id"): item
        for item in observations_archive["observations"]
        if item.get("observation_id")
    }

    downloaded = 0
    skipped = 0
    parsed_messages = 0
    new_observations = 0
    failures: list[dict[str, str]] = []
    retrieved_at = datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")

    for entry in selected:
        message_id = entry["message_id"]
        if message_id in known:
            skipped += 1
            continue

        filename = _message_filename(message_id)
        message_path = messages_dir / filename
        try:
            if message_path.exists():
                # Recover from interruption after XML write but before index update.
                xml_content = message_path.read_bytes()
                ET.fromstring(xml_content)
            else:
                xml_content = fetch_bytes(entry["url"], timeout=timeout)
                ET.fromstring(xml_content)
                _atomic_write(message_path, xml_content)

            record = {
                **entry,
                "feed": feed,
                "local_path": str(Path("messages") / filename),
                "sha256": hashlib.sha256(xml_content).hexdigest(),
                "retrieved_at_utc": retrieved_at,
                "xml_bytes": len(xml_content),
            }
            index["messages"].append(record)
            known[message_id] = record
            downloaded += 1
            # Persist immediately so interrupted runs can resume.
            _atomic_write(
                index_path,
                (json.dumps(index, ensure_ascii=False, indent=2) + "\n").encode("utf-8"),
            )
        except (RuntimeError, ValueError, ET.ParseError, OSError) as exc:
            failures.append({"message_id": message_id, "url": entry["url"], "error": str(exc)})

    # Process all previously archived but not yet parsed messages. This also
    # backfills the event table when a newer parser version is deployed.
    for record in index["messages"]:
        if int(record.get("event_parser_version", 0) or 0) >= PARSER_VERSION:
            continue
        message_id = str(record.get("message_id") or "")
        if not message_id:
            continue
        try:
            message_path = _resolve_message_path(record, messages_dir)
            xml_content = message_path.read_bytes()
            parsed = parse_jma_bulletin(
                xml_content,
                source_message_id=message_id,
                source_url=str(record.get("url") or ""),
                bulletin_title=str(record.get("title") or ""),
                retrieved_at_utc=str(record.get("retrieved_at_utc") or retrieved_at),
            )
            parsed_observations = parsed["observations"]
            for observation in parsed_observations:
                observations_by_id[observation["observation_id"]] = observation

            record["event_parser_version"] = PARSER_VERSION
            record["event_parse_status"] = parsed["parse_status"]
            record["message_type_code"] = parsed["message_type_code"]
            record["event_observation_ids"] = [
                item["observation_id"] for item in parsed_observations
            ]
            parsed_messages += 1
            new_observations += len(parsed_observations)

            # Write event observations first; an interrupted index update is
            # safe because observation IDs make the next run idempotent.
            observations_archive["observations"] = sorted(
                observations_by_id.values(),
                key=lambda item: (
                    str(item.get("origin_time_utc") or ""),
                    str(item.get("earthquake_id") or ""),
                    str(item.get("observation_id") or ""),
                ),
            )
            _atomic_write(
                observations_path,
                (json.dumps(observations_archive, ensure_ascii=False, indent=2) + "\n").encode("utf-8"),
            )
            _atomic_write(
                index_path,
                (json.dumps(index, ensure_ascii=False, indent=2) + "\n").encode("utf-8"),
            )
        except (RuntimeError, ValueError, ET.ParseError, OSError, TypeError) as exc:
            failures.append({
                "message_id": message_id,
                "url": str(record.get("url") or ""),
                "error": f"event parsing failed: {exc}",
            })

    finished = datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")
    run_record = {
        "feed": feed,
        "feed_url": feed_url,
        "started_at_utc": started,
        "retrieved_at_utc": retrieved_at,
        "finished_at_utc": finished,
        "feed_entries": len(entries),
        "unique_entries": len(unique),
        "selected_entries": len(selected),
        "new_messages": downloaded,
        "already_archived": skipped,
        "parsed_messages": parsed_messages,
        "new_event_observations": new_observations,
        "total_event_observations": len(observations_by_id),
        "failures": failures,
    }
    # A successful no-op hourly poll does not dirty the persistent source archive.
    if downloaded > 0 or parsed_messages > 0 or failures:
        index["runs"].append(run_record)
        _atomic_write(
            index_path,
            (json.dumps(index, ensure_ascii=False, indent=2) + "\n").encode("utf-8"),
        )

    return {
        **run_record,
        "index_path": str(index_path.as_posix()),
        "message_directory": str(messages_dir.as_posix()),
        "event_observations_path": str(observations_path.as_posix()),
    }
