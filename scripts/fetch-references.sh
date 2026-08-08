#!/usr/bin/env bash
# Clone the third-party reference repos into references/repos/.
# These are deliberately NOT committed to this repo — see .gitignore.
# Roles and license notes for each are in PROJECT_SUMMARY.md.
set -euo pipefail

cd "$(dirname "$0")/.."
mkdir -p references/repos
cd references/repos

clone() {
  local url="$1" dir="$2"
  if [ -d "$dir" ]; then
    echo "skip  $dir (already present)"
  else
    echo "clone $dir"
    git clone --depth 1 "$url" "$dir"
  fi
}

# PRIMARY SOURCE — the compiler/transport/sample tooling we build on. MIT.
clone https://github.com/kmorrill/ep-series-sysex.git      ep-series-sysex

# Prior art, cross-reference only.
clone https://github.com/ZacharySBrown/ep133-ppak.git      ep133-ppak          # MIT
clone https://github.com/icherniukh/ep133-krate.git        ep133-krate         # MIT
clone https://github.com/benjaminr/mcp-koii.git            mcp-koii            # MIT
clone https://github.com/wmealing/KO2-SYSEX.git            KO2-SYSEX           # license unclear — reference only
clone https://github.com/garrettjwilke/ep_133_sample_tool.git ep_133_sample_tool

# AGPL-3.0 — read for behaviour, DO NOT copy code from it into this project.
clone https://github.com/phones24/ep133-export-to-daw.git  ep133-export-to-daw

echo
echo "Done. Verify the primary source still passes its offline suite:"
echo "  cd references/repos/ep-series-sysex && pip install -e '.[device]' && python3 tests/test_roundtrip.py"
