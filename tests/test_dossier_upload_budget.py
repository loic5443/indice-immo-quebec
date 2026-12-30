"""Staged multi-document upload remains bounded and source-complete."""
import base64
import csv
from io import BytesIO, StringIO
import json
from pathlib import Path
from types import SimpleNamespace
import tempfile
import unittest
from unittest.mock import patch, Mock

from pypdf import PdfReader
from components.dossier_workflow import _append_upload
from data.database import initialize_database, create_user
from repositories.sqlite_repository import SQLiteRepository
from services.dossier_ai import DossierAIError, ground, report_pdf
from services.dossier_ai_service import (
    MAX_DOCUMENT_BYTES, MAX_TOTAL_BYTES, MAX_PASSAGES, prepare,
    validate_documents,
)
from services.dossier_ai_worker import prepare as worker_prepare
from services.dossier_presentation import csv_export, groups, review_documents
from services import dossier_workspace


def document(i):
    return {'name':f'facture-{i:02}.txt',
            'content':f'Fournisseur : Construction {i:02} | Facture : FA-{i:02} | Total : {i+100} CAD'.encode()}


def upload(doc):
    return SimpleNamespace(name=doc['name'],size=len(doc['content']),getvalue=lambda:doc['content'])


class UploadBudgetTests(unittest.TestCase):
    def test_stages_24_and_does_not_drop_names(self):
        entries=[]
        for i in range(24):
            entries=_append_upload(entries,upload(document(i)))
        self.assertEqual([f.name for f in entries],[document(i)['name'] for i in range(24)])
        self.assertEqual([f.data for f in entries],[document(i)['content'] for i in range(24)])
        for bad in (
            {'name':'Facture-00.TXT','content':b'duplicate name'},
            {'name':'empty.txt','content':b''},
            {'name':'bad.exe','content':b'bad'},
            {'name':'huge.txt','content':b'x'*(MAX_DOCUMENT_BYTES+1)},
        ):
            with self.assertRaises(DossierAIError):_append_upload(entries,upload(bad))
            self.assertEqual(len(entries),24)
        with self.assertRaises(DossierAIError):
            _append_upload(entries,SimpleNamespace(name='inconsistent.txt',size=99,getvalue=lambda:b'x'))

    def test_total_and_passage_bounds(self):
        two=[{'name':name,'content':b'x'*MAX_DOCUMENT_BYTES} for name in ('a.txt','b.txt')]
        validated=validate_documents(two)
        self.assertEqual(sum(len(v['content']) for v in validated),MAX_TOTAL_BYTES)
        with self.assertRaisesRegex(DossierAIError,'8 Mo'):
            validate_documents(two+[document(0)])
        self.assertEqual(len(validate_documents([document(i) for i in range(MAX_PASSAGES)])),MAX_PASSAGES)
        with self.assertRaisesRegex(DossierAIError,'60 passages'):
            validate_documents([document(i) for i in range(MAX_PASSAGES+1)])

    def test_real_worker_input_and_every_source_in_exports_and_save(self):
        env={'CENLIO_DOCUMENT_AI_ENABLED':'1','OPENAI_API_KEY':'fictional-only',
             'CENLIO_DOCUMENT_AI_MODEL':'mock-model'}
        with tempfile.TemporaryDirectory() as directory:
            db=Path(directory)/'synthetic.db'
            initialize_database(db)
            for n in (4,10,24):
                with self.subTest(n=n):
                    email=f'fictif-{n}@example.invalid'
                    create_user(f'Fictif {n}',email,'Fictif-1234567!',db)
                    actor=SQLiteRepository(db).get_user_by_email(email)['id']
                    docs=[document(i) for i in range(n)]
                    def mock_ai(profile,blocks,timeout):
                        self.assertEqual([b['document'] for b in blocks],[d['name'] for d in docs])
                        self.assertTrue(all(b['location']=='ligne 1' for b in blocks))
                        self.assertLessEqual(sum(len(b['text']) for b in blocks),24000)
                        self.assertGreater(timeout,2)
                        # One document intentionally lacks a model proposal.
                        findings=[dict(field='supplier',value=f'Construction {i:02}',
                                       quote=f'Fournisseur : Construction {i:02}',block_id=i)
                                  for i in range(n-1)]
                        return ground(profile,{'candidates':findings},blocks)
                    def runner(command,**kwargs):
                        self.assertLessEqual(kwargs['timeout'],28)
                        self.assertNotIn('STRIPE_SECRET_KEY',kwargs['env'])
                        manifest=json.loads(Path(command[-1]).read_text())
                        self.assertEqual(len(manifest['documents']),n)
                        with patch('services.dossier_ai_worker.request_ai',side_effect=mock_ai):
                            output=worker_prepare(manifest)
                        return SimpleNamespace(stdout=json.dumps(output).encode())
                    result=prepare(actor,db,'expenses',docs,True,env,runner)
                    r=result['result']
                    self.assertEqual(r['source_documents'],[d['name'] for d in docs])
                    self.assertEqual(len(groups(r)),n)
                    self.assertEqual(groups(r)[docs[-1]['name']],[])
                    self.assertLess(result['result']['seconds'],28)
                    manual={d['name']:{'supplier':f'Construction {i:02}',
                                      'invoice_reference':f'FA-{i:02}',
                                      'total':f'{i+100} CAD'} for i,d in enumerate(docs)}
                    selected=review_documents(r,{},manual)
                    self.assertEqual(len(selected['selected']),3*n)
                    csv_rows=list(csv.DictReader(StringIO(csv_export(selected).decode('utf-8-sig')),delimiter=';'))
                    self.assertEqual([row['Document'] for row in csv_rows],[d['name'] for d in docs])
                    pdf='\n'.join(page.extract_text() for page in PdfReader(BytesIO(report_pdf(selected))).pages)
                    self.assertIn('Documents lus pour cette préparation',pdf)
                    for d in docs:self.assertIn(d['name'],pdf)
                    identifier=dossier_workspace.save(actor,db,'Fictif',selected,consent=True)
                    saved=dossier_workspace.load(actor,db,identifier)['result']
                    self.assertEqual(saved['source_documents'],r['source_documents'])
                    self.assertEqual(len(saved['selected']),3*n)

    def test_no_provider_for_blank_truncated_or_malformed_source(self):
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder)
            good=root/'readable.txt'; good.write_text('Total : 125 CAD')
            bad=root/'bad.txt'; bad.write_text('  \n\t')
            malformed=root/'malformed.pdf'; malformed.write_bytes(b'not a PDF')
            long=root/'too-many-lines.txt'; long.write_text('\n'.join('Fictif' for _ in range(61)))
            oversized_text=root/'too-much-text.txt';oversized_text.write_text('x'*24001)
            for file in (bad,malformed,long,oversized_text):
                with self.subTest(file=file.name),patch('services.dossier_ai_worker.request_ai') as provider:
                    with self.assertRaises(DossierAIError):
                        worker_prepare({'profile':'expenses','documents':[{'path':str(p),'name':p.name} for p in (good,file)]})
                    provider.assert_not_called()
