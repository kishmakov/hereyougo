#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
source "${ROOT_DIR}/scripts/common.sh"

: "${HEREYOUGO_SERVER_PORT:?HEREYOUGO_SERVER_PORT is not set}"
: "${HEREYOUGO_SERVER_SECRET:?HEREYOUGO_SERVER_SECRET is not set}"
: "${HEREYOUGO_BOT_KEY:?HEREYOUGO_BOT_KEY is not set}"

DELIVERY_RATE="$(jq -er .delivery_rate "${ROOT_DIR}/config.json")"
DELIVERY_WORKERS="$(jq -er .delivery_workers "${ROOT_DIR}/config.json")"

docker build \
  --build-arg "HEREYOUGO_SERVER_PORT=${HEREYOUGO_SERVER_PORT}" \
  --build-arg "HEREYOUGO_SERVER_SECRET=${HEREYOUGO_SERVER_SECRET}" \
  --build-arg "HEREYOUGO_BOT_KEY=${HEREYOUGO_BOT_KEY}" \
  --build-arg "DELIVERY_RATE=${DELIVERY_RATE}" \
  --build-arg "DELIVERY_WORKERS=${DELIVERY_WORKERS}" \
  -t "${IMAGE_URI}" \
  "${ROOT_DIR}"
echo "Built ${IMAGE_URI}"
