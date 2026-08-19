#!/bin/bash
# DEPRECATED (Faza E): Zamenjeno sa scripts/check_system.sh + scripts/monitor_alerts.py.
# Ovaj fajl se ne instalira i ne poziva vise.
LOGFILE="/home/dju/ai-workspace/development/moj_bot_sistem/monitors/report_code.log"
PROJECT_DIR="/home/dju/ai-workspace/development/moj_bot_sistem"

echo "=== CODE MONITOR STARTED $(date) ===" > "$LOGFILE"

while true; do
  ts="$(date '+%H:%M:%S')"
  cd "$PROJECT_DIR" 2>/dev/null
  if git rev-parse --git-dir > /dev/null 2>&1; then
    status=$(git status --porcelain 2>/dev/null)
    if [ -n "$status" ]; then
      echo "[$ts] CHANGED FILES:" >> "$LOGFILE"
      echo "$status" >> "$LOGFILE"
    fi
  fi
  sleep 15
done
