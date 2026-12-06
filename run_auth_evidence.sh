#!/bin/bash
LOG_FILE="evidence/auth_test_run.log"
EXIT_FILE="evidence/auth_test_run.exitcode"
SHA_FILE="evidence/auth_test_run.log.sha256"

echo "Running Auth Tests..." > "$LOG_FILE"
python3 test_gateway_auth.py >> "$LOG_FILE" 2>&1
EXIT_CODE=$?

echo "$EXIT_CODE" > "$EXIT_FILE"
sha256sum "$LOG_FILE" > "$SHA_FILE"

echo "✅ Tests Finished. Exit Code: $EXIT_CODE"
echo "📄 Evidence saved to $LOG_FILE"
