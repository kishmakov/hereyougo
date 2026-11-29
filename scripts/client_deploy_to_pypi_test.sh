#!/usr/bin/env bash
# Build, test and upload the hereyougo Python package to TestPyPI.
set -euo pipefail

exec bash "$(dirname "${BASH_SOURCE[0]}")/client_deploy_common.sh" \
  TestPyPI \
  https://test.pypi.org/legacy/ \
  https://test.pypi.org/project/hereyougo/ \
  __token__ \
  PYPI_TEST_TOKEN_NAME \
  PYPI_TEST_TOKEN_VALUE
