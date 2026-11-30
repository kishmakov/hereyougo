#!/usr/bin/env bash
# Usage: scripts/server_deploy_docker_image.sh [DIGEST]
#   (none)     deploy the image tagged latest
#   DIGEST     deploy that image; a full sha256:... digest or a unique hex
#              prefix of one, as shown by scripts/server_list_docker_images.sh
# Always (re)deploys: the running container is removed and a new one is
# started, even if it already runs the requested image.
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
source "${ROOT_DIR}/scripts/common.sh"

: "${HEREYOUGO_SERVER_PORT:?HEREYOUGO_SERVER_PORT is not set}"

SSH_TARGET="${SSH_TARGET:-GC}"
SERVER_DATA_DIR="$(jq -er .server_data_dir "${ROOT_DIR}/config.json")"
SERVER_LOG_PATH="$(jq -er .server_log_path "${ROOT_DIR}/config.json")"
# The log directory is mounted at /log; the server writes to the same file name there.
CONTAINER_LOG_PATH="/log/$(basename "${SERVER_LOG_PATH}")"

wait_until_running() {
  for _ in $(seq 1 10); do
    if [[ "$(ssh "${SSH_TARGET}" "docker inspect -f '{{.State.Running}}' '${CONTAINER_NAME}'" 2>/dev/null)" == "true" ]]; then
      sleep 2
      ssh "${SSH_TARGET}" "docker logs --tail 5 '${CONTAINER_NAME}'"
      return 0
    fi
    sleep 1
  done
  echo "Container ${CONTAINER_NAME} is not running on ${SSH_TARGET}" >&2
  ssh "${SSH_TARGET}" "docker logs --tail 20 '${CONTAINER_NAME}'" >&2 || true
  return 1
}

if (( $# > 1 )); then
  echo "Usage: $0 [DIGEST]" >&2
  exit 2
fi

# Resolve a (possibly shortened) digest to the full one and deploy by digest.
if (( $# == 1 )); then
  prefix="${1#sha256:}"
  if [[ ! "${prefix}" =~ ^[0-9a-f]{1,64}$ ]]; then
    echo "Invalid digest: $1" >&2
    exit 2
  fi
  mapfile -t matches < <(
    gcloud artifacts docker images list \
      "${REGISTRY}/${HEREYOUGO_PROJECT_ID}/${REPOSITORY}/${IMAGE_NAME}" \
      --format='value(version)' 2>/dev/null \
      | grep "^sha256:${prefix}" || true
  )
  if (( ${#matches[@]} != 1 )); then
    echo "Digest $1 matches ${#matches[@]} images; see scripts/server_list_docker_images.sh" >&2
    exit 1
  fi
  IMAGE_URI="${REGISTRY}/${HEREYOUGO_PROJECT_ID}/${REPOSITORY}/${IMAGE_NAME}@${matches[0]}"
fi

gcloud auth print-access-token | ssh "${SSH_TARGET}" \
  "docker login -u oauth2accesstoken --password-stdin https://${REGISTRY}"

ssh "${SSH_TARGET}" "docker pull '${IMAGE_URI}'"
ssh "${SSH_TARGET}" "
  docker rm -f '${CONTAINER_NAME}' >/dev/null 2>&1 || true
  docker run -d \
    --name '${CONTAINER_NAME}' \
    --restart unless-stopped \
    -v '${SERVER_DATA_DIR}:/data' \
    -v '$(dirname "${SERVER_LOG_PATH}"):/log' \
    -e 'SERVER_LOG_PATH=${CONTAINER_LOG_PATH}' \
    -p '${HEREYOUGO_SERVER_PORT}:${HEREYOUGO_SERVER_PORT}' \
    '${IMAGE_URI}'
"

wait_until_running
echo "Deployed ${IMAGE_URI} to ${SSH_TARGET} as ${CONTAINER_NAME}"
