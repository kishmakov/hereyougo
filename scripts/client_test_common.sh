#!/usr/bin/env bash
# Sends a test notification to NOTIFICATION_ID with the most recent hereyougo package
# published on the given package index. Check the notification manually in Telegram.
set -euo pipefail

if (( $# != 3 )); then
  echo "Usage: $0 REPOSITORY INDEX_URL JSON_URL" >&2
  exit 2
fi

repository="$1"
index_url="$2"
json_url="$3"

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
NOTIFICATION_ID="KirillShmakov"

echo "==> Checking that ${NOTIFICATION_ID} is registered on the server"
if ! "${SCRIPT_DIR}/server_check_notification_id_registered.sh" "${NOTIFICATION_ID}"; then
  echo "ERROR: ${NOTIFICATION_ID} is not in the database; no notification would arrive." >&2
  exit 1
fi

WORK_DIR="$(mktemp -d)"
trap 'rm -rf "${WORK_DIR}"' EXIT

# Ask the JSON API for the latest version and pin it, so a stale index or
# pip cache cannot silently give us an older release.
VERSION="$(curl -fsS "${json_url}" | python3 -c 'import json, sys; print(json.load(sys.stdin)["info"]["version"])')"
echo "==> Latest hereyougo on ${repository}: ${VERSION}"

echo "==> Creating clean environment"
python3 -m venv "${WORK_DIR}/venv"
PYTHON="${WORK_DIR}/venv/bin/python"
"${PYTHON}" -m pip install --quiet --no-cache-dir \
  --index-url "${index_url}" \
  "hereyougo==${VERSION}"

echo "==> Sending test notification to ${NOTIFICATION_ID}"
# Run outside the source tree so the installed package is what gets used.
(
  cd "${WORK_DIR}"
  "${PYTHON}" -c "
from hereyougo import telegram

telegram('${NOTIFICATION_ID}', 'Hello from HereYouGo ${VERSION} (${repository})! Sent at $(date '+%Y-%m-%d %H:%M:%S %Z').')
"
)

echo "==> Done. Check Telegram for the notification."
