"""Opt-in session funnel; never collects addresses, money, IPs or user IDs."""
from contextlib import closing
from datetime import datetime, timedelta, timezone
import os
import re
import sqlite3

EVENTS = {
    "visit", "demo", "analysis_started", "analysis_completed", "premium",
    "checkout_started", "offers_completed", "ai_workspace_view",
    "ai_trial_intent", "ai_example_intent", "account_created",
    "ai_prepare_requested", "ai_draft_prepared", "ai_dossier_saved",
}

def configured_test_emails(environment=None):
    """Exact private server allowlist; never emit test emails in metrics or logs."""
    env = os.environ if environment is None else environment
    return tuple(sorted({value.strip().casefold() for value in
                         env.get("CENLIO_METRICS_TEST_EMAILS", "").split(",")
                         if value.strip()}))

def excluded_account(user, environment=None):
    return bool(isinstance(user, dict) and (user.get("role") == "admin" or
                str(user.get("email") or "").strip().casefold() in configured_test_emails(environment)))

def forget(path, session):
    """Withdrawal or excluded login removes only this anonymous session's rows."""
    if not re.fullmatch(r"[a-f0-9]{32}", session):
        raise ValueError("Invalid measurement session")
    with closing(sqlite3.connect(path, timeout=0.25)) as db, db:
        if db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='usage_sessions'").fetchone():
            db.execute("DELETE FROM usage_sessions WHERE session=?", (session,))


def record(path, session, event, consent=False):
    if consent is not True:
        return False
    if event not in EVENTS or not re.fullmatch(r"[a-f0-9]{32}", session):
        raise ValueError("Invalid measurement")
    now = datetime.now(timezone.utc)
    with closing(sqlite3.connect(path, timeout=0.25)) as db, db:
        db.execute("CREATE TABLE IF NOT EXISTS usage_sessions (day TEXT NOT NULL, session TEXT NOT NULL, event TEXT NOT NULL, PRIMARY KEY(day,session,event))")
        db.execute("DELETE FROM usage_sessions WHERE day < ?", ((now-timedelta(days=89)).date().isoformat(),))
        # Visit and action share a single transaction, but no account identifier.
        day = now.date().isoformat()
        db.executemany("INSERT OR IGNORE INTO usage_sessions VALUES (?,?,?)",
                       [(day, session, value) for value in {"visit", event}])
    return True

def prune_expired(path, now=None):
    """Expire old session rows even if no new visitor opts in."""
    now = now or datetime.now(timezone.utc)
    cutoff = (now.astimezone(timezone.utc)-timedelta(days=89)).date().isoformat()
    with closing(sqlite3.connect(path, timeout=5)) as db, db:
        if db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='usage_sessions'").fetchone():
            db.execute("DELETE FROM usage_sessions WHERE day < ?", (cutoff,))

def summary(path, days=7):
    since=(datetime.now(timezone.utc)-timedelta(days=days-1)).date().isoformat()
    with closing(sqlite3.connect(path, timeout=5)) as db:
        exists=db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='usage_sessions'").fetchone()
        if not exists:
            return {event:0 for event in sorted(EVENTS)}
        rows=db.execute("SELECT event,COUNT(DISTINCT session) FROM usage_sessions WHERE day>=? GROUP BY event", (since,)).fetchall()
    return {event:dict(rows).get(event,0) for event in sorted(EVENTS)}
