"""The entry point opens the correct workflow and never discards active work."""
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from streamlit.testing.v1 import AppTest
from components.official_navigation import PREFIX, SLUG_TO_LABEL

ROOT = Path(__file__).resolve().parents[1]


class OfficialNavigationTests(unittest.TestCase):
    def test_home_cards_open_each_actual_workflow(self):
        with tempfile.TemporaryDirectory() as tmp:
            with patch("data.database.DATABASE_PATH", Path(tmp) / "test.sqlite"):
                for slug, label in SLUG_TO_LABEL.items():
                    with self.subTest(slug=slug):
                        app = AppTest.from_file(str(ROOT / "indice_immo.py"), default_timeout=25).run()
                        self.assertFalse(app.exception)
                        self.assertLess([b.key for b in app.button].index("home_official_" + slug),
                                        [b.key for b in app.button].index("home_document_ai"))
                        app.button(key="home_official_" + slug).click().run()
                        self.assertFalse(app.exception)
                        self.assertEqual(app.session_state["main_navigation"], "Démarches officielles")
                        self.assertEqual(app.selectbox(key=PREFIX + "workflow").value, label)
                        self.assertFalse(app.get("file_uploader"))

    def test_query_links_open_correct_workflow(self):
        with tempfile.TemporaryDirectory() as tmp:
            with patch("data.database.DATABASE_PATH", Path(tmp) / "test.sqlite"):
                for slug, label in SLUG_TO_LABEL.items():
                    with self.subTest(slug=slug):
                        app = AppTest.from_file(str(ROOT / "indice_immo.py"), default_timeout=25)
                        app.query_params["demarches"] = slug
                        app.run()
                        self.assertFalse(app.exception)
                        self.assertEqual(app.selectbox(key=PREFIX + "workflow").value, label)
                        self.assertNotIn("demarches", app.query_params)

    def test_return_preserves_active_journey_without_widget_key(self):
        label = SLUG_TO_LABEL["permis"]
        app = AppTest.from_string(
            "from components.official_dossiers import show_official_dossiers\nshow_official_dossiers()"
        )
        app.session_state[PREFIX + "active_workflow"] = label
        app.run()
        self.assertFalse(app.exception)
        self.assertEqual(app.selectbox(key=PREFIX + "workflow").value, label)

    def test_authenticated_navigation_never_overwrites_another_active_dossier(self):
        app = AppTest.from_string(
            "from components.official_navigation import open_official_workflow, PREFIX\n"
            "import streamlit as st\n"
            "st.button('Aller', on_click=open_official_workflow, args=('appel-offres',))\n"
        )
        label = SLUG_TO_LABEL["permis"]
        app.session_state[PREFIX + "active_workflow"] = label
        app.session_state[PREFIX + "workflow"] = label
        app.session_state[PREFIX + "official_municipal_stored_uploads"] = ["synthetic-file"]
        app.session_state["current_user"] = {"email": "fiction@example.invalid"}
        app.run().button[0].click().run()
        self.assertFalse(app.exception)
        self.assertEqual(app.session_state[PREFIX + "workflow"], label)
        self.assertEqual(app.session_state[PREFIX + "official_municipal_stored_uploads"], ["synthetic-file"])
        self.assertIn("précédente reste ouverte", app.session_state[PREFIX + "entry_notice"])


if __name__ == "__main__":
    unittest.main()
