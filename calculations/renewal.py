"""Compare a renewal payment and a complete monthly household budget."""
from math import isfinite
from calculations.real_estate import monthly_mortgage_payment


def renewal_budget(balance, rate, years, current_payment, monthly_income, housing_costs, living_costs, monthly_savings):
    values = (balance, rate, years, current_payment, monthly_income, housing_costs, living_costs, monthly_savings)
    if any(not isinstance(v, (int, float)) or isinstance(v, bool) or not isfinite(v) or v < 0 for v in values):
        raise ValueError('Indiquez des montants positifs ou nuls et complets.')
    if balance <= 0 or not 1 <= years <= 30 or rate > 25 or monthly_income <= 0:
        raise ValueError('Vérifiez le solde, le revenu net, le taux et l’amortissement restant (1 à 30 ans).')
    payment = monthly_mortgage_payment(balance, rate, years)
    delta = payment - current_payment
    return {'payment': payment, 'delta': delta, 'annual_delta': delta * 12,
            'housing_total': payment + housing_costs,
            'remaining': monthly_income - payment - housing_costs - living_costs - monthly_savings}
