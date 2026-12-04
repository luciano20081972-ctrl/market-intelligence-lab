# v0.16 production reconciliation

## Recovered identity and source scope

The qualified comparison base is `3e10f641e45d106a158bc4ae851de7c85e652046`. The observed source came from the operator's existing backend image `mil-api:0.16.0-adf00ee` and application directory. Its 323-file archive includes 90 frontend source files. All 59 postimages in the comparison patch match the archive. Neither the short image tag nor the recovered files establish original Git commit identity, original image build inputs, or exact deployed browser-bundle identity.

| Original revision | Exact recovered parent declaration | SHA-256 |
| --- | --- | --- |
| `f01600000001` | `("a015a0020001", "f01500000001")` | `0979cee1b6bdbbc3ef6501b7a736f182e88903415fd5bba6042f05eff3a9d5ba` |
| `f01700000001` | `"f01600000001"` | `5afa63d50bb79d4b07f7249905b1b9f8080116ce1be1e6b19760e9638a369c7b` |

Both historical migrations retain their exact bytes, including the redundant parent in the first one. The forward `f01800000001` revision enables PostgreSQL row-level security and removes direct Data API grants on the three recovered idea tables. It does not rewrite existing rows. Native authentication and the existing server-owned access model remain required. The reconciled source carries forward the idea, evidence, decision, backtest and simulated-order links. The qualified workbench, accessible reports, React Router 8.5.1, patched ws dependency, and authentication regressions remain in the candidate.

The archive and selected diff were reviewed for credentials, private keys, private endpoints, and personal identifiers. The archive's credential-shaped flag was an unchanged browser test fixture. The candidate flags are existing environment-template URLs and disposable test database fixtures. Raw extraction, patch, and runtime configuration values are kept outside this repository.

## Disposable verification

On the reviewed commit, run frozen frontend installation, type checking, Vitest coverage, build, security audits, Ruff and MyPy. Run both browser suites against temporary local services with provider network disabled. Use new PostgreSQL 18 databases named `mil_reconcile_fresh` and `mil_reconcile_provenance` on loopback. Set `MIL_RECOVERED_PG_TEST_DATABASE_URL` to the disposable cluster's `mil_test` database and run:

```sh
python -m pytest -m postgres tests/test_investor_idea_reconciliation.py
```

The fresh case upgrades through the single head and checks drift. The populated case upgrades to the actual historical revision, seeds synthetic data and native credentials, then upgrades to the head twice. It compares row digests and verifies authentication, workspace isolation, the provenance workflow and PostgreSQL direct-access denial. The production data itself remains outside this rehearsal.

## Owner-gated staging and eventual cutover

1. Pin the reviewed source SHA and tree, the resulting API and web image digests, and the sanitized configuration. Build the standard API recipe at `deploy/Dockerfile.production` and web recipe at `apps/web/Dockerfile` from a clean checkout. Use one unique release tag.
2. Verify current PostgreSQL 18 revision and native-auth mode in the approved staging scope. For the reconciled release use `MIL_EXPECTED_SCHEMA_REVISION=f01800000001`, `MIL_AUTH_MODE=native`, exact HTTPS origins and the existing safe secret references. Keep seeded demo data disabled.
3. Suspend writes and background work during the approved migration window. Take a verified PostgreSQL backup and matching raw object snapshot. Record checksums, revision, rollback destination, old image digests and configuration. Rehearse restore to disposable storage before approving cutover.
4. Use a single migration process with `alembic upgrade head`. The API container's normal entry point also runs this command, so avoid concurrent starts during migration. Verify `alembic current`, `alembic check`, the readiness CLI and the before/after preservation checks. Stop if the observed head, grants, constraints, or retained records differ from the verified plan.
5. Bring up the five existing roles in Compose: API, web, market-data worker, scheduler, and operations worker. Wait for API readiness and then check all service health, signed-in navigation, disabled unauthorized access, persisted idea history and worker heartbeats. Keep external providers and paper-order execution against live services outside this rehearsal.

If the previous image requires `f01700000001`, a tag swap alone does not establish compatibility with `f01800000001`. The rollback path is coordinated restoration of the verified pre-cutover database and raw-object snapshot with the prior pinned images and configuration. The forward security revision refuses downgrade. Use the existing backup and restore runbook for the owner-approved recovery window.
