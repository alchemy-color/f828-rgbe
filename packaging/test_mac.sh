#!/bin/bash
# Unzips the Mac download, opens it as a user does, looks at it, quits it: its server must start and end with it.
set -euo pipefail
d=$(mktemp -d); ditto -x -k "$1" "$d"; mkdir -p out; codesign --verify --strict "$d/F828 RGBE.app"; open "$d/F828 RGBE.app"
for i in $(seq 60); do curl -sf http://127.0.0.1:8828/api/config > /dev/null && break; sleep 1; done
curl -sf http://127.0.0.1:8828/api/config | python3 -c 'import json,sys; c = json.load(sys.stdin); print("started; folders", c["folders"], "| show:", c["show"]); assert c["folders"] == [] and c["show"] == "Show in Finder" and not c["window"]'
sleep 6; screencapture -x out/window.png || echo "no screenshot here"
pkill -x "F828 RGBE"
for i in $(seq 15); do pgrep -f server/f828-rgbe > /dev/null || { echo "its server ended with it"; exit 0; }; sleep 1; done
echo "FAILED: the server is still running"; exit 1
