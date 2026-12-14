#!/data/data/com.termux/files/usr/bin/bash
set -Eeuo pipefail
cd "$(dirname "$0")"; PID_FILE="worker.pid"; LOG_FILE="worker.log"
case "${1:-status}" in
 on|start)
  if [ -f "$PID_FILE" ] && kill -0 "$(cat "$PID_FILE")" 2>/dev/null; then echo "Worker از قبل روشن است. PID: $(cat "$PID_FILE")"; exit 0; fi
  rm -f "$PID_FILE"; nohup python -u worker_entry.py >> "$LOG_FILE" 2>&1 < /dev/null & echo $! > "$PID_FILE"; sleep 2
  if kill -0 "$(cat "$PID_FILE")" 2>/dev/null; then echo "Worker روشن شد؛ گزارش: $LOG_FILE"; else echo "Worker اجرا نشد؛ گزارش را بررسی کن."; rm -f "$PID_FILE"; exit 1; fi;;
 off|stop)
  if [ -f "$PID_FILE" ]; then pid="$(cat "$PID_FILE")"; if kill -0 "$pid" 2>/dev/null; then kill "$pid"; echo "فرمان خاموش‌کردن Worker ارسال شد."; else echo "Worker روشن نبود."; fi; rm -f "$PID_FILE"; else echo "Worker روشن نیست."; fi;;
 status) if [ -f "$PID_FILE" ] && kill -0 "$(cat "$PID_FILE")" 2>/dev/null; then echo "Worker روشن است. PID: $(cat "$PID_FILE")"; else echo "Worker خاموش است."; fi;;
 *) echo "استفاده: bash worker.sh on | off | status"; exit 2;;
esac
