#!/usr/bin/env bash
# Sends a test notification with the most recent hereyougo package on TestPyPI.
set -euo pipefail

exec bash "$(dirname "${BASH_SOURCE[0]}")/client_test_common.sh" \
  TestPyPI \
  https://test.pypi.org/simple/ \
  https://test.pypi.org/pypi/hereyougo/json
