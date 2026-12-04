# MIL functional qualification

## Source and scope

The review branch starts from [draft PR #35](https://github.com/luciano20081972-ctrl/market-intelligence-lab/pull/35) at `4795569cb7a18695ccfbe825f180873486e60e8d` (tree `2243a4a204c95002ec70ba9b6a155c54f48c570b`). The underlying `main` baseline was `d49c2a73eae441c76f82147a8b991152c5eb41c7`. The qualification PR targets the PR #35 review branch, so its incremental diff is reviewable independently. The PR checks identify the candidate commit and whether a workflow tested the head or the GitHub merge tree.

- [Route matrix](routes.md) classifies every declared user and administration route and states what was observed.
- [Controls inventory](controls.csv) indexes interactive source controls and named navigation entries, including conditionally rendered and shared controls. Repeated rows from runtime collections are represented by their source expression. Source-only interactions remain partially qualified.
- [API inventory](api.csv) records registered methods, path templates, frontend bindings where applicable, and handler locations. It includes conditional owner routes and explicitly lists the FastAPI development documentation routes. Registration does not establish external reachability or permission to call a route.
- [Data readiness and Research Desk proposal](data-readiness.md) documents provider gaps, intake order, source rights checks and the existing routes proposed for Research Desk and Administration.

The inventories cover the checked-in application. Generated browser affordances from input state, browser-native options, external link destinations, and proprietary provider availability require separate testing. Grouped route evidence does not qualify each button or every possible permission/data combination.

## Reproduced defects and permanent checks

| Defect | Baseline observation | Correction and regression |
| --- | --- | --- |
| Dashboard and System Status fail with invalid JSON in owner mode | At the actual Unix-socket Nginx listener, authenticated `GET /health` returned `200 text/html` beginning `<!doctype html>`. `GET /status` also correctly returned the SPA. `GET /api/v1/system/info` and identity returned JSON. Nginx forwarded `/api/*` and `/health/deployment` and fell through to the SPA for `/health`. Both pages share `api.health()`. | The owner proxy forwards the exact health path and preserves existing identity and origin checks. The release rehearsal requires JSON and authenticated access on that path, and an HTML shell on `/status`. Frontend tests feed a bad response and then a healthy response to both pages and verify the retry. |
| SEC list failure looks like an empty collection | A stubbed `503` displayed “No filings loaded” and offered no retry. The new browser regression failed on the original view. | Separate loading, error with retry, empty and populated states. A genuine empty response is demonstrated after retry. |
| Rejected SEC fixture import looks like an inert button | A stubbed `403` produced no visible failure. The new browser regression failed on the original view. | Display the rejected request as an alert and retain the success announcement only for successful completion. The permission logic and import data are unchanged. |

The initial hosted runs exposed a dependency regression that the already installed local environment did not have. A fresh resolver installed FastAPI 0.165.1 and OpenTelemetry API 1.46.0. FastAPI passed logger version and schema URL positionally and OpenTelemetry 1.46 requires keyword arguments, so the ASGI call failed before handling application requests. The same combination reproduced the HTTP failure in the clean browser stack and failed the populated PostgreSQL 18 test when it reached the native login request. The fresh-database migration itself succeeded. The manifest keeps FastAPI and constrains only OpenTelemetry API to the compatible 1.44–1.45 range. Recheck the upper bound when FastAPI adapts to the updated logging signature. [FastAPI release](https://pypi.org/project/fastapi/0.165.1/) · [OpenTelemetry API release](https://pypi.org/project/opentelemetry-api/1.46.0/)

The candidate retains the existing Nginx image pins, trusted hosts, allowed origins, owner grants, native authentication, migration graph, PostgreSQL schema and backup/restore procedures. It can be reviewed using disposable databases without live credentials or provider calls.

## Workflow evidence

| Workflow | Observable assertions | Remaining evidence |
| --- | --- | --- |
| Watchlists, market research and ideas | Creation, search and add, workspace isolation, persisted idea and decision, source labels, browser history and retries. | Full mixed-permission physical browser exercise and authoritative market coverage. |
| SEC, company activity and drivers | Fixture import/read, filing detail, document identity/normalization and corporate action validation in backend tests, tested driver/evidence selection and error-state regressions. | Current filings feed, licensing, complete corporate-action history and browser row-level holdings acceptance. |
| Research Funnel, candidates and experiments | Reference phase progression, decision reasons, persisted candidate deep link including history/reload, point-in-time lineage, walk-forward folds and rejected promotion. | Live input provenance and eligibility; Scenario Comparison has a heading and instructional text but lacks the comparison workflow. |
| Strategy Lab and paper results | Imported synthetic backtest, manifest and leakage report; portfolio creation, preview, simulated fill and performance/risk API tests. | Independent licensed input and benchmark coverage; Paper Lab API failures require further UI treatment. |
| Imports, providers and provenance | Synthetic import preview, job persistence through reload and worker completion; provider degradation message, permission tests, quality and provenance tests. | Actual provider terms, transport, quota, full historical coverage and cross-provider reconciliation. |
| Confidence, calibration and outcomes | Confidence is not an event probability, sample-size and population-separation assertions, early-outcome rejection and preview-only paper plan. | Mature prospective observations sufficient to draw conclusions. |
| Administration, operations and recovery | Retries, empty states, admin elevation and revocation, permissions, isolated worker/schedule runs, and disposable encrypted restore rehearsal. | Physical staging on the owner’s approved equipment. |

## Reproduce in disposable development

Use the same Python and Node/pnpm setup as [CI](../../.github/workflows/ci.yml). Use a throwaway checkout and unset any production environment overrides. Keep `MIL_REFERENCE_NETWORK_ENABLED=false`, `MIL_SCHEDULER_ENABLED=false` for the standalone tests and browser suite. Set `MIL_RAW_OBJECT_STORE_ROOT` and `MIL_BACKUP_ROOT` to separate scratch directories. The owner rehearsal has its own local fixture scheduler and database.

| Check | Command or workflow |
| --- | --- |
| Backend static checks and isolated SQLite tests | `ruff check .`, `mypy apps packages scripts`, `pytest -q -rs` |
| Frontend install, types, unit, build and audit, from `apps/web` | `pnpm install --frozen-lockfile`, `pnpm run typecheck`, `pnpm exec vitest run`, `pnpm run build`, `pnpm audit --audit-level high` |
| Standard browser, from `apps/web` | `pnpm exec playwright install chromium`, then `pnpm exec playwright test --reporter=line` |
| Native authentication browser, from root | `python -m scripts.e2e_native_auth` with `PLAYWRIGHT_CHROMIUM_EXECUTABLE` set to the installed Chromium binary when needed |
| Owner-mode browser, from `apps/web` | `pnpm exec playwright test --config playwright.owner.config.ts --reporter=line` with the pinned axe script from the [owner workflow](../../.github/workflows/mil-private-owner.yml) |
| Owner ingress and recovery, on a disposable Linux Docker daemon | `bash deploy/private-owner/assemble.sh "$SCRATCH/mil-owner-bundle"`, then `bash "$SCRATCH/mil-owner-bundle/ops/run.sh" stage` |
| PostgreSQL 17, PostgreSQL 18 and Python dependency audit | Use the explicitly disposable services and commands in [CI](../../.github/workflows/ci.yml), including native migrations and the `f017` preservation test. |

The browser stack migrates and seeds its own disposable SQLite database. The paper paths are internal MIL simulations. No external data adapter calls are needed for the coverage above. CI uses its configured software registries for installation and vulnerability metadata.

## Owner acceptance, pending

Use an independently reviewed candidate and an approved isolated staging copy. Take the following observations from the actual desktop and iPhone over the approved tailnet origin.

1. Open the Dashboard, System Status and a saved candidate URL. Record displayed status, data freshness and whether direct navigation, reload and browser history work.
2. Verify the enrolled owner can open the workbench and an unauthorized identity cannot. On a disposable workspace, enter administrator mode, check that privileged controls appear, exit the mode and confirm the previous grant cannot write.
3. Create a staging watchlist and thesis, reload both, then run the reference screening, follow the result evidence and test an imported synthetic backtest. Confirm source, timestamp, sample size and synthetic labels.
4. Open Operations and verify service and scheduler status, inspect data-source failures and confirm errors are distinguishable from empty data. Test a simulated order only against the staging fixture. Confirm the portfolio ledger and paper-only label after reload.
5. Record exact candidate SHA, browser/device and observed results. Leave actual data coverage, optional engine activation and untested controls pending as listed in the matrix.

For source rollback, close or revert only the qualification branch changes while retaining PR #35 as the release baseline. This increment has no schema migration and requires no data downgrade. A future rollback of a deployed release is governed by the existing [private-owner recovery procedure](../../deploy/private-owner/START-HERE.md).
