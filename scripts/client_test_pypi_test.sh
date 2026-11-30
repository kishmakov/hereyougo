#!/usr/bin/env bash
# Sends a test notification to NOTIFICATION_ID with the most recent hereyougo package
# published on TestPyPI. Check the notification manually in Telegram.
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
TEST_PYPI_INDEX="https://test.pypi.org/simple/"
TEST_PYPI_JSON="https://test.pypi.org/pypi/hereyougo/json"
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
VERSION="$(curl -fsS "${TEST_PYPI_JSON}" | python3 -c 'import json, sys; print(json.load(sys.stdin)["info"]["version"])')"
echo "==> Latest hereyougo on TestPyPI: ${VERSION}"

echo "==> Creating clean environment"
python3 -m venv "${WORK_DIR}/venv"
PYTHON="${WORK_DIR}/venv/bin/python"
"${PYTHON}" -m pip install --quiet --no-cache-dir \
  --index-url "${TEST_PYPI_INDEX}" \
  "hereyougo==${VERSION}"

echo "==> Sending test notification to ${NOTIFICATION_ID}"
# Run outside the source tree so the installed package is what gets used.
(
  cd "${WORK_DIR}"
  "${PYTHON}" -c "
from hereyougo import telegram

telegram('${NOTIFICATION_ID}', 'Hello from HereYouGo ${VERSION}! Sent at $(date '+%Y-%m-%d %H:%M:%S %Z').')
"
)

echo "==> Done. Check Telegram for the notification."
