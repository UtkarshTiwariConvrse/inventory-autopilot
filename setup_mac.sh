#!/bin/bash
# Inventory Autopilot setup for macOS. In Terminal, from this folder:  bash setup_mac.sh
set -e
cd "$(dirname "$0")"
ROOT="$(pwd)"
echo "1/4 Python libraries"
command -v python3 >/dev/null || { echo "Python 3 not found. Install it from python.org, then run this again."; exit 1; }
python3 -m pip install --user -r requirements.txt
echo "2/4 Login file"
[ -f .env.local ] || { cp .env.local.example .env.local; echo "   Created .env.local - open it and fill the staging email and password."; }
echo "3/4 Claude Code skill"
mkdir -p "$HOME/.claude/skills/inventory-autopilot"
sed "s#{{ENGINE_DIR}}#$ROOT#g" skill/inventory-autopilot/SKILL.md > "$HOME/.claude/skills/inventory-autopilot/SKILL.md"
echo "   Installed: in Claude Code type /inventory-autopilot"
echo "4/4 Health check"
python3 engine/doctor.py
