# Source baseline and reconciliation

| Classification | Finding |
|---|---|
| VERIFIED | GitHub default branch `main` resolved to `26cfcd49a83a143f1f605058f731318aed76d3f7`. The peeled `v0.15.0` tag resolves to the same commit. |
| VERIFIED | The clean checkout was on `fix/v016-auth-forecast-regressions` at `823322ed49a13d737f155007be8005b288c99b1a`. GitHub exposed the same branch and PR #26 head. |
| VERIFIED | The recovery commit `dadd941` covers auth hydration, the research browser flow, and deterministic forecast-test timing. `823322e` adds dependency maintenance. The seven-file diff from `main` has no market-data model, provider, serializer, or calendar changes. |
| OBSERVED | No `AGENTS.md` or document named Project Truth appeared in the inspected checkout and workspace locations. Existing README, changelog, architecture notes, and temporal-truth implementation docs were the available project records. |
| UNKNOWN | The exact deployed v0.16 revision, other historical local files, and any Project Truth record outside this workspace. GitHub refs do not identify a deployment. |
| VERIFIED | The kit uses an archive of `main` and detached MIL model instances. Existing checkout, PR #26, and Daniel are outside the write surface. |

## What existed and what the kit adds

| Source path | Existing capability | Gap addressed by the kit |
|---|---|---|
| `packages/market_data/types.py` | Provider protocols, typed bars, action records, and provider error classifications | Convert safe provider classifications to stable wire issue codes. |
| `packages/market_data/quality.py` | Import-time symbol, OHLC, duplicate, session, and retrieval checks | Harden the output boundary against non-finite decimals, invalid clock order, unverifiable provenance, and as-of leakage. V1 sets explicit freshness and coverage semantics. |
| `packages/market_data/calendars.py` and `TradingSession` | Stored exchange sessions, open and close times, maintained XNYS calendar generation | Require exact close alignment and explicit calendar coverage. The caller validates the asset-to-calendar mapping. |
| `packages/market_data/ingestion.py`, `reconciliation.py`, and `packages/database/models.py` | Provider-bound stored bars, revisions and checksums, corporate actions, and recorded disagreements | Export only selected fields. Require a provider/source binding and compare eligible comparable rows. Accept unresolved conflict dates supplied by the scoped reader. |
| `apps/api/routers/assets.py`, `apps/api/schemas.py`, and `apps/api/serializers.py` | Paginated asset and price reads, existing JSON and price formats | The existing price response lacks the combined coverage, provider, revision, adjustment, and suitability guarantees required by this interface. Add a separate contract and projection without altering that endpoint. |
| `packages/world_data/temporal.py` and `docs/data/temporal-truth-implementation.md` | Temporal-eligibility conventions and UTC normalization | Apply conservative availability checks to daily market bars. The kit cannot reconstruct earlier revisions of rows that MIL no longer retains. |

The MIL demo seed uses weekdays and a fixed UTC event clock. It is useful for existing demos, and some seeded bars may fail this contract's exact exchange-close check. The supplied fixtures use an explicit exchange schedule.


## FIX-01 review baseline

The input ZIP was recovered and verified against
`55d77564b75cb39335433f470251189f31dfa54dcac41159ebb97ec1d37ab422`.
A dedicated review worktree starts at the exact `main` commit above. The package is under
`integrations/mil-daniel-market-data/`, outside the existing MIL application packages.
The prior recovery branch and PR #26 were not used as the base.
