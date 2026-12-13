from io import BytesIO
import json
import subprocess
import tempfile
from pathlib import Path
from unittest.mock import patch
import unittest
from zipfile import ZipFile
from pypdf import PdfReader
from PIL import Image
from services.dossier_ai_examples import packs, archive
from services.dossier_ai_worker import read_documents
from services.dossier_ai import DossierAIError


class RealisticExampleTests(unittest.TestCase):
    def test_three_realistic_packs_have_multi_page_pdfs_and_safe_invented_identity(self):
        self.assertEqual(set(packs()), {'renovation','expenses','supplier'})
        for profile, pack in packs().items():
            self.assertEqual(len(pack['documents']), 3)
            for name, data in pack['documents']:
                if name.endswith('.pdf'):
                    reader = PdfReader(BytesIO(data))
                    text = '\n'.join(p.extract_text() for p in reader.pages)
                    self.assertIn('FICTIF', text)
                    self.assertGreater(len(text), 500)
                    self.assertNotIn('contactcenlio@gmail.com', text)
            with ZipFile(BytesIO(archive(profile))) as zipped:
                self.assertEqual(len(zipped.namelist()), 4)
                self.assertIn('PAS un résultat IA', zipped.read('LIRE-AVANT-ESSAI.txt').decode())
        quote = PdfReader(BytesIO(packs()['renovation']['documents'][0][1]))
        self.assertEqual(len(quote.pages), 3)

    def test_values_are_distinct_and_missing_fields_not_fabricated(self):
        quote = '\n'.join(p.extract_text() for p in PdfReader(BytesIO(packs()['renovation']['documents'][0][1])).pages)
        amendment = '\n'.join(p.extract_text() for p in PdfReader(BytesIO(packs()['renovation']['documents'][1][1])).pages)
        self.assertIn('18 396,00 $ CAD', quote)
        self.assertIn('20 120,63 $ CAD', amendment)
        self.assertIn('NON FOURNIE', amendment)
        presentation = PdfReader(BytesIO(packs()['supplier']['documents'][0][1])).pages[0].extract_text()
        self.assertIn('accueil@services-c.invalid', presentation)
        self.assertIn('champ NEQ doit rester absent', presentation)

    def test_photo_is_a_real_raster_receipt_not_hidden_pdf_text(self):
        name, data = packs()['expenses']['documents'][2]
        self.assertTrue(name.endswith('.jpg'))
        with Image.open(BytesIO(data)) as image:
            self.assertEqual(image.size, (1300,1660))
            self.assertEqual(image.format, 'JPEG')

    def test_ocr_unavailable_returns_clear_error_and_no_provider_call(self):
        response = subprocess.CompletedProcess([], 0, stdout=json.dumps({'error': 'La lecture des images n’est pas disponible sur ce serveur.'}).encode())
        with patch('services.dossier_ai_worker.subprocess.run', return_value=response), patch('services.dossier_ai_worker.request_ai') as provider:
            with self.assertRaisesRegex(DossierAIError, 'reconnaissance des images'):
                read_documents({'documents':[{'path':'fictional.jpg','name':'fictional.jpg'}]})
            provider.assert_not_called()

    def test_public_examples_available_without_account_or_api_and_home_link_works(self):
        from streamlit.testing.v1 import AppTest
        app = AppTest.from_string("import components.dossier_ai as page\npage.is_authenticated=lambda:False\npage.configured=lambda:False\npage.show_dossier_ai()").run(timeout=20)
        self.assertEqual(list(app.exception), [])
        self.assertGreaterEqual(len(app.get('download_button')), 4)
        self.assertEqual(len(app.get('file_uploader')), 0)
        self.assertTrue(any('IA non activée' in w.value for w in app.warning))
        app.selectbox(key='document_examples_profile').select('expenses').run(timeout=20)
        self.assertEqual(list(app.exception), [])
        app = AppTest.from_string("from components.home import show_home\nshow_home()").run(timeout=20)
        next(b for b in app.button if b.key=='home_document_ai').click().run(timeout=20)
        self.assertEqual(app.session_state['main_navigation'], 'Dossiers IA')


if __name__ == '__main__': unittest.main()
