import os
import runpy
from pathlib import Path

BASE = Path(__file__).resolve().parent
READY_FILE = BASE / "worker_ready.json"


def resolve_session():
    """Find the existing SPlusPy session without creating or replacing it."""
    configured = os.environ.get("NEXORA_SESSION_PATH", "").strip()
    candidates = []

    if configured:
        configured_path = Path(configured).expanduser()
        candidates.extend((configured_path, Path(str(configured_path) + ".session"),
                           Path(str(configured_path) + ".spluspy")))

    default_base = BASE / "nexora_session"
    candidates.extend((
        default_base,
        Path(str(default_base) + ".session"),
        Path(str(default_base) + ".spluspy"),
        BASE / "session.session",
        BASE / "session.spluspy",
    ))

    # Older customer builds may have used a different session basename.
    candidates.extend(sorted(BASE.glob("*.session")))
    candidates.extend(sorted(BASE.glob("*.spluspy")))

    seen = set()
    for candidate in candidates:
        candidate = candidate.resolve()
        if candidate in seen:
            continue
        seen.add(candidate)
        if candidate.is_file() and candidate.stat().st_size > 0:
            name = candidate.name
            if name.endswith(".session"):
                return str(candidate)[:-len(".session")]
            if name.endswith(".spluspy"):
                return str(candidate)[:-len(".spluspy")]
            return str(candidate)

    found = sorted(
        p.name for pattern in ("*.session", "*.spluspy")
        for p in BASE.glob(pattern) if p.is_file()
    )
    detail = ", ".join(found) if found else "هیچ فایل نشست معتبری در پوشه نصب پیدا نشد"
    raise SystemExit("SESSION_MISSING: " + detail)


SESSION_PATH = resolve_session()

# Keep the existing session path; do not create a new login or overwrite data.
os.environ["NEXORA_SESSION_PATH"] = SESSION_PATH
os.environ["NEXORA_WORKER_MODE"] = "1"

# Remove a stale marker left by a previously crashed process.
try:
    READY_FILE.unlink()
except FileNotFoundError:
    pass

runpy.run_path(str(BASE / "nexora.py"), run_name="__main__")
