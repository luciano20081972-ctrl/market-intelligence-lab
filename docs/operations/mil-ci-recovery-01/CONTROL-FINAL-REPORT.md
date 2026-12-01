# CONTROL FINAL REPORT — MIL-CI-RECOVERY-01

- **Repository** `luciano20081972-ctrl/market-intelligence-lab`
- **Base** `main` at `26cfcd49a83a143f1f605058f731318aed76d3f7`
- **Review branch** `control/mil-ci-recovery-01`
- **Implementation revision** The Git commit containing this report.

## Root causes and changes

The public Actions job list shows backend and supply-chain failures on PR #27 head `fc61bfa6d560bff87c4fd4289da23b0487540ec6`. Frontend, PostgreSQL 17, and PostgreSQL 18 reconciliation passed on that run. The public page requires sign-in for job logs. The Cloud proxy also denied the GitHub API. Local reproductions provide the diagnostic details. [Actions run](https://github.com/luciano20081972-ctrl/market-intelligence-lab/actions/runs/46564709662)

- **SQLAlchemy version regression.** A clean install on unchanged `main` resolved SQLAlchemy 2.1.9. MyPy 1.20.2 reported 12 errors in six files. In particular, the API's explicit `Select[tuple[DataManifest]]` annotation disagrees with the 2.1-inferred `Select[DataManifest]`. This gives downstream tuple typing errors in the world-data router. Four benchmark query-plan assignments also fail inference. Constraining SQLAlchemy to `>=2.0,<2.1` resolved 2.0.58 and made MyPy pass using the same tool and other dependency versions. `pyproject.toml` carries the compatibility constraint.
- **Frontend toolchain advisories.** Upgraded Vite, Vitest and its coverage companion within their existing patch lines. The workspace override brings transitive `source-map-js` to 1.2.2. Only the frontend manifest, workspace override, and lockfile carry these dependency changes. The nine findings and their post-change outcomes appear in [the dependency audit](DEPENDENCY-AUDIT.md).
- **Pre-existing clock-dependent test.** Once static checking passes, the backend suite runs a forecast test with an October 2 eligibility deadline. On unchanged `main`, the fixture received HTTP 409 with SQLAlchemy 2.0.58. The fixture now controls the router's UTC clock when locking, confirming the lock timestamp and evaluating the mature outcome. This is a test-only change in `tests/test_prospective_intelligence.py`. The endpoint continues to enforce its original deadline.

## Verification

- Backend coverage run returned **438 passed, 20 skipped, 0 failed**, with **83.82%** total coverage and **90%** for the targeted coverage gate. The SQLite run skipped 18 PostgreSQL cases and two live-provider cases.
- PostgreSQL 17 and 18 migration and drift checks passed. The two focused test selections returned 15 PostgreSQL 17 tests and two PostgreSQL 18 reconciliation tests passed. The separate cross-process native-auth test passed on each version.
- The frontend returned 92 passed in the normal and coverage runs. Frozen install, type-checking, coverage thresholds, and build passed.
- Full npm and high-severity audits, Python dependency audit, `pip check`, upstream policy validation, and license and SBOM generation passed. GitHub workflows and audit settings are unchanged.
- GitHub Actions for this review branch and production were outside the local test environment. See [verification commands](VERIFICATION.md) for exact checks and limitations.

## Compatibility and rollback

No runtime API, database schema, migration, GitHub workflow, or security threshold changes are included. The compatibility constraint is conservative until the SQLAlchemy 2.1 typing migration can be evaluated separately. Hosted CI, Node 22 behavior on its runner, and production remain separate verification. The frontend development graph may differ on future registry or lockfile refreshes.

This branch contains a review candidate. Closing its draft or reverting its scoped commit discards the repair without a database rollback. Reverting reintroduces the known dependency and test-timing failures. Preserve PR #27 as an independent review track.

## Next milestone

Run the draft's hosted checks after GitHub publication. Review the advisory and compatibility evidence before any release decision. Validate SQLAlchemy 2.1 separately before broadening the range. This repair gives no acceptance to the MIL–Daniel integration gates.
