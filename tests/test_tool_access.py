import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from contextlib import closing
from data.database import initialize_database, create_user
from repositories.sqlite_repository import SQLiteRepository
from services.tool_access import claim_result
from calculations.renewal import renewal_budget


class ToolAccessTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.db = Path(self.temp.name) / 'accounts.db'
        initialize_database(self.db)
        create_user('Client', 'client@example.test', 'test-password-123', self.db)
        self.user = {'id': 1, 'plan': 'free', 'role': 'user'}

    def tearDown(self):
        self.temp.cleanup()

    def test_reloading_same_result_is_free_but_new_input_is_blocked(self):
        self.assertTrue(claim_result(self.user, 'budget', [100000], self.db))
        self.assertTrue(claim_result(self.user, 'budget', [100000], self.db))
        self.assertFalse(claim_result(self.user, 'budget', [110000], self.db))
        self.assertTrue(claim_result(self.user, 'renewal', [110000], self.db))

    def test_parallel_sessions_cannot_double_spend_allowance(self):
        with ThreadPoolExecutor(max_workers=2) as pool:
            results = list(pool.map(lambda v: claim_result(self.user, 'analysis', v, self.db), [[1], [2]]))
        self.assertEqual(sorted(results), [False, True])

    def test_premium_does_not_spend_free_allowance_and_expiry_enforces_it(self):
        premium = {**self.user, 'plan': 'premium'}
        self.assertTrue(claim_result(premium, 'budget', [1], self.db))
        self.assertTrue(claim_result(premium, 'budget', [2], self.db))
        self.assertTrue(claim_result(self.user, 'budget', [3], self.db))
        self.assertFalse(claim_result(self.user, 'budget', [4], self.db))

    def test_no_raw_financial_data_is_stored_and_delete_cascades(self):
        claim_result(self.user, 'budget', {'income': 987654}, self.db)
        with closing(SQLiteRepository(self.db)._connect()) as db, db:
            row = dict(db.execute('SELECT * FROM tool_allowances').fetchone())
            self.assertNotIn('987654', str(row))
            db.execute('DELETE FROM users WHERE id=1')
            self.assertEqual(db.execute('SELECT COUNT(*) FROM tool_allowances').fetchone()[0], 0)

    def test_guest_cannot_claim(self):
        self.assertFalse(claim_result(None, 'analysis', [], self.db))

    def test_entry_point_requires_account_for_all_personal_tools(self):
        from streamlit.testing.v1 import AppTest
        from unittest.mock import patch
        entry = Path(__file__).resolve().parents[1] / 'indice_immo.py'
        with patch('data.database.initialize_database', lambda: initialize_database(self.db)):
            for page in ['Analyser', 'Mon budget', 'Marché']:
                app = AppTest.from_file(str(entry), default_timeout=25)
                app.session_state['main_navigation'] = page
                app.run()
                self.assertFalse(app.exception)
                self.assertTrue(any('Créer mon compte' in b.label for b in app.button), page)
                self.assertEqual(len(app.number_input), 0, page)

    def test_privacy_export_contains_only_own_allowance(self):
        import json
        from services.privacy_service import export_user_data
        claim_result(self.user, 'budget', [123], self.db)
        create_user('Autre', 'autre@example.test', 'test-password-123', self.db)
        claim_result({'id': 2, 'plan': 'free'}, 'renewal', [456], self.db)
        data = json.loads(export_user_data(1, self.db))
        self.assertEqual([r['tool'] for r in data['tool_allowances']], ['budget'])


class RenewalTests(unittest.TestCase):
    def test_zero_rate_and_complete_household_budget(self):
        result = renewal_budget(120000, 0, 10, 900, 4000, 500, 1500, 300)
        self.assertEqual(result, {'payment': 1000, 'delta': 100, 'annual_delta': 1200,
                                 'housing_total': 1500, 'remaining': 700})

    def test_rate_increase_and_deficit(self):
        result = renewal_budget(400000, 6, 20, 1500, 3000, 500, 1500, 300)
        self.assertGreater(result['payment'], 2800)
        self.assertLess(result['remaining'], 0)

    def test_invalid_numbers_rejected(self):
        for invalid in [float('nan'), -1, None]:
            with self.assertRaises(ValueError):
                renewal_budget(invalid, 5, 20, 1000, 4000, 500, 1000, 300)

    def test_question_screen_and_account_gate_render_without_errors(self):
        from streamlit.testing.v1 import AppTest
        app = AppTest.from_string('from components.questions import show_questions\nshow_questions()').run(timeout=20)
        self.assertFalse(app.exception)
        self.assertTrue(any('Créer mon compte' in b.label for b in app.button))
        self.assertEqual(len(app.number_input), 0)
