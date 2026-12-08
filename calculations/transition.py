"""Cash planning, not underwriting. All amounts CAD; dates are cash availability dates."""
from copy import deepcopy
from datetime import date, timedelta
from decimal import Decimal, ROUND_HALF_UP, InvalidOperation

FIELDS = {
    'cash': 'Épargne disponible au départ',
    'sale_price': 'Prix de vente prévu',
    'mortgage_balance': 'Solde à rembourser lors de la vente',
    'sale_fees': 'Frais de vente et pénalité, taxes comprises',
    'purchase_price': 'Prix de la prochaine propriété',
    'down_payment': 'Mise de fonds',
    'deposit': 'Acompte versé avant la signature (inclus dans la mise de fonds)',
    'closing_costs': 'Frais d’achat, taxes et déménagement',
    'bridge': 'Prêt-relais envisagé',
    'bridge_rate': 'Taux annuel du prêt-relais (%)',
    'bridge_fees': 'Frais du prêt-relais',
    'old_monthly': 'Ancienne maison : coût mensuel conservé pendant le chevauchement',
    'new_monthly': 'Nouvelle maison : coût mensuel total',
    'income': 'Revenu mensuel net du ménage',
    'other_monthly': 'Autres dépenses mensuelles du ménage',
}
STATUSES = {'estimated': 'Estimé', 'confirmed': 'Confirmé par le professionnel', 'missing': 'Manquant'}


def money(value):
    return Decimal(str(value)).quantize(Decimal('.01'), rounding=ROUND_HALF_UP)


def validate(raw):
    if not isinstance(raw, dict):
        raise ValueError('Dossier invalide.')
    values, missing = {}, []
    for key, label in FIELDS.items():
        item = raw.get(key, {})
        if not isinstance(item, dict) or item.get('status') not in STATUSES:
            raise ValueError(f'{label} : précisez le statut du chiffre.')
        if item['status'] == 'missing':
            missing.append(key)
            values[key] = None
            continue
        try:
            number = money(item.get('value'))
            if not number.is_finite() or not 0 <= number <= (100 if key == 'bridge_rate' else 100_000_000):
                raise ValueError()
        except (ValueError, TypeError, InvalidOperation):
            raise ValueError(f'{label} : indiquez un montant positif ou nul.') from None
        if item['status'] == 'confirmed' and not str(item.get('source', '')).strip():
            raise ValueError(f'{label} : indiquez la source de confirmation.')
        if len(str(item.get('source', ''))) > 240:
            raise ValueError('La source est trop longue.')
        values[key] = number
    try:
        dates = {key: date.fromisoformat(raw[key]['value']) for key in ('start_date', 'deposit_date', 'purchase_date', 'sale_date')}
        for key in dates:
            item = raw[key]
            if item.get('status') not in {'estimated', 'confirmed'}:
                raise ValueError()
            if item['status'] == 'confirmed' and not str(item.get('source', '')).strip():
                raise ValueError()
        if min(dates['deposit_date'], dates['purchase_date'], dates['sale_date']) < dates['start_date'] or dates['deposit_date'] > dates['purchase_date']:
            raise ValueError()
        if (max(dates.values()) - dates['start_date']).days > 730:
            raise ValueError()
    except (KeyError, TypeError, ValueError):
        raise ValueError('Dates : indiquez une date de départ et des dates de fonds disponibles, dans les deux ans suivants. Une date confirmée exige une source.') from None
    if values['down_payment'] is not None and values['purchase_price'] is not None and values['down_payment'] > values['purchase_price']:
        raise ValueError('La mise de fonds dépasse le prix d’achat.')
    if values['deposit'] is not None and values['down_payment'] is not None and values['deposit'] > values['down_payment']:
        raise ValueError('L’acompte ne peut pas dépasser la mise de fonds totale.')
    if values['bridge'] == 0 and values['bridge_fees']:
        raise ValueError('Les frais du prêt-relais doivent être nuls si aucun prêt-relais n’est envisagé.')
    if values['bridge'] and dates['sale_date'] <= dates['purchase_date']:
        raise ValueError('Un prêt-relais exige ici une vente après l’achat. Mettez le prêt-relais à zéro pour vendre avant ou le même jour.')
    return values, dates, missing


def calculate(raw):
    v, d, missing = validate(raw)
    incomplete = bool(missing)
    # Never convert a missing financial input into a silent zero.
    if incomplete:
        return {'incomplete': True, 'missing': missing, 'events': [], 'minimum_cash': None,
                'gap': None, 'remaining_monthly': None, 'net_sale': None, 'overlap_days': None}
    days = max(0, (d['sale_date'] - d['purchase_date']).days)
    carrying = money(v['old_monthly'] * days / Decimal('30.4375'))
    interest = money(v['bridge'] * v['bridge_rate'] / 100 * days / 365)
    net_sale = v['sale_price'] - v['mortgage_balance'] - v['sale_fees']
    # Purchase before sale on the same date: no assumption of instant notary transfer.
    events = [(d['start_date'], -1, 'Épargne disponible', v['cash'])]
    events += [(d['deposit_date'], -0.5, 'Acompte sur la mise de fonds', -v['deposit'])]
    events += [(d['purchase_date'], 0, 'Prêt-relais envisagé — accord du prêteur requis', v['bridge']),
               (d['purchase_date'], 1, 'Mise de fonds restante et frais d’achat', -(v['down_payment'] - v['deposit'] + v['closing_costs'])),
               (d['purchase_date'], 2, 'Réserve pour le coût de l’ancienne maison pendant le chevauchement', -carrying),
               (d['sale_date'], 3, 'Produit net de vente, après remboursement et frais', net_sale),
               (d['sale_date'], 4, 'Remboursement du prêt-relais, intérêts et frais', -(v['bridge'] + interest + v['bridge_fees']))]
    balance, minimum, timeline = Decimal(0), v['cash'], []
    for day, order, label, amount in sorted(events, key=lambda row: (row[0], row[1])):
        if amount == 0:
            continue
        balance += amount
        minimum = min(minimum, balance)
        timeline.append({'date': day.isoformat(), 'label': label, 'amount': float(money(amount)), 'balance': float(money(balance))})
    return {'incomplete': False, 'missing': [], 'events': timeline,
            'minimum_cash': float(money(minimum)), 'gap': float(max(Decimal(0), -money(minimum))),
            'ending_cash': float(money(balance)), 'net_sale': float(money(net_sale)),
            'overlap_days': days, 'overlap_cost': float(carrying), 'bridge_interest': float(interest),
            'remaining_monthly': float(money(v['income'] - v['new_monthly'] - v['other_monthly']))}


def scenarios(raw):
    base = calculate(raw)
    rows = [('Dates prévues', base)]
    for days in (30, 60, 90):
        changed = deepcopy(raw)
        changed['sale_date']['value'] = (date.fromisoformat(raw['sale_date']['value']) + timedelta(days=days)).isoformat()
        changed['sale_date']['status'] = 'estimated'
        try:
            value = calculate(changed)
        except ValueError:
            value = {'gap': None, 'ending_cash': None, 'remaining_monthly': None}
        rows.append((f'Vente retardée de {days} jours', value))
    if not base['incomplete']:
        changed = deepcopy(raw)
        changed['sale_price'] = {'value': str(money(Decimal(str(raw['sale_price']['value'])) * Decimal('.9'))), 'status': 'estimated', 'source': 'Scénario de baisse de 10 %, pas une prévision'}
        rows.append(('Prix de vente inférieur de 10 %', calculate(changed)))
        changed = deepcopy(raw)
        changed['sale_date']['value'] = (date.fromisoformat(raw['purchase_date']['value']) - timedelta(days=1)).isoformat()
        if date.fromisoformat(changed['sale_date']['value']) >= date.fromisoformat(raw['start_date']['value']):
            changed['bridge']['value'] = 0
            changed['bridge_fees']['value'] = 0
            changed['sale_date']['status'] = 'estimated'
            rows.append(('Vendre un jour avant l’achat', calculate(changed)))
    return rows


def example():
    values = dict(cash=25000, sale_price=450000, mortgage_balance=250000, sale_fees=25000,
                  purchase_price=600000, down_payment=120000, deposit=5000, closing_costs=18000,
                  bridge=120000, bridge_rate=8, bridge_fees=1000, old_monthly=2200,
                  new_monthly=3400, income=8000, other_monthly=3200)
    raw = {key: {'value': value, 'status': 'estimated', 'source': 'Exemple fictif Cenlio'} for key, value in values.items()}
    for key, value in {'start_date': '2027-01-01', 'deposit_date': '2027-01-15', 'purchase_date': '2027-02-01', 'sale_date': '2027-03-01'}.items():
        raw[key] = {'value': value, 'status': 'estimated', 'source': 'Exemple fictif Cenlio'}
    return raw
