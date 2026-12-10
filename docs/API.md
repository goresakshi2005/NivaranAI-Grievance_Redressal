# API reference

Base path `/api`. Live OpenAPI at `http://localhost:8000/docs`; exported `docs/openapi.json` (M10).

## M0 endpoints

| Method | Path | Returns |
|---|---|---|
| GET | `/api/categories` | all 30 category rows incl. `sensitive`, `identity_hiding`, `auto_resolution_allowed` |
| GET | `/api/departments` | all 20 department rows |
| GET | `/api/history?category_id=&taluka=&q=&limit=` | history rows (`q` = text match in M0, vector search from M1) |
| GET | `/api/stats/categories` | `category_stats` rows (computed in M1) |
| GET | `/api/meta/health` | `{status, db, llm, stt, langfuse}` |

Errors: `{"error": {"code": "...", "message": "..."}}`.
