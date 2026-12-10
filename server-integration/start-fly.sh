#!/bin/sh
set -eu

# Keep device approvals, MCP approvals, and web sessions across machine restarts/deploys.
mkdir -p /data/sessions
for file in devices.json mcp_devices.json; do
  if [ ! -f "/data/$file" ]; then
    printf '{}\n' > "/data/$file"
  fi
  rm -f "/app/$file"
  ln -s "/data/$file" "/app/$file"
done

rm -rf /app/sessions
ln -s /data/sessions /app/sessions
mkdir -p /app/tmp

exec node /app/app.js
