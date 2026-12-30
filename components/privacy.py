"""Plain-language privacy information for the secondary product navigation."""

import os

import streamlit as st

from components.sidebar import go_to
from components.usage_measurement import show_measurement_choice


def _privacy_card(label: str, title: str, copy: str) -> None:
    st.markdown(
        f"<article class='benefit-card'><p class='eyebrow'>{label}</p>"
        f"<div class='card-title' role='heading' aria-level='3'>{title}</div>"
        f"<p>{copy}</p></article>",
        unsafe_allow_html=True,
    )


def show_privacy() -> None:
    """Explain the privacy choices that exist in the product without legal jargon."""
    st.markdown("<p class='eyebrow'>CONFIDENTIALITÉ</p>", unsafe_allow_html=True)
    st.markdown(
        "<div class='section-title' role='heading' aria-level='1'>Vos données servent votre dossier — pas un profil public.</div>"
        "<p class='section-intro'>Cenlio conserve dans votre espace les renseignements nécessaires à votre compte, vos brouillons "
        "et vos dossiers sauvegardés. Vous choisissez quand une recherche publique peut être effectuée et vous gardez "
        "le contrôle de vos données.</p>",
        unsafe_allow_html=True,
    )

    st.markdown("<div class='section-space compact-space'></div><p class='eyebrow'>EN BREF</p><div class='section-title' role='heading' aria-level='2'>Trois règles simples.</div>", unsafe_allow_html=True)
    local, consent, telemetry = st.columns(3)
    with local:
        _privacy_card("VOTRE ESPACE", "Vos dossiers restent dans votre espace", "Vos hypothèses, brouillons et analyses sauvegardées servent à afficher votre dossier et votre historique. Vos mots de passe ne sont jamais conservés en clair.")
    with consent:
        _privacy_card("VOTRE CHOIX", "Une adresse publique seulement avec accord", "La recherche d’adresse auprès de la source officielle MRNF est effectuée seulement après votre consentement. Vous pouvez toujours poursuivre votre analyse manuellement.")
    with telemetry:
        _privacy_card("MESURES LIMITÉES", "Aucune adresse dans les mesures", "Les mesures de visite sont désactivées par défaut et indépendantes des consentements du compte. Si vous les activez, seuls les types d’étapes sont comptés par session aléatoire, sans courriel, montant, adresse, IP, empreinte, comparable, mot de passe ni contenu de rapport. Vous pouvez choisir ou retirer votre accord pour cette session ici, sans que cela ne change votre accès aux outils.")

    st.markdown("### Statistiques de visite facultatives")
    show_measurement_choice()
    st.caption("Les journaux techniques nécessaires au fonctionnement et à la sécurité ainsi que les totaux d’activité du service sont distincts de ces mesures facultatives.")

    st.markdown("<div class='section-space compact-space'></div><p class='eyebrow'>CE QUI EST PARTAGÉ, ET CE QUI NE L’EST PAS</p><div class='section-title' role='heading' aria-level='2'>Une recherche publique reste ciblée.</div>", unsafe_allow_html=True)
    payment_copy = ("<div><span class='data-pill real'>PAIEMENT SÉCURISÉ</span><h3>Votre carte reste chez Stripe</h3><p>Lors d’un abonnement, Stripe reçoit votre courriel et les informations nécessaires au paiement. Cenlio conserve les identifiants et le statut de l’abonnement, sans conserver de numéro de carte.</p></div>"
                    if os.environ.get("IMMORADAR_BILLING_ENABLED") == "1" else
                    "<div><span class='data-pill simulated'>PAS DE PAIEMENT</span><h3>Aucun traitement de carte pendant la bêta</h3><p>Premium est en préparation. Cenlio ne demande aucun paiement réel pendant la bêta privée.</p></div>")
    st.markdown(
        "<div class='data-card'>"
        "<div><span class='data-pill real'>AVEC VOTRE CONSENTEMENT</span><h3>Recherche d’adresse publique</h3><p>La requête sert uniquement à obtenir des suggestions ou des renseignements publics autorisés auprès de la source officielle indiquée dans le dossier.</p></div>"
        "<div><span class='data-pill simulated'>JAMAIS DANS LA TÉLÉMÉTRIE</span><h3>Adresse, montants et comparables</h3><p>Ces renseignements ne sont pas envoyés aux mesures, aux diagnostics ou aux journaux techniques.</p></div>"
        + payment_copy + "</div>",
        unsafe_allow_html=True,
    )

    st.markdown("<div class='section-space compact-space'></div><p class='eyebrow'>VOS CONTRÔLES</p><div class='section-title' role='heading' aria-level='2'>Consultez, exportez ou supprimez vos données.</div><p class='section-intro'>Dans Mon compte, vous pouvez modifier vos consentements, télécharger vos données ou supprimer votre compte. L’export inclut votre profil, vos analyses et vos critères d’achat, jamais votre mot de passe. Un compte lié à la facturation nécessite une vérification avant suppression afin de ne pas laisser un abonnement actif.</p>", unsafe_allow_html=True)
    account, analysis, _ = st.columns([1, 1, 2])
    account.button("Gérer mes données", type="primary", on_click=go_to, args=("Mon compte",), width="stretch")
    analysis.button("Analyser une propriété", on_click=go_to, args=("Analyser",), width="stretch")

    st.markdown("### Essais gratuits")
    st.write("Pour appliquer votre premier résultat gratuit par outil, Cenlio conserve avec votre compte le nom de l’outil, la date et une empreinte du calcul. Les montants de budget et de renouvellement ne sont pas enregistrés dans ce compteur. Il est supprimé avec votre compte et figure dans l’export de vos données.")
    st.markdown("### Courriels liés à votre compte")
    st.markdown('### Pilote Dossiers IA — traitement distinct')
    st.write('Le fournisseur actif est nommé avant chaque envoi. Avec Groq, le texte extrait et les noms de fichiers sont transmis à Groq, et non à OpenAI. Groq indique ne pas conserver les entrées et sorties par défaut pour l’inférence; ses journaux exceptionnels de dépannage ou de lutte contre les abus peuvent les conserver jusqu’à 30 jours, sauf obligation légale plus longue. Le traitement peut avoir lieu hors Québec. La formule gratuite impose des quotas; Cenlio ne bascule pas automatiquement vers un fournisseur payant.')
    st.write('Le lecteur immobilier habituel reste local à l’hébergement Cenlio. Pour l’option OpenAI du pilote Dossiers IA, le texte extrait et les noms de fichiers sont transmis à OpenAI après consentement explicite. Le traitement peut avoir lieu hors Québec. Le stockage de la réponse est désactivé, mais OpenAI peut conserver des journaux de sécurité jusqu’à 30 jours par défaut. Les données API ne servent pas à entraîner ses modèles par défaut. N’y déposez pas de NAS, renseignements bancaires, pièces d’identité ou documents médicaux. Les fichiers temporaires sont supprimés après traitement; les résultats restent en session et dans vos téléchargements. Si vous choisissez de les enregistrer, les valeurs et courts extraits sont conservés dans votre espace privé, sans les fichiers d’origine. Vous pouvez les exporter ou les supprimer; ils sont également supprimés avec votre compte. Les compteurs d’essais et le consentement figurent dans votre export de données et sont supprimés avec votre compte.')
    st.write("Les demandes professionnelles et les devis restent privés, accessibles à votre compte et à l’administration Cenlio. Le nom d’entreprise, le secteur, le besoin et le nombre d’utilisateurs servent à préparer et suivre votre proposition. Le courriel de votre compte sert à vous recontacter avec votre accord. Ces demandes figurent dans votre export et sont supprimées avec votre compte; elles ne vous inscrivent pas à une liste marketing.")
    st.write("Une demande de récupération de mot de passe peut envoyer un lien temporaire à votre courriel. Les notifications d’alertes exigent un consentement séparé; les courriels de récupération ne vous inscrivent à aucune liste marketing.")
    st.markdown("Pour toute question sur vos données : **Cenlio** · [contactcenlio@gmail.com](mailto:contactcenlio@gmail.com)")
    st.markdown("[Politique de confidentialité complète](/confidentialite) · [Conditions d’abonnement](/conditions)")
