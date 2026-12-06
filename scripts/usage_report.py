"""Read-only operational counts; never returns identities or session IDs."""
import json
import sqlite3
from contextlib import closing
from datetime import datetime, timedelta, timezone
from pathlib import Path


def usage_report(database_path, now=None):
    now = now or datetime.now(timezone.utc)
    result = {"as_of_utc": now.isoformat(), "measurement": "opt_in_sessions_not_unique_people"}
    uri = Path(database_path).resolve().as_uri() + "?mode=ro"
    with closing(sqlite3.connect(uri, uri=True, timeout=5)) as connection:
        tables = {row[0] for row in connection.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        result["sessions"] = {}
        for days in (7, 30, 90):
            since = (now - timedelta(days=days - 1)).date().isoformat()
            rows = connection.execute("SELECT event,COUNT(DISTINCT session) FROM usage_sessions WHERE day>=? AND day<=? GROUP BY event", (since, now.date().isoformat())).fetchall() if "usage_sessions" in tables else []
            result["sessions"][str(days) + "_days"] = dict(rows)
        if "usage_sessions" in tables:
            result["daily_sessions"] = [dict(zip(("day", "event", "sessions"), row)) for row in connection.execute("SELECT day,event,COUNT(DISTINCT session) FROM usage_sessions WHERE day>=? AND day<=? GROUP BY day,event ORDER BY day", ((now-timedelta(days=6)).date().isoformat(), now.date().isoformat()))]
        result["accounts_by_role"] = dict(connection.execute("SELECT role,COUNT(*) FROM users GROUP BY role"))
        result["new_accounts_7_days"] = connection.execute("SELECT COUNT(*) FROM users WHERE role!='admin' AND created_at>=?", ((now-timedelta(days=6)).date().isoformat(),)).fetchone()[0]
        result["saved_analyses"] = connection.execute("SELECT COUNT(*) FROM analyses").fetchone()[0]
        result["billing_accounts"] = [dict(zip(("mode", "status", "count"), row)) for row in connection.execute("SELECT mode,status,COUNT(*) FROM billing_accounts GROUP BY mode,status")]
        result["business_requests"] = [dict(zip(("kind", "status", "count"), row)) for row in connection.execute("SELECT kind,status,COUNT(*) FROM business_requests GROUP BY kind,status")] if "business_requests" in tables else []
    return result


def log_usage_report(database_path):
    try:
        print("Cenlio usage report: " + json.dumps(usage_report(database_path)), flush=True)
    except (OSError, sqlite3.Error, ValueError):
        print("Cenlio usage report: unavailable", flush=True)
