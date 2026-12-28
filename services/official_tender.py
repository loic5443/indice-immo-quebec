"""Reference guidance for Quebec public tenders; actual notice controls."""
from datetime import date, datetime, time
from urllib.parse import urlsplit
from zoneinfo import ZoneInfo

GUIDE = "https://www.quebec.ca/gouvernement/faire-affaire-gouvernement/preparer-marches-publics/appel-offres"


def workflow_info():
    return {
        "title": "Appel d’offres public au Québec",
        "guidance": [
            "Commencez par l’avis et le dossier officiel : organisme, référence, échéance, mode d’adjudication et instructions de remise.",
            "Relevez les exigences applicables dans les documents actuels : formulaires, preuves, attestations, critères, garanties, présentations, dates de validité et signatures uniquement si demandés dans cet appel.",
            "Joignez tous les addendas applicables et reprenez les exigences qui changent. Vérifiez de nouveau le portail immédiatement avant de remettre la soumission.",
            "Le dépôt appartient au soumissionnaire autorisé. Lorsque l'avis le permet, consultez les instructions du service de soumission électronique du SEAO; des frais ou modalités peuvent s’appliquer. Cenlio ne dépose, ne signe et ne paie rien.",
        ],
        "official_sources": [{"label": "Gouvernement du Québec : répondre à un appel d’offres", "url": GUIDE}],
        "context_fields": [
            {"key": "subject", "label": "Objet précis et domaine du contrat", "help": "Reprenez le titre ou le besoin de l’avis réel. Exemple fictif : entretien des systèmes de protection incendie, bâtiments municipaux. Ce contexte organise le dossier, il ne crée pas de critères."},
            {"key": "issuer", "label": "Organisme qui publie l’appel d’offres", "help": "Nom figurant sur l'avis actuel."},
            {"key": "notice_id", "label": "Référence de l'appel d'offres", "help": "Identifiant réel de l’avis; pas de renseignements personnels."},
            {"key": "notice_url", "label": "Lien officiel de l’avis", "help": "Adresse HTTPS exacte vérifiée par vous. Cenlio ne l'ouvre pas automatiquement."},
            {"key": "deadline_date", "label": "Date limite (AAAA-MM-JJ)", "help": "Vérifiez les reports dans les addendas."},
            {"key": "deadline_time", "label": "Heure limite du Québec (HH:MM, 24 h)", "help": "Convertissez et confirmez si l’annonce emploie un autre fuseau."},
            {"key": "submission_method", "label": "Mode, format et lieu de dépôt", "help": "Reprenez les instructions exactes, incluant formats, exemplaires et canal."},
            {"key": "addenda_status", "label": "Addendas : liste des références ou mention Aucun", "help": "Joignez chaque addenda actuel dans les documents officiels et mettez à jour ce champ."},
        ],
    }


def starter_requirements(context):
    # Merely prompts, NOT official mandatory criteria. No blanket claim that
    # declarations, attestation, bond, insurance or certification are required.
    return [
        {"key": "formulaire_exemple", "label": "Formulaire de soumission (si exigé)", "kind": "file",
         "source_ref": "", "description": "Consultez le formulaire exact et les modalités de signature; ajoutez seulement s’il est demandé."},
        {"key": "preuve_exemple", "label": "Preuve, attestation ou garantie (si exigée)", "kind": "file",
         "source_ref": "", "description": "Relevez la pièce et, le cas échéant, la période officielle de validité."},
        {"key": "critere_exemple", "label": "Critère ou valeur à confirmer (si exigé)", "kind": "value",
         "source_ref": "", "description": "Reprenez le libellé et la référence exacte; le type de contrat détermine ce qui est demandé."},
    ]


def validate_context(context, *, as_of=None):
    result = []
    for row in workflow_info()["context_fields"]:
        key = row["key"]
        if not isinstance(context.get(key), str) or not context[key].strip():
            result.append("Contexte manquant : " + row["label"] + ".")
    subject = context.get("subject")
    if isinstance(subject, str) and subject.strip() and not 3 <= len(subject.strip()) <= 500:
        result.append("Indiquez l’objet précis et le domaine du contrat selon l’avis.")
    url = context.get("notice_url", "")
    if url:
        try:
            u = urlsplit(url)
            if u.scheme != "https" or not u.hostname or u.username or u.password or u.fragment:
                raise ValueError
        except (ValueError, AttributeError):
            result.append("Le lien de l'avis officiel doit être une adresse HTTPS sans identifiant ni fragment.")
    if context.get("deadline_date") and context.get("deadline_time"):
        try:
            d = date.fromisoformat(context["deadline_date"])
            t = time.fromisoformat(context["deadline_time"])
            if (d.isoformat() != context["deadline_date"] or
                    t.strftime("%H:%M") != context["deadline_time"] or t.tzinfo):
                raise ValueError
            now = datetime.now(ZoneInfo("America/Toronto"))
            day = as_of if isinstance(as_of, date) else now.date()
            # On the real current day, enforce the deadline down to minutes.
            if d < day or (d == day == now.date() and t <= now.time()):
                result.append("L'échéance déclarée de l'appel d'offres est passée.")
        except (TypeError, ValueError):
            result.append("Échéance invalide : utilisez AAAA-MM-JJ et HH:MM (heure du Québec).")
    return result
