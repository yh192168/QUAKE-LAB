# Data sources

## USGS FDSN Event Web Service

- Documentation: https://earthquake.usgs.gov/fdsnws/event/1/
- Query endpoint: https://earthquake.usgs.gov/fdsnws/event/1/query
- Output format: GeoJSON FeatureCollection.
- Time handling: request and normalize event times in UTC.
- Initial Japan query rectangle: latitude 20–50, longitude 120–155.
- Initial query limit: 20,000 events per request.

The service supports time, geographic rectangle, magnitude, ordering, and output-format parameters. See the official documentation before changing request behavior.

### Limitations

USGS is an international catalog, not the domestic authority for every Japanese earthquake. Event detection, magnitude thresholds, reporting practices, and later catalog revisions can affect apparent rates. The broad Japan rectangle is only a geographic filter. It does not represent a tectonic region or administrative boundary.

A request that reaches the 20,000-event limit may be incomplete. The collector emits a warning in that case. Large historical downloads should be split into smaller time windows.

## Japan Meteorological Agency (planned)

- XML format information and retrieval guide: https://xml.kishou.go.jp/xmlpull.html
- High-frequency earthquake/volcano feed: https://www.data.jma.go.jp/developer/xml/feed/eqvol.xml
- Long-term earthquake/volcano feed: https://www.data.jma.go.jp/developer/xml/feed/eqvol_l.xml

JMA documents high-frequency Atom feeds updated every minute with at least the latest ten minutes of incoming messages, and long-term feeds updated hourly with several days of messages. The feeds are operational messages, not automatically a complete long-term research catalog. XML message types and schema details must be understood before parsing.

JMA warns that feed delivery may be delayed or interrupted and asks users to avoid repeatedly downloading previously retrieved files; excessive downloads may be blocked. Any JMA collector must cache message identifiers, respect update intervals, and preserve original XML messages.

## Provenance requirements

Each normalized record stores the source name, source event identifier, origin time in UTC, retrieval timestamp in UTC, and source event URL. The original GeoJSON response is archived separately, and the summary JSON records the exact query URL and request/retrieval timestamps.

Do not silently merge events from different agencies based only on nearby coordinates and timestamps. Cross-catalog matching requires a separately documented methodology.
