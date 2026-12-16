"""Question-led paths, with a renewal calculator and clear referral boundaries."""
import streamlit as st
from components.sidebar import go_to
from components.tool_access import require_account, allow_result
from calculations.renewal import renewal_budget


def show_questions():
    st.title('Vos questions, vos chiffres')
    st.write('Une maison à acheter, un renouvellement à préparer ou des frais difficiles à comparer? Choisissez votre question.')
    choice = st.selectbox('Qu’est-ce que vous voulez savoir?', [
        'Mon hypothèque augmente : combien me restera-t-il?',
        'Quel est mon budget maximal pour acheter?',
        'Quelle offre hypothécaire me coûte le moins cher?',
        'Cette maison vaut-elle le prix demandé?',
        'Quels frais prévoir au-delà de l’hypothèque?',
        'Quelles municipalités comparer?',
        'Bail, travaux, fiscalité : qui peut me répondre?',
    ], filter_mode=None)
    if choice == 'Mon hypothèque augmente : combien me restera-t-il?':
        _show_renewal()
    elif choice == 'Quel est mon budget maximal pour acheter?':
        st.write('Mon budget estime un prix maximal selon vos revenus, vos dettes, votre mise de fonds et les dépenses de logement. Ajoutez votre limite mensuelle pour garder un repère adapté à votre vie. Le prêteur reste responsable de la préapprobation.')
        st.button('Estimer mon budget d’achat', on_click=go_to, args=('Mon budget',), type='primary')
    elif choice == 'Quelle offre hypothécaire me coûte le moins cher?':
        st.write('Comparez deux offres écrites sur la même durée : paiements, capital remboursé, intérêts, frais, remise et solde restant. Les clauses et votre admissibilité sont à confirmer avec le professionnel.')
        st.button('Comparer mes offres', on_click=go_to, args=('Comparer mes offres',), type='primary')
    elif choice == 'Cette maison vaut-elle le prix demandé?':
        st.write('Le prix affiché et l’évaluation municipale ne suffisent pas pour établir la valeur marchande. Dans Analyser, ImmoValue compare au moins trois ventes admissibles que vous fournissez, avec la superficie habitable. Sans ces données, Cenlio indique que l’estimation est indisponible.')
        st.button('Analyser la propriété et ses comparables', on_click=go_to, args=('Analyser',), type='primary')
    elif choice == 'Quels frais prévoir au-delà de l’hypothèque?':
        st.write('Pour le budget mensuel : taxes municipales et scolaires, chauffage, assurances, entretien, frais de condo et autres dépenses. À l’achat : inspection, notaire, droits de mutation, déménagement et, si applicable, taxe sur la prime d’assurance prêt. Saisissez les coûts propres à votre projet; aucune moyenne ne remplace une soumission.')
        st.button('Mettre mes frais dans une analyse', on_click=go_to, args=('Analyser',), type='primary')
    elif choice == 'Quelles municipalités comparer?':
        st.write('Comparez les indicateurs municipaux officiels disponibles pour deux à quatre villes. Ils ne représentent pas les prix de vente actuels et ne prédisent pas la hausse d’une maison.')
        st.button('Comparer les municipalités', on_click=go_to, args=('Marché',), type='primary')
    else:
        st.write('Les chiffres peuvent aider à préparer une discussion, mais ils ne règlent pas un litige, une admissibilité au crédit, un problème de bâtiment ou un dossier fiscal.')
        st.link_button('Bail, loyer et recours : Tribunal administratif du logement', 'https://www.tal.gouv.qc.ca/fr/')
        st.link_button('Renouvellement : guide de l’Agence de la consommation', 'https://www.canada.ca/fr/agence-consommation-matiere-financiere/services/hypotheques/renouveler-hypotheque.html')
        st.write('Pour une infiltration : faites vérifier le bâtiment sur place. Pour un refinancement : consultez le prêteur ou un courtier hypothécaire. Pour la fiscalité d’un changement d’usage : faites vérifier votre situation par un professionnel fiscal. Cenlio ne recommande pas de fournisseur sans vérification.')


def _show_renewal():
    st.subheader('Mon budget après le renouvellement')
    st.write('Comparez votre paiement actuel au paiement estimé au nouveau taux, puis voyez ce qui reste après les dépenses et l’épargne que vous saisissez.')
    if not require_account('Mes questions'):
        return
    st.caption('Premier résultat offert. Premium pour tester de nouveaux chiffres. Les montants restent dans cette session, hors statistiques.')
    with st.form('renewal_budget'):
        balance = st.number_input('Solde prévu au renouvellement ($)', min_value=0., value=None, step=1000.)
        current = st.number_input('Paiement hypothécaire actuel par mois ($)', min_value=0., value=None, step=50.)
        rate = st.number_input('Nouveau taux envisagé (%)', min_value=0., max_value=25., value=None, step=.05)
        years = st.number_input('Amortissement restant (années)', min_value=1, max_value=30, value=20)
        income = st.number_input('Revenu net mensuel du ménage après impôts ($)', min_value=0., value=None, step=100.)
        costs = st.number_input('Autres coûts de logement par mois ($)', min_value=0., value=None, step=50., help='Taxes annuelles divisées par 12, assurance, chauffage, condo, entretien et réserve de travaux. Excluez l’hypothèque.')
        living = st.number_input('Autres dépenses et dettes par mois ($)', min_value=0., value=None, step=50., help='Épicerie, transport, prêts, cartes, garde et toutes vos autres dépenses. Excluez les frais de logement déjà inscrits.')
        savings = st.number_input('Épargne mensuelle à préserver ($)', min_value=0., value=None, step=50.)
        submitted = st.form_submit_button('Voir mon budget après renouvellement', type='primary')
    if not submitted:
        return
    values = [balance, rate, years, current, income, costs, living, savings]
    if any(v is None for v in values):
        st.warning('Complétez chaque montant. Inscrivez 0 seulement lorsque le coût est réellement nul.')
        return
    try:
        result = renewal_budget(*values)
    except ValueError as error:
        st.warning(str(error))
        return
    if not allow_result('renewal', values):
        return
    money = lambda v: f'{v:,.0f} $'.replace(',', ' ')
    st.metric('Nouveau paiement estimé par mois', money(result['payment']))
    st.metric('Écart mensuel avec votre paiement actuel', money(result['delta']))
    st.metric('Écart sur 12 mois', money(result['annual_delta']))
    st.metric('Total mensuel de logement saisi', money(result['housing_total']))
    st.metric('Reste après les dépenses et l’épargne saisies', money(result['remaining']))
    if result['remaining'] < 0:
        st.warning('Avec ces chiffres, les sorties dépassent le revenu net. Vérifiez les dépenses et discutez des options avec votre prêteur avant de vous engager.')
    st.caption('Simulation à taux constant, paiements mensuels et capitalisation semestrielle. Aucun nouveau financement, frais de transfert, pénalité, assurance de prêt ou changement futur de taux n’est ajouté. Ce calcul ne décide pas s’il faut vendre ou conserver la propriété. Prolonger l’amortissement peut augmenter les intérêts totaux.')
    st.link_button('Préparer mon renouvellement : guide officiel', 'https://www.canada.ca/fr/agence-consommation-matiere-financiere/services/hypotheques/renouveler-hypotheque.html')
