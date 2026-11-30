#!/usr/bin/env bash
# Usage: ./server_check_notification_id_registered.sh <notification_id>
# Exits 0 if registered, 1 if not, 2 on usage error.
set -euo pipefail

: "${HEREYOUGO_SERVER_SECRET:?HEREYOUGO_SERVER_SECRET is not set}"

SSH_TARGET="${SSH_TARGET:-GC}"
ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
REMOTE_DATA_DIR="${REMOTE_DATA_DIR:-$(jq -r .server_data_dir "${ROOT_DIR}/config.json")}"

if [[ $# -ne 1 ]]; then
  echo "Usage: $0 <notification_id>" >&2
  exit 2
fi
NOTIFICATION_ID="$1"

# Same hashing as server.notification_id_hash: sha256(secret + notification_id).
NOTIFICATION_ID_HASH="$(printf '%s%s' "${HEREYOUGO_SERVER_SECRET}" "${NOTIFICATION_ID}" | sha256sum | cut -d' ' -f1)"

status=0
ssh "${SSH_TARGET}" "sudo python3 - '${REMOTE_DATA_DIR}/registry.sqlite3' '${NOTIFICATION_ID_HASH}'" <<'EOF' || status=$?
import sqlite3
import sys

db_path, notification_id_hash = sys.argv[1], bytes.fromhex(sys.argv[2])
connection = sqlite3.connect(f"file:{db_path}?mode=ro", uri=True)
row = connection.execute(
    "SELECT 1 FROM registrations WHERE notification_id_hash = ?", (notification_id_hash,)
).fetchone()
sys.exit(0 if row else 1)
EOF

case "${status}" in
  0) echo "Registered: ${NOTIFICATION_ID}" ;;
  1) echo "Not registered: ${NOTIFICATION_ID}" ;;
esac
exit "${status}"
