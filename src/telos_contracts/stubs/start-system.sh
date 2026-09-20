#!/bin/sh
# The startup script of the system stub image. It runs once. It reads the five variables,
# writes the configuration file read-only, and starts the stub as an unprivileged user.
# The stub reads no variable. `catalog` prints the catalog. Any other command runs as given.
set -eu
if [ "${1:-serve}" = catalog ]; then
  exec python -m telos_contracts.stubs.system catalog
fi
if [ "${1:-serve}" != serve ]; then
  exec "$@"
fi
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
