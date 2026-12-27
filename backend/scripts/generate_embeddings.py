"""Index safe, structured dish text with all-MiniLM-L6-v2 (384-d) into dish_embeddings, keyed by dish id.

    python -m scripts.generate_embeddings [--batch 64] [--force]

Requires: pip install -r requirements-rag.txt. Only structured fields (name, cuisine, restaurant name,
veg type, spice) are embedded - never untrusted descriptions. Re-runs skip unchanged rows (text hash).
"""
from __future__ import annotations

import argparse
import hashlib
import sys

from sqlalchemy import select

from app.core.config import get_settings
from app.database.models import Dish, DishEmbedding, Restaurant, utcnow
from app.database.session import session_scope
from app.guardrails.injection import sanitize_structured_label
from app.rag.retrieval import embed_texts

SPICE = {0: "no spice", 1: "mild", 2: "mild", 3: "medium spicy", 4: "spicy", 5: "very spicy"}


def dish_text(d: Dish, r: Restaurant) -> str:
    return (f"{sanitize_structured_label(d.name)}. {sanitize_structured_label(r.cuisine)} cuisine. "
            f"{d.veg_type} dish, {SPICE.get(d.spice_level, 'medium')}. From {sanitize_structured_label(r.name)}.")


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--batch", type=int, default=64)
    ap.add_argument("--force", action="store_true")
    a = ap.parse_args(argv)
    model = get_settings().embedding_model
    done = 0
    with session_scope() as s:
        existing = {e.dish_id: e for e in s.scalars(select(DishEmbedding))}
        rows = s.execute(select(Dish, Restaurant).join(Restaurant, Restaurant.id == Dish.restaurant_id).order_by(Dish.id)).all()
        todo = []
        for d, r in rows:
            txt = dish_text(d, r)
            h = hashlib.sha256((model + txt).encode()).hexdigest()
            if a.force or d.id not in existing or existing[d.id].text_hash != h:
                todo.append((d.id, txt, h))
        if not rows:
            print("No dishes in the database. Run: python -m scripts.seed_database", file=sys.stderr)
            return 2
        try:
            for i in range(0, len(todo), a.batch):
                chunk = todo[i:i + a.batch]
                vecs = embed_texts([t for _, t, _ in chunk])
                for (did, _, h), v in zip(chunk, vecs):
                    if len(v) != get_settings().embedding_dimensions:
                        raise RuntimeError(f"unexpected embedding size {len(v)}")
                    cur = existing.get(did)
                    if cur:
                        cur.embedding, cur.text_hash, cur.model, cur.updated_at = v, h, model, utcnow()
                    else:
                        s.add(DishEmbedding(dish_id=did, embedding=v, text_hash=h, model=model))
                    done += 1
                s.flush()
                print(f"embedded {done}/{len(todo)}")
        except RuntimeError as e:
            print(f"ERROR: {e}", file=sys.stderr)
            return 1
    print(f"Done. {done} embedded, {len(rows) - len(todo)} unchanged.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
