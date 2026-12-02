import json
import random
from pathlib import Path

FILE = Path(__file__).resolve().parent / "enemy_data.json"

DEFAULTS = {
    "enabled": False,
    "enemies": [],
    "phrases": []
}


def load_data():
    try:
        data = json.loads(FILE.read_text(encoding="utf-8"))
        if not isinstance(data, dict):
            raise ValueError("Invalid data")
    except (OSError, ValueError, json.JSONDecodeError):
        data = {}

    result = DEFAULTS.copy()
    result.update(data)

    for key in ("enemies", "phrases"):
        if not isinstance(result.get(key), list):
            result[key] = []

    result["enemies"] = list(dict.fromkeys(
        str(x) for x in result["enemies"]
    ))
    result["phrases"] = list(dict.fromkeys(
        str(x) for x in result["phrases"] if str(x).strip()
    ))
    result["enabled"] = bool(result.get("enabled", False))
    return result


data = load_data()


def save():
    temp = FILE.with_suffix(".tmp")
    temp.write_text(
        json.dumps(data, ensure_ascii=False, indent=2),
        encoding="utf-8"
    )
    temp.replace(FILE)


def add_enemy(user_id):
    user_id = str(user_id).strip()
    if not user_id or user_id in data["enemies"]:
        return False
    data["enemies"].append(user_id)
    save()
    return True


def remove_enemy(user_id):
    user_id = str(user_id).strip()
    if user_id not in data["enemies"]:
        return False
    data["enemies"].remove(user_id)
    save()
    return True


def add_phrase(phrase):
    phrase = phrase.strip()
    if not phrase or phrase in data["phrases"]:
        return False
    data["phrases"].append(phrase)
    save()
    return True


def remove_phrase(phrase):
    phrase = phrase.strip()
    if phrase not in data["phrases"]:
        return False
    data["phrases"].remove(phrase)
    save()
    return True


def clear_phrases():
    data["phrases"].clear()
    save()


def set_enabled(enabled):
    data["enabled"] = bool(enabled)
    save()


def random_phrase():
    return random.choice(data["phrases"]) if data["phrases"] else None
