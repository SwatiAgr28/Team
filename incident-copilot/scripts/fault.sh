#!/usr/bin/env bash
# Phase 2: Fault toggle CLI script
set -e

DEMO_APP_HOST="${DEMO_APP_HOST:-localhost}"
DEMO_APP_PORT="${DEMO_APP_PORT:-8001}"
BASE_URL="http://${DEMO_APP_HOST}:${DEMO_APP_PORT}"

if [ $# -lt 2 ]; then
    echo "Usage: $0 <name> <on|off> [duration_seconds]"
    echo ""
    echo "Available faults:"
    echo "  cpu          - 2 busy-loop threads"
    echo "  memleak      - 5 MB/sec memory allocation up to 500 MB"
    echo "  pool_exhaust - Hold all database pool connections"
    echo "  bad_deploy   - 60% 500 errors on POST /checkout"
    echo "  slow_db      - 1.5s sleep in GET /products"
    echo "  tcp_leak     - 300 sockets to internal TCP sink (~600 ESTABLISHED)"
    echo ""
    echo "Current fault states:"
    curl -s "${BASE_URL}/_fault" || echo "Failed to query ${BASE_URL}/_fault"
    echo ""
    exit 1
fi

FAULT_NAME="$1"
ACTION="$2"
DURATION="$3"

URL="${BASE_URL}/_fault/${FAULT_NAME}/${ACTION}"
if [ -n "$DURATION" ]; then
    URL="${URL}?duration=${DURATION}"
fi

echo "Toggling fault: ${FAULT_NAME} -> ${ACTION} (URL: ${URL})"
curl -s -X POST "${URL}"
echo ""
