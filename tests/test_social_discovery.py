"""Public, brand-only share cards and simpler pathways from social discovery."""
import io
import json
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import parse_qs, urlsplit
import unittest
from PIL import Image
from fastapi.testclient import TestClient
from services.deployment_api import app
from services.public_business_guides import GUIDES
from services.public_seo import (
    BUSINESS_GUIDE_PATHS, BUSINESS_HUB_PATH, CONTRACTOR_PATH,
    FACEBOOK_URL, INSTAGRAM_URL, ORIGIN, SHARE_CARDS, SHARE_CARD_SLUGS,
    metadata,
)


class ParsedPage(HTMLParser):
    def __init__(self, html):
        super().__init__()
        self.meta = {}
        self.links = []
        self.schemas = []
        self._in_ld = False
        self.feed(html)

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if tag == 'meta' and ('property' in a or 'name' in a):
            self.meta[a.get('property', a.get('name'))] = a.get('content')
        if tag == 'a':
            self.links.append(a.get('href'))
        self._in_ld = tag == 'script' and a.get('type') == 'application/ld+json'

    def handle_data(self, data):
        if self._in_ld:
            self.schemas.append(json.loads(data))

    def handle_endtag(self, tag):
        if tag == 'script':
            self._in_ld = False


class SocialDiscoveryTests(unittest.TestCase):
    def test_share_card_is_real_small_png_and_head_works(self):
        c = TestClient(app)
        for slug in SHARE_CARD_SLUGS:
            path = f'/partage/{slug}.png'
            with self.subTest(path=path):
                response = c.get(path)
                self.assertEqual(response.status_code, 200)
                self.assertEqual(response.headers['content-type'], 'image/png')
                self.assertLess(len(response.content), 200_000)
                with Image.open(io.BytesIO(response.content)) as img:
                    self.assertEqual(img.size, (1200, 630))
                    self.assertEqual(img.format, 'PNG')
                head = c.head(path)
                self.assertEqual(head.status_code, 200)
                self.assertEqual(head.content, b'')
                self.assertEqual(int(head.headers['content-length']), len(response.content))
        self.assertEqual(c.get('/partage/inexistant.png').status_code, 404)
        self.assertEqual(c.get('/partage/.env').status_code, 404)
        self.assertEqual(c.get('/partage/%2e%2e%2f.env').status_code, 404)
        config = (Path(__file__).resolve().parents[1] / 'deployment/RenderCaddyfile').read_text()
        self.assertIn('/partage/*', config)

    def test_metadata_graph_and_preview_for_every_business_landing(self):
        c = TestClient(app)
        for path, (card, alt) in SHARE_CARDS.items():
            with self.subTest(path=path):
                page=ParsedPage(metadata() if path=='/' else c.get(path).text)
                expected=ORIGIN + '/partage/' + card + '.png'
                self.assertEqual(page.meta['og:image'], expected)
                self.assertEqual(page.meta['og:image:width'], '1200')
                self.assertEqual(page.meta['og:image:height'], '630')
                self.assertEqual(page.meta['og:image:alt'], alt)
                self.assertEqual(page.meta['twitter:card'], 'summary_large_image')
                self.assertEqual(page.meta['twitter:image'], expected)
                graph=next(s['@graph'] for s in page.schemas if '@graph' in s)
                org=next(i for i in graph if i['@type']=='Organization')
                self.assertEqual(org['sameAs'], [FACEBOOK_URL, INSTAGRAM_URL])
                self.assertFalse(any(i['@type']=='Person' for i in graph))
                if path in BUSINESS_GUIDE_PATHS:
                    article=next(i for i in graph if i['@type']=='Article')
                    self.assertEqual(article['mainEntityOfPage'], ORIGIN+path)
                    crumbs=next(i for i in graph if i['@type']=='BreadcrumbList')
                    self.assertEqual([i['position'] for i in crumbs['itemListElement']],[1,2,3])
                    self.assertEqual(crumbs['itemListElement'][-1]['item'],ORIGIN+path)

    def test_public_guides_offer_direct_cta_and_visitor_initiated_sharing(self):
        c=TestClient(app)
        for path in (BUSINESS_HUB_PATH,*BUSINESS_GUIDE_PATHS):
            html=c.get(path).text
            page=ParsedPage(html)
            with self.subTest(path=path):
                self.assertIn(FACEBOOK_URL,page.links)
                self.assertIn(INSTAGRAM_URL,page.links)
                share=next(h for h in page.links if h.startswith('https://www.facebook.com/sharer/'))
                self.assertEqual(parse_qs(urlsplit(share).query)['u'],[ORIGIN+path])
                email=next(h for h in page.links if h.startswith('mailto:?'))
                self.assertEqual(parse_qs(urlsplit(email).query)['body'],[ORIGIN+path])
                self.assertIn('mailto:contactcenlio@gmail.com?subject=Question%20sur%20Cenlio',page.links)
                self.assertNotIn('<script src="https://',html)
                self.assertNotIn('<iframe',html)
                if path!=BUSINESS_HUB_PATH:
                    target=GUIDES[path.rsplit('/',1)[-1]]['target']
                    self.assertLess(html.index('href="'+target+'"'),html.index('<section class="card">'))

    def test_home_contact_and_social_links_render_without_account(self):
        from streamlit.testing.v1 import AppTest
        ui=AppTest.from_string("from components.home import show_home; show_home()").run(timeout=25)
        self.assertEqual(list(ui.exception),[])
        links=[e.proto.url for e in ui.get('link_button')]
        self.assertIn(FACEBOOK_URL,links)
        self.assertIn(INSTAGRAM_URL,links)
        self.assertIn('mailto:contactcenlio@gmail.com?subject=Question%20sur%20Cenlio',links)
