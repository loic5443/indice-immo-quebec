"""Québec-wide, authority-specific municipal permit packs; no submissions.

The Valleyfield form is an online wizard. We verified the public category, its
initial checklist, and property-identification step only. A user must review
the remaining case-specific steps before this pack can be marked ready.
No inference about the need for a permit, zoning or acceptance is made here.
"""
from datetime import date
import unicodedata
import json
from pathlib import Path
from functools import lru_cache
from urllib.parse import urlsplit, parse_qs

MUNICIPALITY = "Salaberry-de-Valleyfield"
WORK_TYPE = "Rénovation – habitation (réparation non mineure)"
FORM_URL = "https://valleyfield.edemandes.com/fr/create/PC/3"
GUIDE_URL = "https://www.ville.valleyfield.qc.ca/certificat-dautorisation"
REGULATION_URL = "https://www.ville.valleyfield.qc.ca/reglements-municipaux/administration-des-reglements-durbanismes-et-ses-amendements"
REGULATION_PDF = "https://dua3m7xvptjbw.cloudfront.net/documents/reglements/Reglement-152-concernant-ladministration-codifie-152-09.pdf"
SOURCE_CHECKED = "2026-12-27"
MUNICIPALITY_CODE = "70052"
DIRECTORY_URL = "https://www.quebec.ca/gouvernement/portrait-quebec/repertoire-municipalites"
DIRECTORY_DATA_URL = "https://www.donneesquebec.ca/recherche/dataset/repertoire-des-municipalites-du-quebec/resource/19385b4e-5503-4330-9e59-f998f5918363"
QC_GUIDE_URL = "https://www.quebec.ca/habitation-territoire/amenagement-developpement-territoires/amenagement-territoire/guide-prise-decision-urbanisme/reglementation/reglement-permis-certificats-urbanisme"
REGULATION_REF = "Règlement 152-09, art. 2.5, 5.2, 5.3 et 5.7 (en vigueur le 22 janvier 2026)"
FORM_REF = "Portail municipal, Rénovation – habitation (formulaire propre au projet)"
YES = "oui"
NO = "non"


def _fold(value):
    if not isinstance(value, str):
        return ""
    return "".join(c for c in unicodedata.normalize("NFD", value.strip().casefold()) if not unicodedata.combining(c))


def _field(key, label, help_text):
    return {"key": key, "label": label, "help": help_text}


def _valleyfield_info():
    return {
        "title": "Certificat d’autorisation — rénovation résidentielle à Salaberry-de-Valleyfield",
        "guidance": [
            "Premier parcours municipal précis : réparation non mineure d’une habitation existante, pas une construction, un agrandissement, une transformation, ni un changement d’usage. Vérifiez le type de démarche indiqué par la Ville pour votre propriété.",
            "La Ville prévoit des exemptions pour certains travaux d’entretien sans modification structurale; des règles particulières peuvent aussi s’appliquer. Cenlio ne décide pas si votre projet est exempté ou conforme.",
            "Référence consultée le 27 décembre 2026 : règlement 152-09, articles 2.5 et 5.3 b) et portail « Rénovation – habitation ». Le portail comporte six étapes; seule la première (identification de l’immeuble) et la liste initiale de pièces sont publiquement consultables sans identifier un immeuble.",
            "Ouvrez le formulaire officiel avec la propriété réelle. Revoyez toutes les étapes et ajoutez chaque renseignement, pièce, condition et signature propre au projet. Une copie complète des exigences actuelles est indispensable.",
            "La liste initiale mentionne aussi, selon le cas, un justificatif de propriété ou mandat, une soumission pour toiture blanche, un plan de circulation signé par un ingénieur et un plan/calendrier d’entrave. Vérifiez leur applicabilité auprès de la Ville, ainsi que toute résolution ou règle particulière.",
            "Un dossier prêt signifie seulement que vos réponses et pièces ont été préparées et vérifiées selon les exigences que vous avez confirmées. La demande officielle doit être datée et signée par le demandeur, avec procuration signée lorsque ce n’est pas le propriétaire. Vous devez effectuer le dépôt et le paiement vous-même. Ne commencez pas les travaux avant l’autorisation officielle.",
        ],
        "official_sources": [
            {"label": "Certificat d’autorisation — Ville", "url": GUIDE_URL},
            {"label": "Règlement municipal 152 — page de référence", "url": REGULATION_URL},
            {"label": "Texte codifié 152-09, art. 2.5/5.2/5.3/5.7", "url": REGULATION_PDF},
            {"label": "Formulaire officiel Rénovation – habitation", "url": FORM_URL},
        ],
        "context_fields": [
            _field("municipality", "Municipalité", "Saisissez Salaberry-de-Valleyfield. Aucune autre municipalité couverte."),
            _field("work_type", "Type de travaux", "Saisissez exactement : " + WORK_TYPE + "."),
            _field("scope_confirmed", "Démarche confirmée par la source officielle (oui/non)", "Avez-vous vérifié pour votre immeuble et vos travaux qu’il s’agit de ce certificat pour une réparation non mineure?"),
            _field("property_ref", "Référence de la propriété", "Adresse, matricule ou lot retenu dans le formulaire officiel. N’ajoutez aucune donnée non nécessaire."),
            _field("review_date", "Date de revue du formulaire et des exigences (AAAA-MM-JJ)", "Date de votre vérification des six étapes et des conditions applicables à votre propriété, pas la date de cette page."),
            _field("form_reviewed", "Toutes les étapes et exigences actuelles vérifiées (oui/non)", "Incluez toutes les exigences de la Ville pour votre immeuble et vos travaux, y compris les champs et pièces non listés ici."),
            _field("applicant_role", "Rôle du demandeur", "Saisissez propriétaire, mandataire ou autre. Si le demandeur n’est pas propriétaire, une procuration signée est obligatoire."),
            _field("mandate_needed", "Procuration ou justificatif de propriété exigé par la Ville (oui/non)", "Confirmez selon le formulaire si une preuve de propriété est requise; si vous agissez pour autrui, la procuration signée est obligatoire (art. 2.5)."),
            _field("resolution_needed", "Résolution municipale applicable (oui/non)", "Vérifiez si une décision du conseil relative au projet doit être jointe, art. 5.3."),
            _field("roof_quote_needed", "Soumission de toiture blanche exigée (oui/non)", "Condition indiquée dans le portail; répondez selon votre projet et les exigences vérifiées."),
            _field("traffic_plan_needed", "Plan de maintien de circulation signé par ingénieur exigé (oui/non)", "Condition indiquée dans le portail; vérifiez si elle s’applique."),
            _field("road_schedule_needed", "Plan et calendrier d’entrave de la voie publique exigés (oui/non)", "Condition indiquée dans le portail; vérifiez si elle s’applique."),
            _field("extra_confirmed", "Conditions particulières vérifiées et toutes les exigences ajoutées (oui/non)", "Vérifiez PIIA, secteur patrimonial, autres autorisations, signatures, frais et pièces propres au projet. En cas de doute, contactez la Ville avant de marquer le dossier prêt."),
        ],
    }


def _require(key, label, kind, ref, description, *, lock=True, signature=False):
    return dict(key=key, label=label, kind=kind, source_ref=ref,
                required=True, description=description,
                signature_required=signature, required_in_scope=lock)


def _valleyfield_scope(context):
    return (isinstance(context, dict) and _fold(context.get("municipality")) == _fold(MUNICIPALITY)
            and _fold(context.get("work_type")) == _fold(WORK_TYPE)
            and context.get("municipal_code") == MUNICIPALITY_CODE)


def _valleyfield_requirements(context):
    """Base required IDs only for a recognized scope; case-specific extras appended by user."""
    if not _valleyfield_scope(context):
        return []
    rows = [
        _require("municipal_current_form", "Formulaire officiel actuel et exigences propres au projet", "file", FORM_REF,
                 "Copie complète des étapes accessibles pour l’immeuble et des exigences de la Ville. Ne pas remplacer ce document par un formulaire Cenlio."),
        _require("municipal_completed_form", "Demande officielle complétée, datée et signée", "file", REGULATION_REF,
                 "Joindre la demande sur le formulaire de la Ville; confirmer sa date et la signature du demandeur. Si le portail ne permet de signer qu’au dépôt, cette formalité reste en attente : aucun dossier complet ne sera annoncé.", signature=True),
        _require("municipal_property", "Immeuble identifié dans le formulaire", "value", FORM_REF,
                 "Adresse civique ou référence de matricule/lot sélectionnée, avec précision d’unité si nécessaire, et description cadastrale exigée à l’article 2.5."),
        _require("municipal_owner_contact", "Identité et coordonnées du propriétaire", "value", REGULATION_REF,
                 "Nom, prénom, adresse et téléphone, selon le formulaire et l’article 5.3."),
        _require("municipal_applicant_contact", "Coordonnées du demandeur / entreprise exécutante", "value", REGULATION_REF,
                 "Identité, adresse et téléphone des requérants ou de l’entreprise qui effectuera les travaux, selon l’article 5.3 et le formulaire."),
        _require("municipal_work_description", "Description détaillée des réparations", "value", REGULATION_REF,
                 "Expliquer les réparations prévues, sans supposer une conformité."),
        _require("municipal_construction_plans", "Plans et croquis nécessaires à comprendre les travaux", "file", REGULATION_REF,
                 "Joindre les plans/croquis nécessaires à l’examen, en unités SI, lisibles, datés, avec orientation, échelle, sources et auteurs (art. 2.5). Ajouter une exigence de signature professionnelle si demandée."),
        _require("municipal_materials", "Matériaux de construction prévus", "value", REGULATION_REF,
                 "Identifier les matériaux servant aux réparations."),
    ]
    if _fold(context.get("applicant_role")) in ("mandataire", "autre"):
        rows.append(_require("municipal_signed_mandate", "Procuration du propriétaire signée", "file", REGULATION_REF,
                             "Joindre la procuration signée du propriétaire qui autorise cette demande ou les travaux, selon le rôle (art. 2.5).", signature=True))
    elif _fold(context.get("mandate_needed")) == YES:
        rows.append(_require("municipal_ownership_mandate", "Justificatif de propriété demandé", "file", FORM_REF,
                             "Joindre le document exact demandé par la Ville."))
    conditional = [
        ("resolution_needed", "municipal_council_resolution", "Résolution du conseil relative au projet", REGULATION_REF, "Joindre la résolution municipale applicable.", False),
        ("roof_quote_needed", "municipal_roof_quote", "Soumission de l’entrepreneur pour toiture blanche", FORM_REF, "Joindre la soumission demandée dans le portail.", False),
        ("traffic_plan_needed", "municipal_traffic_plan", "Plan de maintien de la circulation signé", FORM_REF, "Joindre le plan et confirmer la signature de l’ingénieur.", True),
        ("road_schedule_needed", "municipal_road_schedule", "Plan et échéancier d’entrave de voie publique", FORM_REF, "Joindre les documents exigés pour l’entrave.", False),
    ]
    for field, key, label, ref, description, signed in conditional:
        if _fold(context.get(field)) == YES:
            rows.append(_require(key, label, "file", ref, description, signature=signed))
    return rows


def _validate_valleyfield(context, as_of=None):
    """Readiness blocker list; no automatic legal determination or form submission."""
    if not _valleyfield_scope(context):
        return ["Parcours non couvert. Sélectionnez uniquement " + MUNICIPALITY + " — " + WORK_TYPE + "."]
    blockers = []
    confirmations = {
        "scope_confirmed": "Confirmez l’applicabilité de ce certificat pour votre immeuble.",
        "form_reviewed": "Revoyez toutes les étapes du formulaire officiel en vigueur.",
        "extra_confirmed": "Confirmez avoir vérifié les conditions propres au projet et ajouté toutes les exigences actuelles.",
    }
    for key, message in confirmations.items():
        if _fold(context.get(key)) != YES:
            blockers.append(message)
    if not isinstance(context.get("property_ref"), str) or not context["property_ref"].strip():
        blockers.append("Indiquez la propriété sélectionnée dans le formulaire officiel.")
    if as_of is None:
        as_of = date.today()
    try:
        reviewed = date.fromisoformat(context.get("review_date", ""))
        if reviewed < date.fromisoformat(SOURCE_CHECKED) or not 0 <= (as_of - reviewed).days <= 30:
            raise ValueError
    except (ValueError, TypeError):
        blockers.append("Vérifiez le formulaire actuel; la date de revue doit être le 27 décembre 2026 ou après, au plus 30 jours avant aujourd’hui, jamais dans le futur.")
    role = _fold(context.get("applicant_role"))
    if role not in ("proprietaire", "mandataire", "autre"):
        blockers.append("Précisez le rôle du demandeur : propriétaire, mandataire ou autre.")
    elif role != "proprietaire" and _fold(context.get("mandate_needed")) != YES:
        blockers.append("Un demandeur non propriétaire doit joindre la procuration signée prévue à l’article 2.5.")
    for field, label in (
        ("mandate_needed", "preuve de propriété/mandat"),
        ("resolution_needed", "résolution municipale"),
        ("roof_quote_needed", "soumission de toiture blanche"),
        ("traffic_plan_needed", "plan de circulation signé"),
        ("road_schedule_needed", "plan et échéancier d’entrave"),
    ):
        if _fold(context.get(field)) not in (YES, NO):
            blockers.append("Confirmez si la Ville exige : " + label + " (oui/non).")
    return blockers


@lru_cache(maxsize=1)
def municipal_directory():
    """Public directory snapshot, never used as a source of permit rules."""
    snapshot = json.loads(Path(__file__).with_name("official_municipalities_qc.json").read_text(encoding="utf-8"))
    return {code: (name, designation, website) for code, name, designation, website in snapshot["records"]}


def municipality_info(context):
    if not isinstance(context, dict):
        return None
    code = context.get("municipal_code", "")
    if not isinstance(code, str):
        return None
    record = municipal_directory().get(code.strip())
    if not record or _fold(record[0]) != _fold(context.get("municipality")):
        return None
    # The directory snapshot includes website text. Suggest an HTTPS link only
    # when it is a conventional safe public URL; the user still verifies it.
    website = record[2].strip() if isinstance(record[2], str) else ""
    website_url = website if website.startswith("https://") else ("https://" + website if "://" not in website else "")
    if not _https_url(website_url):
        website_url = ""
    return {"code": code.strip(), "name": record[0], "designation": record[1], "website": record[2],
            "website_url": website_url, "directory_url": DIRECTORY_URL + "?field=municipalite&municipalite=" + code.strip()}


def _https_url(value):
    if not isinstance(value, str) or len(value) > 1000 or any(ch.isspace() for ch in value):
        return None
    try:
        url = urlsplit(value)
        if (url.scheme != "https" or not url.hostname or url.username or url.password
                or url.port not in (None, 443) or "." not in url.hostname or url.hostname.endswith(".local")
                or all(ch.isdigit() or ch == "." for ch in url.hostname)):
            return None
        # No server-side requests to supplied URLs. The UI only displays them as source text.
        return url
    except ValueError:
        return None


def _host(value):
    if not isinstance(value, str) or not value.strip():
        return ""
    try:
        host = urlsplit(value if "://" in value else "https://" + value).hostname or ""
        return host.lower().removeprefix("www.")
    except ValueError:
        return ""


def _authority_valid(context, record):
    url = _https_url(context.get("authority_url"))
    if url is None or record is None:
        return False
    listed_host, supplied_host = _host(record["website"]), _host(context["authority_url"])
    # Exact municipality’s listing is also valid for a paper form or a separately
    # identified authority. It identifies the jurisdiction, not permit requirements.
    same_listing = (url.hostname == "www.quebec.ca" and url.path == urlsplit(DIRECTORY_URL).path
                    and parse_qs(url.query).get("municipalite") == [record["code"]]
                    and parse_qs(url.query).get("field") == ["municipalite"])
    return same_listing or bool(listed_host and (supplied_host == listed_host or supplied_host.endswith("." + listed_host)))


def _meaningful_text(value, minimum=3):
    return isinstance(value, str) and len(value.strip()) >= minimum and _fold(value) not in {
        "-", "n/a", "non", "aucun", "a confirmer", "inconnu", "municipalite", "permis", "formulaire", "documents", "general"}


def _is_template(context):
    """Template locks only for the exact verified municipality AND procedure/form."""
    return (_valleyfield_scope(context)
            and isinstance(context.get("form_url"), str) and context["form_url"].rstrip("/") == FORM_URL)


def workflow_info(context=None):
    record = municipality_info(context)
    guidance = [
        "Sélectionnez la municipalité ou le territoire du Québec où se trouvent les travaux. Les exigences et formulaires varient selon l’autorité, le type de travaux et la propriété. Le répertoire gouvernemental confirme le nom et le code, jamais le besoin de permis.",
        "Ce parcours fonctionne partout au Québec avec les documents réels de l’autorité compétente. Identifiez exactement le permis ou certificat, l’autorité, la version du formulaire et les exigences actuelles; téléversez une copie officielle et inscrivez chacune des exigences applicables.",
        "Le parcours ne détermine pas si un permis est nécessaire, ni les règles propres au terrain. Aucun formulaire, pièce, signature ou condition municipale n’est inventé. Faites confirmer les éléments incertains à l’autorité avant de considérer le dossier complet.",
        "Vous préparez un dossier vérifié en vue d’une transmission manuelle : le dossier contient le formulaire officiel complété et les pièces nécessaires, selon les exigences confirmées. Cenlio ne signe rien, ne dépose rien et ne garantit ni conformité ni délivrance.",
        "Le modèle de Salaberry-de-Valleyfield pour « Rénovation – habitation (réparation non mineure) » est proposé lorsque la municipalité, le type et le lien précis du formulaire concordent. Tout autre projet utilise les exigences exactes de sa propre autorité.",
        "Répertoire provincial : extraction du 27 décembre 2026, licence CC BY 4.0. Si votre municipalité ou son code a changé, vérifiez le répertoire officiel; une mise à jour de la liste sera nécessaire avant de poursuivre.",
    ]
    sources = [
        {"label": "Répertoire officiel des municipalités du Québec", "url": DIRECTORY_URL},
        {"label": "Ministère — Liste des municipalités (CC BY 4.0)", "url": DIRECTORY_DATA_URL},
        {"label": "Québec — Guide sur les permis et certificats d’urbanisme", "url": QC_GUIDE_URL},
    ]
    if record:
        sources.append({"label": "Fiche officielle : " + record["name"], "url": record["directory_url"]})
    fields = [
        _field("municipality", "Municipalité ou territoire", "Nom exact dans le Répertoire gouvernemental (lien ci-dessus). Pour les noms identiques, le code distingue les territoires."),
        _field("municipal_code", "Code municipal officiel (5 chiffres)", "Code du Répertoire gouvernemental associé au nom et au lieu des travaux; conservez les zéros initiaux."),
        _field("work_type", "Nature précise des travaux et titre du permis/certificat", "Intitulé précis du parcours municipal confirmé pour ce projet; pas seulement « permis » ou « rénovation »."),
        _field("project_purpose", "Projet et raison concrète des travaux", "Exemple fictif : refaire la toiture après infiltration, sans agrandissement; décrivez le projet réel sans données personnelles inutiles. Ce champ ne détermine pas les règles de permis."),
        _field("property_ref", "Référence du lieu des travaux", "Adresse, matricule ou lot réel utilisé par l’autorité, sans données non nécessaires."),
        _field("authority_name", "Autorité compétente", "Nom de la Ville, municipalité, MRC ou organisme qui traite officiellement la démarche."),
        _field("authority_url", "Lien officiel de l’autorité / fiche du répertoire", "Site public indiqué au Répertoire ou lien de la fiche précise du territoire. Lisez la source réelle, même pour un formulaire papier d’une autre autorité compétente."),
        _field("form_mode", "Mode du formulaire officiel (en ligne/papier)", "En ligne : lien précis. Papier : identifiez le document réellement délivré par l’autorité et téléversez sa copie officielle."),
        _field("form_url", "Lien précis du formulaire en ligne", "Un portail externe est acceptable seulement s’il est expressément indiqué par l’autorité compétente. Pour un formulaire papier, laissez ce champ vide."),
        _field("form_reference", "Référence ou titre exact du formulaire et version/date", "Inscrivez l’identifiant ou le titre précis et la date/version du document effectivement utilisé, pas une référence générique."),
        _field("review_date", "Date de revue des exigences (AAAA-MM-JJ)", "Date à laquelle vous avez vérifié toutes les exigences et la version actuelle du formulaire, au plus 30 jours auparavant."),
        _field("scope_confirmed", "Autorité et démarche applicables confirmées (oui/non)", "Confirmez que l’autorité et le type de permis sont les bons pour ce lieu et ces travaux, à partir des sources officielles."),
        _field("form_reviewed", "Source officielle et formulaire intégral vérifiés (oui/non)", "Confirmez avoir obtenu le formulaire actuel auprès de l’autorité et revu toutes les étapes; si un portail tiers est utilisé, vérifiez le lien depuis le site officiel."),
        _field("extra_confirmed", "Toutes les exigences propres au dossier ajoutées (oui/non)", "Vérifiez les pièces, conditions particulières, signatures, versions, échéances et frais. Chaque exigence applicable doit être inscrite et vérifiée; une réponse incertaine bloque."),
        _field("case_requirement_count", "Nombre d’exigences supplémentaires confirmées (1–20)", "Nombre d’exigences distinctes confirmées par l’autorité au-delà des lignes verrouillées (réponses, pièces, signatures). Ajoutez au moins ce nombre de lignes obligatoires et sourcées. Si le dossier en exige davantage, ne pas annoncer de dossier complet."),
        _field("signature_needed", "Le formulaire officiel doit-il être signé (oui/non)?", "Confirmez selon l’autorité et le formulaire réel, pas une supposition. Les signatures demeurent à faire par les personnes autorisées."),
    ]
    if _is_template(context):
        template = _valleyfield_info()
        guidance += template["guidance"]
        sources += template["official_sources"]
        fields += [f for f in template["context_fields"] if f["key"] not in {row["key"] for row in fields}]
    return {"title": "Permis ou certificat municipal — travaux et rénovation au Québec",
            "guidance": guidance, "official_sources": sources, "context_fields": fields}


def minimum_case_requirements(context):
    """Number of additional mandatory, individually sourced rows the user identified."""
    if not isinstance(context, dict):
        return 0
    value = context.get("case_requirement_count")
    if not isinstance(value, str) or not 1 <= len(value.strip()) <= 2 or not value.strip().isascii() or not value.strip().isdigit():
        return 0
    parsed = int(value.strip())
    return parsed if 1 <= parsed <= 20 else 0


def starter_requirements(context):
    """Only real official form/evidence locks in dynamic mode, no universal local rules."""
    if not municipality_info(context):
        return []
    if _is_template(context):
        return _valleyfield_requirements(context)
    # Source reference is derived from the user's actual authority-specific form.
    # It is never fetched automatically, and the actual uploaded source is mandatory.
    source = "Formulaire officiel de l’autorité compétente — référence " + str(context.get("form_reference") or "à confirmer")[:160]
    sign = _fold(context.get("signature_needed")) == YES
    return [
        _require("municipal_current_form", "Formulaire officiel en vigueur et liste complète des exigences du projet", "file", source,
                 "Joindre la copie du véritable formulaire et ses exigences propres à l’immeuble; pas un modèle Cenlio ni une simple synthèse. Référence privée."),
        _require("municipal_completed_form", "Véritable demande officielle complétée", "file", source,
                 "Joindre le formulaire officiel rempli avec toutes les réponses confirmées, actualisé et signé si l’autorité l’exige. Aucun document Cenlio ne le remplace.",
                 signature=sign),
    ]


def validate_context(context, as_of=None):
    """Fail closed for missing jurisdiction, form, date, requirements or user confirmations."""
    if not isinstance(context, dict):
        return ["Identifiez la municipalité ou le territoire de votre projet dans le répertoire officiel du Québec."]
    record = municipality_info(context)
    blockers = []
    if record is None:
        blockers.append("Le nom et le code municipal doivent correspondre au répertoire officiel du Québec.")
    elif not _authority_valid(context, record):
        blockers.append("Indiquez le site officiel figurant au répertoire ou la fiche précise de ce territoire; vérifiez l’autorité compétente et ses exigences réelles.")
    for key, label, minimum in (
        ("work_type", "Nature précise des travaux et titre du permis ou certificat", 8),
        ("project_purpose", "Projet et raison concrète des travaux", 3),
        ("property_ref", "Référence du lieu des travaux", 3),
        ("authority_name", "Autorité compétente", 3),
        ("form_reference", "Référence/titre exact et version ou date du formulaire officiel", 8),
    ):
        if not _meaningful_text(context.get(key), minimum):
            blockers.append("Indiquez : " + label + ".")
    mode = _fold(context.get("form_mode"))
    if mode == "en ligne":
        form = _https_url(context.get("form_url"))
        if not form or (form.path.rstrip("/") == "" and not form.query):
            blockers.append("Indiquez le lien précis du formulaire officiel en ligne (pas une page d’accueil).")
        elif form.hostname in ("www.quebec.ca", "quebec.ca") and form.path == urlsplit(DIRECTORY_URL).path:
            blockers.append("La fiche du répertoire n’est pas un formulaire officiel de permis.")
    elif mode == "papier":
        if context.get("form_url") and not _https_url(context.get("form_url")):
            blockers.append("Si un lien de formulaire papier est fourni, il doit être une URL HTTPS précise.")
    else:
        blockers.append("Précisez si le formulaire officiel est en ligne ou papier.")
    for key, message in (
        ("scope_confirmed", "Confirmez que l’autorité et le permis/certificat s’appliquent à ce lieu et ces travaux."),
        ("form_reviewed", "Confirmez avoir obtenu et revu la source officielle et le formulaire complet en vigueur."),
        ("extra_confirmed", "Confirmez que toutes les conditions et exigences actuelles propres au dossier ont été ajoutées."),
    ):
        if _fold(context.get(key)) != YES:
            blockers.append(message)
    count = minimum_case_requirements(context)
    if not count:
        blockers.append("Indiquez entre 1 et 20 exigences supplémentaires obligatoires distinctes vérifiées dans la source officielle.")
    elif count + len(starter_requirements(context)) > 30:
        blockers.append("Ce dossier dépasse la capacité actuelle de 30 exigences; il ne peut pas être annoncé complet.")
    if _fold(context.get("signature_needed")) not in (YES, NO):
        blockers.append("Confirmez si le formulaire officiel doit être signé (oui/non).")
    try:
        reviewed = date.fromisoformat(context.get("review_date", ""))
        if not 0 <= ((as_of or date.today()) - reviewed).days <= 30:
            raise ValueError
    except (ValueError, TypeError):
        blockers.append("Vérifiez l’actualité de la source : date de revue au plus 30 jours avant aujourd’hui, jamais dans le futur.")
    if _is_template(context):
        blockers.extend(_validate_valleyfield(context, as_of))
        if _fold(context.get("signature_needed")) != YES:
            blockers.append("Ce formulaire de Valleyfield exige une signature et une date selon l’article 2.5.")
    return list(dict.fromkeys(blockers))
