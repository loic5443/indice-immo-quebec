"""A clear paid offer, with benefits and limits beside the purchase action."""
import streamlit as st
from components.account import current_user, is_authenticated
from components.sidebar import go_to
from data.database import DATABASE_PATH
from services.entitlements_service import can_use, quota_is_enforced
from components.billing import available_offer, handle_billing_return, show_billing_actions, _open_account_for_premium
from services.premium_interest_service import has_premium_interest, set_premium_interest
from services.billing_service import BillingError, billing_config

def _free_estimation_limit(quota_enforced):
    return ("Une estimation ImmoValue complète par mois", "1 complète / mois lorsque calculable") if quota_enforced else ("Quota mensuel désactivé pendant la bêta", "Quota bêta désactivé · estimations lorsque calculables")

def _open_pro_examples():
    st.session_state['dossier_examples_open'] = True
    go_to('Dossiers IA')


def show_premium():
    user = current_user() if is_authenticated() else None
    st.title('Les offres Cenlio pour votre entreprise')
    handle_billing_return(user, DATABASE_PATH)
    st.write("Choisissez selon votre besoin : constituer gratuitement vos pièces officielles ou préparer régulièrement des dossiers de travail à partir de vos documents.")
    with st.container(key="offer_comparison"):
        free, professional = st.columns(2, gap="medium", vertical_alignment="top")
        with free:
            with st.container(border=True):
                st.markdown('<p class="cenlio-plan-kicker">ACCÈS GRATUIT</p>',unsafe_allow_html=True)
                st.subheader('Démarches officielles — accès sans abonnement')
                st.markdown('<p class="cenlio-plan-price">0 CAD <small>avec un compte gratuit</small></p>',unsafe_allow_html=True)
                st.write('Préparez vos pièces pour les appels d’offres publics, les permis municipaux de rénovation partout au Québec et certaines demandes de justificatifs fiscaux de l’ARC ou de Revenu Québec.')
                st.markdown("- Liste des exigences réelles et pièces correspondantes.\n- Contrôles de présence, de format et de vos confirmations.\n- Export d’une archive ZIP si les contrôles sont satisfaits.")
                st.caption('Aucune transmission à un fournisseur IA dans ces parcours; aucun paiement. Cenlio ne signe ni ne dépose et ne garantit aucune acceptation.')
                st.button('Préparer ma démarche officielle', on_click=go_to, args=('Démarches officielles',), key='premium_official', width='stretch', type='primary')
                st.link_button('Voir les guides gratuits, sans compte', '/guides-entrepreneurs-quebec', width='stretch')
        with professional:
            with st.container(border=True):
                st.markdown('<p class="cenlio-plan-kicker">ABONNEMENT POUR UN UTILISATEUR</p>',unsafe_allow_html=True)
                st.subheader('Cenlio Professionnel')
                st.markdown('**199 CAD/mois ou 1 999 CAD/an, plus taxes applicables**')
                st.caption('Paiement mensuel ou annuel en une fois selon le forfait choisi. Les démarches officielles ci-contre restent gratuites.')
                st.markdown('**Combien valent 4 heures de paperasse par mois?**')
                st.write('Si votre heure de travail vaut 50 CAD et que vous récupérez 4 heures dans le mois, cela représente 200 CAD de temps valorisé, de quoi couvrir les 199 CAD de l’abonnement mensuel avant taxes dans cet exemple.')
                st.caption('Exemple hypothétique, pas une économie garantie. Le gain réel dépend de vos documents, de votre temps de vérification et de votre usage.')
                st.caption('Le forfait annuel économise 389 CAD avant taxes par rapport à 12 mensualités (2 388 CAD).')
                st.markdown("- Dossiers IA : travaux et rénovation, factures et reçus, fiche fournisseur.\n- Renseignements et extraits des sources pour vérifier les propositions.\n- PDF après votre vérification; CSV des factures et reçus; enregistrement privé facultatif.\n- Cinq nouveaux dossiers immobiliers « vendre pour acheter » par mois, sans report.")
                st.markdown('**Premier brouillon IA réussi gratuit par compte, sans carte.** Les échecs ne consomment pas cet essai. Ensuite, l’abonnement permet de nouvelles préparations IA.')
                st.button('Essayer mes Dossiers IA', on_click=go_to, args=('Dossiers IA',), key='premium_try_ai', type='primary', width='stretch')
                st.button('Voir les trois dossiers exemples, sans compte', on_click=_open_pro_examples, key='premium_ai_example', width='stretch')
                st.markdown('**Limites de préparation IA, même avec l’abonnement**')
                st.write('3 tentatives par compte et 30 pour tout le site par jour UTC, dont 10 réservées aux abonnés, échecs compris.')
                st.caption('Disponibilité selon le fournisseur. Aucun dépassement facturé automatiquement. L’abonnement ne rend pas le traitement IA illimité.')
                st.caption('Renouvellement automatique mensuel ou annuel selon votre choix; vous pouvez annuler le renouvellement dans la facturation.')
    try:
        config = billing_config()
    except BillingError as error:
        config = None
        st.info(str(error))
    if config:
        from components.transition import _billing
        with st.expander('Choisir ou gérer Cenlio Professionnel', expanded=True):
            if config.mode == 'test':
                st.warning('Mode de test : aucun paiement réel. Utilisez uniquement une carte de test Stripe.')
            if user:
                _billing(user, DATABASE_PATH)
            else:
                st.button("Créer mon compte professionnel", on_click=_open_account_for_premium, key="pro_signup", type="primary", width="stretch")
    else:
        st.caption('Facturation professionnelle indisponible actuellement. Aucun paiement n’est demandé ici.')
    st.button('Dossier immobilier : vendre pour acheter', on_click=go_to, args=('Dossiers professionnels',), key='premium_to_professional', width='stretch')
    with st.expander('Autre offre : Premium individuel — immobilier et outils pour particuliers'):
        _show_individual(user)


def _show_individual(user):
    offer, billing_error = available_offer()
    free_limit, free_comparison = _free_estimation_limit(quota_is_enforced(DATABASE_PATH))
    st.subheader('Cenlio Premium individuel — immobilier et outils pour particuliers')
    st.write('Offre distincte de Cenlio Professionnel : elle ne débloque pas de nouvelles préparations IA. Avec Cenlio Premium, testez de nouveaux chiffres, comparez vos dossiers et gardez une trace de votre projet. Le prix demandé, la valeur estimée et votre budget restent des repères distincts.')
    if user and can_use(user, 'alerts'):
        st.success('Votre accès Premium est actif : dossiers, comparaisons, rapports et suivi disponibles.' if offer else 'Votre accès Premium bêta est actif : dossiers, comparaisons, rapports et suivi disponibles.')
    if billing_error:
        st.error(billing_error)
    elif offer is None:
        st.info('Premium est en préparation commerciale. Aucun paiement n’est demandé pendant la bêta privée.')
    with st.container(border=True):
        st.subheader('Premium individuel — un compte')
        if offer:
            st.markdown(f"<div class='plan-price'>{offer['price_label']}</div>", unsafe_allow_html=True)
            st.write('Pour comparer plusieurs possibilités et retrouver vos chiffres quand votre projet évolue.')
            st.caption('Abonnement mensuel renouvelé automatiquement. Annulez le renouvellement depuis votre compte; votre accès actif reste disponible jusqu’à la fin de la période payée.')
            st.caption('Taxes comprises' if offer['tax_inclusive'] else 'Taxes applicables calculées au paiement' if offer.get('automatic_tax') else 'Montant total affiché avant confirmation du paiement')
            show_billing_actions(user, DATABASE_PATH, offer)
        else:
            st.write('Tarif à confirmer pour la bêta. Aucun paiement réel proposé.')
    st.button('Voir un exemple complet avant de choisir', on_click=go_to, args=('Démonstration',), key='premium_demo', width='stretch')
    st.link_button('Voir les courtes démonstrations', '/exemples', width='stretch')

    st.subheader('Ce que vous pouvez faire avec Premium')
    for column, title, copy in zip(st.columns(3),
        ('Comparer vos possibilités', 'Tester un changement', 'Retrouver vos chiffres'),
        ('Analysez une autre propriété ou comparez deux dossiers sauvegardés. Regardez les coûts et les résultats côte à côte.',
         'Changez le prix, le taux ou les dépenses. Voyez comment vos hypothèses modifient les résultats avant de poursuivre votre projet.',
         'Gardez vos dossiers, leurs hypothèses et les instantanés disponibles. Téléchargez un rapport PDF pour préparer vos échanges.')):
        with column:
            st.markdown(f"<article class='benefit-card'><h3>{title}</h3><p>{copy}</p></article>", unsafe_allow_html=True)
    st.subheader('Et si le taux monte ? Et si les loyers baissent ?')
    st.write('Les scénarios servent à tester votre projet. Ils ne prédisent pas l’avenir et ne garantissent aucune économie. Les calculs restent fondés sur vos hypothèses.')
    st.subheader('Commencer gratuitement ou comparer davantage')
    st.table([
        {'Fonction':'Budget, analyse de propriété, comparaison municipale, renouvellement et offres hypothécaires', 'Avec un compte gratuit':'Un premier résultat par outil; relecture avec les mêmes chiffres', 'Avec Premium':'De nouveaux calculs dans ces outils'},
        {'Fonction':'Dossiers sauvegardés et comparaison', 'Avec un compte gratuit':'Repères essentiels et aperçus disponibles', 'Avec Premium':'Historique, instantanés et comparaison de deux dossiers'},
        {'Fonction':'Scénarios et rapport PDF complet', 'Avec un compte gratuit':'Exemple fictif dans la démonstration', 'Avec Premium':'Fonctions disponibles pour vos dossiers'},
        {'Fonction':'ImmoValue', 'Avec un compte gratuit':free_comparison, 'Avec Premium':'Sans limite lorsque calculable'},
    ])
    st.caption('ImmoValue exige au moins trois ventes comparables admissibles fournies par vous et la superficie habitable. La valeur municipale est un repère fiscal, pas un prix de vente. Aucune importation automatique des annonces Centris.')
    st.button('Commencer une analyse', on_click=go_to, args=('Analyser',), key='premium_start_analysis', width='stretch')

    with st.expander('Quelles sont les limites des estimations et du suivi?'):
        st.write('Une estimation marchande n’est pas produite pour chaque propriété. Sans les comparables et caractéristiques nécessaires, elle reste indisponible, même avec Premium.')
        st.write('Le suivi utilise les instantanés sauvegardés et les changements réellement calculables. Il ne surveille pas automatiquement toutes les annonces. Les avis par courriel exigent un consentement séparé et une configuration de livraison disponible.')
        st.write('Cenlio ne remplace pas une préapprobation, un courtier, une inspection ou une évaluation professionnelle.')
    with st.expander('Que reste-t-il si mon abonnement se termine?'):
        st.write('Vos dossiers sauvegardés restent dans votre compte. Les fonctions Premium sont verrouillées à la fin de votre accès. Vous pouvez exporter vos données personnelles dans Mon compte.')
    with st.expander('Vous utilisez Cenlio dans votre travail ou en équipe?'):
        st.write('Premium individuel correspond à un utilisateur. Les besoins de plusieurs utilisateurs et la visibilité professionnelle sont étudiés sur devis, sans paiement automatique.')
        st.button('Voir les offres professionnelles', on_click=go_to, args=('Espace professionnels',), key='premium_pros', width='stretch')
    with st.expander('En préparation — hors de l’offre actuelle'):
        st.markdown("<p><span class='data-pill simulated'>Bientôt disponible</span> Données enrichies et radar des occasions, après validation des sources.</p><p><span class='data-pill simulated'>Bientôt disponible</span> Comparaisons municipales plus larges lorsque des données comparables sont disponibles.</p>", unsafe_allow_html=True)
        st.markdown('Ce qui se débloque réellement est décrit dans le tableau ci-dessus. Ces fonctions en préparation ne sont pas incluses comme fonctions déjà disponibles.')
    st.markdown('[Conditions d’abonnement](/conditions) · [Confidentialité](/confidentialite) · [Contacter Cenlio](mailto:contactcenlio@gmail.com)')
    if offer:
        return
    st.subheader('M’avertir au lancement')
    st.caption('Ce choix reste enregistré dans Cenlio. Aucun message externe n’est envoyé ici.')
    if not user:
        st.button('Créer mon espace pour être averti', type='primary', on_click=go_to, args=('Mon compte',), key='premium_open_account')
        return
    interest = has_premium_interest(user['id'], DATABASE_PATH)
    consent = st.checkbox('Je souhaite être avisé localement du lancement Premium', value=interest, key='premium_interest_consent')
    if st.button('Enregistrer mon choix', type='primary', key='premium_interest_save'):
        set_premium_interest(user['id'], consent, DATABASE_PATH)
        st.success('Votre choix est enregistré dans Cenlio.')
