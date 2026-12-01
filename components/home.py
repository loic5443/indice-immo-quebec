"""Focused landing page: reveal a property, then monitor what can change."""

import base64
from pathlib import Path

import streamlit as st

from components.sidebar import go_to


IMAGE = Path(__file__).resolve().parents[1] / "assets" / "images" / "cenlio-hero.png"


@st.cache_data(show_spinner=False)
def _hero() -> str:
    if not IMAGE.exists():
        return ""
    encoded = base64.b64encode(IMAGE.read_bytes()).decode()
    return f"background-image:linear-gradient(95deg,rgba(7,23,45,.96),rgba(7,23,45,.60)),url('data:image/png;base64,{encoded}');"


def _start_from_home() -> None:
    # The landing page intentionally does not collect an address. Consent and
    # public-address lookups belong exclusively to the Analyse form.
    st.session_state["address_form_start_empty"] = True
    st.session_state.pop("home_address_pending", None)
    go_to("Analyser")


def show_home() -> None:
    st.markdown(
        f"<section class='hero-image-panel' style=\"{_hero()}\"><div class='hero-content'>"
        "<p class='hero-eyebrow'><span class='notranslate'>CENLIO</span> — L’immobilier, plus clair.</p>"
        "<div class='hero-title' role='heading' aria-level='1'>Une maison vous plaît sur Centris ? Regardez aussi ses chiffres.</div>"
        "<p class='hero-copy'>Le prix affiché est un point de départ. Sur Cenlio, analysez la propriété, comparez vos options et voyez son impact sur votre budget avant de vous engager. Pour votre premier achat ou votre prochaine maison au Québec.</p>"
        "<p class='hero-proof'><span>Valeur expliquée</span><span>Hypothèses transparentes</span><span>Suivi utile</span></p>"
        "</div></section>",
        unsafe_allow_html=True,
    )
    with st.container(border=True):
        spacer, action, premium, tail = st.columns([1.1, 1.35, 1.2, 1.1])
        with action:
            st.write("")
            st.button("Analyser une propriété", type="primary", on_click=_start_from_home, width="stretch")
        with premium:
            st.write("")
            st.button("Découvrir Premium", on_click=go_to, args=("Premium",), width="stretch")
    st.button("Estimer mon budget d’achat maximal", on_click=go_to, args=("Mon budget",), key="home_budget", width="stretch")
    st.caption("Un prix de recherche estimé selon votre revenu, vos dettes et vos hypothèses. Premier résultat offert avec un compte; à confirmer avec votre prêteur.")
    st.button("Comparer le coût de deux offres hypothécaires", on_click=go_to, args=("Comparer mes offres",), key="home_offers", width="stretch")
    st.caption("Paiements, intérêts, frais et solde restant : comparez deux offres à taux fixe. Premier résultat offert avec un compte.")
    st.button("Mes questions : renouvellement, frais et budget", on_click=go_to, args=("Mes questions",), key="home_questions")
    st.button("Essayer un exemple complet", on_click=go_to, args=("Démonstration",), key="home_demo")
    st.caption("Vous consultez Centris ? Relevez l’adresse, le prix demandé et les caractéristiques, puis saisissez-les dans Cenlio. Les annonces ne sont pas importées automatiquement. Cenlio est un service indépendant, sans affiliation avec Centris.")
    st.link_button("Chercher une propriété sur Centris", "https://www.centris.ca/fr")
    st.caption("Créez votre compte par courriel pour commencer. À l’étape suivante, vous choisissez si Cenlio peut consulter les renseignements publics disponibles.")
    st.caption(
        "Lorsqu’elle est disponible, la première valeur révélée est celle du rôle municipal officiel : un repère fiscal, "
        "pas un prix de vente. Elle peut différer du marché selon l’année du rôle et le secteur. ImmoValue est distincte "
        "et n’est produite qu’avec au moins trois comparables admissibles."
    )

    st.markdown("<div class='section-space'></div><p class='eyebrow'>UN SEUL DOSSIER</p><h2>De l’adresse à une décision plus lisible.</h2>", unsafe_allow_html=True)
    for column, number, title, copy in zip(
        st.columns(3),
        ("01", "02", "03"),
        ("Ajoutez l’adresse", "Révélez la valeur et analysez", "Suivez ce qui évolue"),
        (
            "Choisissez la recherche publique avec consentement, ou saisissez vos informations manuellement.",
            "Consultez le rôle municipal, ImmoValue seulement lorsque calculable, puis vos finances et votre score.",
            "Sauvegardez le dossier et activez les alertes disponibles ou les aperçus Premium verrouillés.",
        ),
    ):
        with column:
            st.markdown(f"<article class='step-card'><span class='step-number'>{number}</span><h3>{title}</h3><p>{copy}</p></article>", unsafe_allow_html=True)

    st.markdown("<div class='section-space'></div><p class='eyebrow'>APERÇU</p><h2>Une lecture qui va droit au point.</h2>", unsafe_allow_html=True)
    overview, notes = st.columns([1.2, 1])
    with overview:
        st.markdown(
            "<article class='dossier-preview'><span class='data-pill simulated'>Exemple d’interface</span>"
            "<h3>Votre synthèse d’achat</h3><div class='preview-grid'><div><small>Valeur ImmoValue</small><strong>Calculable selon les comparables</strong></div>"
            "<div><small>Score Cenlio</small><strong>Lecture adaptée au projet</strong></div>"
            "<div><small>Confiance</small><strong>Qualité des données saisies</strong></div></div></article>",
            unsafe_allow_html=True,
        )
    with notes:
        st.markdown("<article class='benefit-card'><h3>Ce que vous voyez</h3><p>• La valeur municipale reste distincte d’une valeur marchande.</p><p>• Les points forts et les vérifications viennent des données réellement disponibles.</p><p>• Aucun résultat d’exemple n’est présenté comme le vôtre.</p></article>", unsafe_allow_html=True)

    st.markdown("<div class='section-space'></div><section class='premium-notice'><p class='eyebrow notranslate'>ALERTES PREMIUM</p><h2>Gardez une longueur d’avance</h2><p>Suivez les changements qui peuvent influencer vos décisions grâce aux alertes personnalisées Cenlio.</p><p><b>Alertes vérifiables :</b> variation de valeur quand deux estimations fiables existent · impact d’un taux directeur sur un scénario · mise à jour du rôle municipal.</p><p>Avec votre consentement, Cenlio peut vous envoyer un avis générique par courriel. Les alertes non calculables restent indiquées « bientôt disponible ».</p></section>", unsafe_allow_html=True)
    st.button("Voir les alertes Premium", on_click=go_to, args=("Premium",), key="home_premium")

    st.markdown("<div class='section-space'></div><h2>Pourquoi Cenlio</h2>", unsafe_allow_html=True)
    for column, title, copy in zip(
        st.columns(4),
        ("Valeur", "Analyse", "Transparence", "Suivi"),
        ("Une estimation seulement lorsqu’elle est calculable.", "Des chiffres financiers et un score expliqués.", "Source, année et limites restent visibles.", "Vos dossiers et alertes utiles au même endroit."),
    ):
        with column:
            st.markdown(f"<article class='benefit-card'><h3>{title}</h3><p>{copy}</p></article>", unsafe_allow_html=True)
    st.markdown("<div class='final-cta'><h2>Avant votre prochaine visite, prenez le réflexe Cenlio.</h2><p>Une maison repérée ? Relevez son adresse et ses chiffres, puis commencez une analyse gratuite.</p></div>", unsafe_allow_html=True)
    st.button("Analyser une propriété", type="primary", on_click=_start_from_home, key="home_final_analysis")

    st.markdown('<p><a href="/valeur-propriete-quebec">Comprendre la valeur d’une propriété et l’analyse immobilière au Québec</a></p>', unsafe_allow_html=True)
