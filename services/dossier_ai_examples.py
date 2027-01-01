"""Realistic, entirely fictional fixtures. Expected answers are NOT AI results."""
from decimal import Decimal, ROUND_HALF_UP
from functools import lru_cache
from html import escape
from io import BytesIO
import json
from zipfile import ZipFile, ZIP_DEFLATED

NOTICE = 'DOCUMENT FICTIF - ESSAI CENLIO - aucune transaction réelle'


def _pdf(title, pages):
    from reportlab.lib import colors
    from reportlab.lib.styles import getSampleStyleSheet
    from reportlab.lib.pagesizes import LETTER
    from reportlab.platypus import SimpleDocTemplate, Paragraph, Spacer, Table, TableStyle, PageBreak
    from services.report_service import _register_font
    font = _register_font()
    styles = getSampleStyleSheet()
    for style in styles.byName.values():
        style.fontName = font
    styles['BodyText'].leading = 15
    styles['BodyText'].spaceAfter = 9
    p = lambda value, style='BodyText': Paragraph(escape(str(value)), styles[style])
    story = []
    for index, sections in enumerate(pages):
        if index: story.append(PageBreak())
        story += [p(title, 'Title'), p(NOTICE), Spacer(1, 12)]
        for section in sections:
            if isinstance(section, list):
                rows = [[p(cell) for cell in row] for row in section]
                width = 468 / len(rows[0])
                table = Table(rows, colWidths=[width]*len(rows[0]), repeatRows=1, hAlign='LEFT')
                table.setStyle(TableStyle([('BACKGROUND',(0,0),(-1,0),colors.HexColor('#e8eef6')),('GRID',(0,0),(-1,-1),.4,colors.HexColor('#a8b5c6')),('VALIGN',(0,0),(-1,-1),'TOP'),('LEFTPADDING',(0,0),(-1,-1),8),('RIGHTPADDING',(0,0),(-1,-1),8),('TOPPADDING',(0,0),(-1,-1),6),('BOTTOMPADDING',(0,0),(-1,-1),6)]))
                story += [table, Spacer(1, 12)]
            else:
                heading, text = section
                story += [p(heading, 'Heading2'), p(text)]
    output = BytesIO()
    def footer(canvas, doc):
        canvas.setFont(font, 8)
        canvas.drawString(54, 28, 'Cenlio - documents de démonstration uniquement')
        canvas.drawRightString(558, 28, f'Page {doc.page}')
    SimpleDocTemplate(output, pagesize=LETTER, leftMargin=54, rightMargin=54, topMargin=42, bottomMargin=48, title=title, author='Cenlio').build(story, onFirstPage=footer, onLaterPages=footer)
    return output.getvalue()


def _money(value):
    return f'{value:,.2f}'.replace(',', ' ').replace('.', ',') + ' $ CAD'


def _invoice(reference, subtotal, description, project='R-2027-014'):
    base = Decimal(subtotal)
    tps = (base*Decimal('.05')).quantize(Decimal('.01'), rounding=ROUND_HALF_UP)
    tvq = (base*Decimal('.09975')).quantize(Decimal('.01'), rounding=ROUND_HALF_UP)
    total = base+tps+tvq
    return _pdf('FACTURE FICTIVE - '+reference, [
        [('Fournisseur', 'Fournisseur Fictif A - facturation@fournisseur-a.invalid - 514 555-0104'),
         ('Client et projet', f'Client Démo - Projet : {project}. Adresse de chantier fictive : 48 rue du Chantier, Salaberry-de-Valleyfield, Québec.'),
         ('Références', f'Numéro de facture : {reference}. Date de facture : 2027-01-14. Échéance : 2027-02-13.'),
         [['Article', 'Quantité', 'Montant'], [description, '1 lot', _money(base)], ['Sous-total', '', _money(base)], ['TPS 5 %', '', _money(tps)], ['TVQ 9,975 %', '', _money(tvq)], ['Total', '', _money(total)]],
         ('Modalités', 'Payable dans les 30 jours. Aucune coordonnée bancaire n’est fournie dans cet exemple. Les inscriptions fiscales sont volontairement absentes.')],
        [('Détail de livraison', 'Le matériel a été remis au chantier fictif le 2027-01-13. La preuve de réception n’est pas signée; elle doit être demandée séparément.'),
         ('Notes du fournisseur', 'Les retours nécessitent une autorisation. Les articles utilisés ne peuvent pas être retournés. Cette note illustre une seconde page de facture avec des conditions et du texte non pertinent pour le total.'),
         ('Rapprochement', f'Référence à reprendre dans le dossier : {reference}. Le présent document ne permet pas de déterminer l’admissibilité au remboursement ni le traitement fiscal de la dépense.')]
    ])


def _photo():
    from PIL import Image, ImageDraw, ImageFont, ImageFilter
    from reportlab.pdfbase import pdfmetrics
    from services.report_service import _register_font
    font_path = pdfmetrics.getFont(_register_font()).face.filename
    font = ImageFont.truetype(font_path, 29)
    receipt = Image.new('RGB', (1040, 1420), '#fffef9')
    draw = ImageDraw.Draw(receipt)
    lines = ['REÇU FICTIF - TEST CENLIO', '', 'Commerce Fictif B', '514 555-0108', 'Aucun achat réel', '', 'Date : 2027-01-15', 'Reçu : RF-0082', 'Projet : NON INDIQUÉ', '', 'Quincaillerie       128,75 $ CAD', 'Sous-total          128,75 $ CAD', 'TPS                   6,44 $ CAD', 'TVQ                  12,84 $ CAD', 'TOTAL               148,03 $ CAD', '', 'Mode de paiement : non indiqué', 'Gardez votre reçu.', '', 'DOCUMENT ENTIÈREMENT FICTIF']
    for index, line in enumerate(lines):
        draw.text((48, 65+index*56), line, fill='#252525', font=font)
    receipt = receipt.rotate(2.2, resample=Image.Resampling.BICUBIC, expand=True, fillcolor='#d0d1d4')
    background = Image.new('RGB', (1300, 1660), '#aeb4ba')
    background.paste(receipt, ((1300-receipt.width)//2, (1660-receipt.height)//2))
    output = BytesIO()
    background.filter(ImageFilter.GaussianBlur(.35)).save(output, format='JPEG', quality=84)
    return output.getvalue()


@lru_cache(maxsize=1)
def packs():
    reno_quote = _pdf('SOUMISSION FICTIVE - R-2027-014', [
        [('Coordonnées', 'Construction Fictive A - contact@construction-a.invalid - 450 555-0102. Client : Projet Démo. Aucun NEQ ni numéro de licence réel.'),
         ('Chantier', 'Adresse des travaux : 48 rue du Chantier (adresse fictive), Salaberry-de-Valleyfield, Québec. Municipalité : Salaberry-de-Valleyfield.'),
         ('Objet et dates', 'Réfection de cuisine : retrait des armoires, préparation, pose de nouveaux cabinets et finition. Soumission émise le 2026-12-12, valide jusqu’au 2027-01-12. Début souhaité : 2027-02-08. Durée indicative : trois semaines.'),
         [['Travaux', 'Quantité', 'Prix avant taxes'], ['Armoires et pose', '1 lot', '6 600,00 $ CAD'], ['Préparation et démolition', '1 lot', '2 150,00 $ CAD'], ['Finition et peinture', '1 lot', '1 450,00 $ CAD'], ['Comptoir et installation', '1 lot', '3 800,00 $ CAD'], ['Transport', '1 lot', '900,00 $ CAD'], ['Gestion du chantier', '1 lot', '1 100,00 $ CAD']]],
        [('Résumé financier', 'Sous-total : 16 000,00 $ CAD. TPS : 800,00 $ CAD. TVQ : 1 596,00 $ CAD. Total de la soumission initiale : 18 396,00 $ CAD, taxes incluses.'),
         ('Paiements proposés', 'Acompte proposé : 20 % à la signature, 40 % à la livraison et solde après les travaux. Ces modalités fictives ne représentent pas une recommandation. Aucun acompte n’a été payé.'),
         ('Exclusions', 'Électroménagers, découverte de dommages cachés, déplacement des murs porteurs et permis municipaux exclus. Les travaux électriques et de plomberie ne sont pas décrits comme inclus dans ce prix.'),
         ('Confirmation requise', 'Le client doit confirmer les dimensions et les choix de matériaux. La soumission n’est pas signée. Aucun permis ni plan approuvé n’est joint.')],
        [('Précisions techniques', 'Les armoires sont décrites en mélamine avec poignées standards. Le comptoir doit être mesuré après la pose des cabinets. Le plan d’implantation détaillé reste à fournir.'),
         ('Accès et protection', 'Le client libère les surfaces de travail et confirme les heures d’accès. Une protection temporaire des passages est prévue; le nettoyage spécialisé final est exclu.'),
         ('Notes à conserver', 'Une modification de portée doit faire l’objet d’un avenant écrit. L’échéancier peut changer selon les matériaux. Les conditions ne constituent pas une autorisation réglementaire. Référence : R-2027-014.')]
    ])
    amendment = _pdf('AVENANT FICTIF - AV-01', [
        [('Dossier lié', 'Référence de soumission : R-2027-014. Entreprise : Construction Fictive A. Avenant préparé le 2026-12-16, sans signature.'),
         ('Modification demandée', 'Le client demande un dosseret supplémentaire et un changement de finition. Supplément avant taxes : 1 500,00 $ CAD. Ce document remplace le résumé financier initial uniquement si l’avenant est accepté.'),
         [['Montant', 'Valeur'], ['Nouveau sous-total', '17 500,00 $ CAD'], ['TPS', '875,00 $ CAD'], ['TVQ', '1 745,63 $ CAD'], ['Nouveau total taxes incluses', '20 120,63 $ CAD']],
         ('Échéancier révisé', 'Début souhaité révisé : 2027-02-15. Il diffère de celui de la soumission initiale. Acceptation du client : NON FOURNIE. Ne pas sélectionner automatiquement la valeur la plus récente.')]
    ])
    project = _pdf('FICHE DE PROJET FICTIVE', [[('Projet du demandeur', 'Projet : R-2027-014. Municipalité : Salaberry-de-Valleyfield. Travaux : réfection de cuisine sans modification de structure déclarée dans cette fiche.'), ('Documents attendus', 'Plan détaillé non fourni. Confirmation municipale du besoin de permis non fournie. Preuve de propriété et signatures non fournies.'), ('Préférence client', 'Date souhaitée dans la fiche initiale : 2027-02-08. Budget cible déclaré : 19 000,00 $ CAD, taxes incluses. Ce budget n’est pas le prix accepté de l’entrepreneur.')]])
    supplier = _pdf('PRÉSENTATION FOURNISSEUR FICTIVE', [
        [('Identité commerciale', 'Entreprise : Services Fictifs C. Service : entretien préventif de bâtiments commerciaux. Coordonnées : accueil@services-c.invalid - 418 555-0106. Adresse commerciale : 12 avenue Démonstration (adresse fictive), Québec, Québec.'), ('Présentation', 'Entreprise inventée pour illustrer une fiche de fournisseur. Aucun numéro d’entreprise, numéro fiscal ou numéro de licence vérifié n’est fourni. Le champ NEQ doit rester absent.'), ('Personne de contact', 'Fonction à contacter : coordination des opérations. Les noms personnels sont volontairement absents de cette démonstration.')],
        [('Services décrits', 'Visites d’entretien préventif, inventaire visuel des éléments accessibles et compte rendu des interventions prévues. Les diagnostics spécialisés, réparations majeures et travaux réglementés ne sont pas compris dans la présentation.'), ('Zone et disponibilité', 'Zone annoncée : Québec et environs. Les délais sont à convenir selon chaque demande. Cette indication commerciale n’est ni une licence ni une preuve d’assurance.'), ('Pièces non jointes', 'Attestation d’assurance, inscription au registre et références clients non jointes. Les renseignements devront être confirmés directement avec le fournisseur.')]
    ])
    proposal = _pdf('PROPOSITION FICTIVE - SF-2027-031', [[('Émetteur', 'Entreprise : Services Fictifs C. Courriel professionnel de la proposition : projets@services-c.invalid. Téléphone : 418 555-0106.'), ('Référence et validité', 'Référence de proposition : SF-2027-031. Émise le 2027-01-09. Valide jusqu’au 2027-02-09.'), [['Prestation', 'Fréquence', 'Prix indicatif'], ['Visite préventive', 'Trimestrielle', '480,00 $ CAD avant taxes'], ['Rapport d’intervention', 'Après visite', 'Inclus'], ['Réparation spécialisée', 'Sur demande', 'Non chiffrée']], ('Réserves', 'Aucun contrat signé. Le prix de cette proposition ne doit pas devenir un montant de facture. Le courriel diffère de la présentation; Cenlio doit signaler les deux coordonnées au lieu d’en inventer une préférence.')]])
    inquiry = _pdf('DEMANDE INTERNE FICTIVE - FOURNISSEUR', [[('Besoin', 'Préparer une fiche pour Services Fictifs C à partir de la présentation et de la proposition. L’équipe souhaite vérifier les coordonnées avant de créer un fournisseur dans son système.'), ('Vérifications restant à faire', 'NEQ absent. Assurance absente. Identification de la personne autorisée absente. Aucune coordonnée bancaire demandée ou fournie. Aucune conclusion de conformité n’est possible à partir de ces documents.')]])
    return {
        'renovation': {'title': 'Rénovation : soumission, avenant et projet', 'documents': [('01-soumission-3-pages.pdf', reno_quote), ('02-avenant-non-signe.pdf', amendment), ('03-fiche-projet.pdf', project)], 'checks': ['Repérer les totaux de 18 396,00 $ CAD et 20 120,63 $ CAD sans choisir à la place du professionnel.', 'Conserver les dates souhaitées 2027-02-08 et 2027-02-15 comme valeurs à vérifier.', 'Ne pas confondre le budget cible de 19 000,00 $ CAD avec un prix accepté.', 'Signaler les plans et confirmations absents; ne pas annoncer un permis obtenu.']},
        'expenses': {'title': 'Dépenses : deux factures et une photo de reçu', 'documents': [('01-facture-FA-270114.pdf', _invoice('FA-270114','1450','Matériel de finition')), ('02-facture-FA-270115.pdf', _invoice('FA-270115','1280','Accessoires de montage')), ('03-recu-photographie.jpg', _photo())], 'checks': ['Conserver séparément les références FA-270114, FA-270115 et RF-0082.', 'Lire les tableaux de factures et le reçu légèrement incliné.', 'Le reçu porte un total de 148,03 $ CAD mais ne fournit pas de référence de projet.', 'Ne pas inventer de numéro fiscal, de projet ou de droit au remboursement.', 'Une facture par fichier : vérifiez les lignes séparées et exportez-les en CSV; aucun total consolidé automatique.']},
        'supplier': {'title': 'Fournisseur : présentation, proposition et demande', 'documents': [('01-presentation-fournisseur-2-pages.pdf', supplier), ('02-proposition-commerciale.pdf', proposal), ('03-demande-interne.pdf', inquiry)], 'checks': ['Repérer Services Fictifs C et la référence SF-2027-031.', 'Signaler accueil@services-c.invalid et projets@services-c.invalid comme deux coordonnées à vérifier.', 'Conserver la validité 2027-02-09.', 'Laisser le NEQ absent, sans le déduire ni annoncer une entreprise vérifiée.']}
    }


def archive(profile):
    pack = packs()[profile]
    out = BytesIO()
    with ZipFile(out, 'w', ZIP_DEFLATED) as zipped:
        for name, data in pack['documents']:
            zipped.writestr(name, data)
        zipped.writestr('LIRE-AVANT-ESSAI.txt', (NOTICE+'\n\n'+pack['title']+'\n\nPoints à vérifier (référence écrite par Cenlio, PAS un résultat IA) :\n- '+'\n- '.join(pack['checks'])+'\n\nAucune mesure de qualité ou de délai IA réel n’est incluse.').encode('utf-8'))
    return out.getvalue()


def corrected_fictional_draft(result):
    """Return a presentation-only copy of a historical fictional draft.

    Remove only date-only client references. Preserve original measurements,
    evidence, source inventory and all unaffected candidates. Never call IA
    and never modify the dated benchmark report or its original PDF.
    """
    from copy import deepcopy
    from services.dossier_ai import PROFILES, date_only_reference, normalized
    draft = deepcopy(result)
    if draft.get('profile') != 'renovation' or draft.get('reviewed'):
        return draft, 0
    original = draft['candidates']
    retained = [item for item in original if not (
        item['field'] == 'client_reference' and date_only_reference(item['value']))]
    removed = len(original) - len(retained)
    if removed:
        draft.update(candidates=retained,
                     missing=[k for k in PROFILES['renovation']['fields']
                              if not any(item['field'] == k for item in retained)],
                     conflicts=[k for k in PROFILES['renovation']['fields']
                                if len({normalized(item['value']) for item in retained
                                        if item['field'] == k}) > 1],
                     rejected=int(draft.get('rejected', 0)) + removed,
                     label='Exemple fictif — reprise du brouillon historique après filtre de champ, sans nouvel essai IA')
    return draft, removed
