# Professional UX R1 verification

Validate the exact worktree before testing. For a before/after comparison, use detached worktrees at the PR #30 base and UX head. Keep each run independent and use the same package lock, Python requirements, browser, locale, timezone, and fixture seed. Record the base/head commit and tree IDs.

## Local checks

From the repository root with Python 3.12 and the project environment active:

```bash
python -m pip install -e '.[dev,postgres,integrations]'
ruff check .
mypy apps packages scripts
pytest --cov=apps --cov=packages --cov-report=term-missing
pip check
pip-audit --skip-editable
```

Use the existing PostgreSQL workflows or explicitly disposable PostgreSQL 17 and 18 databases. Apply Alembic cleanly, run the PG17 tests and the PG18 fixture reconciliation and drift checks, and preserve the dedicated native-auth database tests. Production connections and live-provider opt-ins are outside this QA flow.

From `apps/web` using Node 22 or newer and the package-manager version in the manifest:

```bash
pnpm install --frozen-lockfile
pnpm run typecheck
pnpm test
pnpm exec vitest run --coverage
pnpm run build
pnpm audit --audit-level high
pnpm exec playwright test
```

The checked-in Playwright config runs the canonical seeded SQLite harness. Run `e2e/professional-ux.spec.ts`, `e2e/research-workflow.spec.ts`, and `e2e/usability-navigation.spec.ts` for focused verification. The UX spec covers skip link, focus and disclosure Escape, deep-link authorization, asset bookmark/history and chart table, deliberately aborted requests, retry and empty results, failed screening responses, and simulation-only UI. The existing research spec covers direct candidate navigation, reload and Back/Forward.

## Visual and accessibility method

Capture Dashboard, Asset Explorer, AAPL detail, and Research Funnel after their fixture data has loaded. Run the same deterministic screening fixture on each revision. Use Chromium at 320, 390, 768, 1280, and 1440 CSS pixels. Capture before/after at 390 and 1440 in a dark media preference, plus a light candidate sample. Check document width independently of the intentionally scrollable navigation and data tables. Repeat with 200% root font-size as a text-resize exercise and reduced-motion preference.

Use axe-core in a temporary tools directory for WCAG 2.x A and AA tagged checks. Do not change application dependencies for the scanner. Record rule IDs, impacted nodes, and incomplete checks. Measure specified color-token pairs and inspect keyboard focus, graphic cues, and text alternatives manually. Chromium viewport emulation establishes evidence for this engine. Screen-reader flows, real-device Safari/VoiceOver, physical zoom, and screens outside the representative routes need separate review. Automated findings do not confer WCAG conformance.

Capture performance with the same Chromium, locale, viewport and Vite dev server on both worktrees. Warm the server, load Overview in five fresh browser contexts, and record elapsed time until the dashboard status is visible and navigation DOMContentLoaded. Include median and raw measures, compare build asset gzip sums, and state ambient load and sample-size caveats. Times in the fixture stack indicate local UX performance.

## Local preview

With the project environment active and frozen frontend dependencies installed, run `python -m scripts.e2e` from the repository root. Use a clean worktree without `.env` files and set `MIL_SCHEDULER_ENABLED=false` and `MIL_REFERENCE_NETWORK_ENABLED=false`. It starts loopback frontend `127.0.0.1:5182`, API `127.0.0.1:8012`, and a disposable seeded SQLite database. Keep the preview on loopback. For the managed Cloud reproduction, the evidence runner scrubs inherited variables and routes outbound HTTP(S) to a closed loopback port while permitting the fixture API. Use synthetic fixtures and omit any provider settings. Stop with Ctrl+C.

## Review and rollback

Review this branch against PR #30 while the security patch is pending. Once accepted independently and included in main, retarget the UX review and recheck the exact head and the tested merge-ref tree. Revert only the UX commit to restore the baseline presentation and keep React Router 8.5.1. Review branch and deployment decisions remain separate owner actions.
