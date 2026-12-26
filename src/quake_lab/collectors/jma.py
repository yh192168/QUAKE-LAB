"""Archive unique bulletins from the Japan Meteorological Agency Atom feeds.

This module deliberately archives original XML messages before attempting to
interpret their scientific content. JMA publishes several earthquake-related
message types with different meanings; a bulletin is not necessarily a unique
earthquake event.
"""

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

FEEDS = {
    "high-frequency": "https://www.data.jma.go.jp/developer/xml/feed/eqvol.xml",
    "long-term": "https://www.data.jma.go.jp/developer/xml/feed/eqvol_l.xml",
}
USER_AGENT = "QUAKE-LAB/0.2 (research archive; https://github.com/yh192168/QUAKE-LAB)"
MAX_FEED_BYTES = 10 * 1024 * 1024
MAX_MESSAGE_BYTES = 20 * 1024 * 1024
ATOM_NS = "http://www.w3.org/2005/Atom"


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
        if isinstance(exc, RuntimeError):
            raise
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


def collect_feed(
    *,
    feed: str = "long-term",
    data_dir: Path = Path("data/raw/jma"),
    timeout: int = 30,
    max_items: int | None = None,
) -> dict[str, Any]:
    """Archive new bulletins from one JMA feed, skipping previously seen IDs.

    Original bulletin XML is retained verbatim. Only messages linked from the
    official JMA feed are fetched. Failures are included in the run record and
    returned to the caller; successfully fetched messages remain indexed.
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
    messages_dir = data_dir / "messages"
    index = _load_index(index_path)
    known = {item.get("message_id"): item for item in index["messages"]}

    downloaded = 0
    skipped = 0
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
                ET.fromstring(xml_content)  # reject HTML errors and malformed XML
                _atomic_write(message_path, xml_content)

            record = {
                **entry,
                "feed": feed,
                "local_path": str(message_path.as_posix()),
                "sha256": hashlib.sha256(xml_content).hexdigest(),
                "retrieved_at_utc": retrieved_at,
                "xml_bytes": len(xml_content),
            }
            index["messages"].append(record)
            known[message_id] = record
            downloaded += 1
            # Persist progress after each message so an interrupted run is resumable.
            _atomic_write(
                index_path,
                (json.dumps(index, ensure_ascii=False, indent=2) + "\n").encode("utf-8"),
            )
        except (RuntimeError, ValueError, ET.ParseError, OSError) as exc:
            failures.append({"message_id": message_id, "url": entry["url"], "error": str(exc)})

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
        "failures": failures,
    }
    # Persist only meaningful changes. A no-op hourly poll must not create a
    # repository commit; the feed's rolling window will be checked again next run.
    should_write_index = not index_path.exists() or downloaded > 0 or bool(failures)
    if downloaded > 0 or failures:
        index["runs"].append(run_record)
    if should_write_index:
        _atomic_write(
            index_path,
            (json.dumps(index, ensure_ascii=False, indent=2) + "\n").encode("utf-8"),
        )

    return {
        **run_record,
        "index_path": str(index_path.as_posix()),
        "message_directory": str(messages_dir.as_posix()),
    }
