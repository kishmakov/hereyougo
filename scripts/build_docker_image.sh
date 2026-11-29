#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
source "${ROOT_DIR}/scripts/common.sh"

: "${HEREYOUGO_SERVER_PORT:?HEREYOUGO_SERVER_PORT is not set}"
: "${HEREYOUGO_SERVER_SECRET:?HEREYOUGO_SERVER_SECRET is not set}"

docker build \
  --build-arg "HEREYOUGO_SERVER_PORT=${HEREYOUGO_SERVER_PORT}" \
  --build-arg "HEREYOUGO_SERVER_SECRET=${HEREYOUGO_SERVER_SECRET}" \
  -t "${IMAGE_URI}" \
  "${ROOT_DIR}"
echo "Built ${IMAGE_URI}"
