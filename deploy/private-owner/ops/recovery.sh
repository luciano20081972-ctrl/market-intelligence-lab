# Sourced by the release runner. Keep credentials and plaintext backups off disk.
open_backup_key() {
  [[ -f "$backup_key" && ! -L "$backup_key" && -O "$backup_key" ]] ||
    fail 'The operator must own the recovery key file'
  [[ "$(stat -c %a "$backup_key")" == 600 && "$(stat -c %s "$backup_key")" -ge 44 ]] ||
    fail 'Use a protected file containing a random high-entropy recovery passphrase'
  gpg_home=$(mktemp -d)
}
close_backup_key() {
  if [[ -n "${gpg_home:-}" ]]; then
    gpgconf --homedir "$gpg_home" --kill gpg-agent >/dev/null 2>&1 || true
    rm -rf -- "$gpg_home"
  fi
}
crypt() {
  gpg --no-options --homedir "$gpg_home" --batch --no-tty --pinentry-mode loopback \
    --no-symkey-cache --passphrase-file "$backup_key" --output - "$@"
}
encrypt() { crypt --symmetric --cipher-algo AES256 --compress-algo none; }
decrypt() { crypt --decrypt "$1"; }

snapshot_sql() {
  local table
  for table in user_profiles workspaces workspace_memberships native_credentials native_sessions \
      watchlists research_hypotheses evidence_records investor_ideas investor_idea_decision_records \
      investor_idea_evidence backtest_runs paper_orders paper_fills; do
    printf "SELECT '%s',count(*),coalesce(sum(hashtextextended(to_jsonb(x)::text,0)::numeric),0) FROM %s x;\n" "$table" "$table"
  done
}

rehearse_snapshot() (
  local snap=$1 memory_bytes=$2 probe ready=false
  # Both containers share loopback only. The cluster lives on temporary memory.
  [[ -r /proc/swaps && "$(wc -l < /proc/swaps)" -eq 1 ]] ||
    fail 'Disable host swap under the approved window before using the memory-only rehearsal'
  probe=$(docker_local run --pull never -d --rm --network none \
    --tmpfs "/var/lib/postgresql:rw,mode=1777,size=$memory_bytes" \
    -e POSTGRES_USER=restore_fixture -e POSTGRES_DB=mil_restore \
    -e POSTGRES_HOST_AUTH_METHOD=trust postgres:18.4-bookworm)
  trap 'docker_local stop -t 5 "$probe" >/dev/null 2>&1 || true' EXIT
  for _ in {1..40}; do
    if docker_local exec "$probe" pg_isready -h 127.0.0.1 -U restore_fixture -d mil_restore >/dev/null 2>&1; then
      ready=true
      break
    fi
    sleep 1
  done
  [[ "$ready" == true ]] || fail 'Disposable recovery database did not start'
  restore_psql() {
    docker_local exec -i "$probe" psql -X -v ON_ERROR_STOP=1 -Atq -U restore_fixture -d mil_restore "$@"
  }
  decrypt "$snap/database.dump.gpg" | docker_local exec -i "$probe" pg_restore -U restore_fixture \
    -d mil_restore --exit-on-error --no-owner --no-privileges
  [[ "$(restore_psql -c 'SELECT version_num FROM alembic_version')" == "$from_revision" ]]
  snapshot_sql | restore_psql > "$snap/restored.tsv"
  cmp -s "$snap/preserved.tsv" "$snap/restored.tsv" || fail 'Backup restore fingerprints differ'
  docker_local run --rm --pull never --network "container:$probe" --read-only --tmpfs /tmp \
    -e MIL_DATABASE_URL=postgresql+psycopg://restore_fixture@127.0.0.1:5432/mil_restore \
    -e MIL_EXPECTED_SCHEMA_REVISION="$to_revision" --entrypoint sh "$api_id" -ec '
      python -m alembic upgrade head
      python -m alembic check
      python -m scripts.phase5_reconciliation_check --require-head --json
    ' > "$snap/rehearsal.log" 2>&1
  [[ "$(restore_psql -c 'SELECT version_num FROM alembic_version')" == "$to_revision" ]]
  snapshot_sql | restore_psql > "$snap/rehearsed.tsv"
  cmp -s "$snap/restored.tsv" "$snap/rehearsed.tsv" || fail 'Restored-copy migration changed retained data'
  decrypt "$snap/raw-objects.tar.gpg" | tar -tf - >/dev/null
  [[ "$(wc -l < /proc/swaps)" -eq 1 ]] || fail 'Host swap changed during the rehearsal'
  printf 'Encrypted backup restored and rehearsed from %s to %s.\n' "$from_revision" "$to_revision"
)
