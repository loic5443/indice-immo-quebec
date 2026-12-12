import json
from contextlib import closing
from copy import deepcopy
from io import BytesIO
from pathlib import Path
import tempfile
import time
import subprocess
import unittest
from unittest.mock import patch
import zipfile
from pypdf import PdfWriter
from calculations.transition import FIELDS,example,calculate
from services.document_import import amount,suggest,inspect_documents,apply_suggestions,extract_documents
from services.document_examples import document_demo,demo_documents
from services.document_reader import read_file
from services.transition_service import save,dossiers
from data.database import initialize_database,create_user
from repositories.sqlite_repository import SQLiteRepository


def block(text,ocr=False):return [{'text':text,'location':'p. 2','ocr':ocr}]


class DocumentParsingTests(unittest.TestCase):
    def test_number_formats_do_not_truncate_amounts(self):
        for text,expected in [('250 000,25',250000.25),('250,000.25',250000.25),('250.000,25',250000.25),('250000',250000),('1,250,000',1250000)]:
            self.assertEqual(amount(text),expected)
        self.assertEqual(suggest(block('Solde hypothécaire : 25O 000 $'),'scan.pdf'),[])
        self.assertEqual(suggest(block('Solde hypothécaire : 3 4O000 $'),'scan.pdf'),[])
        self.assertEqual(suggest(block('Solde hypothécaire : 2026-12-08'),'scan.pdf'),[])
        with self.assertRaises(ValueError):amount('1000 200')

    def test_fields_have_exact_document_page_and_quote(self):
        rows=suggest(block('Solde hypothécaire : 250 000,00 $'),'releve.pdf')
        self.assertEqual(rows[0]['field'],'mortgage_balance')
        self.assertEqual(rows[0]['value'],250000)
        self.assertIn('releve.pdf, p. 2',rows[0]['source'])
        self.assertIn('250 000,00',rows[0]['source'])

    def test_property_role_is_required_for_generic_asking_price(self):
        self.assertEqual(suggest(block('Prix demandé : 450 000 $'),'annonce.pdf'),[])
        for kind,field in [('sale','sale_price'),('purchase','purchase_price')]:
            self.assertEqual(suggest(block('Prix demandé : 450 000 $'),'annonce.pdf',kind)[0]['field'],field)

    def test_normal_mortgage_rate_is_not_a_bridge_rate(self):
        self.assertEqual(suggest(block('Taux d’intérêt annuel : 4,5 %'),'releve.pdf','mortgage'),[])
        self.assertEqual(suggest(block('Taux d’intérêt annuel : 4,5 %'),'relais.pdf','bridge')[0]['value'],4.5)

    def test_negative_foreign_currency_and_partial_fees_are_not_assumed(self):
        for text in ['Solde hypothécaire -5000 $','Solde hypothécaire : -5000 $','Solde hypothécaire : 250000 USD','Mise de fonds : 20 %','Frais de vente : 5000 $','Frais d’achat : 2000 $']:
            self.assertEqual(suggest(block(text),'document.pdf'),[],text)
        self.assertEqual(suggest(block('Solde en capital : 250000 $'),'releve.pdf','mortgage')[0]['value'],250000)

    def test_conflicting_values_are_preserved_for_review(self):
        rows=suggest(block('Solde hypothécaire : 250 000 $\nSolde hypothécaire : 270 000 $'),'deux-releves.pdf')
        self.assertEqual({c['value'] for c in rows},{250000,270000})

    def test_ambiguous_numeric_dates_generate_two_choices(self):
        rows=suggest(block('Date de paiement de l’achat : 01/02/2027'),'achat.pdf')
        self.assertEqual({c['value'] for c in rows},{'2027-01-02','2027-02-01'})
        rows=suggest(block('Date de paiement de l’achat : 1er février 2027'),'achat.pdf')
        self.assertEqual(rows[0]['value'],'2027-02-01')

    def test_ocr_sources_are_marked_and_never_confirmed_automatically(self):
        rows=suggest(block('Solde hypothécaire : 250000 $',True),'scan.png')
        result={'candidates':rows,'seconds':1,'documents':1}
        base=example();before=deepcopy(base)
        raw=apply_suggestions(base,result,{'mortgage_balance':rows[0]['id']})
        self.assertEqual(raw['mortgage_balance']['status'],'estimated')
        self.assertIn('Lecture d’image',raw['mortgage_balance']['source'])
        self.assertEqual(base,before)
        self.assertNotIn('content',json.dumps(raw))
        with self.assertRaises(ValueError):apply_suggestions(base,result,{'cash':rows[0]['id']})

    def test_full_fictional_pdf_import_matches_calculator(self):
        result,raw=document_demo()
        self.assertEqual({c['field'] for c in result['candidates']},set(FIELDS)|{'deposit_date','purchase_date','sale_date'})
        self.assertFalse(calculate(raw)['incomplete'])
        self.assertEqual(calculate(raw)['ending_cash'],calculate(example())['ending_cash'])
        self.assertTrue(all(raw[k]['source'] for k in FIELDS))

    def test_invalid_and_protected_pdfs_produce_no_guessed_values(self):
        result=inspect_documents([{'name':'bad.pdf','content':b'not a PDF'}])
        self.assertEqual(result['candidates'],[])
        self.assertTrue(result['warnings'])
        writer=PdfWriter();writer.add_blank_page(width=500,height=500);writer.encrypt('secret')
        out=BytesIO();writer.write(out)
        result=inspect_documents([{'name':'locked.pdf','content':out.getvalue()}])
        self.assertEqual(result['candidates'],[])
        self.assertTrue(any('protégé' in w for w in result['warnings']))

    def test_text_and_docx_extract_only_readable_labelled_values(self):
        with tempfile.TemporaryDirectory() as folder:
            path=Path(folder)/'dossier.docx'
            with zipfile.ZipFile(path,'w') as doc:
                doc.writestr('word/document.xml','<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"><w:body><w:p><w:r><w:t>Solde hypothécaire : 250000 $</w:t></w:r></w:p></w:body></w:document>')
            rows=read_file(path)
            self.assertEqual(suggest(rows['blocks'],'dossier.docx')[0]['value'],250000)
        result=inspect_documents([{'name':'budget.txt','content':'Revenu mensuel net du ménage : 8000 $'.encode()}])
        self.assertEqual(result['candidates'][0]['field'],'income')

    def test_size_type_and_duplicate_limits(self):
        with self.assertRaises(ValueError):inspect_documents([])
        with self.assertRaises(ValueError):inspect_documents([{'name':'bad.exe','content':b'123'}])
        with self.assertRaises(ValueError):inspect_documents([{'name':'big.pdf','content':b'x'*(8*1024*1024+1)}])
        docs=demo_documents()[:1]
        result=inspect_documents(docs+docs)
        self.assertEqual(result['documents'],1)

    def test_document_reader_does_not_inherit_payment_or_email_keys(self):
        run=subprocess.run
        with patch.dict('os.environ',{'STRIPE_SECRET_KEY':'private-test-secret','BREVO_API_KEY':'private-mail-test'}),patch('services.document_import.subprocess.run',wraps=run) as called:
            result=inspect_documents([{'name':'simple.txt','content':b'Solde hypothecaire : 250000 $'}])
        self.assertTrue(result['candidates'])
        child=called.call_args.kwargs['env']
        self.assertNotIn('STRIPE_SECRET_KEY',child)
        self.assertNotIn('BREVO_API_KEY',child)


class DocumentAccessTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.db=Path(self.temp.name)/'import.db'
        initialize_database(self.db)
        for i in (1,2):create_user('User '+str(i),f'{i}@example.test','test-password-123',self.db)
        now=int(time.time())
        with closing(SQLiteRepository(self.db)._connect()) as db,db:
            db.execute("INSERT INTO billing_accounts(user_id,customer_id,mode,status,access_until,period_start,purchased_offer) VALUES(1,'cus_documents','test','active',?,?,'professional')",(now+10000,now-1000))
        self.env=patch.dict('os.environ',{'IMMORADAR_BILLING_MODE':'test'});self.env.start()

    def tearDown(self):self.env.stop();self.temp.cleanup()

    def test_only_paid_owner_can_process_and_saved_results_stay_private(self):
        with patch('services.document_import.inspect_documents') as inspect:
            with self.assertRaises(PermissionError):extract_documents(2,self.db,demo_documents())
            inspect.assert_not_called()
        result=extract_documents(1,self.db,demo_documents())
        raw=apply_suggestions(example(),result,{c['field']:c['id'] for c in result['candidates']})
        save(1,self.db,'Import client test',raw)
        self.assertEqual(dossiers(2,self.db),[])
        self.assertEqual(dossiers(1,self.db)[0]['inputs']['mortgage_balance']['value'],250000)
        with closing(SQLiteRepository(self.db)._connect()) as db:
            self.assertEqual(db.execute('SELECT COUNT(*) FROM transition_dossiers').fetchone()[0],1)

    def test_review_applies_only_selected_suggestions_to_editable_draft(self):
        from streamlit.testing.v1 import AppTest
        script=f"from pathlib import Path\nimport components.transition as page\npage.DATABASE_PATH=Path({str(self.db)!r})\npage.is_authenticated=lambda:True\npage.current_user=lambda:{{'id':1}}\npage.show_transition()"
        app=AppTest.from_string(script).run(timeout=30)
        result={'candidates':suggest(block('Solde hypothécaire : 250000 $'),'test.pdf'),'seconds':.1,'documents':1,'warnings':[]}
        app.session_state['document_result_1_0_0']=result
        app.run(timeout=30)
        self.assertEqual(list(app.exception),[])
        check=next(c for c in app.checkbox if c.label.startswith('J’ai comparé les valeurs'))
        check.set_value(True)
        next(b for b in app.button if b.label=='Remplir le dossier avec les valeurs choisies').click().run(timeout=30)
        self.assertEqual(list(app.exception),[])
        raw=app.session_state['document_draft_1_0_0']
        self.assertEqual(raw['mortgage_balance']['value'],250000)
        self.assertEqual(raw['cash']['status'],'missing')
        self.assertEqual(dossiers(1,self.db),[])

    def test_complete_import_review_then_report_save_preserves_sources(self):
        from streamlit.testing.v1 import AppTest
        script=f"from pathlib import Path\nimport components.transition as page\npage.DATABASE_PATH=Path({str(self.db)!r})\npage.is_authenticated=lambda:True\npage.current_user=lambda:{{'id':1}}\npage.show_transition()"
        app=AppTest.from_string(script).run(timeout=30)
        result,_=document_demo()
        app.session_state['document_result_1_0_0']=result
        app.run(timeout=30)
        next(c for c in app.checkbox if c.label.startswith('J’ai comparé les valeurs')).set_value(True)
        next(b for b in app.button if b.label=='Remplir le dossier avec les valeurs choisies').click().run(timeout=30)
        self.assertEqual(list(app.exception),[])
        next(t for t in app.text_input if t.label=='Repère du dossier').set_value('Projet importé')
        next(b for b in app.button if b.label=='Enregistrer et préparer le rapport').click().run(timeout=30)
        self.assertEqual(list(app.exception),[])
        row=dossiers(1,self.db)[0]
        self.assertEqual(row['label'],'Projet importé')
        self.assertEqual(row['inputs']['mortgage_balance']['value'],250000)
        self.assertIn('p. 1',row['inputs']['mortgage_balance']['source'])
        self.assertEqual(row['inputs']['_document_import']['accepted_fields'],18)


if __name__=='__main__':unittest.main()
