"""Shared sign-in and introductory offer for personal calculators."""
import streamlit as st
from components.account import current_user, is_authenticated
from components.sidebar import go_to
from data.database import DATABASE_PATH
from services.tool_access import claim_result


def open_account(page):
    st.session_state['return_to_tool_after_auth'] = page
    go_to('Mon compte')


def require_account(page):
    if is_authenticated():
        return True
    st.subheader('Vos chiffres, votre compte Cenlio')
    st.write('Créez votre compte avec votre courriel pour obtenir un premier résultat gratuit dans chaque outil : budget, analyse de propriété, comparaison municipale, renouvellement et comparaison d’offres hypothécaires. Les nouveaux calculs nécessitent ensuite Premium. Votre premier résultat reste consultable avec les mêmes chiffres.')
    st.button('Créer mon compte ou me connecter', type='primary', on_click=open_account, args=(page,), key='tool_account_'+page)
    st.button('Voir un exemple sans compte', on_click=go_to, args=('Démonstration',), key='tool_demo_'+page)
    return False


def allow_result(tool, values):
    if is_authenticated() and claim_result(current_user(), tool, values, DATABASE_PATH):
        return True
    st.info('Votre premier résultat gratuit pour cet outil a été utilisé. Passez à Premium pour tester de nouveaux chiffres et comparer vos options. Vous pouvez retrouver votre premier résultat en reprenant les mêmes chiffres.')
    st.button('Débloquer mes nouveaux calculs avec Premium', type='primary', on_click=go_to, args=('Premium',), key='upgrade_'+tool)
    st.caption('Le prix et les conditions sont présentés avant tout paiement. Aucun abonnement ne démarre en cliquant ici.')
    return False
