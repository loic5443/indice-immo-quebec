"""Optional, anonymous measurement remains off until the visitor chooses it."""
import sqlite3
import uuid
import streamlit as st
from data.database import DATABASE_PATH
from services.usage_measurement import excluded_account, forget, record

def _forget_current_session():
    session = st.session_state.get("usage_session")
    if session:
        st.session_state["usage_forget_pending"] = True
        try:
            forget(DATABASE_PATH, session)
        except sqlite3.Error:
            return False  # Retain token to retry deletion on the next rerun.
        st.session_state.pop("usage_session", None)
    st.session_state.pop("usage_forget_pending", None)
    return True

def measure(event):
    if (st.session_state.get("usage_excluded_session", False)
            or excluded_account(st.session_state.get("current_user"))):
        st.session_state["usage_excluded_session"] = True
        _forget_current_session()
        return
    if not st.session_state.get("usage_consent", False):
        _forget_current_session()
        return
    # Even if a visitor re-enables measurement while deletion is temporarily
    # blocked, never append to the old, withdrawn session.
    if st.session_state.get("usage_forget_pending") and not _forget_current_session():
        return
    session = st.session_state.get("usage_session")
    if not session:
        session = uuid.uuid4().hex
        st.session_state["usage_session"] = session
    try:
        record(DATABASE_PATH, session, event, consent=True)
    except sqlite3.Error:
        pass  # Measuring must never block registration, a dossier or payment.

def show_measurement_choice():
    # The small checkbox is visible, but never preselected and never required.
    st.checkbox("Autoriser les statistiques de cette visite (facultatif)",
                key="usage_consent", value=False)
    with st.expander("À quoi servent ces statistiques ?"):
        st.caption("Désactivées par défaut. Cenlio compte uniquement les étapes de navigation et d’essai acceptées, sans montant, adresse, courriel, contenu de dossier, IP ni empreinte. Identifiant aléatoire limité à cette session, conservation jusqu’à 90 jours dans le compteur actif. Décochez pour retirer votre accord et supprimer les mesures de cette session. Aucun impact sur votre accès aux outils.")
    measure("visit")
