#!/bin/bash

database_path="data/collector.sqlite3"

rm -f "${database_path}" "${database_path}-shm" "${database_path}-wal"
echo "Removed ${database_path}"

echo "Reset complete!"
