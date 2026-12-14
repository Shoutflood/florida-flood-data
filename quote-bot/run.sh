#!/bin/bash
# Hourly entry point for launchd: one property on both portals, after a random 0-10 minute delay.
cd "$(dirname "$0")" || exit 1
source .venv/bin/activate
exec python -m quote_bot run-once --jitter-minutes 10
