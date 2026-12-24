import os
import runpy
from pathlib import Path

BASE = Path(__file__).resolve().parent
SESSION = BASE / "nexora_session"
READY_FILE = BASE / "worker_ready.json"

if not Path(str(SESSION) + ".session").is_file():
    raise SystemExit("SESSION_MISSING")

# V16 checks authorization and creates worker_ready.json only in worker mode.
os.environ["NEXORA_SESSION_PATH"] = str(SESSION)
os.environ["NEXORA_WORKER_MODE"] = "1"

# Remove a stale marker left by a previously crashed process.
try:
    READY_FILE.unlink()
except FileNotFoundError:
    pass

runpy.run_path(str(BASE / "nexora.py"), run_name="__main__")
