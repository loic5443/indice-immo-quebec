"""Professional-first Cenlio home, with a useful public preview."""
import streamlit as st
from components.sidebar import go_to


def show_home():
    st.markdown("<section class='hero-image-panel pro-hero'><div class='hero-content'><p class='hero-eyebrow'>CENLIO POUR LES PROFESSIONNELS</p><h1 class='hero-title'>Déposez les documents.<br>Préparez le dossier client.</h1><p class='hero-copy'>Cenlio repère les chiffres lisibles et leur source. Vérifiez les propositions, complétez ce qui manque et préparez les scénarios et le rapport client, sans tout retaper.</p><p class='hero-proof'><span>Chiffres et sources visibles</span><span>Rapport client PDF</span><span>199 $ CA / mois</span></p></div></section>", unsafe_allow_html=True)
    st.button('Voir un dossier exemple, sans compte', on_click=go_to,args=('Dossiers professionnels',),type='primary',key='home_pro_demo',width='stretch')
    st.caption('199 $ CA/mois. Exemple fictif sans compte. Cinq nouveaux dossiers par période mensuelle, pour un utilisateur. Taxes applicables en sus. Renouvellement automatique; annulation du renouvellement en ligne.')
    with st.container(border=True):
        st.subheader('Dossiers IA : voyez les documents de test')
        st.write('Soumission de plusieurs pages, factures avec tableaux et photo de reçu : découvrez les formats sur lesquels nous préparons le nouveau parcours.')
        from services.dossier_ai import configured
        if not configured():
            st.caption('L’IA n’est pas encore activée. Les exemples sont fictifs et consultables gratuitement, sans compte; ils ne prouvent pas encore la qualité ni la vitesse de l’extraction IA.')
        st.button('Voir les documents et le pilote IA', on_click=go_to, args=('Dossiers IA',), key='home_document_ai', width='stretch')
    st.subheader('Moins de calculs à reprendre. Une discussion plus claire.')
    for col,title,body in zip(st.columns(3),('1. Déposez les documents','2. Vérifiez les chiffres','3. Remettez le rapport'),('Ajoutez le relevé hypothécaire, les renseignements des propriétés et le budget. PDF, images, Word ou texte.','Chaque proposition montre sa source. Choisissez entre les valeurs différentes et complétez les champs non reconnus.','Préparez le calendrier d’argent, les scénarios de retard de vente et le PDF à remettre au client. Gardez le dossier à jour.')):
        with col:
            with st.container(border=True):
                st.subheader(title)
                st.write(body)
    st.subheader('« Et si ma maison ne se vend pas à temps? »')
    st.write('Préparez votre réponse avec le calendrier des entrées et des sorties d’argent, les coûts du chevauchement et les points à confirmer avec le prêteur et le notaire. Les chiffres restent des hypothèses tant qu’ils ne sont pas confirmés.')
    st.button('Ouvrir mon espace professionnel',on_click=go_to,args=('Dossiers professionnels',),key='home_work',width='stretch')
    st.subheader('Le temps gagné se mesure sur vos vrais dossiers.')
    st.write('Indiquez votre durée habituelle de préparation. Cenlio affiche le temps entre le démarrage de la mesure et l’enregistrement. Comparez ensuite la qualité et le temps total du travail, y compris vos vérifications. Le temps de lecture des documents est affiché séparément. Aucun dossier complet en 30 secondes n’est garanti.')
    st.link_button('Organiser une démonstration avec Cenlio','mailto:contactcenlio@gmail.com?subject=D%C3%A9monstration%20professionnelle')
    with st.expander('Vous préparez votre propre achat?'):
        st.write('Les outils pour particuliers restent disponibles. Le dossier professionnel ne remplace pas une préapprobation, une évaluation immobilière ou les conseils de vos professionnels.')
        for label,page in [('Estimer mon budget d’achat','Mon budget'),('Comparer mes offres hypothécaires','Comparer mes offres'),('Analyser une propriété','Analyser')]:
            st.button(label,on_click=go_to,args=(page,),key='home_'+page,width='stretch')
    st.markdown('[Découvrir l’offre professionnelle](/professionnels) · [Conditions](/conditions) · [Confidentialité](/confidentialite) · [contactcenlio@gmail.com](mailto:contactcenlio@gmail.com)')
