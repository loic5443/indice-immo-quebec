import json
import sqlite3
import tempfile
import unittest
from unittest.mock import Mock, patch, call
from contextlib import closing
from datetime import datetime, timedelta, timezone
from pathlib import Path
from data.database import initialize_database
from scripts.usage_report import REPORT_INTERVAL_SECONDS, log_usage_report, run_usage_reports, usage_report
from services.usage_measurement import record, summary, forget, prune_expired, configured_test_emails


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
                self.assertNotIn("usage_choice_v2", [c.key for c in app.checkbox])
                self.assertEqual(summary(db)["visit"], 0)
                app.button(key="secondary_privacy").click().run()
                self.assertFalse(app.checkbox(key="usage_choice_v2").value)
                self.assertEqual(summary(db)["visit"], 0)
                app.checkbox(key="usage_choice_v2").set_value(True).run()
                self.assertFalse(app.exception)
                self.assertEqual(summary(db)["visit"], 1)
                app.run()
                self.assertEqual(summary(db)["visit"], 1)
                app.checkbox(key="usage_choice_v2").set_value(False).run()
                self.assertFalse(app.exception)
                with closing(sqlite3.connect(db)) as connection:
                    # Withdrawal removes this session, without affecting others.
                    self.assertEqual(connection.execute("SELECT COUNT(*) FROM usage_sessions").fetchone()[0], 0)
                second = AppTest.from_file(str(Path(__file__).resolve().parents[1] / "indice_immo.py"), default_timeout=25).run()
                self.assertFalse(second.exception)
                self.assertEqual(summary(db)["visit"], 0)
                self.assertNotIn("usage_choice_v2", [c.key for c in second.checkbox])
                second.button(key="secondary_privacy").click().run()
                second.checkbox(key="usage_choice_v2").set_value(True).run()
                self.assertFalse(second.exception)
                self.assertEqual(summary(db)["visit"], 1)
                second.radio(key="primary_navigation").set_value("Accueil").run()
                self.assertNotIn("usage_choice_v2", [c.key for c in second.checkbox])
                second.button(key="home_document_ai").click().run()
                self.assertNotIn("usage_choice_v2", [c.key for c in second.checkbox])
                self.assertFalse(second.exception)
                self.assertEqual(summary(db)["ai_trial_intent"], 1)
                self.assertEqual(summary(db)["ai_workspace_view"], 1)
                second.run()
                self.assertEqual(summary(db)["ai_trial_intent"], 1)
                self.assertEqual(summary(db)["visit"], 1)
                second.button(key="secondary_privacy").click().run()
                self.assertTrue(second.checkbox(key="usage_choice_v2").value)
                second.checkbox(key="usage_choice_v2").set_value(False).run()
                self.assertEqual(summary(db)["ai_trial_intent"], 0)
                self.assertEqual(summary(db)["ai_workspace_view"], 0)

    def test_legacy_opt_in_is_not_reused_and_rows_are_removed(self):
        from streamlit.testing.v1 import AppTest
        import uuid
        with tempfile.TemporaryDirectory() as directory:
            db = Path(directory) / "report.sqlite"
            initialize_database(db)
            old = uuid.uuid4().hex
            record(db, old, "visit", consent=True)
            with patch("components.usage_measurement.DATABASE_PATH", db):
                app = AppTest.from_string(
                    "import streamlit as st\n"
                    "from components.usage_measurement import measure, show_measurement_choice\n"
                    "st.session_state.setdefault('usage_consent', True)\n"
                    f"st.session_state.setdefault('usage_session', {old!r})\n"
                    "measure('ai_trial_intent')\n"
                    "show_measurement_choice()"
                ).run()
                self.assertFalse(app.exception)
                self.assertFalse(app.checkbox(key="usage_choice_v2").value)
                self.assertEqual(summary(db)["visit"], 0)
                self.assertEqual(summary(db)["ai_trial_intent"], 0)

    def test_anonymous_session_event_allowlist_and_retention(self):
        import uuid
        with tempfile.TemporaryDirectory() as directory:
            db = Path(directory) / "report.sqlite"
            initialize_database(db)
            a, b = uuid.uuid4().hex, uuid.uuid4().hex
            self.assertFalse(record(db, a, "visit", consent=False))
            self.assertEqual(summary(db)["visit"], 0)
            for event in ("visit", "ai_workspace_view", "ai_trial_intent", "ai_prepare_requested",
                          "ai_draft_prepared", "ai_dossier_saved", "checkout_started"):
                record(db, a, event, consent=True)
                record(db, a, event, consent=True)
            record(db, b, "visit", consent=True)
            with self.assertRaises(ValueError):
                record(db, a, "a_private_email@example.invalid", consent=True)
            with closing(sqlite3.connect(db)) as connection, connection:
                fields = [row[1] for row in connection.execute("PRAGMA table_info(usage_sessions)")]
                self.assertEqual(fields, ["day", "session", "event"])
                old = (datetime.now(timezone.utc).date() - timedelta(days=90)).isoformat()
                connection.execute("INSERT INTO usage_sessions VALUES(?,?,?)", (old, uuid.uuid4().hex, "visit"))
            prune_expired(db)
            result = usage_report(db)
            self.assertEqual(result["consented_stage_sessions"]["7_days"]["visit"], 2)
            self.assertEqual(result["consented_stage_sessions"]["7_days"]["ai_prepare_requested"], 1)
            self.assertEqual(result["consented_stage_sessions"]["7_days"]["ai_draft_prepared"], 1)
            self.assertEqual(result["consented_stage_sessions"]["7_days"]["account_created"], 0)
            for token in (a,b):
                self.assertNotIn(token, json.dumps(result))
            forget(db, a)
            self.assertEqual(summary(db)["visit"], 1)
            self.assertEqual(summary(db)["ai_prepare_requested"], 0)
            with closing(sqlite3.connect(db)) as connection:
                self.assertEqual(connection.execute("SELECT COUNT(*) FROM usage_sessions").fetchone()[0], 1)

    def test_exact_private_qa_exclusion_in_operational_counts(self):
        with tempfile.TemporaryDirectory() as directory:
            db = Path(directory) / "report.sqlite"
            initialize_database(db)
            now = datetime(2026,12,26,15,tzinfo=timezone.utc)
            start = int(now.timestamp())
            with closing(sqlite3.connect(db)) as connection, connection:
                connection.executemany(
                    "INSERT INTO users(name,email,password_hash,password_salt,created_at,role) VALUES(?,?,?,?,?,?)",
                    [("Normal account", "genuine@example.invalid", "fixture", "fixture", "2026-12-26 09:00 UTC", "user"),
                     ("QA account", "qa@example.invalid", "fixture", "fixture", "2026-12-26 09:00 UTC", "user"),
                     ("Administrator", "admin@example.invalid", "fixture", "fixture", "2026-12-26 09:00 UTC", "admin")])
                for user in (1,2,3):
                    connection.execute(
                        "INSERT INTO document_ai_dossiers(user_id,profile,label,result_json,fingerprint,created_at,updated_at) VALUES(?,?,?,?,?,?,?)",
                        (user, "fiction", "fiction", "fiction", "fiction", start, start))
                    connection.execute("INSERT INTO document_ai_attempts(user_id,profile,started_at,status,consent_version) VALUES(?,?,?,?,?)",
                                       (user,"fiction",start,"prepared","fiction"))
                    connection.execute("INSERT INTO billing_accounts(user_id,customer_id,mode,status) VALUES(?,?,?,?)",
                                       (user,"fiction-"+str(user),"live" if user != 3 else "test","active"))
            e = {"CENLIO_METRICS_TEST_EMAILS": " QA@EXAMPLE.INVALID,qa@example.invalid "}
            self.assertEqual(configured_test_emails(e), ("qa@example.invalid",))
            raw = usage_report(db, now, environment={})
            self.assertFalse(raw["non_test_business_activity"]["known_test_exclusion_configured"])
            self.assertEqual(raw["non_test_business_activity"]["accounts"], 2)
            result = usage_report(db, now, environment=e)
            q = result["non_test_business_activity"]
            self.assertTrue(q["known_test_exclusion_configured"])
            self.assertEqual(q["accounts"], 1)
            self.assertEqual(q["known_test_accounts_excluded"], 1)
            self.assertEqual(q["new_accounts_7_days"], 1)
            self.assertEqual(q["daily_activity"][-1], {"day":"2026-12-26","new_accounts":1,"new_saved_ai_dossiers":1,"prepared_ai_drafts":1})
            self.assertEqual(q["saved_ai_dossiers"], 1)
            self.assertEqual(q["prepared_ai_drafts_7_days"], 1)
            self.assertEqual(q["billing_live_status"], [{"status":"active","count":1}])
            self.assertEqual(result["accounts_by_role"]["user"], 2)
            self.assertEqual(result["saved_ai_dossiers"], 3)
            self.assertNotIn("example.invalid", json.dumps(result))

    def test_admin_and_test_login_remove_its_session_only(self):
        from streamlit.testing.v1 import AppTest
        with tempfile.TemporaryDirectory() as directory:
            db = Path(directory) / "report.sqlite"
            initialize_database(db)
            script = """
import streamlit as st
from components.usage_measurement import measure, show_measurement_choice
show_measurement_choice()
if st.button("Connect internal fixture"):
    st.session_state["current_user"] = {"role":"user","email":"qa@example.invalid"}
    measure("account_created")
if st.button("Connect administrator fixture"):
    st.session_state["current_user"] = {"role":"admin","email":"admin@example.invalid"}
    measure("account_created")
"""
            with patch("components.usage_measurement.DATABASE_PATH", db), patch.dict(
                "os.environ", {"CENLIO_METRICS_TEST_EMAILS":"qa@example.invalid"}
            ):
                ordinary = AppTest.from_string(script).run()
                ordinary.checkbox(key="usage_choice_v2").check().run()
                self.assertEqual(summary(db)["visit"], 1)
                for button_index in (0,1):
                    app = AppTest.from_string(script).run()
                    app.checkbox(key="usage_choice_v2").check().run()
                    self.assertEqual(summary(db)["visit"], 2)
                    app.button[button_index].click().run()
                    self.assertFalse(app.exception)
                    self.assertEqual(summary(db)["visit"], 1)
                    self.assertEqual(summary(db)["account_created"], 0)
                    app.run()
                    self.assertEqual(summary(db)["visit"], 1)

    def test_failed_withdrawal_blocks_future_events_until_deleted_and_rotates(self):
        from streamlit.testing.v1 import AppTest
        with tempfile.TemporaryDirectory() as directory:
            db = Path(directory) / "report.sqlite"
            initialize_database(db)
            script = """
import streamlit as st
from components.usage_measurement import show_measurement_choice, measure
show_measurement_choice()
if st.button("Fictional action"):
    measure("ai_trial_intent")
"""
            with patch("components.usage_measurement.DATABASE_PATH", db):
                app = AppTest.from_string(script).run()
                app.checkbox(key="usage_choice_v2").check().run()
                original = app.session_state["usage_session"]
                with patch("components.usage_measurement.forget", side_effect=sqlite3.OperationalError("busy")):
                    app.checkbox(key="usage_choice_v2").uncheck().run()
                    self.assertTrue(app.session_state["usage_forget_pending"])
                    app.checkbox(key="usage_choice_v2").check().run()
                    app.button[0].click().run()
                    self.assertEqual(summary(db)["ai_trial_intent"], 0)
                    self.assertEqual(app.session_state["usage_session"], original)
                app.run()
                self.assertNotEqual(app.session_state["usage_session"], original)
                self.assertEqual(summary(db)["visit"], 1)
                with closing(sqlite3.connect(db)) as connection:
                    self.assertIsNone(connection.execute("SELECT 1 FROM usage_sessions WHERE session=?", (original,)).fetchone())

    def test_actual_creation_of_account_counts_only_consent(self):
        import os
        import subprocess
        import sys
        root = Path(__file__).resolve().parents[1]
        script = """
from contextlib import closing
from data.database import DATABASE_PATH, initialize_database
from repositories.sqlite_repository import SQLiteRepository
from services.usage_measurement import summary
from streamlit.testing.v1 import AppTest
initialize_database()
with closing(SQLiteRepository(DATABASE_PATH)._connect()) as conn, conn:
    conn.execute("UPDATE beta_settings SET registrations_open=1, invitation_required=0")
for consent, email in ((False,"one@example.invalid"),(True,"two@example.invalid")):
    app = AppTest.from_file("indice_immo.py", default_timeout=25).run()
    assert not any(c.key == "usage_choice_v2" for c in app.checkbox)
    if consent:
        app.button(key="secondary_privacy").click().run()
        app.checkbox(key="usage_choice_v2").check().run()
        app.radio(key="primary_navigation").set_value("Accueil").run()
    app.button(key="home_document_ai").click().run()
    app.button(key="dossier_ai_signup").click().run()
    next(x for x in app.text_input if x.label == "Nom").set_value("Compte fictif")
    app.text_input(key="register_email").set_value(email)
    app.text_input(key="register_password").set_value("fiction-password-123")
    next(x for x in app.text_input if x.label == "Confirmer le mot de passe").set_value("fiction-password-123")
    next(b for b in app.button if b.label == "Créer mon compte").click().run()
    assert not app.exception and not app.error
    assert app.session_state["current_user"]["email"] == email
    assert summary(DATABASE_PATH)["account_created"] == int(consent)
"""
        with tempfile.TemporaryDirectory() as directory:
            env = dict(os.environ, IMMORADAR_DATABASE_PATH=str(Path(directory)/"qa.sqlite"),
                       IMMORADAR_BILLING_ENABLED="0", IMMORADAR_AUTH_EMAIL_ENABLED="0",
                       CENLIO_METRICS_TEST_EMAILS="")
            completed = subprocess.run([sys.executable, "-c", script], cwd=root,
                                       env=env, capture_output=True, text=True, timeout=120)
            self.assertEqual(completed.returncode, 0, completed.stdout+completed.stderr)

    def test_professional_checkout_request_never_counts_without_consent(self):
        from streamlit.testing.v1 import AppTest
        with tempfile.TemporaryDirectory() as directory:
            db = Path(directory) / "report.sqlite"
            initialize_database(db)
            script = f"""
from pathlib import Path
from unittest.mock import patch
from components.usage_measurement import show_measurement_choice
from components import transition
show_measurement_choice()
with patch.object(transition,'billing_account',return_value=None),patch.object(transition,'pilot_eligible',return_value=False),patch.object(transition,'create_checkout',return_value='https://checkout.stripe.com/fictional'):
    transition._billing({{'id':1}},Path({str(db)!r}))
"""
            with patch("components.usage_measurement.DATABASE_PATH", db):
                for consent in (False, True):
                    app = AppTest.from_string(script).run()
                    if consent:
                        app.checkbox(key="usage_choice_v2").check().run()
                    next(x for x in app.checkbox if x.label.startswith("J’accepte le paiement")).check().run()
                    app.button(key="pro_checkout").click().run()
                    self.assertFalse(app.exception)
                    self.assertEqual(summary(db)["checkout_started"], int(consent))
                    self.assertEqual(summary(db)["visit"], int(consent))
