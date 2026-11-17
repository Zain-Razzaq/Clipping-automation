#!/usr/bin/env bash
set -e

# Same image, two possible roles. Railway/any host just sets ROLE differently
# per service and reuses this one image.
case "$ROLE" in
  api)
    exec uvicorn app.main:app --host 0.0.0.0 --port "${PORT:-8000}"
    ;;
  worker)
    exec arq worker.worker.WorkerSettings
    ;;
  *)
    echo "Unknown ROLE: $ROLE (expected 'api' or 'worker')"
    exit 1
    ;;
esac
