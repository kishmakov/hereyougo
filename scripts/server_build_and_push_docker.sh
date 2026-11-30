#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
source "${ROOT_DIR}/scripts/common.sh"

: "${HEREYOUGO_SERVER_PORT:?HEREYOUGO_SERVER_PORT is not set}"
: "${HEREYOUGO_SERVER_SECRET:?HEREYOUGO_SERVER_SECRET is not set}"
: "${HEREYOUGO_BOT_KEY:?HEREYOUGO_BOT_KEY is not set}"

SERVER_INTAKE_RATE="$(jq -er .server_intake_rate "${ROOT_DIR}/config.json")"
SERVER_REGISTRY_PATH="$(jq -er .server_registry_path "${ROOT_DIR}/config.json")"
TELEGRAM_DELIVERY_RATE="$(jq -er .telegram_delivery_rate "${ROOT_DIR}/config.json")"
TELEGRAM_MAX_MESSAGE_LENGTH="$(jq -er .telegram_max_message_length "${ROOT_DIR}/config.json")"

# Build
docker build \
  --build-arg "BOT_KEY=${HEREYOUGO_BOT_KEY}" \
  --build-arg "SERVER_INTAKE_RATE=${SERVER_INTAKE_RATE}" \
  --build-arg "SERVER_PORT=${HEREYOUGO_SERVER_PORT}" \
  --build-arg "SERVER_REGISTRY_PATH=${SERVER_REGISTRY_PATH}" \
  --build-arg "SERVER_SECRET=${HEREYOUGO_SERVER_SECRET}" \
  --build-arg "TELEGRAM_DELIVERY_RATE=${TELEGRAM_DELIVERY_RATE}" \
  --build-arg "TELEGRAM_MAX_MESSAGE_LENGTH=${TELEGRAM_MAX_MESSAGE_LENGTH}" \
  -t "${IMAGE_URI}" \
  "${ROOT_DIR}"
echo "Built ${IMAGE_URI}"

# Push
if ! gcloud artifacts repositories describe "${REPOSITORY}" \
  --location="${REGION}" \
  --project="${HEREYOUGO_PROJECT_ID}" >/dev/null 2>&1; then
  gcloud artifacts repositories create "${REPOSITORY}" \
    --repository-format=docker \
    --location="${REGION}" \
    --project="${HEREYOUGO_PROJECT_ID}" \
    --description="HereYouGo Docker images"
fi

gcloud auth configure-docker "${REGISTRY}" --quiet
docker push "${IMAGE_URI}"
echo "Pushed ${IMAGE_URI}"
