#!/usr/bin/env bash
#
# TrustChain-IoT -- start the fabric-samples test-network and deploy the
# "anchor" JavaScript chaincode on Org1/Org2 (channel mychannel by default).
#
# Prerequisites:
#   - Docker + Docker Compose (daemon running)
#   - fabric-samples checkout with test-network and Fabric binaries
#     (peer, configtxgen, ...) either on PATH or in <fabric-samples>/bin.
#
# Environment overrides:
#   FABRIC_SAMPLES_DIR   fabric-samples checkout (default: <repo>/fabric-samples)
#   FABRIC_NETWORK_DIR   test-network directory (default: <samples>/test-network)
#   CHANNEL_NAME         channel name (default: mychannel)
#   CC_NAME              chaincode name (default: anchor)
#   CC_SRC_PATH          chaincode source dir (default: fabric/chaincode/anchor)
#   CC_LANG              chaincode language (default: javascript)
#   CC_VERSION           chaincode version for --upgrade (default: 1.0)
#   CC_SEQUENCE          chaincode sequence for --upgrade (default: 2 with --upgrade)
#
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
FABRIC_DIR="$(cd "${SCRIPT_DIR}/.." && pwd)"
REPO_ROOT="$(cd "${FABRIC_DIR}/.." && pwd)"

CHANNEL_NAME="${CHANNEL_NAME:-${FABRIC_CHANNEL:-mychannel}}"
CC_NAME="${CC_NAME:-anchor}"
CC_SRC_PATH="${CC_SRC_PATH:-${FABRIC_DIR}/chaincode/anchor}"
CC_LANG="${CC_LANG:-javascript}"
CC_VERSION="${CC_VERSION:-1.0}"
UPGRADE=false
CC_SEQUENCE_WAS_SET="${CC_SEQUENCE:+yes}"

usage() {
  cat <<EOF
Usage: $(basename "$0") [--upgrade] [--help]

Starts the local Hyperledger Fabric test network (if not already running) and
deploys the TrustChain-IoT anchor chaincode.

  --upgrade   Deploy a new chaincode version/sequence to an existing network
              (passes -ccv "\$CC_VERSION" -ccs "\$CC_SEQUENCE" to deployCC).
              Example: CC_VERSION=1.1 bash $(basename "$0") --upgrade
  -h, --help  Show this help.

Environment overrides:
  FABRIC_SAMPLES_DIR  fabric-samples checkout (default: ${REPO_ROOT}/fabric-samples)
  FABRIC_NETWORK_DIR  test-network dir (default: <FABRIC_SAMPLES_DIR>/test-network)
  CHANNEL_NAME        channel (default: mychannel)
  CC_NAME             chaincode name (default: anchor)
  CC_SRC_PATH         chaincode dir (default: ${FABRIC_DIR}/chaincode/anchor)
  CC_LANG             language (default: javascript)
  CC_VERSION          version for --upgrade (default: 1.0)
  CC_SEQUENCE         sequence for --upgrade (default: 2; override to 3, 4, ...)
EOF
}

info() { printf '[deploy] %s\n' "$*"; }
warn() { printf '[deploy] WARNING: %s\n' "$*" >&2; }
die() { printf '[deploy] ERROR: %s\n' "$*" >&2; exit 1; }

while [ $# -gt 0 ]; do
  case "$1" in
    --upgrade) UPGRADE=true ;;
    -h|--help) usage; exit 0 ;;
    *) usage >&2; die "Unknown option: $1" ;;
  esac
  shift
done

if [ "$UPGRADE" = true ] && [ -z "$CC_SEQUENCE_WAS_SET" ]; then
  CC_SEQUENCE=2
fi
CC_SEQUENCE="${CC_SEQUENCE:-1}"

# --- Locate fabric-samples / test-network -----------------------------------
if [ -n "${FABRIC_NETWORK_DIR:-}" ]; then
  NETWORK_DIR="$(cd "${FABRIC_NETWORK_DIR}" 2>/dev/null && pwd)" || die "FABRIC_NETWORK_DIR does not exist: ${FABRIC_NETWORK_DIR}"
  SAMPLES_DIR="$(cd "${NETWORK_DIR}/.." && pwd)"
elif [ -n "${FABRIC_SAMPLES_DIR:-}" ]; then
  SAMPLES_DIR="$(cd "${FABRIC_SAMPLES_DIR}" 2>/dev/null && pwd)" || die "FABRIC_SAMPLES_DIR does not exist: ${FABRIC_SAMPLES_DIR}"
  NETWORK_DIR="${SAMPLES_DIR}/test-network"
elif [ -d "${REPO_ROOT}/fabric-samples/test-network" ]; then
  SAMPLES_DIR="${REPO_ROOT}/fabric-samples"
  NETWORK_DIR="${SAMPLES_DIR}/test-network"
elif [ -d "${FABRIC_DIR}/fabric-samples/test-network" ]; then
  SAMPLES_DIR="${FABRIC_DIR}/fabric-samples"
  NETWORK_DIR="${SAMPLES_DIR}/test-network"
else
  SAMPLES_DIR="${REPO_ROOT}/fabric-samples"
  NETWORK_DIR="${SAMPLES_DIR}/test-network"
fi

# Use Fabric binaries shipped in fabric-samples/bin when present.
if [ -d "${SAMPLES_DIR}/bin" ]; then
  export PATH="${SAMPLES_DIR}/bin:${PATH}"
fi

[ -d "${NETWORK_DIR}" ] || die "test-network not found at ${NETWORK_DIR}. Clone fabric-samples next to the 'fabric' directory (${REPO_ROOT}/fabric-samples) or set FABRIC_NETWORK_DIR."
[ -x "${NETWORK_DIR}/network.sh" ] || die "network.sh not found or not executable in ${NETWORK_DIR}"
[ -f "${CC_SRC_PATH}/package.json" ] || die "Chaincode package.json not found in ${CC_SRC_PATH}"
[ -f "${CC_SRC_PATH}/index.js" ] || die "Chaincode index.js not found in ${CC_SRC_PATH}"
CC_SRC_PATH="$(cd "${CC_SRC_PATH}" && pwd)"

# --- Prerequisite checks ----------------------------------------------------
command -v docker >/dev/null 2>&1 || die "docker not found on PATH. Install Docker first."
docker info >/dev/null 2>&1 || die "Docker daemon is not reachable. Start Docker and retry."
if ! docker compose version >/dev/null 2>&1 && ! command -v docker-compose >/dev/null 2>&1; then
  die "Docker Compose (v2 plugin or docker-compose) is required."
fi
if ! command -v peer >/dev/null 2>&1; then
  die "Fabric 'peer' binary not found. Install Fabric binaries into ${SAMPLES_DIR}/bin (or add them to PATH). See fabric/README.md."
fi

info "test-network : ${NETWORK_DIR}"
info "channel      : ${CHANNEL_NAME}"
info "chaincode    : ${CC_NAME} (${CC_LANG}) from ${CC_SRC_PATH}"

# --- Start network if needed ------------------------------------------------
if [ "$(docker inspect -f '{{.State.Running}}' peer0.org1.example.com 2>/dev/null || true)" = "true" ]; then
  info "Network appears to be running (peer0.org1.example.com). Skipping 'network.sh up createChannel'."
  info "Assuming channel '${CHANNEL_NAME}' already exists."
elif docker ps -a --format '{{.Names}}' 2>/dev/null | grep -qx 'peer0.org1.example.com'; then
  die "Container peer0.org1.example.com exists but is not running. Run 'cd ${NETWORK_DIR} && ./network.sh down' (or 'docker start' the containers) and retry."
else
  info "Starting Fabric test network and creating channel '${CHANNEL_NAME}'..."
  ( cd "${NETWORK_DIR}" && ./network.sh up createChannel -c "${CHANNEL_NAME}" -ca )
fi

# --- Deploy chaincode -------------------------------------------------------
DEPLOY_ARGS=(-ccn "${CC_NAME}" -ccp "${CC_SRC_PATH}" -ccl "${CC_LANG}" -c "${CHANNEL_NAME}")
if [ "$UPGRADE" = true ]; then
  info "Deploying upgrade: version=${CC_VERSION}, sequence=${CC_SEQUENCE}"
  DEPLOY_ARGS+=(-ccv "${CC_VERSION}" -ccs "${CC_SEQUENCE}")
fi

info "Running network.sh deployCC ${DEPLOY_ARGS[*]}"
set +e
DEPLOY_OUTPUT="$( cd "${NETWORK_DIR}" && ./network.sh deployCC "${DEPLOY_ARGS[@]}" 2>&1 )"
DEPLOY_STATUS=$?
set -e
printf '%s\n' "${DEPLOY_OUTPUT}"

if [ "${DEPLOY_STATUS}" -ne 0 ]; then
  if [ "$UPGRADE" = false ] && printf '%s' "${DEPLOY_OUTPUT}" | grep -qiE 'already successfully committed|already committed|already exists|definition already exists'; then
    warn "Chaincode '${CC_NAME}' looks like it is already deployed on '${CHANNEL_NAME}'; nothing to do."
    warn "To deploy a new version: CC_VERSION=1.1 bash $0 --upgrade"
    exit 0
  fi
  die "Chaincode deployment failed (exit ${DEPLOY_STATUS}). See output above."
fi

cat <<EOF

[deploy] Done.
  Network dir : ${NETWORK_DIR}
  Channel     : ${CHANNEL_NAME}
  Chaincode   : ${CC_NAME}

Next steps:
  # Offline chaincode unit tests (no Docker needed):
  (cd fabric/chaincode/anchor && npm test)

  # Client dependencies and CLI smoke test (from repo root):
  (cd fabric/client && npm install)
  node fabric/client/cli.js submit --seq 1 --root \$(openssl rand -hex 32) \\
       --n 10 --sealed-at "\$(date -u +%Y-%m-%dT%H:%M:%SZ)" --gateway-id gw-org1-001
  node fabric/client/cli.js query --seq 1

  # Benchmark:
  bash fabric/scripts/run_benchmark.sh --n 50 --concurrency 1

If you use a non-default channel or chaincode name, export FABRIC_CHANNEL /
FABRIC_CHAINCODE before running the client.
EOF
