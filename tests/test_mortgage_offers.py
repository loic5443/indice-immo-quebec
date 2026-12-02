import math
import unittest
from calculations.mortgage_offers import MortgageOffer, project_offer, compare_offers


class MortgageOffersTests(unittest.TestCase):
    def test_zero_rate_separates_principal_and_cost(self):
        r = project_offer(120000, 60, MortgageOffer(0, 10, 2000, 500))
        self.assertAlmostEqual(r['payment'], 1000)
        self.assertAlmostEqual(r['remaining'], 60000)
        self.assertAlmostEqual(r['capital_repaid'], 60000)
        self.assertAlmostEqual(r['interest'], 0)
        self.assertAlmostEqual(r['financing_cost'], 1500)
        self.assertAlmostEqual(r['cash_out'], 61500)

    def test_lower_rate_can_cost_more_after_fees(self):
        r = compare_offers(100000, 12, MortgageOffer(4, 25, 5000, 0), MortgageOffer(4.5, 25, 0, 0))
        self.assertLess(r['first']['payment'], r['second']['payment'])
        self.assertGreater(r['first']['financing_cost'], r['second']['financing_cost'])

    def test_longer_amortization_shows_larger_remaining_balance(self):
        r = compare_offers(400000, 60, MortgageOffer(5, 20, 0, 0), MortgageOffer(5, 30, 0, 0))
        self.assertLess(r['second']['payment'], r['first']['payment'])
        self.assertGreater(r['second']['remaining'], r['first']['remaining'])
        for offer in (r['first'], r['second']):
            self.assertAlmostEqual(offer['payments'], offer['interest'] + offer['capital_repaid'], places=6)
            self.assertAlmostEqual(offer['cash_out'] - offer['financing_cost'], offer['capital_repaid'], places=6)

    def test_full_amortization_has_zero_balance(self):
        r = project_offer(100000, 36, MortgageOffer(5, 3, 0, 0))
        self.assertAlmostEqual(r['remaining'], 0, places=6)

    def test_invalid_term_rate_or_values_are_rejected(self):
        for principal, months, offer in [
            (0, 12, MortgageOffer(5, 25, 0, 0)),
            (math.nan, 12, MortgageOffer(5, 25, 0, 0)),
            (100000, 37, MortgageOffer(5, 3, 0, 0)),
            (100000, 12, MortgageOffer(26, 25, 0, 0)),
            (100000, 12, MortgageOffer(5, 25, -1, 0)),
            (100000, 12, MortgageOffer(5, 2.5, 0, 0)),
        ]:
            with self.assertRaises(ValueError):
                project_offer(principal, months, offer)

    def test_ui_does_not_calculate_for_a_guest(self):
        from streamlit.testing.v1 import AppTest
        app = AppTest.from_string('from components.mortgage_offers import show_mortgage_offers\nshow_mortgage_offers()').run(timeout=20)
        self.assertFalse(app.exception)
        self.assertEqual(len(app.number_input), 0)
        self.assertEqual(len(app.table), 1)
        self.assertTrue(any('Créer mon compte' in b.label for b in app.button))

    def test_ui_requires_complete_inputs_before_counting_and_shows_balances(self):
        from streamlit.testing.v1 import AppTest
        app = AppTest.from_string('''
from unittest.mock import patch
from components.mortgage_offers import show_mortgage_offers
with patch('components.tool_access.is_authenticated', return_value=True), patch('components.tool_access.current_user', return_value={'id':1,'plan':'free','role':'user'}), patch('components.mortgage_offers.allow_result', return_value=True):
    show_mortgage_offers()
''').run(timeout=20)
        app.button[0].click().run()
        self.assertFalse(app.exception)
        self.assertTrue(app.warning)
        self.assertEqual(len(app.table), 1)
        for widget in app.number_input:
            if widget.label.startswith('Montant du prêt'): widget.set_value(400000.)
            elif widget.label.startswith('Taux fixe'): widget.set_value(5.)
            elif widget.label.startswith(('Frais payés', 'Remise comptant')): widget.set_value(0.)
        app.button[0].click().run()
        self.assertFalse(app.exception)
        self.assertEqual(len(app.table), 2)
        self.assertTrue(any('équivalents' in item.value for item in app.info))

    def test_professional_page_never_claims_an_active_partner_network(self):
        from streamlit.testing.v1 import AppTest
        app = AppTest.from_string('from components.professionals import show_professionals\nshow_professionals()').run(timeout=20)
        self.assertFalse(app.exception)
        self.assertTrue(any('ne sont pas encore actifs' in item.value for item in app.caption))
