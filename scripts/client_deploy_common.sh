#!/usr/bin/env bash
# Build, test and upload the client package using the supplied repository settings.
set -euo pipefail

if (( $# != 6 )); then
  echo "Usage: $0 REPOSITORY UPLOAD_URL PROJECT_URL USERNAME TOKEN_NAME_VAR TOKEN_VALUE_VAR" >&2
  exit 2
fi

repository="$1"
upload_url="$2"
project_url="$3"
upload_username="$4"
token_name_var="$5"
token_value_var="$6"

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
PACKAGE_DIR="${ROOT_DIR}/python-package"

# Baked into the package by setup.py.
: "${HEREYOUGO_SERVER_IP:?HEREYOUGO_SERVER_IP is not set}"
: "${HEREYOUGO_SERVER_PORT:?HEREYOUGO_SERVER_PORT is not set}"
TELEGRAM_MAX_MESSAGE_LENGTH="$(jq -er .telegram_max_message_length "${ROOT_DIR}/config.json")"
export TELEGRAM_MAX_MESSAGE_LENGTH
token_name="${!token_name_var:?${token_name_var} is not set}"
token_value="${!token_value_var:?${token_value_var} is not set}"

WORK_DIR="$(mktemp -d)"
trap 'rm -rf "${WORK_DIR}"' EXIT

echo "==> Creating build environment"
python3 -m venv "${WORK_DIR}/venv"
PYTHON="${WORK_DIR}/venv/bin/python"
"${PYTHON}" -m pip install --quiet --upgrade pip build twine

echo "==> Building package"
rm -rf "${PACKAGE_DIR}/dist" "${PACKAGE_DIR}/build" "${PACKAGE_DIR}"/src/*.egg-info
"${PYTHON}" -m build "${PACKAGE_DIR}"
"${PYTHON}" -m twine check --strict "${PACKAGE_DIR}"/dist/*

echo "==> Testing built wheel"
"${PYTHON}" -m pip install --quiet "${PACKAGE_DIR}"/dist/*.whl
# Run outside the source tree so the installed wheel is what gets tested.
(
  cd "${WORK_DIR}"
  "${PYTHON}" -c 'import hereyougo._server as s; assert s.HOST and s.PORT and s.MAX_MESSAGE_LENGTH, "server settings not baked"'
  "${PYTHON}" -m unittest discover -s "${PACKAGE_DIR}/tests" -t "${PACKAGE_DIR}/tests" -v
)

echo "==> Uploading to ${repository} using token '${token_name}'"
TWINE_USERNAME="${upload_username}" \
TWINE_PASSWORD="${token_value}" \
  "${PYTHON}" -m twine upload \
    --non-interactive \
    --repository-url "${upload_url}" \
    "${PACKAGE_DIR}"/dist/*

echo "Deployed to ${project_url}"
