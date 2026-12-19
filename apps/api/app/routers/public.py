"""Figures anyone may see, with no login (docs/DECISIONS.md #116, #119). Counts only. A count below
SMALL_CELL_MIN is withheld, and sensitive or identity-hiding categories are never shown by category or place."""
from __future__ import annotations

import datetime as dt
from collections import Counter, defaultdict

from fastapi import APIRouter, Depends
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import settings
from app.db.models import AuditLog, Category, Department, Ticket
from app.db.session import get_db
from app.services.aggregates import cell, is_open, is_protected, public_share, rates

router = APIRouter(prefix="/api/public", tags=["public"])


@router.get("/stats")
def stats(db: Session = Depends(get_db)) -> dict:
    tickets = db.scalars(select(Ticket)).all()
    categories = {c.category_id: c for c in db.scalars(select(Category))}
    departments = {d.department_id: d.department_name for d in db.scalars(select(Department))}
    r = rates(tickets)
    by_department: dict = defaultdict(list)
    by_taluka: Counter = Counter()
    for t in tickets:
        if t.department_id:
            by_department[t.department_id].append(t)
        category = categories.get(t.category_id)
        # A place is named only for a complaint known not to be sensitive.
        if t.taluka and category and not is_protected(category):
            by_taluka[t.taluka.strip().title()] += 1
    department_rows = []
    for key, rows in by_department.items():
        d = rates(rows)
        department_rows.append({"department": departments.get(key, key), "received": cell(len(rows)),
                                "on_time_share": public_share(d["sla_on_time"], d["sla_n"])})
    shown_talukas = [{"taluka": name, "received": n} for name, n in by_taluka.most_common() if cell(n) is not None]
    enough = len(tickets) >= settings.SMALL_CELL_MIN
    return {
        "generated_at": dt.datetime.now(dt.UTC).isoformat(),
        "small_cell_min": settings.SMALL_CELL_MIN,
        "totals": {"received": cell(len(tickets)), "open": cell(sum(is_open(t) for t in tickets)),
                   "closed": cell(sum(t.status == "CLOSED" for t in tickets))},
        "median_resolve_days": r["median_resolve_days"] if r["closed_n"] >= settings.SMALL_CELL_MIN else None,
        "on_time_share": public_share(r["sla_on_time"], r["sla_n"]),
        "decided_by_ai_share": public_share(r["auto_lane"], r["decided_n"]),
        "reopen_rate": public_share(r["reopened"], r["reached_fix_n"]),
        "by_department": sorted((d for d in department_rows if d["received"] is not None), key=lambda d: -d["received"]) if enough else [],
        "by_taluka": shown_talukas,
        "withheld": {"departments": sum(d["received"] is None for d in department_rows), "talukas": len(by_taluka) - len(shown_talukas)},
    }


@router.get("/cost")
def cost(db: Session = Depends(get_db)) -> dict:
    """Average AI tokens per complaint, from the counts each AI step stored in its audit row. With list prices set,
    also what that would cost; the free tier itself costs nothing."""
    per_ticket: dict = defaultdict(lambda: {"input": 0, "output": 0, "calls": 0})
    rows = db.execute(select(AuditLog.ticket_id, AuditLog.output).where(AuditLog.ticket_id.is_not(None), AuditLog.output.has_key("usage")))
    for ticket_id, output in rows:
        usage = output.get("usage") or {}
        if not usage:
            continue
        t = per_ticket[ticket_id]
        t["input"] += int(usage.get("input", 0))
        t["output"] += int(usage.get("output", 0))
        t["calls"] += 1
    n = len(per_ticket)
    prices = (settings.LLM_PRICE_INPUT_USD, settings.LLM_PRICE_OUTPUT_USD)
    out: dict = {
        "model": settings.llm_model, "complaints": cell(n), "avg_input_tokens": None, "avg_output_tokens": None, "avg_calls": None,
        "price_usd_per_million": None if None in prices else {"input": prices[0], "output": prices[1]},
        "avg_cost_usd": None, "avg_cost_inr": None,
    }
    if n < settings.SMALL_CELL_MIN:
        return out
    avg_in, avg_out = (sum(t[k] for t in per_ticket.values()) / n for k in ("input", "output"))
    out |= {"avg_input_tokens": round(avg_in), "avg_output_tokens": round(avg_out),
            "avg_calls": round(sum(t["calls"] for t in per_ticket.values()) / n, 1)}
    if None not in prices:
        usd = avg_in / 1e6 * prices[0] + avg_out / 1e6 * prices[1]
        out["avg_cost_usd"] = round(usd, 6)
        out["avg_cost_inr"] = None if settings.USD_INR is None else round(usd * settings.USD_INR, 4)
    return out
