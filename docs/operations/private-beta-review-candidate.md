# Private-beta review candidate

This runbook describes checks for a future approved staging or private-beta window. The review branch has no deployment change. Record the exact commit, tree, dependency inventories, image digest, Alembic revision and target environment in the owner-approved deployment record.

## Reproduce a local preview

Use a fresh worktree at the reviewed SHA with Python 3.12, Node satisfying the frontend lock and the checked-in pnpm version. Install the existing Python development and integration extras. Run `pnpm install --frozen-lockfile` in `apps/web`. Keep the worktree free of `.env` files.

```bash
mil_preview_dir=$(mktemp -d)
env -i PATH="$PATH" TZ=UTC CI=1 \
  MIL_SCHEDULER_ENABLED=false MIL_REFERENCE_NETWORK_ENABLED=false \
  MIL_RAW_OBJECT_STORE_ROOT="$mil_preview_dir/raw" MIL_BACKUP_ROOT="$mil_preview_dir/backups" \
  HTTP_PROXY=http://127.0.0.1:1 HTTPS_PROXY=http://127.0.0.1:1 NO_PROXY=127.0.0.1,localhost \
  python -m scripts.e2e
```

The launcher applies migrations to temporary SQLite, seeds synthetic data, and binds Vite to `127.0.0.1:5182` and API to `127.0.0.1:8012`. For the managed Corepack shim, explicitly pass its cache and pnpm store paths as in `run-browser.sh` in the evidence archive. Open Dashboard, Watchlists, Data sources or Operations on loopback. Keep the auth-disabled preview private and use only fixture data. Stop it with Ctrl+C. Run `python -m scripts.e2e_native_auth` for separate authentication verification using disposable credentials. Set `PLAYWRIGHT_CHROMIUM_EXECUTABLE` to an installed system Chromium if branded Chrome is unavailable.

## Stage only after owner approval

| Check | Evidence to collect |
| --- | --- |
| Release identity | Review SHA and tree, production image digest, audit and SBOM, expected app version, and deployment metadata from `/health/deployment`. Keep application and database revisions paired. |
| Configuration | Review the production template and secret references. Supply approved PostgreSQL and native-auth configuration, exact trusted hosts, origins, HTTPS endpoints, persistent raw and backup paths, and resource limits without putting secret values in the review record. |
| Service dependencies | Confirm API readiness before starting the web proxy, market-data worker, scheduler and operations worker. Record heartbeats and lease state. Enable provider jobs only within separate approved scope. Keep simulated and research workflows visible as such. |
| Health | Verify `/health/live`, `/health/ready`, `/health/dependencies` and the private-beta readiness command. Investigate any WARN or FAIL. Review stale sources, alerts, queue depth and backup state in the Operations Center. |
| Isolation | Use two disposable fixture workspaces with different roles to verify read/write boundaries. Check unauthorized, revoked and expired sessions, workspace-specific results, and per-workspace audit events. Never use brokerage accounts or real orders. |
| Backup and restore | Before a migration, create an approved PostgreSQL custom-format dump and raw-object snapshot. Record hashes, Alembic revision, counts, restore location and recovery targets. Restore to a disposable database and raw-object root. Compare critical counts, checksums and lineage before accepting the backup. |
| Migration | Inspect current and target Alembic heads on the disposable rehearsal. Confirm the PostgreSQL 17 staged upgrades and PostgreSQL 18 Phase-5 reconciliation where applicable. Check drift, repeated upgrade and preserved identity linkage. Never stamp an unknown schema. |
| Reversal | Record the last approved image and configuration plus application-to-schema compatibility. Revert the app to that image only if its supported schema matches. If uncertain, stop and use the independently rehearsed data restore under separate owner approval. |
| Post-start verification | Reconfirm exact image and schema, health, signed-in navigation, permission enforcement, provenance, alert rendering and backup restore evidence. Any provider qualification or live job is a separate decision. |

## Capacity inputs for future Proxmox planning

The repository Compose limits sum to 2.00 CPU of configured quotas and 1,760 MiB of app-service memory across API, two workers, scheduler and web. This excludes PostgreSQL, OS, host overhead, reverse proxy, raw storage and backup copies. Treat these limits as a planning baseline. A staging VM estimate of 4 vCPU and 8 GiB is a starting assumption for owner review, with separate database and retention sizing. Measure representative CPU, peak RSS, I/O, disk growth, worker backlog and restore duration before tuning any limit or selecting production capacity. No host capacity was inspected by this task.

See [private beta operations](private-beta.md), [backup and restore](backup-and-restore.md), [health checks](health-and-readiness.md) and [production configuration](production-configuration.md).
