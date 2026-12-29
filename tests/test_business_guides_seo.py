"""SEO pages are genuinely crawlable and route users to supported workflows."""
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import urlsplit
from xml.etree.ElementTree import fromstring
import tempfile
import unittest
from unittest.mock import patch
from fastapi.testclient import TestClient
from services.deployment_api import app
from services.public_business_guides import GUIDES
from services.public_seo import BUSINESS_GUIDE_PATHS, BUSINESS_HUB_PATH, CONTRACTOR_PATH, ORIGIN


class _Page(HTMLParser):
    def __init__(self, html):
        super().__init__()
        self.title, self.description, self.canonical, self.links = "", [], [], []
        self.h1_count = 0
        self._in_title = False
        self.feed(html)

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if tag == "title":
            self._in_title = True
        if tag == "h1":
            self.h1_count += 1
        if tag == "meta" and a.get("name") == "description":
            self.description.append(a.get("content"))
        if tag == "link" and a.get("rel") == "canonical":
            self.canonical.append(a.get("href"))
        if tag == "a":
            self.links.append(a.get("href"))

    def handle_endtag(self, tag):
        if tag == "title":
            self._in_title = False

    def handle_data(self, data):
        if self._in_title:
            self.title += data


class BusinessGuidesSeoTests(unittest.TestCase):
    def test_public_pages_have_distinct_titles_descriptions_canonical_and_links(self):
        client = TestClient(app)
        titles, descriptions = set(), set()
        for path in (BUSINESS_HUB_PATH, *BUSINESS_GUIDE_PATHS):
            with self.subTest(path=path):
                response = client.get(path)
                self.assertEqual(response.status_code, 200)
                self.assertIn("text/html", response.headers["content-type"])
                page = _Page(response.text)
                self.assertEqual(page.h1_count, 1)
                self.assertEqual(page.canonical, [ORIGIN + path])
                self.assertEqual(len(page.description), 1)
                self.assertNotIn(page.title, titles)
                self.assertNotIn(page.description[0], descriptions)
                titles.add(page.title)
                descriptions.add(page.description[0])
                self.assertIn(CONTRACTOR_PATH, page.links)
                self.assertNotIn("noindex", response.text)
                self.assertNotIn('"@type": "Person"', response.text)
                if path != BUSINESS_HUB_PATH:
                    self.assertIn(BUSINESS_HUB_PATH, page.links)
                    self.assertIn("Exemple fictif", response.text)
                    self.assertTrue(any(urlsplit(link).hostname.endswith(("canada.ca", "quebec.ca", "revenuquebec.ca")) for link in page.links if link and urlsplit(link).hostname))
                    self.assertTrue(any(link in page.links for link in ("/?dossiers_ia=1", "/?demarches=1")))

    def test_legal_and_creator_pages_have_unique_metadata(self):
        c = TestClient(app)
        descriptions = []
        for path in ("/conditions", "/confidentialite", "/createurs"):
            page = _Page(c.get(path).text)
            self.assertEqual(page.canonical, [ORIGIN + path])
            self.assertEqual(len(page.description), 1)
            descriptions += page.description
        self.assertEqual(len(set(descriptions)), 3)

    def test_sitemap_robot_navigation_and_real_404(self):
        c = TestClient(app)
        ns = {"s": "http://www.sitemaps.org/schemas/sitemap/0.9"}
        locs = [n.text for n in fromstring(c.get("/sitemap.xml").text).findall("s:url/s:loc", ns)]
        paths = (BUSINESS_HUB_PATH, *BUSINESS_GUIDE_PATHS)
        self.assertEqual(set(BUSINESS_GUIDE_PATHS), {"/guides/"+slug for slug in GUIDES})
        for path in paths:
            self.assertEqual(locs.count(ORIGIN + path), 1)
        self.assertIn(ORIGIN + "/sitemap.xml", c.get("/robots.txt").text)
        hub = _Page(c.get(BUSINESS_HUB_PATH).text)
        self.assertTrue(set(BUSINESS_GUIDE_PATHS) <= set(hub.links))
        self.assertIn(BUSINESS_HUB_PATH, _Page(c.get(CONTRACTOR_PATH).text).links)
        self.assertEqual(c.get("/guides/introuvable").status_code, 404)
        config = (Path(__file__).resolve().parents[1] / "deployment/RenderCaddyfile").read_text()
        self.assertIn("/guides/*", config)
        self.assertIn(BUSINESS_HUB_PATH, config)

    def test_official_landing_deep_link_navigates_to_the_real_workflow(self):
        from streamlit.testing.v1 import AppTest
        entry = Path(__file__).resolve().parents[1] / "indice_immo.py"
        with tempfile.TemporaryDirectory() as tmp:
            db = Path(tmp) / "test.sqlite"
            with patch("data.database.DATABASE_PATH", db):
                ui = AppTest.from_file(str(entry), default_timeout=25)
                ui.query_params["demarches"] = "1"
                ui.run()
                self.assertEqual(list(ui.exception), [])
                self.assertEqual(ui.session_state["main_navigation"], "Démarches officielles")
                self.assertNotIn("demarches", ui.query_params)
