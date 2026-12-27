import json
import sqlite3
import tempfile
import unittest
from unittest.mock import Mock, patch, call
from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path
from data.database import initialize_database
from scripts.usage_report import REPORT_INTERVAL_SECONDS, log_usage_report, run_usage_reports, usage_report


class UsageReportTests(unittest.TestCase):
    def test_distinct_opt_in_sessions_and_periods_without_identifiers(self):
        with tempfile.TemporaryDirectory() as directory:
            db = Path(directory) / "report.sqlite"
            initialize_database(db)
            with closing(sqlite3.connect(db)) as connection, connection:
                connection.execute("CREATE TABLE usage_sessions(day TEXT,session TEXT,event TEXT)")
                connection.executemany("INSERT INTO usage_sessions VALUES(?,?,?)", [
                    ("2026-12-06", "private-session", "visit"),
                    ("2026-12-05", "private-session", "visit"),
                    ("2026-12-01", "other-private-session", "visit"),
                    ("2026-11-01", "old-session", "visit")])
            result = usage_report(db, datetime(2026,12,6,tzinfo=timezone.utc))
            self.assertEqual(result["sessions"]["7_days"]["visit"], 2)
            self.assertEqual(result["sessions"]["30_days"]["visit"], 2)
            self.assertEqual(result["sessions"]["90_days"]["visit"], 3)
            self.assertNotIn("private-session", json.dumps(result))

    def test_unmeasured_database_does_not_invent_visitors(self):
        with tempfile.TemporaryDirectory() as directory:
            db = Path(directory) / "report.sqlite"
            initialize_database(db)
            result = usage_report(db)
            self.assertEqual(result["sessions"]["7_days"], {})
            self.assertEqual(result["saved_analyses"], 0)

    def test_private_aggregate_activity_does_not_log_names_or_identifiers(self):
        with tempfile.TemporaryDirectory() as directory:
            db = Path(directory) / "report.sqlite"
            initialize_database(db)
            now = datetime(2026, 12, 26, 15, tzinfo=timezone.utc)
            start = int(datetime(2026, 12, 25, tzinfo=timezone.utc).timestamp())
            with closing(sqlite3.connect(db)) as connection, connection:
                connection.executemany(
                    "INSERT INTO users(name,email,password_hash,password_salt,created_at,role) VALUES(?,?,?,?,?,?)",
                    [
                        ("Private Person", "private@example.test", "private-hash", "private-salt", "2026-12-25 09:00 UTC", "user"),
                        ("Administrator", "admin@example.test", "private-hash", "private-salt", "2026-12-25 09:00 UTC", "admin"),
                        ("Older", "older@example.test", "private-hash", "private-salt", "2026-12-01 09:00 UTC", "user"),
                    ],
                )
                connection.execute(
                    "INSERT INTO document_ai_dossiers(user_id,profile,label,result_json,fingerprint,created_at,updated_at) VALUES(?,?,?,?,?,?,?)",
                    (1, "private-profile", "private-label", "private-document-text", "private-fingerprint", start, start+90000),
                )
                connection.executemany(
                    "INSERT INTO document_ai_attempts(user_id,profile,started_at,status,consent_version) VALUES(?,?,?,?,?)",
                    [(1, "private-profile", start, "prepared", "1"),
                     (1, "private-profile", start, "failed", "1"),
                     (1, "private-profile", start+90000, "prepared", "1")],
                )
                connection.execute("CREATE TABLE usage_sessions(day TEXT,session TEXT,event TEXT)")
                connection.executemany("INSERT INTO usage_sessions VALUES(?,?,?)", [
                    ("2026-12-25", "one-session", "visit"),
                    ("2026-12-25", "one-session", "visit"),
                    ("2026-12-26", "another-session", "visit"),
                    ("2026-12-26", "one-session", "unexpected-private-event"),
                ])
            before = db.read_bytes()
            result = usage_report(db, now)
            self.assertEqual(db.read_bytes(), before)
            self.assertEqual(result["day_boundary"], "UTC")
            self.assertTrue(result["current_day_partial"])
            self.assertEqual(result["new_accounts_7_days"], 1)
            self.assertEqual(result["saved_ai_dossiers"], 1)
            self.assertEqual(result["sessions"]["7_days"]["visit"], 2)
            self.assertEqual(result["daily_activity"][-2],
                             {"day": "2026-12-25", "new_accounts": 1,
                              "new_saved_ai_dossiers": 1, "prepared_ai_drafts": 1})
            self.assertEqual(result["daily_activity"][-1],
                             {"day": "2026-12-26", "new_accounts": 0,
                              "new_saved_ai_dossiers": 0, "prepared_ai_drafts": 1})
            encoded = json.dumps(result)
            for secret in ("private", "Private Person", "Administrator", "one-session", "another-session"):
                self.assertNotIn(secret, encoded)

    def test_worker_reports_at_start_and_hourly_then_stops(self):
        stop = Mock()
        stop.is_set.return_value = False
        stop.wait.side_effect = [False, True]
        with patch("scripts.usage_report.log_usage_report") as logger:
            run_usage_reports("private.sqlite", stop)
        self.assertEqual(logger.call_args_list, [call("private.sqlite"), call("private.sqlite")])
        self.assertEqual(stop.wait.call_args_list, [call(REPORT_INTERVAL_SECONDS)] * 2)
        self.assertEqual(REPORT_INTERVAL_SECONDS, 3600)

    def test_unavailable_report_does_not_expose_errors_or_paths(self):
        with patch("scripts.usage_report.usage_report", side_effect=sqlite3.Error("private-name")), patch("builtins.print") as output:
            log_usage_report("/private/database")
        output.assert_called_once_with("Cenlio usage report: unavailable", flush=True)

    def test_actual_entry_point_respects_opt_in_and_deduplicates_reruns(self):
        from streamlit.testing.v1 import AppTest
        from services.usage_measurement import summary
        with tempfile.TemporaryDirectory() as directory:
            db = Path(directory) / "report.sqlite"
            initialize_database(db)
            with patch("components.usage_measurement.DATABASE_PATH", db):
                app = AppTest.from_file(str(Path(__file__).resolve().parents[1] / "indice_immo.py"), default_timeout=25).run()
                self.assertFalse(app.exception)
                self.assertFalse(app.checkbox(key="usage_consent").value)
                self.assertEqual(summary(db)["visit"], 0)
                app.checkbox(key="usage_consent").set_value(True).run()
                self.assertFalse(app.exception)
                self.assertEqual(summary(db)["visit"], 1)
                app.run()
                self.assertEqual(summary(db)["visit"], 1)
                app.checkbox(key="usage_consent").set_value(False).run()
                self.assertFalse(app.exception)
                with closing(sqlite3.connect(db)) as connection:
                    # Only the one session opted in; its reruns never inflate totals.
                    self.assertEqual(connection.execute("SELECT COUNT(*) FROM usage_sessions").fetchone()[0], 1)
                second = AppTest.from_file(str(Path(__file__).resolve().parents[1] / "indice_immo.py"), default_timeout=25).run()
                self.assertFalse(second.exception)
                self.assertEqual(summary(db)["visit"], 1)
                second.checkbox(key="usage_consent").set_value(True).run()
                self.assertFalse(second.exception)
                self.assertEqual(summary(db)["visit"], 2)
