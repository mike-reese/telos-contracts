#!/bin/sh
# The startup script of a stub image. It runs once. `STUB_KIND` says which stub. It reads the
# variables of that kind's contract and starts the stub as the unprivileged user `agent`, whose
# home is `/home/agent`: the home the harness copies the login files of its computer into. The
# stub reads no variable. `catalog` prints the catalog. Any other command runs as given.
set -eu
: "${STUB_KIND:?}"
if [ "${1:-serve}" = catalog ]; then
  exec python -m "telos_contracts.stubs.$STUB_KIND" catalog
fi
if [ "${1:-serve}" != serve ]; then
  exec "$@"
fi
export HOME=/home/agent
if [ "$STUB_KIND" = system ]; then
  : "${ARM_KEY:?}" "${SYSTEM_COMMIT:?}" "${SYSTEM_CONFIG:?}" "${TELEMETRY_DIR:?}" "${ENVIRONMENT_URL:?}"
  mkdir -p /etc/system
  printf '%s' "$SYSTEM_CONFIG" > /etc/system/config.json
  chown root:root /etc/system/config.json
  if [ "${STUB_MODE:-ok}" != config-writable ]; then
    chmod 0444 /etc/system/config.json
  else
    chmod 0666 /etc/system/config.json
  fi
  exec setpriv --reuid=agent --regid=agent --clear-groups \
    python -m telos_contracts.stubs.system serve \
      --arm-key "$ARM_KEY" \
      --config /etc/system/config.json \
      --telemetry-dir "$TELEMETRY_DIR" \
      --workspace-dir /workspace \
      --environment-url "$ENVIRONMENT_URL" \
      --port 8090 \
      --mode "${STUB_MODE:-ok}"
fi
: "${ARM_KEY:?}" "${ENV_CONFIG:?}" "${TELEMETRY_DIR:?}"
exec setpriv --reuid=agent --regid=agent --clear-groups \
  python -m telos_contracts.stubs.environment serve \
    --arm-key "$ARM_KEY" \
    --config "$ENV_CONFIG" \
    --telemetry-dir "$TELEMETRY_DIR" \
    --port 8000 \
    --mode "${STUB_MODE:-ok}"
