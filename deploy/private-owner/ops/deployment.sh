mode=$1
profile=$2
approval=$4
[[ -f "$profile" ]] || fail 'An operator-owned host profile is required'
field() { jq -er --arg key "$1" '.[$key] | strings | select(length > 0)' "$profile"; }
host_path() {
  local value
  value=$(field "$1")
  [[ "$value" =~ ^/[A-Za-z0-9_./-]+$ && "$value" != / && "$value" != */../* && "$value" != */.. ]] ||
    fail "An absolute host path without spaces is required for $1"
  printf '%s\n' "$value"
}
previous_file=$(host_path current_compose)
previous_env=$(host_path current_compose_env)
release_env=$(host_path release_compose_env)
db_file=$(host_path database_url_file)
raw_root=$(host_path raw_root)
backup_root=$(host_path backup_root)
origin=$(field https_origin)
api_socket_dir=$(host_path api_socket_dir)
edge_socket_dir=$(host_path edge_socket_dir)
backup_key=$(host_path backup_key_file)
[[ "$origin" =~ ^https://[A-Za-z0-9.-]+(:[0-9]{1,5})?$ ]] || fail 'Use an approved exact HTTPS origin'
[[ -r "$db_file" && -d "$raw_root" && -d "$backup_root" ]] || fail 'Protected database, raw store and backup paths must exist'
raw_root=$(realpath "$raw_root")
backup_root=$(realpath "$backup_root")
[[ "$(realpath "$backup_key")" == "$backup_key" &&
    "$backup_key" != "$backup_root/"* && "$backup_key" != "$raw_root/"* &&
    "$backup_key" != "$root/"* ]] || fail 'Keep the recovery key separate from backups, raw data and release files'
[[ "$backup_root/" != "$raw_root/"* && "$raw_root/" != "$backup_root/"* ]] || fail 'Raw data and release backups must use separate directories'
[[ "$(stat -c '%a' "$backup_root")" == 700 ]] || fail 'Release backup root must be mode 0700'
for tool in curl flock stat realpath gpg gpgconf; do command -v "$tool" >/dev/null || fail "Missing $tool"; done
if [[ "$mode" == deploy ]]; then
  receipt=$(host_path acceptance_file)
  jq -e --arg sha "$release_commit" --arg api "$api_id" --arg web "$web_id" '
    .commit==$sha and .api_image_id==$api and .web_image_id==$web and
    .staging_passed==true and .desktop_passed==true and .physical_iphone_passed==true and
    .tailnet_owner_only_passed==true and .spoof_and_bypass_denied==true and
    .prior_public_mil_route_denied==true and .rollback_rehearsed==true and
    .independent_acceptance==true
  ' "$receipt" >/dev/null || fail 'Exact-image staging, desktop, physical iPhone and route acceptance are required'
fi
require_docker
exec 9>"$backup_root/.mil-release.lock"
flock -n 9 || fail 'Another release holds the operator lock'
compose_file="$root/source/deploy/compose.production.yaml"
owner_file="$root/source/deploy/compose.tailnet-owner.yaml"
project=market-intelligence-lab
current() { docker_local compose --project-name "$project" --env-file "$previous_env" -f "$previous_file" "$@"; }
candidate() { docker_local compose --project-name "$project" --env-file "$release_env" -f "$compose_file" -f "$owner_file" "$@"; }
dbtool() {
  local secret=$1
  shift
  docker_local run --rm -i --network infra_backend --read-only --tmpfs /tmp \
    --mount "type=bind,src=$secret,dst=/run/mil-connection,readonly" \
    postgres:18.4-bookworm sh -ec '
      PGDATABASE="$(cat /run/mil-connection)"
      case "$PGDATABASE" in postgresql+psycopg://*) PGDATABASE="postgresql://${PGDATABASE#postgresql+psycopg://}";; esac
      export PGDATABASE PGCONNECT_TIMEOUT=10
      exec "$@"
    ' mil-db "$@"
}
query() { dbtool "$1" psql -X -v ON_ERROR_STOP=1 -Atqc "$2"; }
revision() { query "$1" 'SELECT version_num FROM alembic_version ORDER BY version_num'; }
db_identity() { query "$1" "SELECT coalesce(inet_server_addr()::text, 'local') || ':' || inet_server_port() || '/' || current_database()"; }
fingerprint() { snapshot_sql | dbtool "$1" psql -X -v ON_ERROR_STOP=1 -Atq; }
check_config() {
  local secret=$1 storage=$2 head=$3
  shift 3
  "$@" config --format json |
    jq -e --arg db "$secret" --arg raw "$storage" --arg head "$head" --arg origin "$origin" '
      ((.services|keys|sort) == ["api","market-data-worker","operations-worker","scheduler","web"]) and
      .networks.infra_backend.external == true and .networks.infra_backend.name == "infra_backend" and
      .networks.web_frontend.external == true and .networks.web_frontend.name == "web_frontend" and
      .secrets.mil_database_url.file == $db and
      any(.services.api.volumes[]; .target == "/app/data/raw" and .source == $raw) and
      .services.api.environment.MIL_ENVIRONMENT == "production" and
      (if $head=="f01800000001"
        then
          .services.api.environment as $env |
          ($origin | ltrimstr("https://") | split(":")[0] | ascii_downcase) as $hostname |
          ($env.MIL_TRUSTED_HOSTS | fromjson) as $trusted |
          $env.MIL_AUTH_MODE == "tailnet-owner" and
          (($env.MIL_AUTH_ALLOWED_ORIGINS | fromjson) == [$origin]) and
          (([$hostname, "localhost", "mil-internal"] - $trusted) | length == 0) and
          all($trusted[]; type == "string" and (contains("*") | not))
        else .services.api.environment.MIL_AUTH_MODE == "native"
        end) and
      .services.api.environment.MIL_EXPECTED_SCHEMA_REVISION == $head and
      .services.api.environment.MIL_SEED_DEMO_DATA == "false" and
      (.services.api.environment.MIL_AUTH_ALLOWED_ORIGINS|fromjson|length) > 0
    ' >/dev/null || fail "Compose configuration does not match the approved deployment profile for $head"
}
current_origin=$(field current_https_origin)
[[ "$current_origin" =~ ^https://[A-Za-z0-9.-]+(:[0-9]{1,5})?$ ]] || fail 'Use an exact current HTTPS origin'
native_edge_health() {
  local status
  curl -fsS --max-time 12 "$current_origin/health" | jq -e '.status=="healthy"' >/dev/null
  curl -fsS --max-time 12 "$current_origin/sign-in" >/dev/null
  status=$(curl -sS --max-time 12 --output /dev/null --write-out '%{http_code}' "$current_origin/api/v1/auth/me")
  [[ "$status" == 401 ]] || fail 'Native anonymous access check did not return 401'
}
owner_edge_health() {
  local role id status
  check_owner_api_mounts "$api_socket_dir" candidate
  for role in "${roles[@]}"; do
    id=$(candidate ps -q "$role")
    [[ "$(docker_local inspect --format '{{.State.Health.Status}}' "$id")" == healthy ]] ||
      fail "Candidate service $role is unhealthy"
  done
  candidate exec -T api python -m scripts.tailnet_owner_health
  verify_private_serve
  status=$(curl -sS --noproxy '*' --max-time 8 --unix-socket "$edge_socket_dir/web.sock" \
    --output /dev/null --write-out '%{http_code}' --header 'Host: localhost' \
    --header "X-Forwarded-Host: ${origin#https://}" --header 'X-Forwarded-Proto: https' \
    http://localhost/api/v1/auth/me)
  [[ "$status" == 401 ]] || fail 'Private ingress did not reject an anonymous API request'
}
check_owner_layout() {
  local dir parent
  [[ "$api_socket_dir" != "$edge_socket_dir" ]] || fail 'The two Unix socket directories must differ'
  for dir in "$api_socket_dir" "$edge_socket_dir"; do
    [[ "$(realpath "$dir")" == "$dir" && -d "$dir" && "$(stat -c %u:%g:%a "$dir")" == 10001:10001:700 ]] ||
      fail 'Each socket directory must be a real directory owned by 10001:10001 with mode 0700'
    parent=$(dirname "$dir")
    [[ "$(stat -c %u:%a "$parent")" == 0:700 ]] ||
      fail 'Each socket directory requires a root-owned 0700 parent'
  done
  candidate config --format json |
    jq -e --arg a "$api_socket_dir" --arg e "$edge_socket_dir" '
      .services as $s |
      ($s.api.networks|keys==["infra_backend"]) and
      ($s.api.ports // []|length==0) and ($s.web.ports // []|length==0) and
      $s.web.network_mode=="none" and $s.web.user=="10001:10001" and
      ($s.api.volumes|any(.source==$a and .target=="/run/mil-api")) and
      ($s.web.volumes|any(.source==$a and .target=="/run/mil-api" and .read_only==true)) and
      ($s.web.volumes|any(.source==$e and .target=="/run/mil-edge"))
    ' >/dev/null || fail 'Candidate socket or network configuration differs'
}
verify_private_serve() {
  local hostport
  hostport=${origin#https://}
  [[ "$hostport" == *:* ]] || hostport="$hostport:443"
  tailscale serve status --json |
    jq -e --arg key "$hostport" --arg target "unix:$edge_socket_dir/web.sock" '
      (.AllowFunnel[$key] != true) and .Web[$key].Handlers["/"].Proxy==$target and
      (.Web[$key].Handlers|keys==["/"]) and
      ([.Web|to_entries[]|select(any(.value.Handlers[]; .Proxy==$target))|.key] == [$key])
    ' >/dev/null || fail 'The approved endpoint must use only private Tailscale Serve and the protected web socket'
}
# Both live commands below require the local, protected key and a separate owner receipt.
source "$root/ops/recovery.sh"
open_backup_key
trap close_backup_key EXIT
record_images() {
  local role id
  for role in "${roles[@]}"; do
    id=$(current ps -q "$role")
    [[ "$id" =~ ^[a-f0-9]+$ ]] || fail "Expected one running container for $role"
    [[ "$(docker_local inspect --format '{{.State.Health.Status}}' "$id")" == healthy ]] ||
      fail "Existing service $role is unhealthy"
    printf '%s\t%s\n' "$role" "$(docker_local inspect --format '{{.Image}}' "$id")"
  done
}
assert_tags() {
  local resolved role expected
  resolved=$(candidate config --format json |
    jq -er --arg tag "$release_tag" --arg sha "$release_commit" '
      select(.services.api.environment.MIL_GIT_SHA == $sha) | .services |
      select(.api.image == ("mil-api:" + $tag) and .web.image == ("mil-web:" + $tag)) |
      select(."market-data-worker".image == .api.image and .scheduler.image == .api.image and ."operations-worker".image == .api.image) |
      .api.image')
  [[ "$resolved" == "mil-api:$release_tag" ]] || fail 'Candidate Compose image or SHA differs'
  for role in api web; do
    expected=$(jq -er ".images.$role.image_id" "$root/Release.json")
    [[ "$(image_id "mil-$role:$release_tag")" == "$expected" ]] || fail "Candidate $role image ID differs"
  done
}

if [[ "$mode" == deploy ]]; then
  check_config "$db_file" "$raw_root" "$from_revision" current
  check_config "$db_file" "$raw_root" "$to_revision" candidate
  load_images
  assert_tags
  current exec -T api python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/health/ready', timeout=4).read()"
  check_owner_layout
  owner_id=$(candidate config --format json | jq -er '.services.api.environment.MIL_TAILNET_OWNER_USER_ID')
  [[ "$owner_id" =~ ^[a-fA-F0-9]{8}-[a-fA-F0-9]{4}-[a-fA-F0-9]{4}-[a-fA-F0-9]{4}-[a-fA-F0-9]{12}$ ]] ||
    fail 'The candidate requires an existing owner UUID'
  [[ "$(query "$db_file" "SELECT count(*) FROM user_profiles WHERE id='$owner_id' AND NOT is_disabled")" == 1 ]] ||
    fail 'The configured owner profile is unavailable'
  command -v tailscale >/dev/null || fail 'The host Tailscale client is required'
  verify_private_serve
  [[ "$(query "$db_file" "SELECT current_setting('server_version_num')::int / 10000")" == 18 ]]
  [[ "$(query "$db_file" 'SELECT pg_is_in_recovery()')" == f ]]
  [[ "$(revision "$db_file")" == "$from_revision" ]] || fail 'Current database revision differs'
  # Refuse before quiescing if the representative encrypted rehearsal cannot fit.
  db_bytes=$(query "$db_file" 'SELECT pg_database_size(current_database())')
  [[ "$db_bytes" =~ ^[0-9]+$ ]] || fail 'Unable to size the database'
  rehearsal_bytes=$((db_bytes * 2 + 268435456))
  raw_bytes=$(du -s -B1 -- "$raw_root" | awk '{print $1}')
  memory_bytes=$(awk '$1=="MemAvailable:" {printf "%.0f\n", $2*1024}' /proc/meminfo)
  disk_bytes=$(df -B1 --output=avail -- "$backup_root" | tail -n1 | tr -d ' ')
  [[ "$raw_bytes" =~ ^[0-9]+$ && "$memory_bytes" =~ ^[0-9]+$ && "$disk_bytes" =~ ^[0-9]+$ ]] ||
    fail 'Unable to size protected backup and rehearsal storage'
  (( memory_bytes >= rehearsal_bytes + 268435456 && disk_bytes > raw_bytes + db_bytes + 268435456 )) ||
    fail 'Insufficient storage or no-swap rehearsal memory'
  [[ -r /proc/swaps && "$(wc -l < /proc/swaps)" -eq 1 ]] ||
    fail 'Host swap must be disabled for the approved memory-only rehearsal'
  snapshot=$(mktemp -d "$backup_root/mil-$(date -u +%Y%m%dT%H%M%SZ)-XXXXXX")
  printf '%s\n' "$approval" > "$snapshot/approval.txt"
  printf '%s\n' "$from_revision" > "$snapshot/schema.txt"
  sha256sum "$previous_file" | cut -d ' ' -f1 > "$snapshot/previous-compose.sha"
  record_images > "$snapshot/previous-images.tsv"
  printf 'Quiescing the five MIL roles. Recovery checkpoint %s\n' "$snapshot"
  current stop "${roles[@]}"
  trap 'printf "Cutover paused. Keep writers quiesced and use the operator rollback procedure with %s.\n" "$snapshot" >&2' ERR
  [[ "$(revision "$db_file")" == "$from_revision" ]]
  fingerprint "$db_file" > "$snapshot/preserved.tsv"
  dbtool "$db_file" pg_dump --format=custom | encrypt > "$snapshot/database.dump.gpg"
  tar -C "$raw_root" -cpf - . | encrypt > "$snapshot/raw-objects.tar.gpg"
  rehearse_snapshot "$snapshot" "$rehearsal_bytes"
  (cd "$snapshot" && sha256sum database.dump.gpg raw-objects.tar.gpg preserved.tsv restored.tsv rehearsed.tsv rehearsal.log \
      schema.txt previous-compose.sha previous-images.tsv approval.txt > SHA256SUMS)
  (cd "$snapshot" && sha256sum --check --strict --status SHA256SUMS)
  candidate run -T --rm --no-deps --entrypoint sh api -ec '
    export MIL_DATABASE_URL="$(cat /run/secrets/mil_database_url)"
    python -m alembic upgrade head
    python -m alembic check
    python -m scripts.phase5_reconciliation_check --require-head --json
  ' > "$snapshot/migration.log" 2>&1
  [[ "$(revision "$db_file")" == "$to_revision" ]]
  fingerprint "$db_file" > "$snapshot/after.tsv"
  cmp -s "$snapshot/preserved.tsv" "$snapshot/after.tsv" || fail 'Upgrade preservation fingerprints differ'
  candidate up -d --no-build --pull never --force-recreate --wait --wait-timeout 240 "${roles[@]}"
  owner_edge_health
  printf 'Cutover automated checks passed. Complete operator smoke checks. Backup %s\n' "$snapshot"
elif [[ "$mode" == rollback ]]; then
  snapshot=$(realpath "$5")
  [[ "$snapshot" == "$backup_root/"* && -d "$snapshot" && "$(stat -c '%a' "$snapshot")" == 700 ]]
  (cd "$snapshot" && sha256sum --check --strict --status SHA256SUMS)
  [[ "$(cat "$snapshot/schema.txt")" == "$from_revision" ]]
  [[ "$(sha256sum "$previous_file" | cut -d ' ' -f1)" == "$(cat "$snapshot/previous-compose.sha")" ]]
  rollback_db=$(host_path rollback_database_url_file)
  rollback_raw=$(realpath "$(host_path rollback_raw_root)")
  rollback_env=$(host_path rollback_compose_env)
  [[ "$rollback_raw" != "$raw_root" && "$rollback_raw/" != "$raw_root/"* && "$raw_root/" != "$rollback_raw/"* ]]
  [[ "$(realpath "$rollback_db")" != "$(realpath "$db_file")" && -d "$rollback_raw" ]]
  [[ "$(db_identity "$rollback_db")" != "$(db_identity "$db_file")" ]] || fail 'Rollback target must be a separate database'
  [[ "$(query "$rollback_db" 'SELECT current_database()')" != "$(query "$db_file" 'SELECT current_database()')" ]] ||
    fail 'Use a separately named recovery database'
  [[ "$(query "$rollback_db" "SELECT current_setting('server_version_num')::int / 10000")" == 18 ]]
  [[ "$(query "$rollback_db" 'SELECT pg_is_in_recovery()')" == f ]]
  fallback() { docker_local compose --project-name "$project" --env-file "$rollback_env" -f "$previous_file" "$@"; }
  check_config "$(realpath "$rollback_db")" "$rollback_raw" "$from_revision" fallback
  while IFS=$'\t' read -r role expected; do
    tag=$(fallback config --format json | jq -er --arg role "$role" '.services[$role].image')
    [[ "$(image_id "$tag")" == "$expected" ]] || fail "Rollback image for $role differs"
  done < "$snapshot/previous-images.tsv"
  decrypt "$snapshot/database.dump.gpg" >/dev/null
  decrypt "$snapshot/raw-objects.tar.gpg" | tar -tf - >/dev/null
  if [[ "$(query "$rollback_db" "SELECT count(*) FROM pg_class c JOIN pg_namespace n ON n.oid=c.relnamespace WHERE n.nspname <> 'information_schema' AND n.nspname NOT LIKE 'pg_%'")" == 0 ]]; then
    printf 'Restoring backup into the verified empty recovery database.\n'
    decrypt "$snapshot/database.dump.gpg" | dbtool "$rollback_db" bash -o pipefail -ec \
      'pg_restore --file=- | psql -X -q -v ON_ERROR_STOP=1 --single-transaction'
  fi
  [[ "$(revision "$rollback_db")" == "$from_revision" ]]
  verify=$(mktemp "$backup_root/rollback-data.XXXXXX")
  trap 'rm -f -- "$verify"; close_backup_key' EXIT
  fingerprint "$rollback_db" > "$verify"
  cmp -s "$snapshot/preserved.tsv" "$verify" || fail 'Restored database fingerprints differ'
  if [[ -z "$(find "$rollback_raw" -mindepth 1 -print -quit)" ]]; then
    decrypt "$snapshot/raw-objects.tar.gpg" | tar -C "$rollback_raw" --extract --preserve-permissions --keep-old-files -f -
  fi
  decrypt "$snapshot/raw-objects.tar.gpg" | tar -C "$rollback_raw" --compare -f -
  printf 'Activating the separately restored f017 database and the recorded previous images.\n'
  candidate stop "${roles[@]}"
  fallback up -d --no-build --pull never --wait --wait-timeout 240 "${roles[@]}"
  native_edge_health
  printf 'Rollback activation health checks passed. Approval %s\n' "$approval"
fi
