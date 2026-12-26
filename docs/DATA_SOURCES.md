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

## Japan Meteorological Agency

- XML format information and retrieval guide: https://xml.kishou.go.jp/xmlpull.html
- High-frequency earthquake/volcano feed: https://www.data.jma.go.jp/developer/xml/feed/eqvol.xml
- Long-term earthquake/volcano feed: https://www.data.jma.go.jp/developer/xml/feed/eqvol_l.xml

JMA documents high-frequency Atom feeds updated every minute with at least the latest ten minutes of incoming messages, and long-term feeds updated hourly with several days of messages. The feeds are operational messages, not a complete long-term research catalog. QUAKE-LAB polls the long-term feed hourly and retains original source XML.

JMA warns that feed delivery may be delayed or interrupted and asks users to avoid repeatedly downloading previously retrieved files; excessive downloads may be blocked. QUAKE-LAB caches message identifiers, respects the hourly update interval, and preserves original XML messages. The high-frequency feed is an explicit manual option, not the default scheduled feed.

## Provenance requirements

Each normalized record stores the source name, source event identifier, origin time in UTC, first retrieval timestamp in UTC, and source event URL. Repeated identical polls preserve the first retrieval timestamp; a changed source record refreshes it. The raw GeoJSON archive preserves the latest known feature for each source event ID. The append-only data/raw/usgs_event_revisions.jsonl stores each distinct feature version, its SHA-256, and when QUAKE-LAB first observed it. Pre-existing catalog records are marked with unknown observation time rather than assigned a fabricated historical timestamp. The collection workflow persists this revision log on each successful data update, which is required for historical as-of snapshots and leakage-aware backtesting.

Do not silently merge events from different agencies based only on nearby coordinates and timestamps. Cross-catalog matching requires a separately documented methodology.


## JMA Atom feed archival

Official PULL guide: https://xml.kishou.go.jp/xmlpull.html

- High-frequency earthquake/volcano feed: https://www.data.jma.go.jp/developer/xml/feed/eqvol.xml
- Long-term earthquake/volcano feed: https://www.data.jma.go.jp/developer/xml/feed/eqvol_l.xml

The high-frequency feed is updated every minute and retains at least the most recent ten minutes of incoming messages. The long-term feed is updated hourly and contains several days of messages. The scheduled GitHub workflow polls the long-term feed hourly; this is deliberately less frequent than polling the high-frequency endpoint.

The collector follows only HTTPS links on JMA-controlled hosts, validates that retrieved documents are well-formed XML, imposes response-size limits, and archives each unique Atom entry ID once. It writes original XML bytes to a SHA-256-named file and stores the message ID, title, updated time, link, file path, content hash, retrieval timestamp, and per-run results in \`data/raw/jma/index.json\`. An interrupted run can resume without downloading already archived messages again.

JMA warns that delivery may be delayed or interrupted and that access involving at least 10 GB of downloads per day may be blocked. The collector therefore avoids repeated message downloads and uses the hourly long-term feed by default. The high-frequency feed is available as an explicit command option, but the project should not poll it more often than needed.

## JMA bulletin-to-event extraction

The first parser handles three JMA data-kind codes: VXSE52 (information about hypocenter), VXSE53 (hypocenter and intensity information), and VXSE61 (updates to notable hypocenter parameters). It extracts Head/EventID, Head/InfoType, publication/target timestamps, Body/Earthquake/OriginTime, Hypocenter/Area/Name, ISO 6709 coordinates, and Magnitude. UTC conversion is explicit; coordinate depth is converted from metres to kilometres. Unknown coordinates or magnitudes remain null rather than being guessed.

Current JMA XML commonly stores Head/InfoKind as a descriptive text (for example, 地震情報) rather than a nested Code element. The parser therefore extracts the six-character data-kind code from the official XML filename suffix (for example, VXSE53), while retaining support for older nested Code forms. ISO 6709 coordinates with a trailing slash terminator are accepted. Parser version 3 also records filename codes for unsupported JMA products, so volcanic and other bulletins are classified by type instead of appearing to have an unknown code. Raising the parser version triggers a re-parse of archived XML without downloading those source messages again.

The extracted table is `data/raw/jma/event_observations.json`. Each observation keeps both the JMA earthquake identifier and the separate Atom message ID, so later reports or revisions remain traceable. A cancellation (Head/InfoType = 取消) is stored as a cancellation observation with no hypocenter or magnitude. The JMA documentation says EventID is an operational identifier, not a timestamp or physical attribute, and may not remain consistent in certain exceptional cases. It is therefore treated as a source linkage key, not a universal cross-agency event ID.

Unsupported message types remain in the raw XML archive and receive an `unsupported_message_type` parser status. The parser is not yet a complete implementation of every JMA message schema. The official format page currently lists XML format version 1.3 and was partially updated on 2026-12-24; the parser should be reviewed when the JMA schemas or code tables change.


## Catalog-quality audit

The `quake-lab audit` command audits the normalized event CSV without changing the source records. It reports missing-value rates, duplicate and conflicting `(source, event_id)` keys, invalid identity fields, invalid coordinates/numeric values, invalid or timezone-naive timestamps, future-origin timestamps, and retrieval timestamps earlier than origin time.

It also summarizes valid origin-time coverage by UTC year, magnitude types and magnitude bins, depth ranges, coordinate bounds, and event-to-retrieval latency. The report now repeats key completeness and magnitude/time distributions by source, so USGS and JMA reporting differences are not hidden inside a combined total. Retrieval latency is also summarized independently per source. Empty datasets produce an explicit `no_data` status rather than a fabricated zero-quality assessment.

These diagnostics only describe the records that are present. A clean audit cannot prove that a source detected every earthquake, that its magnitude threshold remained stable, or that records were not omitted before retrieval. Catalog completeness still requires source-specific external evidence and cross-catalog study; cross-agency event matching remains a separate research task.


## JMA current-view catalog normalization

The raw JMA bulletin observation archive is not itself an event table: one earthquake may have multiple reports, revisions, or a cancellation. The `quake-lab sync-jma-catalog` command selects the latest observation per JMA EventID using publication time, then retrieval time as a fallback. If the latest state is a cancellation, that event is omitted from the current-view catalog. A later subsequent valid report can restore it. Observations without a usable origin timestamp are counted and excluded from the current event view, while remaining preserved in the raw observation archive.

The command replaces only JMA rows in `data/processed/events.csv`, preserving all USGS rows. The source key remains part of the row identity: a USGS event and a JMA event are not assumed to be the same physical earthquake even if their time and coordinates are close. Cross-agency reconciliation is intentionally deferred until a matching method can be independently validated. The hourly collection workflow rebuilds this JMA current view before running the catalog audit.


## Cross-agency candidate review

The `quake-lab crossmatch-candidates` command generates a separate JSON report of possible JMA/USGS event correspondences. Its default candidate gate is an absolute origin-time difference of at most 120 seconds and an epicentral distance of at most 75 km. The report includes both source IDs and URLs, time and distance differences, descriptive magnitude/depth differences, a normalized review score, and flags for multiple competing candidates.

Magnitude and depth are not used as candidate gates or score inputs: magnitude scales and agency solutions are not directly interchangeable, and hypocentral depth estimates can differ. The default time/distance thresholds are broad review filters, not validated physical identity criteria. The report's "mutual best" flag means only that a pair ranks first for both records among generated candidates; it is not an automatic match decision.

No event rows are merged, removed, or relabeled. Every candidate must be independently reviewed, and ambiguous clusters require special care. A pair outside the thresholds is not proof that two agencies recorded different earthquakes. The scheduled collection attaches `reports/crossmatch_candidates.json` as an artifact so candidate evolution can be inspected without altering source archives.
