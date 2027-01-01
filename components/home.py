"""A clear front door for Quebec document workflows, with legacy tools available."""
import streamlit as st
from components.sidebar import go_to
from components.official_navigation import JOURNEYS, open_official_workflow
from services.public_seo import FACEBOOK_URL, INSTAGRAM_URL


def _trial():
    from components.usage_measurement import measure
    measure("ai_trial_intent")
    go_to("Dossiers IA")


def _example():
    from components.usage_measurement import measure
    measure("ai_example_intent")
    st.session_state['dossier_examples_open']=True
    go_to('Dossiers IA')


def show_home():
    with st.container(key="home_hero"):
        intro, preview = st.columns([1.6, 1], gap="large", vertical_alignment="center")
        with intro:
            st.markdown("""<div class="cenlio-hero-main">
              <p class="cenlio-kicker">CENLIO · POUR LE QUÉBEC</p>
              <h1 class="hero-title">Vos démarches.<br>Un dossier clair.</h1>
              <p class="cenlio-lead">Appels d’offres, permis de rénovation, justificatifs fiscaux : rassemblez vos pièces, repérez ce qui manque et vérifiez votre dossier avant le dépôt.</p>
              </div>""", unsafe_allow_html=True)
            st.button("Préparer gratuitement ma démarche", on_click=open_official_workflow,
                      key="home_official_dossier", type="primary", width="stretch")
            st.caption("Démarches officielles : compte gratuit, sans abonnement et sans fournisseur IA.")
            st.button("Voir un dossier exemple", on_click=_example, key="home_pro_demo", width="stretch")
            st.caption("Exemples Dossiers IA accessibles sans compte, sans carte et sans envoyer vos fichiers.")
        with preview:
            st.markdown("""<div class="cenlio-preview" aria-label="Aperçu illustratif de dossier">
              <p class="cenlio-kicker">EXEMPLE FICTIF · APPEL D’OFFRES</p>
              <h2>Votre liste de vérification</h2>
              <div class="cenlio-preview-row"><span>Bordereau de prix</span><strong>Pièce jointe</strong></div>
              <div class="cenlio-preview-row"><span>Formulaire signé</span><strong>À vérifier</strong></div>
              <div class="cenlio-preview-row"><span>Dernier addenda</span><strong>À confirmer</strong></div>
              <p class="cenlio-preview-note">Exigences fictives : chaque démarche dépend des instructions réelles.</p>
              <a class="cenlio-preview-link" href="/guides/preparer-soumission-appel-offres-quebec">Voir l’exemple d’appel d’offres →</a></div>""", unsafe_allow_html=True)
    st.subheader("Quelle démarche préparez-vous?")
    st.caption("Sans abonnement, avec un compte gratuit. Les trois parcours documentaires sont distincts des Dossiers IA.")
    for col, (slug, title, description, guide) in zip(st.columns(3), JOURNEYS):
        with col:
            with st.container(border=True):
                st.subheader(title)
                st.write(description)
                st.button("Commencer", key="home_official_" + slug, on_click=open_official_workflow, args=(slug,), type="primary", width="stretch")
                st.link_button("Voir les documents à prévoir", guide, width="stretch")
    st.markdown("**1. Décrivez votre demande · 2. Ajoutez les documents nécessaires · 3. Vérifiez et exportez.**")
    st.caption("Cenlio organise vos pièces et contrôle leur présence, leur format et vos confirmations, sans fournisseur IA dans ces trois parcours. Les exigences réelles de l’autorité font foi; Cenlio ne signe, ne dépose et ne garantit aucune acceptation.")
    st.markdown("**Une question avant de commencer?** [Écrivez à Cenlio](mailto:contactcenlio@gmail.com?subject=Question%20sur%20Cenlio) ou [consultez nos guides gratuits](/guides-entrepreneurs-quebec).")
    st.divider()
    st.subheader("Gagnez aussi du temps avec les Dossiers IA")
    st.write("Déposez vos soumissions, factures et propositions de fournisseurs pour préparer un brouillon de travail avec les renseignements et leurs sources à vérifier.")
    left,right=st.columns([2,1])
    left.button('Essayer gratuitement les Dossiers IA',type='primary',on_click=_trial,key='home_document_ai',width='stretch')
    right.button('Découvrir les trois exemples',on_click=_example,key='home_ai_examples_secondary',width='stretch')
    st.markdown('**Un premier brouillon IA réussi gratuit, sans carte.** Les exemples sont accessibles sans compte.')
    st.markdown("**Cenlio Professionnel : 199 CAD/mois ou 1 999 CAD/an**, plus taxes applicables, s’il y a lieu. L’abonnement permet de nouvelles préparations IA, le PDF après votre vérification, le CSV des factures et cinq nouveaux dossiers immobiliers par mois pour un utilisateur.")
    st.caption("Même avec abonnement : 3 tentatives IA par compte et 30 pour tout le site par jour UTC, dont 10 réservées aux abonnés, échecs compris. Les démarches officielles restent sans abonnement.")
    st.button('Voir les offres et abonnements', on_click=go_to, args=('Premium',), key='home_offers', width='stretch')
    st.markdown('<div class="cenlio-steps"><span><b>1</b> Déposez vos fichiers</span><span><b>2</b> Vérifiez les propositions</span><span><b>3</b> Gardez votre dossier</span></div>',unsafe_allow_html=True)
    st.subheader('Les 3 types de dossiers IA disponibles')
    for col,title,text,tag in zip(st.columns(3),
        ('Travaux et rénovation','Factures et reçus','Fiche fournisseur'),
        ('Rassemblez le chantier, les travaux, le prix, les dates et les conditions d’une soumission. Les avenants restent visibles.',
         'Gardez une facture par ligne, avec son fournisseur, ses taxes et son total. Exportez les valeurs vérifiées en CSV.',
         'Préparez une fiche avec les coordonnées et la proposition reçue. Repérez les renseignements encore à confirmer.'),
        ('PARTICULIERS ET ENTREPRENEURS','GESTION ET TENUE DE LIVRES','PME ET GESTION IMMOBILIÈRE')):
        with col:
            with st.container(border=True):
                st.caption(tag);st.subheader(title);st.write(text)
    st.caption('Trois parcours actuellement disponibles, pour préparer un dossier de travail à vérifier. Un document mal adapté peut donner un résultat incomplet; sans renseignement vérifiable, aucun dossier n’est produit.')
    st.subheader('Vous gardez le dernier mot')
    st.write('Dans Dossiers IA, les renseignements trouvés montrent leur document d’origine. Les valeurs différentes restent à choisir et les informations absentes restent à compléter. Votre confirmation prépare le PDF; votre accord conserve le dossier dans votre espace.')
    st.caption('Cenlio prépare un document de travail. Il ne signe pas de contrat et ne confirme ni permis, ni admissibilité fiscale, ni conformité.')
    with st.expander('Vous travaillez en immobilier?'):
        st.write('Le Dossier immobilier est un outil distinct, sans envoi au fournisseur IA : vendre pour acheter, calendrier d’argent, chevauchement des transactions et rapport client.')
        st.button('Ouvrir le dossier immobilier',on_click=go_to,args=('Dossiers professionnels',),key='home_work',width='stretch')
        st.caption('Inclus avec Cenlio Professionnel à 199 CAD/mois ou 1 999 CAD/an, cinq nouveaux dossiers immobiliers par mois pour un utilisateur, taxes applicables, s’il y a lieu. Conditions détaillées avant paiement.')
        for label,page in [('Mon budget d’achat','Mon budget'),('Comparer des hypothèques','Comparer mes offres'),('Analyser une propriété','Analyser')]:
            st.button(label,on_click=go_to,args=(page,),key='home_'+page)
    st.divider()
    st.subheader("Restons en contact")
    st.write("Retrouvez nos conseils et démonstrations pour préparer vos dossiers au Québec. Une question ou des besoins d’équipe? Écrivez-nous pour discuter d’une offre adaptée, sans engagement.")
    contact, facebook, instagram = st.columns(3)
    contact.link_button("Écrire à Cenlio", "mailto:contactcenlio@gmail.com?subject=Question%20sur%20Cenlio", width="stretch")
    facebook.link_button("Facebook Cenlio", FACEBOOK_URL, width="stretch")
    instagram.link_button("Instagram Cenlio", INSTAGRAM_URL, width="stretch")
    st.caption("Pour votre sécurité, ne transmettez pas de documents confidentiels au premier courriel.")
    st.markdown('[Dossiers IA pour les entrepreneurs](/dossiers-ia-entrepreneurs-quebec) · [Guides pratiques gratuits](/guides-entrepreneurs-quebec) · [Confidentialité](/confidentialite) · [Conditions](/conditions)')
