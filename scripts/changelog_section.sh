#!/usr/bin/env bash
# Print the CHANGELOG.md section of version $1 (without its heading).
set -euo pipefail
awk -v v="$1" '
  /^## \[/ { if (found) exit; found = index($0, "## [" v "]") == 1; next }
  /^\[[^]]+\]: / { next }
  found
' "${2:-CHANGELOG.md}"
