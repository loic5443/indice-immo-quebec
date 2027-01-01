"""A short document-to-report workflow with explicit review and opt-in storage."""
from dataclasses import dataclass
import hashlib
import json
import os
import streamlit as st
from components.sidebar import go_to
from services.dossier_ai import PROFILES,DossierAIError,provider_details,review,report_pdf,CONTEXT_FIELDS,working_context,working_label
from services.dossier_ai_service import (
    MAX_DOCUMENT_MIB, MAX_DOCUMENT_BYTES, MAX_TOTAL_BYTES, MAX_PASSAGES,
    validate_documents, prepare,
)
from services.dossier_presentation import groups,suggested_choice,review_documents,csv_export,review_checklist
from services import dossier_workspace as workspace

LABELS={'renovation':'Travaux et rénovation','expenses':'Factures et reçus','supplier':'Fiche fournisseur'}


def _account(signup=False):
    st.session_state['return_to_tool_after_auth']='Dossiers IA'
    if signup:
        from components.usage_measurement import measure
        measure("ai_trial_intent")
        st.session_state['account_entry_tab']='Créer un compte'
    go_to('Mon compte')


def _batch(profile,provider,files):
    digest=hashlib.sha256((profile+'|'+provider['id']+'|'+os.environ.get('CENLIO_DOCUMENT_AI_MODEL','')).encode())
    for file in files:
        name=file.name.encode()
        digest.update(len(name).to_bytes(8,'big'));digest.update(name)
        content=file.getvalue();digest.update(len(content).to_bytes(8,'big'));digest.update(content)
    return digest.hexdigest()


def _field(result,field,indices,key,previous=None):
    matching=[i for i in indices if result['candidates'][i]['field']==field]
    default=suggested_choice(result,field,indices)
    if not result.get('reviewed') and default is not None and result['candidates'][default].get('found_by')=='original_offer':
        st.info('Soumission initiale proposée. L’acceptation de l’avenant n’est pas établie. Vérifiez les deux versions avant de confirmer.')
        for i in matching:
            c=result['candidates'][i]
            st.text(c['document']+' · '+c['value'])
    if result.get('reviewed') and previous is None:default=None
    if previous:
        default=next((i for i in matching if result['candidates'][i]['value']==previous.get('value')),default)
    label=PROFILES[result['profile']]['fields'][field]
    if matching:
        options=[None]+matching
        chosen=st.selectbox(label,options,index=options.index(default) if default in options else 0,
                            format_func=lambda i:'À compléter / non confirmé' if i is None else result['candidates'][i]['value'],key=key+'_choice', filter_mode=None)
        with st.expander('Source et correction — '+label):
            for i in matching:
                c=result['candidates'][i]
                st.text(c['document']+' · '+c['location']+' : '+c['quote'])
                if c.get('found_by')=='text_check':st.caption('Courriel repéré dans le texte : vérifiez à qui il appartient.')
                if c.get('found_by')=='amount_text_check':st.caption('Total révisé repéré dans le texte : vérifiez les conditions de l’avenant avant de le retenir.')
            correction=st.text_input('Remplacer cette valeur',value=previous.get('value','') if previous and previous.get('origin')=='manual' else '',max_chars=300,key=key+'_manual')
        return chosen,correction
    if field=='contractor_license':
        st.caption('Licence non repérée. Demandez le numéro RBQ à l’entreprise si nécessaire. Vous pouvez continuer sans ce numéro.')
    correction=st.text_input(label+' — à compléter',value=previous.get('value','') if previous else '',max_chars=300,key=key+'_manual')
    return None,correction


@dataclass(frozen=True)
class _SessionUpload:
    name: str
    data: bytes

    @property
    def size(self):
        return len(self.data)

    def getvalue(self):
        return self.data


def _append_upload(entries, upload):
    """Keep a single explicit addition; reject without mutating the batch."""
    if upload is None:
        raise DossierAIError('Choisissez un fichier à ajouter.')
    remaining = MAX_TOTAL_BYTES - sum(f.size for f in entries)
    if not 1 <= upload.size <= min(MAX_DOCUMENT_BYTES, remaining):
        raise DossierAIError('Ce fichier est vide ou dépasse le budget restant ou 4 Mo par fichier.')
    data = upload.getvalue()
    if not isinstance(data, bytes) or len(data) != upload.size:
        raise DossierAIError('Taille du fichier incohérente; choisissez-le de nouveau.')
    updated = [*entries, _SessionUpload(upload.name, data)]
    validate_documents([{'name':f.name,'content':f.data} for f in updated])
    return updated


def _remove_upload(index):
    entries = list(st.session_state.get('dossier_ai_uploads', []))
    if 0 <= index < len(entries):
        entries.pop(index)
        st.session_state['dossier_ai_uploads'] = entries


def _file_collection(generation):
    store = 'dossier_ai_uploads'
    entries = list(st.session_state.get(store, []))
    total = sum(f.size for f in entries)
    remaining = max(0, MAX_TOTAL_BYTES-total)
    st.caption(f'{len(entries)} fichier(s) ajouté(s) · {total:,} octets utilisés · {remaining:,} octets restants (sur 8 Mo).'.replace(',', ' '))
    for index, file in enumerate(entries):
        st.text(f'{index+1}. {file.name} — '+f'{file.size:,}'.replace(',', ' ')+' octets')
        st.button(f'Retirer le fichier {index+1}', key=f'{store}_remove_{index}', on_click=_remove_upload, args=(index,))
    pending = False
    if remaining and len(entries)<MAX_PASSAGES:
        sequence = st.session_state.get('dossier_ai_upload_sequence',0)
        upload = st.file_uploader('Glissez vos documents ici',type=['pdf','docx','txt','png','jpg','jpeg'],
                                  accept_multiple_files=False,
                                  max_upload_size=min(MAX_DOCUMENT_MIB,max(1,(remaining+1048575)//1048576)),
                                  key=f'dossier_ai_files_{generation}_{sequence}')
        pending = upload is not None
        if st.button('Ajouter ce fichier au dossier',disabled=not pending,key='dossier_ai_add_file'):
            try:
                st.session_state[store]=_append_upload(entries,upload)
            except DossierAIError as error:
                st.error(str(error))
            else:
                st.session_state['dossier_ai_upload_sequence']=sequence+1
                st.rerun()
        if pending:
            st.info('Ajoutez ce fichier au dossier (ou retirez-le de la zone de dépôt) avant de lancer la préparation.')
    else:
        st.info('Budget de taille ou de lecture atteint. Retirez un fichier avant d’en ajouter un autre.')
    return entries,pending


def _show_selected_filenames(files):
    """Display unambiguous original names; the native mobile chips abbreviate them."""
    if files:
        st.caption("Fichiers sélectionnés — noms complets :")
        # Literal text, never interpret a filename as a Markdown link or HTML.
        names = ["".join(ch if ch.isprintable() else "�" for ch in f.name) for f in files]
        st.text("\n".join(f"{index}. {name}" for index, name in enumerate(names, 1)))


def _metadata(profile):
    label=working_label(st.session_state.get('dossier_ai_label',''), LABELS[profile])
    context=working_context({field:st.session_state.get('dossier_ai_context_'+field,'') for field in CONTEXT_FIELDS})
    return label,context


def _show_checklist(result):
    rows=review_checklist(result)
    for row in rows:
        if row['document']:
            st.text(row['document'])
        if row['missing']:
            st.caption('À compléter ou confirmer : '+', '.join(row['missing'])+'.')
        if row['conflicts']:
            st.warning('Valeurs à départager : '+', '.join(row['conflicts'])+'.')
        if not row['missing'] and not row['conflicts']:
            st.caption('Aucun champ non renseigné ni choix concurrent détecté. Vérifiez toujours les pièces.')


def _matches_metadata(result,label,context):
    return result.get('label')==label and working_context(result.get('context'))==context


def _results(user,path):
    output=st.session_state.get('dossier_ai_output')
    if not output:return
    result=output['result']
    profile=result['profile']
    try:
        label,context=_metadata(profile)
    except DossierAIError as error:
        st.error(str(error))
        return
    metadata_key=hashlib.sha256(json.dumps([label,context],ensure_ascii=False,sort_keys=True).encode()).hexdigest()[:12]
    run=st.session_state.get('dossier_ai_run',0)
    key=f'dossier_ai_review_{user["id"]}_{run}'
    st.markdown('### 2. Vérifiez ce que Cenlio a trouvé')
    a,b,c=st.columns(3)
    a.metric('Documents',len(groups(result)))
    b.metric('Champs proposés',len({v['field'] for v in result['candidates']}))
    c.metric('Traitement',f"{result.get('seconds',0):.1f} s")
    with st.expander('Documents lus pour cette préparation'):
        for name in groups(result):
            st.text(name)
    st.caption('Les valeurs uniques sont préremplies. Vérifiez les propositions et les autres valeurs disponibles. Vérifiez les sources avant de confirmer.')
    if result.get('rejected'):st.caption(f"{result['rejected']} proposition(s) sans preuve suffisante ont été écartées.")
    with st.expander('Repères pour la vérification',expanded=True):
        _show_checklist(result)
        st.caption('Certaines informations peuvent être non applicables à votre cas. Cette liste ne constitue pas une exigence officielle.')
    if not result.get('reviewed'):
        st.download_button('Voir le brouillon PDF',output['pdf'],'Cenlio-brouillon.pdf','application/pdf',key=key+'_draft')
        st.caption('Le brouillon présente les résultats de lecture. Le nom et le contexte déclarés sont ajoutés au PDF après votre confirmation.')
    elif _matches_metadata(result,label,context):
        st.download_button('Voir le dernier PDF confirmé',output['pdf'],'Cenlio-dossier.pdf','application/pdf',key=key+'_draft')
        st.caption('Dernière version enregistrée, avant toute nouvelle confirmation.')
    selections,corrections={},{}
    with st.form(key):
        if profile=='expenses':
            for n,(document,indices) in enumerate(groups(result).items()):
                st.subheader(document)
                st.caption('Les chiffres de cette pièce restent séparés des autres factures.')
                choices,edits={},{}
                for field in PROFILES[profile]['fields']:
                    previous=next((v for v in result.get('selected',[]) if v['field']==field and v['document']==document),None)
                    if field=='taxes':
                        tax_indices=[i for i in indices if result['candidates'][i]['field']==field]
                        previous_taxes=[v for v in result.get('selected',[]) if v['field']=='taxes' and v['document']==document]
                        defaults=[i for i in tax_indices if any(v['value']==result['candidates'][i]['value'] for v in previous_taxes)] if result.get('reviewed') else tax_indices
                        chosen=st.multiselect('Lignes de taxes à retenir',tax_indices,default=defaults,
                                              format_func=lambda i:result['candidates'][i]['value'],key=key+f'_{n}_taxes', filter_mode=None)
                        choices[field]=chosen
                        with st.expander('Sources des taxes'):
                            for i in tax_indices:st.text(result['candidates'][i]['quote'])
                            edits[field]=st.text_input('Ou corriger les taxes',value=next((v['value'] for v in previous_taxes if v.get('origin')=='manual'),''),max_chars=300,key=key+f'_{n}_taxmanual')
                    else:
                        choices[field],edits[field]=_field(result,field,indices,key+f'_{n}_{field}',previous)
                selections[document]=choices;corrections[document]=edits
        else:
            for n,field in enumerate(PROFILES[profile]['fields']):
                previous=next((v for v in result.get('selected',[]) if v['field']==field),None)
                if profile=='renovation' and field in {'materials','exclusions','work_description'}:
                    matching=[i for i,c in enumerate(result['candidates']) if c['field']==field]
                    retained=[v['value'] for v in result.get('selected',[]) if v['field']==field and v.get('origin')!='manual']
                    defaults=[i for i in matching if result['candidates'][i]['value'] in retained] if result.get('reviewed') else matching
                    selections[field]=st.multiselect(PROFILES[profile]['fields'][field],matching,default=defaults,format_func=lambda i:result['candidates'][i]['value'],key=key+'_'+field+'_multi', filter_mode=None)
                    with st.expander('Sources et correction — '+PROFILES[profile]['fields'][field]):
                        for i in matching:
                            c=result['candidates'][i];st.text(c['document']+' · '+c['location']+' : '+c['quote'])
                        corrections[field]=st.text_input('Remplacer ces lignes',value=previous.get('value','') if previous and previous.get('origin')=='manual' else '',max_chars=300,key=key+'_'+field+'_manual')
                else:
                    selections[field],corrections[field]=_field(result,field,range(len(result['candidates'])),key+'_'+field,previous)
        checked=st.checkbox('J’ai vérifié les valeurs retenues et les éléments qui restent à compléter.',key=key+'_checked_'+metadata_key)
        if st.form_submit_button('Préparer mon PDF vérifié',type='primary'):
            if not checked:
                st.warning('Vérifiez les valeurs et cochez la confirmation avant de continuer.')
            else:
                try:
                    selected=review_documents(result,selections,corrections) if profile=='expenses' else review(result,selections,corrections)
                    selected['label'],selected['context']=label,context
                    pdf=report_pdf(selected)
                    st.session_state['dossier_ai_selected']=selected
                    st.session_state['dossier_ai_review_pdf']=pdf
                except DossierAIError as error:st.error(str(error))
    selected=st.session_state.get('dossier_ai_selected')
    if selected and not _matches_metadata(selected,label,context):
        st.info('Le nom ou le contexte a changé. Revérifiez puis préparez le PDF pour appliquer ces modifications avant de télécharger ou enregistrer.')
        return
    if selected:
        st.markdown('### 3. Téléchargez ou enregistrez votre dossier')
        with st.expander('Ce qui reste à vérifier dans votre PDF',expanded=True):
            _show_checklist(selected)
            st.caption('Le dossier reste un document de travail, même après votre confirmation.')
        st.download_button('Télécharger mon dossier PDF',st.session_state['dossier_ai_review_pdf'],'Cenlio-dossier.pdf','application/pdf',type='primary',key=key+'_final')
        if profile=='expenses':
            st.download_button('Exporter les factures en CSV',csv_export(selected),'Cenlio-factures.csv','text/csv',key=key+'_csv')
            st.caption('Une ligne par document. Les montants ne sont pas additionnés et aucun droit fiscal n’est déterminé.')
        st.caption('Les téléchargements reprennent votre dernière confirmation. Après une modification, cliquez de nouveau sur « Préparer mon PDF vérifié ».')
        save_consent=st.checkbox('Conserver ce dossier, son contexte et ses extraits dans mon espace privé.',key=key+'_saveconsent')
        if st.button('Enregistrer dans mes dossiers',disabled=not save_consent,key=key+'_save'):
            try:
                meta=st.session_state.get('dossier_ai_saved',{})
                identifier=workspace.save(user['id'],path,selected['label'],selected,consent=save_consent,
                                          dossier_id=meta.get('id'),expected_version=meta.get('version'))
                row=workspace.load(user['id'],path,identifier)
                st.session_state['dossier_ai_saved']={'id':identifier,'version':row['version']}
                from components.usage_measurement import measure
                measure("ai_dossier_saved")
                st.success('Dossier enregistré. Retrouvez-le dans l’onglet « Mes dossiers ».')
            except (DossierAIError,PermissionError) as error:st.error(str(error))


def _library(user,path):
    rows=workspace.list_dossiers(user['id'],path)
    st.subheader('Vos dossiers, au même endroit')
    if not rows:
        st.write('Vos dossiers enregistrés apparaîtront ici. Les fichiers d’origine ne sont pas conservés.')
        return
    import unicodedata
    def fold(value):
        return ''.join(c for c in unicodedata.normalize('NFD',value.casefold()) if not unicodedata.combining(c))
    query=fold(st.text_input('Rechercher par nom ou type de dossier',placeholder='Ex. cuisine, factures, fournisseur',key='dossier_ai_search').strip())
    rows=[r for r in rows if all(word in fold(r['label']+' '+LABELS.get(r['profile'],r['profile'])) for word in query.split())]
    if not rows:
        st.info('Aucun résultat. Essayez un autre nom ou effacez la recherche.')
        return
    st.caption(f'{len(rows)} résultat(s) parmi les 50 derniers dossiers.')
    chosen=st.selectbox('Ouvrir un dossier',rows,format_func=lambda r:r['label']+' · '+LABELS.get(r['profile'],r['profile']),key='dossier_library_choice_'+str(user['id'])+'_'+str(rows[0]['id']), filter_mode=None)
    row=workspace.load(user['id'],path,chosen['id'])
    st.caption(f"Version {row['version']} · {LABELS[row['profile']]}")
    st.download_button('Télécharger ce dossier',report_pdf(row['result']),'Cenlio-dossier.pdf','application/pdf',key='dossier_library_pdf')
    if row['profile']=='expenses':st.download_button('Exporter ces factures',csv_export(row['result']),'Cenlio-factures.csv','text/csv',key='dossier_library_csv')
    if st.button('Reprendre ce dossier',key='dossier_library_resume'):
        st.session_state['dossier_ai_restore']=row['id'];st.rerun()
    with st.expander('Supprimer ce dossier'):
        st.caption('La suppression retire le dossier et ses extraits de cet espace. Elle ne supprime pas les PDF déjà téléchargés.')
        sure=st.checkbox('Je confirme la suppression de ce dossier.',key='dossier_library_confirm_'+str(row['id']))
        if st.button('Supprimer définitivement',disabled=not sure,key='dossier_library_delete'):
            workspace.delete(user['id'],path,row['id']);st.rerun()


def show_workspace(path,user,enabled,allowed,examples):
    st.markdown('<p class="cenlio-kicker">CENLIO · VOTRE ESPACE DE TRAVAIL</p>',unsafe_allow_html=True)
    st.title('Dossiers IA — préparez vos documents de travail')
    if user:
        st.write('Trois types de dossiers IA sont disponibles actuellement :')
        st.markdown('**Travaux et rénovation** — soumission ou avenant : travaux, montants, dates, matériaux et conditions.\n\n'
                    '**Factures et reçus** — fournisseur, numéro, date, sous-total, taxes et total; export CSV après vérification.\n\n'
                    '**Fiche fournisseur** — coordonnées commerciales, numéro d’entreprise et service proposé, si indiqués.')
    else:
        st.write('Trois types de dossiers : Travaux et rénovation, Factures et reçus, Fiche fournisseur. Déposez vos documents; l’IA propose les renseignements lisibles et leurs sources, que vous vérifiez avant de télécharger votre dossier.')
    st.caption('Ces parcours préparent des dossiers de travail à vérifier, pas des démarches officielles complètes. Un document mal adapté peut donner un résultat incomplet; sans renseignement vérifiable, aucun dossier n’est produit. Le Dossier immobilier « vendre pour acheter » est un outil distinct.')
    st.markdown('<div class="cenlio-steps"><span><b>1</b> Déposez</span><span><b>2</b> Vérifiez</span><span><b>3</b> Téléchargez</span></div>',unsafe_allow_html=True)
    owner=user['id'] if user else None
    if st.session_state.get('dossier_ai_owner')!=owner:
        for key in list(st.session_state):
            if key.startswith('dossier_ai_'):del st.session_state[key]
        st.session_state['dossier_ai_owner']=owner
    if not enabled:st.warning('IA non activée : les exemples restent consultables. Aucun document ne sera envoyé à un fournisseur IA.')
    if not user:
        examples()
        st.subheader('Commencez dans votre espace privé')
        left,right=st.columns(2)
        left.button('Créer mon compte gratuit',type='primary',on_click=_account,args=(True,),key='dossier_ai_signup',width='stretch')
        right.button('J’ai déjà un compte',on_click=_account,key='dossier_ai_login',width='stretch')
        st.caption('Un premier brouillon IA réussi gratuit par compte, sans carte. Ensuite, 199 CAD/mois ou 1 999 CAD/an, plus taxes applicables, s’il y a lieu.')
        return
    from services.dossier_ai_service import access_state
    from components.transition import _billing
    from components.billing import handle_billing_return
    handle_billing_return(user,path)
    state=access_state(owner,path)
    provider=provider_details()
    if st.session_state.get('dossier_ai_restore'):
        restored=workspace.load(user['id'],path,st.session_state.pop('dossier_ai_restore'))
        for key in list(st.session_state):
            if key.startswith('dossier_ai_') and key!='dossier_ai_owner':del st.session_state[key]
        result=restored['result'];profile=result['profile']
        st.session_state.update(dossier_ai_profile=profile,dossier_ai_label=restored['label'],dossier_ai_run=int(restored['updated_at']),
                                dossier_ai_batch=_batch(profile,provider,[]),dossier_ai_output={'result':result,'pdf':report_pdf(result)},
                                dossier_ai_saved={'id':restored['id'],'version':restored['version']})
        for field,value in working_context(result.get('context')).items():
            st.session_state['dossier_ai_context_'+field]=value
        st.success('Dossier chargé. Retrouvez ses valeurs dans « Préparer un dossier ».')
    prep,library=st.tabs(['Préparer un dossier','Mes dossiers'])
    with prep:
        if not allowed:
            st.info('Reconnectez-vous pour retrouver votre espace privé.')
        elif state=='used' and not st.session_state.get('dossier_ai_output'):
            st.info('Votre essai est utilisé ou en cours. Vos dossiers enregistrés restent disponibles dans Mes dossiers.')
        elif enabled:
            st.markdown('### 1. Ajoutez vos documents')
            profile=st.selectbox('Choisissez l’un des 3 types de dossiers IA',list(PROFILES),format_func=lambda p:LABELS[p],key='dossier_ai_profile', filter_mode=None)
            generation=st.session_state.get('dossier_ai_generation',0)
            files,pending_upload=_file_collection(generation)
            st.caption(f'Un seul brouillon gratuit par compte. Ensuite, abonnement requis. Limite de 3 tentatives par compte et 30 pour tout le site par jour UTC, dont 10 réservées aux abonnés, échecs compris. Ajoutez vos fichiers un à un · PDF, Word, texte ou photo · {MAX_DOCUMENT_MIB} Mo par fichier, 8 Mo au total; maximum 24 000 caractères lisibles et 60 passages. Pour les dépenses : une facture ou un reçu par fichier.')
            batch=_batch(profile,provider,files)
            if st.session_state.get('dossier_ai_batch')!=batch:
                if st.session_state.get('dossier_ai_output'):
                    st.session_state.pop('dossier_ai_label',None)
                    for field in CONTEXT_FIELDS:st.session_state.pop('dossier_ai_context_'+field,None)
                    st.info('Les documents ou le type ont changé : le nom et le contexte du dossier précédent ont été effacés.')
                for key in ('dossier_ai_output','dossier_ai_selected','dossier_ai_review_pdf','dossier_ai_saved'):st.session_state.pop(key,None)
                st.session_state['dossier_ai_batch']=batch
            st.session_state.setdefault('dossier_ai_label','Mon dossier')
            st.text_input('Nom du dossier',max_chars=100,key='dossier_ai_label',help='Un repère interne suffit, sans nom complet de client.')
            with st.expander('Préciser l’objectif du dossier (facultatif)'):
                st.caption('Ces indications sont déclarées par vous, ne sont pas transmises à l’IA et figurent dans le PDF confirmé. Elles restent dans cette session sauf si vous choisissez d’enregistrer le dossier. N’inscrivez ni nom de client, ni adresse personnelle, NAS ou données bancaires.')
                examples_by_field={'purpose':'Ex. comparaison de soumissions, suivi des dépenses','area':'Ex. Montréal, Montérégie','domain':'Ex. rénovation, entretien, commerce'}
                for field,(field_label,limit) in CONTEXT_FIELDS.items():
                    st.text_input(field_label,max_chars=limit,placeholder=examples_by_field[field],key='dossier_ai_context_'+field)
            with st.expander('Confidentialité et limites du pilote'):
                st.write('Le texte extrait et les noms de fichiers sont envoyés à '+provider['name']+' pour préparer les champs. Le traitement peut avoir lieu hors Québec. N’ajoutez ni NAS, informations bancaires, pièces d’identité ni documents médicaux.')
                st.write(provider['privacy'])
                st.write('Les fichiers temporaires sont supprimés après lecture. Le résultat reste dans cette session; seul un enregistrement demandé par vous conserve les valeurs, le contexte déclaré et les extraits dans votre compte. Vous pouvez exporter ou supprimer vos dossiers.')
                st.write('Pilote : 3 tentatives par compte et 30 pour tout le site par jour UTC, dont 10 réservées aux abonnés, échecs compris. La préparation vise moins de 30 secondes pour des fichiers lisibles; le transfert et votre vérification sont exclus. Un dépassement arrête la demande.')
                st.link_button('Données traitées par '+provider['name'],provider['data_url'])
            consent=st.checkbox('Je suis autorisé à utiliser ces documents et j’accepte la transmission de leur texte à '+provider['name']+'.',key=f'dossier_ai_consent_{batch}')
            if st.button('Préparer mon dossier',type='primary',disabled=state=='used' or not files or not consent or pending_upload,key='dossier_ai_prepare'):
                from components.usage_measurement import measure
                measure("ai_prepare_requested")
                for key in ('dossier_ai_output','dossier_ai_selected','dossier_ai_review_pdf','dossier_ai_saved'):st.session_state.pop(key,None)
                try:
                    with st.spinner('Lecture des documents, préparation des champs et du PDF…'):
                        output=prepare(user['id'],path,profile,[{'name':f.name,'content':f.getvalue()} for f in files],consent=consent)
                    st.session_state['dossier_ai_run']=st.session_state.get('dossier_ai_run',0)+1
                    st.session_state['dossier_ai_output']=output
                    measure("ai_draft_prepared")
                except (DossierAIError,PermissionError) as error:st.error(str(error))
            _results(user,path)
            if st.button('Effacer les fichiers et le résultat de cette session',key='dossier_ai_clear'):
                for key in list(st.session_state):
                    if key.startswith('dossier_ai_') and key!='dossier_ai_owner':del st.session_state[key]
                st.session_state['dossier_ai_generation']=generation+1;st.rerun()
        if allowed and enabled:
            state=access_state(owner,path)
            title={'used':'Préparer un autre dossier','paid':'Gérer mon abonnement','trial':'Voir les abonnements'}[state]
            with st.expander(title+' · 199 CAD/mois ou 1 999 CAD/an',expanded=state=='used'):
                _billing(user,path)
        examples()
    with library:_library(user,path)
    st.caption('Cenlio prépare un dossier de travail. Vous confirmez les renseignements, puis utilisez les formulaires et validations requis dans votre métier.')
