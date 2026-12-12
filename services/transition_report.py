"""Client-readable, dated snapshot. Never fetches or guesses market data."""
from datetime import datetime
from zoneinfo import ZoneInfo
from html import escape
from io import BytesIO
from reportlab.lib import colors
from reportlab.lib.pagesizes import LETTER
from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
from reportlab.platypus import SimpleDocTemplate, Paragraph, Spacer, Table, TableStyle, PageBreak, KeepTogether
from calculations.transition import FIELDS, STATUSES, calculate, scenarios
from services.report_service import _register_font

CHECKS = [
    'Prêteur : confirmer le financement, les conditions du prêt-relais, ses frais et sa disponibilité à la date d’achat.',
    'Prêteur : obtenir le solde exact de remboursement, la pénalité et les conditions de transfert de l’hypothèque.',
    'Notaire : confirmer la date où le produit net de vente sera réellement disponible et l’ordre des transferts.',
    'Notaire : confirmer les frais d’achat, droits de mutation, ajustements de taxes et avances nécessaires.',
    'Ménage : prévoir les dépenses oubliées, les coûts du chevauchement et une réserve d’urgence.',
    'Professionnel : confirmer le prix et les dates de vente. Une hypothèse de prix ne constitue pas une estimation marchande.',
]
METHOD = ('Simulation en dollars CA fondée sur les chiffres saisis. Aucun financement n’est accordé par Cenlio. '
          'Le produit net de vente est reçu à la date de disponibilité indiquée. Si les dates sont identiques, '
          'l’achat est payé avant la réception de la vente, par prudence. Le prêt-relais est avancé à l’achat et remboursé à la vente. '
          'Les intérêts sont simples, au nombre réel de jours / 365, sans capitalisation. '
          'Le coût de l’ancienne maison pendant le chevauchement est réservé dès l’achat, au prorata de 30,4375 jours par mois. '
          'Les revenus et dépenses courants ne sont pas ajoutés au calendrier : ils sont présentés séparément dans le budget mensuel. '
          'L’acompte est débité à sa date et déduit de la mise de fonds à payer à l’achat, sans double comptage. Le logement temporaire et les autres paiements anticipés doivent être prévus séparément. '
          'Les frais saisis doivent comprendre leurs taxes. Les résultats ne remplacent pas les confirmations du prêteur et du notaire.')


def cad(value):
    return 'À compléter' if value is None else f'{value:,.2f} $ CA'.replace(',', ' ').replace('.', ',')


def report_pdf(label, inputs, version=1, is_demo=False):
    result = calculate(inputs)
    font = _register_font()
    styles = getSampleStyleSheet()
    for style in styles.byName.values():
        style.fontName = font
    styles.add(ParagraphStyle(name='SmallCenlio', fontName=font, fontSize=8, leading=11, spaceAfter=5))
    def p(text, kind='BodyText'):
        return Paragraph(escape(str(text)), styles[kind])
    story = [p('CENLIO — Vendre pour acheter', 'Title'), p(label, 'Heading2'),
             p(('EXEMPLE FICTIF · ' if is_demo else 'Dossier privé · ') + f'Version {version} · '+datetime.now(ZoneInfo('America/Toronto')).strftime('%Y-%m-%d %H:%M %Z'), 'SmallCenlio'),
             p('Ce document compare des hypothèses. « Confirmé » signifie déclaré confirmé par le professionnel, sans vérification indépendante par Cenlio.', 'SmallCenlio')]
    if '_document_import' in inputs:
        info=inputs['_document_import']
        story.append(p(f"Préparation avec lecture de documents : {info.get('accepted_fields',0)} champ(s) repris après sélection par le professionnel. Sources dans ce rapport. Le temps de lecture exclut le dépôt et la vérification; la reconnaissance d’image peut comporter des erreurs.", 'SmallCenlio'))
    if result['incomplete']:
        story += [p('Dossier incomplet — aucun résultat financier', 'Heading2'), p(', '.join(FIELDS[key] for key in result['missing']))]
    else:
        story += [p('Les points à discuter avec votre client', 'Heading2')]
        for title, key in [('Produit net de vente', 'net_sale'), ('Argent supplémentaire à prévoir au point le plus bas', 'gap'), ('Argent restant après les transactions', 'ending_cash'), ('Reste mensuel après la nouvelle maison et les autres dépenses', 'remaining_monthly')]:
            story.append(p(title + ' : ' + cad(result[key])))
        story += [p('Calendrier de l’argent', 'Heading2')]
        table = [[p('Date'), p('Mouvement'), p('Montant'), p('Solde')]]
        for event in result['events']:
            table.append([p(event['date'], 'SmallCenlio'), p(event['label'], 'SmallCenlio'), p(cad(event['amount']), 'SmallCenlio'), p(cad(event['balance']), 'SmallCenlio')])
        t = Table(table, colWidths=[65,230,105,105], repeatRows=1, hAlign='LEFT')
        t.setStyle(TableStyle([('BACKGROUND',(0,0),(-1,0),colors.HexColor('#eaf1ff')),('VALIGN',(0,0),(-1,-1),'TOP'),('BOTTOMPADDING',(0,0),(-1,-1),8),('LINEBELOW',(0,0),(-1,0),.5,colors.HexColor('#10233f'))]))
        story += [t, p('Scénarios à comparer', 'Heading2')]
        for name, row in scenarios(inputs):
            story.append(p(f'{name} : argent à prévoir {cad(row.get("gap"))} · après les transactions {cad(row.get("ending_cash"))}', 'SmallCenlio'))
    story += [p('À confirmer avant de décider', 'Heading2')]
    story += [p('• '+line, 'SmallCenlio') for line in CHECKS]
    story += [PageBreak(), p('Chiffres, dates et sources', 'Heading2')]
    labels = {**FIELDS, 'start_date': 'Départ du calendrier', 'deposit_date': 'Versement de l’acompte', 'purchase_date': 'Paiement de l’achat', 'sale_date': 'Fonds de vente disponibles'}
    for key, title in labels.items():
        item = inputs[key]
        amount = item.get('value') if key.endswith('_date') else ('À compléter' if item['status']=='missing' else str(item.get('value')) + (' %' if key=='bridge_rate' else ' $ CA'))
        story += [p(title + ' : ' + str(amount), 'SmallCenlio'), p(STATUSES[item['status']] + ' · Source : ' + str(item.get('source') or 'Non renseignée'), 'SmallCenlio')]
    story += [KeepTogether([p('Méthode et limites', 'Heading2'), p(METHOD, 'SmallCenlio'), p('contactcenlio@gmail.com · cenlio.onrender.com', 'SmallCenlio')])]
    out = BytesIO()
    def footer(canvas, doc):
        canvas.setFont(font, 8)
        canvas.drawString(40, 22, 'Cenlio · Hypothèses à confirmer · '+str(doc.page))
    SimpleDocTemplate(out, pagesize=LETTER, leftMargin=40, rightMargin=40, topMargin=36, bottomMargin=40, title='Cenlio — Vendre pour acheter', author='Cenlio').build(story, onFirstPage=footer, onLaterPages=footer)
    return out.getvalue()
