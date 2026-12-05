# MIL private owner release

The package is a Control Protocol v1 review candidate. Review the exact commit, tree, migration revisions, and image IDs in `Release.json`. Independent reviewers record acceptance for those images in a private receipt. The owner separately approves a site and a change window. The launcher checks for both attestations. Keep the receipt and all site configuration outside the release directory.

## Validate and inspect from Windows

Use PowerShell 7.2 or newer and the existing OpenSSH alias for VM 100. Extract the bundle to a new directory. Replace example paths, the alias, and the Serve origin with private site values.

```powershell
pwsh -NoProfile -File .\Invoke-MILRelease.ps1
pwsh -NoProfile -File .\Invoke-MILRelease.ps1 -Mode Preflight -SshHost vm100
```

Validation checks the package manifest, and preflight only reads host state. Add `-OwnerOrigin 'https://<vm>.<tailnet>.ts.net:8443' -EdgeSocketPath '/var/lib/mil-owner/edge/web.sock'` when a proposed Serve route exists. Add `-Snapshot '/absolute/path/to/existing/recovery-checkpoint'` to check ciphertext hashes, recorded preservation/rehearsal fingerprints and prior image availability. Missing evidence produces an incomplete result. The preflight expects the native PostgreSQL 18 primary at `f01700000001`, observes five MIL containers, and reports storage. Use `-ExpectedRevision f01800000001` for post-cutover checks. An off-host, independently verified key and working restore remain separate acceptance items.

## Stage and independently accept

Place the exact extracted bundle at the reviewed remote path on a disposable Linux x86-64 Docker host. Provide Docker Compose 2.24.4 or newer, GnuPG, jq, and the PostgreSQL toolbox pinned by `Release.json`. The rehearsal uses temporary memory. Stage requires disabled host swap on the disposable host.

```powershell
pwsh -NoProfile -File .\Invoke-MILRelease.ps1 -Mode Stage -SshHost staging-alias -RemoteReleaseRoot /srv/mil/review
```

Stage uses generated fixtures on internal networks, publishes no ports, and uses a disposable recovery key. It encrypts PostgreSQL and raw-object backups, decrypts and restores into a network-isolated temporary PostgreSQL database, upgrades `f01700000001` to `f01800000001`, checks schema drift and row fingerprints, and rejects corrupted ciphertext. The staged application exercises the two Unix sockets, rejects an unauthorized owner claim, gives the approved fixture profile scoped access, and verifies scheduler, worker and operations activity. Staging does not contact a broker or activate real-provider data.

Have the independent evaluator exercise the accepted images in an approved private staging tailnet:

1. Open a deep research URL from the authorized Windows PC and physical iPhone. Confirm automatic recognition, preserved navigation and workspace selection, and the absence of password forms.
2. Use Tab and Enter to activate and deactivate Administrator mode. Confirm normal research, watchlist, idea and portfolio access outside the mode, and privileged controls through existing membership rules inside it. Refresh and verify elevation clears. Verify the portfolios remain simulation-only.
3. From a non-owner tailnet device and from outside the tailnet, check both the HTML route and the API route. Both must deny access. Repeat from the non-owner device with a client-supplied owner login header. Test the previous public MIL URL and check the API and web have no network listeners available to another container or Caddy.
4. Verify native-account and workspace authorization negatives, including disabled profile and existing role boundaries. Confirm keyboard focus, mobile reflow, readable light and dark controls, and the visible active/inactive admin state.
5. Rehearse rollback on separate disposable PostgreSQL 18 and raw-object targets. Record independent acceptance of the exact images before asking for an owner deployment window.

## Configure the approved host

Use private files based on `ops/host-profile.example.json` and `ops/acceptance.example.json`. Preserve the previous Compose file, its protected configuration, the old edge routing details and the five previous image IDs. On the approved production host, use root-owned mode 0700 for `/var/lib/mil-owner` and two child directories named `api` and `edge` of mode 0700 owned by UID and GID 10001. The host operator must have authorized access to Docker and this private path. Other services and users must have no access to the sockets.

Configure **private Tailscale Serve** on the chosen HTTPS port, restricted to the owner's user or approved devices by the tailnet grant. Use an installed version with Unix HTTP targets (verified in the Tailscale v1.94 source). After separate permission for infrastructure configuration, have the host operator point the single root handler at:

```bash
sudo tailscale serve --bg --https=8443 unix:/var/lib/mil-owner/edge/web.sock
```

Ensure the approved endpoint has Funnel disabled. Serve sets the owner identity headers and strips matching client-supplied names. The private socket is the trust boundary. Keep the app off public Caddy and Funnel routes. Caddy can continue serving unrelated workloads. Review prior MIL routes so that public requests to the old MIL endpoint fail closed and record how to restore the former routing if rollback is approved.

Set `MIL_OWNER_API_SOCKET_DIR` and `MIL_OWNER_EDGE_SOCKET_DIR` in the release Compose interpolation file alongside the image tag and existing secret/raw/backup file references. In the protected application environment set:

- `MIL_AUTH_MODE=tailnet-owner`, `MIL_ENVIRONMENT=production`, `MIL_SEED_DEMO_DATA=false`, `MIL_EXPECTED_SCHEMA_REVISION=f01800000001`, and `MIL_GIT_SHA` from the release manifest.
- The owner's exact Tailscale login as `MIL_TAILNET_OWNER_LOGIN` and the confirmed, enabled **existing** MIL profile UUID as `MIL_TAILNET_OWNER_USER_ID`. Verify the historical data and workspace ownership against that UUID. The application never creates a profile or links by email.
- Preserve existing database, raw and backup mounts and scheduling decisions. Set the trusted hosts and exact HTTPS origin as shown below.

### Tailscale Serve over Unix sockets

For an approved endpoint at `https://mil.example.ts.net:8443`, set the following in the protected application environment file and replace `mil.example.ts.net` with the site's Tailscale hostname.

```dotenv
MIL_TRUSTED_HOSTS=["mil.example.ts.net","localhost","mil-internal"]
MIL_AUTH_ALLOWED_ORIGINS=["https://mil.example.ts.net:8443"]
MIL_CORS_ORIGINS=["https://mil.example.ts.net:8443"]
```

Tailscale Serve 1.104.7 terminates HTTPS and sends `Host: localhost` on the Unix HTTP hop. It sends the external authority in `X-Forwarded-Host`. Nginx forwards the request host to the API, so the trusted-host list needs the explicit `localhost` entry. Keep `mil-internal` for the API readiness probe and the port in the exact external origin. The API checks the owner identity and uses the request's `Origin` for writes. Forwarded host headers cannot supply either one. [Tailscale Serve 1.104.7 source](https://github.com/tailscale/tailscale/blob/cbc74fe48ef1b1649f69a4d9a602319427e25102/ipn/ipnlocal/serve.go#L1006-L1013)

Apply this configuration to an approved staging site using the existing owner images. On port 8443, open a research deep link and activate and revoke administrator mode from the authorized device. Confirm that requests from an unauthorized device are denied. The compatibility correction only changes site configuration and can be reviewed directly from this guide.

Administrator mode applies the existing roles for up to ten minutes. One grant is active across the installation. A new grant cancels the previous one. Changing the mode never assigns workspace membership or expands a viewer's permissions. The API uses one worker and listens only on the private Unix socket. The web container has no external network interface. The owner profile, native credentials, and existing sessions remain in the database for recovery. Owner mode accepts the Tailscale identity on each request and has no password or bearer-token fallback.

### Directly created staging containers

Use `Invoke-MILStaging.ps1` from a PowerShell 7.2+ device enrolled as the approved staging owner. Place the matching `ops/staging-operator.py` on the existing staging host, under the reviewed operator folder. The launcher verifies the remote script hash against its reviewed local copy. This tool uses the qualified images already on the host. It does not need the image archive or the production launcher.

Fill in [the staging profile](ops/staging-host-profile.example.json) outside the release folder. Protect it with mode 0600 and ownership by the SSH operator. The template shows the direct `control-mil-stage-*` layout. Confirm all four names against the staging inventory and substitute the exact names, full `sha256:` image IDs, application Git SHAs, and stable socket directories. The API must already declare `MIL_ENVIRONMENT=staging`, private owner mode and revision `f01800000001`. Candidate image labels must identify the approved application SHA, which can differ from the operator-tooling commit. The plan checks that the existing private Tailscale Serve root is the only route to the edge socket and that Funnel is disabled there. A site with a different container or network layout requires a reviewed profile before proceeding.

From the enrolled device, run the read-only plan first. For a separately approved cutover, use the same entry point with the exact application SHA and owner reference.

```powershell
$Staging = @{
    SshHost = 'existing-staging-alias'
    RemoteReleaseRoot = '/srv/mil/review'
    Profile = '/var/lib/mil-staging/operator/profile.json'
    StagingOrigin = 'https://mil-staging.example.ts.net:8443'
}
.\Invoke-MILStaging.ps1 @Staging
.\Invoke-MILStaging.ps1 @Staging -Mode Apply -ApprovedCommit $ApprovedApplicationSha -ApprovalRef $OwnerApprovalRef
```

Keep the existing staging rollback checkpoint. If candidates are absent, Apply prepares them from the verified previous container configuration using the approved loaded image IDs. It refuses mismatched pre-existing candidates before stopping the previous pair. It keeps the previous containers for recovery, checks local mounts and readiness, then checks HTTPS from the enrolled device. HTTPS health must report `status=healthy` and `database=healthy`. The deployment endpoint must identify the pinned `git_sha`, `alembic_revision` and staging environment. Requests use ordinary Tailscale authentication and send no identity headers, cookies or tokens.

Failure diagnostics include a stable reason and bounded Docker state and probe metadata. Environmental errors can include a startup deadline, mount mismatch, an unauthorized device, bad JSON, a mismatched release or an unavailable verifier. The operator restores the saved pair on a failed cutover and reports local recovery and external confirmation separately. A missing acknowledgment or an interrupted client triggers the same recovery when the remote transaction can continue. If the remote process was forcibly terminated, inspect `Plan` first. Apply reuses verified stopped candidates, verifies an already-running candidate, or restores an interrupted pair without automatically attempting another cutover. Treat any unverified rollback as an open staging incident.

#### Recover from the previous release's HTML health response

Start with the ordinary Plan. If the active previous pair is locally ready but its authorized `/health` returns the known MIL website shell, repeat the read-only plan with the explicit compatibility flag:

```powershell
.\Invoke-MILStaging.ps1 @Staging -Mode Plan -LegacyPreviousHealth
```

Review the displayed names and pinned image IDs. The legacy plan requires local socket and API readiness and authenticated deployment JSON with the previous SHA, staging environment, and revision `f01800000001`. It recognizes the MIL shell only on the previous release's `/health`. Authentication failures, generic HTML, bad deployment JSON, and identity mismatches block the cutover. The plan displays `legacy_previous_health` as degraded external health.

After separate owner approval of the application SHA and the degraded fallback, use the same flag with `-Mode Apply`, `-ApprovedCommit`, and `-ApprovalRef`. The candidate still needs both normal JSON responses. If the candidate fails, the operator restores the previous pair and repeats its local and external checks. `rollback_legacy_degraded` means the previous pair is locally ready and its external deployment identity matched. External `/health` still fails the JSON contract, and Apply exits unsuccessfully. Leave that incident open until an approved compatible pair passes the ordinary Plan.

### Replace the ingress pair on an existing Compose-managed staging site

Keep both socket directories at fixed host paths outside versioned release directories. Preserve the directories themselves while the containers are running. Docker bind mounts retain their original directory inode if a host path is renamed and replaced. A healthy replacement API can then listen in a different directory from the one Nginx still sees. Web readiness now requires an anonymous request through Nginx to reach the API and return 401. The release check compares the actual mount identities.

For an approved staging site already at `f01800000001`, first retain the staging rollback checkpoint and confirm the approved image IDs are already loaded. Set the PowerShell variables below to the existing staging SSH alias, Compose project, environment file and Compose paths. Use the corrected owner overlay and preserve the site override, if one exists.

```powershell
ssh -o BatchMode=yes -o StrictHostKeyChecking=yes -- $StagingSshHost "docker compose --project-name $StagingProject --env-file $StagingComposeEnv -f $StagingBaseCompose -f $FixedOwnerOverlay -f $StagingSiteOverlay up -d --no-deps --no-build --pull never --force-recreate --wait --wait-timeout 240 api web"
```

Omit the final `-f` pair if the site has no override. From the enrolled staging device, confirm that `/health` returns healthy JSON, `/health/deployment` returns the expected loaded release identity and revision, and anonymous access is rejected. On failure, use the recorded staging rollback procedure. Record the host and both containers' device and inode for the API socket directory alongside API and web timestamps. Paired replacement keeps the existing staging database and uses the loaded image pair.

## Backup, rehearsed upgrade and approved deployment

Set a GnuPG AES256 recovery passphrase outside the source, raw data and snapshots. The operator-owned regular file must be mode 0600 and contain a high-entropy key generated and escrowed through the approved private process. Verify the recovery key is available to the recovery operator independently. Do not paste it into GitHub, chat or a PowerShell command.

Confirm no host swap on the approved server during rehearsal, enough available memory for at least twice the database size plus 512 MiB, and enough backup disk for at least the database plus raw object storage and headroom. The runner refuses to quiesce writers when these checks fail. Use the owner-approved host procedure to pause writers outside the five MIL containers. Keep the prior protected Compose and database files available.

Only after independent acceptance and the separate owner change-window approval, invoke:

```powershell
pwsh -NoProfile -File .\Invoke-MILRelease.ps1 -Mode Deploy -SshHost vm100 -RemoteReleaseRoot /srv/mil/release -Profile /srv/mil/private/owner-profile.json -ApprovedCommit '<exact commit from Release.json>' -ApprovalRef '<owner-approved change ID>'
```

The launcher validates images and configuration, then quiesces the five roles. PostgreSQL and raw files stream directly into AES256 ciphertext. The launcher compares fingerprints after decrypting into memory-only PostgreSQL, then migrates the restored copy to `f01800000001` and checks the retained rows before upgrading the primary. The rehearsal uses an isolated PostgreSQL role to qualify schema and data. It does not impersonate production database grants. Record the protected backup location, checksum, prior images and migration result. Verify native-account data retention, tailnet recognition, research, ideas and provenance, scheduled jobs, and the private route on both devices after the approved switch.

## Rollback

Stop on a failed or unexpected migration, backup, fingerprint, permission or health check. A failure after the old roles stop leaves the affected writers paused. Preserve the checkpoint and any failed database for diagnosis.

With separate authorization, prepare an empty PostgreSQL 18 recovery database with a different name and a disjoint raw-object directory. Use the verified encrypted checkpoint and the pinned previous images. The runner verifies the recorded old revision and the previously recorded image IDs, validates ciphertext before restoration, restores or compares the separate targets, and then activates the previous roles. Restore the previous approved edge routing through its change record. Never attach the old image to the migrated database or stamp or downgrade `f01800000001`.

```powershell
pwsh -NoProfile -File .\Invoke-MILRelease.ps1 -Mode Rollback -SshHost vm100 -RemoteReleaseRoot /srv/mil/release -Profile /srv/mil/private/owner-profile.json -Snapshot /srv/mil/backups/<checkpoint> -ApprovedCommit '<exact commit from Release.json>' -ApprovalRef '<separate rollback approval ID>'
```

[Tailscale private Serve and trusted identity header implementation](https://github.com/tailscale/tailscale/blob/v1.94.0/ipn/ipnlocal/serve.go)
