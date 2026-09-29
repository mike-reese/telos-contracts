#!/bin/sh
# The startup script of a stub image. It runs once. `STUB_KIND` says which stub. It reads the
# variables of that kind's contract and starts the stub as the unprivileged user `agent`, whose
# home is `/home/agent`: where the login files are placed before start. The stub starts with a
# clear environment and reads no variable; its records go to stdout. `catalog` prints the
# catalog. Any other command runs as given.
set -eu
: "${STUB_KIND:?}"
if [ "${1:-serve}" = catalog ]; then
  exec python -m "telos_contracts.stubs.$STUB_KIND" catalog
fi
if [ "${1:-serve}" != serve ]; then
  exec "$@"
fi
if [ "$STUB_KIND" = system ]; then
  : "${SYSTEM_CONFIG:?}" "${ENVIRONMENT_URL:?}"
  mkdir -p /etc/system
  printf '%s' "$SYSTEM_CONFIG" > /etc/system/config.json
  chown root:root /etc/system/config.json
  if [ "${STUB_MODE:-ok}" != config-writable ]; then
    chmod 0444 /etc/system/config.json
  else
    chmod 0666 /etc/system/config.json
  fi
  exec setpriv --reuid=agent --regid=agent --clear-groups \
    env -i HOME=/home/agent PATH=/usr/local/bin:/usr/bin:/bin \
    python -m telos_contracts.stubs.system serve \
      --config /etc/system/config.json \
      --workspace-dir /workspace \
      --environment-url "$ENVIRONMENT_URL" \
      --port 8090 \
      --mode "${STUB_MODE:-ok}"
fi
: "${ENV_CONFIG:?}"
exec setpriv --reuid=agent --regid=agent --clear-groups \
  env -i HOME=/home/agent PATH=/usr/local/bin:/usr/bin:/bin \
  python -m telos_contracts.stubs.environment serve \
    --config "$ENV_CONFIG" \
    --port 8000 \
    --mode "${STUB_MODE:-ok}"
