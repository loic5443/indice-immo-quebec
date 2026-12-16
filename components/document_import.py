"""Upload → cited suggestions → explicit review → editable dossier."""
from datetime import date,timedelta
from copy import deepcopy
import streamlit as st
import hashlib
import uuid
from calculations.transition import FIELDS
from services.document_import import KINDS,LABELS,extract_documents,apply_suggestions


def initial_inputs(row):
    if row:return deepcopy(row['inputs'])
    raw={key:{'value':None,'status':'missing','source':''} for key in FIELDS}
    for key,offset in [('start_date',0),('deposit_date',15),('purchase_date',30),('sale_date',60)]:
        raw[key]={'value':(date.today()+timedelta(days=offset)).isoformat(),'status':'estimated','source':'Date proposée par défaut : à vérifier'}
    return raw


def document_importer(user,path,base_editor,base):
    draft_key='document_draft_'+base_editor
    result_key='document_result_'+base_editor
    nonce_key='document_nonce_'+base_editor
    nonce=st.session_state.get(nonce_key,0)
    st.subheader('1. Déposez les documents du projet')
    st.write('Cenlio repère les chiffres lisibles et leur source pour éviter de les retaper. Vous vérifiez les propositions avant de remplir le dossier.')
    st.caption('PDF avec texte, PDF numérisés, PNG/JPG, DOCX et TXT UTF-8. Six documents maximum, 8 Mo chacun, 20 Mo au total. La lecture des images peut prendre plus de temps; les écritures manuscrites et toutes les mises en page ne sont pas reconnues.')
    uploads=st.file_uploader('Relevé hypothécaire, renseignements des propriétés et budget du ménage',type=['pdf','png','jpg','jpeg','docx','txt'],accept_multiple_files=True,max_upload_size=8,key='document_upload_'+base_editor+'_'+str(nonce))
    kinds=[]
    for index,uploaded in enumerate(uploads[:6]):
        kinds.append(st.selectbox('Ce document concerne — '+uploaded.name,list(KINDS),format_func=KINDS.get,key=f'document_kind_{base_editor}_{nonce}_{index}',help='Pour une fiche de propriété, précisez à vendre ou à acheter : un prix demandé ne dit pas à lui seul de quelle propriété il s’agit.', filter_mode=None))
    consent=st.checkbox('Je suis autorisé à traiter ces documents dans Cenlio. Ils seront lus sur son hébergement; aucun document n’est envoyé à un fournisseur d’IA.',key='document_consent_'+base_editor+'_'+str(nonce))
    signature=hashlib.sha256(''.join(hashlib.sha256(u.getvalue()).hexdigest()+kind for u,kind in zip(uploads,kinds)).encode()).hexdigest()
    if st.button('Lire les documents et repérer les chiffres',disabled=not uploads or not consent,key='document_extract_'+base_editor+'_'+str(nonce),type='primary'):
        try:
            if len(uploads)>6:raise ValueError('Maximum six documents par lecture.')
            documents=[{'name':u.name,'content':u.getvalue(),'kind':kind} for u,kind in zip(uploads,kinds)]
            with st.spinner('Lecture des documents et recherche des chiffres…'):
                result=extract_documents(user['id'],path,documents)
            result['upload_signature']=signature
            result['review_id']=uuid.uuid4().hex[:12]
            st.session_state[result_key]=result
        except (ValueError,PermissionError) as error:st.error(str(error))
    result=st.session_state.get(result_key)
    if result is not None and result.get('upload_signature',signature)!=signature:
        st.info('Les documents ou leur rôle ont changé. Relancez la lecture avant de reprendre les nouvelles valeurs.')
        result=None
    if result is not None:
        review_key=base_editor+'_'+str(nonce)+'_'+result.get('review_id','fixture')
        st.subheader('2. Vérifiez ce qui a été repéré')
        found={}
        for candidate in result['candidates']:found.setdefault(candidate['field'],[]).append(candidate)
        st.caption(f"{len(found)} renseignement(s) repéré(s) · {result['documents']} document(s) déposé(s) · lecture : {result['seconds']:.2f} s, hors dépôt et vérification. Ce temps ne constitue pas une promesse de dossier complet en 30 secondes.")
        for warning in result['warnings']:st.warning(warning)
        if not found:
            st.info('Aucun chiffre n’a été repris. Pour une fiche de propriété, choisissez son rôle ci-dessus et relancez la lecture. Vous pouvez toujours compléter le dossier manuellement.')
        else:
            choices={}
            conflicts={}
            summary=[]
            for field,candidates in found.items():
                values={str(c['value']) for c in candidates}
                if len(values)>1:
                    conflicts[field]=candidates
                    summary.append({'Renseignement':LABELS[field],'Valeur proposée':'Plusieurs valeurs : à choisir','Source':f'{len(candidates)} propositions','Lecture':'À vérifier'})
                else:
                    c=candidates[0]
                    choices[field]=c['id']
                    summary.append({'Renseignement':LABELS[field],'Valeur proposée':str(c['value']),'Source':c['document']+', '+c['location'],'Lecture':'Image : à vérifier' if c['ocr'] else 'Texte'})
            st.dataframe(summary,hide_index=True,width='stretch')
            with st.expander('Voir les extraits exacts des documents'):
                for field,candidates in found.items():
                    st.write(LABELS[field])
                    for c in candidates:st.text(c['source'])
            with st.form('document_review_'+review_key):
                for field,candidates in conflicts.items():
                    by_id={c['id']:c for c in candidates}
                    def label(identifier,items=by_id):
                        if not identifier:return 'Ne pas reprendre ce chiffre'
                        c=items[identifier]
                        return f"{c['value']} — {c['document']}, {c['location']}"+(' · lecture d’image à vérifier' if c['ocr'] else '')
                    chosen=st.selectbox(LABELS[field]+' — plusieurs valeurs : choisissez',['']+list(by_id),index=0,format_func=label,key='document_choice_'+review_key+'_'+field, filter_mode=None)
                    choices[field]=chosen
                    if chosen:st.text('Source : '+by_id[chosen]['source'])
                skipped=st.multiselect('Ne pas reprendre certains renseignements (facultatif)',list(choices),format_func=LABELS.get,key='document_skipped_'+review_key, filter_mode=None)
                for field in skipped:choices[field]=''
                checked=st.checkbox('J’ai comparé les valeurs choisies à mes documents. Les champs non repérés resteront à compléter; les dates de fonds disponibles doivent être vérifiées avec le notaire.')
                apply=st.form_submit_button('Remplir le dossier avec les valeurs choisies',type='primary')
            if apply:
                if not checked:st.error('Vérifiez les valeurs et confirmez cette vérification avant de les reprendre.')
                elif not any(choices.values()):st.error('Choisissez au moins un renseignement à reprendre.')
                else:
                    st.session_state[draft_key]=apply_suggestions(st.session_state.get(draft_key,base),result,choices)
                    st.session_state['document_generation_'+base_editor]=st.session_state.get('document_generation_'+base_editor,0)+1
                    st.rerun()
        if st.button('Retirer les documents de cette session',key='document_clear_'+base_editor):
            st.session_state.pop(result_key,None)
            st.session_state[nonce_key]=nonce+1
            st.rerun()
    raw=st.session_state.get(draft_key,base)
    if '_document_import' in raw:
        st.success('Les valeurs choisies sont reprises ci-dessous. Elles restent des hypothèses tant que vous ne les marquez pas confirmées. Complétez les champs manquants, puis préparez le rapport.')
        missing=[label for key,label in FIELDS.items() if raw[key]['status']=='missing']
        if missing:st.info('Encore à compléter : '+', '.join(missing))
        st.caption('Les dates sans référence de document sont proposées par défaut : vérifiez-les.')
    st.caption('Les documents ne sont pas enregistrés dans la base de données. Le dossier sauvegarde seulement vos chiffres, les références et les courts extraits choisis. Les fichiers déposés restent en mémoire de session; les copies temporaires de lecture sont supprimées après traitement.')
    return raw,str(st.session_state.get('document_generation_'+base_editor,0))
