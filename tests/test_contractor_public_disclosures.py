"""Public SEO and truthful pricing/privacy disclosures, no live network."""
import re
import unittest
from xml.etree.ElementTree import fromstring
from fastapi.testclient import TestClient
from services.deployment_api import app
from services.public_seo import CONTRACTOR_PATH, ORIGIN
from services.legal_pages import legal_document


class ContractorPublicDisclosureTests(unittest.TestCase):
    def setUp(self):
        self.client=TestClient(app)

    def test_legacy_page_keeps_canonical_and_scopes_local_reader(self):
        response=self.client.get('/professionnels')
        self.assertEqual(response.status_code,200)
        html=response.text
        self.assertEqual(re.findall(r'<link rel="canonical" href="([^"]+)">',html),[ORIGIN+'/professionnels'])
        self.assertIn('vendre pour acheter', html)
        self.assertIn('Cette lecture immobilière locale ne transmet pas les documents à un fournisseur d’IA.', html)
        self.assertIn('Le parcours distinct', html)
        self.assertIn('texte extrait et les noms de fichiers au fournisseur d’IA', html)
        self.assertIn('consentement explicite',html)
        self.assertIn('même avec l’abonnement annuel',html)
        self.assertIn('tous les mois ou tous les ans',html)
        self.assertNotIn('Renouvellement automatique chaque mois.',html)
        self.assertIn('199 $ CA/mois ou 1 999 $ CA/an',html)
        self.assertIn('href="/?pros=1"', html)
        self.assertIn(CONTRACTOR_PATH, html)

    def test_contractors_landing_has_accurate_scope_terms_and_public_entry(self):
        response=self.client.get(CONTRACTOR_PATH)
        self.assertEqual(response.status_code,200)
        html=response.text
        self.assertEqual(re.findall(r'<link rel="canonical" href="([^"]+)">',html),[ORIGIN+CONTRACTOR_PATH])
        self.assertIn('Dossiers IA pour entrepreneurs du Québec',html)
        self.assertIn('name="description"',html)
        for exact in ('199 $ CA par mois ou 1 999 $ CA par an',
                      'plus taxes applicables',
                      'Combien valent 4 heures de paperasse par mois?',
                      '50 CAD', '200 CAD de temps valorisé',
                      'Exemple hypothétique, pas une économie garantie',
                      '389 CAD avant taxes', '2 388 CAD',
                      'premier brouillon IA réussi est gratuit, une seule fois par compte et sans carte',
                      '3 tentatives par compte et 30 pour tout le site par jour UTC, dont 10 réservées aux abonnés, échecs compris',
                      '4 Mo maximum par fichier et de 8 Mo au total',
                      'se renouvelle automatiquement à la fréquence choisie',
                      'consentement explicite', 'texte extrait et les noms des fichiers',
                      'hors Québec', 'Ne déposez ni NAS', 'Les journaux éventuels du fournisseur sont distincts',
                      'ne remplace pas un logiciel comptable', 'n’accorde pas de permis',
                      'href="/?dossiers_ia=1"', 'href="/conditions"', 'href="/confidentialite"',
                      'src="/videos/cenlio-chrono.mp4"', 'preload="none"'):
            self.assertIn(exact,html)
        self.assertIn("Démarches officielles, sans abonnement", html)
        self.assertIn("archive ZIP si les contrôles sont satisfaits", html)
        self.assertIn('href="/?premium=1"', html)
        self.assertNotIn('autoplay',html)
        self.assertNotIn('<form',html)
        self.assertNotIn('999 $ CA par an</strong>',html.replace('1 999 $ CA par an</strong>','PUBLIC_ANNUAL'))
        self.assertNotIn('garanti en 30 secondes',html)

    def test_new_url_in_sitemap_and_existing_video_asset_has_playback_ranges(self):
        sitemap=fromstring(self.client.get('/sitemap.xml').text)
        ns={'s':'http://www.sitemaps.org/schemas/sitemap/0.9'}
        urls=[el.text for el in sitemap.findall('s:url/s:loc',ns)]
        self.assertEqual(urls.count(ORIGIN+CONTRACTOR_PATH),1)
        self.assertIn(ORIGIN+'/professionnels',urls)
        self.assertEqual(len(urls),len(set(urls)))
        self.assertTrue(all('?' not in url for url in urls))
        response=self.client.get('/videos/cenlio-chrono.mp4',headers={'Range':'bytes=0-1023'})
        self.assertEqual(response.status_code,206)
        self.assertEqual(response.headers['content-type'],'video/mp4')
        self.assertEqual(len(response.content),1024)

    def test_three_supported_profiles_are_visible_and_immobilier_is_distinct(self):
        from streamlit.testing.v1 import AppTest
        from services.dossier_ai import PROFILES
        from components.dossier_workflow import LABELS
        self.assertEqual(set(PROFILES), {"renovation", "expenses", "supplier"})
        labels = list(LABELS.values())
        for source in (
            "from components.home import show_home; show_home()",
            "from components.dossier_workflow import show_workspace; show_workspace(None,None,True,False,lambda:None)",
        ):
            with self.subTest(source=source):
                ui = AppTest.from_string(source).run(timeout=30)
                self.assertEqual(list(ui.exception), [])
                copy = " ".join(x.value for x in [*ui.markdown,*ui.subheader,*ui.caption,*ui.title])
                for label in labels:
                    self.assertIn(label, copy)
                self.assertIn("aucun dossier n’est produit", copy)
        menu = AppTest.from_string("from components.sidebar import show_sidebar; show_sidebar()").run(timeout=30)
        self.assertEqual(list(menu.exception), [])
        self.assertIn("Dossier immobilier", menu.sidebar.radio[0].options)
        self.assertNotIn("Dossiers professionnels", menu.sidebar.radio[0].options)
        self.assertTrue(any("travaux et rénovation · factures et reçus · fiche fournisseur" in item.value
                            for item in menu.sidebar.caption))
        landing = self.client.get(CONTRACTOR_PATH).text
        for label in labels:
            self.assertIn("<h2>" + label + "</h2>", landing)
        self.assertIn("Ces trois parcours sont les seuls disponibles", landing)
        self.assertIn("ne constituent pas encore des démarches officielles complètes", landing)
        self.assertIn("aucun dossier n’est produit", landing)
        self.assertIn("<h1>Dossier immobilier — vendre pour acheter</h1>",
                      self.client.get("/professionnels").text)

    def test_public_conditions_annual_renewal_no_longer_conflicts(self):
        html=legal_document('conditions',{'IMMORADAR_BILLING_ENABLED':'1'})
        self.assertIn('Cenlio Professionnel coûte 199 $ CA par mois ou 1 999 $ CA par an',html)
        self.assertIn('L’offre professionnelle se renouvelle automatiquement à la fréquence choisie : tous les mois ou tous les ans.',html)
        self.assertNotIn('L’offre professionnelle se renouvelle automatiquement chaque mois.',html)
        self.assertIn('Premium coûte 14,99 $ CAD par mois. L’abonnement est renouvelé automatiquement chaque mois',html)

    def test_streamlit_public_price_text_is_not_math_markup(self):
        from streamlit.testing.v1 import AppTest
        for source in (
            "from components.home import show_home; show_home()",
            "from components.dossier_workflow import show_workspace; show_workspace(None,None,True,False,lambda:None)",
            "import os; os.environ['IMMORADAR_BILLING_ENABLED']='1'; os.environ['IMMORADAR_BILLING_MODE']='live'; from components.sidebar import show_sidebar; show_sidebar()",
        ):
            with self.subTest(source=source):
                from unittest.mock import patch
                with patch.dict('os.environ',{}):
                    ui=AppTest.from_string(source).run(timeout=30)
                self.assertEqual(list(ui.exception),[])
                prices=[item.value for item in ui.caption if '1 999' in item.value]
                self.assertTrue(prices)
                self.assertTrue(all('199 CAD/mois ou 1 999 CAD/an' in value and '$' not in value for value in prices))

    def test_server_generated_homepage_fallback_links_to_new_landing(self):
        import sys
        import tempfile
        from pathlib import Path
        from types import SimpleNamespace
        from unittest.mock import patch
        from services.public_seo import prepare_streamlit
        with tempfile.TemporaryDirectory() as directory:
            root=Path(directory)
            static=root/"static"
            static.mkdir()
            index=static/"index.html"
            index.write_text('<html><head><title>Streamlit</title></head><body><noscript>Enable JavaScript</noscript></body></html>',encoding="utf-8")
            stub=SimpleNamespace(__file__=str(root/"__init__.py"))
            with patch.dict(sys.modules,{"streamlit":stub}):
                prepare_streamlit()
                prepare_streamlit()
            result=index.read_text(encoding="utf-8")
            self.assertIn('href="'+CONTRACTOR_PATH+'"',result)
            self.assertEqual(result.count('rel="canonical"'),1)
            self.assertIn('href="'+ORIGIN+'/"',result)
            self.assertTrue((static/"favicon.png").is_file())
