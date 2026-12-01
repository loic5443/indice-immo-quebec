"""Professional entry point: existing paid tools and honest partnership interest."""
from urllib.parse import urlencode
import streamlit as st
from components.sidebar import go_to


def show_professionals():
    st.title('Cenlio pour les professionnels')
    st.write('Préparez vos échanges avec des chiffres clairs : budget d’achat estimé, coût d’une propriété, renouvellement et comparaison de deux offres hypothécaires saisies.')
    st.subheader('Utiliser les outils dans votre travail')
    st.write('Le compte gratuit donne un premier résultat dans chaque outil. Premium débloque de nouveaux calculs, les scénarios personnalisés et les fonctions de dossier disponibles. Chaque utilisateur utilise son propre compte; aucune licence d’équipe n’est incluse.')
    st.button('Voir les outils et le prix Premium', on_click=go_to, args=('Premium',), type='primary')
    st.button('Comparer deux offres', on_click=go_to, args=('Comparer mes offres',))
    st.subheader('Préparer un partenariat avec Cenlio')
    st.write('Vous souhaitez une offre d’équipe ou discuter de visibilité professionnelle? Présentez votre entreprise, votre secteur et votre besoin à Cenlio. Les modalités seront étudiées avec vous; aucun paiement ne commence ici.')
    st.caption('Les offres d’équipe, les placements commandités et le réseau de mise en relation ne sont pas encore actifs. Aucun volume de demandes ni client exclusif n’est promis. Cenlio ne collecte ni ne revend ici les coordonnées de particuliers.')
    query = urlencode({'subject': 'Cenlio — intérêt professionnel', 'body': 'Bonjour Cenlio,\n\nEntreprise :\nSecteur desservi :\nBesoin (outils / équipe / visibilité) :\n\nMerci.'})
    st.link_button('Présenter mon intérêt à Cenlio', 'mailto:contactcenlio@gmail.com?'+query)
    st.caption('Votre logiciel de courriel s’ouvre; rien n’est envoyé automatiquement. Évitez les renseignements personnels de vos clients dans ce premier contact.')
    st.info('Cenlio fournit des simulations et des renseignements selon les données disponibles. Il ne remplace pas un courtier, un évaluateur agréé, un inspecteur, un notaire ou un avis fiscal. Les frais ou partenariats professionnels ne modifieront pas les formules de calcul.')
