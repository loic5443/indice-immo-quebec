from datetime import date
import unittest

from services.official_fiscal import starter_requirements, validate_context, workflow_info


class OfficialFiscalTests(unittest.TestCase):
    def setUp(self):
        self.today = date(2026, 12, 27)
        self.context = {
            "request_subject": "Justificatifs fictifs de frais de véhicule", "authority": "ARC", "procedure": "examen de déclaration",
            "period_start": "2025-01-01", "period_end": "2025-12-31",
            "letter_date": "2026-12-12", "deadline": "2027-01-11",
            "channel": "portail", "verified_request": "oui",
            "reference_checked": "oui",
        }

    def errors(self, **updates):
        return validate_context({**self.context, **updates}, as_of=self.today)

    def test_arc_and_rq_narrow_scope(self):
        self.assertEqual(self.errors(), [])
        self.assertEqual(self.errors(authority="Revenu Québec", procedure="demande de pièces"), [])
        self.assertTrue(self.errors(authority="ARC", procedure="déclaration T1"))
        self.assertTrue(self.errors(authority="Revenu Québec", procedure="examen de déclaration"))
        self.assertTrue(self.errors(authority="ARC et Revenu Québec"))
        self.assertTrue(self.errors(authority=""))

    def test_each_context_field_is_required(self):
        for key in self.context:
            with self.subTest(key=key):
                self.assertTrue(self.errors(**{key:""}))

    def test_date_format_and_invalid_dates(self):
        for value in ("20261227", "27/12/2026", "2026-12-99", None, 20261227):
            self.assertTrue(self.errors(deadline=value))

    def test_date_order_and_expiration(self):
        self.assertTrue(self.errors(period_end="2024-12-31"))
        self.assertTrue(self.errors(letter_date="2024-12-31"))
        self.assertTrue(self.errors(letter_date="2027-01-01"))
        self.assertTrue(self.errors(deadline="2026-12-11"))
        self.assertTrue(self.errors(deadline="2026-12-26"))
        self.assertEqual(self.errors(deadline="2026-12-27"), [])

    def test_no_silent_truthy_values(self):
        for value in (True, 1, "non", "peut-être"):
            self.assertTrue(self.errors(verified_request=value))
            self.assertTrue(self.errors(reference_checked=value))

    def test_no_external_channel_or_reference_leak(self):
        marker = "SENSITIVE-UNIQUE-MARKER"
        result = self.errors(channel=marker, reference_checked=marker)
        self.assertTrue(result)
        self.assertNotIn(marker, str(result))

    def test_request_specific_checklist_never_invented(self):
        self.assertEqual(starter_requirements(self.context), [])
        self.assertEqual(starter_requirements({}), [])
        self.assertEqual(starter_requirements(None), [])

    def test_metadata_is_static_official_and_clear(self):
        info = workflow_info()
        self.assertEqual(set(info), {"title", "guidance", "official_sources", "context_fields"})
        self.assertEqual(set(f["key"] for f in info["context_fields"]), set(self.context))
        self.assertTrue(all(x["url"].startswith(("https://www.canada.ca/", "https://www.revenuquebec.ca/")) for x in info["official_sources"]))
        self.assertIn("2026-12-27", " ".join(info["guidance"]))
        self.assertIn("ne transmet rien", " ".join(info["guidance"]))
        info["guidance"].clear()
        self.assertTrue(workflow_info()["guidance"])

    def test_malformed_input(self):
        self.assertTrue(validate_context(None))
        self.assertTrue(validate_context([]))
        self.assertTrue(validate_context({}))


if __name__ == "__main__":
    unittest.main()
