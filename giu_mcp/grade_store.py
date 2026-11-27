"""The grade tools' two files, kept next to the saved login in the config folder.

- grading-rules.json: the course weights and best-of rules the student confirmed. A
  course's rules count only while the course is on the portal's current-grades list and
  for at most RULES_MAX_AGE, so they end with the semester.
- grades-seen.json: the last copy of grades the student checked, for "any new grades?".

Both record whose they are. A file written for another username is ignored and
replaced, so a second student on the same computer never sees the first one's data.
Nothing here is ever sent anywhere.
"""

from __future__ import annotations

import json
from collections.abc import Iterable
from datetime import datetime, timedelta, timezone
from pathlib import Path

from .credentials import _write_private, config_dir
from .util import norm_code

RULES_FILE = "grading-rules.json"
SEEN_FILE = "grades-seen.json"
RULES_MAX_AGE = timedelta(days=183)


def rules_path() -> Path:
    return config_dir() / RULES_FILE


def seen_path() -> Path:
    return config_dir() / SEEN_FILE


def _now(now: datetime | None) -> datetime:
    return now or datetime.now(timezone.utc)


def _same_user(a: object, b: str) -> bool:
    return isinstance(a, str) and a.strip().lower() == (b or "").strip().lower()


def _read(path: Path, username: str) -> dict | None:
    """The file's content if it is readable JSON written for `username`, else None."""
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    if not isinstance(data, dict) or not _same_user(data.get("username"), username):
        return None
    return data


def _write(path: Path, data: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    _write_private(path, json.dumps(data, indent=2, ensure_ascii=False))


def _still_valid(entry: object, code: str, current: set[str], now: datetime) -> bool:
    if not isinstance(entry, dict) or code not in current:
        return False
    try:
        saved = datetime.fromisoformat(str(entry["saved_at"]))
    except (KeyError, ValueError):
        return False
    if saved.tzinfo is None:
        saved = saved.replace(tzinfo=timezone.utc)
    return now - saved < RULES_MAX_AGE


def _courses(data: dict | None) -> dict:
    courses = (data or {}).get("courses")
    return courses if isinstance(courses, dict) else {}


def load_rules(username: str, code: str, current_codes: Iterable[str], now: datetime | None = None) -> dict | None:
    """A course's saved rules, or None if there are none or they no longer apply."""
    code = norm_code(code)
    current = {norm_code(c) for c in current_codes}
    entry = _courses(_read(rules_path(), username)).get(code)
    return entry if _still_valid(entry, code, current, _now(now)) else None


def save_rules(
    username: str, code: str, rules: dict, season: str, current_codes: Iterable[str], now: datetime | None = None
) -> dict:
    """Save (or replace) a course's rules; entries that no longer apply are dropped."""
    now = _now(now)
    code = norm_code(code)
    current = {norm_code(c) for c in current_codes}
    kept = {c: e for c, e in _courses(_read(rules_path(), username)).items() if _still_valid(e, c, current, now)}
    entry = {**rules, "saved_at": now.isoformat(timespec="seconds"), "season": season}
    kept[code] = entry
    _write(rules_path(), {"username": username, "courses": kept})
    return entry


def load_seen(username: str) -> dict | None:
    """The copy of grades saved at the last check, including its `saved_at`."""
    return _read(seen_path(), username)


def save_seen(username: str, snap: dict, now: datetime | None = None) -> None:
    _write(seen_path(), {"username": username, "saved_at": _now(now).isoformat(timespec="seconds"), **snap})


def clear() -> list[str]:
    """Delete both files; returns the names of the ones that existed."""
    removed = []
    for path in (rules_path(), seen_path()):
        try:
            path.unlink()
            removed.append(path.name)
        except FileNotFoundError:
            pass
    return removed
