#!/data/data/com.termux/files/usr/bin/bash
set -Eeuo pipefail

BASE_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$BASE_DIR"

PID_FILE="$BASE_DIR/worker.pid"
LOG_FILE="$BASE_DIR/worker.log"
READY_FILE="$BASE_DIR/worker_ready.json"
START_TIMEOUT="${NEXORA_WORKER_START_TIMEOUT:-120}"

PYTHON_BIN="$(command -v python || command -v python3 || true)"
if [ -z "$PYTHON_BIN" ]; then
  echo "Python پیدا نشد؛ ابتدا bash start.sh را اجرا کن."
  exit 1
fi

valid_pid() {
  [[ "${1:-}" =~ ^[0-9]+$ ]] && [ "${1:-0}" -gt 1 ]
}

is_ready() {
  local expected_pid="$1"
  [ -s "$READY_FILE" ] || return 1
  "$PYTHON_BIN" - "$READY_FILE" "$expected_pid" <<'PY'
import json, sys
try:
    with open(sys.argv[1], encoding="utf-8") as f:
        data = json.load(f)
    raise SystemExit(0 if int(data.get("pid", -1)) == int(sys.argv[2]) else 1)
except Exception:
    raise SystemExit(1)
PY
}

show_log() {
  echo "---- آخرین گزارش Worker ----"
  tail -n 60 "$LOG_FILE" 2>/dev/null || true
}

case "${1:-status}" in
  on|start)
    if [ -f "$PID_FILE" ]; then
      old_pid="$(cat "$PID_FILE" 2>/dev/null || true)"
      if valid_pid "$old_pid" && kill -0 "$old_pid" 2>/dev/null; then
        if is_ready "$old_pid"; then
          echo "Worker روشن و آماده است. PID: $old_pid"
          exit 0
        fi
        echo "یک پردازش Worker در حال راه‌اندازی است؛ منتظر می‌مانم..."
        pid="$old_pid"
      else
        rm -f "$PID_FILE"
        pid=""
      fi
    else
      pid=""
    fi

    if [ -z "$pid" ]; then
      rm -f "$READY_FILE" "${READY_FILE}.tmp"
      : >> "$LOG_FILE"
      echo "" >> "$LOG_FILE"
      echo "===== Worker start: $(date -Iseconds 2>/dev/null || date) =====" >> "$LOG_FILE"
      nohup "$PYTHON_BIN" -u "$BASE_DIR/worker_entry.py" >> "$LOG_FILE" 2>&1 < /dev/null &
      pid="$!"
      printf '%s\n' "$pid" > "$PID_FILE"
    fi

    for ((i=0; i<START_TIMEOUT; i++)); do
      if is_ready "$pid"; then
        command -v termux-wake-lock >/dev/null 2>&1 && termux-wake-lock >/dev/null 2>&1 || true
        echo "Worker با موفقیت احراز هویت شد و آماده است. PID: $pid"
        echo "گزارش: $LOG_FILE"
        exit 0
      fi
      if ! kill -0 "$pid" 2>/dev/null; then
        break
      fi
      sleep 1
    done

    if valid_pid "$pid" && kill -0 "$pid" 2>/dev/null; then
      kill "$pid" 2>/dev/null || true
      for ((i=0; i<8; i++)); do
        kill -0 "$pid" 2>/dev/null || break
        sleep 1
      done
      if kill -0 "$pid" 2>/dev/null; then
        kill -KILL "$pid" 2>/dev/null || true
      fi
    fi
    if [ -f "$READY_FILE" ] && ! is_ready "$pid"; then rm -f "$READY_FILE"; fi
    [ "$(cat "$PID_FILE" 2>/dev/null || true)" != "$pid" ] || rm -f "$PID_FILE"
    echo "Worker طی ${START_TIMEOUT} ثانیه آماده نشد."
    show_log
    exit 1
    ;;
  off|stop)
    if [ -f "$PID_FILE" ]; then
      pid="$(cat "$PID_FILE" 2>/dev/null || true)"
      if valid_pid "$pid" && kill -0 "$pid" 2>/dev/null; then
        kill "$pid" 2>/dev/null || true
        for ((i=0; i<15; i++)); do
          kill -0 "$pid" 2>/dev/null || break
          sleep 1
        done
        if kill -0 "$pid" 2>/dev/null; then
          kill -KILL "$pid" 2>/dev/null || true
        fi
        echo "فرمان خاموش‌کردن Worker اجرا شد."
      else
        echo "Worker روشن نبود."
      fi
      rm -f "$READY_FILE" "${READY_FILE}.tmp" "$PID_FILE"
      command -v termux-wake-unlock >/dev/null 2>&1 && termux-wake-unlock >/dev/null 2>&1 || true
    else
      echo "Worker خاموش نیست یا PID ثبت نشده است."
    fi
    ;;
  status)
    if [ -f "$PID_FILE" ]; then
      pid="$(cat "$PID_FILE" 2>/dev/null || true)"
      if valid_pid "$pid" && kill -0 "$pid" 2>/dev/null; then
        if is_ready "$pid"; then
          echo "Worker روشن و آماده است. PID: $pid"
        else
          echo "Worker اجرا شده اما آماده نیست. PID: $pid"
          show_log
          exit 1
        fi
      else
        echo "Worker خاموش است (PID قدیمی پاک شد)."
        rm -f "$PID_FILE" "$READY_FILE" "${READY_FILE}.tmp"
        exit 1
      fi
    else
      echo "Worker خاموش است."
      exit 1
    fi
    ;;
  log|logs)
    show_log
    ;;
  *)
    echo "استفاده: bash worker.sh on | off | status | log"
    exit 2
    ;;
esac
