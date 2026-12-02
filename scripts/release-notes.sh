#!/usr/bin/env bash
# Print the CHANGELOG.md section of a version (without its title), for the GitHub release notes.
# Usage: scripts/release-notes.sh 1.0.0
set -euo pipefail

version="${1:?usage: $0 <version>}"
awk -v title="## [$version]" '
  index($0, title) == 1 { found = 1; next }
  found && /^## \[/ { exit }
  found && /^\[[^]]+\]: / { next }
  found { print }
' CHANGELOG.md | sed -e '/./,$!d'
