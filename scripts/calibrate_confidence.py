"""Measures the computed classification confidence on past cases whose category is known. Run from apps/api with the
database up and an AI key set: `python ../../scripts/calibrate_confidence.py [N]` (default 24 cases, about two minutes
on the free tier). Each sampled case is classified by the real AI; the case itself is left out of the "similar past
cases" vote, so it cannot vote for itself. Set the weights in CONFIDENCE_W_* (docs/DECISIONS.md #103)."""
import random
import sys
from pathlib import Path

API = Path(__file__).resolve().parents[1] / "apps" / "api"
sys.path.insert(0, str(API))
from sqlalchemy import select  # noqa: E402

from app.agents.nodes import classify  # noqa: E402
from app.config import settings  # noqa: E402
from app.db.models import History  # noqa: E402
from app.db.session import SessionLocal  # noqa: E402
from app.services.llm import LLMUnavailable  # noqa: E402

n = int(sys.argv[1]) if len(sys.argv) > 1 else 24
with SessionLocal() as db:
    cases = db.execute(select(History.grievance_id, History.category_id, History.complaint_text, History.broad_location_taluka,
                              History.broad_location_locality).order_by(History.grievance_id)).all()
random.seed(20261219)  # the same sample every run, so two runs can be compared
sample = random.sample(cases, min(n, len(cases)))
vote = classify.neighbour_share
rows = []
for case_id, truth, text, taluka, locality in sample:
    classify.neighbour_share = lambda vector, category_id, _id=case_id: vote(vector, category_id, exclude=_id)
    draft = {"description_en": text, "description_redacted": text, "category_guess": "", "taluka": taluka, "locality": locality,
             "missing_fields": []}
    try:
        d = classify.decide_category(draft)
    except LLMUnavailable as exc:
        print(f"{case_id}: AI not available ({exc.code}), skipped")
        continue
    rows.append((d.result.category_id == truth, d.model_confidence, d.result.confidence, (d.signals or {}).get("neighbours")))

gate = settings.GATE_CONFIDENCE_THRESHOLD
right = [r for r in rows if r[0]]
wrong = [r for r in rows if not r[0]]
print(f"\nclassified {len(rows)} past cases: {len(right)} right, {len(wrong)} wrong")
print(f"model's own confidence: mean {sum(r[1] for r in rows) / len(rows):.3f}; "
      f"below the gate ({gate}) for {sum(r[1] < gate for r in rows)} cases")
print(f"computed confidence:    mean {sum(r[2] for r in rows) / len(rows):.3f}; "
      f"below the gate for {sum(r[2] < gate for r in rows)} cases")
print("\nband        cases  right  accuracy")
for low, high in [(0.0, 0.6), (0.6, 0.8), (0.8, 0.9), (0.9, 1.01)]:
    band = [r for r in rows if low <= r[2] < high]
    accuracy = f"{sum(r[0] for r in band) / len(band):.0%}" if band else "-"
    print(f"{low:.1f} - {min(high, 1.0):.1f}   {len(band):5d}  {sum(r[0] for r in band):5d}  {accuracy}")
print(f"\nwrong answers sent to an officer by the gate: {sum(r[2] < gate for r in wrong)} of {len(wrong)} "
      f"(the model's own number alone: {sum(r[1] < gate for r in wrong)})")
print(f"right answers sent to an officer by the gate: {sum(r[2] < gate for r in right)} of {len(right)} "
      f"(the model's own number alone: {sum(r[1] < gate for r in right)})")
