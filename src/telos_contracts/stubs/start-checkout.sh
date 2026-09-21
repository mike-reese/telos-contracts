#!/bin/sh
# The startup script of a stub image. It runs once. `STUB_KIND` says which stub. It reads the
# variables of that kind's contract and starts the stub as an unprivileged user. The stub
# reads no variable. `catalog` prints the catalog. Any other command runs as given.
set -eu
: "${STUB_KIND:?}"
if [ "${1:-serve}" = catalog ]; then
  exec python -m "telos_contracts.stubs.$STUB_KIND" catalog
fi
if [ "${1:-serve}" != serve ]; then
  exec "$@"
fi
if [ "$STUB_KIND" = system ]; then
  : "${ARM_KEY:?}" "${TELOS_COMMIT:?}" "${TELOS_CONFIG:?}" "${TELEMETRY_DIR:?}" "${ENVIRONMENT_URL:?}"
  mkdir -p /etc/telos
  printf '%s' "$TELOS_CONFIG" > /etc/telos/config.json
  chown root:root /etc/telos/config.json
  if [ "${STUB_MODE:-ok}" != config-writable ]; then
    chmod 0444 /etc/telos/config.json
  else
    chmod 0666 /etc/telos/config.json
  fi
  exec setpriv --reuid=telos --regid=telos --clear-groups \
    python -m telos_contracts.stubs.system serve \
      --arm-key "$ARM_KEY" \
      --config /etc/telos/config.json \
      --telemetry-dir "$TELEMETRY_DIR" \
      --workspace-dir /workspace \
      --environment-url "$ENVIRONMENT_URL" \
      --port 8090 \
      --mode "${STUB_MODE:-ok}"
fi
: "${ARM_KEY:?}" "${ENV_CONFIG:?}" "${TELEMETRY_DIR:?}"
exec setpriv --reuid=telos --regid=telos --clear-groups \
  python -m telos_contracts.stubs.environment serve \
    --arm-key "$ARM_KEY" \
    --config "$ENV_CONFIG" \
    --telemetry-dir "$TELEMETRY_DIR" \
    --port 8000 \
    --mode "${STUB_MODE:-ok}"
