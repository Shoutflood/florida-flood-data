#!/bin/bash
# Nightly entry point for launchd: top up the queue (MLS sheet first, then the slow statewide parcel layer).
# Never part of the hourly loop; the parcel queries can take a minute each.
cd "$(dirname "$0")" || exit 1
source .venv/bin/activate
exec python -m quote_bot build-queue --limit 40
