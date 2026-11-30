#!/usr/bin/env bash
# Usage: ./server_check_user_registered.sh <user_id>
# Exits 0 if registered, 1 if not, 2 on usage error.
set -euo pipefail

: "${HEREYOUGO_SERVER_SECRET:?HEREYOUGO_SERVER_SECRET is not set}"

SSH_TARGET="${SSH_TARGET:-GC}"
ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
REMOTE_DATA_DIR="${REMOTE_DATA_DIR:-$(jq -r .server_data_dir "${ROOT_DIR}/config.json")}"

if [[ $# -ne 1 ]]; then
  echo "Usage: $0 <user_id>" >&2
  exit 2
fi
USER_ID="$1"

# Same hashing as server.user_id_hash: sha256(secret + user_id).
USER_ID_HASH="$(printf '%s%s' "${HEREYOUGO_SERVER_SECRET}" "${USER_ID}" | sha256sum | cut -d' ' -f1)"

status=0
ssh "${SSH_TARGET}" "python3 - '${REMOTE_DATA_DIR}/registry.sqlite3' '${USER_ID_HASH}'" <<'EOF' || status=$?
import sqlite3
import sys

db_path, user_id_hash = sys.argv[1], bytes.fromhex(sys.argv[2])
connection = sqlite3.connect(f"file:{db_path}?mode=ro", uri=True)
row = connection.execute(
    "SELECT 1 FROM registrations WHERE user_id_hash = ?", (user_id_hash,)
).fetchone()
sys.exit(0 if row else 1)
EOF

case "${status}" in
  0) echo "Registered: ${USER_ID}" ;;
  1) echo "Not registered: ${USER_ID}" ;;
esac
exit "${status}"
