#!/bin/sh
# The startup script of the environment stub image. It runs once. It reads the three
# variables and starts the stub as an unprivileged user. `catalog` prints the catalog.
set -eu
if [ "${1:-serve}" = catalog ]; then
  exec python -m telos_contracts.stubs.environment catalog
fi
if [ "${1:-serve}" != serve ]; then
  exec "$@"
fi
: "${ARM_KEY:?}" "${ENV_CONFIG:?}" "${TELEMETRY_DIR:?}"
exec setpriv --reuid=telos --regid=telos --clear-groups \
  python -m telos_contracts.stubs.environment serve \
    --arm-key "$ARM_KEY" \
    --config "$ENV_CONFIG" \
    --telemetry-dir "$TELEMETRY_DIR" \
    --port 8000 \
    --mode "${STUB_MODE:-ok}"
