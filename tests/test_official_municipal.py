from datetime import date
import unittest

from services.official_municipal import (
    FORM_URL, MUNICIPALITY, WORK_TYPE, DIRECTORY_URL, municipal_directory, municipality_info,
    minimum_case_requirements, starter_requirements, validate_context, workflow_info,
)


class MunicipalOfficialChecklistTests(unittest.TestCase):
    def setUp(self):
        self.today = date(2026, 12, 27)
        self.context = dict(municipality=MUNICIPALITY, municipal_code="70052", work_type=WORK_TYPE,
                            authority_name="Ville de Salaberry-de-Valleyfield",
                            authority_url="https://www.ville.valleyfield.qc.ca/certificat-dautorisation",
                            form_mode="en ligne", form_url=FORM_URL, form_reference="Rénovation habitation, règlement 152-09",
                            signature_needed="oui", case_requirement_count="2",
                            project_purpose="Réparation fictive de toiture", property_ref="IMMEUBLE FICTIF", scope_confirmed="oui",
                            form_reviewed="oui", extra_confirmed="oui",
                            review_date="2026-12-27", applicant_role="propriétaire", mandate_needed="non",
                            resolution_needed="non", roof_quote_needed="non",
                            traffic_plan_needed="non", road_schedule_needed="non")

    def test_scoped_official_form_and_citations(self):
        info = workflow_info(self.context)
        self.assertTrue(any(s["url"] == FORM_URL for s in info["official_sources"]))
        keys = {f["key"] for f in info["context_fields"]}
        self.assertEqual(keys, self.context.keys())
        text = " ".join(info["guidance"])
        self.assertIn("six étapes", text)
        self.assertIn("seule la première", text)
        self.assertIn("ne décide pas", text)
        self.assertIn("signature", text)

    def test_core_requirements_locked_and_cited(self):
        rows = starter_requirements(self.context)
        self.assertEqual(len(rows), 8)
        self.assertTrue(all(row["required_in_scope"] and row["required"] and row["source_ref"] for row in rows))
        self.assertEqual(len({row["key"] for row in rows}), len(rows))
        self.assertEqual({row["key"] for row in rows if row["kind"] == "file"},
                         {"municipal_current_form", "municipal_construction_plans", "municipal_completed_form"})
        self.assertTrue(next(row for row in rows if row["key"] == "municipal_completed_form")["signature_required"])
        self.assertEqual(validate_context(self.context, self.today), [])

    def test_wrong_jurisdiction_never_eligible(self):
        for overrides in ({"municipality": "Beauharnois"}, {"municipality": "Toronto"}, {"municipality": "Montréal", "municipal_code": "23027"}, {"municipality": ""}):
            with self.subTest(overrides=overrides):
                context = dict(self.context, **overrides)
                self.assertEqual(starter_requirements(context), [])
                self.assertTrue(validate_context(context, self.today))

    def test_required_review_and_date_must_be_current(self):
        for overrides in ({"form_reviewed": "non"}, {"scope_confirmed": ""}, {"extra_confirmed": "non"},
                          {"property_ref": ""}, {"review_date": "2026-12-28"}, {"review_date": "2026-12-26"},
                          {"review_date": "incorrect"}, {"traffic_plan_needed": "?"}):
            with self.subTest(overrides=overrides):
                self.assertTrue(validate_context(dict(self.context, **overrides), self.today))
        self.assertTrue(validate_context(self.context, date(2027, 1, 27)))

    def test_confirmed_additional_requirements_become_mandatory(self):
        context = dict(self.context, mandate_needed="oui", resolution_needed="oui",
                       roof_quote_needed="oui", traffic_plan_needed="oui", road_schedule_needed="oui")
        rows = {row["key"]: row for row in starter_requirements(context)}
        self.assertEqual(len(rows), 13)
        self.assertTrue(all(rows[key]["required_in_scope"] for key in (
            "municipal_ownership_mandate", "municipal_council_resolution", "municipal_roof_quote",
            "municipal_traffic_plan", "municipal_road_schedule")))
        self.assertTrue(rows["municipal_traffic_plan"]["signature_required"])
        self.assertEqual(validate_context(context, self.today), [])

    def test_nonowner_requires_signed_mandate_regardless_of_portal_choice(self):
        context = dict(self.context, applicant_role="mandataire")
        self.assertTrue(validate_context(context, self.today))
        rows = {row["key"]: row for row in starter_requirements(context)}
        self.assertTrue(rows["municipal_signed_mandate"]["signature_required"])
        self.assertTrue(rows["municipal_signed_mandate"]["required_in_scope"])
        context["mandate_needed"] = "oui"
        self.assertEqual(validate_context(context, self.today), [])
        context["applicant_role"] = ""
        self.assertTrue(validate_context(context, self.today))

    def test_dynamic_quebec_municipalities_only_lock_actual_form_not_local_rules(self):
        for name, code, site in (
            ("Beauharnois", "70022", "https://ville.beauharnois.qc.ca/services-a-la-population/sevices-en-ligne/faire-une-demande-de-permis/construction-et-renovation"),
            ("Montréal", "66023", "https://montreal.ca/"),
            ("Québec", "23027", "https://www.ville.quebec.qc.ca/"),
        ):
            with self.subTest(name=name):
                context = dict(self.context, municipality=name, municipal_code=code,
                               work_type="Permis de rénovation résidentielle, parcours spécifique",
                               authority_name="Ville de " + name, authority_url=site,
                               form_url=site.rstrip("/")+"/formulaire-verifie-fictif",
                               form_reference="Formulaire fictif pour test, version datée", signature_needed="non")
                self.assertEqual(validate_context(context, self.today), [])
                self.assertEqual(municipality_info(context)["name"], name)
                self.assertEqual({r["key"] for r in starter_requirements(context)},
                                 {"municipal_current_form", "municipal_completed_form"})
                self.assertFalse(starter_requirements(context)[1]["signature_required"])
                self.assertEqual(minimum_case_requirements(context), 2)
                self.assertNotIn("mandate_needed", {f["key"] for f in workflow_info(context)["context_fields"]})
                context["signature_needed"] = "oui"
                self.assertTrue(starter_requirements(context)[1]["signature_required"])

    def test_dynamic_source_must_be_identified_and_current(self):
        context = dict(self.context, municipality="Beauharnois", municipal_code="70022",
                       authority_name="Ville de Beauharnois",
                       authority_url="https://ville.beauharnois.qc.ca/",
                       form_url="https://beauharnois.edemandes.com/fr/create/test-fictif",
                       form_reference="Formulaire fictif actuel, révision 2026-12-27")
        self.assertEqual(validate_context(context, self.today), [])
        for overrides in ({"authority_url": ""}, {"authority_url": "https://ville.beauharnois.qc.ca.evil.example/form"},
                          {"authority_url": "https://example.org/"}, {"authority_name": ""},
                          {"form_url": ""}, {"form_url": "https://beauharnois.edemandes.com/"},
                          {"form_url": "https://user:password@beauharnois.edemandes.com/form"},
                          {"form_reference": ""}, {"form_reviewed": "non"},
                          {"extra_confirmed": "non"}, {"case_requirement_count": "0"},
                          {"case_requirement_count": "21"}, {"signature_needed": ""},
                          {"review_date": "2026-11-01"}):
            with self.subTest(overrides=overrides):
                self.assertTrue(validate_context(dict(context, **overrides), self.today))

    def test_directory_has_all_qc_codes_and_disambiguates_duplicate_names(self):
        records = municipal_directory()
        self.assertGreaterEqual(len(records), 1280)
        self.assertTrue(all(len(code) == 5 and code.isdigit() for code in records))
        same_name = [code for code, row in records.items() if row[0] == "Bedford"]
        self.assertEqual(len(same_name), 2)
        for code in same_name:
            self.assertEqual(municipality_info({"municipality": "Bedford", "municipal_code": code})["code"], code)
        self.assertIsNone(municipality_info({"municipality": "Bedford"}))

    def test_paper_authority_with_directory_record_no_universal_signature(self):
        context = dict(self.context, municipality="Belleterre", municipal_code="85065",
                       authority_name="Municipalité compétente pour Belleterre",
                       authority_url=DIRECTORY_URL+"?field=municipalite&municipalite=85065",
                       work_type="Certificat ou permis de rénovation spécifique", form_mode="papier",
                       form_url="", form_reference="Document papier fictif pour test, version 2026-12-27",
                       signature_needed="non")
        self.assertEqual(validate_context(context, self.today), [])
        self.assertTrue(starter_requirements(context)[0]["required_in_scope"])
        self.assertFalse(starter_requirements(context)[1]["signature_required"])
        self.assertTrue(validate_context(dict(context, authority_url=DIRECTORY_URL+"?field=municipalite&municipalite=70052"), self.today))

    def test_changed_form_for_valleyfield_cannot_inherit_old_template_rules(self):
        context = dict(self.context, form_url="https://valleyfield.edemandes.com/fr/create/updated")
        self.assertEqual({r["key"] for r in starter_requirements(context)},
                         {"municipal_current_form", "municipal_completed_form"})
        self.assertTrue(validate_context(dict(context, form_reviewed="non"), self.today))
        self.assertTrue(validate_context(dict(self.context, signature_needed="non"), self.today))

    def test_invalid_context_cannot_generate_ready_checklist(self):
        for context in (None, {}, "bad", {"municipality": 123}):
            self.assertTrue(validate_context(context, self.today))
            self.assertEqual(starter_requirements(context), [])


if __name__ == "__main__":
    unittest.main()
