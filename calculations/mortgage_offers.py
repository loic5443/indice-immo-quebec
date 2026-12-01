"""Compare two user-entered, fixed-rate Canadian monthly mortgage offers.

No lender selection, live rate, eligibility decision or assumed penalties.
Fees are paid in cash; both offers start with the same principal.
"""
from dataclasses import dataclass, asdict
from math import isfinite
from calculations.real_estate import monthly_mortgage_payment


@dataclass(frozen=True)
class MortgageOffer:
    rate: float
    amortization_years: int
    cash_fees: float
    cash_credit: float


def project_offer(principal, months, offer):
    amounts = [principal, offer.rate, offer.cash_fees, offer.cash_credit]
    if any(isinstance(v, bool) or not isinstance(v, (int, float)) or not isfinite(v) or v < 0 for v in amounts):
        raise ValueError('Complétez les montants avec des nombres positifs ou nuls.')
    if principal <= 0 or not 0 <= offer.rate <= 25:
        raise ValueError('Le prêt doit être positif et le taux doit être compris entre 0 et 25 %.')
    if (isinstance(offer.amortization_years, bool) or not isinstance(offer.amortization_years, int)
            or not 1 <= offer.amortization_years <= 30):
        raise ValueError('L’amortissement doit être un nombre entier de 1 à 30 ans.')
    if isinstance(months, bool) or not isinstance(months, int) or not 1 <= months <= min(120, offer.amortization_years * 12):
        raise ValueError('La durée comparée doit respecter l’amortissement et ne pas dépasser 120 mois.')
    payment = monthly_mortgage_payment(principal, offer.rate, offer.amortization_years)
    monthly_rate = (1 + offer.rate / 200) ** (1 / 6) - 1
    balance, interest, payments = float(principal), 0., 0.
    for _ in range(months):
        monthly_interest = balance * monthly_rate
        actual_payment = min(payment, balance + monthly_interest)
        balance = max(0., balance + monthly_interest - actual_payment)
        interest += monthly_interest
        payments += actual_payment
    return {
        'payment': payment, 'remaining': balance, 'interest': interest,
        'capital_repaid': principal - balance, 'payments': payments,
        'fees': offer.cash_fees, 'credit': offer.cash_credit,
        'financing_cost': interest + offer.cash_fees - offer.cash_credit,
        'cash_out': payments + offer.cash_fees - offer.cash_credit,
    }


def compare_offers(principal, months, first, second):
    return {'first': project_offer(principal, months, first),
            'second': project_offer(principal, months, second),
            'inputs': [principal, months, asdict(first), asdict(second)]}
