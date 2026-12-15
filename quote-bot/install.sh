#!/bin/bash
# One-time setup on the Mac mini. Safe to re-run.
set -euo pipefail
cd "$(dirname "$0")"
PROJECT_DIR="$(pwd)"

python3 -m venv .venv
source .venv/bin/activate
pip install --quiet --upgrade pip
pip install --quiet -r requirements.txt

mkdir -p secrets logs cache chrome-profile
[ -f .env ] || cp .env.example .env

mkdir -p "$HOME/Library/LaunchAgents"
sed "s#__PROJECT_DIR__#$PROJECT_DIR#g" launchd/com.shoutflood.quotebot.plist > "$HOME/Library/LaunchAgents/com.shoutflood.quotebot.plist"
sed "s#__PROJECT_DIR__#$PROJECT_DIR#g" launchd/com.shoutflood.quotebot.queue.plist > "$HOME/Library/LaunchAgents/com.shoutflood.quotebot.queue.plist"
chmod +x run.sh queue.sh

cat <<MSG

Installed. Next steps (see README.md):
  1. Put the Google service-account key at secrets/google-service-account.json and share both sheets with it.
  2. .venv/bin/python -m quote_bot check-sheet
  3. .venv/bin/python -m quote_bot login          (sign in to both portals by hand in the window that opens)
  4. .venv/bin/python -m quote_bot build-queue --zips 33584,33565 --backups 1
  5. .venv/bin/python -m quote_bot run-once --pause-on-error   (watch the first runs)
  6. When runs look right, turn on the hourly job and the nightly queue builder:
       launchctl bootstrap gui/\$(id -u) ~/Library/LaunchAgents/com.shoutflood.quotebot.plist
       launchctl bootstrap gui/\$(id -u) ~/Library/LaunchAgents/com.shoutflood.quotebot.queue.plist
     To stop them:
       launchctl bootout gui/\$(id -u)/com.shoutflood.quotebot
       launchctl bootout gui/\$(id -u)/com.shoutflood.quotebot.queue
MSG
