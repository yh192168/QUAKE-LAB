from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from quake_lab.collectors import jma


FEED_URL = jma.FEEDS["long-term"]
ATOM_FIXTURE = b"""<?xml version="1.0" encoding="UTF-8"?>
<feed xmlns="http://www.w3.org/2005/Atom">
  <title>JMA earthquake and volcano information</title>
  <entry>
    <id>urn:jma:test:001</id>
    <title>Earthquake Information</title>
    <updated>2026-12-26T10:00:00Z</updated>
    <link rel="alternate" type="application/xml"
      href="https://www.data.jma.go.jp/developer/xml/data/test001.xml" />
  </entry>
  <entry>
    <id>urn:jma:test:001</id>
    <title>Duplicate feed entry</title>
    <updated>2026-12-26T10:00:00Z</updated>
    <link href="https://www.data.jma.go.jp/developer/xml/data/test001.xml" />
  </entry>
</feed>
"""
BULLETIN_FIXTURE = """<?xml version="1.0" encoding="UTF-8"?>
<Report xmlns="http://xml.kishou.go.jp/jmaxml1/"
        xmlns:jmx_eb="http://xml.kishou.go.jp/jmaxml1/">
  <Control><Title>地震情報</Title><DateTime>2026-12-26T20:40:00+09:00</DateTime></Control>
  <Head>
    <Title>震源・震度に関する情報</Title>
    <ReportDateTime>2026-12-26T20:40:00+09:00</ReportDateTime>
    <TargetDateTime>2026-12-26T20:35:00+09:00</TargetDateTime>
    <EventID>20261226203500</EventID>
    <InfoType>発表</InfoType>
    <InfoKind><Code>VXSE53</Code></InfoKind>
    <Serial>1</Serial>
  </Head>
  <Body>
    <Earthquake>
      <OriginTime>2026-12-26T20:35:00+09:00</OriginTime>
      <Hypocenter>
        <Area>
          <Name>駿河湾</Name>
          <jmx_eb:Coordinate description="北緯３５．０度 東経１３９．０度 深さ１０ｋｍ">+35.0+139.0-10000</jmx_eb:Coordinate>
        </Area>
      </Hypocenter>
      <jmx_eb:Magnitude type="Mj">4.2</jmx_eb:Magnitude>
    </Earthquake>
  </Body>
</Report>
"""


class JmaFeedTests(unittest.TestCase):
    def test_parse_feed_deduplicates_only_at_collection_layer(self) -> None:
        entries = jma.parse_atom_feed(ATOM_FIXTURE, feed_url=FEED_URL)
        self.assertEqual(len(entries), 2)
        self.assertEqual(entries[0]["message_id"], "urn:jma:test:001")
        self.assertEqual(
            entries[0]["url"],
            "https://www.data.jma.go.jp/developer/xml/data/test001.xml",
        )

    def test_reject_non_jma_or_non_https_links(self) -> None:
        bad_feed = ATOM_FIXTURE.replace(
            b"https://www.data.jma.go.jp/developer/xml/data/test001.xml",
            b"http://example.com/bad.xml",
        )
        with self.assertRaises(ValueError):
            jma.parse_atom_feed(bad_feed, feed_url=FEED_URL)

    def test_reject_non_atom_xml(self) -> None:
        with self.assertRaises(ValueError):
            jma.parse_atom_feed(b"<html />", feed_url=FEED_URL)

    def test_collect_archives_once_and_is_resumable(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            calls: list[str] = []

            def fake_fetch(url: str, *, timeout: int, max_bytes: int = jma.MAX_MESSAGE_BYTES) -> bytes:
                calls.append(url)
                if url == FEED_URL:
                    return ATOM_FIXTURE
                return BULLETIN_FIXTURE.encode("utf-8")

            with patch.object(jma, "fetch_bytes", side_effect=fake_fetch):
                first = jma.collect_feed(data_dir=root)
                second = jma.collect_feed(data_dir=root)

            self.assertEqual(first["new_messages"], 1)
            self.assertEqual(first["already_archived"], 0)
            self.assertEqual(second["new_messages"], 0)
            self.assertEqual(second["already_archived"], 1)
            self.assertEqual(len(calls), 3)  # two feed reads, one bulletin read

            index = json.loads((root / "index.json").read_text(encoding="utf-8"))
            self.assertEqual(len(index["messages"]), 1)
            self.assertEqual(len(index["runs"]), 1)
            self.assertEqual(first["parsed_messages"], 1)
            self.assertEqual(first["new_event_observations"], 1)
            observations = json.loads(
                (root / "event_observations.json").read_text(encoding="utf-8")
            )["observations"]
            self.assertEqual(len(observations), 1)
            self.assertEqual(observations[0]["earthquake_id"], "20261226203500")
            self.assertEqual(observations[0]["magnitude"], 4.2)
            self.assertEqual(second["new_event_observations"], 0)
            self.assertTrue((root / "messages").exists())
            self.assertEqual(
                (root / "messages" / next((root / "messages").iterdir()).name).read_bytes(),
                BULLETIN_FIXTURE.encode("utf-8"),
            )

    def test_limits_are_checked(self) -> None:
        with self.assertRaises(ValueError):
            jma.collect_feed(feed="unknown")
        with self.assertRaises(ValueError):
            jma.collect_feed(timeout=0)
        with self.assertRaises(ValueError):
            jma.collect_feed(max_items=0)


if __name__ == "__main__":
    unittest.main()
