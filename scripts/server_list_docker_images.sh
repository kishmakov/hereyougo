#!/usr/bin/env bash
# Usage: scripts/server_list_docker_images.sh
# Lists the 10 most recent server images in Artifact Registry, newest first.
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
source "${ROOT_DIR}/scripts/common.sh"

gcloud artifacts docker images list \
  "${REGISTRY}/${HEREYOUGO_PROJECT_ID}/${REPOSITORY}/${IMAGE_NAME}" \
  --include-tags \
  --sort-by=~CREATE_TIME \
  --limit=10 \
  --format="table(version.sub('sha256:', '').slice(0:12).join(''):label=DIGEST, tags.list():label=TAGS, createTime.date('%Y-%m-%d %H:%M:%S'):label='CREATED (UTC)')"
