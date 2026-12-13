"""Private document AI pilot; never silently treats suggestions as verified facts."""
import hashlib
import streamlit as st
from components.account import current_user, is_authenticated
from components.sidebar import go_to
from data.database import DATABASE_PATH
from services.dossier_ai import PROFILES, DossierAIError, configured, review, report_pdf
from services.dossier_ai_service import pilot_allowed, prepare


def _show_examples():
    from services.dossier_ai_examples import packs, archive
    with st.expander('Voir de vrais formats de documents — exemples entièrement fictifs', expanded=True):
        st.write('Ces exemples reproduisent la forme de documents clients : soumission de plusieurs pages, tableaux, avenant, factures, présentation fournisseur et photo de reçu. Les noms, coordonnées et transactions sont inventés.')
        examples = packs()
        example_profile = st.selectbox('Ensemble à examiner', list(examples), format_func=lambda p: examples[p]['title'], key='document_examples_profile')
        pack = examples[example_profile]
        st.download_button('Télécharger les trois documents et le guide', archive(example_profile), f'Cenlio-exemples-{example_profile}.zip', 'application/zip', key='document_examples_zip_'+example_profile)
        for index, (name, data) in enumerate(pack['documents']):
            st.download_button('Ouvrir / télécharger : '+name, data, name, 'image/jpeg' if name.endswith('.jpg') else 'application/pdf', key=f'document_examples_{example_profile}_{index}')
        st.caption('Ces documents sont des entrées de test. Les points ci-dessous sont une référence préparée par Cenlio, pas des résultats produits par une IA.')
        for line in pack['checks']:
            st.write('• '+line)
        from pathlib import Path
        import json
        proof_path = Path(__file__).resolve().parents[1]/'deployment'/'document_examples_readiness.json'
        if proof_path.exists():
            try:
                proof = json.loads(proof_path.read_text(encoding='utf-8'))
                reading = proof['packs'][example_profile]
                if reading['status'] == 'read' and not reading.get('missing_source_anchors'):
                    st.caption(f"Test de lecture à la construction du serveur : {reading['blocks']} pages/passages lus, dont {reading['ocr_blocks']} par reconnaissance d’image. Ce test n’évalue ni la qualité de l’IA ni sa vitesse en utilisation réelle.")
            except (ValueError, KeyError, OSError):
                pass


def show_dossier_ai():
    st.title('Vos documents → un dossier à vérifier')
    st.write('Déposez vos documents. Cenlio repère les renseignements, montre leurs sources et prépare un PDF de travail.')
    st.info('Pilote : rénovation, justificatifs de dépenses et fiche fournisseur. Le traitement vise moins de 30 secondes pour de petits documents lisibles. Le transfert des fichiers et votre vérification ne sont pas compris. Ce délai n’est pas encore validé avec le service IA réel.')
    st.caption('Ce parcours prépare des renseignements; il ne remplit pas un formulaire officiel et ne confirme ni permis, ni admissibilité, ni conformité. Aucun abonnement supplémentaire n’est facturé par cet écran.')
    if not configured():
        st.warning('IA non activée : aucun document n’est envoyé à une IA et aucun appel payant n’est effectué. Les exemples ci-dessous sont consultables sans compte. L’extraction IA réelle reste à évaluer.')
    _show_examples()
    user = current_user() if is_authenticated() else None
    owner = user['id'] if user else None
    if st.session_state.get('dossier_ai_owner') != owner:
        for key in list(st.session_state):
            if key.startswith('dossier_ai_'):
                del st.session_state[key]
        st.session_state['dossier_ai_owner'] = owner
    if not user:
        st.write('Connectez-vous pour accéder au pilote privé.')
        if st.button('Se connecter', key='dossier_ai_login'):
            st.session_state['return_to_tool_after_auth'] = 'Dossiers IA'
            go_to('Mon compte')
            st.rerun()
        return
    if not pilot_allowed(user['id'], DATABASE_PATH):
        st.info('Le pilote est réservé aux comptes autorisés. Contactez contactcenlio@gmail.com pour demander un essai.')
        return
    if not configured():
        st.warning('Le branchement IA est développé, mais son accès API n’est pas encore activé. Aucun document ne peut être envoyé pour le moment.')
        return
    generation = st.session_state.get('dossier_ai_generation', 0)
    profile = st.selectbox('Quel dossier préparez-vous?', list(PROFILES), format_func=lambda p: PROFILES[p]['title'], key='dossier_ai_profile')
    st.write('Un à trois fichiers : PDF, DOCX, texte, PNG ou JPG. Maximum 4 Mo par fichier, 8 Mo au total. Les documents longs ou difficiles à lire seront refusés dans ce parcours rapide.')
    files = st.file_uploader('Vos documents', type=['pdf', 'docx', 'txt', 'png', 'jpg', 'jpeg'], accept_multiple_files=True, key=f'dossier_ai_files_{generation}')
    digest = hashlib.sha256(profile.encode())
    for file in files:
        digest.update(file.name.encode())
        digest.update(file.getvalue())
    batch = digest.hexdigest()
    if st.session_state.get('dossier_ai_batch') != batch:
        st.session_state.pop('dossier_ai_output', None)
        st.session_state.pop('dossier_ai_review_pdf', None)
        st.session_state['dossier_ai_batch'] = batch
    with st.expander('Où vont mes renseignements?', expanded=True):
        st.write('Les fichiers sont lus sur le serveur Cenlio. Leur texte et leurs noms sont ensuite transmis à OpenAI pour proposer les champs du dossier. Ne joignez pas de NAS, données bancaires, pièces d’identité ni documents médicaux. Utilisez des documents fictifs pour un premier essai.')
        st.write('Les fichiers temporaires sont supprimés après le traitement. Le résultat reste dans cette session et dans les PDF que vous téléchargez; il n’est pas sauvegardé dans votre espace. Cenlio conserve seulement la date, le type de dossier, la durée, le statut et la version du consentement pour limiter les essais.')
        st.write('Le stockage de la réponse chez OpenAI est désactivé. Cela ne supprime pas ses éventuels journaux de sécurité, conservés jusqu’à 30 jours par défaut. Le traitement peut avoir lieu hors Québec. Les données API ne servent pas à entraîner les modèles par défaut.')
        st.link_button('Règles de traitement des données OpenAI', 'https://developers.openai.com/api/docs/guides/your-data')
    consent = st.checkbox('Je suis autorisé à utiliser ces documents et j’accepte que leur texte soit transmis à OpenAI pour préparer ce dossier.', key=f'dossier_ai_consent_{batch}')
    if st.button('Préparer mon brouillon', type='primary', disabled=not files or not consent):
        st.session_state.pop('dossier_ai_output', None)
        st.session_state.pop('dossier_ai_review_pdf', None)
        try:
            with st.spinner('Lecture, extraction IA et création du PDF…'):
                output = prepare(user['id'], DATABASE_PATH, profile, [{'name': f.name, 'content': f.getvalue()} for f in files], consent=consent)
            st.session_state['dossier_ai_output'] = output
        except (DossierAIError, PermissionError) as error:
            st.error(str(error))
    output = st.session_state.get('dossier_ai_output')
    if output:
        result = output['result']
        fields = PROFILES[profile]['fields']
        st.success(f"Brouillon préparé en {result['seconds']:.2f} secondes de traitement serveur. Votre vérification reste nécessaire.")
        st.download_button('Télécharger le brouillon non vérifié', output['pdf'], 'Cenlio-brouillon-IA.pdf', 'application/pdf')
        if result['missing']:
            st.warning('Renseignements absents : ' + ', '.join(fields[k] for k in result['missing']))
        if result['conflicts']:
            st.warning('Plusieurs valeurs repérées : ' + ', '.join(fields[k] for k in result['conflicts']))
        if result['rejected']:
            st.caption(f"{result['rejected']} proposition(s) sans source vérifiable ont été écartées.")
        with st.form('dossier_ai_review_'+batch):
            choices, corrections = {}, {}
            for field, label in fields.items():
                st.subheader(label)
                indices = [i for i, c in enumerate(result['candidates']) if c['field'] == field]
                for i in indices:
                    candidate = result['candidates'][i]
                    st.text(f"{candidate['value']} — {candidate['document']}, {candidate['location']}")
                    st.text('Extrait : ' + candidate['quote'])
                choices[field] = st.selectbox('Valeur à retenir', [None] + indices, format_func=lambda i: 'À compléter / non confirmé' if i is None else result['candidates'][i]['value'], key=f'dossier_ai_choice_{batch}_{field}')
                corrections[field] = st.text_input('Ou saisir une correction', max_chars=300, key=f'dossier_ai_correction_{batch}_{field}')
            confirmed = st.checkbox('J’ai vérifié les valeurs retenues et les éléments qui restent à compléter.')
            if st.form_submit_button('Créer le PDF avec ma sélection'):
                if not confirmed:
                    st.warning('Vérifiez votre sélection avant de créer ce PDF.')
                else:
                    st.session_state['dossier_ai_review_pdf'] = report_pdf(review(result, choices, corrections))
        if st.session_state.get('dossier_ai_review_pdf'):
            st.download_button('Télécharger le PDF de ma dernière sélection validée', st.session_state['dossier_ai_review_pdf'], 'Cenlio-dossier-a-completer.pdf', 'application/pdf')
            st.caption('Si vous modifiez vos choix, cliquez de nouveau sur « Créer le PDF avec ma sélection ». Les champs absents restent à compléter.')
    if st.button('Effacer les fichiers et résultats de cette session', key='dossier_ai_clear'):
        for key in list(st.session_state):
            if key.startswith('dossier_ai_'):
                del st.session_state[key]
        st.session_state['dossier_ai_generation'] = generation + 1
        st.rerun()
