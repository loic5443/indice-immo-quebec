"""Private document AI pilot; never silently treats suggestions as verified facts."""
import streamlit as st
from components.account import current_user, is_authenticated
from data.database import DATABASE_PATH
from services.dossier_ai import PROFILES, DossierAIError, configured, report_pdf
from services.dossier_ai_service import pilot_allowed


def _benchmark_result(profile):
    """Load only Cenlio's own fictional benchmark; not private dossiers."""
    from scripts.document_ai_benchmark import benchmark_folder
    from services.dossier_ai_examples import corrected_fictional_draft
    from datetime import datetime
    from zoneinfo import ZoneInfo
    import json
    import os
    try:
        folder = benchmark_folder(os.environ)
        if folder is None:
            return None
        report = json.loads((folder/'report.json').read_text(encoding='utf-8'))
        if report.get('scope') != 'Documents fictifs fournis par Cenlio uniquement':
            return None
        case = report['cases'].get(profile)
        if not case or case.get('status') != 'prepared':
            return None
        original = case['result']
        if original.get('profile') != profile or original.get('reviewed'):
            return None
        day = datetime.fromisoformat(report['started_at']).astimezone(ZoneInfo('America/Toronto')).date().isoformat()
        draft, removed = corrected_fictional_draft(original)
        pdf = report_pdf(draft) if removed else (folder/(profile+'.pdf')).read_bytes()
        if not pdf.startswith(b'%PDF'):
            return None
        return dict(day=day, original=report, case=case, draft=draft, removed=removed, pdf=pdf)
    except (KeyError, TypeError, ValueError, OSError, DossierAIError):
        return None


def _render_actual_example(profile, actual, nested=False):
    from services.dossier_presentation import review_checklist, expense_rows
    import json
    draft = actual['draft']
    checklist = review_checklist(draft)
    missing = sum(len(row['missing']) for row in checklist)
    conflicts = sum(len(row['conflicts']) for row in checklist)
    st.markdown('<div class="cenlio-example-stat"><b>Brouillon non vérifié</b> · '
                + str(missing) + ' champ(s) à compléter · '
                + str(conflicts) + ' différence(s) à départager</div>', unsafe_allow_html=True)
    st.caption("Aperçu de valeurs proposées dans les documents fictifs. Le PDF contient les références et extraits d’origine; aucune valeur n’est certifiée.")
    if profile == 'expenses':
        for row in expense_rows(draft):
            st.text(f"{row['Document']} — {row['Fournisseur'] or 'Fournisseur à compléter'} · {row['Total et devise indiqués'] or 'Total à compléter'}")
    else:
        fields = ('client_reference', 'quoted_cost', 'planned_date') if profile == 'renovation' else ('company', 'email', 'quote_reference')
        for field in fields:
            values = list(dict.fromkeys(item['value'] for item in draft['candidates'] if item['field'] == field))
            st.text(PROFILES[profile]['fields'][field]+' : '+(' / '.join(values) if values else 'À compléter'))
    if actual['removed']:
        st.caption(f"PDF de démonstration corrigé sans nouvel appel IA : {actual['removed']} proposition(s) de date seule retirée(s) du champ Client ou repère indiqué. Le résultat et les mesures originaux de l’essai du {actual['day']} restent inchangés.")
        label = 'Télécharger le brouillon de démonstration corrigé'
        filename = 'Cenlio-essai-IA-'+profile+'-corrige.pdf'
    else:
        label = 'Télécharger le brouillon du véritable essai IA'
        filename = 'Cenlio-essai-IA-'+profile+'.pdf'
    st.download_button(label, actual['pdf'], filename, 'application/pdf', key='ai_real_pdf_'+profile,on_click='ignore',type='primary',width='stretch')
    st.caption(f"Essai IA d’origine le {actual['day']} (heure du Québec) : {actual['case']['seconds']:.2f} s de traitement serveur, lecture et PDF compris. Aucun nouvel appel IA pour cette consultation; ce délai n’est pas garanti.")
    metrics = st.container() if nested else st.expander('Mesures originales de cet essai fictif')
    with metrics:
        usage = actual['case']['result'].get('usage',{})
        if usage.get('total_tokens'):
            st.write(f"Consommation historique : {usage['total_tokens']} unités de texte, entrée et sortie comprises.")
        st.download_button('Télécharger les mesures originales des essais fictifs',json.dumps(actual['original'],ensure_ascii=False,indent=2),'Cenlio-mesures-IA-fictives.json','application/json',key='ai_real_measurements',on_click='ignore')


def _show_examples():
    from services.dossier_ai_examples import packs, archive
    expanded = st.session_state.pop('dossier_examples_open', False)
    # Guests discover real examples before the account form; logged-in users
    # can leave the examples collapsed while working on their own documents.
    signed_in = is_authenticated()
    panel = st.expander('Voir un dossier exemple, sans envoyer de documents', expanded=expanded, key='document_examples_expander') if signed_in else st.container(border=True)
    with panel:
        st.subheader('Découvrez trois dossiers exemples')
        st.caption('Sans compte, sans carte et sans envoyer vos fichiers. Les documents et transactions sont entièrement fictifs.')
        examples = packs()
        example_profile = st.selectbox('Ensemble à examiner', list(examples), format_func=lambda p: examples[p]['title'], key='document_examples_profile', filter_mode=None)
        pack = examples[example_profile]
        actual = _benchmark_result(example_profile)
        if actual:
            st.markdown('**Résultat de l’essai réel sur ces documents fictifs**')
            _render_actual_example(example_profile, actual, nested=signed_in)
        else:
            st.markdown('**Ce que ces documents permettent de tester**')
            st.caption('Référence rédigée par Cenlio, pas un résultat IA. Le PDF de l’essai réel est indisponible pour cet ensemble.')
            for line in pack['checks']:
                st.text('• '+line)
        st.download_button('Télécharger les trois documents et le guide', archive(example_profile), f'Cenlio-exemples-{example_profile}.zip', 'application/zip', key='document_examples_zip_'+example_profile,on_click='ignore',width='stretch')
        files_panel = st.container() if signed_in else st.expander('Ouvrir les pièces fictives une par une et les points à vérifier')
        with files_panel:
            st.caption('Les entrées et points de contrôle sont préparés par Cenlio, et non par l’IA.')
            for index, (name, data) in enumerate(pack['documents']):
                st.download_button('Ouvrir / télécharger : '+name, data, name, 'image/jpeg' if name.endswith('.jpg') else 'application/pdf', key=f'document_examples_{example_profile}_{index}',on_click='ignore',width='stretch')
            if actual:
                for line in pack['checks']:
                    st.text('• '+line)


def show_dossier_ai():
    from components.dossier_workflow import show_workspace
    user=current_user() if is_authenticated() else None
    show_workspace(DATABASE_PATH,user,configured(),pilot_allowed(user['id'],DATABASE_PATH) if user else False,_show_examples)
