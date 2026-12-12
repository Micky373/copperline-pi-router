#!/usr/bin/env bash
# One command: install the PINNED Pi and the Copperline router plugin into one folder (default ~/.copperline).
#
#   tools/install_plugin.sh [TARGET_DIR]
#
# What it does:
#   1. installs Pi 1.9.1 from npm into TARGET_DIR/pi (scripts disabled), and checks `pi --version` says 1.9.1;
#   2. copies the plugin (router, shim) and the policy into TARGET_DIR/plugin and TARGET_DIR/policy;
#   3. writes TARGET_DIR/bin/pi-routed, which is `pi` with the plugin loaded (`--extension .../index.ts`).
#
# SAFETY: Pi has no permission prompts, so it can edit and delete anything the user can. Do not point pi-routed
# at real work on your own machine; the benchmark runs only inside Harbor's containers. Inside a container the
# Harbor adapter (harbor_adapter/copperline_pi.py) does these same three steps with the same folder layout.
set -euo pipefail
PI_VERSION=1.9.1
REPO="$(cd "$(dirname "$0")/.." && pwd)"
TARGET="${1:-$HOME/.copperline}"

command -v npm >/dev/null || { echo "npm is required (Node 22 or newer)"; exit 1; }
python3 -c "import yaml" 2>/dev/null || { echo "PyYAML is required: python3 -m pip install pyyaml"; exit 1; }

mkdir -p "$TARGET/bin" "$TARGET/plugin" "$TARGET/policy"
npm install --prefix "$TARGET/pi" --ignore-scripts --no-audit --no-fund "@earendil-works/pi-coding-agent@$PI_VERSION" >/dev/null
PI="$TARGET/pi/node_modules/.bin/pi"
GOT="$("$PI" --version 2>/dev/null | tail -n 1 | tr -d '[:space:]')"
[ "$GOT" = "$PI_VERSION" ] || { echo "expected Pi $PI_VERSION but got '$GOT'"; exit 1; }

rm -rf "$TARGET/plugin/router" "$TARGET/plugin/shim" "$TARGET/policy"
cp -r "$REPO/plugin/router" "$REPO/plugin/shim" "$TARGET/plugin/"
cp -r "$REPO/policy" "$TARGET/policy"
find "$TARGET" -name __pycache__ -type d -prune -exec rm -rf {} +

cat > "$TARGET/bin/pi-routed" <<LAUNCH
#!/usr/bin/env bash
# Pi $PI_VERSION with the Copperline router plugin loaded. Settings: ROUTER_* variables (see plugin/shim/index.ts).
export ROUTER_POLICY="\${ROUTER_POLICY:-$TARGET/policy/policy.yaml}"
exec "$PI" --extension "$TARGET/plugin/shim/index.ts" "\$@"
LAUNCH
chmod +x "$TARGET/bin/pi-routed"
echo "installed: Pi $GOT + router plugin in $TARGET"
echo "run:       $TARGET/bin/pi-routed --version     (use it only inside a sandbox; see the safety note in this script)"
