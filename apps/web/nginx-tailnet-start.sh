#!/bin/sh
set -eu
edge=/run/mil-edge
if [ "$(stat -c %u:%g:%a "$edge")" != 10001:10001:700 ]; then
  printf 'The tailnet web socket directory must be private and runtime-owned.\n' >&2
  exit 1
fi
# The Compose service is the only producer for this exclusive directory.
if [ -S "$edge/web.sock" ]; then
  rm -- "$edge/web.sock"
fi
exec /usr/sbin/nginx -g 'daemon off;'
