"""Free, session-only maximum purchase budget screen."""
import math
import streamlit as st

from calculations.purchase_budget import BudgetInputs, estimate_budget
from components.sidebar import go_to


def money(value):
    return f"{value:,.0f} $".replace(',', ' ')


def show_purchase_budget():
    st.title('Quel budget pour acheter votre maison?')
    st.write('Estimez le prix maximal à rechercher selon votre revenu, vos dettes et votre mise de fonds. Ajoutez votre limite mensuelle pour voir aussi un budget qui la respecte.')
    st.info('Un repère pour vos recherches, pas une préapprobation. Le prêteur doit vérifier votre dossier et la propriété. Cette estimation vise une maison ou un condo d’un logement que vous habiterez; elle ne qualifie pas les revenus locatifs ni les dossiers commerciaux.')
    st.caption('Premier résultat offert avec votre compte. Premium pour de nouveaux calculs. Les montants ne sont pas enregistrés dans les statistiques.')
    with st.form('purchase_budget_form'):
        left, right = st.columns(2)
        with left:
            income = st.number_input('Revenu brut annuel du ménage ($)', min_value=0.0, value=None, step=5000.0)
            down = st.number_input('Mise de fonds réservée, après vos frais d’achat ($)', min_value=0.0, value=None, step=1000.0)
            debts = st.number_input('Paiements mensuels de dettes ($)', min_value=0.0, value=None, step=50.0, help='Auto, prêts, cartes et autres obligations. Indiquez 0 si aucune; les exigences du prêteur peuvent différer.')
            rate = st.number_input('Taux hypothécaire envisagé (%)', min_value=0.0, max_value=25.0, value=None, step=.05)
            years = st.selectbox('Amortissement', [25, 20, 15], format_func=lambda x: f'{x} ans', filter_mode=None)
        with right:
            taxes = st.number_input('Taxes municipales et scolaires par année ($)', min_value=0.0, value=None, step=100.0)
            heat = st.number_input('Chauffage par mois ($)', min_value=0.0, value=None, step=25.0)
            condo = st.number_input('Frais de condo par mois ($)', min_value=0.0, value=0.0, step=25.0)
            insurance = st.number_input('Assurance habitation par mois ($)', min_value=0.0, value=None, step=25.0)
            maintenance = st.number_input('Entretien et réserve pour travaux par mois ($)', min_value=0.0, value=None, step=25.0)
            other = st.number_input('Autres frais de logement par mois ($)', min_value=0.0, value=0.0, step=25.0, help='Électricité hors chauffage, eau ou autres dépenses. Évitez de compter le chauffage deux fois.')
        ceiling = st.number_input('Votre limite mensuelle pour le logement ($, facultatif)', min_value=0.0, value=None, step=100.0, help='Incluez tous les coûts de logement; cette limite ne représente pas votre revenu restant après les impôts et les autres dépenses de vie.')
        st.caption('Saisissez 0 lorsqu’un coût est réellement nul. Si la propriété est inconnue, indiquez vos hypothèses et refaites le calcul quand vous connaissez ses frais. Aucune prévision de valeur n’est utilisée.')
        submitted = st.form_submit_button('Estimer mon budget maximal', type='primary')
    if not submitted:
        return
    if any(value is None for value in (income, down, debts, rate, taxes, heat, insurance, maintenance)):
        st.warning('Complétez les montants requis, même avec 0 lorsque le montant est nul. Aucune estimation n’est affichée avec des coûts manquants.')
        return
    try:
        result = estimate_budget(BudgetInputs(income, down, rate, debts, taxes, heat, condo, insurance, maintenance, other, years, ceiling))
    except ValueError as error:
        st.error(str(error))
        return
    if result['chosen'] <= 0:
        st.warning('Aucun prix d’achat positif ne respecte les hypothèses saisies. Vérifiez les coûts, les dettes et votre limite mensuelle avec votre prêteur.')
        return
    from components.tool_access import allow_result
    if not allow_result('budget', [income, down, debts, rate, years, taxes, heat, condo, insurance, maintenance, other, ceiling]):
        return
    st.subheader('Votre budget d’achat estimé')
    st.metric('Plafond selon les ratios de référence', money(math.floor(result['maximum'] / 100) * 100))
    if ceiling is not None:
        st.metric('Plafond respectant aussi votre limite mensuelle', money(math.floor(result['chosen'] / 100) * 100))
    st.caption('Plafonds arrondis vers le bas à 100 $. Le détail ci-dessous utilise le résultat avant cet arrondi. Ne prenez pas le plafond comme un objectif à atteindre à tout prix.')
    st.metric('Coût mensuel des frais saisis au prix retenu', money(result['monthly_cost']))
    st.write(f"Hypothèque : {money(result['payment'])}/mois · prêt, prime financée comprise : {money(result['mortgage'])}.".replace("$", r"\$"))
    st.write(f"Prime d’assurance prêt estimée : {money(result['premium'])}. Taxe québécoise sur cette prime : {money(result['premium_tax'])}, à prévoir en plus au comptant, hors mise de fonds.".replace("$", r"\$"))
    st.caption('Le notaire, l’inspection, les droits de mutation, le déménagement et les autres frais d’achat restent à prévoir séparément. Aucun crédit d’impôt, revenu locatif ou remboursement n’est présumé. Votre budget de vie et votre épargne de précaution restent à vérifier.')
    with st.expander('Comment ce budget est calculé'):
        st.write(f"Taux de qualification : {result['qualifying_rate']:.2f} % (le plus élevé entre le taux saisi + 2 points et 5,25 %). Ratios au résultat : logement {result['gds']:.1f} %; logement et dettes {result['tds']:.1f} %.")
        st.write('Repères : 39 % du revenu brut pour hypothèque, taxes, chauffage et 50 % des frais de condo; 44 % en ajoutant les dettes. Pour le coût mensuel réel, 100 % des frais de condo et tous les frais de logement saisis sont inclus.')
        st.write('Mise de fonds minimale : 5 % des premiers 500 000 $, puis 10 % du reste sous 1,5 M$; à partir de 1,5 M$, 20 %. Sous 20 %, la prime standard estimée de 2,8 %, 3,1 % ou 4 % est ajoutée au prêt. Durée limitée à 25 ans; les exceptions et les programmes particuliers ne sont pas modélisés.')
        st.write(f"Taxe sur la prime : {result['premium_tax_rate'] * 100:g} %, selon la date du calcul. Les règles et l’admissibilité doivent être confirmées au moment de l’achat.")
        st.markdown('[Ratios SCHL](https://www.cmhc-schl.gc.ca/professionals/project-funding-and-mortgage-financing/mortgage-loan-insurance/calculating-gds-tds) · [Qualification SCHL](https://www.cmhc-schl.gc.ca/professionals/project-funding-and-mortgage-financing/mortgage-loan-insurance/mortgage-loan-insurance-homeownership-programs/purchase) · [Mise de fonds](https://www.canada.ca/en/financial-consumer-agency/services/mortgages/down-payment.html) · [Primes SCHL](https://www.cmhc-schl.gc.ca/consommateurs/acheter-une-maison/assurance-pret-hypothecaire-pour-les-consommateurs/couts-de-lassurance-pret-hypothecaire-schl) · [Taxe québécoise](https://www.revenuquebec.ca/fr/salle-de-presse/nouvelles-fiscales/details/2026-04-09/uniformisation-du-taux-de-la-taxe-sur-les-primes-dassurance-avec-celui-de-la-tvq/)')
    st.button('Analyser une propriété dans ce budget', on_click=go_to, args=('Analyser',))
    from components.tool_access import show_next_comparison
    show_next_comparison('budget')
