"""Engagement analytics over leads and their activity log."""
from __future__ import annotations

from collections import Counter, defaultdict
from datetime import date, datetime, timedelta, timezone
from typing import Optional

from sqlalchemy import func
from sqlmodel import Session, select

from mhp.models import CALL_OUTCOMES, LEAD_STATUSES, Activity, Lead

CONNECT_OUTCOMES = {"spoke_manager", "spoke_owner", "not_interested"}


def local_date(ts: datetime) -> date:
    """Activity timestamps are stored as naive UTC; bucket them by the server's local day."""
    return ts.replace(tzinfo=timezone.utc).astimezone().date()


def build(session: Session, days: int = 30, state: Optional[str] = None,
          today: Optional[date] = None) -> dict:
    today = today or datetime.now().astimezone().date()
    start = today - timedelta(days=days - 1)
    prev_start = start - timedelta(days=days)
    # Pad a day either side so the UTC->local conversion can't drop edge events.
    since_utc = datetime.combine(prev_start - timedelta(days=1), datetime.min.time())

    lead_filter = [Lead.state == state.upper()] if state else []

    # ---- pipeline
    by_status = dict(session.exec(select(Lead.status, func.count()).where(*lead_filter)
                                  .group_by(Lead.status)).all())
    total = sum(by_status.values())
    with_phone = session.exec(select(func.count()).select_from(Lead)
                              .where(Lead.phone.is_not(None), *lead_filter)).one()
    worked = total - by_status.get("new", 0)

    # ---- activity in the window (and the window before it, for deltas)
    act_stmt = (select(Activity, Lead.park_name, Lead.state).join(Lead, Lead.id == Activity.lead_id)
                .where(Activity.created_at >= since_utc, *lead_filter))
    rows = session.exec(act_stmt).all()
    calls_now, calls_prev, connects_now, connects_prev = 0, 0, 0, 0
    per_day = {start + timedelta(days=i): {"calls": 0, "connects": 0} for i in range(days)}
    outcomes = Counter()
    state_calls = Counter()
    touched_now = set()
    for act, _name, lead_state in rows:
        d = local_date(act.created_at)
        in_now = start <= d <= today
        in_prev = prev_start <= d < start
        if act.kind == "call":
            connected = act.outcome in CONNECT_OUTCOMES
            if in_now:
                calls_now += 1
                connects_now += connected
                per_day[d]["calls"] += 1
                per_day[d]["connects"] += connected
                outcomes[act.outcome or "unknown"] += 1
                state_calls[lead_state] += 1
            elif in_prev:
                calls_prev += 1
                connects_prev += connected
        if in_now:
            touched_now.add(act.lead_id)

    # ---- by state
    state_rows = session.exec(
        select(Lead.state, Lead.status, func.count()).where(*lead_filter).group_by(Lead.state, Lead.status)
    ).all()
    states = defaultdict(lambda: {s: 0 for s in LEAD_STATUSES})
    for st, status, n in state_rows:
        states[st or "?"][status] = n
    by_state = []
    for st, counts in states.items():
        leads = sum(counts.values())
        worked_st = leads - counts["new"]
        by_state.append({
            "state": st, "leads": leads, "worked": worked_st, "interested": counts["interested"],
            "dead": counts["dead"], "calls": state_calls.get(st, 0),
            "worked_pct": round(100 * worked_st / leads, 1) if leads else 0,
        })
    by_state.sort(key=lambda r: (-r["worked"], -r["leads"]))

    # ---- follow-ups
    fu_stmt = (select(Lead).where(Lead.follow_up_on.is_not(None), Lead.follow_up_on <= today,
                                  Lead.status.not_in(["dead"]), *lead_filter)
               .order_by(Lead.follow_up_on).limit(25))
    follow_ups = [{"id": l.id, "park_name": l.park_name, "state": l.state, "phone": l.phone,
                   "follow_up_on": l.follow_up_on.isoformat(), "status": l.status,
                   "overdue": l.follow_up_on < today} for l in session.exec(fu_stmt).all()]
    fu_due = session.exec(select(func.count()).select_from(Lead).where(
        Lead.follow_up_on.is_not(None), Lead.follow_up_on <= today, Lead.status != "dead", *lead_filter)).one()

    # ---- recent activity feed
    recent_stmt = (select(Activity, Lead.park_name).join(Lead, Lead.id == Activity.lead_id)
                   .where(*lead_filter).order_by(Activity.created_at.desc()).limit(30))
    recent = [{"lead_id": a.lead_id, "park_name": name, "kind": a.kind, "outcome": a.outcome,
               "from_status": a.from_status, "to_status": a.to_status, "note": a.note,
               "at": a.created_at.replace(tzinfo=timezone.utc).isoformat()}
              for a, name in session.exec(recent_stmt).all()]

    return {
        "window": {"days": days, "start": start.isoformat(), "end": today.isoformat()},
        "kpis": {
            "total": total, "with_phone": with_phone, "worked": worked,
            "worked_pct": round(100 * worked / total, 1) if total else 0,
            "interested": by_status.get("interested", 0),
            "calls": calls_now, "calls_prev": calls_prev,
            "connects": connects_now, "connects_prev": connects_prev,
            "connect_rate": round(100 * connects_now / calls_now, 1) if calls_now else None,
            "leads_touched": len(touched_now), "follow_ups_due": fu_due,
        },
        "pipeline": [{"status": s, "count": by_status.get(s, 0)} for s in LEAD_STATUSES],
        "calls_by_day": [{"date": d.isoformat(), **v} for d, v in sorted(per_day.items())],
        "outcomes": [{"outcome": o, "count": outcomes.get(o, 0)} for o in CALL_OUTCOMES],
        "by_state": by_state,
        "follow_ups": follow_ups,
        "recent": recent,
    }
