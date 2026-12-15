"""Shows how duplicate-detection cut-offs behave on tests/dedup_pairs.json. Run from apps/api:
`python ../../scripts/calibrate_dedup.py`. Set the result in DEDUP_SIMILARITY_* (docs/DECISIONS.md)."""
import json
import sys
from itertools import combinations
from pathlib import Path

API = Path(__file__).resolve().parents[1] / "apps" / "api"
sys.path.insert(0, str(API))
from app.services.embeddings import embed_text  # noqa: E402

groups = json.loads((API / "tests" / "dedup_pairs.json").read_text(encoding="utf-8"))["groups"]
items = [(g["category"], i, embed_text(t), t) for g in groups for i, texts in enumerate(g["incidents"]) for t in texts]
same, different, other_category = [], [], []
for (c1, i1, v1, t1), (c2, i2, v2, t2) in combinations(items, 2):
    score = sum(a * b for a, b in zip(v1, v2))
    (other_category if c1 != c2 else same if i1 == i2 else different).append((score, t1, t2))
for name, pairs in [("same incident", same), ("same category and place, other problem", different), ("other category", other_category)]:
    s = sorted(p[0] for p in pairs)
    print(f"{name}: n={len(s)} min={s[0]:.2f} median={s[len(s) // 2]:.2f} max={s[-1]:.2f}")
print("\ncut-off  duplicates found  look-alikes grouped")
for cut in [x / 100 for x in range(50, 92, 5)]:
    print(f"{cut:.2f}     {sum(p[0] >= cut for p in same):2d}/{len(same)}            {sum(p[0] >= cut for p in different):2d}/{len(different)}")


def found_by_any(cut: float) -> tuple[int, int]:
    """What matters in use: a report joins when it matches at least one earlier report of the incident."""
    hit = total = 0
    for g in groups:
        vectors = [embed_text(t) for t in g["incidents"][0]]
        for n in range(1, len(vectors)):
            total += 1
            hit += any(sum(a * b for a, b in zip(vectors[n], v)) >= cut for v in vectors[:n])
    return hit, total


print("\ncut-off  later reports that join their incident")
for cut in [x / 100 for x in range(50, 92, 5)]:
    print(f"{cut:.2f}     %d/%d" % found_by_any(cut))
