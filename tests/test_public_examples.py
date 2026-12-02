import unittest
from fastapi.testclient import TestClient
from services.deployment_api import app
from services.public_seo import sitemap_xml


class PublicExamplesTests(unittest.TestCase):
    def test_guides_are_public_and_preserve_trial_and_calculation_limits(self):
        client=TestClient(app)
        for path in ('/exemples','/budget-achat-maison-quebec','/comparer-offres-hypothecaires-quebec'):
            response=client.get(path)
            self.assertEqual(response.status_code,200)
            self.assertIn('lang="fr-CA"',response.text)
            self.assertIn('contactcenlio@gmail.com',response.text)
            self.assertIn('fictif',response.text)
            self.assertNotIn('loicstpierre',response.text.lower())
            self.assertIn(path,sitemap_xml())
        self.assertIn('préapprobation',client.get('/budget-achat-maison-quebec').text)
        self.assertIn('Aucune remise',client.get('/comparer-offres-hypothecaires-quebec').text)

    def test_video_bytes_support_playback_ranges_and_reject_unknown_assets(self):
        client=TestClient(app)
        response=client.get('/videos/cenlio-offres.mp4',headers={'Range':'bytes=0-1023'})
        self.assertEqual(response.status_code,206)
        self.assertEqual(len(response.content),1024)
        self.assertIn('video/mp4',response.headers['content-type'])
        self.assertEqual(client.get('/videos/cenlio-budget.png').status_code,200)
        self.assertEqual(client.get('/videos/private.db').status_code,404)
        self.assertEqual(client.get('/videos/%2E%2E%2Fdata%2Fimmoradar.db').status_code,404)

    def test_share_requires_a_user_action_and_videos_do_not_autoplay(self):
        html=TestClient(app).get('/comparer-offres-hypothecaires-quebec').text
        self.assertIn('addEventListener("click"',html)
        self.assertNotIn('autoplay',html)
        self.assertIn('preload="none"',html)
