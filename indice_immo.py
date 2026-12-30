"""Cenlio entry point: page composition only."""

from pathlib import Path
from io import BytesIO
from services.public_seo import favicon_png, TITLE

import streamlit as st

from components.creators import capture_referral, show_creators
from components.about import show_about
from components.admin import show_admin
from components.feedback import show_feedback
from components.account import initialize_session, is_authenticated, show_account
from components.home import show_home
from components.purchase_budget import show_purchase_budget
from components.demo import show_demo
from components.markets import show_markets
from components.premium import show_premium
from components.privacy import show_privacy
from components.property_analysis import show_property_analysis
from components.saved_analyses import show_saved_analyses
from components.sidebar import show_sidebar
from data.database import initialize_database


st.set_page_config(page_title=TITLE, page_icon=BytesIO(favicon_png()), layout="wide", initial_sidebar_state="collapsed")
st.markdown("<script>document.documentElement.lang='fr-CA';document.documentElement.setAttribute('translate','no');</script><meta http-equiv='content-language' content='fr-CA'>", unsafe_allow_html=True)

initialize_database()
initialize_session()
capture_referral()

css_path = Path(__file__).resolve().parent / "styles" / "main.css"
with css_path.open(encoding="utf-8") as css:
    st.markdown(f"<style>{css.read()}</style>", unsafe_allow_html=True)

if st.session_state.get("pending_billing_return") and is_authenticated():
    st.query_params.update(st.session_state.pop("pending_billing_return"))

if st.query_params.get("billing") in {"success", "cancel", "portal"}:
    st.session_state["main_navigation"] = "Premium"

if st.query_params.get("reset_token"):
    st.session_state["main_navigation"] = "Mon compte"
    st.session_state.pop("current_user", None)

from components.usage_measurement import measure

if st.query_params.get("budget") == "1":
    st.query_params.pop("budget", None)
    st.session_state["main_navigation"] = "Mon budget"

if st.query_params.get("offres") == "1":
    st.query_params.pop("offres", None)
    st.session_state["main_navigation"] = "Comparer mes offres"
if st.query_params.get("pros") == "1":
    st.query_params.pop("pros", None)
    st.session_state["main_navigation"] = "Dossiers professionnels"

if st.query_params.get("premium") == "1":
    st.query_params.pop("premium", None)
    st.session_state["main_navigation"] = "Premium"

if st.query_params.get("analyse") == "1":
    st.query_params.pop("analyse", None)
    st.session_state["main_navigation"] = "Analyser"

if st.query_params.get('dossiers_ia') == '1':
    st.query_params.pop('dossiers_ia', None)
    st.session_state['main_navigation'] = 'Dossiers IA'

from components.official_navigation import SLUG_TO_LABEL, open_official_workflow
if st.query_params.get('demarches') in {'1', *SLUG_TO_LABEL}:
    target = st.query_params.get('demarches')
    st.query_params.pop('demarches', None)
    open_official_workflow(target)

if is_authenticated() and st.session_state.get("return_to_tool_after_auth") in {"Analyser", "Mon budget", "Marché", "Mes questions", "Comparer mes offres", "Espace professionnels", "Dossiers professionnels", "Dossiers IA", "Démarches officielles"}:
    st.session_state["main_navigation"] = st.session_state.pop("return_to_tool_after_auth")

page = show_sidebar()
measure("visit")
measured_pages = {
    "Démonstration": "demo", "Analyser": "analysis_started", "Premium": "premium",
    "Dossiers IA": "ai_workspace_view",
}
if page in measured_pages:
    measure(measured_pages[page])

from components.tool_access import require_account
if page in {"Analyser", "Mon budget", "Marché"} and not require_account(page):
    st.stop()

if page == "Accueil":
    show_home()
elif page == "Dossiers professionnels":
    from components.transition import show_transition
    show_transition()
elif page == "Démarches officielles":
    from components.official_dossiers import show_official_dossiers
    show_official_dossiers()
elif page == 'Dossiers IA':
    from components.dossier_ai import show_dossier_ai
    show_dossier_ai()
elif page == "Mon budget":
    show_purchase_budget()
elif page == "Analyser":
    show_property_analysis()
elif page == "Comparer mes offres":
    from components.mortgage_offers import show_mortgage_offers
    show_mortgage_offers()
elif page == "Espace professionnels":
    from components.professionals import show_professionals
    show_professionals()
elif page == "Mes questions":
    from components.questions import show_questions
    show_questions()
elif page == "Marché":
    show_markets()
elif page == "Démonstration":
    show_demo()
elif page == "Espace créateur":
    show_creators()
elif page == "Premium":
    show_premium()
elif page == "Mes propriétés":
    show_saved_analyses()
elif page == "Mon compte":
    show_account()
elif page == "Administration":
    show_admin()
elif page == "Donner mon avis":
    show_feedback()
elif page == "Confidentialité":
    show_privacy()
else:
    show_about()
