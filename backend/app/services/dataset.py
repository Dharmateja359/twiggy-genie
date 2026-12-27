"""Dataset importer/validator. JSON is authoritative; CSV is only cross-checked (never double-seeded).

The catalogue is never invented: if the files are absent the importer refuses and prints copy instructions.
"""
from __future__ import annotations

import csv
import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.database.models import Dish, Restaurant
from app.guardrails import rules
from app.guardrails.injection import looks_like_injection

EXPECTED = {"restaurants": 120, "dishes": 3000, "per_restaurant": 25, "cities": 6, "intents": 40}
RESTAURANT_FIELDS = ["id", "name", "city", "cuisine", "description", "lat", "lng", "rating", "open_hours", "is_open", "price_band"]
DISH_FIELDS = ["id", "restaurant_id", "name", "veg_type", "jain_friendly", "spice_level", "allergens", "price", "prep_minutes", "rating"]
COPY_HELP = (
    "Dataset files not found. Copy the provided files, byte-for-byte, into <repo>/dataset/:\n"
    "  restaurants.json, restaurants.csv, dishes.json (or dishes(1).json), dishes.csv (or dishes(1).csv), intents.json, README.md\n"
    "Windows:  Copy-Item <downloads>\\dataset\\* .\\dataset\\\n"
    "Then run:  python -m scripts.seed_database"
)


class DatasetMissing(RuntimeError):
    pass


@dataclass
class Report:
    errors: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    stats: dict[str, Any] = field(default_factory=dict)

    @property
    def ok(self) -> bool:
        return not self.errors


def _first(dirp: Path, names: list[str]) -> Path | None:
    for n in names:
        if (dirp / n).is_file():
            return dirp / n
    return None


def _records(path: Path, key: str) -> list[dict[str, Any]]:
    data = json.loads(path.read_text(encoding="utf-8-sig"))
    if isinstance(data, dict):
        data = data.get(key) or next((v for v in data.values() if isinstance(v, list)), [])
    if not isinstance(data, list) or not all(isinstance(r, dict) for r in data):
        raise ValueError(f"{path.name}: expected a list of objects")
    return data


def _csv_records(path: Path) -> list[dict[str, str]]:
    with path.open(encoding="utf-8-sig", newline="") as fh:
        return list(csv.DictReader(fh))


def _bool(v: Any) -> bool:
    if isinstance(v, bool):
        return v
    if isinstance(v, str) and v.strip().lower() in ("true", "false", "1", "0", "yes", "no"):
        return v.strip().lower() in ("true", "1", "yes")
    if isinstance(v, int) and v in (0, 1):
        return bool(v)
    raise ValueError(f"not a boolean: {v!r}")


def _int(v: Any) -> int:
    if isinstance(v, bool):
        raise ValueError("bool is not an int")
    if isinstance(v, int):
        return v
    if isinstance(v, float) and v == int(v):
        return int(v)
    if isinstance(v, str) and v.strip().lstrip("-").isdigit():
        return int(v.strip())
    raise ValueError(f"not an integer: {v!r}")


def _float(v: Any) -> float:
    if isinstance(v, bool):
        raise ValueError("bool is not a number")
    return float(v)


def parse_allergens(v: Any, *, from_csv: bool = False) -> list[str] | None:
    """list -> canonical-ish labels; semicolon string (CSV) -> list; anything else -> None (unreliable)."""
    if isinstance(v, list):
        return [str(x).strip() for x in v] if all(isinstance(x, str) for x in v) else None
    if from_csv and isinstance(v, str):
        return [p.strip() for p in v.split(";") if p.strip()]
    return None


def load_dataset(dataset_dir: str | Path) -> dict[str, Any]:
    d = Path(dataset_dir)
    rj = _first(d, ["restaurants.json"])
    dj = _first(d, ["dishes.json", "dishes(1).json"])
    if rj is None or dj is None:
        raise DatasetMissing(COPY_HELP)
    rc = _first(d, ["restaurants.csv"])
    dc = _first(d, ["dishes.csv", "dishes(1).csv"])
    ij = _first(d, ["intents.json"])
    out: dict[str, Any] = {"restaurants": _records(rj, "restaurants"), "dishes": _records(dj, "dishes"),
                           "restaurants_csv": _csv_records(rc) if rc else None, "dishes_csv": _csv_records(dc) if dc else None,
                           "intents": None}
    if ij:
        raw = json.loads(ij.read_text(encoding="utf-8-sig"))
        out["intents"] = raw.get("intents", raw) if isinstance(raw, dict) else raw
    return out


def normalise(data: dict[str, Any]) -> tuple[list[dict[str, Any]], list[dict[str, Any]], Report]:
    rep = Report()
    rests: list[dict[str, Any]] = []
    seen: set[str] = set()
    for i, r in enumerate(data["restaurants"]):
        try:
            rec = {
                "id": str(r["id"]).strip(), "name": str(r["name"]), "city": str(r["city"]).strip(), "cuisine": str(r["cuisine"]),
                "description": None if r.get("description") is None else str(r["description"]),
                "lat": _float(r["lat"]), "lng": _float(r["lng"]), "rating": None if r.get("rating") in (None, "") else _float(r["rating"]),
                "open_hours": None if r.get("open_hours") is None else str(r["open_hours"]), "is_open": _bool(r["is_open"]),
                "price_band": None if r.get("price_band") is None else str(r["price_band"]),
            }
            if not (-90 <= rec["lat"] <= 90 and -180 <= rec["lng"] <= 180):
                raise ValueError("lat/lng out of range")
            if rec["rating"] is not None and not 0 <= rec["rating"] <= 5:
                raise ValueError("rating out of range")
            extra = {k: v for k, v in r.items() if k not in RESTAURANT_FIELDS}
            rec["extra"] = extra or None
            if rec["id"] in seen:
                raise ValueError("duplicate id")
            seen.add(rec["id"])
            rests.append(rec)
        except (KeyError, ValueError, TypeError) as e:
            rep.errors.append(f"restaurant[{i}] {r.get('id')}: {e}")
    dishes: list[dict[str, Any]] = []
    dseen: set[str] = set()
    bad_allergen_rows = 0
    for i, r in enumerate(data["dishes"]):
        try:
            allergens = parse_allergens(r.get("allergens"))
            ok = allergens is not None
            if ok:
                try:
                    rules.dish_allergen_set(allergens)
                except rules.UnreliableAllergenData:
                    ok = False
            if not ok:
                bad_allergen_rows += 1
            rec = {
                "id": str(r["id"]).strip(), "restaurant_id": str(r["restaurant_id"]).strip(), "name": str(r["name"]),
                "veg_type": str(r["veg_type"]).strip().lower(), "jain_friendly": _bool(r["jain_friendly"]),
                "spice_level": _int(r["spice_level"]), "allergens": allergens if ok else (allergens if allergens is not None else None),
                "allergen_data_ok": ok, "price": _int(r["price"]), "prep_minutes": _int(r["prep_minutes"]),
                "rating": None if r.get("rating") in (None, "") else _float(r["rating"]),
            }
            if rec["veg_type"] not in rules.VEG_TYPES:
                raise ValueError(f"bad veg_type {rec['veg_type']!r}")
            if rec["price"] <= 0 or rec["prep_minutes"] < 0 or not 0 <= rec["spice_level"] <= 5:
                raise ValueError("price/prep/spice out of range")
            if rec["restaurant_id"] not in seen:
                raise ValueError(f"unknown restaurant_id {rec['restaurant_id']}")
            if rec["id"] in dseen:
                raise ValueError("duplicate id")
            dseen.add(rec["id"])
            rec["extra"] = {k: v for k, v in r.items() if k not in DISH_FIELDS} or None
            dishes.append(rec)
        except (KeyError, ValueError, TypeError) as e:
            rep.errors.append(f"dish[{i}] {r.get('id')}: {e}")
    if bad_allergen_rows:
        rep.warnings.append(f"{bad_allergen_rows} dishes have missing/unknown allergen data; they are stored as unreliable and excluded for allergen-restricted users")
    rep.stats = {
        "restaurants": len(rests), "dishes": len(dishes), "cities": sorted({r["city"] for r in rests}),
        "closed_restaurants": sum(1 for r in rests if not r["is_open"]),
        "spice_zero": sum(1 for d in dishes if d["spice_level"] == 0),
        "duplicate_dish_names_with_distinct_ids": len(dishes) - len({d["name"].lower() for d in dishes}),
        "descriptions_flagged_as_instruction_like": sorted(r["id"] for r in rests if looks_like_injection(r["description"])),
    }
    return rests, dishes, rep


def cross_check_csv(data: dict[str, Any], rests: list[dict], dishes: list[dict], rep: Report) -> None:
    def cmp(label: str, csv_rows: list[dict[str, str]] | None, recs: list[dict], fields: list[str], conv) -> None:  # noqa: ANN001
        if csv_rows is None:
            rep.warnings.append(f"{label}.csv not found; skipped CSV cross-check")
            return
        by_id = {r["id"]: r for r in recs}
        csv_ids = {r.get("id", "").strip() for r in csv_rows}
        if csv_ids != set(by_id):
            rep.errors.append(f"{label}: CSV and JSON id sets differ ({len(csv_ids ^ set(by_id))} ids)")
            return
        mism = 0
        for row in csv_rows:
            rec = by_id[row["id"].strip()]
            for f in fields:
                try:
                    if conv(f, row.get(f), rec[f]) is False:
                        mism += 1
                        if mism <= 5:
                            rep.errors.append(f"{label} {row['id']}: field {f} differs between JSON and CSV")
                except (ValueError, TypeError):
                    mism += 1
        if mism:
            rep.errors.append(f"{label}: {mism} CSV/JSON field mismatches")

    def eq(f: str, csv_v: str | None, json_v: Any) -> bool:
        if csv_v is None:
            return True
        if f == "allergens":
            if json_v is None:
                return True  # unreliable on the JSON side: stored as unreliable, nothing to compare
            return sorted(x.lower() for x in (parse_allergens(csv_v, from_csv=True) or [])) == sorted(x.lower() for x in (json_v or []))
        if isinstance(json_v, bool):
            return _bool(csv_v) == json_v
        if isinstance(json_v, int):
            return _int(csv_v) == json_v
        if isinstance(json_v, float):
            return abs(float(csv_v) - json_v) < 1e-6
        return (csv_v or "") == (json_v or "")

    cmp("restaurants", data.get("restaurants_csv"), rests, ["name", "city", "cuisine", "lat", "lng", "is_open"], eq)
    cmp("dishes", data.get("dishes_csv"), dishes, ["restaurant_id", "name", "veg_type", "jain_friendly", "spice_level", "allergens", "price", "prep_minutes"], eq)


def assert_expected(rests: list[dict], dishes: list[dict], intents: list | None, rep: Report) -> None:
    """The competition dataset's documented shape (strict mode only)."""
    if len(rests) != EXPECTED["restaurants"] or len({r["id"] for r in rests}) != EXPECTED["restaurants"]:
        rep.errors.append(f"expected {EXPECTED['restaurants']} unique restaurants, found {len(rests)}")
    if len(dishes) != EXPECTED["dishes"]:
        rep.errors.append(f"expected {EXPECTED['dishes']} dishes, found {len(dishes)}")
    per: dict[str, int] = {}
    for d in dishes:
        per[d["restaurant_id"]] = per.get(d["restaurant_id"], 0) + 1
    off = {k: v for k, v in per.items() if v != EXPECTED["per_restaurant"]}
    if off:
        rep.errors.append(f"{len(off)} restaurants do not have exactly {EXPECTED['per_restaurant']} dishes")
    if len({r["city"] for r in rests}) != EXPECTED["cities"]:
        rep.errors.append(f"expected {EXPECTED['cities']} cities, found {len({r['city'] for r in rests})}")
    if intents is not None and len(intents) != EXPECTED["intents"]:
        rep.errors.append(f"expected {EXPECTED['intents']} intents, found {len(intents)}")
    ids = {r["id"] for r in rests}
    if ids != {f"R{n:03d}" for n in range(1, 121)}:
        rep.errors.append("restaurant ids are not exactly R001-R120")
    if {d["id"] for d in dishes} != {f"D{n:04d}" for n in range(1, 3001)}:
        rep.errors.append("dish ids are not exactly D0001-D3000")


def validate(dataset_dir: str | Path, *, strict: bool = True) -> tuple[list[dict], list[dict], Report, dict[str, Any]]:
    data = load_dataset(dataset_dir)
    rests, dishes, rep = normalise(data)
    cross_check_csv(data, rests, dishes, rep)
    if strict:
        assert_expected(rests, dishes, data.get("intents"), rep)
    return rests, dishes, rep, data


def seed(session: Session, rests: list[dict], dishes: list[dict]) -> dict[str, int]:
    """Idempotent upsert by id. The app-owned ``is_available`` flag is never overwritten on re-seed."""
    existing_r = {r.id: r for r in session.scalars(select(Restaurant))}
    existing_d = {d.id: d for d in session.scalars(select(Dish))}
    created = updated = 0
    for rec in rests:
        cur = existing_r.get(rec["id"])
        if cur is None:
            session.add(Restaurant(**rec))
            created += 1
        else:
            for k, v in rec.items():
                setattr(cur, k, v)
            updated += 1
    session.flush()
    for rec in dishes:
        cur_d = existing_d.get(rec["id"])
        if cur_d is None:
            session.add(Dish(**rec, is_available=True))
            created += 1
        else:
            for k, v in rec.items():
                setattr(cur_d, k, v)
            updated += 1
    session.flush()
    return {"created": created, "updated": updated}
