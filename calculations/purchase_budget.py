"""Illustrative Quebec owner-occupied, single-unit purchase budget.

Reference rules checked 2026-11-30: CMHC GDS/TDS, Purchase and premiums;
FCAC down payment; Revenu Quebec premium tax effective 2027-01-01.
No credit decision, rental qualification, or borrower data persistence.
"""
from dataclasses import dataclass
from datetime import date
from math import isfinite

from calculations.real_estate import monthly_mortgage_payment


@dataclass(frozen=True)
class BudgetInputs:
    income_annual: float
    down_payment: float
    rate: float
    debts_monthly: float = 0
    taxes_annual: float = 0
    heating_monthly: float = 0
    condo_monthly: float = 0
    insurance_monthly: float = 0
    maintenance_monthly: float = 0
    other_monthly: float = 0
    years: int = 25
    monthly_ceiling: float | None = None


def minimum_down_payment(price):
    if price >= 1_500_000:
        return price * .20
    return min(price, 500_000) * .05 + max(price - 500_000, 0) * .10


def mortgage_details(price, values):
    principal = max(price - values.down_payment, 0)
    ltv = principal / price if price else 0
    premium_rate = 0 if ltv <= .8 + 1e-12 else .028 if ltv <= .85 + 1e-12 else .031 if ltv <= .9 + 1e-12 else .04
    premium = principal * premium_rate
    return principal + premium, premium


def estimate_budget(values, as_of=None):
    numbers = [getattr(values, field) for field in (
        'income_annual', 'down_payment', 'rate', 'debts_monthly', 'taxes_annual',
        'heating_monthly', 'condo_monthly', 'insurance_monthly', 'maintenance_monthly', 'other_monthly')]
    if any(isinstance(x, bool) or not isinstance(x, (int, float)) or not isfinite(x) or x < 0 for x in numbers):
        raise ValueError('Les montants doivent être des nombres positifs ou nuls.')
    if values.income_annual <= 0 or values.down_payment <= 0:
        raise ValueError('Ajoutez un revenu et une mise de fonds supérieurs à zéro.')
    if values.rate > 25 or values.years not in (15, 20, 25):
        raise ValueError('Choisissez un taux entre 0 et 25 % et une durée de 15, 20 ou 25 ans.')
    if values.monthly_ceiling is not None and (not isfinite(values.monthly_ceiling) or values.monthly_ceiling <= 0):
        raise ValueError('Votre limite mensuelle doit être supérieure à zéro.')
    qualifying_rate = max(values.rate + 2, 5.25)
    income_monthly = values.income_annual / 12
    housing_limit = min(income_monthly * .39, income_monthly * .44 - values.debts_monthly)
    fixed_qualification = values.taxes_annual / 12 + values.heating_monthly + .5 * values.condo_monthly
    fixed_actual = (values.taxes_annual / 12 + values.heating_monthly + values.condo_monthly
                    + values.insurance_monthly + values.maintenance_monthly + values.other_monthly)

    def fits(price, personal=False):
        if minimum_down_payment(price) > values.down_payment + 1e-8:
            return False
        loan, _ = mortgage_details(price, values)
        if monthly_mortgage_payment(loan, qualifying_rate, values.years) + fixed_qualification > housing_limit + 1e-8:
            return False
        return not personal or (monthly_mortgage_payment(loan, values.rate, values.years) + fixed_actual <= values.monthly_ceiling + 1e-8)

    def solve(personal=False):
        if not fits(0, personal):
            return 0.0
        low, high = 0.0, values.down_payment * 20 + 1
        for _ in range(90):
            middle = (low + high) / 2
            if fits(middle, personal):
                low = middle
            else:
                high = middle
        return low

    maximum = solve()
    chosen = solve(True) if values.monthly_ceiling is not None else maximum
    loan, premium = mortgage_details(chosen, values)
    payment = monthly_mortgage_payment(loan, values.rate, values.years)
    stress_payment = monthly_mortgage_payment(loan, qualifying_rate, values.years)
    premium_tax_rate = .09975 if (as_of or date.today()) >= date(2027, 1, 1) else .09
    return dict(maximum=maximum, chosen=chosen, qualifying_rate=qualifying_rate,
                mortgage=loan, premium=premium, premium_tax=premium * premium_tax_rate,
                premium_tax_rate=premium_tax_rate, payment=payment,
                monthly_cost=payment + fixed_actual,
                gds=(stress_payment + fixed_qualification) / income_monthly * 100,
                tds=(stress_payment + fixed_qualification + values.debts_monthly) / income_monthly * 100)
