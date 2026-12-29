"""Pilot scope, real account UI and mocked Stripe settlement contracts."""
import tempfile
import shutil
import time
import unittest
from contextlib import closing
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

from data.database import initialize_database, create_user
from repositories.sqlite_repository import SQLiteRepository
from services.billing_service import BillingError, billing_account, create_checkout, confirm_checkout, process_webhook
from services.pilot_offer_service import PILOT_METADATA, admin_summary, eligible, issue_invitation, redeem_invitation, revoke_pending
from services import transition_service
from services.dossier_ai_service import access_state
from tests.test_billing_service import ENV, signed_payload


class PrivatePilotOfferTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.path = Path(self.temp.name) / "db.sqlite"
        initialize_database(self.path)
        for role in ("admin", "prospect", "other"):
            create_user(role, f"{role}@example.test", "example-long-password", self.path)
        with closing(SQLiteRepository(self.path)._connect()) as db, db:
            db.execute("UPDATE users SET role='admin' WHERE id=1")
        self.env = patch.dict("os.environ", {"IMMORADAR_BILLING_MODE": "test"})
        self.env.start()
        self.addCleanup(self.env.stop)
        self.price = {"id": "price_pilot", "unit_amount": 99900, "currency": "cad", "livemode": False,
                      "tax_behavior": "exclusive", "recurring": {"interval": "year", "interval_count": 1}}
        self.session = {"id": "cs_pilot", "url": "https://checkout.stripe.com/test", "status": "open",
                        "mode": "subscription", "livemode": False, "client_reference_id": "2", "customer": "cus_pilot",
                        "subscription": "sub_pilot", "payment_status": "unpaid",
                        "metadata": {"cenlio_offer": "professional", "cenlio_interval": "year", "cenlio_pilot": PILOT_METADATA},
                        "line_items": {"data": [{"price": self.price, "quantity": 1}]}}
        self.subscription = {"id": "sub_pilot", "customer": "cus_pilot", "livemode": False, "status": "active",
                             "metadata": {"immoradar_user_id": "2", **self.session["metadata"]},
                             "latest_invoice": {"status": "paid", "livemode": False, "customer": "cus_pilot"},
                             "items": {"data": [{"price": self.price, "quantity": 1,
                                                  "current_period_start": int(time.time()) - 35*86400,
                                                  "current_period_end": int(time.time()) + 300*86400}]}}
        self.client = SimpleNamespace(v1=SimpleNamespace(
            customers=SimpleNamespace(create=Mock(return_value={"id": "cus_pilot"})),
            subscriptions=SimpleNamespace(list=Mock(return_value={"data": [], "has_more": False}), retrieve=Mock(return_value=self.subscription)),
            prices=SimpleNamespace(retrieve=Mock()),
            checkout=SimpleNamespace(sessions=SimpleNamespace(create=Mock(return_value=self.session), retrieve=Mock(return_value=self.session))),
        ))

    def _issue(self):
        return issue_invitation(1, "PROSPECT@example.test", self.path)

    def _redeem(self):
        self.assertTrue(redeem_invitation(2, self._issue(), self.path))

    def _checkout(self, user_id=2):
        return create_checkout(user_id, self.path, ENV, self.client, offer="professional_annual_pilot")

    def _event(self, event_id="evt_pilot"):
        payload, signature = signed_payload("invoice.paid", {"id":"in_paid","subscription":"sub_pilot"}, event_id=event_id)
        return process_webhook(payload, signature, self.path, ENV, self.client)

    def test_admin_explicit_private_code_scope_and_reissue(self):
        with self.assertRaises(PermissionError):
            issue_invitation(3, "prospect@example.test", self.path)
        old = self._issue()
        code = self._issue()
        self.assertNotEqual(old,code)
        self.assertFalse(redeem_invitation(2, old, self.path))
        self.assertFalse(redeem_invitation(3, code, self.path))
        self.assertFalse(eligible(2,self.path))
        self.assertTrue(redeem_invitation(2,code,self.path))
        self.assertTrue(eligible(2,self.path))
        self.assertFalse(eligible(3,self.path))
        self.assertFalse(redeem_invitation(3,code,self.path))
        self.assertFalse(revoke_pending(1,"prospect@example.test",self.path))
        with self.assertRaises(ValueError):
            self._issue()
        with closing(SQLiteRepository(self.path)._connect()) as db:
            row=db.execute("SELECT code_hash, user_id FROM professional_pilot_grants").fetchone()
            self.assertIsNone(row["code_hash"])
            self.assertEqual(row["user_id"],2)

    def test_max_ten_grants_counts_redeemed_and_pending_and_revoke(self):
        self._redeem()
        for index in range(9):
            issue_invitation(1,f"lead{index}@example.test",self.path)
        self.assertEqual(admin_summary(1,self.path),{"pending":9,"redeemed":1})
        with self.assertRaisesRegex(ValueError,"dix"):
            issue_invitation(1,"lead9@example.test",self.path)
        # Reissuing an existing pending invitation cannot exceed the cap.
        issue_invitation(1,"lead3@example.test",self.path)
        self.assertEqual(admin_summary(1,self.path),{"pending":9,"redeemed":1})
        self.assertTrue(revoke_pending(1,"lead3@example.test",self.path))
        self.assertEqual(admin_summary(1,self.path),{"pending":8,"redeemed":1})
        issue_invitation(1,"lead9@example.test",self.path)
        self.assertEqual(admin_summary(1,self.path),{"pending":9,"redeemed":1})
        with self.assertRaises(ValueError):
            issue_invitation(1,"lead10@example.test",self.path)

    def test_unredeemed_and_wrong_account_rejected_before_stripe(self):
        self._issue()
        with self.assertRaises(BillingError): self._checkout()
        self.assertTrue(redeem_invitation(2,self._issue(),self.path))
        with self.assertRaises(BillingError): self._checkout(3)
        self.client.v1.customers.create.assert_not_called()
        self.client.v1.checkout.sessions.create.assert_not_called()

    def test_exact_price_grant_webhook_paid_rights_and_monthly_quota(self):
        self._redeem()
        self.assertTrue(self._checkout().startswith("https://checkout.stripe.com/"))
        self.assertEqual(self._checkout(),self.session["url"])
        self.client.v1.checkout.sessions.create.assert_called_once()
        payload=self.client.v1.checkout.sessions.create.call_args.args[0]
        price_data=payload["line_items"][0]["price_data"]
        self.assertEqual(price_data["unit_amount"],99900)
        self.assertEqual(price_data["currency"],"cad")
        self.assertEqual(price_data["recurring"],{"interval":"year"})
        self.assertEqual(price_data["tax_behavior"],"exclusive")
        self.assertEqual(payload["subscription_data"]["metadata"]["cenlio_pilot"],PILOT_METADATA)
        self.assertEqual(payload["client_reference_id"],"2")
        self.assertNotIn("allow_promotion_codes",payload)
        self.assertFalse(confirm_checkout(2,self.session["id"],self.path,ENV,self.client))
        self.assertEqual(access_state(2,self.path),"trial")
        self.session.update(status="complete",payment_status="paid")
        self.assertTrue(confirm_checkout(2,self.session["id"],self.path,ENV,self.client))
        self.assertEqual(self._event(),"processed")
        self.assertEqual(self._event(),"duplicate")
        self.assertEqual(billing_account(2,self.path)["purchased_offer"],"professional")
        self.assertEqual(access_state(2,self.path),"paid")
        self.assertEqual(transition_service.allowance(2,self.path),5)
        # Annual subscriber receives a fresh monthly quota like the public annual tier.
        with closing(SQLiteRepository(self.path)._connect()) as db:
            account=transition_service._access(db,2,int(time.time()))
        self.assertGreater(account["period_start"],self.subscription["items"]["data"][0]["current_period_start"])
        self.subscription["latest_invoice"]["status"]="open"
        self._event("evt_unpaid")
        self.assertEqual(access_state(2,self.path),"trial")
        self.subscription["latest_invoice"]["status"]="paid"
        self._event("evt_renewal")
        self.assertEqual(access_state(2,self.path),"paid")

    def test_pilot_price_not_public_and_cannot_be_transferred(self):
        self._redeem()
        self._checkout()
        with closing(SQLiteRepository(self.path)._connect()) as db, db:
            # Another account has a separate redeemable invitation, but not the
            # original account's private Checkout price ID.
            db.execute("INSERT INTO billing_accounts(user_id,customer_id,mode) VALUES(3,'cus_other','test')")
        redeem_invitation(3,issue_invitation(1,"other@example.test",self.path),self.path)
        self.subscription["id"]="sub_other"
        self.subscription["customer"]="cus_other"
        self.subscription["latest_invoice"]["customer"]="cus_other"
        self.subscription["metadata"]["immoradar_user_id"]="3"
        self._event()
        self.assertEqual(billing_account(3,self.path)["status"],"ineligible")
        self.assertEqual(access_state(3,self.path),"trial")
        self.subscription["id"]="sub_pilot"
        self.subscription["customer"]="cus_pilot"
        self.subscription["latest_invoice"]["customer"]="cus_pilot"
        self.subscription["metadata"]["immoradar_user_id"]="2"
        self.subscription["metadata"].pop("cenlio_pilot")
        self._event("evt_public_attempt")
        self.assertEqual(billing_account(2,self.path)["status"],"ineligible")

    def test_reject_wrong_tax_currency_price_amount_or_quantity(self):
        self._redeem()
        for field, bad in (("tax_behavior","inclusive"),("currency","usd"),("unit_amount",199900)):
            old=self.price[field]
            self.price[field]=bad
            with self.assertRaises(BillingError): self._checkout()
            self.price[field]=old
        self._checkout()
        self.subscription["items"]["data"][0]["quantity"]=2
        self._event()
        self.assertEqual(billing_account(2,self.path)["status"],"ineligible")

    def test_ui_shows_public_price_until_code_is_redeemed(self):
        from streamlit.testing.v1 import AppTest
        script = f"from pathlib import Path\nimport components.transition as page\npage.DATABASE_PATH=Path({str(self.path)!r})\npage._billing({{'id':2}})"
        app=AppTest.from_string(script).run(timeout=30)
        self.assertEqual(list(app.exception),[])
        self.assertEqual(app.radio[0].options,["199 $ CA par mois","1 999 $ CA par an"])
        code=self._issue()
        app.text_input[0].set_value(code)
        next(button for button in app.button if button.label=="Activer mon invitation").click().run(timeout=30)
        self.assertEqual(list(app.exception),[])
        self.assertTrue(eligible(2,self.path))
        self.assertEqual(app.radio[0].options,["199 $ CA par mois","999 $ CA par an"])
        app.radio[0].set_value("999 $ CA par an").run(timeout=30)
        self.assertTrue(any("999 $ CA par an" in item.label for item in app.checkbox))
        self.assertTrue(next(button for button in app.button if button.label.startswith("Choisir Cenlio")).disabled)
        # Exercise the UI checkout entry point with an inert provider double.
        checkout_script=(
            f"from pathlib import Path\nimport streamlit as st; import components.transition as page\n"
            f"page.DATABASE_PATH=Path({str(self.path)!r})\n"
            "def fake_checkout(user_id, path, offer):\n"
            "    st.session_state['test_chosen_offer'] = (user_id, offer)\n"
            "    return 'https://checkout.stripe.com/test'\n"
            "page.create_checkout = fake_checkout\npage._billing({'id':2})"
        )
        with patch("components.transition.create_checkout"):
            app=AppTest.from_string(checkout_script).run(timeout=30)
            self.assertEqual(list(app.exception),[])
            app.radio[0].set_value("999 $ CA par an").run(timeout=30)
            next(item for item in app.checkbox if '999 $ CA par an' in item.label).set_value(True).run(timeout=30)
            next(button for button in app.button if button.label.startswith("Choisir Cenlio")).click().run(timeout=30)
            self.assertEqual(list(app.exception),[])
            self.assertEqual(app.session_state['test_chosen_offer'],(2,"professional_annual_pilot"))

    def test_main_dossiers_ai_entry_uses_the_same_pilot_account_database(self):
        from streamlit.testing.v1 import AppTest
        self._redeem()
        script = (f"from pathlib import Path\nfrom components.dossier_workflow import show_workspace\n"
                  f"show_workspace(Path({str(self.path)!r}),{{'id':2}},True,True,lambda:None)")
        app=AppTest.from_string(script).run(timeout=30)
        self.assertEqual(list(app.exception),[])
        plan=next(widget for widget in app.radio if widget.label=="Facturation")
        self.assertEqual(plan.options,["199 $ CA par mois","999 $ CA par an"])

    def test_migration_preserves_existing_deployed_account_records(self):
        from migrations import runner
        old=Path(self.temp.name)/"old_migrations"
        old.mkdir()
        for file in runner.MIGRATIONS_DIRECTORY.glob("*.sql"):
            if file.name < "0043":
                shutil.copy(file,old/file.name)
        deployed_db=Path(self.temp.name)/"deployed.sqlite"
        with patch.object(runner,"MIGRATIONS_DIRECTORY",old):
            self.assertEqual(initialize_database(deployed_db)[-1],"0042")
        create_user("Existing","existing@example.test","test-long-password",deployed_db)
        with closing(SQLiteRepository(deployed_db)._connect()) as db,db:
            db.execute("INSERT INTO billing_accounts(user_id,customer_id,mode,status) VALUES(1,'cus_old','test','active')")
        self.assertEqual(runner.apply_migrations(deployed_db),["0043","0044"])
        self.assertEqual(runner.apply_migrations(deployed_db),[])
        self.assertEqual(billing_account(1,deployed_db)["customer_id"],"cus_old")
        self.assertFalse(eligible(1,deployed_db))
