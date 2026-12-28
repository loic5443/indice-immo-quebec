"""Read-only operational counts; never returns identities or session IDs."""
import json
import sqlite3
from contextlib import closing
from datetime import datetime, timedelta, timezone
from pathlib import Path

from services.usage_measurement import EVENTS, configured_test_emails, prune_expired


# Emit one small aggregate snapshot per hour through the private Render logs.
# No public API, new service, additional analytics provider or tracking code.
REPORT_INTERVAL_SECONDS = 3600


def usage_report(database_path, now=None, *, environment=None):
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
        "session_scope": "consented_app_sessions_only_not_unique_people_bot_filter_unavailable",
        "funnel_note": "independent event counts per consenting session; not a sequential cohort or sales attribution",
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
        # Publish only total distinct session counts by event. Neither the
        # session identifier nor account ID is selected into the report.
        stages = ("visit", "ai_workspace_view", "ai_trial_intent", "ai_example_intent", "account_created",
                  "ai_prepare_requested", "ai_draft_prepared", "ai_dossier_saved",
                  "checkout_started")
        result["consented_stage_sessions"] = {
            period: {event: counts.get(event, 0) for event in stages}
            for period, counts in result["sessions"].items()
        }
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

        # Existing report keys above retain their operational meaning. The
        # client-oriented counts below exclude admins and explicitly configured
        # QA accounts. Exact emails are used only as SQL filter parameters; no
        # new identifiers are collected, persisted, or emitted.
        test_emails = configured_test_emails(environment)
        condition = "role!='admin'"
        if test_emails:
            condition += " AND lower(trim(email)) NOT IN (" + ",".join("?" for _ in test_emails) + ")"
        eligible = "WITH eligible AS (SELECT id FROM users WHERE " + condition + ") "
        client_accounts = connection.execute(eligible + "SELECT COUNT(*) FROM eligible", test_emails).fetchone()[0]
        client_accounts_by_day = dict(connection.execute(
            eligible + "SELECT substr(created_at,1,10),COUNT(*) FROM users JOIN eligible USING(id) WHERE created_at>=? AND created_at<? GROUP BY 1",
            (*test_emails, days[0], tomorrow),
        ))
        qualified = {
            "known_test_exclusion_configured": bool(test_emails),
            "known_test_accounts_excluded": result["accounts_by_role"].get("user", 0) - client_accounts,
            "definition": "non_admin_accounts_excluding_configured_test_accounts",
            "accounts": client_accounts,
            "new_accounts_7_days": sum(client_accounts_by_day.get(day, 0) for day in days),
            "saved_ai_dossiers": None,
            "prepared_ai_drafts_7_days": None,
            "saved_analyses": connection.execute(
                eligible + "SELECT COUNT(*) FROM analyses JOIN eligible ON analyses.user_id=eligible.id",
                test_emails,
            ).fetchone()[0],
            "billing_live_status": [
                {"status": status, "count": count} for status, count in connection.execute(
                    eligible + "SELECT status,COUNT(*) FROM billing_accounts JOIN eligible ON billing_accounts.user_id=eligible.id WHERE mode='live' GROUP BY status",
                    test_emails,
                )
            ],
        }
        client_saved_by_day = None
        if "document_ai_dossiers" in tables:
            qualified["saved_ai_dossiers"] = connection.execute(
                eligible + "SELECT COUNT(*) FROM document_ai_dossiers JOIN eligible ON document_ai_dossiers.user_id=eligible.id",
                test_emails,
            ).fetchone()[0]
            client_saved_by_day = dict(connection.execute(
                eligible + "SELECT date(created_at,'unixepoch'),COUNT(*) FROM document_ai_dossiers JOIN eligible ON document_ai_dossiers.user_id=eligible.id WHERE created_at>=? AND created_at<? GROUP BY 1",
                (*test_emails, first_epoch, until_epoch),
            ))
        client_prepared_by_day = None
        if "document_ai_attempts" in tables:
            client_prepared_by_day = dict(connection.execute(
                eligible + "SELECT date(started_at,'unixepoch'),COUNT(*) FROM document_ai_attempts JOIN eligible ON document_ai_attempts.user_id=eligible.id WHERE status='prepared' AND started_at>=? AND started_at<? GROUP BY 1",
                (*test_emails, first_epoch, until_epoch),
            ))
            qualified["prepared_ai_drafts_7_days"] = sum(client_prepared_by_day.get(day, 0) for day in days)
        qualified["daily_activity"] = [
            {"day": day,
             "new_accounts": client_accounts_by_day.get(day, 0),
             "new_saved_ai_dossiers": client_saved_by_day.get(day, 0) if client_saved_by_day is not None else None,
             "prepared_ai_drafts": client_prepared_by_day.get(day, 0) if client_prepared_by_day is not None else None}
            for day in days
        ]
        result["non_test_business_activity"] = qualified
    return result


def log_usage_report(database_path):
    try:
        print("Cenlio usage report: " + json.dumps(usage_report(database_path)), flush=True)
    except (OSError, sqlite3.Error, ValueError):
        print("Cenlio usage report: unavailable", flush=True)


def run_usage_reports(database_path, stop):
    """Report at startup and hourly, until the existing service supervisor stops."""
    while not stop.is_set():
        try:
            if Path(database_path).is_file():
                prune_expired(database_path)
        except (OSError, sqlite3.Error):
            pass  # Retention maintenance must not block the aggregate snapshot.
        log_usage_report(database_path)
        if stop.wait(REPORT_INTERVAL_SECONDS):
            break
