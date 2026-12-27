"""Exercise the actual Streamlit journey with fictional attachment fixtures.

Streamlit's test harness does not populate file upload controls. Stub only the
upload byte-ingestion boundary; the UI's real validation and archive gate run.
"""
from pathlib import Path
from unittest.mock import patch
import unittest

from streamlit.testing.v1 import AppTest

from components.official_dossiers import PREFIX, WORKFLOWS
from tests.test_official_dossiers import TENDER_CONTEXT, FISCAL_CONTEXT, MUNICIPAL_CONTEXT


SCRIPT = """import streamlit as st
from unittest.mock import patch
import components.official_dossiers as page
from tests.test_official_dossiers import pdf
sources = {'instructions.pdf': pdf('L’entreprise doit joindre le formulaire fictif.')}
if st.session_state.get(page.PREFIX + 'workflow', '').startswith('Municipal'):
    pieces = {'formulaire-complete.pdf': pdf(), 'plan.pdf': pdf()}
else:
    pieces = {'piece.pdf': pdf()}
with patch.object(page, 'is_authenticated', return_value=True), patch.object(page, '_read_uploads', return_value=(dict(sources, **pieces), list(sources), list(pieces), [])):
    page.show_official_dossiers()
"""


def one(items, label):
    return next(item for item in items if item.label == label)


class OfficialUiTests(unittest.TestCase):
    def setUp(self):
        self.app = AppTest.from_string(SCRIPT, default_timeout=25).run()

    def _setup(self, slug, context):
        app = self.app
        label = next(k for k,v in WORKFLOWS.items() if v == slug)
        app.selectbox(key=PREFIX+"workflow").select(label).run()
        pref = PREFIX + slug + "_"
        app.checkbox(key=pref+"consent").check().run()
        if slug == "official_municipal":
            app.selectbox(key=pref+"municipal_lookup").select(context["municipal_code"]).run()
        for _ in range(2):
            for key, val in context.items():
                control = next((x for x in app.text_input if x.key == pref+"context_"+key),None)
                if control:
                    control.set_value(val)
            app.run()
        self.assertFalse(app.exception)
        self.assertTrue(any("non prêt" in x.value for x in app.error))
        self.assertFalse(app.get("download_button"))
        return pref

    def _complete_manual(self, slug, context):
        app = self.app
        pref = self._setup(slug, context)
        app.button(key=pref+"add").click().run()
        widget = pref+"actual_1_"
        app.text_input(key=widget+"label").set_value("Formulaire fictif demandé")
        app.selectbox(key=widget+"source").select("instructions.pdf")
        app.text_input(key=widget+"location").set_value("page 1")
        app.selectbox(key=widget+"file").select("piece.pdf")
        app.run()
        self.assertFalse(app.get("download_button"))
        one(app.checkbox, "J’ai comparé la réponse avec la source officielle (lisible, exacte, complète)").check().run()
        final = next(x for x in app.checkbox if x.label.startswith("Je confirme avoir revérifié"))
        final.check().run()
        self.assertFalse(app.exception)
        self.assertTrue(any("Prêt à déposer selon vos vérifications" in x.value for x in app.success))
        self.assertEqual(len(app.get("download_button")),1)
        app.text_input(key=widget+"location").set_value("page 2, changement").run()
        self.assertFalse(app.get("download_button"))
        self.assertTrue(any("non prêt" in x.value for x in app.error))
        return app

    def test_tender_complete_and_source_change_removes_export(self):
        self._complete_manual("official_tender", TENDER_CONTEXT)

    def test_fiscal_request_complete_and_source_change_removes_export(self):
        self._complete_manual("official_fiscal", FISCAL_CONTEXT)

    def test_municipal_locked_requirements_and_completed_form(self):
        app = self.app
        pref = self._setup("official_municipal", MUNICIPAL_CONTEXT)
        rows = [
            ("municipal_current_form","file","instructions.pdf"),
            ("municipal_completed_form","file","formulaire-complete.pdf"),
            ("municipal_property","value","Référence fictive"),
            ("municipal_owner_contact","value","Propriétaire fictif"),
            ("municipal_applicant_contact","value","Demandeur fictif"),
            ("municipal_work_description","value","Réparations fictives"),
            ("municipal_construction_plans","file","plan.pdf"),
            ("municipal_materials","value","Matériaux fictifs"),
        ]
        self.assertFalse(any(b.label == "Retirer cette exigence ajoutée" for b in app.button))
        for key, kind, value in rows:
            w = pref+key+"_"
            app.selectbox(key=w+"source").select("instructions.pdf")
            app.text_input(key=w+"location").set_value("p. 1")
            if kind == "file":
                app.selectbox(key=w+"file").select(value)
            else:
                app.text_area(key=w+"value").set_value(value)
        app.run()
        for index in (1,2):
            app.button(key=pref+"add").click().run()
            w = pref+f"actual_{index}_"
            app.text_input(key=w+"label").set_value(f"Autre exigence fictive {index}")
            app.selectbox(key=w+"kind").select("value").run()
            app.selectbox(key=w+"source").select("instructions.pdf")
            app.text_input(key=w+"location").set_value(f"p. {index+1}")
            app.text_area(key=w+"value").set_value("Valeur fictive")
            app.run()
        self.assertFalse(app.exception)
        self.assertFalse(app.get("download_button"))
        signed = next(x for x in app.checkbox if x.label.startswith("J’ai personnellement vérifié"))
        signed.check().run()
        for control in app.checkbox:
            if control.label.startswith("J’ai comparé"):
                control.check()
        app.run()
        next(x for x in app.checkbox if x.label.startswith("Je confirme avoir revérifié")).check().run()
        self.assertFalse(app.exception)
        self.assertTrue(any("Prêt à déposer selon vos vérifications" in x.value for x in app.success))
        self.assertEqual(len(app.get("download_button")),1)
        app.text_input(key=pref+"context_traffic_plan_needed").set_value("oui").run()
        self.assertFalse(app.get("download_button"))
        self.assertTrue(any(exp.label=="Plan de maintien de la circulation signé" for exp in app.expander))

    def test_other_quebec_municipality_dynamic_case(self):
        app = self.app
        context = dict(MUNICIPAL_CONTEXT, municipality="Montréal", municipal_code="66023",
                       authority_name="Ville de Montréal", authority_url="https://montreal.ca/",
                       work_type="Permis de rénovation résidentielle fictif",
                       form_url="https://montreal.ca/formulaire-fictif",
                       form_reference="Formulaire fictif version 2026-12-27", signature_needed="non")
        pref = self._setup("official_municipal", context)
        self.assertFalse(any(exp.label == "Matériaux de construction prévus" for exp in app.expander))
        for key, name in (("municipal_current_form","instructions.pdf"),("municipal_completed_form","formulaire-complete.pdf")):
            w = pref+key+"_"
            app.selectbox(key=w+"source").select("instructions.pdf")
            app.text_input(key=w+"location").set_value("page 1")
            app.selectbox(key=w+"file").select(name)
        app.run()
        for index, kind in ((1,"file"),(2,"value")):
            app.button(key=pref+"add").click().run()
            w = pref+f"actual_{index}_"
            app.text_input(key=w+"label").set_value(f"Exigence fictive de Montréal {index}")
            if kind=="value":
                app.selectbox(key=w+"kind").select(kind).run()
                app.text_area(key=w+"value").set_value("Valeur fictive")
            else:
                app.selectbox(key=w+"file").select("plan.pdf")
            app.selectbox(key=w+"source").select("instructions.pdf")
            app.text_input(key=w+"location").set_value(f"page {index+1}")
            app.run()
        for control in app.checkbox:
            if control.label.startswith("J’ai comparé"):
                control.check()
        app.run()
        next(x for x in app.checkbox if x.label.startswith("Je confirme avoir revérifié")).check().run()
        self.assertFalse(app.exception)
        self.assertTrue(any("Prêt à déposer selon vos vérifications" in x.value for x in app.success))
        self.assertEqual(len(app.get("download_button")),1)
        app.text_input(key=pref+"context_case_requirement_count").set_value("3").run()
        self.assertFalse(app.get("download_button"))

    def test_hints_never_become_ready_automatically(self):
        app = self.app
        pref = self._setup("official_tender", TENDER_CONTEXT)
        app.button(key=pref+"read_sources").click().run(timeout=35)
        self.assertFalse(app.exception)
        hints = [b for b in app.button if b.label=="Ajouter comme exigence à relire"]
        self.assertTrue(hints)
        hints[0].click().run()
        self.assertFalse(app.exception)
        self.assertFalse(app.get("download_button"))
        self.assertTrue(any(x.label.startswith("Cette exigence est obligatoire") and x.value is False for x in app.checkbox))

    def test_actual_entry_point_public_route_no_upload_before_signin(self):
        from streamlit.testing.v1 import AppTest
        entry = str(Path(__file__).resolve().parents[1] / "indice_immo.py")
        with patch("data.database.initialize_database", return_value=[]):
            app = AppTest.from_file(entry, default_timeout=25)
            app.session_state["main_navigation"]="Démarches officielles"
            app.run()
        self.assertFalse(app.exception)
        self.assertTrue(any(x.value == "Démarches officielles : constituer votre dossier" for x in app.title))
        self.assertTrue(any(x.label == "Accéder à mon compte" for x in app.button))
        self.assertFalse(app.get("file_uploader"))
        self.assertFalse(app.get("download_button"))
