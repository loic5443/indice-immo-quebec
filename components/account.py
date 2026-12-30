"""Account screen for the local Cenlio MVP."""

from contextlib import nullcontext
from html import escape

import streamlit as st

from components.sidebar import go_to
from components.premium_teaser import show_premium_teaser
from data.database import authenticate_user, count_analyses, get_user, validate_registration
from data.database import DATABASE_PATH
from services.privacy_service import delete_account, export_user_data
from services.onboarding_service import STEPS, complete, progress
from services.beta_service import register_beta_user
from services.entitlements_service import can_use, quota_is_enforced, quota_status
from services.alert_email_service import (
    alert_email_delivery_status,
    alert_email_readiness,
    send_test_alert_email,
    set_alert_email_consent,
    verify_alert_email_configuration,
)
from services.auth_service import validate_login_submission, validate_registration_identity
from domain.objectives import ANALYSIS_OBJECTIVES


RETURN_TO_ANALYSIS_KEY = "return_to_analysis_after_auth"
PROFILE_OPTIONS = ["", "Premier acheteur", "Investisseur locatif", "Propriétaire", "Courtier ou analyste"]
HORIZON_OPTIONS = ["", "Moins de 2 ans", "2 à 5 ans", "5 à 10 ans", "Plus de 10 ans"]
RISK_OPTIONS = ["", "Prudent", "Modéré", "Élevé"]


def is_authenticated() -> bool:
    return _active_user() is not None


def current_user() -> dict:
    user = _active_user()
    if user is None:
        raise RuntimeError("Aucune session utilisateur active.")
    return user


def initialize_session() -> None:
    """Validate a persisted Streamlit session against the local account record."""
    _active_user()


def _active_user() -> dict | None:
    session_user = st.session_state.get("current_user")
    if not isinstance(session_user, dict) or not isinstance(session_user.get("id"), int):
        st.session_state.pop("current_user", None)
        return None
    user = get_user(session_user["id"])
    if user is None or session_user.get("session_version", 0) != user.get("session_version", 0):
        st.session_state.clear()
        return None
    # Refresh non-sensitive account data such as plan or profile at each request.
    st.session_state["current_user"] = user
    return user


def logout() -> None:
    st.session_state.clear()
    go_to("Accueil")


def _resume_analysis_after_authentication() -> bool:
    """Return to the in-session draft only after a valid account journey.

    The destination is deliberately fixed instead of accepting arbitrary page
    names: a registration flow must never become an open redirect.
    """

    if not st.session_state.pop(RETURN_TO_ANALYSIS_KEY, False):
        return False
    go_to("Analyser")
    return True


def _resume_premium_after_authentication() -> bool:
    """Return to the offer without starting a payment or changing access."""
    if not st.session_state.pop("return_to_premium_after_auth", False):
        return False
    st.session_state.pop(RETURN_TO_ANALYSIS_KEY, None)
    go_to("Premium")
    return True


def _start_new_account_session(email: str, password: str) -> dict | None:
    """Authenticate a new local account and defer preferences to onboarding."""

    user = authenticate_user(email, password)
    if user is None:
        return None
    # New accounts select their actual profile in onboarding. Existing users
    # are never passed through this path, so their saved choices stay intact.
    progress(user["id"], DATABASE_PATH, user_type="", investment_horizon="", risk_tolerance="", onboarding_step=1)
    user = authenticate_user(email, password)
    if user is not None:
        st.session_state["current_user"] = user
        from components.usage_measurement import measure
        measure("account_created")
    return user


def _objective_options(saved_objective: str = "") -> list[str]:
    """Keep an older custom objective readable without using it as a default."""

    options = ["", *ANALYSIS_OBJECTIVES]
    if saved_objective and saved_objective not in options:
        options.append(saved_objective)
    return options


def _show_alert_email_preferences(user: dict) -> None:
    """Show the independent alert-email preference before secondary settings."""

    email_alerts_available = can_use(user, "alerts")
    with st.container(border=True):
        st.subheader("Alertes par courriel")
        if not email_alerts_available:
            st.markdown(
                "<div class='premium-next-step'><p class='eyebrow'>APERÇU PREMIUM</p>"
                "<p>Recevez un avis générique seulement lorsqu’un changement vérifiable "
                "est détecté dans un dossier suivi. Les détails restent dans Cenlio.</p></div>",
                unsafe_allow_html=True,
            )
            st.caption("Les alertes par courriel font partie de Premium. Cet accord reste distinct des communications marketing.")
            st.button("Découvrir les alertes Premium", key="account_alerts_premium", on_click=go_to, args=("Premium",), width="stretch")
            return

        st.write("Choisissez séparément si les alertes vérifiables de vos dossiers peuvent vous être envoyées par courriel.")
        delivery = alert_email_delivery_status(user["id"], DATABASE_PATH)
        alert_email_consent = st.checkbox(
            "Recevoir les alertes de mes dossiers par courriel (Premium)",
            value=bool(st.session_state.get("current_user", user).get("alert_email_consent")),
            key="account_alert_email_consent",
        )
        if delivery["readiness"] != "ready":
            st.caption("Votre accord est enregistré séparément. La livraison par courriel n’est pas configurée sur ce serveur pour le moment.")
        elif delivery["latest_outcome"] == "failed":
            st.warning("Le dernier essai de livraison n’a pas abouti. Vos alertes restent visibles dans Cenlio; vous pouvez refaire un test ci-dessous.")
        elif delivery["latest_outcome"] == "sent":
            st.caption("Livraison configurée · le dernier essai ou avis a été envoyé avec succès.")
        else:
            st.caption("Livraison configurée · aucun avis n’a encore été nécessaire.")
        if st.button("Enregistrer mon choix d’alerte", key="save_alert_email_preference", type="primary"):
            saved = set_alert_email_consent(user["id"], bool(alert_email_consent), DATABASE_PATH)
            if saved:
                st.session_state["current_user"] = {
                    **st.session_state.get("current_user", user),
                    "alert_email_consent": int(bool(alert_email_consent)),
                }
                st.success("Votre choix d’alerte par courriel est enregistré.")
            else:
                st.error("Votre choix n’a pas pu être enregistré. Réessayez plus tard.")

        current_consent = bool(st.session_state.get("current_user", user).get("alert_email_consent"))
        if current_consent and alert_email_readiness() == "ready":
            st.success("La livraison des alertes par courriel est prête.")
            with st.expander("Vérifier la configuration Brevo", expanded=False):
                st.caption("Cette vérification ne transmet ni dossier, ni adresse, ni donnée financière et n’envoie aucun courriel.")
                if st.button("Vérifier Brevo", key="verify_brevo_configuration"):
                    configuration = verify_alert_email_configuration()
                    if configuration == "verified":
                        st.success("Brevo confirme que la configuration de courriel est valide.")
                    elif configuration == "credentials_rejected":
                        st.error("Brevo refuse actuellement la clé configurée. Créez ou remplacez la clé API dans les réglages locaux, puis vérifiez de nouveau.")
                    else:
                        st.warning("Brevo n’est pas joignable ou sa configuration est incomplète pour le moment. Aucun courriel n’a été envoyé.")
            with st.expander("Tester la livraison par courriel", expanded=False):
                st.caption("Un seul courriel de test sera envoyé à l’adresse de votre compte. Il ne contient aucune adresse de propriété ni donnée financière.")
                if st.button("Envoyer un courriel test", key="send_alert_email_test"):
                    outcome = send_test_alert_email(int(user["id"]), DATABASE_PATH)
                    if outcome == "sent":
                        st.success("Courriel de test envoyé. Vérifiez votre boîte de réception et les indésirables.")
                    elif outcome == "already_sent":
                        st.info("Un courriel de test a déjà été envoyé pour ce compte.")
                    else:
                        st.error("Le courriel de test n’a pas pu être envoyé. Vérifiez la configuration Brevo et réessayez plus tard.")


def show_account() -> None:
    """Show account credentials forms or the signed-in account summary."""
    st.markdown("<p class='eyebrow'>ESPACE PERSONNEL</p>", unsafe_allow_html=True)
    st.html("<h1>Mon compte</h1>")
    if is_authenticated():
        user = current_user()
        if st.session_state.pop("creator_join_pending", False):
            go_to("Espace créateur"); st.rerun()
        if not user.get("onboarding_completed"):
            _show_onboarding(user)
            return
        if _resume_premium_after_authentication() or _resume_analysis_after_authentication():
            st.rerun()
        safe_name = escape(str(user.get("name") or ""))
        safe_email = escape(str(user.get("email") or ""))
        safe_profile = escape(str(user.get("user_type") or ""))
        safe_horizon = escape(str(user.get("investment_horizon") or ""))
        safe_risk = escape(str(user.get("risk_tolerance") or ""))
        profile_details = [f"Profil : <b>{safe_profile or 'Non renseigné'}</b>"]
        if safe_horizon:
            profile_details.append(safe_horizon)
        if safe_risk:
            profile_details.append(f"risque {safe_risk}")
        st.markdown(
            f"<div class='account-summary'><span class='data-pill real'>Connecté</span>"
            f"<h2>{safe_name}</h2><p>{safe_email}</p><p>Forfait : <b>{'Premium' if user['plan'] == 'premium' else 'Gratuit'}</b></p>"
            f"<p>{' · '.join(profile_details)}</p></div>",
            unsafe_allow_html=True,
        )
        analysis_count = count_analyses(user["id"])
        analyses, plan = st.columns(2)
        analyses.metric("Analyses sauvegardées", analysis_count)
        plan.metric("Statut du forfait", "Premium" if user["plan"] == "premium" else "Gratuit")
        quota = quota_status(user["id"], user, DATABASE_PATH)
        if quota_is_enforced(DATABASE_PATH):
            st.caption(quota["label"])
        else:
            st.caption("Quota mensuel en aperçu pendant la bêta : aucune estimation n’est déduite automatiquement.")
        primary, sign_out, _ = st.columns([1, 1, 2])
        if analysis_count:
            primary.button("Voir mes propriétés", type="primary", on_click=go_to, args=("Mes propriétés",), width="stretch")
        else:
            st.info("Votre espace est prêt. Commencez par analyser une propriété : vous pourrez ensuite conserver votre dossier et vos scénarios ici.")
            primary.button("Analyser une propriété", type="primary", on_click=go_to, args=("Analyser",), width="stretch")
        sign_out.button("Se déconnecter", on_click=logout, width="stretch")
        from components.billing import available_offer, show_billing_actions
        billing_offer, billing_error = available_offer()
        if billing_offer:
            with st.expander("Abonnement et facturation", expanded=False):
                show_billing_actions(user, DATABASE_PATH, billing_offer)
        elif billing_error:
            st.info(billing_error)
        _show_alert_email_preferences(user)
        with st.expander("Préférences pour mes nouvelles analyses", expanded=False):
            st.caption("Ces choix personnalisent vos prochains dossiers. Ils ne modifient jamais les analyses déjà sauvegardées.")
            objective_options = _objective_options(str(user.get("user_objective") or ""))
            profile = st.selectbox(
                "Profil", PROFILE_OPTIONS,
                index=PROFILE_OPTIONS.index(user.get("user_type")) if user.get("user_type") in PROFILE_OPTIONS else 0,
                key="account_profile",
                format_func=lambda value: value or "Choisissez votre profil", filter_mode=None
            )
            objective = st.selectbox(
                "Objectif principal", objective_options,
                index=objective_options.index(str(user.get("user_objective") or "")) if str(user.get("user_objective") or "") in objective_options else 0,
                key="account_objective",
                format_func=lambda value: value or "Choisissez votre objectif", filter_mode=None
            )
            horizon = st.selectbox(
                "Horizon (facultatif)", HORIZON_OPTIONS,
                index=HORIZON_OPTIONS.index(user.get("investment_horizon")) if user.get("investment_horizon") in HORIZON_OPTIONS else 0,
                key="account_horizon", filter_mode=None
            )
            risk = st.selectbox(
                "Tolérance au risque (facultatif)", RISK_OPTIONS,
                index=RISK_OPTIONS.index(user.get("risk_tolerance")) if user.get("risk_tolerance") in RISK_OPTIONS else 0,
                key="account_risk", filter_mode=None
            )
            analytics_consent = st.checkbox(
                "Autoriser les mesures d’utilisation liées à mon compte (facultatif)", value=bool(user.get("analytics_consent")), key="account_analytics_consent",
                help="Désactivées par défaut. Ce choix est distinct des statistiques anonymes de visite, disponibles dans Confidentialité.",
            )
            marketing_consent = st.checkbox(
                "Accepter les communications liées à Cenlio", value=bool(user.get("marketing_consent")), key="account_marketing_consent",
            )
            if st.button("Enregistrer mes préférences", key="save_account_preferences", type="primary"):
                if not profile or not objective:
                    st.error("Choisissez un profil et un objectif principal.")
                else:
                    progress(
                        user["id"], DATABASE_PATH, user_type=profile, user_objective=objective,
                        investment_horizon=horizon, risk_tolerance=risk,
                        analytics_consent=int(analytics_consent), marketing_consent=int(marketing_consent),
                    )
                    st.session_state["current_user"] = {
                        **user, "user_type": profile, "user_objective": objective,
                        "investment_horizon": horizon, "risk_tolerance": risk,
                        "analytics_consent": int(analytics_consent), "marketing_consent": int(marketing_consent),
                        "alert_email_consent": int(bool(user.get("alert_email_consent"))),
                    }
                    st.success("Préférences enregistrées pour vos nouvelles analyses.")
        if not can_use(user, "advanced_comparisons"):
            show_premium_teaser(
                feature="Dossiers suivis, comparaisons, scénarios et rapports",
                title="Passez du calcul ponctuel au suivi de vos décisions.",
                detail="Premium réunit les instantanés, les comparaisons détaillées, le rapport PDF et les changements vérifiables de vos dossiers sauvegardés.",
                key="account_premium",
            )
        st.divider()
        st.subheader("Vie privée et contrôle")
        st.download_button("Télécharger mes données", export_user_data(user["id"], DATABASE_PATH), "cenlio-mes-donnees.json", "application/json")
        st.caption("L'export contient votre profil et vos analyses, jamais votre mot de passe. La suppression efface définitivement le compte, ses analyses et ses retours.")
        confirmation = st.text_input("Pour supprimer, tapez SUPPRIMER", key="delete_account_confirmation")
        if st.button("Supprimer définitivement mon compte", type="secondary"):
            if confirmation != "SUPPRIMER": st.error("Confirmation requise : tapez SUPPRIMER.")
            elif delete_account(user["id"], DATABASE_PATH):
                logout(); st.success("Compte supprimé."); st.rerun()
            else:
                st.error("Un dossier de facturation ou de commissions est associé à votre compte. Annulez tout renouvellement dans Premium et contactez le support pour régler ce dossier et demander la suppression de vos données.")
        if not billing_offer:
            st.caption("Le statut Premium est prévu techniquement; aucun paiement réel n'est activé.")
        return

    if st.session_state.get('return_to_tool_after_auth')=='Dossiers IA':
        st.write('Premier dossier IA gratuit par compte. Connectez-vous ou créez un compte pour déposer vos documents et garder vos dossiers privés.')
    elif st.session_state.get('return_to_tool_after_auth')=='Démarches officielles':
        st.write('Connectez-vous ou créez votre compte pour préparer votre démarche officielle dans une session privée. Vous retrouverez la démarche après connexion; aucun paiement ne démarre ici.')
    elif st.session_state.get('return_to_tool_after_auth')=='Dossiers professionnels':
        st.write("Connectez-vous ou créez votre compte professionnel pour retrouver votre espace privé. L’exemple fictif reste gratuit, sans compte. La création de compte ne déclenche aucun abonnement.")
        st.caption("Cenlio Professionnel : 199 CAD/mois ou 1 999 CAD/an, plus taxes applicables, pour un utilisateur et cinq nouveaux dossiers immobiliers par mois. L’abonnement se choisit ensuite dans l’espace professionnel.")
    else:
        st.write("Créez votre compte par courriel pour essayer les outils et sauvegarder vos analyses, ou connectez-vous. Un premier résultat est offert par outil; Premium débloque de nouveaux calculs.")
    from components.password_recovery import show_recovery
    if show_recovery(DATABASE_PATH):
        return
    entry_tab = st.session_state.get('account_entry_tab', 'Connexion')
    login_tab, register_tab = st.tabs(["Connexion", "Créer un compte"], default=entry_tab)
    with login_tab:
        with st.form("login_form"):
            email = st.text_input("Adresse courriel", key="login_email")
            password = st.text_input("Mot de passe", type="password", key="login_password")
            submitted = st.form_submit_button("Se connecter", type="primary", width="stretch")
        if submitted:
            errors = validate_login_submission(email, password)
            if errors:
                for error in errors:
                    st.error(error)
            elif (user := authenticate_user(email, password)) is None:
                st.error("Adresse courriel ou mot de passe incorrect.")
            else:
                st.session_state["current_user"] = user
                st.success("Connexion réussie.")
                st.rerun()
    with register_tab:
        from services.signup_verification import required as signup_verification_required, request_code
        verify_signup = signup_verification_required()
        challenge = None
        verification_code = None
        if verify_signup:
            # Keep the address tied to the challenge, independently of widget
            # values. Editing it requires a new code and cannot silently bind
            # an old code to a different recipient.
            pending = st.session_state.get("signup_pending_identity")
            challenge = st.session_state.get("signup_challenge")
            if not (isinstance(pending, tuple) and len(pending) == 2 and isinstance(challenge, str)):
                st.session_state.pop("signup_challenge", None)
                st.session_state.pop("signup_pending_identity", None)
                st.caption("Étape 1 sur 2 — Vos coordonnées")
                name = st.text_input("Nom", key="signup_name", max_chars=80, autocomplete="name")
                email = st.text_input("Adresse courriel", key="signup_verified_email", max_chars=254, autocomplete="email")
                st.caption("Nous vérifions votre courriel avant de créer le compte. Le code expire après 10 minutes.")
                if st.button("Recevoir mon code de vérification", key="signup_request_code", type="primary", width="stretch"):
                    errors = validate_registration_identity(name, email)
                    if errors:
                        for error in errors:
                            st.error(error)
                    else:
                        ok, notice, new_challenge = request_code(email, DATABASE_PATH)
                        if ok and new_challenge:
                            st.session_state["signup_pending_identity"] = (name.strip(), email.strip().lower())
                            st.session_state["signup_challenge"] = new_challenge
                            st.session_state["signup_notice"] = notice
                            st.session_state["account_entry_tab"] = "Créer un compte"
                            st.rerun()
                        else:
                            st.warning(notice)
                return

            name, email = pending
            st.caption("Étape 2 sur 2 — Vérification et mot de passe")
            st.text(f"Nom : {name}")
            st.text(f"Adresse courriel : {email}")
            edit, resend = st.columns(2)
            if edit.button("Modifier mes coordonnées", key="signup_edit_identity", width="stretch"):
                # No widgets using these keys have been rendered in this run.
                st.session_state["signup_name"] = name
                st.session_state["signup_verified_email"] = email
                _clear_signup_challenge()
                st.session_state["account_entry_tab"] = "Créer un compte"
                st.rerun()
            if resend.button("Renvoyer un code", key="signup_resend_code", width="stretch"):
                ok, notice, new_challenge = request_code(email, DATABASE_PATH)
                if ok and new_challenge:
                    st.session_state["signup_challenge"] = new_challenge
                    challenge = new_challenge
                    st.session_state.pop("signup_code", None)
                    st.session_state["signup_notice"] = notice
                else:
                    st.warning(notice)
            if st.session_state.get("signup_notice"):
                st.info(st.session_state["signup_notice"])
            st.caption("Le code contient 8 chiffres et expire après 10 minutes. Vérifiez vos courriels indésirables.")
            verification_code = st.text_input("Code de vérification (8 chiffres)", max_chars=8, key="signup_code", autocomplete="one-time-code")

        # The verified flow uses live widgets so customers see validation hints
        # after editing, before submitting. Local mode retains a batched form.
        with (nullcontext() if verify_signup else st.form("register_form")):
            if not verify_signup:
                name = st.text_input("Nom")
                email = st.text_input("Adresse courriel", key="register_email")
            st.caption("Choisissez un mot de passe de 12 caractères minimum (1 024 maximum). Les espaces font partie du mot de passe; vérifiez les espaces accidentels au début ou à la fin.")
            password = st.text_input("Mot de passe", type="password", key="register_password", autocomplete="new-password")
            confirmation = st.text_input("Confirmer le mot de passe", type="password", key="register_confirmation", autocomplete="new-password")
            if verify_signup:
                if password and len(password) < 12:
                    st.warning("Le mot de passe doit contenir au moins 12 caractères.")
                elif len(password) > 1024:
                    st.warning("Le mot de passe doit contenir au plus 1 024 caractères.")
                if confirmation and password != confirmation:
                    st.warning("La confirmation du mot de passe ne correspond pas. Vérifiez chaque caractère, y compris les espaces.")
                elif password and confirmation and 12 <= len(password) <= 1024:
                    st.success("Les deux mots de passe correspondent.")
            if st.session_state.get('return_to_tool_after_auth')=='Dossiers IA':
                referral_code = invitation_code = ''
                st.caption('Après votre inscription, vous retrouverez vos dossiers IA.')
            elif st.session_state.get('return_to_tool_after_auth')=='Démarches officielles':
                with st.expander('Vous avez reçu un code créateur ou une invitation?'):
                    referral_code = st.text_input('Code créateur (facultatif)', value=st.session_state.get('creator_referral', ''), max_chars=50)
                    st.caption('Ce code associe votre inscription au créateur sans changer votre prix. Votre nom et votre courriel ne lui sont pas transmis.')
                    invitation_code = st.text_input("Code d'invitation bêta (si requis)")
                st.caption('Vous retrouverez la démarche officielle après inscription. Aucun abonnement ne démarre.')
            elif st.session_state.get('return_to_tool_after_auth')=='Dossiers professionnels':
                referral_code = ""
                with st.expander('Vous avez reçu un code d’invitation?'):
                    invitation_code = st.text_input("Code d'invitation bêta (si requis)")
                st.caption("Après l’inscription, vous retrouverez l’espace professionnel. Aucun paiement ne démarre lors de la création du compte.")
            else:
                referral_code = st.text_input("Code créateur (facultatif)", value=st.session_state.get("creator_referral", ""), max_chars=50)
                st.caption("Si vous utilisez un code, votre inscription sera liée à ce créateur. Sa rémunération éventuelle suit les conditions de l’offre applicable, sans changer votre prix. Votre nom et votre courriel ne lui sont pas transmis.")
                invitation_code = st.text_input("Code d'invitation bêta (si requis)")
                st.caption("Vous choisirez votre profil et vos préférences dans le court démarrage suivant."
                           " Ces choix peuvent être modifiés plus tard dans Mon compte.")
            if verify_signup:
                submitted = st.button("Créer mon compte", key="signup_submit", type="primary", width="stretch")
            else:
                submitted = st.form_submit_button("Créer mon compte", type="primary", width="stretch")
        if submitted:
            errors = validate_registration(name, email, password, confirmation)
            if verify_signup and (not verification_code or len(verification_code) != 8 or not verification_code.isascii() or not verification_code.isdigit()):
                errors.append("Saisissez le code de vérification à 8 chiffres reçu par courriel.")
            if errors:
                for error in errors:
                    st.error(error)
            else:
                created, message = register_beta_user(
                    name, email, password, DATABASE_PATH, invitation_code=invitation_code, referral_code=referral_code,
                    verification_challenge=challenge, verification_code=verification_code,
                )
                if created:
                    # The account and its invitation, when required, are now
                    # committed together. A failed code cannot consume a beta place.
                    user = _start_new_account_session(email, password)
                    _clear_signup_challenge()
                    if user is None:
                        st.error("Compte créé, mais la connexion locale n’a pas pu démarrer. Connectez-vous avec vos identifiants.")
                        st.session_state["account_entry_tab"] = "Connexion"
                    else:
                        st.session_state["account_creation_notice"] = message
                        st.rerun()
                else:
                    st.error(message)


def _clear_signup_challenge() -> None:
    """Forget the prior challenge and secret widgets when editing an address."""
    for key in ("signup_challenge", "signup_pending_identity", "signup_notice", "signup_code", "register_password", "register_confirmation"):
        st.session_state.pop(key, None)


def _show_onboarding(user: dict) -> None:
    """Render a resumable onboarding without mutating a profile on display."""

    step = int(user.get("onboarding_step") or 1)
    st.markdown("<p class='eyebrow'>DÉMARRAGE</p><h1>Bienvenue dans Cenlio</h1>", unsafe_allow_html=True)
    creation_notice = st.session_state.pop("account_creation_notice", None)
    if isinstance(creation_notice, str) and creation_notice:
        st.success(creation_notice)
    st.progress(step / len(STEPS), text=f"Étape {step} sur {len(STEPS)} — {STEPS[step-1]}")
    selected_profile = user.get("user_type") if user.get("user_type") in PROFILE_OPTIONS else ""
    selected_horizon = user.get("investment_horizon") if user.get("investment_horizon") in HORIZON_OPTIONS else ""
    selected_risk = user.get("risk_tolerance") if user.get("risk_tolerance") in RISK_OPTIONS else ""
    if step == 1:
        st.write("Analysez vos hypothèses avec plus de clarté, avant d’en discuter avec un professionnel.")
    elif step == 2:
        selected_profile = st.selectbox(
            "Votre profil", PROFILE_OPTIONS,
            index=PROFILE_OPTIONS.index(selected_profile) if selected_profile else 0,
            format_func=lambda value: value or "Choisissez votre profil", filter_mode=None
        )
    elif step == 3:
        saved_objective = str(user.get("user_objective") or "")
        objective_options = _objective_options(saved_objective)
        objective = st.selectbox(
            "Votre objectif principal", objective_options,
            index=objective_options.index(saved_objective) if saved_objective in objective_options else 0,
            format_func=lambda value: value or "Choisissez ce que vous voulez faire", filter_mode=None
        )
    elif step == 4:
        selected_horizon = st.selectbox("Horizon (facultatif)", HORIZON_OPTIONS, index=HORIZON_OPTIONS.index(selected_horizon), filter_mode=None)
    elif step == 5:
        selected_risk = st.selectbox("Tolérance au risque (facultatif)", RISK_OPTIONS, index=RISK_OPTIONS.index(selected_risk), filter_mode=None)
    elif step == 6:
        st.info("ImmoValue propose une fourchette expérimentale à partir des comparables que vous fournissez.")
    elif step == 7:
        st.info("ImmoScore mesure l’adéquation de vos hypothèses financières à votre profil.")
    elif step == 8:
        st.info("La confiance mesure la qualité et la complétude des données, pas la probabilité d’un bon achat.")
    else:
        accepted = st.checkbox("Je reconnais que Cenlio n’est pas une évaluation officielle, ne remplace pas un professionnel et ne garantit aucune recommandation.", value=bool(user.get("limitations_accepted")))
    left, later, right = st.columns(3)
    if left.button("Précédent", disabled=step == 1):
        progress(user["id"], DATABASE_PATH, onboarding_step=step - 1)
        st.rerun()
    if later.button("Reprendre plus tard"):
        go_to("Accueil")
        st.rerun()
    if step < len(STEPS):
        if right.button("Suivant"):
            values = {"onboarding_step": step + 1}
            if step == 2:
                values["user_type"] = selected_profile
                if not selected_profile:
                    st.error("Choisissez votre profil pour continuer.")
                    return
            elif step == 3:
                values["user_objective"] = objective.strip()
                if not values["user_objective"]:
                    st.error("Indiquez votre objectif principal pour continuer.")
                    return
            elif step == 4:
                values["investment_horizon"] = selected_horizon
            elif step == 5:
                values["risk_tolerance"] = selected_risk
            progress(user["id"], DATABASE_PATH, **values)
            st.rerun()
    elif right.button("Terminer"):
        progress(user["id"], DATABASE_PATH, limitations_accepted=1 if accepted else 0)
        if complete(user["id"], DATABASE_PATH):
            st.success("Onboarding terminé.")
            _resume_premium_after_authentication() or _resume_analysis_after_authentication()
            st.rerun()
        else: st.error("Profil, objectif et reconnaissance des limites requis.")
