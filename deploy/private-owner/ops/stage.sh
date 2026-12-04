require_docker
load_images
stage=$(mktemp -d)
project="mil-stage-$(od -An -N8 -tx1 /dev/urandom | tr -d ' \n')"
[[ "$project" =~ ^mil-stage-[0-9a-f]{16}$ ]] || fail 'Could not make an isolated Compose name'
compose() {
  docker_local compose --project-name "$project" --env-file "$stage/compose.env" \
    -f "$root/source/deploy/compose.production.yaml" \
    -f "$root/source/deploy/compose.tailnet-owner.yaml" -f "$stage/overlay.yml" "$@"
}
source "$root/ops/recovery.sh"
cleanup() {
  compose down --volumes >/dev/null 2>&1 || true
  close_backup_key
  docker_local run --rm --pull never --network none --user 0 \
    --mount "type=bind,src=$stage,dst=/fixture" --entrypoint sh "$api_id" \
    -ec 'rm -rf /fixture/api /fixture/retired-api /fixture/edge' >/dev/null 2>&1 || true
  rm -rf -- "$stage"
}
trap cleanup EXIT
trap 'compose ps -a >&2; compose logs --tail 35 api web >&2 || true' ERR
mkdir "$stage/raw" "$stage/backups" "$stage/api" "$stage/edge" "$stage/recovery"
docker_local run --rm --pull never --network none --user 0 \
  --mount "type=bind,src=$stage,dst=/fixture" --entrypoint sh "$api_id" \
  -ec 'chown 10001:10001 /fixture/api /fixture/edge; chmod 0700 /fixture/api /fixture/edge'
backup_key="$stage/recovery.key"
od -An -N48 -tx1 /dev/urandom | tr -d ' \n' > "$backup_key"
open_backup_key
chmod 0777 "$stage/raw" "$stage/backups"
printf 'postgresql+psycopg://fixture@database:5432/mil_stage\n' > "$stage/database.url"
chmod 0444 "$stage/database.url"
cp "$root/ops/"{stage-check.py,stage-edge.py} "$stage/"
chmod 0444 "$stage/"{stage-check.py,stage-edge.py}
cat > "$stage/compose.env" <<CONF
MIL_IMAGE_TAG=$release_tag
MIL_ENV_FILE=$stage/application.env
MIL_DATABASE_URL_FILE=$stage/database.url
MIL_RAW_OBJECT_HOST_PATH=$stage/raw
MIL_BACKUP_HOST_PATH=$stage/backups
MIL_OWNER_API_SOCKET_DIR=$stage/api
MIL_OWNER_EDGE_SOCKET_DIR=$stage/edge
CONF
cat > "$stage/application.env" <<CONF
MIL_ENVIRONMENT=staging
MIL_EXPECTED_SCHEMA_REVISION=$to_revision
MIL_GIT_SHA=$release_commit
MIL_AUTH_MODE=tailnet-owner
MIL_TAILNET_OWNER_LOGIN=fixture@example.invalid
MIL_TAILNET_OWNER_USER_ID=00000000-0000-4000-8000-000000000001
MIL_AUTH_ALLOWED_ORIGINS=["https://mil-stage.example.ts.net:8443"]
MIL_CORS_ORIGINS=["https://mil-stage.example.ts.net:8443"]
MIL_TRUSTED_HOSTS=["mil-stage.example.ts.net","localhost","mil-internal"]
MIL_RAW_OBJECT_STORE_ROOT=/app/data/raw
MIL_BACKUP_ROOT=/app/data/backups
MIL_SEED_DEMO_DATA=false
MIL_REFERENCE_NETWORK_ENABLED=false
MIL_SCHEDULER_ENABLED=true
MIL_SCHEDULER_POLL_INTERVAL=1
MIL_WORKER_POLL_INTERVAL=1
HTTP_PROXY=
HTTPS_PROXY=
ALL_PROXY=
http_proxy=
https_proxy=
all_proxy=
NO_PROXY=*
no_proxy=*
CONF
cat > "$stage/overlay.yml" <<CONF
services:
  api:
    container_name: ${project}-api
    volumes:
      - $stage/stage-check.py:/release/stage-check.py:ro
  web:
    container_name: ${project}-web
    environment:
      HTTP_PROXY: ""
      HTTPS_PROXY: ""
      ALL_PROXY: ""
      http_proxy: ""
      https_proxy: ""
      all_proxy: ""
      NO_PROXY: "*"
      no_proxy: "*"
  market-data-worker:
    container_name: ${project}-market-data-worker
  scheduler:
    container_name: ${project}-scheduler
  operations-worker:
    container_name: ${project}-operations-worker
  database:
    container_name: ${project}-database
    image: postgres:18.4-bookworm
    environment:
      POSTGRES_USER: fixture
      POSTGRES_DB: mil_stage
      POSTGRES_HOST_AUTH_METHOD: trust
    networks: [infra_backend]
    healthcheck:
      test: ["CMD", "pg_isready", "-U", "fixture", "-d", "mil_stage"]
      interval: 2s
      timeout: 2s
      retries: 25
networks:
  infra_backend:
    external: false
    name: ${project}-backend
    internal: true
  web_frontend:
    external: false
    name: ${project}-frontend
    internal: true
CONF
compose up -d --no-build --pull never --wait --wait-timeout 75 database
fixture_password=$(od -An -N24 -tx1 /dev/urandom | tr -d ' \n')
printf '%s\n' "$fixture_password" |
  compose run -T --rm --no-deps --entrypoint sh api -ec \
    'export MIL_DATABASE_URL="$(cat /run/secrets/mil_database_url)"; python -m alembic upgrade f01700000001; python /release/stage-check.py seed'
fingerprint() {
  snapshot_sql | compose exec -T database psql -X -v ON_ERROR_STOP=1 -Atq -U fixture -d mil_stage
}
fingerprint > "$stage/recovery/preserved.tsv"
compose exec -T database pg_dump -U fixture -Fc mil_stage | encrypt > "$stage/recovery/database.dump.gpg"
printf 'synthetic raw fixture\n' > "$stage/raw/fixture.txt"
tar -C "$stage/raw" -cpf - . | encrypt > "$stage/recovery/raw-objects.tar.gpg"
rehearse_snapshot "$stage/recovery" 536870912
cp "$stage/recovery/database.dump.gpg" "$stage/recovery/tampered.gpg"
byte=$(od -An -tu1 -j128 -N1 "$stage/recovery/tampered.gpg")
printf '%b' "\\$(printf '%03o' "$((byte ^ 1))")" |
  dd of="$stage/recovery/tampered.gpg" bs=1 seek=128 conv=notrunc status=none
if decrypt "$stage/recovery/tampered.gpg" >/dev/null 2>&1; then
  fail 'The encrypted recovery check accepted corrupted ciphertext'
fi
printf 'Encrypted backup integrity negative passed.\n'

compose run -T --rm --no-deps --entrypoint sh api -ec \
  'export MIL_DATABASE_URL="$(cat /run/secrets/mil_database_url)"; python -m alembic upgrade head; python -m alembic check'
fingerprint > "$stage/recovery/after.tsv"
cmp -s "$stage/recovery/preserved.tsv" "$stage/recovery/after.tsv" || fail 'Disposable migration changed retained data'
compose up -d --no-build --pull never --wait --wait-timeout 180 "${roles[@]}"
check_owner_api_mounts "$stage/api" compose

# An already-running consumer keeps its directory mount when the host path is replaced.
compose stop api
mv -- "$stage/api" "$stage/retired-api"
mkdir "$stage/api"
docker_local run --rm --pull never --network none --user 0 \
  --mount "type=bind,src=$stage,dst=/fixture" --entrypoint sh "$web_id" \
  -ec 'chown 10001:10001 /fixture/api; chmod 0700 /fixture/api'
compose up -d --no-build --pull never --no-deps --force-recreate --wait --wait-timeout 90 api
compose exec -T api python -m scripts.tailnet_owner_health
if (check_owner_api_mounts "$stage/api" compose); then
  fail 'The mount check accepted a retired web bind mount'
fi
status=$(compose exec -T web curl --silent --show-error --noproxy '*' --max-time 5 \
  --unix-socket /run/mil-edge/web.sock --output /dev/null --write-out '%{http_code}' http://localhost/health)
[[ "$status" == 502 ]] || fail "Expected 502 from the retired web bind mount, got $status"
web_health=$(docker_local inspect --format '{{index .Config.Healthcheck.Test 1}}' "$(compose ps -q web)")
if compose exec -T web sh -ec "$web_health"; then
  fail 'Web readiness accepted a 502 from the retired bind mount'
fi
printf 'Replacement API was healthy while the retired web mount returned 502 and failed readiness.\n'
compose up -d --no-build --pull never --no-deps --force-recreate --wait --wait-timeout 90 web
check_owner_api_mounts "$stage/api" compose

docker_local run --pull never --rm --network none --user 10001:10001 \
  --mount "type=bind,src=$stage/edge,dst=/run/mil-edge,readonly" \
  --mount "type=bind,src=$stage/stage-edge.py,dst=/stage-edge.py,readonly" \
  --entrypoint python "$api_id" /stage-edge.py "$release_commit" "$to_revision"
compose exec -T api python -c 'import socket; s=socket.socket(); s.settimeout(1); assert s.connect_ex(("127.0.0.1", 8000)) != 0'
compose exec -T api sh -ec 'export MIL_DATABASE_URL="$(cat /run/secrets/mil_database_url)"; python /release/stage-check.py verify'
printf 'All five service roles passed disposable staging checks.\n'
