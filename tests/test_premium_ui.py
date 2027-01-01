"""Focused presentation tests for the Premium conversion page."""

import tempfile
import unittest
from pathlib import Path

from data.database import authenticate_user, create_user, initialize_database
from components.premium import _free_estimation_limit


class PremiumUiTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.database_path = Path(self.temp.name) / "premium-ui.sqlite"
        initialize_database(self.database_path)
        created, _ = create_user("Compte bêta", "premium-ui@example.test", "motdepasse-solide", self.database_path)
        self.assertTrue(created)
        self.user = authenticate_user("premium-ui@example.test", "motdepasse-solide", self.database_path)

    def tearDown(self):
        self.temp.cleanup()

    def _app(self, authenticated: bool, plan: str = "free"):
        from streamlit.testing.v1 import AppTest

        source = f'''
import components.premium as page
page.DATABASE_PATH = r"{self.database_path}"
page.is_authenticated = lambda: {authenticated}
page.current_user = lambda: {{"id": {self.user["id"]}, "plan": "{plan}", "role": "user"}}
page.show_premium()
'''
        return AppTest.from_string(source).run(timeout=20)

    def test_guest_sees_concrete_offer_and_local_account_path(self):
        app = self._app(False)
        self.assertFalse(app.exception)
        text = " ".join(item.value for item in app.markdown) + " ".join(item.value for item in app.info) + " ".join(item.value for item in app.subheader)
        self.assertIn("Et si le taux monte ? Et si les loyers baissent ?", text)
        self.assertIn("Aucun paiement n’est demandé", text)
        self.assertIn("Créer mon espace pour être averti", [button.label for button in app.button])

    def test_professional_offer_is_primary_and_official_workflows_are_free(self):
        app = self._app(False)
        self.assertFalse(app.exception)
        self.assertEqual(app.title[0].value, "Les offres Cenlio pour votre entreprise")
        copy = " ".join(item.value for item in [*app.markdown, *app.caption, *app.subheader])
        for fragment in ("199 CAD/mois ou 1 999 CAD/an, plus taxes applicables",
                         "travaux et rénovation", "factures et reçus", "fiche fournisseur",
                         "Premier brouillon IA réussi gratuit par compte, sans carte",
                         "3 tentatives par compte et 30 pour tout le site par jour UTC, dont 10 réservées aux abonnés",
                         "Démarches officielles — accès sans abonnement", "archive ZIP",
                         "ne garantit aucune acceptation",
                         "Combien valent 4 heures de paperasse par mois?",
                         "50 CAD", "200 CAD de temps valorisé",
                         "Exemple hypothétique, pas une économie garantie",
                         "389 CAD avant taxes", "2 388 CAD"):
            self.assertIn(fragment, copy)
        self.assertNotIn("tarif annuel réservé de 999", copy)
        self.assertTrue(any(x.label.startswith("Autre offre : Premium individuel") for x in app.expander))
        app.button(key="premium_official").click().run(timeout=20)
        self.assertEqual(app.session_state["main_navigation"], "Démarches officielles")
        app.button(key="premium_try_ai").click().run(timeout=20)
        self.assertEqual(app.session_state["main_navigation"], "Dossiers IA")

    def test_professional_checkout_reuses_private_invitation_and_public_prices(self):
        from streamlit.testing.v1 import AppTest
        script = f'''
import components.premium as page
import components.transition as transition
import streamlit as st
from types import SimpleNamespace
page.DATABASE_PATH = r"{self.database_path}"
page.is_authenticated = lambda: True
page.current_user = lambda: {{"id": {self.user["id"]}, "plan": "free", "role": "user"}}
page.billing_config = lambda: SimpleNamespace(mode="test")
page.available_offer = lambda: (None,None)
transition.pilot_eligible = lambda *_: False
def fake_checkout(user_id, path, offer):
    st.session_state["chosen_offer"] = (user_id,offer)
    return "https://checkout.stripe.com/c/pay/test"
transition.create_checkout = fake_checkout
page.show_premium()
'''
        from unittest.mock import patch
        with patch("components.transition.create_checkout"), patch("components.transition.pilot_eligible"):
            app = AppTest.from_string(script).run(timeout=20)
            self.assertFalse(app.exception)
            plan = next(x for x in app.radio if x.label == "Facturation")
            self.assertEqual(plan.options, ["199 $ CA par mois", "1 999 $ CA par an"])
            self.assertTrue(app.button(key="pro_checkout").disabled)
            plan.set_value("1 999 $ CA par an").run(timeout=20)
            next(x for x in app.checkbox if "1 999 $ CA par an" in x.label).set_value(True).run(timeout=20)
            app.button(key="pro_checkout").click().run(timeout=20)
            self.assertFalse(app.exception)
            self.assertEqual(app.session_state["chosen_offer"], (self.user["id"], "professional_annual"))
            eligible = AppTest.from_string(script.replace("transition.pilot_eligible = lambda *_: False",
                                                          "transition.pilot_eligible = lambda *_: True")).run(timeout=20)
            self.assertFalse(eligible.exception)
            plan = next(x for x in eligible.radio if x.label == "Facturation")
            self.assertEqual(plan.options, ["199 $ CA par mois", "999 $ CA par an"])
            plan.set_value("999 $ CA par an").run(timeout=20)
            next(x for x in eligible.checkbox if "999 $ CA par an" in x.label).set_value(True).run(timeout=20)
            eligible.button(key="pro_checkout").click().run(timeout=20)
            self.assertEqual(eligible.session_state["chosen_offer"], (self.user["id"], "professional_annual_pilot"))


    def test_premium_beta_account_sees_its_current_access(self):
        app = self._app(True, "premium")
        self.assertFalse(app.exception)
        self.assertTrue(any("accès Premium bêta est actif" in item.value for item in app.success))
        self.assertIn("Enregistrer mon choix", [button.label for button in app.button])

    def test_preparation_column_does_not_claim_a_ready_feature(self):
        app = self._app(False)
        panel = next(item for item in app.expander if item.label.startswith("En préparation"))
        preparation = "\n".join(item.value for item in panel.markdown)
        self.assertNotIn("data-pill real'>Disponible</span>", preparation)
        self.assertEqual(preparation.count("Bientôt disponible"), 2)

    def test_free_quota_copy_matches_the_current_beta_setting(self):
        beta_title, beta_table = _free_estimation_limit(False)
        enforced_title, enforced_table = _free_estimation_limit(True)
        self.assertIn("désactivé pendant la bêta", beta_title)
        self.assertIn("désactivé", beta_table)
        self.assertIn("par mois", enforced_title)
        self.assertIn("1 complète", enforced_table)


if __name__ == "__main__":
    unittest.main()
