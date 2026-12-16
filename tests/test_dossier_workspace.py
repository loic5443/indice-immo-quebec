from contextlib import closing
from copy import deepcopy
import csv
from io import BytesIO,StringIO
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
from pypdf import PdfReader
from data.database import initialize_database,create_user
from repositories.sqlite_repository import SQLiteRepository
from services.dossier_ai import ground,review,report_pdf,DossierAIError
from services.dossier_presentation import groups,suggested_choice,review_documents,expense_rows,csv_export
from services import dossier_workspace as store


def fixture():
    blocks=[{'id':i,'document':name,'location':'p. 1','text':text,'ocr':False} for i,(name,text) in enumerate([
        ('facture-A.pdf','Fournisseur : Alpha\nTotal : 125,00 $ CAD\nProjet : NON INDIQUÉ'),
        ('facture-B.pdf','Fournisseur : Beta\nTotal : 250,00 $ CAD')])]
    candidates=[]
    for i,name,value in [(0,'Alpha','125,00 $ CAD'),(1,'Beta','250,00 $ CAD')]:
        candidates += [{'field':'supplier','value':name,'quote':'Fournisseur : '+name,'block_id':i},
                       {'field':'total','value':value,'quote':'Total : '+value,'block_id':i}]
    candidates.append({'field':'project_reference','value':'NON INDIQUÉ','quote':'Projet : NON INDIQUÉ','block_id':0})
    return ground('expenses',{'candidates':candidates},blocks)


class DocumentWorkflowTests(unittest.TestCase):
    def test_project_reference_and_target_budget_are_not_address_or_price(self):
        source='Projet : ABC-321. Budget cible : 19 000 $ CAD.\nArmoires et pose    1 lot    500 $ CAD\nExclusions\nÉlectricité exclue.\n\nAcompte proposé : 20 % demandé.'
        result=ground('renovation',{'candidates':[dict(field=k,value=v,block_id=0,quote=source) for k,v in [('project_address','ABC-321'),('quoted_cost','19 000 $ CAD')]]},[dict(id=0,text=source,document='x',location='p. 1',ocr=False)])
        self.assertEqual({c['field'] for c in result['candidates']},{'materials','payment_terms','exclusions'})

    def test_trailing_periods_are_not_separate_choices(self):
        source='Client : Projet A. Début souhaité : 2027-02-08. Total de la soumission initiale : 300 $ CAD, taxes incluses.'
        r=ground('renovation',{'candidates':[dict(field=k,value=v,block_id=0,quote=source) for k,v in [('client_reference','Projet A.'),('planned_date','2027-02-08.'),('quoted_cost','300 $ CAD, taxes incluses.')]]},[dict(id=0,text=source,document='x',location='p. 1',ocr=False)])
        self.assertEqual(r['conflicts'],[])
        self.assertEqual(len(r['candidates']),3)

    def test_page_label_requires_actual_text_on_same_page(self):
        blocks=[dict(id=0,document='offre.pdf',location='p. 1',ocr=False,text='Entreprise : Artisan Québec. Référence : ABCD.')]
        candidates=[dict(field=k,value=v,quote=q,block_id=0) for k,v,q in [
            ('contractor','Artisan Québec','p. 1'),('contractor','Invention','p. 1'),
            ('client_reference','ABCD','p. 1'),('contractor','Artisan Québec','p. 2')]]
        result=ground('renovation',{'candidates':candidates},blocks)
        self.assertEqual(result['rejected'],3)
        self.assertEqual(result['candidates'][0]['quote'],blocks[0]['text'])

    def test_unsigned_revision_prefills_original_and_keeps_alternatives(self):
        blocks=[dict(id=i,document=str(i),location='p. 1',ocr=False,text=t) for i,t in enumerate([
            'Soumission R-11. Client : Projet Démo. Total de la soumission\n initiale : 18 396,00 $ CAD. Début souhaité : 2027-02-08.',
            'Avenant sans signature. Référence de soumission : R-11. Nouveau total taxes incluses 20 120,63 $ CAD. Début souhaité révisé : 2027-02-15.'])]
        result=ground('renovation',{'candidates':[]},blocks)
        choices={k:suggested_choice(result,k) for k in ('client_reference','quoted_cost','planned_date')}
        self.assertEqual([result['candidates'][i]['value'] for i in choices.values()],['Projet Démo','18 396,00 $ CAD','2027-02-08'])
        self.assertIn('contractor_license',result['missing'])
        pdf=PdfReader(BytesIO(report_pdf(review(result,choices))))
        text=' '.join(' '.join(p.extract_text() for p in pdf.pages).split())
        self.assertIn('20 120,63',text)
        self.assertIn('2027-02-15',text)
        self.assertIn('DÉPARTAGER 2 11 0',text)
        for change in ['Avenant signé','Avenant sans signature. Avenant accepté']:
            revised=[blocks[0],dict(blocks[1],text=blocks[1]['text'].replace('Avenant sans signature',change))]
            self.assertIsNone(suggested_choice(ground('renovation',{'candidates':[]},revised),'quoted_cost'))

    def test_amended_total_omitted_by_model_is_retained_but_budget_is_not(self):
        blocks=[{'id':0,'document':'avenant.pdf','location':'p. 1','ocr':False,'text':'Budget cible : 19 000,00 $ CAD. Nouveau total taxes incluses\n20 120,63 $ CAD. Avenant non signé.'}]
        result=ground('renovation',{'candidates':[]},blocks)
        self.assertEqual([c['value'] for c in result['candidates']],['20 120,63 $ CAD'])
        self.assertFalse(result['reviewed'])
        self.assertEqual(result['candidates'][0]['document'],'avenant.pdf')

    def test_renovation_preserves_multiple_work_lines_and_absent_licence(self):
        blocks=[{'id':0,'document':'soumission.pdf','location':'p. 1','ocr':False,'text':'Armoires et pose. Peinture. Aucun numéro de licence réel.'}]
        result=ground('renovation',{'candidates':[{'field':field,'value':value,'quote':value,'block_id':0} for field,value in [('materials','Armoires et pose'),('materials','Peinture'),('contractor_license','Aucun numéro de licence réel')]]},blocks)
        self.assertIn('contractor_license',result['missing'])
        selected=review(result,{'materials':[0,1]})
        self.assertEqual([c['value'] for c in selected['selected']],['Armoires et pose','Peinture'])
        with self.assertRaises(DossierAIError):review(result,{'materials':[True]})

    def test_source_without_extracted_values_stays_visible(self):
        result=fixture()
        result['source_documents']=['facture-A.pdf','facture-B.pdf','sans-valeur.pdf']
        rows=expense_rows(result)
        self.assertEqual(len(rows),3)
        self.assertEqual(rows[-1]['Document'],'sans-valeur.pdf')
        self.assertEqual(rows[-1]['Total et devise indiqués'],'')
        selected=review_documents(result,{}, {'sans-valeur.pdf':{'total':'100 $ CAD'}})
        self.assertEqual(expense_rows(selected)[-1]['Total et devise indiqués'],'100 $ CAD')

    def test_absence_is_not_a_completed_field_and_documents_stay_separate(self):
        result=fixture()
        self.assertIn('project_reference',result['missing'])
        rows=expense_rows(result)
        self.assertEqual([r['Total et devise indiqués'] for r in rows],['125,00 $ CAD','250,00 $ CAD'])
        self.assertEqual(rows[0]['Projet ou référence'],'')
        self.assertIsNone(suggested_choice(result,'total'))
        self.assertEqual(suggested_choice(result,'total',groups(result)['facture-A.pdf']),1)

    def test_review_cannot_select_a_value_from_another_invoice(self):
        result=fixture()
        with self.assertRaises(DossierAIError):review_documents(result,{'facture-A.pdf':{'total':3}})
        selected=review_documents(result,{'facture-A.pdf':{'total':1},'facture-B.pdf':{'total':3}})
        self.assertEqual(len(selected['selected']),2)
        self.assertFalse(result['reviewed'])

    def test_csv_preserves_rows_and_neutralizes_spreadsheet_formulas(self):
        result=fixture()
        result['candidates'][0]['value']='=HYPERLINK("https://example.invalid")'
        rows=list(csv.DictReader(StringIO(csv_export(result).decode('utf-8-sig')),delimiter=';'))
        self.assertEqual(len(rows),2)
        self.assertTrue(rows[0]['Fournisseur'].startswith("'="))
        self.assertEqual(rows[1]['Total et devise indiqués'],'250,00 $ CAD')

    def test_source_check_keeps_both_email_choices_without_inventing_sources(self):
        blocks=[{'id':0,'document':'presentation.pdf','location':'p. 1','ocr':False,'text':'Courriel : accueil@exemple.invalid'},
                {'id':1,'document':'offre.pdf','location':'p. 2','ocr':False,'text':'Courriel : projets@exemple.invalid'}]
        result=ground('supplier',{'candidates':[{'field':'email','value':'accueil@exemple.invalid','quote':'Courriel : accueil@exemple.invalid','block_id':0}]},blocks)
        self.assertEqual(len(result['candidates']),2)
        self.assertIn('email',result['conflicts'])
        self.assertEqual(result['candidates'][1]['document'],'offre.pdf')
        self.assertIsNone(suggested_choice(result,'email'))

    def test_professional_pdf_has_per_invoice_rows_and_source_appendix(self):
        data=report_pdf(fixture())
        text='\n'.join(p.extract_text() for p in PdfReader(BytesIO(data)).pages)
        for marker in ('Un justificatif par ligne','facture-A.pdf','facture-B.pdf','125,00 $ CAD','250,00 $ CAD','Sources et extraits','BROUILLON IA NON'):
            self.assertIn(marker,text)


class WorkspacePrivacyTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory()
        self.path=Path(self.temp.name)/'test.db';initialize_database(self.path)
        for name in ('alpha','beta'):create_user(name,name+'@example.org','Password-123456!',self.path)
        self.a=SQLiteRepository(self.path).get_user_by_email('alpha@example.org')['id']
        self.b=SQLiteRepository(self.path).get_user_by_email('beta@example.org')['id']
        self.env=patch.dict(os.environ,{'CENLIO_DOCUMENT_AI_PILOT_EMAILS':'alpha@example.org,beta@example.org'})
        self.env.start()

    def tearDown(self):self.env.stop();self.temp.cleanup()

    def test_saved_dossiers_are_isolated_and_double_click_does_not_duplicate(self):
        result=fixture()
        with self.assertRaises(DossierAIError):store.save(self.a,self.path,'Test',result)
        identifier=store.save(self.a,self.path,'Test',result,consent=True)
        self.assertEqual(store.save(self.a,self.path,'Test',result,consent=True),identifier)
        self.assertEqual(len(store.list_dossiers(self.a,self.path)),1)
        self.assertEqual(store.list_dossiers(self.b,self.path),[])
        with self.assertRaises(DossierAIError):store.load(self.b,self.path,identifier)
        self.assertFalse(store.delete(self.b,self.path,identifier))
        with self.assertRaises(DossierAIError):store.save(self.b,self.path,'Changed',result,consent=True,dossier_id=identifier,expected_version=1)

    def test_updates_require_current_version_and_do_not_store_unknown_material(self):
        result=fixture();result['unrelated_credential']='never-store'
        result['usage']={'total_tokens':123,'unrelated_credential':'never-store'}
        identifier=store.save(self.a,self.path,'Test',result,consent=True)
        row=store.load(self.a,self.path,identifier)
        self.assertNotIn('never-store',json.dumps(row))
        store.save(self.a,self.path,'Revised',row['result'],consent=True,dossier_id=identifier,expected_version=1)
        with self.assertRaises(DossierAIError):store.save(self.a,self.path,'Old',row['result'],consent=True,dossier_id=identifier,expected_version=1)
        self.assertEqual(store.load(self.a,self.path,identifier)['version'],2)

    def test_export_and_account_deletion_include_only_owned_records(self):
        from services.privacy_service import export_user_data,delete_account
        store.save(self.a,self.path,'Test',fixture(),consent=True)
        self.assertEqual(len(json.loads(export_user_data(self.a,self.path))['document_ai_dossiers']),1)
        self.assertEqual(json.loads(export_user_data(self.b,self.path))['document_ai_dossiers'],[])
        self.assertTrue(delete_account(self.a,self.path))
        with closing(SQLiteRepository(self.path)._connect()) as db:
            self.assertEqual(db.execute('SELECT COUNT(*) FROM document_ai_dossiers').fetchone()[0],0)

    def test_review_save_and_reopen_ui_do_not_call_the_provider_again(self):
        from streamlit.testing.v1 import AppTest
        script=f"from pathlib import Path\nfrom components.dossier_workflow import _results\n_results({{'id':{self.a}}},Path({str(self.path)!r}))"
        app=AppTest.from_string(script).run(timeout=20)
        app.session_state['dossier_ai_output']={'result':fixture(),'pdf':report_pdf(fixture())}
        app.session_state['dossier_ai_label']='Factures test'
        app.run(timeout=20)
        self.assertEqual(list(app.exception),[])
        next(c for c in app.checkbox if c.label.startswith('J’ai vérifié')).set_value(True)
        next(b for b in app.button if b.label=='Préparer mon PDF vérifié').click().run(timeout=20)
        self.assertEqual(list(app.exception),[])
        selected=app.session_state['dossier_ai_selected']
        self.assertEqual([r['Total et devise indiqués'] for r in expense_rows(selected)],['125,00 $ CAD','250,00 $ CAD'])
        next(c for c in app.checkbox if c.label.startswith('Conserver ce dossier')).set_value(True).run(timeout=20)
        next(b for b in app.button if b.label=='Enregistrer dans mes dossiers').click().run(timeout=20)
        self.assertEqual(list(app.exception),[])
        self.assertEqual(len(store.list_dossiers(self.a,self.path)),1)
        identifier=store.list_dossiers(self.a,self.path)[0]['id']
        restored=AppTest.from_string(f"from pathlib import Path\nfrom components.dossier_workflow import show_workspace\nshow_workspace(Path({str(self.path)!r}),{{'id':{self.a}}},True,True,lambda:None)")
        restored.session_state['dossier_ai_owner']=self.a
        restored.session_state['dossier_ai_restore']=identifier
        restored.run(timeout=20)
        self.assertEqual(list(restored.exception),[])
        self.assertEqual(restored.session_state['dossier_ai_saved']['id'],identifier)
        self.assertEqual(restored.session_state['dossier_ai_output']['result']['label'],'Factures test')
        self.assertEqual([r['Total et devise indiqués'] for r in expense_rows(restored.session_state['dossier_ai_output']['result'])],['125,00 $ CAD','250,00 $ CAD'])
        with closing(SQLiteRepository(self.path)._connect()) as db:
            self.assertEqual(db.execute('SELECT COUNT(*) FROM document_ai_attempts').fetchone()[0],0)
