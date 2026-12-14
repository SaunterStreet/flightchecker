#!/bin/sh
# Bind mounts (./data:/data) are created root-owned by the Docker daemon on
# Linux, which breaks SQLite writes for the unprivileged botuser. Running as
# root, fix ownership of the data dir once, then drop to botuser via gosu.
set -e

if [ "$(id -u)" = "0" ]; then
    mkdir -p /data
    chown -R botuser:botuser /data 2>/dev/null || true
    exec gosu botuser:botuser "$@"
fi

exec "$@"
