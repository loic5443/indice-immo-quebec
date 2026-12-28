"""Explicit tax-code contract for professional inline Stripe prices."""
from contextlib import closing
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock
import tempfile
import unittest

from data.database import create_user, initialize_database
from repositories.sqlite_repository import SQLiteRepository
from services.billing_service import BillingError, billing_config, create_checkout, professional_price
from services.pilot_offer_service import issue_invitation, redeem_invitation
from tests.test_billing_service import ENV

# Previously approved sandbox simulation category; not a commercial default.
QA_CODE = "txcd_10103000"
TAX_ON = {**ENV, "IMMORADAR_STRIPE_AUTOMATIC_TAX_ENABLED": "1"}
TAX_CODE = {**TAX_ON, "CENLIO_STRIPE_PROFESSIONAL_TAX_CODE": QA_CODE}


class ProfessionalTaxConfigTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.db = Path(tmp.name) / "billing.sqlite"
        initialize_database(self.db)
        for name in ("Admin", "Mois", "Annuel", "Pilote"):
            create_user(name, f"{name.lower()}@example.test", "fictitious-test-password", self.db)
        with closing(SQLiteRepository(self.db)._connect()) as db, db:
            db.execute("UPDATE users SET role='admin' WHERE id=1")
        self.assertTrue(redeem_invitation(4, issue_invitation(1, "pilote@example.test", self.db), self.db))
        self.serial = 0
        self.prices = {}

        def customer(*args, **kwargs):
            self.serial += 1
            return {"id": f"cus_qa_{self.serial}"}

        def session(params, **kwargs):
            self.serial += 1
            data = params["line_items"][0]["price_data"]
            price_id = f"price_qa_{self.serial}"
            price = {"id": price_id, "active": False, "livemode": False, "type": "recurring",
                     "currency": data["currency"], "unit_amount": data["unit_amount"],
                     "tax_behavior": data["tax_behavior"], "recurring": data["recurring"]}
            self.prices[price_id] = price
            return {"id": f"cs_test_{self.serial}", "url": "https://checkout.stripe.com/qa",
                    "line_items": {"data": [{"price": price, "quantity": 1}]}}

        self.provider = SimpleNamespace(v1=SimpleNamespace(
            customers=SimpleNamespace(create=Mock(side_effect=customer), delete=Mock(return_value={})),
            checkout=SimpleNamespace(sessions=SimpleNamespace(create=Mock(side_effect=session), expire=Mock(return_value={}))),
            prices=SimpleNamespace(retrieve=Mock(side_effect=lambda price_id: self.prices[price_id])),
            subscriptions=SimpleNamespace(list=Mock(return_value={"data": [], "has_more": False}))))

    def test_missing_or_malformed_tax_code_blocks_before_provider_mutation(self):
        for env in (TAX_ON, {**TAX_ON, "CENLIO_STRIPE_PROFESSIONAL_TAX_CODE": "guess"}):
            for user, offer in ((2, "professional"), (3, "professional_annual"), (4, "professional_annual_pilot")):
                with self.subTest(offer=offer, env=bool(env.get("CENLIO_STRIPE_PROFESSIONAL_TAX_CODE"))):
                    with self.assertRaises(BillingError):
                        create_checkout(user, self.db, env, self.provider, offer=offer)
        with self.assertRaises(BillingError):
            professional_price(billing_config(TAX_ON), self.provider, self.db)
        self.provider.v1.customers.create.assert_not_called()
        self.provider.v1.checkout.sessions.create.assert_not_called()

    def test_tax_code_passed_to_preflights_and_each_professional_checkout(self):
        for user, offer, amount, interval, calls in (
            (2, "professional", 19900, "month", 2),
            (3, "professional_annual", 199900, "year", 2),
            (4, "professional_annual_pilot", 99900, "year", 1),
        ):
            with self.subTest(offer=offer):
                self.provider.v1.checkout.sessions.create.reset_mock()
                self.assertTrue(create_checkout(user, self.db, TAX_CODE, self.provider, offer=offer).startswith("https://checkout.stripe.com/"))
                requests = self.provider.v1.checkout.sessions.create.call_args_list
                self.assertEqual(len(requests), calls)
                for request in requests:
                    params = request.args[0]
                    item = params["line_items"][0]
                    price = item["price_data"]
                    self.assertEqual(item["quantity"], 1)
                    self.assertEqual(price["unit_amount"], amount)
                    self.assertEqual(price["currency"], "cad")
                    self.assertEqual(price["recurring"], {"interval": interval})
                    self.assertEqual(price["tax_behavior"], "exclusive")
                    self.assertEqual(price["product_data"]["tax_code"], QA_CODE)
                    self.assertTrue(params["automatic_tax"]["enabled"])
                    self.assertEqual(params["customer_update"], {"address": "auto"})
                    self.assertNotIn("payment_method_types", params)

    def test_taxes_disabled_ignores_tax_code_and_preserves_offer(self):
        env = {**ENV, "CENLIO_STRIPE_PROFESSIONAL_TAX_CODE": "unused-even-if-malformed"}
        self.assertIsNone(billing_config(env).professional_tax_code)
        create_checkout(2, self.db, env, self.provider, offer="professional")
        for request in self.provider.v1.checkout.sessions.create.call_args_list:
            params = request.args[0]
            self.assertFalse(params["automatic_tax"]["enabled"])
            self.assertNotIn("tax_code", params["line_items"][0]["price_data"]["product_data"])
            self.assertEqual(params["line_items"][0]["price_data"]["unit_amount"], 19900)


if __name__ == "__main__":
    unittest.main()
