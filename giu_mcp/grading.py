"""Grade maths: course grading rules, matching portal rows to parts, and the calculator.

Pure functions only (no network, no files), so everything here can be tested offline.
Rules the student set: anything not graded yet counts as 0; a part that counts its best
N items has N equal slots; passing needs FINAL_MINIMUM % on the final and PASS_TOTAL %
overall.
"""

from __future__ import annotations

from dataclasses import dataclass

# (letter, numeric grade, minimum percent), best first: the GIU / German scale.
SCALE: tuple[tuple[str, float, float], ...] = (
    ("A+", 0.7, 94.0),
    ("A", 1.0, 90.0),
    ("A-", 1.3, 86.0),
    ("B+", 1.7, 82.0),
    ("B", 2.0, 78.0),
    ("B-", 2.3, 74.0),
    ("C+", 2.7, 70.0),
    ("C", 3.0, 65.0),
    ("C-", 3.3, 60.0),
    ("D+", 3.7, 55.0),
    ("D", 4.0, 50.0),
)
PASS_TOTAL = 50.0
FINAL_MINIMUM = 30.0
UNITS = ("category", "row")


@dataclass(frozen=True)
class Unit:
    """One graded quiz / assignment: a portal category (rows summed) or a single row."""

    label: str
    percent: float


# --------------------------------------------------------------------------- rules
def _number(value, what: str) -> float:
    try:
        return float(value)
    except (TypeError, ValueError):
        raise ValueError(f"{what} must be a number, got {value!r}") from None


def _patterns(value) -> list[str]:
    if value is None:
        return []
    if isinstance(value, str):
        value = [value]
    return [str(p).strip() for p in value if str(p).strip()]


def _part(raw: dict) -> dict:
    name = str(raw.get("name") or "").strip()
    if not name:
        raise ValueError("Every part needs a name")
    weight = _number(raw.get("weight"), f"weight of {name!r}")
    if weight <= 0:
        raise ValueError(f"weight of {name!r} must be more than 0")
    match, exclude = _patterns(raw.get("match")), _patterns(raw.get("exclude"))
    unit = str(raw.get("unit") or "category").strip().lower()
    if unit not in UNITS:
        raise ValueError(f"unit of {name!r} must be 'category' or 'row', got {unit!r}")
    counted = raw.get("counted")
    total = raw.get("total")
    counted = None if counted is None else int(_number(counted, f"counted of {name!r}"))
    total = None if total is None else int(_number(total, f"total of {name!r}"))
    if match and counted is None:
        raise ValueError(f"{name!r} needs counted: how many of its items count toward the grade")
    if counted is not None and counted < 1:
        raise ValueError(f"{name!r}: counted must be at least 1")
    if total is not None and counted is not None and total < counted:
        raise ValueError(f"{name!r}: total must be at least counted")
    return {
        "name": name,
        "weight": weight,
        "counted": counted,
        "total": total,
        "match": match,
        "exclude": exclude,
        "unit": unit,
        "midterm": bool(raw.get("midterm")),
    }


def validate_rules(final_weight: float, parts: list[dict], source: str, final_minimum: float = FINAL_MINIMUM) -> dict:
    """Check and normalise a course's grading rules; raises ValueError with a clear message."""
    final_weight = _number(final_weight, "final_weight")
    final_minimum = _number(final_minimum, "final_minimum")
    if final_weight <= 0:
        raise ValueError("final_weight (the final exam's share of the grade) must be more than 0")
    if not 0 <= final_minimum <= 100:
        raise ValueError("final_minimum must be between 0 and 100")
    raw_weights = [_number(p.get("weight"), "weight") for p in parts] if parts else []
    total = sum(raw_weights) + final_weight
    if abs(total - 100) > 0.5:
        hint = " (weights are percentages, e.g. 30 not 0.3)" if all(w <= 1 for w in [*raw_weights, final_weight]) else ""
        raise ValueError(f"The part weights plus final_weight must add up to 100, but they add up to {total:g}{hint}")
    normalised = [_part(p) for p in parts]
    names = [p["name"].lower() for p in normalised]
    dupes = sorted({n for n in names if names.count(n) > 1})
    if dupes:
        raise ValueError(f"duplicate part name: {', '.join(dupes)}")
    if sum(p["midterm"] for p in normalised) > 1:
        raise ValueError("only one midterm part is allowed")
    return {
        "source": str(source or "").strip(),
        "final_weight": final_weight,
        "final_minimum": final_minimum,
        "parts": normalised,
    }


# --------------------------------------------------------------------------- matching
def row_text(row: dict) -> str:
    return f"{row['category']} / {row['item']}"


def part_for(text: str, parts: list[dict]) -> str | None:
    """The part whose longest `match` pattern is in `text`, unless its `exclude` matches."""
    low = text.lower()
    best, best_len = None, 0
    for p in parts:
        for pattern in p.get("match") or []:
            if pattern.lower() in low and len(pattern) > best_len:
                best, best_len = p, len(pattern)
    if best is None or any(x.lower() in low for x in best.get("exclude") or []):
        return None
    return best["name"]


def assign_rows(items: list[dict], parts: list[dict]) -> tuple[dict[str, list[Unit]], list[str]]:
    """Group the portal rows into graded units per part; also list graded rows not counted."""
    units: dict[str, list[Unit]] = {p["name"]: [] for p in parts if p.get("match")}
    unit_kind = {p["name"]: p.get("unit", "category") for p in parts}
    not_counted: list[str] = []
    categories: dict[tuple[str, str], list[dict]] = {}  # (part, category) -> rows, in portal order
    for row in items:
        text = row_text(row)
        name = part_for(text, parts)
        graded = row.get("score") is not None
        if name is None:
            if graded:
                not_counted.append(text)
            continue
        if graded and not row.get("out_of"):
            not_counted.append(text)
            continue
        if unit_kind[name] == "row":
            if graded:
                units[name].append(Unit(text, row["score"] / row["out_of"] * 100))
        elif row.get("out_of"):
            categories.setdefault((name, row["category"]), []).append(row)
    for (name, category), rows in categories.items():
        if any(r.get("score") is not None for r in rows):
            earned = sum(r["score"] for r in rows if r.get("score") is not None)
            units[name].append(Unit(category, earned / sum(r["out_of"] for r in rows) * 100))
    return units, not_counted


# --------------------------------------------------------------------------- calculator
def _r(x: float) -> float:
    return round(x, 1)


def _what_ifs(what_if: dict | None, parts: list[dict]) -> dict[str, list[float]]:
    by_name = {p["name"].lower(): p for p in parts}
    out: dict[str, list[float]] = {}
    for key, value in (what_if or {}).items():
        p = by_name.get(str(key).strip().lower())
        if p is None:
            names = ", ".join(q["name"] for q in parts)
            raise ValueError(f"No part called {key!r}. Parts: {names}")
        values = list(value) if isinstance(value, (list, tuple)) else [value]
        if not p["match"] and len(values) != 1:
            raise ValueError(f"{p['name']} has no separate items: give one percentage, not a list")
        out[p["name"]] = [_number(v, f"what-if for {p['name']!r}") for v in values]
    return out


def calculate(
    rules: dict, items: list[dict], midterm_percent: float | None, what_if: dict[str, float | list[float]] | None = None
) -> dict:
    """What has been earned so far, what the final exam needs for each target, and what is still open."""
    parts, final_weight, minimum = rules["parts"], rules["final_weight"], rules["final_minimum"]
    wi = _what_ifs(what_if, parts)
    units, not_counted = assign_rows(items, parts)
    out_parts: list[dict] = []
    open_: list[dict] = []
    so_far = 0.0
    for p in parts:
        name, weight = p["name"], p["weight"]
        entry = {"name": name, "weight": weight, "counted": p["counted"], "total": p["total"]}
        if p["match"]:
            slot = weight / p["counted"]
            pool = sorted(units[name] + [Unit("what-if", v) for v in wi.get(name, [])], key=lambda u: u.percent, reverse=True)
            top = pool[: p["counted"]]
            points = sum(u.percent for u in top) / 100 * slot
            open_slots = p["counted"] - len(top)
            entry["items"] = [{"label": u.label, "percent": _r(u.percent), "counts": i < p["counted"]} for i, u in enumerate(pool)]
            if open_slots:
                open_.append(
                    {
                        "part": name,
                        "slots": open_slots,
                        "worth": _r(open_slots * slot),
                        "each_10_percent_lowers_final_by": _r(slot * 10 / final_weight),
                    }
                )
            elif p["total"] is None or p["total"] > len(pool):
                lowest = top[-1].percent
                gain = (100 - lowest) * slot / 100
                open_.append(
                    {
                        "part": name,
                        "slots": 0,
                        "score_to_beat": _r(lowest),
                        "most_it_can_gain": _r(gain),
                        "lowers_final_by_up_to": _r(gain / final_weight * 100),
                    }
                )
        else:
            if name in wi:
                pct = wi[name][0]
            elif p["midterm"] and midterm_percent is not None:
                pct = float(midterm_percent)
            else:
                pct = None
            points = (pct or 0.0) / 100 * weight
            open_slots = 0
            entry["items"] = []
            entry["percent"] = None if pct is None else _r(pct)
            if pct is None:
                open_.append({"part": name, "worth": _r(weight), "each_10_percent_lowers_final_by": _r(weight * 10 / final_weight)})
        entry.update(open_slots=open_slots, points=_r(points), max_points=_r(weight))
        out_parts.append(entry)
        so_far += points

    needed = []
    for target, needs_total in [("pass", PASS_TOTAL), *[(letter, low) for letter, _, low in SCALE]]:
        percent = max(minimum, (needs_total - so_far) / final_weight * 100)
        needed.append({"target": target, "needs_total": needs_total, "percent": _r(percent), "possible": percent <= 100})
    assumptions = [
        "Anything not graded yet counts as 0.",
        "Within a part, every quiz or assignment counts equally, whatever it is out of.",
    ]
    if not_counted:
        assumptions.append(
            "These graded rows are not counted in any part (ask the student whether they belong to one): "
            + ", ".join(not_counted)
            + "."
        )
    return {
        "source": rules["source"],
        "parts": out_parts,
        "so_far": _r(so_far),
        "so_far_out_of": _r(100 - final_weight),
        "final": {"weight": final_weight, "minimum": minimum, "needed": needed},
        "open": open_,
        "not_counted": not_counted,
        "assumptions": assumptions,
        "what_if": wi or None,
    }


# --------------------------------------------------------------------------- new grades
def _key(row: dict) -> str:
    return f"{row['category']}|{row['item']}"


def snapshot(grades: dict) -> dict:
    """The parts of a portal_grades result needed to spot new grades next time."""
    return {
        "midterms": {m["code"]: m.get("midterm_percent") for m in grades.get("midterms", [])},
        "items": {c["code"]: {_key(r): r.get("score") for r in c.get("items", [])} for c in grades.get("courses", [])},
    }


def _graded(row: dict, code: str, course: str) -> dict:
    score, out_of = row.get("score"), row.get("out_of")
    return {
        "code": code,
        "course": course,
        "category": row["category"],
        "item": row["item"],
        "score": score,
        "out_of": out_of,
        "percent": _r(score / out_of * 100) if out_of else None,
    }


def diff_grades(old: dict | None, grades: dict) -> dict:
    """What was graded, or regraded, since the saved copy `old` (None: first check)."""
    if old is None:
        graded = sum(r.get("score") is not None for c in grades.get("courses", []) for r in c.get("items", []))
        return {"first_check": True, "graded_items": graded}
    old_items, old_mid = old.get("items", {}), old.get("midterms", {})
    new, changed, midterms = [], [], []
    for c in grades.get("courses", []):
        before = old_items.get(c["code"], {})
        for r in c.get("items", []):
            score, prev = r.get("score"), before.get(_key(r))
            if score is None:
                continue
            if prev is None:
                new.append(_graded(r, c["code"], c["course"]))
            elif prev != score:
                changed.append({**_graded(r, c["code"], c["course"]), "old_score": prev})
    for m in grades.get("midterms", []):
        pct, prev = m.get("midterm_percent"), old_mid.get(m["code"])
        if pct is not None and pct != prev:
            midterms.append({"code": m["code"], "course": m["course"], "midterm_percent": pct, "old": prev})
    return {"first_check": False, "new": new, "changed": changed, "midterms": midterms}
