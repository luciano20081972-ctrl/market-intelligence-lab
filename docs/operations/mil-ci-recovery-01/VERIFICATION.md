# Reproducing MIL CI recovery

Use the pinned `main` baseline for the first run and the review commit for the second. Runtime checks here use disposable local database servers or fresh SQLite files. Keep production variables and provider settings outside the verification shell.

## Baseline and repaired typing

Python 3.12.14 and MyPy 1.20.2 were used for both runs. The clean baseline built the same extras as verification, including the optional PostgreSQL driver.

```bash
python -m venv /path/to/scratch/venv
. /path/to/scratch/venv/bin/activate
python -m pip install --upgrade pip
python -m pip install -e '.[dev,postgres,integrations]'
python -c 'import sqlalchemy; print(sqlalchemy.__version__)'
python -m mypy --no-incremental apps packages scripts
```

The unchanged baseline resolved SQLAlchemy 2.1.9. The diagnosis covered these six paths.

| File | MyPy errors |
|---|---:|
| `apps/api/import_visibility.py` | 1 |
| `apps/api/routers/world_data.py` | 7 |
| `scripts/benchmark_economic_graph.py` | 1 |
| `scripts/benchmark_feature_store.py` | 1 |
| `scripts/benchmark_hypothesis_research.py` | 1 |
| `scripts/benchmark_research_intelligence.py` | 1 |

Reinstalling the review version in the same disposable environment selected SQLAlchemy 2.0.58 and added its greenlet dependency. MyPy then returned **Success: no issues found in 179 source files**. Ruff passed using the checked-in configuration.

```bash
python -m pip check
ruff check --no-cache .
python -m mypy --no-incremental apps packages scripts
```

For the forecast reproduction on unmodified source with SQLAlchemy 2.0.58, run only `tests/test_prospective_intelligence.py::test_protected_forecast_api_freezes_observes_and_scores` in the safe SQLite environment below. The baseline returned HTTP 409 at the successful-lock assertion. The corrected test controls the fixture clock.

## Backend and SQLite migration

Use `ci_venv` for the scratch virtual environment and set `ci_scratch` to a fresh directory. The environment below clears other variables and uses a loopback sink for external provider HTTP requests.

```bash
env -i PATH="$ci_venv/bin:$PATH" LANG=C.UTF-8 MIL_ENVIRONMENT=test \
  MIL_DATABASE_URL="sqlite:///$ci_scratch/backend-test.db" \
  MIL_SCHEDULER_ENABLED=false MIL_REFERENCE_NETWORK_ENABLED=false \
  MIL_RAW_OBJECT_STORE_ROOT="$ci_scratch/raw" MIL_BACKUP_ROOT="$ci_scratch/backups" \
  COVERAGE_FILE="$ci_scratch/.coverage" \
  HTTP_PROXY=http://127.0.0.1:1 HTTPS_PROXY=http://127.0.0.1:1 ALL_PROXY=http://127.0.0.1:1 \
  bash -c 'set -e; pytest --cov=apps --cov=packages --cov-report=term-missing --basetemp "$1/pytest";
    coverage report --include="packages/auth/*,packages/security/*,packages/backtesting/engine.py,packages/paper_trading/*,packages/market_data/quality.py" --fail-under=80;
    coverage xml -o "$1/coverage.xml"' -- "$ci_scratch"

MIL_ENVIRONMENT=test MIL_DATABASE_URL="sqlite:///$ci_scratch/migration.db" alembic upgrade head
MIL_ENVIRONMENT=test MIL_DATABASE_URL="sqlite:///$ci_scratch/migration.db" alembic check
```

The backend run collected 458 tests and returned **438 passed, 20 skipped, 0 failed** in
10m 35s. The 18 PostgreSQL cases and two opt-in live cases skipped in SQLite.
Overall coverage was **83.82%** against the 75% gate. Targeted coverage was **90%**
against the 80% gate. Coverage XML generation, clean SQLite migration, and drift check passed.

## PostgreSQL compatibility samples

Used disposable loopback containers from the repository CI image families with ephemeral credentials and databases. Both applied the head revision twice and passed `alembic check`.

- PostgreSQL 17.12, after the same staged revisions as CI, returned **15 passed** for `pytest -q -m postgres tests/test_postgresql.py`.
- PostgreSQL 18.4 ran `alembic upgrade 3b2f6c7d8e90`, `python -m scripts.seed_phase5_reconciliation_fixture`, the before/after reconciliation snapshot commands from CI, and returned **2 passed** for `pytest -q -m postgres tests/test_phase5_reconciliation.py`.

On each major version, the separate native-auth check also passed. The command was
`pytest -q -m postgres tests/test_native_auth_migration.py` with
`MIL_NATIVE_AUTH_TEST_DATABASE_URL` pointing to a fresh disposable `mil_auth02_ci` database on the
loopback container. One native-auth test passed on each version. The PostgreSQL benchmark jobs
were outside this local run.

## Frontend and supply chain

Pnpm 11.9.0 used the checked-in package-manager pin and Node 24.22.1 was supplied by the cloud workspace. The hosted runner uses Node 22.

```bash
cd apps/web
CI=1 pnpm install --frozen-lockfile
pnpm run typecheck
pnpm test
pnpm exec vitest run --coverage
pnpm run build
pnpm audit --json
pnpm audit --audit-level high
pnpm licenses list --json
```

The repaired frontend returned **92 passed** in both test runs. Type-checking, Vite build, and coverage thresholds passed. Both audits reported zero findings. The baseline `pnpm audit --prod --json` reported zero findings. Browser E2E was not part of this CI workflow.

The Python checks below passed. The Python audit excludes the project editable distribution per CI, and the dependency audit reported zero known findings. An explicit writable cache path resolved a local cache-directory permission issue.

```bash
python scripts/validate_upstream.py
pip-audit --skip-editable
cyclonedx-py environment --output-format JSON --output-file /path/to/scratch/backend-sbom.json
pip-licenses --format=json --output-file=/path/to/scratch/python-licenses.json
```

The backend SBOM and Python and npm license reports were generated in scratch. This review tracks the sanitized results and commands.
