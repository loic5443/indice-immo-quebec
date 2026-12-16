"""Private document AI pilot; never silently treats suggestions as verified facts."""
import hashlib
import streamlit as st
from components.account import current_user, is_authenticated
from components.sidebar import go_to
from data.database import DATABASE_PATH
from services.dossier_ai import PROFILES, DossierAIError, configured, provider_details, review, report_pdf
from services.dossier_ai_service import pilot_allowed, prepare


def _show_examples():
    from services.dossier_ai_examples import packs, archive
    with st.expander('Voir un dossier exemple, sans envoyer de documents', expanded=st.session_state.pop('dossier_examples_open',False),key='document_examples_expander'):
        st.write('Ces exemples reproduisent la forme de documents clients : soumission de plusieurs pages, tableaux, avenant, factures, présentation fournisseur et photo de reçu. Les noms, coordonnées et transactions sont inventés.')
        examples = packs()
        example_profile = st.selectbox('Ensemble à examiner', list(examples), format_func=lambda p: examples[p]['title'], key='document_examples_profile', filter_mode=None)
        pack = examples[example_profile]
        st.download_button('Télécharger les trois documents et le guide', archive(example_profile), f'Cenlio-exemples-{example_profile}.zip', 'application/zip', key='document_examples_zip_'+example_profile,on_click='ignore')
        for index, (name, data) in enumerate(pack['documents']):
            st.download_button('Ouvrir / télécharger : '+name, data, name, 'image/jpeg' if name.endswith('.jpg') else 'application/pdf', key=f'document_examples_{example_profile}_{index}',on_click='ignore')
        st.caption('Ces documents sont des entrées de test. Les points ci-dessous sont une référence préparée par Cenlio, pas des résultats produits par une IA.')
        for line in pack['checks']:
            st.text('• '+line)
        from scripts.document_ai_benchmark import benchmark_folder
        import os
        live_folder = benchmark_folder(os.environ)
        if live_folder and (live_folder/'report.json').is_file():
            try:
                import json
                live_report = json.loads((live_folder/'report.json').read_text(encoding='utf-8'))
                case = live_report['cases'].get(example_profile)
                if case and case['status'] == 'prepared':
                    st.subheader('Résultat du test réel sur ces documents fictifs')
                    st.write(f"Brouillon obtenu en {case['seconds']:.2f} secondes de traitement serveur, lecture et PDF compris. Ce résultat reste à vérifier; ce n’est pas un délai garanti pour vos documents.")
                    from datetime import datetime
                    from zoneinfo import ZoneInfo
                    day=datetime.fromisoformat(live_report['started_at']).astimezone(ZoneInfo('America/Toronto')).date().isoformat()
                    st.caption('Essai réalisé le '+day+' (heure du Québec). Afficher ce résultat ne lance pas de nouvel appel IA.')
                    usage = case['result'].get('usage',{})
                    if usage.get('total_tokens'):
                        st.write(f"Consommation mesurée : {usage['total_tokens']} unités de texte, entrée et sortie comprises.")
                    st.download_button('Télécharger le brouillon du véritable essai IA', (live_folder/(example_profile+'.pdf')).read_bytes(), 'Cenlio-essai-IA-'+example_profile+'.pdf', 'application/pdf', key='ai_real_pdf_'+example_profile,on_click='ignore')
                elif case:
                    st.warning('Le test réel de cet ensemble n’a pas abouti : '+case['error'])
                st.download_button('Télécharger les mesures des essais fictifs', json.dumps(live_report,ensure_ascii=False,indent=2),'Cenlio-mesures-IA-fictives.json','application/json',key='ai_real_measurements',on_click='ignore')
            except (ValueError,KeyError,OSError):
                pass



def show_dossier_ai():
    from components.dossier_workflow import show_workspace
    user=current_user() if is_authenticated() else None
    show_workspace(DATABASE_PATH,user,configured(),pilot_allowed(user['id'],DATABASE_PATH) if user else False,_show_examples)
