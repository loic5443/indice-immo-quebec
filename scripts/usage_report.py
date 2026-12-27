"""Read-only operational counts; never returns identities or session IDs."""
import json
import sqlite3
from contextlib import closing
from datetime import datetime, timedelta, timezone
from pathlib import Path

from services.usage_measurement import EVENTS


# Emit one small aggregate snapshot per hour through the private Render logs.
# No public API, new service, additional analytics provider or tracking code.
REPORT_INTERVAL_SECONDS = 3600


def usage_report(database_path, now=None):
    now = now or datetime.now(timezone.utc)
    if now.tzinfo is None:
        raise ValueError("Usage report requires an aware timestamp.")
    now = now.astimezone(timezone.utc)
    today = now.date()
    first = today - timedelta(days=6)
    days = [(first + timedelta(days=offset)).isoformat() for offset in range(7)]
    tomorrow = (today + timedelta(days=1)).isoformat()
    allowed_events = tuple(sorted(EVENTS))
    event_parameters = ",".join("?" for _ in allowed_events)
    result = {
        "as_of_utc": now.isoformat(),
        "measurement": "opt_in_sessions_not_unique_people",
        "day_boundary": "UTC",
        "current_day_partial": True,
    }
    uri = Path(database_path).resolve().as_uri() + "?mode=ro"
    with closing(sqlite3.connect(uri, uri=True, timeout=5)) as connection:
        # All aggregate queries see the same read-only snapshot.
        connection.execute("BEGIN")
        tables = {row[0] for row in connection.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        result["sessions"] = {}
        for count in (7, 30, 90):
            since = (today - timedelta(days=count - 1)).isoformat()
            rows = connection.execute(
                f"SELECT event,COUNT(DISTINCT session) FROM usage_sessions "
                f"WHERE day>=? AND day<=? AND event IN ({event_parameters}) GROUP BY event",
                (since, today.isoformat(), *allowed_events),
            ).fetchall() if "usage_sessions" in tables else []
            result["sessions"][str(count) + "_days"] = dict(rows)
        result["daily_sessions"] = []
        if "usage_sessions" in tables:
            result["daily_sessions"] = [
                dict(zip(("day", "event", "sessions"), row))
                for row in connection.execute(
                    f"SELECT day,event,COUNT(DISTINCT session) FROM usage_sessions "
                    f"WHERE day>=? AND day<=? AND event IN ({event_parameters}) "
                    f"GROUP BY day,event ORDER BY day",
                    (days[0], days[-1], *allowed_events),
                )
            ]

        result["accounts_by_role"] = dict(connection.execute(
            "SELECT CASE WHEN role='admin' THEN 'admin' ELSE 'user' END,COUNT(*) FROM users GROUP BY 1"
        ))
        accounts_by_day = dict(connection.execute(
            "SELECT substr(created_at,1,10),COUNT(*) FROM users "
            "WHERE role!='admin' AND created_at>=? AND created_at<? GROUP BY 1",
            (days[0], tomorrow),
        ))
        result["new_accounts_7_days"] = sum(accounts_by_day.get(day, 0) for day in days)
        result["saved_analyses"] = connection.execute("SELECT COUNT(*) FROM analyses").fetchone()[0]

        # These counts come from records already needed for the account/dossier.
        # They do not consult document text, names, emails, IPs or user identifiers.
        # Deleted records are not retained by this report. Tests on customer accounts
        # can be present; a prepared draft does not imply a saved/paid dossier.
        first_epoch = int(datetime.combine(first, datetime.min.time(), timezone.utc).timestamp())
        until_epoch = int(now.timestamp()) + 1
        saved_by_day = None
        if "document_ai_dossiers" in tables:
            result["saved_ai_dossiers"] = connection.execute(
                "SELECT COUNT(*) FROM document_ai_dossiers"
            ).fetchone()[0]
            saved_by_day = dict(connection.execute(
                "SELECT date(created_at,'unixepoch'),COUNT(*) FROM document_ai_dossiers "
                "WHERE created_at>=? AND created_at<? GROUP BY 1",
                (first_epoch, until_epoch),
            ))
        prepared_by_day = None
        if "document_ai_attempts" in tables:
            prepared_by_day = dict(connection.execute(
                "SELECT date(started_at,'unixepoch'),COUNT(*) FROM document_ai_attempts "
                "WHERE status='prepared' AND started_at>=? AND started_at<? GROUP BY 1",
                (first_epoch, until_epoch),
            ))
        result["daily_activity"] = [
            {
                "day": day,
                "new_accounts": accounts_by_day.get(day, 0),
                "new_saved_ai_dossiers": saved_by_day.get(day, 0) if saved_by_day is not None else None,
                "prepared_ai_drafts": prepared_by_day.get(day, 0) if prepared_by_day is not None else None,
            }
            for day in days
        ]
        result["billing_accounts"] = [
            dict(zip(("mode", "status", "count"), row))
            for row in connection.execute("SELECT mode,status,COUNT(*) FROM billing_accounts GROUP BY mode,status")
        ]
        result["business_requests"] = [
            dict(zip(("kind", "status", "count"), row))
            for row in connection.execute("SELECT kind,status,COUNT(*) FROM business_requests GROUP BY kind,status")
        ] if "business_requests" in tables else []
    return result


def log_usage_report(database_path):
    try:
        print("Cenlio usage report: " + json.dumps(usage_report(database_path)), flush=True)
    except (OSError, sqlite3.Error, ValueError):
        print("Cenlio usage report: unavailable", flush=True)


def run_usage_reports(database_path, stop):
    """Report at startup and hourly, until the existing service supervisor stops."""
    while not stop.is_set():
        log_usage_report(database_path)
        if stop.wait(REPORT_INTERVAL_SECONDS):
            break
