# Retrieval (optional layer)

* **Model:** `sentence-transformers/all-MiniLM-L6-v2` (384-d, local, no API calls). Install with `pip install -r backend/requirements-rag.txt` (PyTorch – large).
* **Index command (repeatable):** `python -m scripts.generate_embeddings [--batch 64] [--force]` – stores one row per dish id in `dish_embeddings`; unchanged rows are skipped by text hash.
* **What is embedded:** only safe structured text – sanitised dish name, restaurant cuisine/name, veg type, spice words. **Never** untrusted descriptions (there are no dish descriptions in the dataset anyway).
* **Query path:** `services/search.py` → strict SQL filters (city, open, available, diet types, budget incl. fee) → guardrail evaluation per dish (diet, allergens incl. unreliable data, spice, ETA) → keyword score (name ×3, cuisine/restaurant ×1, plural-normalised, all-terms) + 0.25 × cosine similarity (pgvector `<=>` on PostgreSQL, in-Python cosine on SQLite). Eligibility is **re-checked on every read** (and again at add/preview/place); vectors only rank, they never admit a dish and are never used for allergen safety.
* **Fallbacks:** no package / no embeddings / any retrieval error → `semantic_scores()` returns `None` and exact + keyword search continues unchanged. If no term-complete match exists, results are labelled `match_mode: partial_terms` and the agent asks the user instead of ordering.
* **Status:** code written and unit-exercised through the keyword path; the MiniLM/pgvector path was **not executed** in the generation sandbox (no PyTorch, no pgvector server).
## Status
Keyword/exact search is what tests exercise. The MiniLM-L6-v2 + pgvector path
(`scripts.generate_embeddings`, `dish_embeddings` table, 0.25×cosine rerank in
`services/search.py`) is implemented but **not executed** in this environment
(no PyTorch/pgvector available). Vectors only rank, never admit a dish, and are
never used for allergen safety. Fallback: no package / no embeddings / any error →
exact + keyword search continues unchanged.