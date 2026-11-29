#!/bin/sh
# Run every Delivery Lens test. Usage: ./run_tests.sh
set -e
cd "$(dirname "$0")"
for t in tests/test_*.py; do
  echo "== $t"
  python3 "$t"
done
