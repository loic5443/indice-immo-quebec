"""Verified registration with isolated data and a mocked transactional sender."""
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]

SCRIPT = r"""
from contextlib import closing
import re
from unittest.mock import patch
from streamlit.testing.v1 import AppTest
from data.database import DATABASE_PATH, initialize_database
from repositories.sqlite_repository import SQLiteRepository

initialize_database()
repo = SQLiteRepository(DATABASE_PATH)
with closing(repo._connect()) as conn, conn:
    conn.execute("UPDATE beta_settings SET registrations_open=1, invitation_required=0")

messages = []
def fake_send(email, subject, body, **_kwargs):
    messages.append((email, re.search(r"<strong>([0-9]{8})</strong>", body).group(1)))

with patch("services.signup_verification.send_email", side_effect=fake_send):
    app = AppTest.from_file("indice_immo.py", default_timeout=25).run()
    app.button(key="home_document_ai").click().run()
    app.button(key="dossier_ai_signup").click().run()
    assert not app.exception, app.exception
    names = [x.key for x in app.text_input]
    assert names.index("signup_name") < names.index("signup_verified_email")
    assert "signup_code" not in names and "register_password" not in names
    app.text_input(key="signup_verified_email").set_value("wrong@example.invalid")
    app.button(key="signup_request_code").click().run()
    assert app.error and not messages
    app.text_input(key="signup_name").set_value("Compte fictif")
    app.button(key="signup_request_code").click().run()
    assert not app.exception, app.exception
    assert messages[-1][0] == "wrong@example.invalid"
    assert "signup_verified_email" not in [x.key for x in app.text_input]
    app.text_input(key="signup_code").set_value(messages[-1][1]).run()
    app.button(key="signup_edit_identity").click().run()
    assert not app.exception, app.exception
    assert app.text_input(key="signup_name").value == "Compte fictif"
    assert app.text_input(key="signup_verified_email").value == "wrong@example.invalid"
    app.text_input(key="signup_verified_email").set_value("correct@example.invalid")
    app.button(key="signup_request_code").click().run()
    assert not app.exception, app.exception
    assert messages[-1][0] == "correct@example.invalid"
    initial_challenge = app.session_state["signup_challenge"]
    app.text_input(key="signup_code").set_value(messages[-1][1]).run()
    app.button(key="signup_resend_code").click().run()
    assert not app.exception, app.exception
    assert app.session_state["signup_challenge"] != initial_challenge
    assert app.text_input(key="signup_code").value == ""
    code = messages[-1][1]
    app.text_input(key="signup_code").set_value(code)
    app.text_input(key="register_password").set_value("fiction-password-123")
    app.text_input(key="register_confirmation").set_value("fiction-password-123 ").run()
    assert not app.exception, app.exception
    assert any("ne correspond pas" in v.value for v in app.warning), app.warning
    app.button(key="signup_submit").click().run()
    assert not app.exception and app.error, app.exception
    assert repo.get_user_by_email("correct@example.invalid") is None
    assert app.text_input(key="signup_code").value == code
    with closing(repo._connect()) as conn:
        assert conn.execute("SELECT SUM(attempts) FROM signup_challenges").fetchone()[0] == 0
    app.text_input(key="register_confirmation").set_value("fiction-password-123").run()
    assert any("correspondent" in v.value for v in app.success), app.success
    app.button(key="signup_submit").click().run()
    assert not app.exception and not app.error, (app.exception, app.error)
    assert app.session_state["current_user"]["email"] == "correct@example.invalid"
    assert app.session_state["main_navigation"] == "Dossiers IA"
    assert "signup_challenge" not in app.session_state
    assert repo.get_user_by_email("wrong@example.invalid") is None
    assert repo.get_user_by_email("correct@example.invalid") is not None
    with closing(repo._connect()) as conn:
        assert conn.execute("SELECT COUNT(*) FROM users").fetchone()[0] == 1
"""


class VerifiedSignupUI(unittest.TestCase):
    def test_entry_point_after_identity_change_resend_and_password_mismatch(self):
        with tempfile.TemporaryDirectory() as folder:
            env = dict(os.environ, IMMORADAR_DATABASE_PATH=str(Path(folder) / "signup.sqlite"),
                       CENLIO_SIGNUP_VERIFICATION="1", IMMORADAR_AUTH_EMAIL_ENABLED="1",
                       IMMORADAR_PUBLIC_URL="https://example.invalid", BREVO_API_KEY="fictional",
                       BREVO_SENDER_EMAIL="test@example.invalid", IMMORADAR_BILLING_ENABLED="0")
            run = subprocess.run([sys.executable, "-c", SCRIPT], cwd=ROOT, env=env,
                                 capture_output=True, text=True, timeout=120)
            self.assertEqual(run.returncode, 0, run.stdout + run.stderr)
