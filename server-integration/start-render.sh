#!/bin/sh
set -eu

# Render Free has an ephemeral filesystem and no /data persistent disk.
# Keep runtime state in the app directory so the server can start cleanly.
# Device approvals and admin sessions may be lost after a restart/spin-down.

: "${GEMINI_API_KEY:?Missing required environment variable GEMINI_API_KEY}"
: "${ADMIN_PASSWORD:?Missing required environment variable ADMIN_PASSWORD}"
: "${CLIENT_AUTH_TOKEN:?Missing required environment variable CLIENT_AUTH_TOKEN}"

mkdir -p /app/sessions /app/tmp

if [ ! -f /app/devices.json ]; then
  printf '{}\n' > /app/devices.json
fi

if [ ! -f /app/mcp_devices.json ]; then
  printf '{}\n' > /app/mcp_devices.json
fi

exec node /app/app.js
