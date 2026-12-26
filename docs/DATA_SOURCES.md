# Data sources

## USGS FDSN Event Web Service

- Documentation: https://earthquake.usgs.gov/fdsnws/event/1/
- Query endpoint: https://earthquake.usgs.gov/fdsnws/event/1/query
- Output format: GeoJSON FeatureCollection.
- Time handling: request and normalize event times in UTC.
- Initial Japan query rectangle: latitude 20–50, longitude 120–155.
- Maximum query page size: 20,000 events per request.
- Pagination: 1-based offset is used to fetch all pages.

The service supports time, geographic rectangle, magnitude, event type, ordering, limit, and offset parameters. The official API documentation explicitly caps limit at 20,000 and defines offset as the 1-based starting event number. QUAKE-LAB sets eventtype=earthquake so non-earthquake event types are excluded.

### Limitations

USGS is an international catalog, not the domestic authority for every Japanese earthquake. Event detection, magnitude thresholds, reporting practices, and later catalog revisions can affect apparent rates. The broad Japan rectangle is only a geographic filter. It does not represent a tectonic region or administrative boundary.

The FDSN service limits each query to 20,000 events and provides a 1-based offset parameter. QUAKE-LAB now requests consecutive pages in origin-time order, combines the records, and records page count and the catalog-reported total. If a query returns an incomplete page sequence or hits the configured maximum number of pages, collection fails rather than quietly presenting a truncated catalog.

## Japan Meteorological Agency (planned)

- XML format information and retrieval guide: https://xml.kishou.go.jp/xmlpull.html
- High-frequency earthquake/volcano feed: https://www.data.jma.go.jp/developer/xml/feed/eqvol.xml
- Long-term earthquake/volcano feed: https://www.data.jma.go.jp/developer/xml/feed/eqvol_l.xml

JMA documents high-frequency Atom feeds updated every minute with at least the latest ten minutes of incoming messages, and long-term feeds updated hourly with several days of messages. The feeds are operational messages, not automatically a complete long-term research catalog. XML message types and schema details must be understood before parsing.

JMA warns that feed delivery may be delayed or interrupted and asks users to avoid repeatedly downloading previously retrieved files; excessive downloads may be blocked. Any JMA collector must cache message identifiers, respect update intervals, and preserve original XML messages.

## Provenance requirements

Each normalized record stores the source name, source event identifier, origin time in UTC, first retrieval timestamp in UTC, and source event URL. Repeated identical polls preserve the first retrieval timestamp; a changed source record refreshes it. The raw GeoJSON archive preserves the latest known feature for each source event ID. The summary JSON records the exact query URL and request/retrieval timestamps. GitHub Actions commits the merged GeoJSON, normalized CSV, and JMA message archive so the next clean runner can resume from the existing dataset.

Do not silently merge events from different agencies based only on nearby coordinates and timestamps. Cross-catalog matching requires a separately documented methodology.


## JMA Atom feed archival

Official PULL guide: https://xml.kishou.go.jp/xmlpull.html

- High-frequency earthquake/volcano feed: https://www.data.jma.go.jp/developer/xml/feed/eqvol.xml
- Long-term earthquake/volcano feed: https://www.data.jma.go.jp/developer/xml/feed/eqvol_l.xml

The high-frequency feed is updated every minute and retains at least the most recent ten minutes of incoming messages. The long-term feed is updated hourly and contains several days of messages. The scheduled GitHub workflow polls the long-term feed hourly; this is deliberately less frequent than polling the high-frequency endpoint.

The collector follows only HTTPS links on JMA-controlled hosts, validates that retrieved documents are well-formed XML, imposes response-size limits, and archives each unique Atom entry ID once. It writes original XML bytes to a SHA-256-named file and stores the message ID, title, updated time, link, file path, content hash, retrieval timestamp, and per-run results in \`data/raw/jma/index.json\`. An interrupted run can resume without downloading already archived messages again.

JMA warns that delivery may be delayed or interrupted and that access involving at least 10 GB of downloads per day may be blocked. The collector therefore avoids repeated message downloads and uses the hourly long-term feed by default. The high-frequency feed is available as an explicit command option, but the project should not poll it more often than needed.

## JMA bulletin versus earthquake event

An Atom entry identifies a published information bulletin, not necessarily one unique physical earthquake. Several bulletins can refer to the same earthquake, and some bulletins summarize activity or intensity rather than provide a single hypocenter record. QUAKE-LAB archives source messages first and does not silently treat each bulletin as a separate earthquake. Event extraction will be added only with message-type-aware parsing and fixture-based validation against JMA's current technical materials.
