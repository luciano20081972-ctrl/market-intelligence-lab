# Market export 1.0.0

The canonical wire shape is `schemas/market-export-v1.schema.json`. The reference reader is `market_contract.contract.MarketExport`. JSON Schema checks structure. The reference reader additionally checks cross-field rules such as OHLC ordering, knowledge timestamps, request scope, provenance, session ordering, and status consistency.

## Scope and keys

- One canonical stock symbol, one requested provider code, one dataset class, one market calendar, and daily bars only.
- Dates are inclusive market-local session labels. A request covers at most 366 calendar days. The projector accepts up to 4,096 candidate bars and up to 366 session or corporate-action rows.
- `REAL` and `SYNTHETIC` are disjoint. Synthetic bars are identified by MIL's demo flag, provider identity or adapter type, or synthetic source type. A missing real series stays missing.
- The consumer uses `instrument_id` as an opaque identifier. MIL's database structure is private to the producer. The reported symbol reflects MIL's stored record field and may already be normalized.
- Each expected session carries local date, UTC open and close, early-close flag, and either a bar or explicit issue codes. A confirmed window with no open sessions returns `no_open_sessions`.

## Prices and timing

Prices are positive decimal strings with up to 12 integer and eight fractional digits. Volume is a nonnegative integer bounded to the JSON-safe integer range. Each daily event time equals the exchange session close. The publication and effective timestamps are no earlier than that close. Retrieval is no earlier than either timestamp. The full bar must be knowable by `as_of`. Offset-aware timestamp input is normalized to UTC.

Freshness is evaluated against the requested `as_of`, using the bar's retrieval timestamp and the caller's positive `max_retrieval_age_seconds`. A difference greater than the bound is stale. The exact boundary is accepted. The requested schedule separately controls whether a recent session is missing. A recent retrieval cannot fill a missing session. An archival consumer must deliberately choose its retrieval-age bound and compare against its intended date range. This is a freshness control for research input.

V1 verifies only explicitly unadjusted OHLCV with matching close and adjusted close. Conflicting adjustment claims, undocumented provider adjustment, and adjusted series are treated as unsuitable. Optional corporate-action metadata carries known effective, publication, and retrieval clocks, revision and checksum, and kind-specific fields. Corporate actions are filtered to the requested provider and knowledge window. `corporate_action_coverage` is always `UNKNOWN`. Empty actions make no assertion about event absence, adjusted returns, or total return.

## Status and issues

| Status | Meaning |
|---|---|
| VERIFIED | Observations meet the supplied scope, provenance, timing, freshness, and validation requirements. The producer attests calendar and conflict-scan coverage. The consumer still checks them against its independent schedule and expected request. A synthetic export may meet these checks in fixture mode. Eligibility to consume a VERIFIED export is decided separately. |
| DEGRADED | Invalid values or time, duplicate or conflicting records, adjustment ambiguity, input overflow, scope mismatch, or a partial window with usable and missing observations. |
| STALE | A structurally valid observation exceeds the requested retrieval-age bound. A batch with only stale and verified rows is stale if any row is stale. |
| UNAVAILABLE | No usable observation because bars are missing, sessions are closed or still open, knowledge time is later than requested, the instrument is unsupported, or the provider failed. |
| UNKNOWN | Required provenance, calendar, or cross-source scan coverage cannot be established. |

Per session, only verified or stale observations carry prices. The batch keeps all applicable issue codes. Fatal validation or conflict codes produce DEGRADED. Unknown evidence then takes precedence over availability and staleness. A batch with available bars and missing observations is DEGRADED. The consumer rejects the entire batch unless its status is VERIFIED.

Provider exceptions are mapped to stable enums such as `rate_limited`, `network_unavailable`, and `provider_access_denied`. Other upstream failures use `provider_error`; an explicit no-data result uses `missing_observation`. Raw messages are excluded. Invalid wire requests or malformed responses fail validation before data use. Unsupported versions, duplicate JSON keys, non-finite tokens, unknown fields, and oversized consumer input are rejected.

Comparable alternate bars must pass the same clock and raw-basis checks and come from an approved provider. The first contract uses exact OHLCV equality for comparison. A persisted unresolved conflict in the session also blocks its bar. A clean result covers the authorized candidate set and conflict evidence the caller inspected.

## Dataset and provider eligibility

The wire validator rejects `REAL` with the reserved `synthetic` provider. It rejects stock bar and action provenance that conflicts with the requested provider. It also reserves the bundled fixture source ID and MIL baseline demo source ID for the synthetic provider. The JSON Schema carries the request-level provider restriction. Cross-row policy is enforced by the semantic validator and consumer.

The consumer takes a caller-owned `source_policy` mapping of source UUID to exactly one `(provider code, dataset class)` pair. Pass policy from independently managed configuration and verify the producer and transport separately. Keep this policy outside payload parsing, request construction, and user-editable settings. Every returned bar must match the expected provider and dataset under a permitted source ID. The default policy recognizes only the bundled synthetic fixture. It has zero REAL entries, and fixtures require `allow_synthetic=True`. Additional synthetic sources require deliberate registration and fixture mode.

REAL corporate-action entries also require a bound eligible source. A REAL payload carrying an action with null source is ineligible for this consumer. The older MIL action record permits null on the wire. An authorized producer can omit unqualified actions and retain `corporate_action_coverage=UNKNOWN`.

Source checksums, UUIDs, provider codes, `VERIFIED` labels, and syntactically matching policy pairs are insufficient to establish sender authenticity. Before configuring REAL inputs, independently authenticate the producer and transport and qualify the provider's data provenance. The positive REAL-shape policy test uses invented identities and synthetic prices.

## Provenance and versioning

Each bar carries provider code, reported symbol, source ID, record ID, revision, and the stored SHA-256 checksum. A corporate-action source ID is null because the MIL record does not expose a source ID. Source checksums are carried through. The boundary validates their form and identity binding, and depends on the producer for lineage integrity and authenticated delivery.

Wire version `1.0.0` is explicit and required. A v1 reader rejects unknown fields and other versions. Introduce observable shape or semantic changes behind a new published version, with simultaneous examples and consumer conformance tests. Coordinate a version upgrade before introducing any new field, enum value, or incompatible feature. FIX-01 preserves the v1 field layout, types, and valid fixture examples. It deliberately tightens acceptance in the schema and by policy. Requests that relabeled synthetic data or assumed implicit REAL trust now fail closed. Internal MIL tables and provider implementations can change independently while the wire contract remains stable.
