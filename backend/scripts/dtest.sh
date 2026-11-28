#!/bin/bash
# Build the test image and run the backend test-suite in it:  bash backend/scripts/dtest.sh
cd "$(dirname "$0")/.." && docker build --target test -t rag-backend-test . -q >/dev/null && docker run --rm rag-backend-test pytest -q -x "$@"
