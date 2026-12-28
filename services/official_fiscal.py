"""Preparation of requested fiscal expense evidence, never tax filing or advice.

No authority contact, personal identifiers, document extraction or tax computation
takes place here. Official sources provide orientation; the actual request governs.
"""
from datetime import date

SOURCE_REVIEWED_ON = "2026-12-27"
ARC = "ARC"
RQ = "Revenu Québec"

_ARC_REPLY = "https://www.canada.ca/fr/agence-revenu/services/impot/particuliers/sujets/tout-votre-declaration-revenus/examen-votre-declaration-revenus-arc/lorsque-vous-nous-repondez.html"
_ARC_UPLOAD = "https://www.canada.ca/fr/agence-revenu/services/impot/particuliers/sujets/tout-votre-declaration-revenus/examen-votre-declaration-revenus-arc/soumission-electronique-documents.html"
_ARC_RECORDS = "https://www.canada.ca/en/revenue-agency/services/tax/businesses/topics/keeping-records/where-keep-your-records-long-request-permission-destroy-them-early.html"
_RQ_PORTAL = "https://www.revenuquebec.ca/fr/entreprises/mon-dossier-pour-les-entreprises/"
_RQ_UPLOAD = "https://www.revenuquebec.ca/fr/salle-de-presse/actualites/details/173504/"
_RQ_RECORDS = "https://www.revenuquebec.ca/fr/entreprises/taxes/tpstvh-et-tvq/regles-de-base-relatives-a-lapplication-de-la-tpstvh-et-de-la-tvq/tenue-de-registres-et-pieces-justificatives/"

_FIELDS = (
    ("authority", "Autorité fiscale", "Inscrire exactement ARC ou Revenu Québec."),
    ("procedure", "Procédure", "Inscrire examen de déclaration (ARC, particulier) ou demande de pièces (Revenu Québec, entreprise)."),
    ("request_subject", "Nature exacte des justificatifs demandés", "Exemple fictif : preuves de dépenses de véhicule pour la période indiquée; reprenez le sujet de la demande, sans NAS, numéro de dossier ni montant personnel inutile."),
    ("period_start", "Début de la période visée", "Date AAAA-MM-JJ figurant dans la demande ou confirmée à partir du dossier fiscal."),
    ("period_end", "Fin de la période visée", "Date AAAA-MM-JJ; ne pas supposer une année civile."),
    ("letter_date", "Date de la demande", "Date AAAA-MM-JJ de la demande authentifiée."),
    ("deadline", "Date limite de réponse confirmée", "Date AAAA-MM-JJ figurant dans la demande ou extension confirmée par l’autorité."),
    ("channel", "Mode de réponse indiqué", "Inscrire portail, courrier ou télécopieur, conformément à la demande authentifiée."),
    ("verified_request", "Demande authentifiée et lue en entier", "Inscrire oui seulement après avoir vérifié la demande et ses annexes dans le canal officiel."),
    ("reference_checked", "Référence de dossier vérifiée hors Cenlio", "Inscrire oui après vérification (ou si aucune référence n’est exigée par Revenu Québec). Ne pas entrer la référence elle-même, le NAS, les identifiants ou codes d’accès."),
)

_PROCEDURES = {ARC: "examen de déclaration", RQ: "demande de pièces"}


def workflow_info():
    """French workflow instructions and public source metadata, no case data."""
    return {
        "title": "Justificatifs fiscaux — réponse à une demande de pièces",
        "guidance": [
            "Périmètre : examen d’une déclaration de particulier par l’ARC (dont dépenses d’un travailleur autonome), ou demande de pièces adressée à une entreprise par Revenu Québec. Un dossier = une autorité, une demande et une période.",
            "Authentifiez la demande dans le portail ou auprès du service officiel; relevez toutes les exigences, formulaires, preuves et annexes réellement demandés. Une liste type ne suffit pas. N’ajoutez que les documents demandés.",
            "Vérifiez chaque pièce originale (ou copie autorisée) : lisibilité, intégralité, correspondance à la dépense et à la période, ainsi que les informations précisément demandées. Une facture seule ne prouve pas nécessairement le paiement. N’inventez ni document, ni montant, ni date.",
            "Si une pièce manque, consultez la demande ou l’autorité pour savoir si une explication est acceptable; une explication n’est pas une preuve de remplacement automatique. Ne la marquez pas conforme sans confirmation.",
            "Pour l’ARC, utilisez la référence exacte de la lettre dans le canal officiel, pas dans Cenlio. Pour Revenu Québec, suivez le service de transmission propre au sujet, lorsqu’il existe. Respectez les formats, limites, modalités et échéances de la demande au moment de l’envoi; Cenlio ne les garantit pas.",
            "Conservez les originaux hors Cenlio et les preuves de transmission. Les registres sont généralement conservés au moins six ans; des exceptions peuvent imposer une période plus longue. Ne détruisez aucun original sur la base de cet outil.",
            "Cenlio prépare un dossier documentaire à relire. Il ne produit aucune déclaration, ne calcule aucun impôt, ne décide pas de la déductibilité ni de l’admissibilité, ne vérifie pas l’authenticité et ne transmet rien à l’autorité. Aucun statut ne garantit l’acceptation.",
            "Sources d’orientation consultées le " + SOURCE_REVIEWED_ON + ". Revenu Québec : extraits officiels indexés; accès direct bloqué lors de la consultation. Revérifiez les instructions officielles actuelles.",
        ],
        "official_sources": [
            {"label": "ARC — répondre à une demande d’examen", "url": _ARC_REPLY},
            {"label": "ARC — soumettre les documents", "url": _ARC_UPLOAD},
            {"label": "ARC — conservation des documents (anglais)", "url": _ARC_RECORDS},
            {"label": "Revenu Québec — Mon dossier pour les entreprises", "url": _RQ_PORTAL},
            {"label": "Revenu Québec — transmission de documents", "url": _RQ_UPLOAD},
            {"label": "Revenu Québec — registres et pièces justificatives TPS/TVQ", "url": _RQ_RECORDS},
        ],
        "context_fields": [{"key": key, "label": label, "help": help_text} for key, label, help_text in _FIELDS],
    }


def _text(context, key):
    value = context.get(key)
    return value.strip() if isinstance(value, str) else ""


def _date(context, key):
    val = _text(context, key)
    try:
        parsed = date.fromisoformat(val)
        if parsed.isoformat() != val:
            return None
        return parsed
    except ValueError:
        return None


def validate_context(context, *, as_of=None):
    """Return non-sensitive blockers; explicitly no validation of tax merits."""
    if not isinstance(context, dict):
        return ["Contexte fiscal absent ou invalide."]
    errors = []
    authority = _text(context, "authority")
    procedure = _text(context, "procedure").casefold()
    if authority not in _PROCEDURES:
        errors.append("Choisissez une seule autorité prise en charge : ARC ou Revenu Québec.")
    elif procedure != _PROCEDURES[authority]:
        errors.append("Procédure hors périmètre ou non confirmée pour cette autorité.")
    if not 3 <= len(_text(context, "request_subject")) <= 500:
        errors.append("Indiquez la nature précise des justificatifs demandés, sans renseignement sensible inutile.")
    dates = {}
    for key, label, _ in _FIELDS:
        if key in {"period_start", "period_end", "letter_date", "deadline"}:
            dates[key] = _date(context, key)
            if dates[key] is None:
                errors.append(label + " : date AAAA-MM-JJ requise.")
    start, end, letter, deadline = (dates[key] for key in ("period_start", "period_end", "letter_date", "deadline"))
    today = as_of if isinstance(as_of, date) else date.today()
    if start and end and end < start:
        errors.append("La période fiscale est inversée.")
    if letter and start and letter < start:
        errors.append("La demande précède le début de la période visée : vérifier la demande.")
    if letter and letter > today:
        errors.append("La date de la demande est future.")
    if letter and deadline and deadline < letter:
        errors.append("L’échéance précède la date de la demande.")
    if deadline and deadline < today:
        errors.append("Échéance dépassée : contacter l’autorité et confirmer une nouvelle échéance avant de préparer l’envoi.")
    if _text(context, "channel").casefold() not in {"portail", "courrier", "télécopieur"}:
        errors.append("Mode de réponse non confirmé ou hors périmètre.")
    if _text(context, "verified_request").casefold() != "oui":
        errors.append("Confirmez avoir authentifié la demande et lu toutes ses annexes.")
    if _text(context, "reference_checked").casefold() != "oui":
        errors.append("Vérifiez hors Cenlio la référence de dossier exigée, le cas échéant.")
    return errors


def starter_requirements(context):
    """No generic fiscal attachment is mandatory. Add only actual letter items."""
    return []
