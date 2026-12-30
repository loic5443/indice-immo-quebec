"""User-declared context stays local; missing fields remain visible per piece."""
from contextlib import closing
from io import BytesIO
import json
from pathlib import Path
import tempfile
import unittest
from pypdf import PdfReader
from data.database import initialize_database, create_user
from repositories.sqlite_repository import SQLiteRepository
from services.dossier_ai import ground, report_pdf, working_context, DossierAIError
from services.dossier_presentation import review_checklist, review_documents
from services import dossier_workspace
from tests.test_dossier_workspace import fixture


class QualityReportTests(unittest.TestCase):
    def test_checklist_is_per_invoice_and_distinguishes_source_conflicts(self):
        result=fixture()
        result['source_documents']=['facture-A.pdf','facture-B.pdf','sans-valeur.pdf']
        # A has two totals. B has its own separate total and is not ambiguous.
        result['candidates'].append(dict(result['candidates'][1],value='130 $ CAD',quote='Total : 130 $ CAD'))
        draft={r['document']:r for r in review_checklist(result)}
        self.assertEqual(draft['facture-A.pdf']['conflicts'],['Total et devise indiqués'])
        self.assertEqual(draft['facture-B.pdf']['conflicts'],[])
        self.assertIn('Total et devise indiqués',draft['sans-valeur.pdf']['missing'])
        selected=review_documents(result,{'facture-B.pdf':{'total':3}},
                                  {'facture-A.pdf':{'supplier':'Fournisseur manuel'}})
        final={r['document']:r for r in review_checklist(selected)}
        self.assertEqual(final['facture-A.pdf']['conflicts'],['Total et devise indiqués'])
        self.assertIn('Total et devise indiqués',final['facture-A.pdf']['missing'])
        self.assertNotIn('Total et devise indiqués',final['facture-B.pdf']['missing'])
        text=' '.join(' '.join(p.extract_text() for p in PdfReader(BytesIO(report_pdf(selected))).pages).split())
        self.assertIn('Valeurs à départager : Total et devise indiqués',text)
        self.assertIn('sans-valeur.pdf',text)
        self.assertIn('Pièce associée : facture-A.pdf',text)
        self.assertIn('Saisie manuelle par l’utilisateur',text)
        self.assertIn('[S01]',text)
        with self.assertRaises(DossierAIError):
            review_documents(result,{'facture-A.pdf':{'total':[1,4]}})

    def test_context_is_optional_bounded_and_report_is_explicit(self):
        self.assertEqual(working_context(),{})
        self.assertEqual(working_context({'purpose':'  rapprochement  ','secret':'ignored'}),{'purpose':'rapprochement'})
        for raw in ({'purpose':'x'*181},{'area':123},{'domain':'x\nsecret'}):
            with self.assertRaises(DossierAIError):working_context(raw)
        result=review_documents(fixture(),{})
        result['label']='Dossier contexte'
        result['context']={'purpose':'Comparer les reçus','area':'Longueuil','domain':'Entretien'}
        text=' '.join(' '.join(p.extract_text() for p in PdfReader(BytesIO(report_pdf(result))).pages).split())
        for marker in ('Dossier contexte','Contexte déclaré par l’utilisateur','non extrait des documents','Comparer les reçus','Longueuil','Entretien','Aucun formulaire officiel'):
            self.assertIn(marker,text)


class QualityWorkspaceTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory()
        self.path=Path(self.temp.name)/'fictif.db'
        initialize_database(self.path)
        create_user('Fictif','qa@example.invalid','Password-Test123!',self.path)
        self.owner=SQLiteRepository(self.path).get_user_by_email('qa@example.invalid')['id']
    def tearDown(self):self.temp.cleanup()

    def test_real_uploader_displays_server_file_limit(self):
        from streamlit.testing.v1 import AppTest
        script=f'''
from pathlib import Path
from unittest.mock import patch
import components.dossier_ai as page
path=Path({str(self.path)!r})
with patch.object(page,'DATABASE_PATH',path),patch.object(page,'is_authenticated',return_value=True),patch.object(page,'current_user',return_value={{'id':{self.owner}}}),patch.object(page,'configured',return_value=True),patch.object(page,'_show_examples',lambda:None):
    page.show_dossier_ai()
'''
        app=AppTest.from_string(script).run(timeout=25)
        self.assertEqual(list(app.exception),[])
        uploader=next(u for u in app.get('file_uploader') if u.proto.label=='Glissez vos documents ici')
        self.assertEqual(uploader.proto.max_upload_size_mb,4)
        self.assertFalse(uploader.proto.multiple_files)
        self.assertTrue(any('4 Mo par fichier, 8 Mo au total' in c.value for c in app.caption))

    def test_entry_with_mocked_provider_context_confirmation_save_reload(self):
        from streamlit.testing.v1 import AppTest
        script=f'''
from pathlib import Path
from io import BytesIO
from types import SimpleNamespace
from unittest.mock import patch
import streamlit as st
import components.dossier_ai as page
import components.dossier_workflow as workflow
from services.dossier_ai import report_pdf
from services.dossier_ai_service import MAX_DOCUMENT_MIB, MAX_DOCUMENT_BYTES
from components import usage_measurement
from tests.test_dossier_workspace import fixture
path=Path({str(self.path)!r})
def prepare(owner,path,profile,documents,consent):
    # This is a transport boundary test. No actual provider or payment.
    assert profile=='expenses' and consent is True
    assert documents==[{{'name':'facture-A.pdf','content':b'fake-A'}},{{'name':'facture-B.pdf','content':b'fake-B'}}]
    st.session_state['test_provider_called']=st.session_state.get('test_provider_called',0)+1
    r=fixture()
    return {{'result':r,'pdf':report_pdf(r)}}
files=[SimpleNamespace(name='facture-A.pdf',size=6,getvalue=lambda:b'fake-A'),SimpleNamespace(name='facture-B.pdf',size=6,getvalue=lambda:b'fake-B')]
if st.session_state.get('test_restore_only'):files=[]
def upload(*args, **kwargs):
    assert kwargs['max_upload_size'] == MAX_DOCUMENT_MIB == 4
    assert MAX_DOCUMENT_BYTES == 4 * 1024 * 1024
    sequence=st.session_state.get('dossier_ai_upload_sequence',0)
    return files[sequence] if sequence<len(files) else None
with patch.object(page,'DATABASE_PATH',path),patch.object(page,'is_authenticated',return_value=True),patch.object(page,'current_user',return_value={{'id':{self.owner}}}),patch.object(page,'configured',return_value=True),patch.object(page,'_show_examples',lambda:None),patch.object(workflow.st,'file_uploader',side_effect=upload),patch.object(workflow,'prepare',side_effect=prepare),patch.object(usage_measurement,'DATABASE_PATH',path):
    usage_measurement.show_measurement_choice()
    page.show_dossier_ai()
'''
        app=AppTest.from_string(script).run(timeout=25)
        self.assertEqual(list(app.exception),[])
        from services.usage_measurement import summary
        self.assertEqual(summary(self.path)['visit'],0)
        app.checkbox(key='usage_choice_v2').check().run(timeout=25)
        app.selectbox(key='dossier_ai_profile').select('expenses').run(timeout=25)
        for _ in range(2):
            self.assertTrue(app.button(key='dossier_ai_prepare').disabled)
            app.button(key='dossier_ai_add_file').click().run(timeout=25)
            self.assertEqual(list(app.exception),[])
        app.text_input(key='dossier_ai_label').set_value('Factures QA')
        app.text_input(key='dossier_ai_context_purpose').set_value('Rapprochement décembre')
        app.text_input(key='dossier_ai_context_area').set_value('Valleyfield')
        app.text_input(key='dossier_ai_context_domain').set_value('Entretien')
        app.run(timeout=25)
        next(c for c in app.checkbox if c.label.startswith('Je suis autorisé')).check().run(timeout=25)
        app.button(key='dossier_ai_prepare').click().run(timeout=25)
        self.assertEqual(list(app.exception),[])
        self.assertEqual(app.session_state['test_provider_called'],1)
        self.assertEqual(summary(self.path)['ai_prepare_requested'],1)
        self.assertEqual(summary(self.path)['ai_draft_prepared'],1)
        self.assertEqual(summary(self.path)['ai_dossier_saved'],0)
        self.assertNotIn('context',app.session_state['dossier_ai_output']['result'])
        next(c for c in app.checkbox if c.label.startswith('J’ai vérifié')).check()
        next(b for b in app.button if b.label=='Préparer mon PDF vérifié').click().run(timeout=25)
        self.assertEqual(list(app.exception),[])
        self.assertEqual(app.session_state['dossier_ai_selected']['context'],{'purpose':'Rapprochement décembre','area':'Valleyfield','domain':'Entretien'})
        self.assertEqual(app.session_state['dossier_ai_selected']['label'],'Factures QA')
        text=' '.join(' '.join(p.extract_text() for p in PdfReader(BytesIO(app.session_state['dossier_ai_review_pdf'])).pages).split())
        self.assertIn('Valleyfield',text)
        self.assertEqual(dossier_workspace.list_dossiers(self.owner,self.path),[])
        # A changed metadata field must not save or download an old confirmed PDF.
        app.text_input(key='dossier_ai_context_area').set_value('Montréal').run(timeout=25)
        self.assertFalse(any(b.label=='Enregistrer dans mes dossiers' for b in app.button))
        self.assertFalse(any('Télécharger mon dossier PDF'==b.label for b in app.get('download_button')))
        self.assertTrue(any('nom ou le contexte a changé' in v.value for v in app.info))
        next(c for c in app.checkbox if c.label.startswith('J’ai vérifié')).check()
        next(b for b in app.button if b.label=='Préparer mon PDF vérifié').click().run(timeout=25)
        self.assertEqual(app.session_state['test_provider_called'],1)
        self.assertEqual(app.session_state['dossier_ai_selected']['context']['area'],'Montréal')
        next(c for c in app.checkbox if c.label.startswith('Conserver ce dossier')).check().run(timeout=25)
        next(b for b in app.button if b.label=='Enregistrer dans mes dossiers').click().run(timeout=25)
        self.assertEqual(list(app.exception),[])
        rows=dossier_workspace.list_dossiers(self.owner,self.path)
        self.assertEqual(len(rows),1)
        self.assertEqual(summary(self.path)['ai_dossier_saved'],1)
        record=dossier_workspace.load(self.owner,self.path,rows[0]['id'])
        self.assertEqual(record['result']['label'],record['label'])
        self.assertEqual(record['result']['context']['area'],'Montréal')
        app.session_state['test_restore_only']=True
        app.session_state['dossier_ai_restore']=record['id']
        app.run(timeout=25)
        self.assertEqual(list(app.exception),[])
        self.assertEqual(app.text_input(key='dossier_ai_context_area').value,'Montréal')
        self.assertEqual(app.session_state['dossier_ai_output']['result']['context']['area'],'Montréal')
        self.assertEqual(app.session_state['test_provider_called'],1)
        with closing(SQLiteRepository(self.path)._connect()) as db:
            self.assertEqual(db.execute('SELECT COUNT(*) FROM document_ai_attempts').fetchone()[0],0)

    def test_context_storage_is_opt_in_scoped_and_legacy_compatible(self):
        result=review_documents(fixture(),{})
        result['context']={'area':'Sherbrooke','ignored_secret':'not-stored'}
        with self.assertRaises(DossierAIError):
            dossier_workspace.save(self.owner,self.path,'Contexte',result)
        identifier=dossier_workspace.save(self.owner,self.path,'Contexte',result,consent=True)
        row=dossier_workspace.load(self.owner,self.path,identifier)
        self.assertEqual(row['result']['context'],{'area':'Sherbrooke'})
        self.assertNotIn('not-stored',json.dumps(row))
        legacy=dossier_workspace.save(self.owner,self.path,'Ancienne version',fixture(),consent=True)
        self.assertNotIn('context',dossier_workspace.load(self.owner,self.path,legacy)['result'])
