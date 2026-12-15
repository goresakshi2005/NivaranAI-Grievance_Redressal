# API reference

Base path `/api`. Live OpenAPI at `http://localhost:8000/docs`; exported `docs/openapi.json` (M10).

## Reference endpoints (M0, M1)

| Method | Path | Returns |
|---|---|---|
| GET | `/api/categories` | all 30 category rows incl. `sensitive`, `identity_hiding`, `auto_resolution_allowed` |
| GET | `/api/departments` | all 20 department rows |
| GET | `/api/history?category_id=&taluka=&q=&limit=` | history rows (`q` = semantic search, adds `similarity`) |
| GET | `/api/stats/categories` | 30 `category_stats` rows |
| GET | `/api/meta/health` | `{status, db, llm, stt, langfuse}` |

Errors: `{"error": {"code": "...", "message": "..."}}`.
