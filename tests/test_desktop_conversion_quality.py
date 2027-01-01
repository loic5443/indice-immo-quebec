"""Conversion layout, semantic client-reference guard, historical fixture integrity."""
import copy
from io import BytesIO
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from pypdf import PdfReader
from services.dossier_ai import date_only_reference, ground, report_pdf
from services.dossier_ai_examples import corrected_fictional_draft
from components.dossier_ai import _benchmark_result


def _block(text):
    return {'id': 0, 'document': '01-soumission-3-pages.pdf', 'location': 'p. 1',
            'text': text, 'ocr': False}


class DateReferenceTests(unittest.TestCase):
    def test_date_only_shapes_are_rejected_but_identifiers_are_not(self):
        dates = ('2027-02-08', '2027-02-08.', '08/02/2027', '8.2.2027',
                 '2027/2/8', '8 février 2027', '8 févr. 2027',
                 '1er janv. 2027', '2027-02-08T13:20:00Z')
        refs = ('Projet Démo', 'R-2027-02-08', '20270208', '123456',
                'Projet 8 février 2027', 'ABC-321')
        for value in dates:
            with self.subTest(date=value):
                self.assertTrue(date_only_reference(value))
                b = _block('Client : '+value+'; début souhaité : 2027-02-08.')
                draft = ground('renovation', {'candidates': [
                    {'field':'client_reference','value':value,'block_id':0,'quote':b['text']},
                    {'field':'planned_date','value':'2027-02-08','block_id':0,'quote':b['text']},
                ]}, [b])
                self.assertFalse(any(c['field']=='client_reference' for c in draft['candidates']))
                self.assertTrue(any(c['field']=='planned_date' for c in draft['candidates']))
                self.assertGreaterEqual(draft['rejected'], 1)
        for value in refs:
            with self.subTest(ref=value):
                self.assertFalse(date_only_reference(value))
                b = _block('Client : '+value+'; début souhaité : 2027-02-08.')
                draft = ground('renovation', {'candidates': [
                    {'field':'client_reference','value':value,'block_id':0,'quote':b['text']},
                ]}, [b])
                self.assertEqual([c['value'] for c in draft['candidates'] if c['field']=='client_reference'], [value])

    def test_original_fixture_review_copy_does_not_modify_history(self):
        b = _block('Client : Projet Démo. Début souhaité : 2027-02-08.')
        original = ground('renovation', {'candidates': []}, [b])
        original['source_documents'] = [b['document']]
        original['usage'] = {'total_tokens': 4139}
        original['conflicts'].append('client_reference')
        original['candidates'].append({'field':'client_reference','value':'2027-02-08',
                                       'quote':'Début souhaité : 2027-02-08.', 'document':b['document'],
                                       'location':'p. 1','ocr':False})
        before = copy.deepcopy(original)
        corrected, removed = corrected_fictional_draft(original)
        self.assertEqual(removed, 1)
        self.assertEqual(original, before)
        self.assertNotIn('client_reference', corrected['conflicts'])
        self.assertEqual(corrected['usage'], original['usage'])
        self.assertEqual(corrected['source_documents'], original['source_documents'])
        self.assertEqual([c['value'] for c in corrected['candidates'] if c['field']=='client_reference'], ['Projet Démo'])
        self.assertEqual([c['value'] for c in corrected['candidates'] if c['field']=='planned_date'], ['2027-02-08'])
        text = '\\n'.join(p.extract_text() for p in PdfReader(BytesIO(report_pdf(corrected))).pages)
        self.assertIn('reprise du brouillon historique', text)
        self.assertIn('Date souhaitée', text)
        self.assertNotIn('2027-02-08', text.split('Client ou repère indiqué',1)[1].split('Travaux décrits',1)[0])
        with tempfile.TemporaryDirectory() as root:
            folder = Path(root)/'document-ai-benchmarks'/'fixture'
            folder.mkdir(parents=True)
            report = {'scope':'Documents fictifs fournis par Cenlio uniquement','started_at':'2026-12-22T15:00:00+00:00',
                      'cases':{'renovation':{'status':'prepared','seconds':10.33,'result':original}}}
            report_bytes = json.dumps(report).encode()
            old_pdf = report_pdf(original)
            (folder/'report.json').write_bytes(report_bytes)
            (folder/'renovation.pdf').write_bytes(old_pdf)
            with patch.dict('os.environ', {'CENLIO_DOCUMENT_AI_BENCHMARK_JOB':'fixture','IMMORADAR_DATABASE_PATH':str(Path(root)/'test.db')}):
                actual = _benchmark_result('renovation')
            self.assertEqual(actual['removed'], 1)
            self.assertEqual(actual['day'], '2026-12-22')
            self.assertEqual(actual['case']['seconds'], 10.33)
            self.assertEqual((folder/'report.json').read_bytes(), report_bytes)
            self.assertEqual((folder/'renovation.pdf').read_bytes(), old_pdf)
            self.assertNotEqual(actual['pdf'], old_pdf)

    def test_pdf_keeps_section_title_with_first_field(self):
        b = _block('Client : Projet Démo. Début souhaité : 2027-02-08.')
        original = ground('renovation', {'candidates': []}, [b])
        original['candidates'].extend({'field':'materials', 'value':'Matériau '+str(i)+' avec une description de chantier assez longue',
                                       'quote':'Matériau fictif', 'document':b['document'],'location':'p. 1','ocr':False}
                                      for i in range(12))
        pages = [p.extract_text() for p in PdfReader(BytesIO(report_pdf(original))).pages]
        page_with_title = next(p for p in pages if 'Entreprise et proposition' in p)
        self.assertIn('Entreprise', page_with_title.split('Entreprise et proposition',1)[1])


class ConversionTests(unittest.TestCase):
    def test_hero_actions_precede_service_cards(self):
        from streamlit.testing.v1 import AppTest
        app = AppTest.from_string('from components.home import show_home; show_home()').run(timeout=25)
        self.assertFalse(app.exception)
        keys = [b.key for b in app.button]
        self.assertLess(keys.index('home_official_dossier'), keys.index('home_official_appel-offres'))
        self.assertLess(keys.index('home_pro_demo'), keys.index('home_official_appel-offres'))
        app.button(key='home_pro_demo').click().run()
        self.assertEqual(app.session_state['main_navigation'], 'Dossiers IA')

    def test_guest_examples_are_present_before_signup_without_provider(self):
        from streamlit.testing.v1 import AppTest
        app = AppTest.from_string('import components.dossier_ai as p; p.configured=lambda:False; p.is_authenticated=lambda:False; p.show_dossier_ai()').run(timeout=25)
        self.assertFalse(app.exception)
        headings=[item.value for item in app.subheader]
        self.assertLess(headings.index('Découvrez trois dossiers exemples'), headings.index('Commencez dans votre espace privé'))
        self.assertFalse(app.get('file_uploader'))
        self.assertTrue(any('pas un résultat IA' in x.value for x in app.caption))
