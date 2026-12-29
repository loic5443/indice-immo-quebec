"""Deterministic, session-only preparation of evidence packages.

No network, database, AI, legal decision, form filling, electronic signature, or
submission. The authoritative requirements are supplied and checked by a human.
"""
from dataclasses import asdict, dataclass
from datetime import date
from hashlib import sha256
from importlib import import_module
from io import BytesIO
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import time
from unicodedata import normalize, category
from zipfile import BadZipFile, ZIP_DEFLATED, ZipFile
from defusedxml import ElementTree

MAX_FILES = 20
MAX_FILE_BYTES = 16 * 1024 * 1024  # PDF only
MAX_OTHER_FILE_BYTES = 8 * 1024 * 1024
MAX_TOTAL_BYTES = 30 * 1024 * 1024
MAX_REQUIREMENTS = 30
ALLOWED_TYPES = ("pdf", "png", "jpg", "jpeg", "docx", "xlsx", "txt", "csv")
_KEY = re.compile(r"^[A-Za-z0-9_-]{1,50}$")
_SOURCE_SEPARATOR = " :: "


@dataclass(frozen=True)
class Requirement:
    key: str
    label: str
    kind: str
    source_ref: str
    required: bool = True
    description: str = ""
    validity_date_required: bool = False
    signature_required: bool = False
    reference_only: bool = False
    required_valid_on: date | None = None


@dataclass(frozen=True)
class Evidence:
    requirement_key: str
    value: str = ""
    file_name: str = ""
    signed_confirmed: bool = False
    expires_on: date | None = None
    reviewed: bool = False


@dataclass(frozen=True)
class SourceDocument:
    name: str
    content: bytes


@dataclass(frozen=True)
class CheckItem:
    key: str
    label: str
    status: str
    message: str


@dataclass(frozen=True)
class CheckResult:
    ready: bool
    items: tuple[CheckItem, ...]
    blockers: tuple[str, ...]


def _date(value):
    # date not datetime; callers use the actual local calendar day.
    return type(value) is date


def file_size_limit(name):
    """Larger originals only for PDF; other types retain the existing cap."""
    return MAX_FILE_BYTES if isinstance(name, str) and name.lower().endswith(".pdf") else MAX_OTHER_FILE_BYTES


def _safe_name(name):
    if not isinstance(name, str) or not 1 <= len(name) <= 120:
        return False
    # Preserve the original name exactly in the ZIP, or reject it; never
    # silently rename filenames that may be prescribed by an authority.
    if name != name.strip() or name.startswith(".") or name.endswith("."):
        return False
    if any(c in name for c in '/\\:*?"<>|') or any(category(c).startswith("C") for c in name):
        return False
    if name.split(".")[0].rstrip(" ").upper() in (
        {"CON", "PRN", "AUX", "NUL"} | {f"{prefix}{n}" for prefix in ("COM", "LPT") for n in range(1, 10)}
    ):
        return False
    return "." in name and name.rsplit(".", 1)[1].lower() in ALLOWED_TYPES


def _ooxml_valid(data, ext):
    """Read only ZIP metadata, never extract member contents or follow links."""
    try:
        with ZipFile(BytesIO(data)) as z:
            infos = z.infolist()
            if not infos or len(infos) > 300:
                return False
            if sum(i.file_size for i in infos) > 40 * 1024 * 1024:
                return False
            names = {i.filename for i in infos}
            if len(names) != len(infos):
                return False
            for i in infos:
                path = i.filename.replace("\\", "/")
                if (path.startswith("/") or ".." in path.split("/") or ":" in path or
                        i.flag_bits & 1 or i.file_size > max(1024 * 1024, i.compress_size * 200) or
                        "vbaproject" in path.lower() or "activex/" in path.lower() or
                        "embeddings/" in path.lower() or "externallinks/" in path.lower() or
                        (i.external_attr >> 16) & 0o170000 == 0o120000):
                    return False
            required = "word/document.xml" if ext == "docx" else "xl/workbook.xml"
            if "[Content_Types].xml" not in names or required not in names:
                return False
            # Bounded by the metadata limits above. Read for ZIP CRC/truncation
            # only; never parse XML or execute any content.
            if z.testzip() is not None:
                return False
            # Parse bounded textual metadata to reject malformed XML, external
            # relationship targets, declarations and unsafe object types.
            root_expected = {"[Content_Types].xml": "Types", "word/document.xml": "document", "xl/workbook.xml": "workbook"}
            for i in infos:
                if i.filename.rsplit(".", 1)[-1].lower() in {"exe", "dll", "msi", "js", "vbs", "ps1", "bat", "cmd", "scr", "jar"}:
                    return False
                if i.filename.endswith((".xml", ".rels")):
                    if i.file_size > 4 * 1024 * 1024:
                        return False
                    raw = z.read(i).decode("utf-8-sig")
                    if "<!DOCTYPE" in raw.upper() or "<!ENTITY" in raw.upper():
                        return False
                    root = ElementTree.fromstring(raw)
                    if i.filename in root_expected and root.tag.rsplit("}", 1)[-1] != root_expected[i.filename]:
                        return False
                    if any(n.attrib.get("TargetMode", "").casefold() == "external" for n in root.iter()):
                        return False
            return True
    except (BadZipFile, RuntimeError, OSError, ValueError, NotImplementedError, EOFError, UnicodeError, ElementTree.ParseError):
        return False


# The parser runs in a separate memory/CPU-limited worker. Many PDFs store
# action dictionaries in compressed object streams, invisible to raw-byte
# scans. Traverse reachable dictionaries (not decoded page content) in that
# worker, following indirect references only once; fail closed on broken or
# excessively complex object graphs. Empty additional-action dictionaries in
# otherwise static AcroForms are not active actions.
_PDF_ACTIVE_NAMES = frozenset((
    "/JavaScript", "/JS", "/Launch", "/EmbeddedFiles", "/EmbeddedFile",
    "/RichMedia", "/XFA", "/SubmitForm", "/ImportData",
))
_PDF_MAX_OBJECT_REFERENCES = 50000
_PDF_MAX_GRAPH_ITEMS = 250000


def _pdf_graph_has_no_active_content(root):
    from pypdf.generic import ArrayObject, DictionaryObject, IndirectObject, NameObject

    stack = [root]
    indirect_seen = set()
    item_count = 0
    while stack:
        item = stack.pop()
        item_count += 1
        if item_count > _PDF_MAX_GRAPH_ITEMS:
            return False
        if isinstance(item, IndirectObject):
            identity = (item.idnum, item.generation)
            if identity in indirect_seen:
                continue
            indirect_seen.add(identity)
            if len(indirect_seen) > _PDF_MAX_OBJECT_REFERENCES:
                return False
            # Resolving an object stream exposes dictionary names but never
            # executes a script or renders a page.
            item = item.get_object()
            if item is None:
                return False
        if isinstance(item, NameObject) and item in _PDF_ACTIVE_NAMES:
            return False
        if isinstance(item, DictionaryObject):
            for key, value in item.items():
                if key in _PDF_ACTIVE_NAMES:
                    return False
                if key in ("/AA", "/OpenAction"):
                    # Empty /AA dictionaries are used by inert form widgets.
                    # Anything else is unsupported automatic/extra behavior.
                    action = value.get_object()
                    if key != "/AA" or not isinstance(action, DictionaryObject) or len(action):
                        return False
                if len(stack) >= _PDF_MAX_GRAPH_ITEMS:
                    return False
                stack.append(value)
        elif isinstance(item, ArrayObject):
            if len(stack) + len(item) > _PDF_MAX_GRAPH_ITEMS:
                return False
            stack.extend(item)
    return True


def _valid_pdf(data):
    # Conservatively reject active-content object names (including escaped
    # names). Parsing is read-only; never render, evaluate or extract scripts.
    names = re.sub(rb"#([0-9a-fA-F]{2})", lambda m: bytes([int(m.group(1), 16)]), data)
    if re.search(rb"/(?:JavaScript|JS|Launch|EmbeddedFiles|RichMedia|XFA|SubmitForm|ImportData)\b", names):
        return False
    try:
        from pypdf import PdfReader
        reader = PdfReader(BytesIO(data), strict=True)
        if reader.is_encrypted or not 1 <= len(reader.pages) <= 200:
            return False
        root = reader.trailer["/Root"]
        if any(k in root for k in ("/OpenAction", "/AA")):
            return False
        if "/AcroForm" in root and "/XFA" in root["/AcroForm"]:
            return False
        names = root.get("/Names")
        if names is not None and any(k in names.get_object() for k in ("/JavaScript", "/EmbeddedFiles")):
            return False
        return _pdf_graph_has_no_active_content(root)
    except Exception:
        return False


def _valid_image(data, ext):
    try:
        from PIL import Image
        with Image.open(BytesIO(data), formats=["PNG"] if ext == "png" else ["JPEG"]) as image:
            if image.format != ("PNG" if ext == "png" else "JPEG") or image.width * image.height > 16_000_000:
                return False
            image.verify()
        with Image.open(BytesIO(data), formats=["PNG"] if ext == "png" else ["JPEG"]) as image:
            image.load()
        return True
    except Exception:
        return False


def _validate_file_content(name, data):
    """Run contents checks only inside the isolated validation worker."""
    if not _safe_name(name) or not isinstance(data, bytes) or not 1 <= len(data) <= file_size_limit(name):
        return False
    ext = name.rsplit(".", 1)[1].lower()
    if ext == "pdf":
        return data.startswith(b"%PDF-") and b"%%EOF" in data[-2048:] and _valid_pdf(data)
    if ext == "png":
        return data.startswith(b"\x89PNG\r\n\x1a\n") and data.endswith(b"IEND\xaeB`\x82") and _valid_image(data, ext)
    if ext in {"jpg", "jpeg"}:
        return data.startswith(b"\xff\xd8\xff") and data.endswith(b"\xff\xd9") and _valid_image(data, ext)
    if ext in {"docx", "xlsx"}:
        return _ooxml_valid(data, ext)
    try:
        decoded = data.decode("utf-8-sig")
        return bool(decoded.strip()) and not any(category(c).startswith("C") and c not in "\n\r\t" for c in decoded)
    except UnicodeDecodeError:
        return False


MAX_VALIDATION_SECONDS = 30
MAX_FILE_VALIDATION_SECONDS = 5


def _run_validation_worker(name, data, timeout):
    """Return True/False for checked input; None for unavailable worker."""
    allowed = {"PATH", "LANG", "LC_ALL", "LC_CTYPE", "SYSTEMROOT", "SystemRoot", "WINDIR",
               "TEMP", "TMP", "TMPDIR"}
    env = {k: v for k, v in os.environ.items() if k in allowed}
    env.update(PYTHONDONTWRITEBYTECODE="1", PYTHONUNBUFFERED="1", OMP_THREAD_LIMIT="1")
    try:
        result = subprocess.run([sys.executable, "-m", "services.official_file_validator", name],
                                cwd=Path(__file__).resolve().parents[1], env=env,
                                input=data, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                                timeout=timeout, check=False)
        return {0: True, 2: False}.get(result.returncode)
    except (subprocess.SubprocessError, OSError):
        return None


def validate_files(files, cache=None, *, lock_held=False, check_new=True):
    """Validate new exact bytes only; cache is private caller-owned metadata.

    Never trust stale results: keys bind original name and SHA-256 bytes.
    No persistent/shared cache, no untrusted parser in the app, no queued
    concurrent parser on busy servers. Transient failures are not cached.
    Call lock_held=True only from the existing isolated reader under its LOCK.
    """
    from services.document_import import LOCK
    if len(files) > MAX_FILES or sum(len(v) for v in files.values() if isinstance(v, bytes)) > MAX_TOTAL_BYTES:
        return {name: False for name in files}
    prior = {} if cache is None else dict(cache)
    now, pending, result = {}, [], {}
    for name, data in files.items():
        if not _safe_name(name) or not isinstance(data, bytes) or not 1 <= len(data) <= file_size_limit(name):
            result[name] = False
            continue
        key = (name, sha256(data).hexdigest())
        if type(prior.get(key)) is bool:
            now[key] = result[name] = prior[key]
        else:
            pending.append((name, data, key))
    acquired = bool(check_new and (lock_held or (pending and LOCK.acquire(blocking=False))))
    try:
        start = time.monotonic()
        for name, data, key in pending:
            remaining = MAX_VALIDATION_SECONDS - (time.monotonic() - start)
            checked = _run_validation_worker(name, data, min(remaining, MAX_FILE_VALIDATION_SECONDS)) if acquired and remaining >= 1 else None
            result[name] = checked is True
            if type(checked) is bool:
                now[key] = checked
    finally:
        if acquired and not lock_held:
            LOCK.release()
    if cache is not None:
        cache.clear()
        cache.update(now)
    return result


def valid_file(name, data, *, lock_held=False):
    """Conservative isolated structure checks; not antivirus or signature verification."""
    return validate_files({name: data}, lock_held=lock_held).get(name, False)


def _source_parts(ref):
    if not isinstance(ref, str):
        return "", ""
    name, sep, locator = ref.partition(_SOURCE_SEPARATOR)
    return (name, locator.strip()) if sep else ("", "")


def _text(value, maxlen):
    return isinstance(value, str) and 0 < len(value.strip()) <= maxlen and not any(
        category(c).startswith("C") and c not in "\n\r\t" for c in value
    )


def _dump(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"), default=str)


def review_token(requirements, evidence, files, *, source_names, context=None, as_of=None):
    """Fingerprint the entire current package, including source addenda and date.

    This digest is an integrity binding, NOT a signature, identity proof or
    authority approval. No token can supply the human verification by itself.
    """
    payload = {
        "requirements": [asdict(r) for r in requirements], "evidence": [asdict(e) for e in evidence],
        "files": [[name, sha256(data).hexdigest()] for name, data in sorted(files.items())],
        "source_names": sorted(source_names), "context": dict(context or {}), "as_of": as_of,
    }
    return sha256(_dump(payload).encode("utf-8")).hexdigest()


def _workflow_checks(context, requirements, as_of):
    """Enforce scope and mandatory template rows at the server boundary too."""
    if not isinstance(context, dict) or "workflow" not in context:
        return []  # generic low-level checklist only; UI always selects a real workflow
    slug = context["workflow"]
    if slug not in {"official_tender", "official_fiscal", "official_municipal"}:
        return ["Démarche inconnue ou hors périmètre."]
    try:
        module = import_module("services." + slug)
        blockers = list(module.validate_context(context, as_of=as_of))
        rows = {r.key: r for r in requirements}
        locked = {r["key"]: r for r in module.starter_requirements(context) if r.get("required_in_scope") is True}
        for key, template in locked.items():
            item = rows.get(key)
            if (item is None or item.required is not True or item.kind != template["kind"] or
                    (template.get("signature_required") is True and item.signature_required is not True) or
                    (template.get("validity_date_required") is True and item.validity_date_required is not True) or
                    item.reference_only != (key == "municipal_current_form")):
                blockers.append("Exigence verrouillée absente ou affaiblie : " + template["label"] + ".")
        # In the province-wide case-specific path the only locked rows are
        # authentication of the real form and completion of that form; they do
        # not establish the substantive local requirements for the project.
        if slug == "official_municipal":
            minimum = module.minimum_case_requirements(context)
            distinct = {(" ".join(r.label.strip().casefold().split()), r.source_ref.strip())
                        for r in requirements if r.required is True and r.key not in locked
                        and not r.reference_only and _text(r.label, 180) and all(_source_parts(r.source_ref))}
            if not minimum or len(distinct) < minimum:
                blockers.append(f"Ajoutez les exigences obligatoires distinctes supplémentaires de la source municipale ({len(distinct)}/{minimum or '?'}).")
        return blockers
    except (TypeError, ValueError, AttributeError, ImportError, KeyError):
        return ["Contexte ou exigences de la démarche non vérifiables."]


def evaluate(requirements, evidence, files, current_verified, as_of, *, source_names,
             context=None, context_blockers=(), validation_cache=None, check_new_files=True):
    """Fail closed: complete, valid, reviewed mandatory items with exact provenance.

    Signature/legibility/currency authenticity checks are human declarations.
    'Verified' cannot be a bare boolean; it must bind to the present inputs.
    """
    rqs, evs, sources = tuple(requirements), tuple(evidence), tuple(source_names)
    blockers, items = list(context_blockers), []
    if not _date(as_of):
        return CheckResult(False, (), ("Date de contrôle indisponible.",))
    blockers.extend(_workflow_checks(context, rqs, as_of))
    if not 1 <= len(rqs) <= MAX_REQUIREMENTS or not any(r.required for r in rqs):
        blockers.append("Ajoutez au moins une exigence obligatoire de votre vrai dossier.")
    if len({r.key for r in rqs}) != len(rqs):
        blockers.append("Les identifiants des exigences doivent être uniques.")
    if len({e.requirement_key for e in evs}) != len(evs):
        blockers.append("Une exigence ne peut avoir plusieurs validations concurrentes.")
    if not sources or len(set(sources)) != len(sources) or not set(sources) <= set(files):
        blockers.append("Joignez les documents officiels actuels et leurs addendas, le cas échéant.")
    if len(files) > MAX_FILES or any(not isinstance(v, bytes) for v in files.values()) or sum(
        len(v) for v in files.values() if isinstance(v, bytes)
    ) > MAX_TOTAL_BYTES:
        blockers.append("Nombre ou taille totale des fichiers au-delà des limites.")
    if len({normalize("NFC", n).casefold() for n in files if isinstance(n, str)}) != len(files):
        blockers.append("Deux fichiers ont des noms identiques ou ambigus.")
    valid = validate_files(files, validation_cache, check_new=check_new_files)
    if not all(valid.values()):
        blockers.append("Au moins un fichier a un format, un nom ou une structure invalide, ou sa vérification a été interrompue. Réessayez si le service est occupé.")
        # The names stay within the private session. Pinpoint safe filenames
        # so the user can replace the correct refused source or response.
        for name, accepted in valid.items():
            if not accepted and _safe_name(name):
                blockers.append(f"Fichier à vérifier : {name}. PDF dynamique, actif, malformé ou trop complexe, format non pris en charge, ou contrôle interrompu.")
    evmap = {e.requirement_key: e for e in evs}
    references = set()
    for r in rqs:
        e = evmap.get(r.key)
        def item(status, message, block=True):
            items.append(CheckItem(r.key, r.label, status, message))
            if block:
                blockers.append(f"{r.label}: {message}")
        source_name, locator = _source_parts(r.source_ref)
        if (not isinstance(r.key, str) or not _KEY.fullmatch(r.key) or
                not _text(r.label, 180) or r.kind not in {"file", "value"} or
                not isinstance(r.required, bool) or not isinstance(r.validity_date_required, bool) or
                not isinstance(r.signature_required, bool) or not isinstance(r.reference_only, bool) or
                (r.required_valid_on is not None and (not _date(r.required_valid_on) or not r.validity_date_required)) or
                not isinstance(r.description, str) or len(r.description) > 800 or
                not _text(locator, 250) or source_name not in sources or not valid.get(source_name)):
            item("source_invalide", "Référence officielle exacte ou exigence invalide.")
            continue
        if r.kind == "value" and (r.signature_required or r.validity_date_required or r.reference_only):
            item("invalide", "Une exigence de signature ou de validité doit pointer vers une pièce.")
            continue
        if e and e.file_name:
            references.add(e.file_name)
        supplied = e is not None and bool(e.file_name if r.kind == "file" else isinstance(e.value, str) and e.value.strip())
        if not supplied:
            item("manquant" if r.required else "facultatif_non_fourni",
                 "Pièce ou valeur manquante." if r.required else "Facultatif non fourni.", r.required)
            continue
        if r.kind == "file":
            if (e.file_name in sources) != r.reference_only or not valid.get(e.file_name) or e.value:
                item("invalide", "Pièce invalide ou confondue avec une instruction officielle.")
                continue
            if r.reference_only and e.file_name != source_name:
                item("invalide", "La référence utilisée doit être le fichier officiel correspondant.")
                continue
        elif e.file_name or not _text(e.value, 1500):
            item("invalide", "Valeur absente, illisible ou au-delà de la limite.")
            continue
        if e.expires_on is not None and not _date(e.expires_on):
            item("invalide", "Date de validité invalide.")
            continue
        if r.validity_date_required and e.expires_on is None:
            item("validite_inconnue", "Indiquez la date d’expiration officielle de cette pièce.")
            continue
        if e.expires_on is not None and e.expires_on < max(as_of, r.required_valid_on or as_of):
            item("expire", "La pièce est expirée à la date de contrôle ou à la date de validité exigée.")
            continue
        if r.signature_required and e.signed_confirmed is not True:
            item("non_signe", "Signature requise non confirmée sur la pièce.")
            continue
        if e.reviewed is not True:
            item("a_verifier", "Vérifiez lisibilité, contenu, exactitude et conformité aux instructions.")
            continue
        item("verifie", "Contrôles automatisés limités et déclaration de vérification humaine.", False)
    if not any(not r.reference_only and r.required for r in rqs):
        blockers.append("Ajoutez au moins une exigence obligatoire à fournir dans la réponse.")
    if set(evmap) - {r.key for r in rqs}:
        blockers.append("Une validation ne correspond à aucune exigence.")
    if not (set(files) - set(sources)):
        blockers.append("Ce parcours produit une archive de pièces : joignez au moins un fichier de réponse réel. Les champs seuls ne remplacent pas le formulaire officiel.")
    if set(files) - set(sources) - references:
        blockers.append("Associez chaque pièce de réponse à une exigence pour éviter les envois inutiles.")
    token = None
    if all(valid.values()) and len(files) <= MAX_FILES:
        try:
            token = review_token(rqs, evs, files, source_names=sources, context=context, as_of=as_of)
        except (TypeError, ValueError, AttributeError):
            pass
    if not token or current_verified != token:
        blockers.append("Confirmez les exigences, la version officielle actuelle et tous les addendas après chaque changement.")
    blockers = list(dict.fromkeys(blockers))
    return CheckResult(not blockers, tuple(items), tuple(blockers))


def _manifest(requirements, evidence, files, source_names, context, as_of, result):
    return {
        "format": "Cenlio-controle-interne-v1",
        "statut": "Prêt à déposer selon vos vérifications" if result.ready else "Brouillon incomplet",
        "avertissement": "Contrôle interne. Pas une décision de l'autorité, pas un dépôt. Respectez les formats et canaux imposés.",
        "date_controle": as_of.isoformat(),
        "contexte": dict(context or {}),
        "sources_non_jointes": [{"nom": name, "sha256": sha256(files[name]).hexdigest()} for name in sorted(source_names)],
        "exigences": [asdict(r) for r in requirements],
        "verifications_declarees": [asdict(e) for e in evidence],
        "controles": [asdict(i) for i in result.items],
        "blocages": list(result.blockers),
        "pieces": [{"nom": n, "sha256": sha256(files[n]).hexdigest()} for n in sorted(set(files) - set(source_names))],
    }


def export_package(requirements, evidence, files, current_verified, as_of, *, source_names,
                   context=None, context_blockers=(), validation_cache=None):
    """Preserve exact evidence originals; instructions are private references, not submitted."""
    result = evaluate(requirements, evidence, files, current_verified, as_of,
                      source_names=source_names, context=context, context_blockers=context_blockers,
                      validation_cache=validation_cache)
    if not result.ready:
        raise ValueError("Dossier non prêt : aucun paquet de dépôt ne peut être produit.")
    doc = _manifest(requirements, evidence, files, source_names, context, as_of, result)
    report = ["CENLIO — CONTRÔLE INTERNE", doc["statut"], doc["avertissement"],
              f"Date de contrôle: {as_of.isoformat()}", "",
              "Les seuls fichiers à examiner pour le dépôt sont dans pieces-a-verifier-pour-depot/.",
              "Ne transmettez pas ce ZIP entier, ni ce dossier interne, sauf instruction officielle explicite.",
              "Les documents de référence officiels ne sont pas inclus; conservez vos originaux.",
              "", "LISTE DE CONTRÔLE"]
    # A short human-readable context summary makes the control report useful
    # without opening the JSON. Exact values remain bound by the review digest.
    summary_fields = {
        "official_tender": (("subject", "Objet et domaine"), ("issuer", "Organisme"), ("notice_id", "Référence de l’avis"), ("deadline_date", "Date limite"), ("deadline_time", "Heure limite (Québec)"), ("submission_method", "Canal de dépôt")),
        "official_fiscal": (("request_subject", "Nature de la demande"), ("authority", "Autorité"), ("procedure", "Procédure"), ("period_start", "Début de période"), ("period_end", "Fin de période"), ("deadline", "Échéance"), ("channel", "Mode de réponse")),
        "official_municipal": (("project_purpose", "Raison des travaux"), ("municipality", "Municipalité"), ("municipal_code", "Code municipal"), ("work_type", "Type de travaux et permis"), ("authority_name", "Autorité compétente"), ("form_reference", "Formulaire officiel")),
    }.get((context or {}).get("workflow"), ())
    if summary_fields:
        report[-1:] = ["CONTEXTE DU DOSSIER — déclaré et revérifié par vous"] + [
            f"{label}: {context[key]}" for key, label in summary_fields if context.get(key)
        ] + ["", "LISTE DE CONTRÔLE"]
    report += [f"{i.label} — {i.status}: {i.message}" for i in result.items]
    report += ["", "RÉFÉRENCES OFFICIELLES (nom + section)"] + [f"{r.label}: {r.source_ref}" for r in requirements]
    verified = {e.requirement_key: e for e in evidence}
    report += ["", "RÉPONSES PRÉPARÉES — à reporter si nécessaire dans le formulaire prescrit"]
    for r in requirements:
        e = verified.get(r.key)
        if e is None or r.reference_only:
            continue
        if r.kind == "file" and e.file_name:
            report.append(f"{r.label}: pièce {e.file_name}")
        elif r.kind == "value" and e.value.strip():
            report.append(f"{r.label}: {e.value}")
    report += ["", "VALIDATION HUMAINE : ni analyse antivirus, ni authentification de signature, ni approbation officielle."]
    out = BytesIO()
    with ZipFile(out, "w", compression=ZIP_DEFLATED) as z:
        for name in sorted(set(files) - set(source_names)):
            z.writestr("pieces-a-verifier-pour-depot/" + name, files[name])
        z.writestr("controle-interne/manifeste.json", json.dumps(doc, ensure_ascii=False, default=str, indent=2))
        z.writestr("controle-interne/liste-de-controle.txt", "\n".join(report) + "\n")
    return out.getvalue()
