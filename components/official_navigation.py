"""Shared routes for the three official-document preparation journeys."""
import streamlit as st

PREFIX = "official_dossier_"
WORKFLOWS = {
    "Public — appels d’offres": "official_tender",
    "Fiscal — réponse à une demande de pièces": "official_fiscal",
    "Municipal — démarches de rénovation au Québec": "official_municipal",
}
SLUG_TO_LABEL = {
    "appel-offres": "Public — appels d’offres",
    "fiscal": "Fiscal — réponse à une demande de pièces",
    "permis": "Municipal — démarches de rénovation au Québec",
}
JOURNEYS = (
    ("appel-offres", "Appel d’offres public", "Rassemblez un devis, les addendas et les pièces exigées par le donneur d’ouvrage.", "/guides/preparer-soumission-appel-offres-quebec"),
    ("permis", "Permis de rénovation", "Repérez votre municipalité, son formulaire actuel et les pièces demandées pour vos travaux.", "/guides/dossier-permis-renovation-quebec"),
    ("fiscal", "Justificatifs fiscaux", "Préparez la réponse documentaire à certaines demandes de pièces de l’ARC ou de Revenu Québec.", "/guides/justificatifs-fiscaux-arc-revenu-quebec"),
)


def open_official_workflow(slug="1"):
    """Open a journey without silently replacing an authenticated user's work."""
    st.session_state["main_navigation"] = "Démarches officielles"
    target = SLUG_TO_LABEL.get(slug)
    active = st.session_state.get(PREFIX + "active_workflow")
    if target is None:
        return
    if st.session_state.get("current_user") and active in WORKFLOWS and active != target:
        st.session_state[PREFIX + "entry_notice"] = (
            "Votre démarche précédente reste ouverte. Pour en préparer une autre, "
            "téléchargez d’abord votre dossier si nécessaire, puis choisissez la nouvelle démarche."
        )
        return
    st.session_state[PREFIX + "workflow"] = target
