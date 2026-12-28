"""Exercise the actual Streamlit journey with fictional attachment fixtures.

Streamlit's test harness does not populate file upload controls. Stub only the
upload byte-ingestion boundary; the UI's real validation and archive gate run.
"""
from pathlib import Path
from io import BytesIO
from zipfile import ZipFile
from unittest.mock import patch
import unittest

from streamlit.testing.v1 import AppTest

from components.official_dossiers import PREFIX, WORKFLOWS, _read_uploads, _append_upload, _SessionUpload
from tests.test_official_dossiers import TENDER_CONTEXT, FISCAL_CONTEXT, MUNICIPAL_CONTEXT, large_pdf, pdf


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
                else:
                    select = next((x for x in app.selectbox if x.key == pref+"context_"+key), None)
                    if select:
                        select.select(val)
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
        field = "subject" if slug == "official_tender" else "request_subject"
        prepared = app.session_state[pref+"prepared_package"][1]
        with ZipFile(BytesIO(prepared)) as archive:
            report = archive.read("controle-interne/liste-de-controle.txt").decode()
            self.assertIn(context[field], report)
        app.text_input(key=pref+"context_"+field).set_value("Nouvel objet fictif").run()
        self.assertFalse(app.get("download_button"))
        self.assertFalse(one(app.checkbox, "J’ai comparé la réponse avec la source officielle (lisible, exacte, complète)").value)
        app.text_input(key=widget+"location").set_value("page 2, changement").run()
        self.assertFalse(app.get("download_button"))
        self.assertTrue(any("non prêt" in x.value for x in app.error))
        return app

    def test_municipal_directory_prefill_saves_typing_not_confirmation(self):
        app = self.app
        app.selectbox(key=PREFIX+"workflow").select(next(k for k,v in WORKFLOWS.items() if v=="official_municipal")).run()
        pref=PREFIX+"official_municipal_"
        app.checkbox(key=pref+"consent").check().run()
        app.selectbox(key=pref+"municipal_lookup").select("67050").run()
        app.selectbox(key=pref+"context_scope_confirmed").select("oui").run()
        app.button(key=pref+"prefill_authority").click().run()
        self.assertFalse(app.exception)
        self.assertIn("Châteauguay",app.text_input(key=pref+"context_authority_name").value)
        self.assertEqual(app.text_input(key=pref+"context_authority_url").value,"https://www.ville.chateauguay.qc.ca")
        for key in ("scope_confirmed","form_reviewed","extra_confirmed"):
            self.assertEqual(app.selectbox(key=pref+"context_"+key).value,"")
        self.assertFalse(app.get("download_button"))

    def test_session_uploads_persist_rerun_remove_and_clear_on_switch(self):
        script = "import components.official_dossiers as page\nfrom unittest.mock import patch\nwith patch.object(page, 'is_authenticated', return_value=True):\n    page.show_official_dossiers()"
        app = AppTest.from_string(script, default_timeout=25).run()
        pref = PREFIX+"official_tender_"
        app.checkbox(key=pref+"consent").check().run()
        self.assertEqual(len(app.get("file_uploader")),1)
        store = pref+"stored_uploads"
        original = pdf()
        app.session_state[store] = [("source", _SessionUpload("instructions.pdf", original)), ("response", _SessionUpload("piece.pdf", pdf()))]
        app.run()
        app.text_input(key=pref+"context_subject").set_value("Entretien fictif").run()
        self.assertEqual(app.session_state[store][0][1].getvalue(), original)
        app.button(key=store+"_remove_1").click().run()
        self.assertEqual(len(app.session_state[store]),1)
        app.selectbox(key=PREFIX+"workflow").select(next(k for k,v in WORKFLOWS.items() if v=="official_fiscal")).run()
        self.assertNotIn(store, app.session_state)
        self.assertFalse(app.get("file_uploader"))

    def test_incremental_upload_budget_and_original_preservation(self):
        first = _SessionUpload("instructions.pdf", large_pdf(15))
        entries, error = _append_upload([], "source", first)
        self.assertFalse(error)
        self.assertEqual(entries[0][1].getvalue(), first.getvalue())
        before = entries
        entries, error = _append_upload(entries, "response", _SessionUpload("second.pdf", large_pdf(15)))
        self.assertTrue(error)
        self.assertIs(entries, before)
        entries, error = _append_upload(entries, "response", _SessionUpload("wrong.txt", b"x"*(8*1024*1024+1)))
        self.assertTrue(error)
        entries, error = _append_upload(entries, "response", _SessionUpload("INSTRUCTIONS.PDF", pdf()))
        self.assertTrue(error)
        entries, error = _append_upload(entries, "response", _SessionUpload("piece.pdf", pdf()))
        self.assertFalse(error)
        self.assertEqual([role for role,_ in entries], ["source", "response"])
        self.assertEqual(len(entries), 2)
        self.assertFalse(_read_uploads([entries[0][1]], [entries[1][1]])[3])

    def test_large_pdf_through_real_upload_boundary_and_ui(self):
        class Upload(BytesIO):
            def __init__(self, name, data):
                super().__init__(data)
                self.name, self.size = name, len(data)
        original = large_pdf(15)
        inputs = [Upload("instructions.pdf", original)]
        responses = [Upload("piece.pdf", pdf())]
        result = _read_uploads(inputs, responses)
        self.assertEqual(result[0]["instructions.pdf"], original)
        self.assertFalse(result[3])
        self.assertTrue(_read_uploads([Upload("wrong.txt", original)], responses)[3])
        self.assertTrue(_read_uploads(inputs, [Upload("piece.pdf", original)])[3])
        self.assertTrue(_read_uploads([Upload("too-big.pdf", b"x"*(16*1024*1024+1))], responses)[3])
        script = SCRIPT.replace("from tests.test_official_dossiers import pdf", "from tests.test_official_dossiers import pdf, large_pdf").replace("pdf('L’entreprise doit joindre le formulaire fictif.')", "large_pdf(15)")
        self.app = AppTest.from_string(script, default_timeout=25).run()
        app = self._complete_manual("official_tender", TENDER_CONTEXT)
        self.assertTrue(any("16 Mio par PDF" in x.value for x in app.caption))
        self.assertTrue(any("25 pages" in x.value for x in app.caption))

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
        app.selectbox(key=pref+"context_traffic_plan_needed").select("oui").run()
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
        prepared = app.session_state[pref+"prepared_package"][1]
        with ZipFile(BytesIO(prepared)) as archive:
            report = archive.read("controle-interne/liste-de-controle.txt").decode()
            self.assertIn(context["project_purpose"], report)
            self.assertIn("Montréal", report)
            self.assertIn("66023", report)
        app.text_input(key=pref+"context_project_purpose").set_value("Autre raison fictive").run()
        self.assertFalse(app.get("download_button"))
        self.assertFalse(any(c.value for c in app.checkbox if c.label.startswith("J’ai comparé")))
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
