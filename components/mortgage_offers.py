"""Consumer-facing comparison of costs, not a lender recommendation."""
import streamlit as st
from calculations.mortgage_offers import MortgageOffer, compare_offers
from components.tool_access import require_account, allow_result


def money(value):
    return f'{value:,.2f} $'.replace(',', ' ').replace('.', ',')


def _offer_fields(label):
    st.subheader('Offre ' + label)
    rate = st.number_input('Taux fixe annuel (%)', min_value=0., max_value=25., value=None, step=.05, key='offer_rate_'+label)
    years = st.number_input('Amortissement (années)', min_value=1, max_value=30, value=25, key='offer_years_'+label)
    fees = st.number_input('Frais payés comptant ($)', min_value=0., value=None, step=100., key='offer_fees_'+label,
                           help='Tous les frais de cette option : transfert, notaire, évaluation et pénalité confirmée, s’il y a lieu. Indiquez 0 si aucun. Aucun frais n’est présumé ou financé.')
    credit = st.number_input('Remise comptant confirmée ($)', min_value=0., value=None, step=100., key='offer_credit_'+label,
                             help='Indiquez 0 sans remise. Vérifiez les conditions et un éventuel remboursement si vous quittez le prêt. Seul le montant net saisi est utilisé.')
    return rate, years, fees, credit


def show_mortgage_offers():
    st.title('Comparez le vrai coût de deux offres hypothécaires')
    st.write('Comparez les paiements, les intérêts, les frais et le solde à rembourser à la fin d’une même durée. Utilisez les chiffres de deux offres écrites pour un même montant de prêt.')
    st.info('Ce calcul compare deux prêts à taux fixe, avec paiements mensuels et capitalisation semestrielle. Aucun taux du marché n’est fourni. Il ne confirme pas votre admissibilité et ne choisit pas un prêteur.')
    with st.expander('Voir un exemple sans compte'):
        example = compare_offers(100000, 12, MortgageOffer(4, 25, 5000, 0), MortgageOffer(4.5, 25, 0, 0))
        st.caption('Exemple fictif : prêt de 100 000 dollars, amortissement de 25 ans, terme de 12 mois. A : taux fixe de 4 %, frais comptant de 5 000 dollars. B : taux fixe de 4,5 %, aucun frais. Aucune remise. Ce ne sont pas des taux ou offres du marché.')
        st.table([{'Repère': label, 'Offre A': money(example['first'][key]), 'Offre B': money(example['second'][key])}
                  for label, key in [('Paiement mensuel', 'payment'), ('Intérêts + frais sur 12 mois', 'financing_cost'), ('Solde restant', 'remaining')]])
        st.write('Comparez les frais et le solde avec le paiement mensuel. Cet exemple n’utilise aucun de vos renseignements.')
    if not require_account('Comparer mes offres'):
        return
    st.caption('Un premier résultat offert avec votre compte. Premium pour comparer de nouveaux chiffres. Les montants restent dans cette session, hors statistiques.')
    with st.form('mortgage_offers_form'):
        principal = st.number_input('Montant du prêt, identique pour les deux offres ($)', min_value=0., value=None, step=1000.)
        months = st.selectbox('Durée du terme à comparer, identique pour les deux offres', [12, 24, 36, 48, 60], format_func=lambda n: f'{n // 12} an(s)', filter_mode=None)
        left, right = st.columns(2)
        with left:
            first = _offer_fields('A')
        with right:
            second = _offer_fields('B')
        st.caption('Utilisez une durée pour laquelle les deux taux sont fixes et garantis. Les frais sont payés comptant, jamais ajoutés au prêt. Les coûts d’assurance prêt éventuels doivent déjà être inclus dans le montant commun du prêt; aucune prime n’est estimée ici.')
        submitted = st.form_submit_button('Comparer mes deux offres', type='primary')
    if not submitted:
        return
    if any(v is None for v in (principal, *first, *second)):
        st.warning('Complétez les montants requis. Inscrivez 0 pour des frais ou une remise réellement nuls.')
        return
    try:
        result = compare_offers(principal, months, MortgageOffer(*first), MortgageOffer(*second))
    except ValueError as error:
        st.warning(str(error))
        return
    if not allow_result('offers', result['inputs']):
        return
    from components.usage_measurement import measure
    measure('offers_completed')
    a, b = result['first'], result['second']
    st.subheader('Votre comparaison sur la même durée')
    st.table([{'Repère': label, 'Offre A': money(a[key]), 'Offre B': money(b[key])} for label, key in [
        ('Paiement mensuel estimé', 'payment'), ('Total des paiements du terme', 'payments'),
        ('Capital remboursé', 'capital_repaid'), ('Intérêts du terme', 'interest'),
        ('Frais comptant saisis', 'fees'), ('Remise comptant saisie', 'credit'),
        ('Coût de financement : intérêts + frais − remise', 'financing_cost'),
        ('Sorties comptant : paiements + frais − remise', 'cash_out'),
        ('Solde restant à la fin du terme', 'remaining'),
    ]])
    difference = a['financing_cost'] - b['financing_cost']
    if abs(difference) < .01:
        st.info('Les coûts de financement modélisés sont équivalents avec ces chiffres.')
    else:
        cheaper = 'B' if difference > 0 else 'A'
        st.write(f"Sur cette durée, l’offre {cheaper} a un coût de financement modélisé inférieur de {money(abs(difference))}.".replace('$', r'\$'))
    st.caption('Le capital remboursé devient de l’équité : il reste distingué des intérêts. Les résultats sont nominaux, sans actualisation ni arrondi contractuel mensuel. Une mensualité plus basse peut laisser un solde plus élevé. Aucun changement de taux, remboursement anticipé, revenu fiscal ou frais non saisi n’est ajouté.')
    with st.expander('Les questions à poser avant de choisir'):
        st.write('Quelles sont les conditions de remboursement anticipé, les pénalités, la transférabilité et les conditions de la remise? Les frais sont-ils tous inclus dans les offres écrites? Si vous pensez vendre ou quitter le prêt avant la fin du terme, faites chiffrer cette situation par le prêteur ou le courtier avant de comparer.')
        st.write('Les clauses et la souplesse du prêt ne sont pas notées par Cenlio. Le coût le plus bas dans ce tableau ne constitue pas une recommandation personnalisée.')
        st.link_button('Comprendre le rôle du courtier hypothécaire — AMF', 'https://lautorite.qc.ca/grand-public/finances-personnelles/prets-hypothecaires/le-courtier-hypothecaire-residentiel')
    from components.tool_access import show_next_comparison
    show_next_comparison('offers')
