"""Individual subscriptions and private, quote-based business requests."""
import sqlite3
from datetime import date, timedelta
from decimal import Decimal, ROUND_HALF_UP
import streamlit as st
from components.sidebar import go_to
from components.account import current_user, is_authenticated
from data.database import DATABASE_PATH
from services.business_service import submit_request, requests_for, withdraw_request, review_request

STATUSES = {'new':'Reçue', 'reviewing':'À l’étude', 'quoted':'Proposition disponible', 'closed':'Terminée', 'withdrawn':'Retirée'}
KINDS = {'team':'Équipes', 'visibility':'Visibilité professionnelle'}


def _login_for_business():
    st.session_state['return_to_tool_after_auth'] = 'Espace professionnels'
    go_to('Mon compte')


def _proposal(row):
    if row['status'] != 'quoted':
        return
    amount = f"{row['quote_cents']/100:.2f}".replace('.', ',')
    period = 'par mois' if row['quote_period'] == 'month' else 'une seule fois'
    st.write(f'Proposition : {amount} dollars CA {period}, hors taxes applicables.')
    st.text(row['quote_details'])
    st.caption(f"Valide jusqu’au {row['quote_valid_until']}. Contactez Cenlio pour finaliser les conditions, le total applicable et la mise en service. Aucun paiement ni abonnement n’est déclenché ici.")


def show_professionals():
    st.title('Cenlio pour les professionnels')
    st.write('Des chiffres clairs pour préparer vos rencontres : budget d’achat estimé, valeur selon les données disponibles, coût d’une propriété et comparaison de financement.')
    for column, title, copy in zip(st.columns(3),
        ('Premium individuel', 'Équipes — sur devis', 'Visibilité — sur devis'),
        ('Utilisez les outils disponibles avec votre propre compte. Consultez le tarif et choisissez Premium dans la page d’abonnement.',
         'Présentez le nombre d’utilisateurs et les fonctions dont votre entreprise a besoin. Cenlio étudiera la faisabilité et préparera une proposition adaptée.',
         'Présentez votre activité, votre secteur et le public que vous souhaitez rejoindre. Les formats, la durée et les emplacements seront précisés dans la proposition.')):
        with column:
            with st.container(border=True):
                st.subheader(title)
                st.write(copy)
    st.button('Voir les outils et le prix Premium', on_click=go_to, args=('Premium',), type='primary')
    st.caption('Premium individuel inclut un utilisateur. Les licences d’équipe, le partage de dossiers et la facturation groupée ne sont pas inclus dans cet abonnement. Les offres d’équipe, les placements commandités et le réseau de mise en relation ne sont pas encore actifs en libre-service.')
    st.subheader('Demander une proposition')
    st.write('Votre demande reste privée. Elle ne réserve aucun emplacement et ne vous engage à aucun paiement. Toute visibilité sera identifiée comme commanditée; aucun nombre de vues, de contacts ou de ventes n’est garanti.')
    if not is_authenticated():
        st.button('Me connecter pour demander un devis', on_click=_login_for_business, key='business_login')
        st.link_button('Contacter Cenlio par courriel', 'mailto:contactcenlio@gmail.com')
        return
    user = current_user()
    kind = st.selectbox('L’offre qui vous intéresse', ['team','visibility'], format_func=lambda k: KINDS[k], key='business_kind')
    with st.form('business_request_form', clear_on_submit=False):
        company = st.text_input('Entreprise ou nom professionnel', max_chars=120)
        sector = st.text_input('Ville ou secteur desservi', max_chars=120)
        seats = st.number_input('Nombre d’utilisateurs souhaité', min_value=2, max_value=1000, value=2) if kind == 'team' else 1
        need = st.text_area('Votre besoin et votre échéance', max_chars=2000, help='Pour une équipe : outils nécessaires et organisation souhaitée. Pour la visibilité : activité, public et durée souhaitée. Aucun renseignement sur vos clients.')
        consent = st.checkbox('J’autorise Cenlio à utiliser ces renseignements et le courriel de mon compte pour traiter et suivre cette demande. Ce choix ne m’inscrit pas à une liste marketing.')
        sent = st.form_submit_button('Transmettre ma demande de devis', type='primary')
    if sent:
        try:
            reference = submit_request(user['id'], DATABASE_PATH, kind, company, sector, int(seats), need, consent)
            st.success(f'Demande no {reference} enregistrée. Retrouvez son suivi ci-dessous. Aucun paiement effectué.')
        except (ValueError, PermissionError) as error:
            st.error(str(error))
        except sqlite3.Error:
            st.error('La demande n’a pas pu être enregistrée. Réessayez ou contactez Cenlio.')
    st.subheader('Mes demandes et propositions')
    rows = requests_for(user['id'], DATABASE_PATH)
    if not rows:
        st.caption('Vous n’avez pas encore de demande.')
    for row in rows:
        with st.container(border=True):
            st.write(f"No {row['id']} · {KINDS[row['kind']]} · {STATUSES[row['status']]}")
            st.text(row['company'] + ' — ' + row['sector'])
            st.text(row['need'])
            _proposal(row)
            if row['status'] in {'new','reviewing','quoted'} and st.button('Retirer cette demande', key=f"business_withdraw_{row['id']}"):
                withdraw_request(user['id'], DATABASE_PATH, row['id'])
                st.rerun()
    st.link_button('Écrire à Cenlio pour mon dossier', 'mailto:contactcenlio@gmail.com')
    st.caption('Les demandes sont accessibles à votre compte et à l’administration Cenlio. Elles sont incluses dans votre export et supprimées avec votre compte. Cenlio ne publie pas votre demande ni les coordonnées de vos clients.')


def show_business_admin(actor):
    with st.expander('Demandes professionnelles et devis', expanded=True):
        rows = requests_for(actor, DATABASE_PATH, admin=True)
        if not rows:
            st.caption('Aucune demande professionnelle reçue.')
        for row in rows:
            with st.container(border=True):
                st.write(f"No {row['id']} · {KINDS[row['kind']]} · {STATUSES[row['status']]}")
                st.text(row['company'] + ' — ' + row['sector'])
                st.text(row['contact_email'])
                st.text(f"Utilisateurs : {row['seats']}")
                st.text(row['need'])
                _proposal(row)
                if row['status'] in {'closed','withdrawn'}:
                    continue
                with st.form(f"business_review_{row['id']}"):
                    status = st.selectbox('Suite à donner', ['reviewing','quoted','closed'], format_func=lambda s: STATUSES[s])
                    amount = st.number_input('Montant proposé, hors taxes (dollars CA)', min_value=0., max_value=1000000., value=(row['quote_cents'] or 0)/100, step=1.)
                    period = st.selectbox('Fréquence du montant proposé', ['once','month'], index=1 if row['quote_period']=='month' else 0, format_func=lambda p: 'Une seule fois' if p=='once' else 'Par mois')
                    details = st.text_area('Livrables, durée, conditions, limites et mise en service', value=row['quote_details'], max_chars=3000)
                    valid = st.date_input('Validité de la proposition', value=date.today()+timedelta(days=30))
                    confirmed = st.checkbox('J’ai vérifié que cette proposition peut être réalisée et que ses modalités sont complètes.')
                    saved = st.form_submit_button('Enregistrer et rendre visible au demandeur')
                if saved:
                    try:
                        if not confirmed:
                            raise ValueError('Confirmez la vérification des modalités.')
                        cents = int((Decimal(str(amount))*100).quantize(Decimal('1'), rounding=ROUND_HALF_UP))
                        review_request(actor, DATABASE_PATH, row['id'], status, cents, period, details, valid.isoformat())
                        st.rerun()
                    except (ValueError, PermissionError) as error:
                        st.error(str(error))
