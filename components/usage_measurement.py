"""Optional visit measurement. Consent is available only on the privacy page."""
import sqlite3
import uuid
import streamlit as st
from data.database import DATABASE_PATH
from services.usage_measurement import excluded_account, forget, record

# Keep the decision separate from the widget: Streamlit removes widget state
# when a visitor navigates away. Never reuse the legacy homepage checkbox.
CONSENT_KEY = "usage_privacy_consent_v2"
CHOICE_KEY = "usage_choice_v2"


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
        st.session_state[CONSENT_KEY] = False
        _forget_current_session()
        return
    if st.session_state.get(CONSENT_KEY) is not True:
        # This also withdraws a legacy session after an application update.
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


def _change_choice():
    # Called before the next script rerun, including before page measurements.
    st.session_state[CONSENT_KEY] = st.session_state.get(CHOICE_KEY) is True
    if not st.session_state[CONSENT_KEY]:
        _forget_current_session()


def show_measurement_choice():
    """Privacy-page-only setting, separate from account and service consents."""
    measure("visit")
    excluded = st.session_state.get("usage_excluded_session", False)
    if excluded:
        st.caption("Les statistiques de visite sont désactivées pour cette session.")
        return
    # Widget state may have been removed when leaving Confidentialité.
    st.session_state[CHOICE_KEY] = st.session_state.get(CONSENT_KEY) is True
    st.checkbox(
        "Autoriser les statistiques de cette visite (facultatif)",
        key=CHOICE_KEY,
        on_change=_change_choice,
    )
    st.caption("Désactivées par défaut. Cenlio compte uniquement les étapes de navigation et d’essai acceptées, sans montant, adresse, courriel, contenu de dossier, IP ni empreinte. Identifiant aléatoire limité à cette session, conservation jusqu’à 90 jours dans le compteur actif. Décochez pour retirer votre accord et supprimer les mesures de cette session. Aucun impact sur votre accès aux outils.")
    if st.session_state.get("usage_forget_pending"):
        st.caption("Le suivi de cette session est suspendu. La suppression des anciennes mesures sera réessayée automatiquement.")
