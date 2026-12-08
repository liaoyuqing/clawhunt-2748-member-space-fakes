#!/bin/sh
set -e

echo "==> alembic upgrade head"
attempt=0
until alembic upgrade head; do
    attempt=$((attempt + 1))
    if [ "$attempt" -ge 10 ]; then
        echo "!! migrations failed after $attempt attempts"
        exit 1
    fi
    echo "==> database not ready, retry $attempt in 2s"
    sleep 2
done

echo "==> starting uvicorn on port 8080"
exec uvicorn e2e.fakes.app:app --host 0.0.0.0 --port 8080
