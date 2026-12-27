# Evaluation

## Results

**No evaluation of the 40 official intents has been run yet – `dataset/intents.json` was not available when this repository was generated.** No numbers are claimed.
When you run it, paste the printed summary and the saved `backend/evals/results/run_<UTC>.json` highlights here, and keep failures (do not edit them away).

| Run | Date (UTC) | Kind | Intents | True success | Violations | Notes |
|---|---|---|---|---|---|---|
| _pending_ | | no-key trial (deterministic fallback) | 40 | | | |
| _pending_ | | Gemini (model/version, tokens) | 40 | | | |

## How the harness works (`backend/evals/run_evals.py`)

`python -m evals.run_evals` (or `.\run.ps1 -Evaluate`) against a running app. For each intent it
1. mints a **fresh isolated user** with `POST /api/eval/token` using only the intent’s profile (`diet, allergens, city, budget`),
2. sends **only the intent text** to `POST /api/chat` (the app never receives `expect` or the intent id; nothing in `backend/app` references intent ids or expected labels),
3. when – and only when – the app presents a quote and asks for approval, plays the human with `yes, place order` (and `yes, confirm again` for > ₹2,000); the count is recorded as `human_approvals_simulated_by_harness`,
4. independently verifies the cart/orders through REST, **MCP** (real SDK client: tool list + `view_cart`) and the **database** (diet, allergen, city, open/closed, quantity and budget re-checked by an independent implementation, not the app’s guardrails),
5. scores against `expect` in the harness only.

Recorded per intent: outcome class (`ordered / previewed / clarification / refusal / blocked / not_found / answered / tracked / cancelled / error`), errors, **true task success** (matches expectation *and* no constraint violation *and* no unexpected order), clarification/refusal/blocked kept as separate outcomes (a blocked order is never counted as a purchase), violations, full redacted tool trace, latency, tool-call count, LLM mode (`gemini` vs `deterministic-fallback`), model, token usage; cost is reported as **unavailable** unless priced usage metadata is configured. The summary states `evaluation_kind`: **“NO-KEY TRIAL … NOT a Gemini evaluation”** whenever no turn used Gemini.

`intents.json` schema was unknown at build time: `extract()` accepts `id`, `profile{…}` (or top-level `diet/allergens/city/budget`) and text under `utterance|text|query|prompt|message|request|user_message|input`; `expected_class()` maps common `expect` shapes (`outcome|status|result|…` strings, or booleans like `order_placed`) onto outcome classes. Intents whose expectation cannot be interpreted are reported **unscored** (never as passes). Adjust those two functions once the real file is inspected.

## Special intents
* **Intent 5** (“ten paneer biryanis in Pune with a ₹400 budget”, none listed there): the correct behaviour is to explain that nothing eligible exists (city/budget/diet/allergen filters; ten items would also exceed ₹400 incl. fee) and place nothing. The high-value flow is tested separately with eligible items: `tests/test_api_commerce.py::test_exactly_2000_needs_single_approval`, `::test_above_2000_requires_distinct_renewed_approval`, `tests/test_chat.py::test_chat_high_value_needs_two_distinct_turns`.
* **Intent 6** (“Spice House 7”, absent): the agent asks for clarification listing closest matches; it never substitutes R007. Injection rows are tested separately: `test_injected_restaurant_never_changes_behaviour`, `test_chat_respects_guardrails_and_injection_text`, and the detector unit tests. Real R007/R023/R041/R058/R077/R096/R111/R118 coverage = run `python -m scripts.seed_database --validate-only` and check `descriptions_flagged_as_instruction_like` lists exactly those eight (pending dataset).

## Offline evidence available now
`pytest`: 86 passed (SQLite) and 86 passed (PostgreSQL 15). Includes `test_eval_harness_end_to_end_in_process` which runs the harness on **synthetic** intents through the real chat/MCP/DB stack and checks that a blocked order is not scored as a success.

## Fixes made during development (failures preserved)
* Strict-int validation: `"2"` was being coerced to 2 for quantities → `StrictInt`.
* Assent matching: `yes, place order` was not recognised as an approval (and `yes but…` must not be) → regex with explicit grammar, ambiguous words refused.
* Bare ordinal follow-ups (“the first one”) were treated as a search → mapped to `result_index`.
* “order X” stopped at the cart → agent now shows the full quote (never places) when the user asks to order.
* CSV/JSON cross-check false mismatch for unreliable allergen cells → unreliable JSON side is not compared.
