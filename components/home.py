"""Goal-led home: useful examples before personal analysis and paid scenarios."""
import base64
from pathlib import Path
import streamlit as st
from components.sidebar import go_to

IMAGE = Path(__file__).resolve().parents[1] / 'assets' / 'images' / 'cenlio-hero.png'

@st.cache_data(show_spinner=False)
def _hero():
    if not IMAGE.exists():
        return ''
    encoded = base64.b64encode(IMAGE.read_bytes()).decode()
    return f"background-image:linear-gradient(95deg,rgba(7,23,45,.96),rgba(7,23,45,.60)),url('data:image/png;base64,{encoded}');"

def _start_from_home():
    # Address lookup and consent remain in the analysis form.
    st.session_state['address_form_start_empty'] = True
    st.session_state.pop('home_address_pending', None)
    go_to('Analyser')

def show_home():
    st.markdown(
        f"<section class='hero-image-panel' style=\"{_hero()}\"><div class='hero-content'>"
        "<p class='hero-eyebrow'><span class='notranslate'>CENLIO</span> — L’immobilier, plus clair.</p>"
        "<div class='hero-title' role='heading' aria-level='1'>Votre budget. La valeur. Le vrai coût.</div>"
        "<p class='hero-copy'>Votre prochaine maison commence par les bons chiffres. Estimez jusqu’à quel prix chercher, examinez la valeur d’une propriété et comparez ce qu’elle vous coûterait avant de faire une offre.</p>"
        "<p class='hero-proof'><span>Pour les projets au Québec</span><span>Exemples sans compte</span><span>Vos hypothèses visibles</span></p>"
        "</div></section>", unsafe_allow_html=True)
    st.markdown("<h2>Où en êtes-vous dans votre projet?</h2><p>Commencez par la question qui vous concerne.</p>", unsafe_allow_html=True)
    goals = [
        ('01', 'Combien puis-je acheter?', 'Fixez un prix de recherche selon vos revenus, vos dettes, votre mise de fonds et vos dépenses. Voyez aussi la place qui reste dans votre budget.', 'Estimer mon budget d’achat maximal', 'Mon budget', 'home_budget'),
        ('02', 'Cette maison vaut-elle son prix?', 'Distinguez le prix demandé, la valeur municipale et une estimation marchande lorsque les comparables nécessaires sont disponibles.', 'Analyser une propriété', 'Analyser', 'home_analysis'),
        ('03', 'Quelle offre me coûte le moins?', 'Un taux plus bas ne raconte pas toute l’histoire. Comparez les paiements, les intérêts, les frais et le montant qui reste à rembourser.', 'Comparer mes offres hypothécaires', 'Comparer mes offres', 'home_offers'),
    ]
    for column, (number, title, copy, label, page, key) in zip(st.columns(3), goals):
        with column:
            st.markdown(f"<article class='step-card'><span class='step-number'>{number}</span><h3>{title}</h3><p>{copy}</p></article>", unsafe_allow_html=True)
            if page == 'Analyser':
                st.button(label, on_click=_start_from_home, key=key, width='stretch')
            else:
                st.button(label, on_click=go_to, args=(page,), key=key, width='stretch')
    st.caption('Le budget est une estimation, pas une préapprobation. ImmoValue exige au moins trois ventes comparables admissibles fournies par vous et la superficie habitable. Le rôle municipal est un repère fiscal, pas un prix de vente.')

    st.markdown("<div class='section-space'></div><h2>Voyez ce que les chiffres peuvent changer.</h2>", unsafe_allow_html=True)
    example, action = st.columns([1.2, 1])
    with example:
        st.markdown("<article class='dossier-preview'><span class='data-pill simulated'>Exemple fictif</span><h3>Un paiement plus bas peut coûter plus cher.</h3><p>Dans notre exemple de deux offres, l’une réduit le paiement mensuel, mais ses frais font monter le coût du financement. Le comparateur affiche les deux côtés du calcul.</p><p>Prêt de 100 000 dollars · 25 ans · comparaison sur 12 mois. Aucune offre du marché ni économie garantie.</p></article>", unsafe_allow_html=True)
    with action:
        st.write('Vous voulez comprendre avant de vous inscrire? Les exemples utilisent des chiffres fictifs, sans vos renseignements personnels.')
        st.button('Voir l’exemple des deux offres', on_click=go_to, args=('Comparer mes offres',), key='home_offer_example', width='stretch')
        st.button('Essayer un exemple complet', on_click=go_to, args=('Démonstration',), key='home_demo', width='stretch')
        st.link_button('Voir Cenlio en 30 secondes', '/exemples', width='stretch')
        st.markdown('[Budget d’achat au Québec](/budget-achat-maison-quebec) · [Comparer deux offres hypothécaires](/comparer-offres-hypothecaires-quebec)')

    st.markdown("<div class='section-space'></div><h2>Commencez gratuitement. Comparez davantage avec Premium.</h2>", unsafe_allow_html=True)
    for column, number, title, copy in zip(st.columns(3), ('01', '02', '03'),
        ('Découvrez un exemple', 'Entrez vos propres chiffres', 'Testez d’autres possibilités'),
        ('Sans compte, découvrez le fonctionnement avec une démonstration fictive.',
         'Créez votre compte par courriel. Un premier résultat personnel est offert par outil; vous pouvez le relire avec les mêmes chiffres.',
         'Premium permet de nouveaux calculs dans ces outils et donne accès aux fonctions de dossier, de comparaison et de suivi disponibles.')):
        with column:
            st.markdown(f"<article class='step-card'><span class='step-number'>{number}</span><h3>{title}</h3><p>{copy}</p></article>", unsafe_allow_html=True)
    st.caption('ImmoValue a sa propre limite gratuite, indiquée dans Premium. Les estimations et alertes dépendent des données réellement disponibles.')
    st.button('Voir le prix et les fonctions Premium', on_click=go_to, args=('Premium',), key='home_premium', width='stretch')

    with st.expander('Vous êtes déjà propriétaire ou votre hypothèque se renouvelle?'):
        st.write('Revoyez votre paiement et ce qui reste pour vos autres dépenses. Vous pouvez aussi comparer deux offres de renouvellement à taux fixe.')
        st.button('Mes questions : renouvellement, frais et budget', on_click=go_to, args=('Mes questions',), key='home_questions', width='stretch')
    with st.expander('Vous avez repéré une propriété sur Centris?'):
        st.write('Relevez l’adresse, le prix et les caractéristiques, puis saisissez-les dans Cenlio. Les annonces ne sont pas importées automatiquement. À l’étape d’analyse, vous choisissez si Cenlio peut consulter les renseignements publics disponibles.')
        st.caption('Cenlio est indépendant, sans affiliation avec Centris. Une simulation ne remplace pas un courtier, une évaluation professionnelle ou une inspection.')
        st.link_button('Chercher une propriété sur Centris', 'https://www.centris.ca/fr')
    st.markdown("<div class='section-space'></div><h2>Vous accompagnez des acheteurs ou des propriétaires?</h2><p>Découvrez comment utiliser les outils Cenlio dans votre travail et discuter d’un partenariat.</p>", unsafe_allow_html=True)
    st.button('Découvrir Cenlio pour les professionnels', on_click=go_to, args=('Espace professionnels',), key='home_pros', width='stretch')
    st.markdown('<p><a href="/valeur-propriete-quebec">Comprendre la valeur d’une propriété au Québec</a> · <a href="mailto:contactcenlio@gmail.com">Contacter Cenlio</a></p>', unsafe_allow_html=True)
