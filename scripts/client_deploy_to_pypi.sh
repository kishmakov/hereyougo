#!/usr/bin/env bash
# Build, test and upload the hereyougo Python package to PyPI.
set -euo pipefail

exec bash "$(dirname "${BASH_SOURCE[0]}")/client_deploy_common.sh" \
  PyPI \
  https://upload.pypi.org/legacy/ \
  https://pypi.org/project/hereyougo/ \
  __token__ \
  PYPI_TOKEN_NAME \
  PYPI_TOKEN_VALUE
