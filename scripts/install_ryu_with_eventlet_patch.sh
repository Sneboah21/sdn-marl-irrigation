#!/usr/bin/env bash
set -euo pipefail

python_bin="${PYTHON:-python}"

"$python_bin" -m pip install "$@"
"$python_bin" "$(dirname "$0")/patch_ryu_eventlet_compat.py"
