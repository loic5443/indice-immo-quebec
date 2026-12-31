"""Public educational resources for real Quebec document-preparation needs."""
from html import escape
from urllib.parse import quote, urlencode

from fastapi import APIRouter, HTTPException
from fastapi.responses import HTMLResponse

from services.public_examples import shell
from services.public_seo import BUSINESS_HUB_PATH, CONTRACTOR_PATH, ORIGIN, FACEBOOK_URL, INSTAGRAM_URL

router = APIRouter()
GUIDES = {
    "classer-factures-recus-entreprise": {
        "title": "Classer les factures et reçus d'une entreprise au Québec",
        "seo_title": "Classer les factures et reçus au Québec",
        "description": "Une méthode pour organiser vos factures de fournisseurs et reçus de chantier, vérifier les montants et préparer un tableau CSV pour la tenue de livres.",
        "lead": "Une facture reçue par courriel, une photo de reçu de quincaillerie, un avoir envoyé par un fournisseur : comment les retrouver sans tout retranscrire? Voici une méthode de travail adaptée aux petites entreprises et entrepreneurs du Québec.",
        "sections": [
            ("Commencez par séparer les pièces", """<p>Classez d’abord chaque document sous le projet ou la période concernée. Gardez la facture originale; une capture du paiement seul ne dit pas nécessairement quels produits ou travaux ont été achetés. Nommez les fichiers de manière cohérente (date, fournisseur, référence), sans inclure de renseignement bancaire.</p><p>Un dossier peut contenir les documents de plusieurs fournisseurs. Un même reçu photographié deux fois n’est toutefois pas deux dépenses : comparez la date, la référence et le montant avant de l’inscrire une seconde fois.</p>"""),
            ("Quoi vérifier sur chaque facture ou reçu?", """<ul><li>Le nom du fournisseur et la référence du document.</li><li>La date, la description du bien ou service et le projet concerné.</li><li>Le sous-total, les taxes distinctes lorsqu’elles sont indiquées et le total.</li><li>Le lien vers le document original, et les informations manquantes ou illisibles.</li></ul><p>Si une facture indique un montant différent d’une estimation, ne remplacez pas automatiquement l’un par l’autre. Notez la différence et vérifiez la version finale auprès du fournisseur.</p>"""),
            ("Exemple fictif : deux reçus de chantier", """<p>Vous avez un reçu de matériaux de 132 $ et une facture de location d’outil de 245 $. Un tableau de travail conserve une ligne par pièce, avec les dates et les totaux réellement inscrits. Si les taxes ne sont pas lisibles sur le deuxième document, marquez-les comme manquantes plutôt que d’inventer une ventilation. Une fois vérifiées, les deux lignes peuvent être remises à la personne responsable de la tenue de livres.</p>"""),
            ("Comment Cenlio aide", """<p>Dans Dossiers IA, choisissez « Factures et reçus ». Ajoutez vos fichiers un à un, dans les limites de taille et de lecture affichées. Après votre consentement, la lecture assistée propose les valeurs et indique leur document source. Confirmez ou corrigez les propositions; exportez le tableau vérifié en CSV et le dossier en PDF. Le premier brouillon IA réussi est gratuit par compte, sans carte.</p><p>Cenlio n’effectue pas la tenue de livres, ne calcule pas votre déclaration et ne confirme pas si une dépense est déductible ou si des crédits de taxes sont admissibles. Gardez vos documents d’origine séparément. Ne déposez pas de NAS, renseignements bancaires ou pièces d’identité dans Dossiers IA.</p>"""),
        ],
        "sources": [
            ("ARC : registres d’entreprise", "https://www.canada.ca/fr/agence-revenu/services/impot/entreprises/sujets/entreprise-individuelle-societe-personnes/registres-entreprise.html"),
            ("Revenu Québec : préparation des factures", "https://www.revenuquebec.ca/fr/entreprises/taxes/tpstvh-et-tvq/perception-de-la-tps-et-de-la-tvq/preparation-des-factures/"),
        ],
        "cta": "Essayez Dossiers IA avec vos fichiers", "target": "/?dossiers_ia=1",
    },
    "preparer-soumission-appel-offres-quebec": {
        "title": "Préparer un dossier de soumission à un appel d’offres public au Québec",
        "seo_title": "Préparer une soumission SEAO au Québec",
        "description": "Organisez le devis, les addendas, les pièces et les signatures demandées avant de déposer une soumission à un appel d’offres public du Québec.",
        "lead": "Vous avez trouvé un appel d’offres public sur le SEAO? La préparation d’un dossier commence par les documents de ce contrat précis, pas par une liste universelle de pièces à joindre.",
        "sections": [
            ("1. Repérez le bon avis et sa version", """<p>Notez l’organisme, le numéro de l’avis, l’objet du contrat, la date et l’heure de fermeture. Obtenez les documents d’appel d’offres et conservez les addendas publiés. Si la date de remise ou une exigence change, remplacez votre liste de contrôle par les exigences actuellement applicables.</p>"""),
            ("2. Construisez une liste de contrôle propre au contrat", """<p>Pour chaque exigence, indiquez le document officiel et la page ou la section où vous l’avez relevée, la pièce qui y répond et ce qui reste à vérifier. Selon le contrat, les éléments à contrôler peuvent comprendre le bordereau de prix, une déclaration, une attestation, les renseignements techniques, une assurance ou la signature du représentant autorisé. Ces exemples ne signifient pas que chaque document est requis pour toutes les soumissions.</p><p>Gardez aussi les modalités de remise : nombre de fichiers ou d’exemplaires, format, mode de transmission et échéance. Une archive de travail n’est pas nécessairement le format accepté par l’acheteur.</p>"""),
            ("3. Exemple fictif : une signature oubliée", """<p>Un devis fictif exige un formulaire signé et un bordereau de prix. Le bordereau est présent, mais la signature est absente. Le dossier reste incomplet tant que cette pièce et sa signature n’ont pas été confirmées. Un addenda qui modifie une exigence oblige en plus à revoir les contrôles concernés.</p>"""),
            ("4. Préparez votre dossier dans Cenlio", """<p>Avec un compte gratuit, choisissez la démarche « Public — appels d’offres ». Ajoutez les exigences réelles et les pièces de réponse. Vérifiez les correspondances et les renseignements manquants. Une archive ZIP de préparation devient disponible lorsque les contrôles de Cenlio sont satisfaits. Ce parcours distinct ne transmet pas vos documents au fournisseur IA.</p><p>Vous vérifiez l’admissibilité, les signatures, le format de dépôt et le respect de l’échéance auprès de l’organisme. Cenlio ne rédige pas votre prix, ne certifie pas la conformité et ne dépose pas la soumission. Il ne garantit ni l’acceptation ni l’attribution du contrat.</p>"""),
        ],
        "sources": [
            ("Gouvernement du Québec : accéder au SEAO", "https://www.quebec.ca/gouvernement/faire-affaire-gouvernement/outils/systeme-electronique-appel-offre"),
            ("Gouvernement du Québec : répondre à un appel d’offres", "https://www.quebec.ca/gouvernement/faire-affaire-gouvernement/preparer-marches-publics/appel-offres"),
        ],
        "cta": "Préparer mes pièces sans abonnement", "target": "/?demarches=appel-offres",
    },
    "dossier-permis-renovation-quebec": {
        "title": "Préparer les documents d’un permis de rénovation au Québec",
        "seo_title": "Documents pour un permis de rénovation au Québec",
        "description": "Repérez le formulaire de votre municipalité, rassemblez les pièces de rénovation réellement requises et préparez un dossier de demande à vérifier.",
        "lead": "Un projet de rénovation à Montréal, Québec, Beauharnois ou ailleurs dans la province peut relever d’exigences différentes. La bonne première étape est de vérifier le formulaire et les règles de votre municipalité pour vos travaux précis.",
        "sections": [
            ("Quel permis ou certificat est nécessaire?", """<p>La réponse dépend de l’autorité municipale, du type de bâtiment et des travaux projetés. Communiquez avec le service d’urbanisme ou consultez son site officiel pour déterminer si votre projet requiert un permis, un certificat, une autre autorisation ou aucune de ces démarches. Ne transposez pas les exigences d’une ville à une autre.</p>"""),
            ("Les renseignements qui aident à préparer la demande", """<ul><li>Municipalité, adresse du projet et motif des travaux.</li><li>Description précise : ce qui sera modifié, conservé ou remplacé.</li><li>Référence et version du formulaire municipal applicable.</li><li>Pièces demandées par ce formulaire (par exemple croquis, plans, devis ou proposition de matériaux, si exigés).</li><li>Signature, mandat du propriétaire ou autorisation particulière, si requis.</li></ul><p>Un exemple de pièce n’est pas une exigence automatique. La liste réelle et actuelle de la municipalité fait foi. Les plans nécessitant un professionnel compétent doivent être obtenus auprès de celui-ci.</p>"""),
            ("Exemple fictif : une rénovation qui change de portée", """<p>Vous préparez une rénovation intérieure, puis décidez d’ajouter une modification extérieure. Revenez au formulaire de votre ville pour confirmer si les exigences changent. Même si tous les fichiers de départ sont présents, il faut contrôler à nouveau le dossier à la lumière du projet modifié.</p>"""),
            ("Préparer un dossier municipal dans Cenlio", """<p>Le parcours municipal gratuit permet de sélectionner une municipalité ou un territoire québécois dans le répertoire, de préciser votre motif de rénovation et d’apporter le formulaire en vigueur. Vérifiez les exigences avec vos pièces, puis téléchargez une archive privée si les contrôles sont satisfaits. Le répertoire aide à identifier l’autorité; il n’implique pas que tous les règlements municipaux ont été vérifiés d’avance.</p><p>Cenlio prépare les pièces, ne réalise pas de plans professionnels, ne signe pas, ne dépose pas la demande et ne délivre aucun permis. Confirmez le dossier auprès de votre municipalité avant de commencer les travaux.</p>"""),
        ],
        "sources": [
            ("Gouvernement du Québec : règlement sur les permis et les certificats", "https://www.quebec.ca/habitation-territoire/amenagement-developpement-territoires/amenagement-territoire/guide-prise-decision-urbanisme/reglementation/reglement-permis-certificats-urbanisme"),
        ],
        "cta": "Préparer mon dossier municipal gratuitement", "target": "/?demarches=permis",
    },
    "justificatifs-fiscaux-arc-revenu-quebec": {
        "title": "Réunir les pièces justificatives demandées par l’ARC ou Revenu Québec",
        "seo_title": "Pièces justificatives ARC et Revenu Québec",
        "description": "Méthode de préparation des factures, reçus et autres pièces pour certaines lettres d’examen de l’ARC ou demandes de justificatifs de Revenu Québec.",
        "lead": "Une lettre vous demande de justifier des dépenses? Avant de rassembler vos reçus et factures, vérifiez l’authenticité de la demande, sa période, les pièces demandées et la date limite.",
        "sections": [
            ("1. Identifiez la demande exacte", """<p>Retrouvez le message dans votre compte officiel ou vérifiez son authenticité auprès de l’autorité en utilisant des coordonnées officielles. Notez l’objet, la période, l'échéance et le mode de réponse indiqué. Si des pièces manquent ou que vous risquez de dépasser le délai, contactez directement l’autorité pour connaître les options disponibles.</p><p>Ne partez pas d’une liste générale de dépenses déductibles : l’agent demande des documents relatifs à un dossier et à une période particuliers.</p>"""),
            ("2. Faites correspondre chaque exigence à une pièce", """<p>Préparez une liste simple avec : la demande telle qu’elle figure dans la lettre, le document original qui répond à la demande, la date du document, sa référence et les éléments non vérifiés. Si une facture n’est pas disponible, indiquez-la comme manquante. Vérifiez le format demandé ainsi que les pièces reçues en plusieurs versions.</p>"""),
            ("3. Exemple fictif : des reçus de deux périodes", """<p>Une lettre fictive demande les justificatifs d’une catégorie de dépenses de janvier à mars. Vous trouvez quatre factures, dont une datée d’avril. Ne l’ajoutez pas automatiquement au dossier de la période visée : vérifiez la demande et rattachez chaque pièce à la bonne période. Si la preuve exigée manque, le dossier doit rester à compléter.</p>"""),
            ("4. Ce que le parcours fiscal Cenlio couvre", """<p>Avec un compte gratuit, le parcours prend en charge la préparation documentaire de certaines lettres d’examen de déclaration de particuliers de l’ARC, y compris des dépenses de travailleurs autonomes, et des demandes de pièces liées aux dépenses d’entreprises de Revenu Québec. Vous fournissez les exigences réelles, confirmez les pièces et préparez une archive ZIP lorsque les contrôles sont satisfaits.</p><p>Ce n’est ni une déclaration de revenus, ni un calcul fiscal, ni un service de représentation. Cenlio ne garantit pas l’admissibilité des dépenses ni l’acceptation de la réponse; vous transmettez vous-même selon les modalités de l’autorité. N’inscrivez pas de NAS ou d’identifiant fiscal dans les champs de contexte.</p>"""),
        ],
        "sources": [
            ("ARC : répondre à une demande lors d’un examen", "https://www.canada.ca/fr/agence-revenu/services/impot/particuliers/sujets/tout-votre-declaration-revenus/examen-votre-declaration-revenus-arc/lorsque-vous-nous-repondez.html"),
            ("Revenu Québec : Mon dossier pour les entreprises", "https://www.revenuquebec.ca/fr/entreprises/mon-dossier-pour-les-entreprises/"),
        ],
        "cta": "Préparer mes justificatifs sans abonnement", "target": "/?demarches=fiscal",
    },
}


def _reader_actions(path):
    url = ORIGIN + path
    share = "https://www.facebook.com/sharer/sharer.php?" + urlencode({"u": url})
    email = "mailto:?" + urlencode({"subject": "Un guide Cenlio à découvrir", "body": url}, quote_via=quote)
    return (f'<section class="card"><h2>Utile pour votre équipe?</h2>'
            '<p>Partagez ce guide gratuit avec un collègue ou suivez Cenlio pour retrouver d’autres conseils pratiques.</p>'
            f'<div class="actions"><a href="{escape(share, quote=True)}">Partager sur Facebook</a>'
            f'<a href="{escape(email, quote=True)}">Envoyer le lien par courriel</a></div>'
            f'<p><a href="{FACEBOOK_URL}">Cenlio sur Facebook</a> · <a href="{INSTAGRAM_URL}">Cenlio sur Instagram</a></p>'
            '<p class="small">Une question sur vos documents? <a href="mailto:contactcenlio@gmail.com?subject=Question%20sur%20Cenlio">Écrivez à Cenlio</a>. Ne joignez pas de document confidentiel au premier message.</p></section>')


def _guides_links(exclude=""):
    return '<ul>' + ''.join(
        f'<li><a href="/guides/{slug}">{escape(item["title"])}</a></li>'
        for slug, item in GUIDES.items() if slug != exclude
    ) + '</ul>'


@router.get(BUSINESS_HUB_PATH, response_class=HTMLResponse)
def business_guides_hub():
    body = '<h1>Guides pratiques pour les entrepreneurs et les entreprises du Québec</h1><p class="lead">Apprenez à classer les documents de travail et à préparer vos pièces pour les démarches qui concernent votre entreprise ou votre projet de rénovation. Les guides sont gratuits et accessibles sans compte.</p>'
    for slug in ("preparer-soumission-appel-offres-quebec", "dossier-permis-renovation-quebec",
                 "justificatifs-fiscaux-arc-revenu-quebec", "classer-factures-recus-entreprise"):
        item = GUIDES[slug]
        body += f'<section class="card"><h2><a href="/guides/{slug}">{escape(item["title"])}</a></h2><p>{escape(item["description"])}</p></section>'
    body += f'<section class="card"><h2>Passer de la lecture à vos documents</h2><p>Les <a href="{CONTRACTOR_PATH}">Dossiers IA</a> préparent un brouillon de travail à vérifier. Les démarches officielles sont un parcours distinct et gratuit qui repose sur les exigences réelles de l’autorité.</p><a class="btn" href="/?demarches=1">Préparer une démarche officielle</a></section>'
    body += _reader_actions(BUSINESS_HUB_PATH)
    return shell("Guides pratiques pour entrepreneurs du Québec", BUSINESS_HUB_PATH, body,
                 description="Guides gratuits pour classer les factures et reçus, préparer un appel d’offres, un permis de rénovation ou une demande de pièces fiscales au Québec.")


@router.get('/guides/{slug}', response_class=HTMLResponse)
def business_guide(slug: str):
    item = GUIDES.get(slug)
    if item is None:
        raise HTTPException(status_code=404)
    path = '/guides/' + slug
    body = f'<nav aria-label="Fil d’Ariane"><a href="{BUSINESS_HUB_PATH}">Guides pour les entrepreneurs</a></nav><article><h1>{escape(item["title"])}</h1><p class="lead">{escape(item["lead"])}</p>'
    body += (f'<div class="actions"><a class="btn" href="{item["target"]}">{escape(item["cta"])}</a>'
             '<a href="#guide">Lire le guide</a></div>'
             '<p class="small" id="guide">Le guide est gratuit et accessible sans compte.</p>')
    for title, content in item["sections"]:
        body += f'<section class="card"><h2>{escape(title)}</h2>{content}</section>'
    body += '<section class="card"><h2>Sources officielles à consulter</h2><ul>'
    body += ''.join(f'<li><a href="{escape(url, quote=True)}">{escape(label)}</a></li>' for label, url in item["sources"])
    body += '</ul><p class="small">Consultez les exigences en vigueur propres à votre situation.</p></section></article>'
    body += f'<section class="card"><h2>Travaillez sur votre dossier</h2><a class="btn" href="{item["target"]}">{escape(item["cta"])}</a><p><a href="{CONTRACTOR_PATH}">Découvrir les outils Cenlio pour les entrepreneurs</a></p></section>'
    body += '<section><h2>Autres guides pour votre entreprise</h2>' + _guides_links(exclude=slug) + '</section>'
    body += _reader_actions(path)
    return shell(item["seo_title"], path, body, description=item["description"])
