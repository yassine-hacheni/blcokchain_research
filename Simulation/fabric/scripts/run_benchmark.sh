#!/usr/bin/env bash
#
# TrustChain-IoT -- run the real-Fabric anchor benchmark.
#
# Installs client npm dependencies when fabric/client/node_modules is missing
# (unless FABRIC_SKIP_INSTALL=1) and forwards all arguments to benchmark.js.
#
# Examples:
#   bash fabric/scripts/run_benchmark.sh --n 50 --concurrency 1
#   bash fabric/scripts/run_benchmark.sh --n 100 --concurrency 4 --out-dir results/fabric/c4
#   FABRIC_COMMIT_TIMEOUT_MS=15000 bash fabric/scripts/run_benchmark.sh --n 50 --outage-test
#
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
FABRIC_DIR="$(cd "${SCRIPT_DIR}/.." && pwd)"
CLIENT_DIR="${FABRIC_CLIENT_DIR:-${FABRIC_DIR}/client}"
NODE_BIN="${NODE_BIN:-node}"
NPM_BIN="${NPM_BIN:-npm}"

usage() {
  cat <<EOF
Usage: $(basename "$0") [benchmark.js options]

Runs fabric/client/benchmark.js. All options are forwarded, e.g.:
  --n 50 --concurrency 1 --out-dir results/fabric
  --outage-test --outage-after 20 --outage-count 10 --outage-wait-ms 20000

Environment:
  FABRIC_CLIENT_DIR     client directory (default: ${CLIENT_DIR})
  NODE_BIN              node binary (default: node)
  NPM_BIN               npm binary (default: npm)
  FABRIC_SKIP_INSTALL   set to 1 to skip 'npm install' when node_modules is missing
  (plus FABRIC_* connection variables, see fabric/README.md)

Run 'node fabric/client/benchmark.js --help' for the full option list.
EOF
}

show_help=false
for arg in "$@"; do
  case "$arg" in
    -h|--help) show_help=true ;;
  esac
done

if [ "$show_help" = true ]; then
  usage
  echo
  if [ -d "${CLIENT_DIR}/node_modules" ] || [ -f "${CLIENT_DIR}/benchmark.js" ]; then
    ( cd "${CLIENT_DIR}" && "${NODE_BIN}" benchmark.js --help ) || true
  fi
  exit 0
fi

[ -d "${CLIENT_DIR}" ] || { echo "[benchmark] ERROR: client dir not found: ${CLIENT_DIR}" >&2; exit 1; }
command -v "${NODE_BIN}" >/dev/null 2>&1 || { echo "[benchmark] ERROR: node binary not found: ${NODE_BIN}" >&2; exit 1; }

if [ "${FABRIC_SKIP_INSTALL:-0}" != "1" ] && [ ! -d "${CLIENT_DIR}/node_modules" ]; then
  command -v "${NPM_BIN}" >/dev/null 2>&1 || { echo "[benchmark] ERROR: npm not found (needed to install client dependencies)" >&2; exit 1; }
  echo "[benchmark] Installing client dependencies in ${CLIENT_DIR} ..."
  ( cd "${CLIENT_DIR}" && "${NPM_BIN}" install --no-audit --no-fund )
fi

cd "${CLIENT_DIR}"
exec "${NODE_BIN}" benchmark.js "$@"
