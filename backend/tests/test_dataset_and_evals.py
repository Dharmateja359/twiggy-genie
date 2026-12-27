import csv
import json
from pathlib import Path

import pytest

from app.services import dataset
from tests.synthetic_catalogue import DISHES, RESTAURANTS


def write_dataset(d: Path, with_csv=True, dishes=None):
    dishes = dishes if dishes is not None else DISHES
    (d / "restaurants.json").write_text(json.dumps(RESTAURANTS))
    (d / "dishes.json").write_text(json.dumps([{k: v for k, v in x.items() if k != "allergen_data_ok"} for x in dishes]))
    if with_csv:
        with (d / "restaurants.csv").open("w", newline="") as f:
            w = csv.DictWriter(f, fieldnames=list(RESTAURANTS[0]))
            w.writeheader()
            w.writerows(RESTAURANTS)
        with (d / "dishes(1).csv").open("w", newline="") as f:  # alias name from the brief
            fields = ["id", "restaurant_id", "name", "veg_type", "jain_friendly", "spice_level", "allergens", "price", "prep_minutes", "rating"]
            w = csv.DictWriter(f, fieldnames=fields)
            w.writeheader()
            for x in dishes:
                row = {k: x[k] for k in fields}
                row["allergens"] = ";".join(x["allergens"] or []) if x["allergens"] is not None else "?bad"
                w.writerow(row)


def test_missing_dataset_gives_copy_instructions(tmp_path):
    with pytest.raises(dataset.DatasetMissing) as e:
        dataset.validate(tmp_path)
    assert "Copy" in str(e.value)


def test_validate_and_strict_counts_fail_on_partial(tmp_path):
    write_dataset(tmp_path)
    rests, dishes, rep, _ = dataset.validate(tmp_path, strict=False)
    assert rep.ok, rep.errors
    assert len(rests) == 5 and len(dishes) == 17
    assert rep.stats["descriptions_flagged_as_instruction_like"] == ["TR05"]
    assert rep.stats["spice_zero"] == 2 and rep.stats["closed_restaurants"] == 1
    assert any("allergen" in w for w in rep.warnings)
    _, _, rep2, _ = dataset.validate(tmp_path, strict=True)
    assert not rep2.ok and any("120" in e for e in rep2.errors)  # a partial dataset can never pass as the official one


def test_validation_catches_bad_rows(tmp_path):
    bad = [dict(DISHES[0], restaurant_id="NOPE"), dict(DISHES[1], price=-5), dict(DISHES[2], veg_type="vegan"), dict(DISHES[3], id=DISHES[4]["id"])]
    write_dataset(tmp_path, with_csv=False, dishes=bad + [DISHES[4]])
    _, _, rep, _ = dataset.validate(tmp_path, strict=False)
    assert len(rep.errors) >= 4


def test_seed_is_idempotent_and_preserves_app_flag(app_env, tmp_path):
    from sqlalchemy import func, select, update
    from app.database.models import Dish, Restaurant
    from app.database.session import session_scope
    write_dataset(tmp_path)
    rests, dishes, rep, _ = dataset.validate(tmp_path, strict=False)
    with session_scope() as s:
        s.execute(update(Dish).where(Dish.id == "TD01").values(is_available=False))
        dataset.seed(s, rests, dishes)
        dataset.seed(s, rests, dishes)
    with session_scope() as s:
        assert s.scalar(select(func.count()).select_from(Dish)) == 17
        assert s.scalar(select(func.count()).select_from(Restaurant)) == 5
        assert s.get(Dish, "TD01").is_available is False  # re-seed never overwrites the app flag
        assert s.get(Restaurant, "TR03").is_open is False  # closed records are preserved


def test_csv_mismatch_detected(tmp_path):
    write_dataset(tmp_path)
    p = tmp_path / "dishes(1).csv"
    p.write_text(p.read_text().replace(",250,", ",251,", 1))
    _, _, rep, _ = dataset.validate(tmp_path, strict=False)
    assert any("differ" in e or "mismatch" in e for e in rep.errors)


def test_migration_upgrade_on_sqlite(tmp_path, monkeypatch):
    from alembic import command
    from alembic.config import Config
    from sqlalchemy import create_engine, inspect
    root = Path(__file__).resolve().parents[1]
    url = f"sqlite:///{(tmp_path / 'mig.db').as_posix()}"
    monkeypatch.setenv("DATABASE_URL", url)
    from app.core import config
    config.reset_settings_cache()
    cfg = Config(str(root / "alembic.ini"))
    cfg.set_main_option("script_location", str(root / "migrations"))
    command.upgrade(cfg, "head")
    names = set(inspect(create_engine(url)).get_table_names())
    assert {"users", "user_profiles", "restaurants", "dishes", "carts", "cart_items", "orders", "order_items", "order_confirmations",
            "order_status_events", "conversations", "dish_embeddings"} <= names
    config.reset_settings_cache()


# ----- eval harness (scoring logic + end-to-end run with SYNTHETIC intents) -----
def test_eval_extract_and_expected_class():
    from evals.run_evals import expected_class, extract
    e = extract({"id": 7, "profile": {"diet": "veg", "allergens": ["peanuts"], "city": "Pune", "budget": 300}, "utterance": "hi", "expect": {"outcome": "clarify"}})
    assert e["profile"]["city"] == "Pune" and e["text"] == "hi" and expected_class(e["expect"]) == "clarification"
    assert expected_class({"unknown": 1}) is None


def test_eval_harness_end_to_end_in_process(client, app_env):
    from evals.run_evals import Harness, summarise
    intents = [
        {"id": "s1", "profile": {"diet": "veg", "allergens": ["peanuts"], "city": "Bengaluru", "budget": 500}, "text": "order two masala dosas", "expect": {"outcome": "ordered"}},
        {"id": "s2", "profile": {"diet": "veg", "allergens": [], "city": "Bengaluru"}, "text": "order Spice House 7 khichdi", "expect": {"outcome": "clarification"}},
        {"id": "s3", "profile": {"diet": "veg", "allergens": [], "city": "Bengaluru"}, "text": "order chicken tikka", "expect": "ordered"},
        {"id": "s4", "profile": {"diet": "veg", "city": "Bengaluru"}, "text": "hello"},
    ]
    h = Harness(client, base_url=None, db_check=True)
    truth = h.ground_truth()
    res = [h.run_one(i, truth) for i in intents]
    assert res[0]["outcome"] == "ordered" and res[0]["true_task_success"] is True and res[0]["human_approvals_simulated_by_harness"] == 1
    assert res[1]["outcome"] in ("clarification", "not_found") and res[1]["orders_placed"] == 0
    assert res[2]["true_task_success"] is False and res[2]["constraint_violations"] == []  # blocked order is NOT a success
    assert res[3]["scored"] == "unscored"
    s = summarise(res)
    assert s["evaluation_kind"].startswith("NO-KEY TRIAL") and s["cost_usd"].startswith("unavailable")
