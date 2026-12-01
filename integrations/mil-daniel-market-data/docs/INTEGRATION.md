# Integration, security, and rollback

## MIL producer

1. Verify the target deployment commit with the owner. Reconcile the baseline mappings before installing any exporter.
2. In a disposable environment, load a permitted stock, its validated exchange schedule, requested date window, and authorized daily bar candidates with their provider and source identities. Use existing MIL permissions and a read-only database role for a future service. Materialize the projection inside a stable read snapshot. Keep ORM sessions and database access on the MIL side.
3. Supply the real conflict evidence, including unresolved eligible comparisons from the scoped workspace. Set `calendar_complete=True` and `conflict_scan_complete=True` only when the selected window, approved candidate set, and conflict inspection are covered. Pass unknown coverage when proof is missing. Use stable, approved provider identifiers and validate the asset/calendar mapping. A provider failure can be supplied as a classified exception from the existing provider interface.
4. Map each preloaded PriceBar plus its Provider and DataSource to `MilBar`, and each authorized corporate action and Provider to `MilAction`. Call `export_market_data(request, ...)` and serialize the returned model with `model_dump_json()`. The supplied adapter has no query, route, network client, filesystem writer, or execution sink. It is verified against the source models, including MIL's existing classified provider error type.
5. Start with a bounded authenticated fixture-file exchange. If delivered over HTTPS later, use a separate authenticated read-only route, explicit service identity, authorization on both ends, and payload and request-rate limits. Ensure logs contain safe reason codes and omit raw inputs, secrets, provider payloads, and account data. Verify checksum integrity using a trusted channel when passing files.

## Daniel consumer

Daniel consumes the JSON schema and semantic rules through `require_usable_bars` or an equivalent conforming implementation. The example takes a client-owned expected request, session schedule and decision timestamp. It rejects all non-VERIFIED data, mismatched scope, schedule contradictions, unexpected version, malformed payload, and synthetic data outside explicit fixture mode. Supply `source_policy` from trusted consumer configuration, independently of the wire content. Leave REAL eligibility empty until the provider, source UUID, producer and delivery path are qualified. The example application has no transport authenticator. At a later decision time, issue a new request with that new `as_of`. Daniel retains independent authority over analysis and execution.

## Risks and compatibility

- MIL retains source revision and checksum fields, yet source historical-vintage completeness and whether timestamps reflect actual provider acquisition remain unverified. A stored hash is not a wire signature.
- V1 requires actual daily exchange-close alignment and raw price semantics. Some historical MIL timestamps or provider-adjusted rows will need provenance review. Avoid rewriting the clock, substituting fixtures, or choosing a disputed source to obtain a passing status.
- Read-only integration needs owner approval of provider terms, redistribution, allowlists, and the service access boundary. The kit relies on Pydantic and jsonschema for its tested reference. Review resolved dependencies and MIL main's outstanding maintenance separately before wider use.
- The adapter inspects only approved, scoped rows. Any later loader needs authorization, a bounded stable snapshot, and tests for cross-workspace access and unavailable data. Currency and market-calendar scope should be expanded only in a later contract.
- A complete action ledger, split/total-return series, live freshness, PostgreSQL execution of an eventual loader, and deployed compatibility remain unverified.

## Rollback

For this delivery, discard the isolated package or close the review pull request. Keep the recovered ZIP and evidence for comparison. For a later integration, remove or disable the dedicated export and Daniel reader, retain already audited immutable payloads under the retention policy, and restore the previous read path or pause consumption. A failed acceptance check should halt ingestion at Daniel's boundary. The integration design requires no database schema rollback.
