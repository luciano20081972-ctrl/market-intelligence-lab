#!/usr/bin/env bash
set -Eeuo pipefail
umask 077
destination=${1:?Pass a new bundle directory outside the checkout}
pr_number=${2:-0}
[[ "$pr_number" =~ ^[0-9]+$ ]]
commit=$(git rev-parse HEAD)
tree=$(git rev-parse HEAD^{tree})
base=3fe5fd011bcd21d6697a7693a8f874031c0609f8
git merge-base --is-ancestor "$base" "$commit"
[[ -z "$(git status --porcelain)" ]] || { printf 'Package a clean committed tree.\n' >&2; exit 1; }
mkdir -- "$destination"
destination=$(realpath "$destination")
mkdir "$destination"/{images,source,evidence}
git archive "$commit" | tar --extract --same-permissions --no-same-owner --directory "$destination/source"
cp "$destination/source/deploy/private-owner/"{Invoke-MILRelease.ps1,Invoke-MILPreflight.ps1,Invoke-MILStaging.ps1,START-HERE.md} "$destination/"
cp -R "$destination/source/deploy/private-owner/ops" "$destination/"
docker_local() {
  env -u DOCKER_HOST -u DOCKER_CONTEXT -u DOCKER_TLS -u DOCKER_TLS_VERIFY -u DOCKER_CERT_PATH \
    docker --host=unix:///var/run/docker.sock "$@"
}
tag="0.16.0-owner-${commit:0:12}"
pg_digest=postgres@sha256:882236b897e39051d2368c5ccc6cda944904723506b2dfc97f2a8f5bc9afa382
docker_local image inspect "$pg_digest" >/dev/null 2>&1 || docker_local pull "$pg_digest"
docker_local tag "$pg_digest" postgres:18.4-bookworm
if [[ -n "${MIL_BUILD_CA_FILE:-}" ]]; then
  # Executor-only trust injection. Docker recipes in the source archive stay exact.
  recipes=$(mktemp -d)
  trap 'rm -rf -- "$recipes"' EXIT
  sed 's|RUN pip install|RUN --mount=type=secret,id=session_ca,required=true PIP_CERT=/run/secrets/session_ca pip install|' \
    "$destination/source/deploy/Dockerfile.production" > "$recipes/api.Dockerfile"
  sed 's|RUN corepack enable \&\& pnpm install --frozen-lockfile|RUN --mount=type=secret,id=session_ca,required=true NODE_USE_ENV_PROXY=1 NODE_EXTRA_CA_CERTS=/run/secrets/session_ca NPM_CONFIG_CAFILE=/run/secrets/session_ca sh -c "corepack enable \&\& pnpm install --frozen-lockfile"|' \
    "$destination/source/apps/web/Dockerfile" > "$recipes/web.Dockerfile"
  api_recipe="$recipes/api.Dockerfile"
  web_recipe="$recipes/web.Dockerfile"
  build_opts=(--secret "id=session_ca,src=$MIL_BUILD_CA_FILE")
else
  api_recipe="$destination/source/deploy/Dockerfile.production"
  web_recipe="$destination/source/apps/web/Dockerfile"
  build_opts=()
fi
labels=(--label "org.opencontainers.image.revision=$commit" --label "org.opencontainers.image.source=https://github.com/luciano20081972-ctrl/market-intelligence-lab")
docker_local build "${build_opts[@]}" "${labels[@]}" -f "$api_recipe" \
  -t "mil-owner-api:$tag" "$destination/source"
docker_local build "${build_opts[@]}" "${labels[@]}" -f "$web_recipe" \
  --target tailnet-owner --build-arg VITE_AUTH_MODE=tailnet-owner -t "mil-owner-web:$tag" "$destination/source/apps/web"
image_id() { docker_local image inspect --format '{{.Id}}' "$1"; }
docker_local save "mil-owner-api:$tag" "mil-owner-web:$tag" | gzip -n -1 > "$destination/images/mil-images.tar.gz"
jq -n --arg revision "$commit" --arg base "$base" --arg tree "$tree" --arg tag "$tag" --arg pg "$pg_digest" \
  --arg api "$(image_id "mil-owner-api:$tag")" --arg web "$(image_id "mil-owner-web:$tag")" \
  --arg pg_id "$(image_id "$pg_digest")" --argjson pr "$pr_number" '{
    repository:"luciano20081972-ctrl/market-intelligence-lab",
    pull_request:$pr, base:$base, commit:$revision, tree:$tree,
    version:"0.16.0", tag:$tag, platform:"linux/amd64", auth_mode:"tailnet-owner",
    from_revision:"f01700000001", to_revision:"f01800000001",
    images:{api:{archive_tag:("mil-owner-api:"+$tag),image_id:$api},
            web:{archive_tag:("mil-owner-web:"+$tag),image_id:$web}},
    postgres_toolbox:{tag:"postgres:18.4-bookworm", image_id:$pg_id, repository_digest:$pg}
  }' > "$destination/Release.json"
(
  cd "$destination"
  find . -type f ! -name CHECKSUMS.sha256 -printf '%P\0' | LC_ALL=C sort -z | xargs -0 sha256sum > CHECKSUMS.sha256
  sha256sum --check --strict --status CHECKSUMS.sha256
)
printf 'Assembled %s at %s\n' "$commit" "$destination"
