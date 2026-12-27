"""Validate and idempotently seed the catalogue.

    python -m scripts.seed_database                 # strict: asserts the competition dataset shape
    python -m scripts.seed_database --validate-only
    python -m scripts.seed_database --allow-partial # skip count assertions (NOT for the official dataset)
"""
from __future__ import annotations

import argparse
import json
import sys

from app.core.config import get_settings
from app.database.session import session_scope
from app.services import dataset


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--dataset", default=None, help="dataset directory (default: <repo>/dataset)")
    ap.add_argument("--validate-only", action="store_true")
    ap.add_argument("--allow-partial", action="store_true", help="skip the 120/3000/25/6/40 assertions")
    a = ap.parse_args(argv)
    try:
        rests, dishes, rep, _ = dataset.validate(a.dataset or get_settings().dataset_dir, strict=not a.allow_partial)
    except dataset.DatasetMissing as e:
        print(str(e), file=sys.stderr)
        return 2
    print(json.dumps({"stats": rep.stats, "warnings": rep.warnings, "errors": rep.errors}, indent=2, default=str))
    if not rep.ok:
        print("Dataset validation FAILED; nothing was written.", file=sys.stderr)
        return 1
    if a.validate_only:
        return 0
    with session_scope() as s:
        res = dataset.seed(s, rests, dishes)
    print(f"Seed complete: {res}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
