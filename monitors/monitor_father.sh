#!/bin/bash
# DEPRECATED (Faza E): Zamenjeno sa scripts/check_system.sh + scripts/monitor_alerts.py.
# Ovaj fajl se ne instalira i ne poziva vise.
LOGFILE="/home/dju/ai-workspace/development/moj_bot_sistem/monitors/report_father.log"
FATHER_LOG="/tmp/father_server.log"

echo "=== FATHER MONITOR STARTED $(date) ===" > "$LOGFILE"
LAST_SIZE=0

while true; do
  if [ -f "$FATHER_LOG" ]; then
    CURR_SIZE=$(stat -c%s "$FATHER_LOG" 2>/dev/null || echo 0)
    if [ "$CURR_SIZE" -gt "$LAST_SIZE" ]; then
      dd if="$FATHER_LOG" bs=1 skip="$LAST_SIZE" count=$((CURR_SIZE - LAST_SIZE)) 2>/dev/null | while IFS= read -r line; do
        echo "$(date '+%H:%M:%S') $line" >> "$LOGFILE"
      done
      LAST_SIZE=$CURR_SIZE
    fi
  fi
  sleep 2
done
