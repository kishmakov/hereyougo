#!/usr/bin/env bash
# Checks whether a user_id is registered in the database on the VM.
# Usage: ./server_check_user_registered.sh <user_id>
# Exits 0 if registered, 1 if not, 2 on usage error.
# Note: an ID the server would reject as invalid is reported as "Not registered".
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
source "${ROOT_DIR}/scripts/common.sh"

SSH_TARGET="${SSH_TARGET:-GC}"

if [[ $# -ne 1 ]]; then
  echo "Usage: $0 <user_id>" >&2
  exit 2
fi
USER_ID="$1"

# The user_id travels over stdin, so it never passes through the remote shell.
# The lookup reuses the server's own hashing with the container's REGISTRY_SECRET.
printf '%s' "${USER_ID}" | ssh "${SSH_TARGET}" \
  "docker exec -i -w /app '${CONTAINER_NAME}' python -c '
import sys
import server

user_id = sys.stdin.read()
if server.resolve_chat_id(user_id) is None:
    print(f\"Not registered: {user_id}\")
    sys.exit(1)
print(f\"Registered: {user_id}\")
'"
