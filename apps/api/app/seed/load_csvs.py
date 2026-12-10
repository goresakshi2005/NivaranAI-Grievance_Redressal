"""CSV -> reference tables (spec section 3). Validates columns, parses the literal True/False booleans,
upserts rows idempotently. Nothing from the files is hard-coded: policy is read from `categories` at
runtime (spec 8.3). Run directly: `python -m app.seed.load_csvs [data_dir]`."""
from __future__ import annotations

import csv
import datetime as dt
import logging
import sys
from pathlib import Path
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.orm import Session

from app.db.models import Category, Department, History

log = logging.getLogger(__name__)

CATEGORY_FILE = "grievance_category_master.csv"
HISTORY_FILE = "mock_grievance_history.csv"
DEPARTMENT_FILE = "department_directory.csv"

# Exact column lists from spec section 3 (in file order).
CATEGORY_COLUMNS = [
    "category_id", "category", "subcategory", "responsible_department_id", "responsible_department",
    "default_assignee", "sla_days", "sensitive", "identity_hiding", "default_priority",
    "auto_resolution_allowed", "policy_note",
]
HISTORY_COLUMNS = [
    "grievance_id", "complaint_text", "category_id", "category", "subcategory", "department_id",
    "broad_location_taluka", "broad_location_locality", "submission_date", "resolution_date", "status",
    "resolution_text", "citizen_feedback", "priority", "sla_days", "sensitive", "identity_hiding",
    "resolution_actor", "ai_auto_closed", "data_origin",
]
DEPARTMENT_COLUMNS = [
    "department_id", "department_name", "service_scope", "jurisdiction_type", "jurisdiction_mapping",
    "contact_email_demo", "contact_channel", "mock_webhook_id", "is_real_contact", "notes",
]

CATEGORY_BOOLS = {"sensitive", "identity_hiding", "auto_resolution_allowed"}
HISTORY_BOOLS = {"sensitive", "identity_hiding", "ai_auto_closed"}
DEPARTMENT_BOOLS = {"is_real_contact"}


class CSVSchemaError(ValueError):
    """Raised when a CSV does not match the schema in spec section 3. Startup must fail on this."""


def validate_columns(fieldnames: list[str] | None, expected: list[str], filename: str) -> list[str]:
    """Missing columns reject the file; extra columns are ignored with a warning (docs/DECISIONS.md #4).
    Returns the list of extra columns."""
    present = list(fieldnames or [])
    missing = [c for c in expected if c not in present]
    if missing:
        raise CSVSchemaError(f"{filename}: missing required column(s) {missing}; found {present}")
    extra = [c for c in present if c not in expected]
    if extra:
        log.warning("%s: ignoring unexpected column(s) %s", filename, extra)
    if [c for c in present if c in expected] != expected:
        log.warning("%s: columns are not in the documented order (loaded by name)", filename)
    return extra


def parse_bool(value: str, column: str, filename: str, row_no: int) -> bool:
    if value == "True":
        return True
    if value == "False":
        return False
    raise CSVSchemaError(f"{filename} row {row_no}: column {column!r} must be 'True' or 'False', got {value!r}")


def parse_int(value: str, column: str, filename: str, row_no: int) -> int:
    try:
        return int(value)
    except ValueError as exc:
        raise CSVSchemaError(f"{filename} row {row_no}: column {column!r} must be an integer, got {value!r}") from exc


def parse_date(value: str, column: str, filename: str, row_no: int) -> dt.date | None:
    if value == "":
        return None
    try:
        return dt.date.fromisoformat(value)
    except ValueError as exc:
        raise CSVSchemaError(f"{filename} row {row_no}: column {column!r} must be YYYY-MM-DD, got {value!r}") from exc


def read_csv(path: Path, expected: list[str], bools: set[str]) -> list[dict[str, Any]]:
    """Read a UTF-8-BOM CSV, validate columns, convert booleans. Other typing happens per table."""
    with path.open(encoding="utf-8-sig", newline="") as f:
        reader = csv.DictReader(f)
        validate_columns(reader.fieldnames, expected, path.name)
        rows: list[dict[str, Any]] = []
        for i, raw in enumerate(reader, start=2):
            row: dict[str, Any] = {c: (raw.get(c) or "").strip() for c in expected}
            for b in bools:
                row[b] = parse_bool(row[b], b, path.name, i)
            rows.append(row)
    if not rows:
        raise CSVSchemaError(f"{path.name}: file has no data rows")
    return rows


def load_categories(db: Session, path: Path) -> int:
    rows = read_csv(path, CATEGORY_COLUMNS, CATEGORY_BOOLS)
    for i, r in enumerate(rows, start=2):
        r["sla_days"] = parse_int(r["sla_days"], "sla_days", path.name, i)
        if r["default_priority"] not in ("LOW", "MEDIUM", "HIGH", "CRITICAL"):
            raise CSVSchemaError(f"{path.name} row {i}: default_priority {r['default_priority']!r} not allowed")
    _upsert(db, Category, rows, "category_id")
    return len(rows)


def load_departments(db: Session, path: Path) -> int:
    rows = read_csv(path, DEPARTMENT_COLUMNS, DEPARTMENT_BOOLS)
    _upsert(db, Department, rows, "department_id")
    return len(rows)


def load_history(db: Session, path: Path) -> int:
    rows = read_csv(path, HISTORY_COLUMNS, HISTORY_BOOLS)
    for i, r in enumerate(rows, start=2):
        r["submission_date"] = parse_date(r["submission_date"], "submission_date", path.name, i)
        r["resolution_date"] = parse_date(r["resolution_date"], "resolution_date", path.name, i)
        r["sla_days"] = parse_int(r["sla_days"], "sla_days", path.name, i) if r["sla_days"] else None
        if r["submission_date"] is None:
            raise CSVSchemaError(f"{path.name} row {i}: submission_date is required")
    # Clear FK errors before the DB raises its own: history must join to the other two files (spec 3).
    cat_ids = set(db.scalars(select(Category.category_id)).all())
    dep_ids = set(db.scalars(select(Department.department_id)).all())
    for i, r in enumerate(rows, start=2):
        if r["category_id"] not in cat_ids:
            raise CSVSchemaError(f"{path.name} row {i}: category_id {r['category_id']!r} not in {CATEGORY_FILE}")
        if r["department_id"] not in dep_ids:
            raise CSVSchemaError(f"{path.name} row {i}: department_id {r['department_id']!r} not in {DEPARTMENT_FILE}")
    # Existing embeddings (computed in M1) are kept on reload: the upsert never touches `embedding`.
    _upsert(db, History, rows, "grievance_id")
    return len(rows)


def _upsert(db: Session, model: type, rows: list[dict[str, Any]], pk: str) -> None:
    stmt = pg_insert(model).values(rows)
    update_cols = {c: getattr(stmt.excluded, c) for c in rows[0].keys() if c != pk}
    db.execute(stmt.on_conflict_do_update(index_elements=[pk], set_=update_cols))


def load_all(db: Session, data_dir: Path) -> dict[str, int]:
    """Load the three CSVs in FK order. Raises CSVSchemaError / FileNotFoundError on any problem."""
    for name in (CATEGORY_FILE, DEPARTMENT_FILE, HISTORY_FILE):
        if not (data_dir / name).is_file():
            raise FileNotFoundError(f"required data file missing: {data_dir / name}")
    counts = {
        "categories": load_categories(db, data_dir / CATEGORY_FILE),
        "departments": load_departments(db, data_dir / DEPARTMENT_FILE),
    }
    db.flush()
    counts["history"] = load_history(db, data_dir / HISTORY_FILE)
    db.commit()
    counts["history_total_in_db"] = db.scalar(select(func.count()).select_from(History)) or 0
    from app.services.sla_predictor import compute_category_stats  # local import: avoids a cycle

    counts["category_stats"] = compute_category_stats(db)
    log.info("CSV load complete: %s", counts)
    return counts


if __name__ == "__main__":
    from app.config import settings
    from app.db.session import SessionLocal, apply_schema

    logging.basicConfig(level=logging.INFO)
    data_dir = Path(sys.argv[1]) if len(sys.argv) > 1 else settings.DATA_DIR
    apply_schema()
    with SessionLocal() as session:
        print(load_all(session, data_dir))
