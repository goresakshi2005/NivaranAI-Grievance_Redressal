"""CSV loader validation (spec section 3, M0 acceptance: a CSV with a missing column is rejected).
These tests need no database."""
from __future__ import annotations

import csv
from pathlib import Path

import pytest

from app.seed import load_csvs as L
from tests.conftest import DATA_DIR


def _write(path: Path, header: list[str], rows: list[list[str]]) -> Path:
    with path.open("w", encoding="utf-8-sig", newline="") as f:
        w = csv.writer(f)
        w.writerow(header)
        w.writerows(rows)
    return path


def _category_row(**over: str) -> list[str]:
    base = dict(zip(L.CATEGORY_COLUMNS, [
        "C001", "Roads and Infrastructure", "Potholes / damaged roads", "D001", "Public Works Department",
        "Public Works Department - Duty Officer (Demo)", "5", "False", "False", "HIGH", "True", "note",
    ]))
    base.update(over)
    return [base[c] for c in L.CATEGORY_COLUMNS]


def test_real_files_have_documented_columns():
    for name, cols in [
        (L.CATEGORY_FILE, L.CATEGORY_COLUMNS),
        (L.HISTORY_FILE, L.HISTORY_COLUMNS),
        (L.DEPARTMENT_FILE, L.DEPARTMENT_COLUMNS),
    ]:
        with (DATA_DIR / name).open(encoding="utf-8-sig", newline="") as f:
            assert csv.DictReader(f).fieldnames == cols, name


def test_real_files_parse_with_expected_row_counts():
    assert len(L.read_csv(DATA_DIR / L.CATEGORY_FILE, L.CATEGORY_COLUMNS, L.CATEGORY_BOOLS)) == 30
    assert len(L.read_csv(DATA_DIR / L.DEPARTMENT_FILE, L.DEPARTMENT_COLUMNS, L.DEPARTMENT_BOOLS)) == 20
    assert len(L.read_csv(DATA_DIR / L.HISTORY_FILE, L.HISTORY_COLUMNS, L.HISTORY_BOOLS)) == 800


def test_flags_are_derived_not_hardcoded():
    """The five flagged rows come out of the file; the code never names them."""
    rows = L.read_csv(DATA_DIR / L.CATEGORY_FILE, L.CATEGORY_COLUMNS, L.CATEGORY_BOOLS)
    sensitive = [r["category_id"] for r in rows if r["sensitive"]]
    assert len(sensitive) == 5
    for r in rows:
        if r["sensitive"]:
            assert r["identity_hiding"] is True and r["auto_resolution_allowed"] is False


def test_missing_column_is_rejected(tmp_path: Path):
    header = [c for c in L.CATEGORY_COLUMNS if c != "sensitive"]
    row = [v for c, v in zip(L.CATEGORY_COLUMNS, _category_row()) if c != "sensitive"]
    p = _write(tmp_path / "grievance_category_master.csv", header, [row])
    with pytest.raises(L.CSVSchemaError, match="missing required column.*sensitive"):
        L.read_csv(p, L.CATEGORY_COLUMNS, L.CATEGORY_BOOLS)


def test_extra_column_is_ignored(tmp_path: Path):
    header = L.CATEGORY_COLUMNS + ["extra_col"]
    p = _write(tmp_path / "c.csv", header, [_category_row() + ["x"]])
    rows = L.read_csv(p, L.CATEGORY_COLUMNS, L.CATEGORY_BOOLS)
    assert len(rows) == 1 and "extra_col" not in rows[0]


def test_bad_boolean_is_rejected(tmp_path: Path):
    p = _write(tmp_path / "c.csv", L.CATEGORY_COLUMNS, [_category_row(sensitive="yes")])
    with pytest.raises(L.CSVSchemaError, match="must be 'True' or 'False'"):
        L.read_csv(p, L.CATEGORY_COLUMNS, L.CATEGORY_BOOLS)


def test_empty_file_is_rejected(tmp_path: Path):
    p = _write(tmp_path / "c.csv", L.CATEGORY_COLUMNS, [])
    with pytest.raises(L.CSVSchemaError, match="no data rows"):
        L.read_csv(p, L.CATEGORY_COLUMNS, L.CATEGORY_BOOLS)


def test_missing_file_is_rejected(tmp_path: Path):
    with pytest.raises(FileNotFoundError):
        L.load_all(None, tmp_path)  # type: ignore[arg-type]
