from __future__ import annotations

import unittest

from quake_lab.collectors.jma_events import parse_coordinate, parse_jma_bulletin


JMA_VXSE53 = """<?xml version="1.0" encoding="UTF-8"?>
<Report xmlns="http://xml.kishou.go.jp/jmaxml1/"
        xmlns:jmx="http://xml.kishou.go.jp/jmaxml1/">
  <Control>
    <Title>震源・震度に関する情報</Title>
    <DateTime>2026-12-26T20:40:00Z</DateTime>
  </Control>
  <Head xmlns="http://xml.kishou.go.jp/jmaxml1/informationBasis1/">
    <Title>震源・震度情報</Title>
    <ReportDateTime>2026-12-26T20:40:00+09:00</ReportDateTime>
    <TargetDateTime>2026-12-26T20:40:00+09:00</TargetDateTime>
    <EventID>20261226203500</EventID>
    <InfoType>発表</InfoType>
    <Serial>1</Serial>
    <InfoKind>地震情報</InfoKind>
    <InfoKindVersion>1.0_1</InfoKindVersion>
  </Head>
  <Body xmlns="http://xml.kishou.go.jp/jmaxml1/body/seismology1/"
        xmlns:jmx_eb="http://xml.kishou.go.jp/jmaxml1/elementBasis1/">
    <Earthquake>
      <OriginTime>2026-12-26T20:35:00+09:00</OriginTime>
      <Hypocenter>
        <Area>
          <Name>駿河湾</Name>
          <jmx_eb:Coordinate description="北緯３５．０度 東経１３９．０度 深さ１０ｋｍ">+35.0+139.0-10000/</jmx_eb:Coordinate>
        </Area>
      </Hypocenter>
      <jmx_eb:Magnitude type="Mj" description="Ｍ４．２">4.2</jmx_eb:Magnitude>
    </Earthquake>
  </Body>
</Report>
"""

JMA_CANCEL = """<?xml version="1.0" encoding="UTF-8"?>
<Report xmlns="http://xml.kishou.go.jp/jmaxml1/">
  <Control><Title>地震情報</Title></Control>
  <Head>
    <Title>震源・震度に関する情報</Title>
    <EventID>20261226203500</EventID>
    <InfoType>取消</InfoType>
    <InfoKind>地震情報</InfoKind>
  </Head>
  <Body />
</Report>
"""


class JmaEventParserTests(unittest.TestCase):
    def test_parse_coordinate(self) -> None:
        parsed = parse_coordinate("+35.0+139.0-10000/")
        self.assertEqual(parsed["latitude"], 35.0)
        self.assertEqual(parsed["longitude"], 139.0)
        self.assertEqual(parsed["depth_km"], 10.0)

    def test_unknown_depth_is_none(self) -> None:
        parsed = parse_coordinate("+35.0+139.0-/")
        self.assertEqual(parsed["latitude"], 35.0)
        self.assertIsNone(parsed["depth_km"])

    def test_bad_coordinate_is_not_guessed(self) -> None:
        parsed = parse_coordinate("震源要素不明")
        self.assertIsNone(parsed["latitude"])
        self.assertIsNone(parsed["longitude"])
        self.assertIsNone(parsed["depth_km"])

    def test_parse_vxse53_event_and_keep_provenance(self) -> None:
        result = parse_jma_bulletin(
            JMA_VXSE53.encode("utf-8"),
            source_message_id="urn:jma:message:001",
            source_url="https://www.data.jma.go.jp/developer/xml/data/20261226204000_0_VXSE53_010000.xml",
            retrieved_at_utc="2026-12-26T11:42:00Z",
        )
        self.assertEqual(result["message_type_code"], "VXSE53")
        self.assertEqual(result["parse_status"], "parsed")
        self.assertEqual(len(result["observations"]), 1)
        event = result["observations"][0]
        self.assertEqual(event["earthquake_id"], "20261226203500")
        self.assertEqual(event["source_message_id"], "urn:jma:message:001")
        self.assertEqual(event["origin_time_utc"], "2026-12-26T11:35:00Z")
        self.assertEqual(event["place"], "駿河湾")
        self.assertEqual(event["latitude"], 35.0)
        self.assertEqual(event["longitude"], 139.0)
        self.assertEqual(event["depth_km"], 10.0)
        self.assertEqual(event["magnitude"], 4.2)
        self.assertEqual(event["magnitude_type"], "Mj")

    def test_cancellation_is_recorded_not_parsed_as_new_quake(self) -> None:
        result = parse_jma_bulletin(
            JMA_CANCEL.encode("utf-8"),
            source_message_id="urn:jma:message:cancel",
            source_url="https://www.data.jma.go.jp/developer/xml/data/20261226204000_0_VXSE53_010000.xml",
        )
        self.assertEqual(result["parse_status"], "cancelled")
        self.assertEqual(len(result["observations"]), 1)
        event = result["observations"][0]
        self.assertEqual(event["status"], "cancelled")
        self.assertEqual(event["earthquake_id"], "20261226203500")
        self.assertIsNone(event["origin_time_utc"])

    def test_unsupported_bulletin_is_not_coerced(self) -> None:
        result = parse_jma_bulletin(
            JMA_VXSE53.encode("utf-8"),
            source_message_id="urn:jma:other",
            source_url="https://www.data.jma.go.jp/developer/xml/data/20261226204000_0_VXSE56_010000.xml",
        )
        self.assertEqual(result["parse_status"], "unsupported_message_type")
        self.assertEqual(result["observations"], [])

    def test_other_jma_codes_are_extracted_but_not_coerced(self) -> None:
        result = parse_jma_bulletin(
            JMA_VXSE53.encode("utf-8"),
            source_message_id="urn:jma:ash-bulletin",
            source_url="https://www.data.jma.go.jp/developer/xml/data/20261226074717_0_VFVO53_010000.xml",
        )
        self.assertEqual(result["message_type_code"], "VFVO53")
        self.assertEqual(result["parse_status"], "unsupported_message_type")
        self.assertEqual(result["observations"], [])

    def test_reject_dtd_entity_and_bad_xml(self) -> None:
        with self.assertRaises(ValueError):
            parse_jma_bulletin(
                b'<!DOCTYPE Report [<!ENTITY x "oops">]><Report />',
                source_message_id="urn:jma:bad",
            )
        with self.assertRaises(ValueError):
            parse_jma_bulletin(b"<Report>", source_message_id="urn:jma:bad")


if __name__ == "__main__":
    unittest.main()
