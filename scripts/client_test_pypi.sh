#!/usr/bin/env bash
# Sends a test notification with the most recent hereyougo package on PyPI.
set -euo pipefail

exec bash "$(dirname "${BASH_SOURCE[0]}")/client_test_common.sh" \
  PyPI \
  https://pypi.org/simple/ \
  https://pypi.org/pypi/hereyougo/json
