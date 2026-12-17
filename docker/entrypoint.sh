#!/bin/sh
set -eu

data_dir="${PARTSTOW_DATA_DIR:-/data}"
mkdir -p "$data_dir/db" "$data_dir/attachments" "$data_dir/imports/temporary"

if [ "$#" -gt 0 ]; then
  exec "$@"
fi

alembic upgrade head
exec uvicorn app.main:create_app --factory --host 0.0.0.0 --port 8080 --no-access-log
