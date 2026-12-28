from dataclasses import replace
from datetime import date
from io import BytesIO
import json
import unittest
from unittest.mock import patch
from zipfile import ZipFile

from reportlab.pdfgen.canvas import Canvas

from services.official_dossiers import (
    Evidence, Requirement, evaluate, export_package, review_token, valid_file, validate_files, MAX_FILE_BYTES, MAX_OTHER_FILE_BYTES,
)
from services.official_requirements_reader import hints_from_blocks, read_source_hints
from services import official_tender, official_fiscal, official_municipal


def pdf(text="Document fictif"):
    output = BytesIO()
    c = Canvas(output, invariant=1)
    c.drawString(20, 500, text)
    c.save()
    return output.getvalue()

def large_pdf(size_mib=9, pages=1):
    from pypdf import PdfWriter
    from pypdf.generic import DecodedStreamObject, NameObject
    writer = PdfWriter()
    page = writer.add_blank_page(100, 100)
    stream = DecodedStreamObject()
    stream.set_data(b"%" + b"a" * (size_mib * 1024 * 1024) + b"\n")
    page[NameObject("/Contents")] = writer._add_object(stream)
    for _ in range(pages-1):
        writer.add_blank_page(100, 100)
    output = BytesIO()
    writer.write(output)
    return output.getvalue()


DAY = date(2026, 12, 27)
TENDER_CONTEXT = {
    "subject": "Entretien fictif des bâtiments", "issuer": "Organisme fictif", "notice_id": "FICTIF-2027",
    "notice_url": "https://www.quebec.ca/avis-fictif", "deadline_date": "2027-01-10",
    "deadline_time": "11:00", "submission_method": "PDF selon l’avis fictif", "addenda_status": "Aucun selon le cas fictif",
}
FISCAL_CONTEXT = {
    "request_subject": "Justificatifs fictifs de frais de véhicule", "authority": "ARC", "procedure": "examen de déclaration", "period_start": "2025-01-01",
    "period_end": "2025-12-31", "letter_date": "2026-12-12", "deadline": "2027-01-11",
    "channel": "portail", "verified_request": "oui", "reference_checked": "oui",
}
MUNICIPAL_CONTEXT = dict(municipality=official_municipal.MUNICIPALITY, work_type=official_municipal.WORK_TYPE,
    municipal_code="70052", authority_name="Ville de Salaberry-de-Valleyfield",
    authority_url="https://www.ville.valleyfield.qc.ca/certificat-dautorisation", form_mode="en ligne",
    form_url=official_municipal.FORM_URL, form_reference="Rénovation habitation, règlement 152-09",
    signature_needed="oui", case_requirement_count="2",
    project_purpose="Réparation fictive après infiltration", property_ref="IMMEUBLE FICTIF", scope_confirmed="oui", form_reviewed="oui", extra_confirmed="oui",
    review_date="2026-12-27", applicant_role="propriétaire", mandate_needed="non",
    resolution_needed="non", roof_quote_needed="non", traffic_plan_needed="non", road_schedule_needed="non")


def run(rqs, evs, files, sources, context=None, blockers=(), token="auto", day=DAY):
    if token == "auto":
        token = review_token(rqs, evs, files, source_names=sources, context=context, as_of=day)
    return evaluate(rqs, evs, files, token, day, source_names=sources, context=context, context_blockers=blockers)


class OfficialDossierTests(unittest.TestCase):
    def setUp(self):
        self.files = {"instructions.pdf": pdf("L'entreprise doit signer le formulaire."), "piece.pdf": pdf("Formulaire fictif complété")}
        self.sources = ["instructions.pdf"]
        self.r = Requirement("r1", "Formulaire officiel", "file", "instructions.pdf :: p. 1, sec. 2", validity_date_required=True, signature_required=True)
        self.e = Evidence("r1", file_name="piece.pdf", signed_confirmed=True, expires_on=date(2027, 1, 20), reviewed=True)

    def check(self, r=None, e=None, files=None, sources=None, token="auto"):
        return run([self.r if r is None else r], [self.e if e is None else e], self.files if files is None else files, self.sources if sources is None else sources, token=token)

    def test_hint_nonprinting_source_remains_traceable(self):
        raw = "\u0081 Joindre le formulaire fictif."
        hint = hints_from_blocks("fiche.pdf", [{"location": "p. 3", "text": raw, "ocr": False}])[0]
        self.assertTrue(hint["cleaned"])
        self.assertEqual(hint["excerpt"], "Joindre le formulaire fictif.")
        self.assertEqual(hint["source"], "fiche.pdf")
        self.assertEqual(hint["locator"], "p. 3, ligne de texte extrait 1")

    def test_large_pdf_original_preserved_and_other_limits_unchanged(self):
        original = large_pdf(15)
        self.assertGreater(len(original), MAX_OTHER_FILE_BYTES)
        self.assertLess(len(original), MAX_FILE_BYTES)
        files = dict(self.files, **{"piece.pdf": original})
        token = review_token([self.r], [self.e], files, source_names=self.sources, as_of=DAY)
        cache = {}
        self.assertTrue(evaluate([self.r], [self.e], files, token, DAY, source_names=self.sources, validation_cache=cache).ready)
        package = export_package([self.r], [self.e], files, token, DAY, source_names=self.sources, validation_cache=cache)
        with ZipFile(BytesIO(package)) as archive:
            self.assertEqual(archive.read("pieces-a-verifier-pour-depot/piece.pdf"), original)
        self.assertFalse(valid_file("other.txt", b"a" * (MAX_OTHER_FILE_BYTES+1)))
        self.assertFalse(valid_file("too-big.pdf", b"a" * (MAX_FILE_BYTES+1)))
        self.assertFalse(valid_file("too-many-pages.pdf", large_pdf(0,201)))
        self.assertFalse(any(validate_files({"one.pdf":original, "two.pdf":original}).values()))

    def test_resource_worker_cache_exact_bytes_and_session_only(self):
        a = {}
        b = {}
        with patch("services.official_dossiers._run_validation_worker", return_value=True) as worker:
            self.assertEqual(validate_files(self.files, a), {"instructions.pdf": True, "piece.pdf": True})
            self.assertEqual(worker.call_count, 2)
            self.assertEqual(validate_files(self.files, a), {"instructions.pdf": True, "piece.pdf": True})
            self.assertEqual(worker.call_count, 2)
            validate_files(self.files, b)
            self.assertEqual(worker.call_count, 4)
            edited = dict(self.files, **{"piece.pdf": pdf("New bytes")})
            validate_files(edited, a)
            self.assertEqual(worker.call_count, 5)
            self.assertEqual(len(a), 2)
            validate_files({"instructions.pdf": self.files["instructions.pdf"]}, a)
            self.assertEqual(len(a), 1)
        self.assertTrue(all(type(v) is bool and len(k[1]) == 64 for k, v in a.items()))

    def test_busy_and_timeout_fail_closed_and_cannot_poison_cache(self):
        from services.document_import import LOCK
        cache = {}
        self.assertTrue(LOCK.acquire(blocking=False))
        try:
            with patch("services.official_dossiers._run_validation_worker") as worker:
                self.assertEqual(validate_files(self.files, cache), {"instructions.pdf": False, "piece.pdf": False})
                worker.assert_not_called()
                self.assertFalse(cache)
        finally:
            LOCK.release()
        with patch("services.official_dossiers._run_validation_worker") as worker:
            self.assertFalse(any(validate_files(self.files, cache, check_new=False).values()))
            worker.assert_not_called()
        with patch("services.official_dossiers._run_validation_worker", return_value=None):
            self.assertTrue(all(not v for v in validate_files(self.files, cache).values()))
            self.assertFalse(cache)
        self.assertTrue(all(validate_files(self.files, cache).values()))

    def test_invalid_changed_evidence_cannot_export_with_prior_cache(self):
        cache = {}
        token = review_token([self.r], [self.e], self.files, source_names=self.sources, as_of=DAY)
        self.assertTrue(evaluate([self.r], [self.e], self.files, token, DAY, source_names=self.sources, validation_cache=cache).ready)
        bad = dict(self.files, **{"piece.pdf": b"not a PDF"})
        new_token = review_token([self.r], [self.e], bad, source_names=self.sources, as_of=DAY)
        self.assertFalse(evaluate([self.r], [self.e], bad, new_token, DAY, source_names=self.sources, validation_cache=cache).ready)
        with self.assertRaises(ValueError):
            export_package([self.r], [self.e], bad, new_token, DAY, source_names=self.sources, validation_cache=cache)

    def test_real_complete_tender_missing_and_signature_expiry(self):
        self.assertFalse(official_tender.validate_context(TENDER_CONTEXT, as_of=DAY))
        self.assertTrue(self.check().ready)
        for evidence, expected in [
            (replace(self.e, file_name=""), "manquant"),
            (replace(self.e, signed_confirmed=False), "non_signe"),
            (replace(self.e, expires_on=None), "validite_inconnue"),
            (replace(self.e, expires_on=date(2026,12,26)), "expire"),
            (replace(self.e, reviewed=False), "a_verifier"),
            (replace(self.e, file_name="instructions.pdf"), "invalide"),
        ]:
            result = self.check(e=evidence)
            self.assertFalse(result.ready)
            self.assertEqual(result.items[0].status, expected)

    def test_missing_mandatory_source_and_false_verification(self):
        self.assertFalse(run([], [], self.files, self.sources).ready)
        self.assertFalse(self.check(r=replace(self.r, required=False)).ready)
        self.assertFalse(self.check(r=replace(self.r, source_ref="Site officiel, vague")).ready)
        self.assertFalse(self.check(r=replace(self.r, source_ref="instructions.pdf :: ")).ready)
        self.assertFalse(self.check(sources=[]).ready)
        self.assertFalse(self.check(token=True).ready)
        self.assertFalse(self.check(token=None).ready)

    def test_changed_addendum_and_same_filename_change_invalidate_token(self):
        token = review_token([self.r], [self.e], self.files, source_names=self.sources, context=TENDER_CONTEXT, as_of=DAY)
        self.assertTrue(run([self.r], [self.e], self.files, self.sources, TENDER_CONTEXT, token=token).ready)
        files = dict(self.files, **{"addenda-2.pdf": pdf("Nouveau formulaire obligatoire")})
        self.assertFalse(run([self.r], [self.e], files, [*self.sources,"addenda-2.pdf"], TENDER_CONTEXT, token=token).ready)
        files = dict(self.files, **{"piece.pdf": pdf("Nouvelle version fictive non vérifiée")})
        self.assertFalse(run([self.r], [self.e], files, self.sources, TENDER_CONTEXT, token=token).ready)
        self.assertFalse(run([self.r], [self.e], self.files, self.sources, dict(TENDER_CONTEXT, addenda_status="Addenda modifié"), token=token).ready)
        self.assertFalse(run([self.r], [self.e], self.files, self.sources, TENDER_CONTEXT, token=token, day=date(2026,12,28)).ready)

    def test_pdf_compressed_actions_refused_but_inert_widgets_preserved(self):
        # A PDF 1.5 object stream hides embedded action names from a raw-byte
        # scan. This mimics the field-level JavaScript in real fillable forms.
        # Synthetic fixture only; no script is run or interpreted.
        import zlib
        import struct

        def compressed_pdf(action, annotation):
            body = bytearray(b"%PDF-1.5\n%\xe2\xe3\xcf\xd3\n")
            offsets = {}
            def add(number, value):
                offsets[number] = len(body)
                body.extend(str(number).encode() + b" 0 obj\n" + value + b"\nendobj\n")
            add(1, b"<< /Type /Catalog /Pages 2 0 R >>")
            add(2, b"<< /Type /Pages /Count 1 /Kids [3 0 R] >>")
            add(3, b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 100 100] /Annots [4 0 R] >>")
            add(4, b"<< /Type /Annot /Subtype /Widget /Rect [0 0 20 20] " + annotation + b" >>")
            compressed = zlib.compress(b"5 0 " + action)
            add(6, b"<< /Type /ObjStm /N 1 /First 4 /Filter /FlateDecode /Length " + str(len(compressed)).encode() + b" >>\nstream\n" + compressed + b"\nendstream")
            offsets[7] = len(body)
            index = b"".join(struct.pack(">BIH", *entry) for entry in (
                [(0, 0, 65535)] + [
                    (2, 6, 0) if i == 5 else (1, offsets[i], 0)
                    for i in range(1, 8)
                ]
            ))
            add(7, b"<< /Type /XRef /Size 8 /Root 1 0 R /W [1 4 2] /Length " + str(len(index)).encode() + b" >>\nstream\n" + index + b"\nendstream")
            body.extend(b"startxref\n" + str(offsets[7]).encode() + b"\n%%EOF\n")
            return bytes(body)

        active = compressed_pdf(b"<< /S /JavaScript /JS () >>", b"/A 5 0 R")
        self.assertNotIn(b"/JavaScript", active)
        self.assertNotIn(b"/JS", active)
        from pypdf import PdfReader
        reader = PdfReader(BytesIO(active), strict=True)
        annot = reader.pages[0]["/Annots"][0].get_object()
        self.assertEqual(annot["/A"]["/S"], "/JavaScript")
        self.assertFalse(valid_file("dynamic.pdf", active))

        field_action = compressed_pdf(b"<< /K << /S /JavaScript /JS () >> >>", b"/AA 5 0 R")
        self.assertFalse(valid_file("dynamic-field.pdf", field_action))

        inert = compressed_pdf(b"<< >>", b"/AA 5 0 R")
        self.assertTrue(valid_file("static-widget.pdf", inert))

        # Ordinary links don't trigger scripts or automatic actions.
        link = compressed_pdf(b"<< /S /URI /URI (https://example.invalid/) >>", b"/A 5 0 R")
        self.assertTrue(valid_file("static-link.pdf", link))

        broken = compressed_pdf(b"<< >>", b"/A 8 0 R")
        self.assertFalse(valid_file("missing-object.pdf", broken))

        files = {"instructions.pdf": self.files["instructions.pdf"], "piece.pdf": active}
        result = self.check(files=files)
        self.assertFalse(result.ready)
        self.assertTrue(any("Fichier à vérifier : piece.pdf" in x for x in result.blockers))
        token = review_token([self.r], [self.e], files, source_names=self.sources, as_of=DAY)
        with self.assertRaises(ValueError):
            export_package([self.r], [self.e], files, token, DAY, source_names=self.sources)

    def test_bad_format_stops_package_even_optional_extra_and_path_traversal(self):
        cases = [b"%PDF-corrupt\n%%EOF", b"executable-data", b"", b"%PDF-/JavaScript\n%%EOF"]
        for value in cases:
            self.assertFalse(self.check(files=dict(self.files, **{"piece.pdf": value})).ready)
        self.assertFalse(valid_file("../piece.pdf", self.files["piece.pdf"]))
        self.assertFalse(valid_file("CON.pdf", self.files["piece.pdf"]))
        self.assertFalse(valid_file("piece.exe", b"data"))
        self.assertFalse(self.check(files=dict(self.files, **{"Extra.pdf":pdf()})).ready)
        self.assertFalse(self.check(files=dict(self.files, **{"PiEcE.PDF":pdf()})).ready)
        self.assertFalse(self.check(files=dict(self.files, **{"piece.pdf":b"a"*(MAX_FILE_BYTES+1)})).ready)

    def test_archive_exact_original_and_internal_manifest(self):
        token = review_token([self.r], [self.e], self.files, source_names=self.sources, as_of=DAY)
        result = export_package([self.r], [self.e], self.files, token, DAY, source_names=self.sources)
        with ZipFile(BytesIO(result)) as z:
            names = z.namelist()
            self.assertEqual(set(names), {"pieces-a-verifier-pour-depot/piece.pdf", "controle-interne/manifeste.json", "controle-interne/liste-de-controle.txt"})
            self.assertEqual(z.read("pieces-a-verifier-pour-depot/piece.pdf"), self.files["piece.pdf"])
            manifest = json.loads(z.read("controle-interne/manifeste.json"))
            self.assertEqual(manifest["exigences"][0]["source_ref"], self.r.source_ref)
            self.assertEqual(manifest["sources_non_jointes"][0]["nom"], "instructions.pdf")
            self.assertEqual(manifest["statut"], "Prêt à déposer selon vos vérifications")
        with self.assertRaises(ValueError):
            export_package([self.r], [self.e], self.files, None, DAY, source_names=self.sources)

    def test_fiscal_uses_only_real_letter_requirements(self):
        self.assertEqual(official_fiscal.starter_requirements(FISCAL_CONTEXT), [])
        self.assertEqual(official_fiscal.validate_context(FISCAL_CONTEXT, as_of=DAY), [])
        r = Requirement("facture", "Facture demandée dans la lettre fictive", "file", "instructions.pdf :: p. 1")
        e = Evidence("facture", file_name="piece.pdf", reviewed=True)
        self.assertTrue(run([r], [e], self.files, self.sources, FISCAL_CONTEXT).ready)
        self.assertFalse(run([], [], self.files, self.sources, FISCAL_CONTEXT).ready)
        self.assertFalse(run([r], [e], self.files, self.sources, FISCAL_CONTEXT, official_fiscal.validate_context(dict(FISCAL_CONTEXT, verified_request="non"), as_of=DAY)).ready)

    def test_municipal_reference_only_and_signed_form(self):
        context = dict(MUNICIPAL_CONTEXT, workflow="official_municipal", applicant_role="mandataire", mandate_needed="oui", traffic_plan_needed="oui")
        self.assertEqual(official_municipal.validate_context(context, as_of=DAY), [])
        rqs, evs, files = [], [], {"instructions.pdf": pdf("Instructions municipales fictives")}
        for row in official_municipal.starter_requirements(context):
            key = row["key"]
            reference_only = key == "municipal_current_form"
            r = Requirement(key, row["label"], row["kind"], "instructions.pdf :: p. 1", signature_required=row.get("signature_required",False), reference_only=reference_only)
            if r.kind == "file":
                name = "instructions.pdf" if reference_only else key + ".pdf"
                if not reference_only:
                    files[name] = pdf("Pièce fictive")
                e = Evidence(key, file_name=name, signed_confirmed=True, reviewed=True)
            else:
                e = Evidence(key, value="Réponse fictive", reviewed=True)
            rqs.append(r)
            evs.append(e)
        self.assertFalse(run(rqs, evs, files, ["instructions.pdf"], context).ready)
        for index in (1,2):
            key = f"actual_{index}"
            rqs.append(Requirement(key, f"Autre critère fictif {index}", "value", f"instructions.pdf :: p. {index+1}"))
            evs.append(Evidence(key, value="Réponse fictive", reviewed=True))
        self.assertTrue(run(rqs, evs, files, ["instructions.pdf"], context).ready)
        bad = [replace(e,signed_confirmed=False) if e.requirement_key == "municipal_completed_form" else e for e in evs]
        self.assertFalse(run(rqs, bad, files, ["instructions.pdf"], context).ready)
        self.assertTrue(any(r.key=="municipal_signed_mandate" for r in rqs))
        self.assertTrue(any(r.key=="municipal_traffic_plan" for r in rqs))

    def test_tender_deadline_context_and_no_universal_requirements(self):
        self.assertFalse(any(r.get("required_in_scope") for r in official_tender.starter_requirements({})))
        self.assertTrue(official_tender.validate_context(dict(TENDER_CONTEXT, deadline_date="2026-12-26"), as_of=DAY))
        self.assertTrue(official_tender.validate_context(dict(TENDER_CONTEXT, deadline_time="99:99"), as_of=DAY))
        self.assertTrue(official_tender.validate_context(dict(TENDER_CONTEXT, addenda_status=""), as_of=DAY))
        self.assertTrue(official_tender.validate_context(dict(TENDER_CONTEXT, notice_url="javascript:alert(1)"), as_of=DAY))

    def test_literal_text_hints_no_exhaustiveness_no_auto_requirements(self):
        hints = hints_from_blocks("instructions.pdf", [
            {"location":"p. 4","text":"Le soumissionnaire doit joindre une attestation.\nThe bidder must include the signed form.\nSimple note.", "ocr":False},
            {"location":"p. 5","text":"Fournir une pièce.", "ocr":True},
        ])
        self.assertEqual(len(hints),2)
        self.assertEqual(hints[0]["excerpt"], "Le soumissionnaire doit joindre une attestation.")
        self.assertEqual(hints[0]["locator"],"p. 4, ligne de texte extrait 1")
        self.assertEqual(hints[1]["kind_hint"],"file")
        self.assertFalse(run([], [], self.files, self.sources).ready)

    def test_validity_required_on_official_specific_date(self):
        r = replace(self.r, required_valid_on=date(2027, 2, 1))
        self.assertFalse(self.check(r=r).ready)
        self.assertEqual(self.check(r=r).items[0].status, "expire")

    def test_actual_workflow_backend_validates_scope_even_if_ui_omits_blockers(self):
        ctx = dict(TENDER_CONTEXT, workflow="official_tender", deadline_date="2026-12-01")
        self.assertFalse(run([self.r], [self.e], self.files, self.sources, ctx).ready)
        ctx = dict(FISCAL_CONTEXT, workflow="official_fiscal", verified_request="non")
        self.assertFalse(run([self.r], [self.e], self.files, self.sources, ctx).ready)
        ctx = dict(MUNICIPAL_CONTEXT, workflow="official_municipal")
        self.assertFalse(run([self.r], [self.e], self.files, self.sources, ctx).ready)
        self.assertFalse(run([self.r], [self.e], self.files, self.sources, {"workflow":"unknown"}).ready)
        # A metadata-only manifest never substitutes for an actual response file.
        row = Requirement("v","Valeur","value","instructions.pdf :: p. 2")
        self.assertFalse(run([row],[Evidence("v",value="Valeur fictive",reviewed=True)],{"instructions.pdf":self.files["instructions.pdf"]},self.sources).ready)

    def test_docx_safe_container_and_literal_read(self):
        def docx(extra=False):
            buf=BytesIO()
            with ZipFile(buf,"w") as z:
                z.writestr("[Content_Types].xml",'<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types"/>')
                z.writestr("word/document.xml",'<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"><w:body><w:p><w:r><w:t>La société doit joindre le formulaire.</w:t></w:r></w:p></w:body></w:document>')
                if extra:
                    z.writestr("word/_rels/document.xml.rels",'<Relationships><Relationship TargetMode="External" Target="https://example.invalid/"/></Relationships>')
            return buf.getvalue()
        real=docx()
        self.assertTrue(valid_file("instructions.docx", real))
        self.assertFalse(valid_file("instructions.docx", docx(extra=True)))
        res=read_source_hints({"instructions.docx":real},["instructions.docx"])
        self.assertEqual(len(res["hints"]),1,res["warnings"])
        self.assertEqual(res["hints"][0]["locator"],"paragraphe 1")
        self.assertEqual(res["hints"][0]["excerpt"],"La société doit joindre le formulaire.")

    def test_actual_local_reader_and_partial_warning(self):
        f = {"demande.txt": "Veuillez joindre la facture.\nThe bidder must submit a signed form.\nTexte libre.".encode()}
        result = read_source_hints(f, ["demande.txt"])
        self.assertEqual(len(result["hints"]), 2, result["warnings"])
        self.assertEqual(result["hints"][0]["locator"],"ligne 1")
        self.assertIn("partielles", result["warnings"][0])
        result = read_source_hints({"scan.png": b"invalid"}, ["scan.png"])
        self.assertEqual(result["hints"], [])
        self.assertTrue(any("vérification manuelle" in line for line in result["warnings"]))
