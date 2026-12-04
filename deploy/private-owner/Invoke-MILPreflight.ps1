#Requires -Version 7.2
[CmdletBinding()]
param(
    [Parameter(Mandatory)]
    [ValidatePattern('^(?:[A-Za-z0-9_][A-Za-z0-9_.-]*@)?[A-Za-z0-9][A-Za-z0-9_.-]{0,253}$')]
    [string]$SshTarget,
    [ValidatePattern('^/[A-Za-z0-9_./-]+$')]
    [string]$SnapshotDir,
    [ValidateSet('f01700000001', 'f01800000001')]
    [string]$ExpectedRevision = 'f01700000001',
    [ValidatePattern('^https://(?:[a-z0-9-]+\.)+ts\.net(?::[0-9]{1,5})?$')]
    [string]$OwnerOrigin,
    [ValidatePattern('^/[A-Za-z0-9_./-]+/web\.sock$')]
    [string]$EdgeSocketPath
)
$ErrorActionPreference = 'Stop'
$remote = @'
set -uo pipefail
expected=$1
snapshot=$2
owner_origin=$3
edge_socket=$4
result=0
incomplete() { printf 'INCOMPLETE %s\n' "$1" >&2; result=2; }
unset DOCKER_HOST DOCKER_CONTEXT DOCKER_TLS DOCKER_TLS_VERIFY DOCKER_CERT_PATH
docker_host() { docker --host=unix:///var/run/docker.sock "$@"; }
if ! docker_root=$(docker_host info --format '{{.DockerRootDir}}'); then
  printf 'Cannot inspect the existing local Docker daemon.\n' >&2
  exit 2
fi
printf 'Host %s\n' "$(hostname)"
printf '\nMIL containers, images, states, health, and networks\n'
for role in mil-api mil-web mil-worker mil-scheduler mil-operations-worker; do
  if ! docker_host inspect --type container --format '{{.Name}} {{.Config.Image}} {{.Image}} {{.State.Status}} {{if .State.Health}}{{.State.Health.Status}}{{else}}health-unconfigured{{end}} {{range $network, $config := .NetworkSettings.Networks}}{{$network}} {{end}}' "$role"; then
    incomplete "Service $role could not be inspected"
  elif ! [[ "$(docker_host inspect --type container --format '{{if .State.Health}}{{.State.Health.Status}}{{else}}unconfigured{{end}}' "$role")" == healthy ]]; then
    incomplete "Service $role is missing a passing health check"
  fi
done
printf '\nPrivate proxy service status\n'
if command -v systemctl >/dev/null; then
  for service in caddy tailscaled; do
    printf '%s ' "$service"
    systemctl is-active "$service" || true
  done
fi
if [[ "$owner_origin" != '-' ]]; then
  hostport=${owner_origin#https://}
  [[ "$hostport" == *:* ]] || hostport="$hostport:443"
  if ! command -v tailscale >/dev/null || ! command -v jq >/dev/null ||
     ! tailscale serve status --json | jq -e --arg hp "$hostport" --arg target "unix:$edge_socket" '
       .AllowFunnel[$hp] != true and .Web[$hp].Handlers["/"].Proxy==$target and
       (.Web[$hp].Handlers|keys==["/"]) and
       ([.Web|to_entries[]|select(any(.value.Handlers[]; .Proxy==$target))|.key] == [$hp])' >/dev/null; then
    incomplete 'The owner origin does not point exclusively to the private Tailscale Serve socket'
  else
    printf 'Private Tailscale Serve configuration matches the requested socket\n'
  fi
else
  incomplete 'The proposed Tailscale Serve origin and socket were not supplied'
fi

if [[ "$expected" == f01800000001 ]]; then
  if [[ "$(docker_host inspect --format '{{.HostConfig.NetworkMode}}' mil-web)" != none ]] ||
     [[ "$(docker_host inspect --format '{{len .NetworkSettings.Networks}}' mil-api)" != 1 ]] ||
     [[ -n "$(docker_host port mil-api)" || -n "$(docker_host port mil-web)" ]]; then
    incomplete 'The owner web/API isolation differs from the private deployment'
  fi
fi

printf '\nMemory available for the isolated recovery rehearsal\n'
awk '$1 == "MemAvailable:" { print $1, $2, $3 }' /proc/meminfo
if [[ ! -r /proc/swaps || "$(wc -l < /proc/swaps)" -ne 1 ]]; then
  incomplete 'The deployment rehearsal requires a host with swap disabled during the approved window'
fi

printf '\nDocker and MIL mount capacity in bytes\n'
raw_path=$(docker_host inspect --type container --format '{{range .Mounts}}{{if eq .Destination "/app/data/raw"}}{{.Source}}{{end}}{{end}}' mil-api 2>/dev/null || true)
backup_path=$(docker_host inspect --type container --format '{{range .Mounts}}{{if eq .Destination "/app/data/backups"}}{{.Source}}{{end}}{{end}}' mil-api 2>/dev/null || true)
for path in / "$docker_root" "$raw_path" "$backup_path"; do
  if [[ -n "$path" && -d "$path" ]]; then
    df -B1 -P -- "$path" | tail -n 1
  else
    incomplete 'A required storage path was unavailable'
  fi
done
if [[ -n "$raw_path" && -d "$raw_path" ]]; then
  printf 'Raw object bytes and path\n'
  timeout 30s nice -n 10 du -s -x -B1 -- "$raw_path" ||
    incomplete 'Raw object size could not be measured within 30 seconds'
fi
if [[ -n "$backup_path" && -d "$backup_path" ]] && command -v findmnt >/dev/null; then
  printf 'Backup filesystem\n'
  findmnt -n -T "$backup_path" -o TARGET,SOURCE,FSTYPE || incomplete 'Could not identify the backup filesystem'
fi
printf '\nMIL API identity and read-only PostgreSQL checks\n'
if ! docker_host exec -i -e PYTHONDONTWRITEBYTECODE=1 mil-api sh -ec '
  if [ -z "${MIL_DATABASE_URL:-}" ]; then
    export MIL_DATABASE_URL="$(cat /run/secrets/mil_database_url)"
  fi
  exec python - "$1"
' mil-preflight "$expected" <<'PY'
import json
import subprocess
import sys
from urllib.error import HTTPError
from urllib.request import ProxyHandler, build_opener

from sqlalchemy import text

from packages.core.config import get_settings
from packages.database.session import create_database_engine

expected = sys.argv[1]
try:
    settings = get_settings()
except Exception as exc:
    print(json.dumps({"configuration_error_type": type(exc).__name__}))
    sys.exit(2)
checks = {
    "auth_mode": settings.auth_mode,
    "configured_revision": settings.expected_schema_revision,
    "configured_git_sha": settings.git_sha,
}
expected_mode = "tailnet-owner" if expected == "f01800000001" else "native"
passed = settings.auth_mode == expected_mode
try:
    engine = create_database_engine()
    try:
        with engine.connect() as connection:
            connection.execute(text("SET TRANSACTION READ ONLY"))
            checks["db_read_only"] = connection.scalar(text("SHOW transaction_read_only"))
            checks["database_version_num"] = int(connection.scalar(text("SHOW server_version_num")))
            checks["database_in_recovery"] = connection.scalar(text("SELECT pg_is_in_recovery()"))
            checks["database_bytes"] = connection.scalar(text("SELECT pg_database_size(current_database())"))
            checks["revisions"] = list(connection.scalars(
                text("SELECT version_num FROM alembic_version ORDER BY version_num")
            ))
        passed &= (
            checks["db_read_only"] == "on"
            and checks["database_version_num"] // 10000 == 18
            and checks["database_in_recovery"] is False
            and checks["revisions"] == [expected]
            and checks["configured_revision"] == expected
        )
    finally:
        engine.dispose()
except Exception as exc:
    checks["database_error_type"] = type(exc).__name__
    passed = False

if expected_mode == "tailnet-owner":
    ready = subprocess.run(
        [sys.executable, "-m", "scripts.tailnet_owner_health"],
        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=False,
    )
    checks["unix_readiness"] = ready.returncode == 0
    passed &= checks["unix_readiness"]
else:
    opener = build_opener(ProxyHandler({}))
    for route, wanted in (("/health/ready", 200), ("/health/deployment", 200), ("/api/v1/auth/me", 401)):
        try:
            with opener.open("http://127.0.0.1:8000" + route, timeout=4) as response:
                status = response.status
                if route == "/health/deployment":
                    data = json.loads(response.read(16384))
                    checks["deployed_metadata"] = {
                        field: data.get(field)
                        for field in ("git_sha", "application_version", "alembic_revision")
                    }
        except HTTPError as exc:
            status = exc.code
        except Exception as exc:
            status = type(exc).__name__
        checks[route] = status
        passed &= status == wanted
print(json.dumps(checks, sort_keys=True))
sys.exit(0 if passed else 2)
PY
then
  incomplete 'Database revision, authentication configuration, or API readiness needs review'
fi
printf '\nExisting recovery evidence\n'
if [[ "$snapshot" == '-' ]]; then
  incomplete 'Supply an existing snapshot directory to verify backup checksums and prior image availability'
else
  if [[ -d "$snapshot" ]]; then
    printf 'Snapshot filesystem capacity in bytes\n'
    df -B1 -P -- "$snapshot" | tail -n 1
  fi
  if ! nice -n 10 python3 - "$snapshot" <<'PY'
import hashlib
import hmac
import re
import subprocess
import sys
from pathlib import Path

snapshot = Path(sys.argv[1])
roles = {"api", "web", "market-data-worker", "scheduler", "operations-worker"}

def verify():
    manifest = snapshot / "SHA256SUMS"
    if manifest.is_symlink() or not manifest.is_file() or manifest.stat().st_size > 131072:
        raise ValueError("A small regular SHA256SUMS file is required")
    names = set()
    for line in manifest.read_text(encoding="utf-8").splitlines():
        entry = re.fullmatch(r"([0-9A-Fa-f]{64}) [ *]([A-Za-z0-9][A-Za-z0-9._-]*)", line)
        if not entry:
            raise ValueError("Unsafe checksum manifest path")
        digest, name = entry.groups()
        path = snapshot / name
        if name in names or path.is_symlink() or not path.is_file():
            raise ValueError("Duplicate or non-regular backup artifact")
        checksum = hashlib.sha256()
        with path.open("rb") as handle:
            for block in iter(lambda: handle.read(1024 * 1024), b""):
                checksum.update(block)
        if not hmac.compare_digest(digest.lower(), checksum.hexdigest()):
            raise ValueError("A backup checksum did not match")
        names.add(name)
    if not names:
        raise ValueError("No backup checksums were recorded")
    print(f"Verified SHA-256 for {len(names)} existing backup artifacts")
    required = {
        "database.dump.gpg", "raw-objects.tar.gpg", "preserved.tsv", "restored.tsv",
        "rehearsed.tsv", "rehearsal.log", "schema.txt", "previous-compose.sha",
        "previous-images.tsv",
    }
    if not names.issuperset(required) or any((snapshot / name).stat().st_size == 0 for name in required):
        raise ValueError("A required backup or rollback artifact is missing or empty")
    if (snapshot / "schema.txt").read_text().strip() != "f01700000001":
        raise ValueError("The backup revision differs from the expected deployment starting point")
    if (snapshot / "preserved.tsv").read_bytes() != (snapshot / "restored.tsv").read_bytes():
        raise ValueError("Recorded restore fingerprints did not match")
    if (snapshot / "restored.tsv").read_bytes() != (snapshot / "rehearsed.tsv").read_bytes():
        raise ValueError("Recorded restored-copy migration fingerprints did not match")
    seen = set()
    for line in (snapshot / "previous-images.tsv").read_text().splitlines():
        role, image_id = line.split("\t")
        if role not in roles or role in seen or not re.fullmatch(r"sha256:[a-f0-9]{64}", image_id):
            raise ValueError("Invalid rollback image inventory")
        available = subprocess.run(
            ["docker", "--host=unix:///var/run/docker.sock", "image", "inspect",
             "--format", "{{.Id}}", image_id],
            capture_output=True, text=True, check=False,
        )
        if available.returncode or available.stdout.strip() != image_id:
            raise ValueError(f"Rollback image unavailable for {role}")
        seen.add(role)
    if seen != roles:
        raise ValueError("Rollback image inventory is incomplete")
    print("Recorded restore fingerprints and five rollback image IDs verified")
    print("Read-only verification checked ciphertext hashes and recorded evidence. It did not decrypt the backup.")

try:
    verify()
except (OSError, ValueError) as exc:
    print(str(exc) if type(exc) is ValueError else type(exc).__name__, file=sys.stderr)
    sys.exit(2)
PY
  then
    incomplete 'The existing snapshot or recorded rollback evidence requires review'
  fi
fi
exit "$result"
'@
$argument = if ($SnapshotDir) { $SnapshotDir } else { '-' }
$originArgument = if ($OwnerOrigin) { $OwnerOrigin } else { '-' }
$socketArgument = if ($EdgeSocketPath) { $EdgeSocketPath } else { '-' }
if (($OwnerOrigin -and -not $EdgeSocketPath) -or ($EdgeSocketPath -and -not $OwnerOrigin)) {
    throw 'Supply both OwnerOrigin and EdgeSocketPath.'
}
if ($argument.Split('/') -contains '..' -or $socketArgument.Split('/') -contains '..') {
    throw 'Paths must not contain parent-directory components.'
}
$command = "tr -d '\r' | bash -s -- $ExpectedRevision $argument $originArgument $socketArgument"
($remote -replace "`r", '') | & ssh -T -o BatchMode=yes -o StrictHostKeyChecking=yes -o ConnectTimeout=8 -- $SshTarget $command
if ($LASTEXITCODE -ne 0) { throw "VM 100 preflight ended with status $LASTEXITCODE. Review the read-only output before approving deployment." }
