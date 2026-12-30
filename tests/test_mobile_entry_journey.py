"""Entry-point journey in isolated process/SQLite; not a browser viewport test."""
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = r"""
from contextlib import closing
from datetime import date, timedelta
from unittest.mock import patch
from streamlit.testing.v1 import AppTest
from data.database import initialize_database, DATABASE_PATH
from repositories.sqlite_repository import SQLiteRepository
from components import official_dossiers as page
from tests.test_official_dossiers import pdf, TENDER_CONTEXT

initialize_database()
with closing(SQLiteRepository(DATABASE_PATH)._connect()) as conn, conn:
    conn.execute("UPDATE beta_settings SET registrations_open=1, invitation_required=0")

app = AppTest.from_file("indice_immo.py", default_timeout=25).run()
assert not app.exception
assert not any(x.key == "usage_choice_v2" for x in app.checkbox)
app.button(key="home_official_dossier").click().run()
assert not app.exception and app.session_state["main_navigation"] == "Démarches officielles"
assert not app.get("file_uploader")
app.button(key="official_dossier_account").click().run()
assert any("démarche officielle" in item.value for item in app.markdown)
next(x for x in app.text_input if x.label == "Nom").set_value("Compte fictif")
app.text_input(key="register_email").set_value("mobile-qa@example.invalid")
app.text_input(key="register_password").set_value("fiction-password-123")
next(x for x in app.text_input if x.label == "Confirmer le mot de passe").set_value("fiction-password-123")
next(b for b in app.button if b.label == "Créer mon compte").click().run()
assert not app.exception and not app.error
assert app.session_state["main_navigation"] == "Démarches officielles"
assert app.session_state["current_user"]["email"] == "mobile-qa@example.invalid"
prefix = page.PREFIX + "official_tender_"
app.checkbox(key=prefix+"consent").check().run()
assert not app.exception and len(app.get("file_uploader")) == 1
# AppTest cannot attach files. Stub this sole boundary with original synthetic
# PDF bytes; the real entry point, review, validation and export gate execute.
sources = {"instructions.pdf": pdf("Formulaire fictif exigé.")}
pieces = {"piece.pdf": pdf()}
with patch.object(page, "_read_uploads", return_value=(dict(sources, **pieces), list(sources), list(pieces), [])):
    for key, val in dict(TENDER_CONTEXT, deadline_date=(date.today()+timedelta(days=10)).isoformat()).items():
        app.text_input(key=prefix+"context_"+key).set_value(val)
    app.run()
    assert not app.exception and not app.get("download_button")
    app.button(key=prefix+"add").click().run()
    widget = prefix+"actual_1_"
    app.text_input(key=widget+"label").set_value("Formulaire fictif demandé")
    app.selectbox(key=widget+"source").select("instructions.pdf")
    app.text_input(key=widget+"location").set_value("page 1")
    app.selectbox(key=widget+"file").select("piece.pdf")
    app.run()
    assert not app.exception and not app.get("download_button")
    next(x for x in app.checkbox if x.label.startswith("J’ai comparé")).check().run()
    next(x for x in app.checkbox if x.label.startswith("Je confirme avoir revérifié")).check().run()
    assert not app.exception and len(app.get("download_button")) == 1
    assert any("Prêt à déposer selon vos vérifications" in x.value for x in app.success)
    app.text_input(key=widget+"location").set_value("page 2").run()
    assert not app.get("download_button")
app.radio(key="primary_navigation").set_value("Dossiers IA").run()
assert not app.exception and app.session_state["main_navigation"] == "Dossiers IA"
assert any("Dossiers IA" in x.value for x in app.title)
assert not any(x.key == "usage_choice_v2" for x in app.checkbox)
"""


class MobileEntryJourney(unittest.TestCase):
    def test_registration_official_dossier_download_gate_and_ai_navigation(self):
        with tempfile.TemporaryDirectory() as directory:
            env = dict(os.environ, IMMORADAR_DATABASE_PATH=str(Path(directory)/"qa.sqlite"),
                       IMMORADAR_BILLING_ENABLED="0", IMMORADAR_AUTH_EMAIL_ENABLED="0")
            completed = subprocess.run([sys.executable, "-c", SCRIPT], cwd=ROOT,
                                       env=env, capture_output=True, text=True, timeout=120)
            self.assertEqual(completed.returncode, 0, completed.stdout+completed.stderr)


if __name__ == "__main__":
    unittest.main()
