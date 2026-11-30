#!/usr/bin/env bash
# Usage: scripts/server_init_db.sh
# 1. Copies the registry DB from the VM into the current directory (if it exists).
# 2. Replaces it on the VM with a clean DB built from db/migrations/*.sql.
# The server container is stopped meanwhile and started again at the end.
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
source "${ROOT_DIR}/scripts/common.sh"

SSH_TARGET="${SSH_TARGET:-GC}"
SERVER_DATA_DIR="$(jq -er .server_data_dir "${ROOT_DIR}/config.json")"
DB_NAME="$(basename "$(jq -er .server_registry_path "${ROOT_DIR}/config.json")")"
REMOTE_DB="${SERVER_DATA_DIR}/${DB_NAME}"
LOCAL_DB="${PWD}/${DB_NAME%.sqlite3}-$(date +%Y%m%d-%H%M%S).sqlite3"

shopt -s nullglob
MIGRATIONS=("${ROOT_DIR}"/db/migrations/*.sql)
if (( ${#MIGRATIONS[@]} == 0 )); then
  echo "No migrations found in ${ROOT_DIR}/db/migrations" >&2
  exit 1
fi

WORK_DIR="$(mktemp -d)"
REMOTE_TMP=""
CONTAINER_EXISTS=false

cleanup() {
  rm -rf "${WORK_DIR}"
  if [[ -n "${REMOTE_TMP}" ]]; then
    ssh "${SSH_TARGET}" "rm -f '${REMOTE_TMP}'" || true
  fi
  if [[ "${CONTAINER_EXISTS}" == "true" ]]; then
    ssh "${SSH_TARGET}" "docker start '${CONTAINER_NAME}' >/dev/null" \
      && echo "Started ${CONTAINER_NAME} on ${SSH_TARGET}"
  fi
}
trap cleanup EXIT

# Stop the server so nothing touches the DB while it is copied and replaced.
if ssh "${SSH_TARGET}" "docker inspect '${CONTAINER_NAME}' >/dev/null 2>&1"; then
  CONTAINER_EXISTS=true
  ssh "${SSH_TARGET}" "docker stop '${CONTAINER_NAME}' >/dev/null"
  echo "Stopped ${CONTAINER_NAME} on ${SSH_TARGET}"
fi

# 1. Copy the existing DB (including WAL content) as a single self-contained file.
if ssh "${SSH_TARGET}" "sudo test -e '${REMOTE_DB}'"; then
  ssh "${SSH_TARGET}" "sudo python3 - '${REMOTE_DB}'" > "${WORK_DIR}/copy.sqlite3" <<'PY'
import os
import sqlite3
import sys
import tempfile

source = sqlite3.connect(f"file:{sys.argv[1]}?mode=ro", uri=True)
with tempfile.TemporaryDirectory() as directory:
    path = os.path.join(directory, "copy.sqlite3")
    target = sqlite3.connect(path)
    source.backup(target)
    target.execute("PRAGMA journal_mode = DELETE")
    target.close()
    with open(path, "rb") as copy:
        sys.stdout.buffer.write(copy.read())
PY
  python3 - "${WORK_DIR}/copy.sqlite3" <<'PY'
import sqlite3
import sys

result = sqlite3.connect(sys.argv[1]).execute("PRAGMA integrity_check").fetchone()[0]
if result != "ok":
    sys.exit(f"Integrity check of the copied DB failed: {result}")
PY
  mv "${WORK_DIR}/copy.sqlite3" "${LOCAL_DB}"
  echo "Copied ${SSH_TARGET}:${REMOTE_DB} to ${LOCAL_DB}"
else
  echo "No DB at ${SSH_TARGET}:${REMOTE_DB}, nothing to copy"
fi

# 2. Build a clean DB locally from the migrations and install it on the VM.
SCHEMA_VERSION="$(python3 - "${WORK_DIR}/clean.sqlite3" "${MIGRATIONS[@]}" <<'PY'
import sqlite3
import sys
from pathlib import Path

connection = sqlite3.connect(sys.argv[1])
for migration in sys.argv[2:]:
    connection.executescript(Path(migration).read_text())
print(connection.execute("PRAGMA user_version").fetchone()[0])
connection.close()
PY
)"

REMOTE_TMP="$(ssh "${SSH_TARGET}" mktemp)"
ssh "${SSH_TARGET}" "cat > '${REMOTE_TMP}'" < "${WORK_DIR}/clean.sqlite3"
ssh "${SSH_TARGET}" "sudo mkdir -p '${SERVER_DATA_DIR}' \
  && sudo rm -f '${REMOTE_DB}' '${REMOTE_DB}-wal' '${REMOTE_DB}-shm' \
  && sudo install -m 644 -o root -g root '${REMOTE_TMP}' '${REMOTE_DB}'"
echo "Created clean DB (schema version ${SCHEMA_VERSION}) at ${SSH_TARGET}:${REMOTE_DB}"
