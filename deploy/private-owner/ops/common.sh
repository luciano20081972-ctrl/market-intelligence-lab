fail() { printf '%s\n' "$*" >&2; exit 1; }
for tool in docker jq sha256sum tar; do command -v "$tool" >/dev/null || fail "Missing $tool"; done
(cd "$root" && sha256sum --check --strict --status CHECKSUMS.sha256) || fail 'Release checksums failed'
release_commit=$(jq -er .commit "$root/Release.json")
release_tag=$(jq -er .tag "$root/Release.json")
from_revision=$(jq -er .from_revision "$root/Release.json")
to_revision=$(jq -er .to_revision "$root/Release.json")
api_id=$(jq -er .images.api.image_id "$root/Release.json")
web_id=$(jq -er .images.web.image_id "$root/Release.json")
pg_id=$(jq -er .postgres_toolbox.image_id "$root/Release.json")
roles=(api web market-data-worker scheduler operations-worker)
docker_local() {
  env -u DOCKER_HOST -u DOCKER_CONTEXT -u DOCKER_TLS -u DOCKER_TLS_VERIFY -u DOCKER_CERT_PATH \
    -u COMPOSE_FILE -u COMPOSE_PROJECT_NAME -u COMPOSE_PROFILES -u COMPOSE_ENV_FILES \
    -u MIL_IMAGE_TAG -u MIL_ENV_FILE -u MIL_DATABASE_URL_FILE \
    -u MIL_RAW_OBJECT_HOST_PATH -u MIL_BACKUP_HOST_PATH \
    -u MIL_OWNER_API_SOCKET_DIR -u MIL_OWNER_EDGE_SOCKET_DIR \
    docker --host=unix:///var/run/docker.sock "$@"
}
image_id() { docker_local image inspect --format '{{.Id}}' "$1" 2>/dev/null; }
require_docker() {
  [[ "$(docker_local info --format '{{.OSType}}/{{.Architecture}}')" == linux/x86_64 ]] ||
    fail 'The qualified images require a local Linux x86_64 Docker daemon'
  [[ "$(image_id postgres:18.4-bookworm)" == "$pg_id" ]] || fail 'The pinned PostgreSQL 18.4 toolbox is required'
}
check_owner_api_mounts() {
  local directory=$1 expected role mounted
  shift
  expected=$(stat -c '%d:%i' -- "$directory") || fail 'Cannot stat the private API socket directory'
  for role in api web; do
    mounted=$("$@" exec -T "$role" stat -c '%d:%i' /run/mil-api) ||
      fail "Cannot stat the private API socket mount in $role"
    [[ "$mounted" == "$expected" ]] ||
      fail "Private API socket mount differs in $role. Check the shared directory and replace both ingress containers."
  done
}
load_images() {
  local role imported target expected current
  for role in api web; do
    expected=$(jq -er ".images.$role.image_id" "$root/Release.json")
    imported=$(jq -er ".images.$role.archive_tag" "$root/Release.json")
    target="mil-$role:$release_tag"
    for tag in "$imported" "$target"; do
      current=$(image_id "$tag" || true)
      [[ -z "$current" || "$current" == "$expected" ]] || fail "Image tag already identifies different content: $tag"
    done
  done
  docker_local load --input "$root/images/mil-images.tar.gz"
  for role in api web; do
    expected=$(jq -er ".images.$role.image_id" "$root/Release.json")
    imported=$(jq -er ".images.$role.archive_tag" "$root/Release.json")
    [[ "$(image_id "$imported")" == "$expected" ]] || fail "Unexpected $role image ID"
    docker_local tag "$expected" "mil-$role:$release_tag"
  done
}
