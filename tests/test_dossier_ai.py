import base64
from contextlib import closing
from io import BytesIO
import json
from pathlib import Path
import subprocess
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch
from pypdf import PdfReader
from data.database import initialize_database, create_user
from repositories.sqlite_repository import SQLiteRepository
from services.dossier_ai import ground, review, report_pdf, request_ai, DossierAIError
from services.dossier_ai_service import prepare

BLOCKS = [{'id': 0, 'text': 'Entreprise : Exemple inc.\nTotal : 125,00 $ CAD\nTotal : 250,00 $ CAD', 'document': 'fictif.txt', 'location': 'ligne 1', 'ocr': False}]
ENV = {'CENLIO_DOCUMENT_AI_ENABLED': '1', 'OPENAI_API_KEY': 'fictional-test-key', 'CENLIO_DOCUMENT_AI_MODEL': 'mock-model'}


def candidate(value='125,00 $ CAD', field='total', quote=None):
    return {'field': field, 'value': value, 'block_id': 0, 'quote': quote or 'Total : '+value}


class GroundingTests(unittest.TestCase):
    def test_wrong_block_number_recovers_only_unique_exact_source(self):
        blocks=BLOCKS+[{'id':1,'text':'Total : 300,00 $ CAD','document':'avenant.pdf','location':'p. 2','ocr':False}]
        result=ground('expenses',{'candidates':[candidate('300,00 $ CAD')]},blocks)
        self.assertEqual(result['candidates'][0]['document'],'avenant.pdf')
        absent=candidate('300,00 $ CAD');absent['block_id']=999
        recovered=ground('expenses',{'candidates':[absent]},blocks)
        self.assertEqual(recovered['candidates'][0]['document'],'avenant.pdf')
        ambiguous=blocks+[dict(blocks[1],id=2,document='autre.pdf')]
        self.assertEqual(ground('expenses',{'candidates':[candidate('300,00 $ CAD')]},ambiguous)['candidates'],[])
    def test_each_supported_domain_has_source_grounding(self):
        for profile, field in [('renovation', 'contractor'), ('supplier', 'company'), ('expenses', 'supplier')]:
            result = ground(profile, {'candidates': [candidate('Exemple inc.', field, 'Entreprise : Exemple inc.')]}, BLOCKS)
            self.assertEqual(len(result['candidates']), 1)
            self.assertEqual(result['candidates'][0]['value'], 'Exemple inc.')

    def test_values_and_quotes_must_both_be_in_source(self):
        result = ground('expenses', {'candidates': [candidate(), candidate('999 $'), candidate('999 $', quote='Total : 125,00 $ CAD'), candidate(field=[])]}, BLOCKS)
        self.assertEqual(len(result['candidates']), 1)
        self.assertEqual(result['rejected'], 3)
        self.assertIn('taxes', result['missing'])
        self.assertFalse(result['reviewed'])

    def test_conflicts_not_silently_chosen(self):
        result = ground('expenses', {'candidates': [candidate(), candidate('250,00 $ CAD')]}, BLOCKS)
        self.assertEqual(result['conflicts'], ['total'])
        self.assertEqual(len(result['candidates']), 2)

    def test_review_is_explicit_and_corrections_not_cited(self):
        result = ground('expenses', {'candidates': [candidate()]}, BLOCKS)
        self.assertEqual(review(result, {})['selected'], [])
        selected = review(result, {'total': 0}, {'total': '130 $'})
        self.assertEqual(selected['selected'][0]['origin'], 'manual')
        self.assertEqual(selected['selected'][0]['document'], '')
        with self.assertRaises(DossierAIError): review(result, {'supplier': 0})
        with self.assertRaises(DossierAIError): review(result, {}, {'total': 4})

    def test_pdf_draft_and_review_are_different(self):
        result = ground('expenses', {'candidates': [candidate()]}, BLOCKS)
        text = '\n'.join(p.extract_text() for p in PdfReader(BytesIO(report_pdf(result))).pages)
        self.assertIn('BROUILLON IA NON', text)
        self.assertIn('125,00 $ CAD', text)
        self.assertIn('fictif.txt', text)
        text = '\n'.join(p.extract_text() for p in PdfReader(BytesIO(report_pdf(review(result, {}, {'total': '<test> 130 $'})))).pages)
        self.assertIn('<test> 130 $', text)
        self.assertIn('Saisie manuelle', text)

    def test_provider_request_is_structured_no_storage_and_grounded(self):
        response = Mock(status_code=200, content=b'{}')
        response.json.return_value = {'status': 'completed', 'output': [{'content': [{'type': 'output_text', 'text': json.dumps({'candidates': [candidate()]})}]}]}
        post = Mock(return_value=response)
        self.assertEqual(len(request_ai('expenses', BLOCKS, 12, ENV, post)['candidates']), 1)
        args = post.call_args.kwargs
        self.assertFalse(args['json']['store'])
        self.assertFalse(args['allow_redirects'])
        self.assertTrue(args['json']['text']['format']['strict'])
        self.assertNotIn('fictional-test-key', args['json']['input'])

    def test_provider_failure_does_not_echo_private_data(self):
        with self.assertRaises(DossierAIError) as error:
            request_ai('expenses', BLOCKS, 12, ENV, Mock(side_effect=RuntimeError('secret confidential document')))
        self.assertNotIn('secret', str(error.exception))
        response = Mock(status_code=200, content=b'{}')
        response.json.return_value = {'status': 'incomplete'}
        with self.assertRaises(DossierAIError): request_ai('expenses', BLOCKS, 12, ENV, Mock(return_value=response))


class PreparationTests(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.path = Path(self.folder.name)/'test.db'
        initialize_database(self.path)
        create_user('Fictif', 'fictif@example.org', 'Password-123456!', self.path)
        self.user = SQLiteRepository(self.path).get_user_by_email('fictif@example.org')['id']
        self.env = dict(ENV, CENLIO_DOCUMENT_AI_PILOT_USERS=str(self.user), STRIPE_SECRET_KEY='must-not-leak')
        self.docs = [{'name': '../fictif.txt', 'content': b'Total : 125,00 $ CAD'}]
        self.result = ground('expenses', {'candidates': [candidate()]}, BLOCKS)

    def tearDown(self): self.folder.cleanup()

    def runner(self, command, **kwargs):
        self.assertNotIn('STRIPE_SECRET_KEY', kwargs['env'])
        manifest = json.loads(Path(command[-1]).read_text(encoding='utf-8'))
        self.temp_manifest = Path(command[-1])
        self.assertEqual(manifest['documents'][0]['name'], 'fictif.txt')
        self.assertEqual(kwargs['timeout'] <= 28, True)
        return SimpleNamespace(stdout=json.dumps({'result': self.result, 'pdf': base64.b64encode(report_pdf(self.result)).decode()}).encode())

    def test_gate_consent_and_disabled_do_not_call_provider(self):
        runner = Mock()
        with self.assertRaises(PermissionError): prepare(None, self.path, 'expenses', self.docs, True, ENV, runner)
        with self.assertRaises(DossierAIError): prepare(self.user, self.path, 'expenses', self.docs, False, self.env, runner)
        with self.assertRaises(DossierAIError): prepare(self.user, self.path, 'expenses', self.docs, True, dict(self.env, CENLIO_DOCUMENT_AI_ENABLED='0'), runner)
        runner.assert_not_called()

    def test_free_account_needs_no_invitation(self):
        from services.dossier_ai_service import pilot_allowed
        self.assertTrue(pilot_allowed(self.user,self.path,{'CENLIO_DOCUMENT_AI_PILOT_EMAILS':'FICTIF@example.org'}))
        self.assertTrue(pilot_allowed(self.user,self.path,{}))
        self.assertFalse(pilot_allowed(-1,self.path,{}))

    def test_meter_private_counts_and_utc_day(self):
        from services.ai_capacity import dashboard
        with self.assertRaises(PermissionError):dashboard(self.user,self.path)
        self.result['usage']={'prompt_tokens':1200,'completion_tokens':400}
        prepare(self.user,self.path,'expenses',self.docs,True,self.env,self.runner)
        with closing(SQLiteRepository(self.path)._connect()) as db,db:
            db.execute("UPDATE users SET role='admin' WHERE id=?",(self.user,))
            start=db.execute('SELECT started_at FROM document_ai_attempts').fetchone()[0]
            db.execute("INSERT INTO document_ai_attempts(user_id,profile,started_at,status,consent_version) VALUES(?, 'expenses',?,'failed','test')",(self.user,start))
        s=dashboard(self.user,self.path,start)
        self.assertEqual((s['attempts'],s['remaining'],s['prepared'],s['failed'],s['tokens']),(2,28,1,1,1600))
        tomorrow=dashboard(self.user,self.path,start+86400)
        self.assertEqual((tomorrow['remaining'],tomorrow['total'],tomorrow['month']),(30,1,1))

    def test_preparation_cleanup_limits_and_metadata_only(self):
        for i in range(1):
            output = prepare(self.user, self.path, 'expenses', self.docs, True, self.env, self.runner)
            self.assertTrue(output['pdf'].startswith(b'%PDF'))
            self.assertFalse(self.temp_manifest.exists())
        with self.assertRaises(DossierAIError): prepare(self.user, self.path, 'expenses', self.docs, True, self.env, self.runner)
        with closing(SQLiteRepository(self.path)._connect()) as db:
            rows = [dict(r) for r in db.execute('SELECT * FROM document_ai_attempts')]
        self.assertEqual(len(rows), 1)
        self.assertNotIn('125,00', json.dumps(rows))
        self.assertTrue(all(r['status'] == 'prepared' for r in rows))

    def test_timeout_counts_failure_and_releases_lock(self):
        with self.assertRaises(DossierAIError):
            prepare(self.user, self.path, 'expenses', self.docs, True, self.env, Mock(side_effect=subprocess.TimeoutExpired('test', 28)))
        self.assertTrue(prepare(self.user, self.path, 'expenses', self.docs, True, self.env, self.runner)['pdf'])
        with closing(SQLiteRepository(self.path)._connect()) as db:
            self.assertEqual(db.execute('SELECT status FROM document_ai_attempts ORDER BY id LIMIT 1').fetchone()[0], 'failed')

    def test_bad_document_rejected_before_reserving_attempt(self):
        for docs in ([], [{'name': 'bad.exe', 'content': b'bad'}], [{'name': 'large.pdf', 'content': b'x'*(4*1024*1024+1)}]):
            with self.assertRaises(DossierAIError): prepare(self.user, self.path, 'expenses', docs, True, self.env, self.runner)
        with closing(SQLiteRepository(self.path)._connect()) as db:
            self.assertEqual(db.execute('SELECT COUNT(*) FROM document_ai_attempts').fetchone()[0], 0)

    def test_duplicate_source_names_rejected_before_provider_or_quota(self):
        runner=Mock()
        for names in [('folder/a.pdf','A.PDF'),('x'*80+'a.pdf','x'*80+'b.pdf')]:
            with self.assertRaises(DossierAIError):
                prepare(self.user,self.path,'expenses',[{'name':name,'content':b'fixture'} for name in names],True,self.env,runner)
        runner.assert_not_called()
        with closing(SQLiteRepository(self.path)._connect()) as db:
            self.assertEqual(db.execute('SELECT COUNT(*) FROM document_ai_attempts').fetchone()[0],0)

    def test_worker_reads_real_file_before_mocked_provider_and_renders_pdf(self):
        from services.dossier_ai_worker import prepare as worker_prepare
        target = Path(self.folder.name)/'fictif.txt'
        target.write_text('Total : 125,00 $ CAD', encoding='utf-8')
        with patch('services.dossier_ai_worker.request_ai') as provider:
            provider.side_effect = lambda profile, blocks, timeout: ground(profile, {'candidates': [candidate()]}, blocks)
            output = worker_prepare({'profile': 'expenses', 'documents': [{'path': str(target), 'name': target.name}]})
        self.assertEqual(len(output['result']['candidates']), 1)
        self.assertTrue(base64.b64decode(output['pdf']).startswith(b'%PDF'))
        self.assertLess(output['result']['seconds'], 28)
        with patch('services.dossier_ai_worker.request_ai', return_value=ground('expenses', {'candidates': []}, BLOCKS)):
            with self.assertRaises(DossierAIError): worker_prepare({'profile': 'expenses', 'documents': [{'path': str(target), 'name': target.name}]})
        insufficient=ground('expenses',{'candidates':[candidate()]},BLOCKS)
        insufficient['rejected']=18
        with patch('services.dossier_ai_worker.request_ai',return_value=insufficient):
            with self.assertRaises(DossierAIError):worker_prepare({'profile':'expenses','documents':[{'path':str(target),'name':target.name}]})

    def test_unconfigured_ui_and_logged_out_ui_never_collect_files(self):
        from streamlit.testing.v1 import AppTest
        script = f"from pathlib import Path\nimport components.dossier_ai as page\npage.DATABASE_PATH=Path({str(self.path)!r})\npage.is_authenticated=lambda:True\npage.current_user=lambda:{{'id':{self.user}}}\npage.configured=lambda:False\npage.show_dossier_ai()"
        app = AppTest.from_string(script).run(timeout=20)
        self.assertEqual(list(app.exception), [])
        self.assertEqual(len(app.get('file_uploader')), 0)
        script = "import components.dossier_ai as page\npage.is_authenticated=lambda:False\npage.show_dossier_ai()"
        app = AppTest.from_string(script).run(timeout=20)
        self.assertEqual(list(app.exception), [])
        self.assertEqual(len(app.get('file_uploader')), 0)

    def test_configured_ui_and_owner_change_clear_previous_result(self):
        from streamlit.testing.v1 import AppTest
        script = f"from pathlib import Path\nimport components.dossier_ai as page\npage.DATABASE_PATH=Path({str(self.path)!r})\npage.is_authenticated=lambda:True\npage.current_user=lambda:{{'id':{self.user}}}\npage.configured=lambda:True\npage.show_dossier_ai()"
        app = AppTest.from_string(script).run(timeout=20)
        self.assertEqual(list(app.exception), [])
        self.assertEqual(len(app.get('file_uploader')), 1)
        app.session_state['dossier_ai_owner'] = -999
        app.session_state['dossier_ai_output'] = {'private': 'other account'}
        app.run(timeout=20)
        self.assertEqual(list(app.exception), [])
        self.assertNotIn('dossier_ai_output', app.session_state)

    def test_reserve_and_alert(self):
        import time
        from services.capacity_alert import deliver
        now=int(time.time())
        create_user('Autre','test-reserve@example.org','Password-123456!',self.path)
        with closing(SQLiteRepository(self.path)._connect()) as db,db:
            db.executemany("INSERT INTO document_ai_attempts(user_id,profile,started_at,consent_version,paid) VALUES(2,'supplier',?,'test',?)",[(now,0)]*20+[(now,1)]*3)
        with self.assertRaisesRegex(DossierAIError,'essais gratuits'):
            prepare(self.user,self.path,'expenses',self.docs,True,self.env,self.runner)
        sender=Mock()
        self.assertFalse(deliver(self.path,{},now,sender))
        with closing(SQLiteRepository(self.path)._connect()) as db,db:
            db.execute("INSERT INTO billing_accounts(user_id,customer_id,mode,status,access_until,period_start,purchased_offer) VALUES(1,'cus_test','test','active',?,?,'professional')",(now+86400,now-100))
        prepare(self.user,self.path,'expenses',self.docs,True,self.env,self.runner)
        self.assertTrue(deliver(self.path,{},now,sender))
        self.assertFalse(deliver(self.path,{},now+120,sender))
        sender.assert_called_once()
        self.assertIn('24/30',sender.call_args.args[1])
        self.assertEqual(sender.call_args.args[0],'contactcenlio@gmail.com')
        with closing(SQLiteRepository(self.path)._connect()) as db,db:
            db.executemany("INSERT INTO document_ai_attempts(user_id,profile,started_at,consent_version,paid) VALUES(2,'supplier',?,'test',1)",[(now,)]*6)
        with self.assertRaisesRegex(DossierAIError,'du site'):
            prepare(self.user,self.path,'expenses',self.docs,True,self.env,self.runner)

    def test_global_cap_export_and_account_deletion_are_scoped(self):
        from services.privacy_service import export_user_data, delete_account
        import time
        create_user('Autre', 'autre@example.org', 'Password-123456!', self.path)
        other = SQLiteRepository(self.path).get_user_by_email('autre@example.org')['id']
        with closing(SQLiteRepository(self.path)._connect()) as db, db:
            for i in range(30):
                db.execute('INSERT INTO document_ai_attempts(user_id,profile,started_at,consent_version) VALUES(?,?,?,?)', (other, 'supplier', int(time.time()), 'test'))
        with self.assertRaises(DossierAIError): prepare(self.user, self.path, 'expenses', self.docs, True, self.env, self.runner)
        self.assertEqual(json.loads(export_user_data(self.user, self.path))['document_ai_attempts'], [])
        self.assertEqual(len(json.loads(export_user_data(other, self.path))['document_ai_attempts']), 30)
        self.assertTrue(delete_account(other, self.path))
        with closing(SQLiteRepository(self.path)._connect()) as db:
            self.assertEqual(db.execute('SELECT COUNT(*) FROM document_ai_attempts').fetchone()[0], 0)


if __name__ == '__main__': unittest.main()
