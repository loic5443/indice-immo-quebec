"""Compact product navigation with secondary destinations kept out of the main flow."""

import streamlit as st


PRIMARY_PAGES = ["Accueil", "Démarches officielles", "Dossiers IA", "Dossiers professionnels"]
LEGACY_PAGES = ["Mon budget", "Comparer mes offres", "Mes questions", "Analyser", "Mes propriétés", "Marché", "Premium"]
SECONDARY_PAGES = LEGACY_PAGES + ["Dossiers IA", "Espace professionnels", "Espace créateur", "Mon compte", "À propos", "Confidentialité", "Donner mon avis", "Démonstration"]
PAGE_ALIASES = {
    "Analyse immobilière": "Analyser",
    "Mes analyses": "Mes propriétés",
    "Marchés": "Marché",
    "Compte": "Mon compte",
}


def go_to(page: str) -> None:
    """Navigate through one canonical page state while preserving old callers."""

    st.session_state["main_navigation"] = PAGE_ALIASES.get(page, page)


def _secondary(page: str) -> None:
    go_to(page)


def _primary_changed() -> None:
    go_to(st.session_state.get("primary_navigation", "Accueil"))


def show_sidebar() -> str:
    current = PAGE_ALIASES.get(st.session_state.get("main_navigation", "Accueil"), st.session_state.get("main_navigation", "Accueil"))
    if current not in PRIMARY_PAGES + SECONDARY_PAGES + ["Administration"]:
        current = "Accueil"
    st.session_state["main_navigation"] = current

    st.sidebar.markdown(
        "<div class='brand-mark'>CE</div><h2 class='sidebar-brand'>Cenlio</h2>"
        "<p class='sidebar-tagline'>Vos démarches. Un dossier clair.</p>",
        unsafe_allow_html=True,
    )
    # A secondary page must not leave the previous primary destination selected:
    # clicking that already-selected radio would otherwise have no effect.
    st.session_state["primary_navigation"] = current if current in PRIMARY_PAGES else None
    st.sidebar.radio(
        "Navigation principale", PRIMARY_PAGES,
        index=None, key="primary_navigation", on_change=_primary_changed,
        format_func=lambda page: {"Dossiers professionnels":"Dossier immobilier", "Marché":"Comparer des villes", "Mes propriétés":"Mes dossiers", "Mes questions":"Renouvellement et frais"}.get(page,page),
        label_visibility="collapsed",
    )

    st.sidebar.caption("Démarches : appels d’offres · permis · justificatifs fiscaux")
    st.sidebar.caption("IA : travaux et rénovation · factures et reçus · fiche fournisseur")
    st.sidebar.button("Offres et abonnements", key="commercial_offers", width="stretch", on_click=_secondary, args=("Premium",))
    st.sidebar.button("Équipes et devis", key="secondary_pros", width="stretch", on_click=_secondary, args=("Espace professionnels",))
    with st.sidebar.expander('Outils pour particuliers'):
        for destination in LEGACY_PAGES:
            label = {'Mes propriétés':'Mes analyses sauvegardées', 'Marché':'Comparer des villes', 'Premium':'Premium individuel (dans les offres)'}.get(destination,destination)
            st.button(label, key='legacy_navigation_'+destination, width='stretch', on_click=_secondary, args=(destination,))
        st.button("Programme créateurs — offre individuelle", key="secondary_creators", width="stretch", on_click=_secondary, args=("Espace créateur",))
    st.sidebar.divider()
    account_label = "Mon compte" if "current_user" in st.session_state else "Se connecter"
    account_hint = (
        "Vos dossiers, préférences et alertes."
        if "current_user" in st.session_state
        else "Connectez-vous pour sauvegarder vos dossiers."
    )
    st.sidebar.markdown(
        f"<div class='sidebar-account-card'><p>ESPACE PERSONNEL</p><strong>{account_label}</strong>"
        f"<span>{account_hint}</span></div>",
        unsafe_allow_html=True,
    )
    st.sidebar.button(
        f"👤 {account_label} et alertes", key="secondary_account", width="stretch",
        on_click=_secondary, args=("Mon compte",),
    )
    st.sidebar.button("Essayer un exemple", key="secondary_demo", width="stretch", on_click=_secondary, args=("Démonstration",))
    with st.sidebar.expander("Informations et aide"):
        st.link_button("Conditions d’abonnement", "/conditions", width="stretch")
        st.link_button("Politique de confidentialité", "/confidentialite", width="stretch")
        st.link_button("Contacter le support", "mailto:contactcenlio@gmail.com", width="stretch")
        st.button("À propos", key="secondary_about", width="stretch", on_click=_secondary, args=("À propos",))
        st.button("Confidentialité", key="secondary_privacy", width="stretch", on_click=_secondary, args=("Confidentialité",))
        st.button("Donner mon avis", key="secondary_feedback", width="stretch", on_click=_secondary, args=("Donner mon avis",))
    if st.session_state.get("current_user", {}).get("role") == "admin":
        st.sidebar.button("Administration", key="secondary_admin", width="stretch", on_click=_secondary, args=("Administration",))
    import os
    commercial = os.environ.get("IMMORADAR_BILLING_ENABLED") == "1"
    live = os.environ.get("IMMORADAR_BILLING_MODE") == "live"
    st.sidebar.caption("Cenlio Professionnel · 199 CAD/mois ou 1 999 CAD/an" if commercial and live else "Paiement en mode test" if commercial else "Bêta privée · Aucun paiement réel n’est activé.")
    return st.session_state.get("main_navigation", "Accueil")
