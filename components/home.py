"""A clear front door for Quebec document workflows, with legacy tools available."""
import streamlit as st
from components.sidebar import go_to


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
    st.markdown('''<section class="cenlio-hero"><div class="cenlio-hero-main">
      <p class="cenlio-kicker">POUR LES PARTICULIERS ET LES ENTREPRISES DU QUÉBEC</p>
      <h1 class="hero-title">Moins de paperasse.<br>Vos dossiers en ordre.</h1>
      <p class="cenlio-lead">Vous rénovez votre maison, gérez une PME ou faites de la tenue de livres? Déposez vos soumissions, factures, reçus ou propositions de fournisseurs.
      En 2027, gagnez du temps sur la saisie. L’IA regroupe les montants et leurs sources. Vérifiez, enregistrez et retrouvez vos dossiers par nom.</p>
      <div class="cenlio-pills"><span>Lecture assistée par IA</span><span>PDF prêt à vérifier</span><span>Espace privé</span></div>
      </div><div class="cenlio-preview" aria-label="Aperçu illustratif de dossier">
      <p class="cenlio-kicker">VOTRE DOSSIER, AU CLAIR</p><h2>Projet de rénovation</h2>
      <div class="cenlio-preview-row"><span>Travaux et entreprise</span><strong>Renseignements regroupés</strong></div>
      <div class="cenlio-preview-row"><span>Prix et dates différents</span><strong>À départager</strong></div>
      <div class="cenlio-preview-row"><span>Pièces manquantes</span><strong>À compléter</strong></div>
      <p class="cenlio-preview-note">Illustration du parcours · aucune donnée client</p></div></section>''',unsafe_allow_html=True)
    left,right=st.columns([2,1])
    left.button('Essayer gratuitement les Dossiers IA',type='primary',on_click=_trial,key='home_document_ai',width='stretch')
    right.button('Voir un dossier exemple',on_click=_example,key='home_pro_demo',width='stretch')
    st.markdown('**Un premier brouillon IA réussi gratuit, sans carte.** Les exemples sont accessibles sans compte.')
    st.caption('Ensuite : 199 CAD/mois ou 1 999 CAD/an, taxes applicables, s’il y a lieu. Limite de 3 tentatives par compte et 30 pour tout le site par jour UTC, dont 10 réservées aux abonnés.')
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
    st.subheader("Préparer une démarche officielle")
    st.write("Un parcours documentaire distinct, sans abonnement ni envoi à l’IA : préparer une soumission à un appel d’offres public, répondre à certaines demandes de justificatifs fiscaux ou constituer un dossier de rénovation au Québec à partir des exigences municipales actuelles. Vous fournissez les exigences actuelles, vérifiez chacune des pièces et téléchargez une archive privée si les contrôles sont satisfaits.")
    st.markdown("**Appels d’offres publics du Québec** · **Justificatifs fiscaux (ARC ou Revenu Québec)** · **Permis de rénovation municipal partout au Québec**.")
    st.button("Préparer ma démarche officielle", on_click=go_to, args=("Démarches officielles",), key="home_official_dossier", width="stretch")
    st.caption("Les exigences réelles de l’autorité font foi; Cenlio ne signe, ne dépose et ne garantit aucune acceptation.")
    st.subheader('Vous gardez le dernier mot')
    st.write('Les renseignements trouvés montrent leur document d’origine. Les valeurs différentes restent à choisir et les informations absentes restent à compléter. Votre confirmation prépare le PDF; votre accord conserve le dossier dans votre espace.')
    st.caption('Cenlio prépare un document de travail. Il ne signe pas de contrat et ne confirme ni permis, ni admissibilité fiscale, ni conformité.')
    with st.expander('Vous travaillez en immobilier?'):
        st.write('Le Dossier immobilier est un outil distinct, sans envoi au fournisseur IA : vendre pour acheter, calendrier d’argent, chevauchement des transactions et rapport client.')
        st.button('Ouvrir le dossier immobilier',on_click=go_to,args=('Dossiers professionnels',),key='home_work',width='stretch')
        st.caption('Inclus avec Cenlio Professionnel à 199 CAD/mois ou 1 999 CAD/an, cinq nouveaux dossiers immobiliers par mois pour un utilisateur, taxes applicables, s’il y a lieu. Conditions détaillées avant paiement.')
        for label,page in [('Mon budget d’achat','Mon budget'),('Comparer des hypothèques','Comparer mes offres'),('Analyser une propriété','Analyser')]:
            st.button(label,on_click=go_to,args=(page,),key='home_'+page)
    st.markdown('[Dossiers IA pour les entrepreneurs](/dossiers-ia-entrepreneurs-quebec) · [Guides pratiques gratuits](/guides-entrepreneurs-quebec) · [Parler à Cenlio](mailto:contactcenlio@gmail.com) · [Confidentialité](/confidentialite) · [Conditions](/conditions)')
