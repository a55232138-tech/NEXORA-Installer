import os
import runpy
from pathlib import Path

BASE = Path(__file__).resolve().parent
SESSION = BASE / "nexora_session"
if not Path(str(SESSION) + ".session").is_file():
    raise SystemExit("SESSION_MISSING")
os.environ["NEXORA_SESSION_PATH"] = str(SESSION)
runpy.run_path(str(BASE / "nexora.py"), run_name="__main__")
