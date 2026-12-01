import unittest
from dataclasses import replace
from datetime import date
from calculations.purchase_budget import BudgetInputs, estimate_budget, minimum_down_payment, mortgage_details
from calculations.real_estate import monthly_mortgage_payment


class PurchaseBudgetTests(unittest.TestCase):
    def setUp(self):
        self.values = BudgetInputs(100_000, 100_000, 5, 300, 4000, 150, 0, 150, 150)

    def test_maximum_respects_qualification_and_is_tight(self):
        result = estimate_budget(self.values)
        self.assertAlmostEqual(result['qualifying_rate'], 7)
        self.assertLessEqual(result['gds'], 39.00001)
        self.assertLessEqual(result['tds'], 44.00001)
        loan, _ = mortgage_details(result['maximum'] + 1, self.values)
        cost = monthly_mortgage_payment(loan, 7, 25) + 4000 / 12 + 150
        self.assertGreater(cost, min(100_000 / 12 * .39, 100_000 / 12 * .44 - 300))

    def test_debt_and_personal_limit_reduce_budget(self):
        base = estimate_budget(self.values)
        debts = estimate_budget(replace(self.values, debts_monthly=1800))
        personal = estimate_budget(replace(self.values, monthly_ceiling=2000))
        self.assertLess(debts['maximum'], base['maximum'])
        self.assertLess(personal['chosen'], base['maximum'])
        self.assertLessEqual(personal['monthly_cost'], 2000.00001)

    def test_down_payment_boundaries(self):
        self.assertEqual(minimum_down_payment(500_000), 25_000)
        self.assertEqual(minimum_down_payment(1_000_000), 75_000)
        self.assertEqual(minimum_down_payment(1_500_000), 300_000)
        r = estimate_budget(replace(self.values, income_annual=1_000_000, down_payment=25_000))
        self.assertAlmostEqual(r['maximum'], 500_000, places=3)
        r = estimate_budget(replace(self.values, income_annual=1_000_000, down_payment=200_000))
        self.assertLess(r['maximum'], 1_500_000)

    def test_insurance_and_cash_tax_date(self):
        v = replace(self.values, down_payment=25_000)
        loan, premium = mortgage_details(500_000, v)
        self.assertEqual(premium, 19_000)
        self.assertEqual(loan, 494_000)
        a = estimate_budget(v, date(2026, 12, 31))
        b = estimate_budget(v, date(2027, 1, 1))
        self.assertEqual(a['maximum'], b['maximum'])
        self.assertAlmostEqual(a['premium_tax'], a['premium'] * .09)
        self.assertAlmostEqual(b['premium_tax'], b['premium'] * .09975)
        self.assertEqual(mortgage_details(500_000, self.values)[1], 0)

    def test_floor_and_insufficient_income(self):
        self.assertEqual(estimate_budget(replace(self.values, rate=2))['qualifying_rate'], 5.25)
        self.assertEqual(estimate_budget(replace(self.values, debts_monthly=50_000))['chosen'], 0)
        self.assertEqual(estimate_budget(replace(self.values, monthly_ceiling=100))['chosen'], 0)

    def test_invalid_inputs_rejected(self):
        for v in (replace(self.values, income_annual=0), replace(self.values, rate=float('nan')),
                  replace(self.values, debts_monthly=-1), replace(self.values, down_payment=0),
                  replace(self.values, years=30), replace(self.values, monthly_ceiling=0)):
            with self.assertRaises(ValueError):
                estimate_budget(v)

    def test_full_condo_cost_in_personal_budget(self):
        v = replace(self.values, condo_monthly=500, monthly_ceiling=2500)
        r = estimate_budget(v)
        self.assertAlmostEqual(r['monthly_cost'], r['payment'] + 4000 / 12 + 150 + 500 + 150 + 150)
        self.assertLessEqual(r['monthly_cost'], 2500.00001)


class PurchaseBudgetUiTests(unittest.TestCase):
    def test_empty_then_complete_free_form(self):
        from streamlit.testing.v1 import AppTest
        app = AppTest.from_string('from unittest.mock import patch\nfrom components.purchase_budget import show_purchase_budget\nwith patch("components.tool_access.allow_result", return_value=True):\n    show_purchase_budget()').run()
        self.assertFalse(app.exception)
        app.button[0].click().run()
        self.assertTrue(app.warning)
        self.assertEqual(len(app.metric), 0)
        for widget in app.number_input:
            label = widget.label
            if label.startswith('Revenu brut'): widget.set_value(100_000.)
            elif label.startswith('Mise de fonds'): widget.set_value(100_000.)
            elif label.startswith('Paiements mensuels'): widget.set_value(300.)
            elif label.startswith('Taux hypothécaire'): widget.set_value(5.)
            elif label.startswith('Taxes municipales'): widget.set_value(4000.)
            elif label.startswith(('Chauffage', 'Assurance', 'Entretien')): widget.set_value(150.)
        app.button[0].click().run()
        self.assertFalse(app.exception)
        self.assertEqual(len(app.metric), 2)
        self.assertIn('Plafond', app.metric[0].label)
