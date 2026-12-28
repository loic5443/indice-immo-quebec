"""Professional sell-to-buy workflow, public fictional preview and private reports."""
import time
from datetime import date, timedelta
import streamlit as st
from calculations.transition import FIELDS, STATUSES, calculate, scenarios, example
from components.account import current_user, is_authenticated
from components.sidebar import go_to
from data.database import DATABASE_PATH
from services import transition_service as service
from services.billing_service import BillingError, billing_account, create_checkout, create_portal, refresh_subscription
from services.transition_report import CHECKS, METHOD, cad, report_pdf
from components.billing import handle_billing_return
from components.readable_table import readable_table
from services.pilot_offer_service import PILOT_LABEL, eligible as pilot_eligible, redeem_invitation


def _open_account(signup=False):
    st.session_state['return_to_tool_after_auth'] = 'Dossiers professionnels'
    st.session_state.pop('return_to_premium_after_auth', None)
    if signup:
        st.session_state['account_entry_tab'] = 'Créer un compte'
    go_to('Mon compte')


def _results(raw, label, version=1, demo=False):
    result = calculate(raw)
    if result['incomplete']:
        st.warning('Complétez ces chiffres avant de calculer : ' + ', '.join(FIELDS[k] for k in result['missing']))
        return
    st.subheader('Ce que votre client doit comprendre')
    # Cards use full text, never truncated metric widgets.
    for col, title, key in zip(st.columns(3), ('Produit net de vente', 'Argent supplémentaire à prévoir', 'Reste mensuel après les dépenses'), ('net_sale','gap','remaining_monthly')):
        with col:
            with st.container(border=True):
                st.write(title)
                st.subheader(cad(result[key]))
    if result['gap'] > 0:
        st.warning('Le calendrier passe sous zéro. Il faut confirmer une source d’argent supplémentaire ou revoir le projet avec le prêteur.')
    else:
        st.info('Le calendrier ne passe pas sous zéro avec ces hypothèses. Cela ne confirme pas l’admissibilité au financement.')
    if result['remaining_monthly'] < 0:
        st.warning('Après le déménagement, les dépenses saisies dépassent le revenu net du ménage. Revoyez le budget avec votre client.')
    if result['net_sale'] < 0:
        st.warning('Le prix de vente saisi ne couvre pas le remboursement et les frais de vente. Un apport d’argent est à prévoir pour fermer la vente.')
    st.caption(f"{result['overlap_days']} jours entre l’achat et la vente · intérêts du prêt-relais : {cad(result['bridge_interest'])} · réserve pour l’ancienne maison : {cad(result['overlap_cost'])}.".replace('$', r'\$'))
    st.subheader('Quand l’argent entre et sort')
    readable_table([{'Date': r['date'], 'Mouvement': r['label'], 'Montant': cad(r['amount']), 'Argent disponible': cad(r['balance'])} for r in result['events']])
    st.subheader('Et si la vente prend plus de temps?')
    readable_table([{'Scénario': title, 'Argent supplémentaire à prévoir': cad(row.get('gap')), 'Argent après les transactions': cad(row.get('ending_cash'))} for title, row in scenarios(raw)])
    st.subheader('Les confirmations à obtenir')
    for line in CHECKS:
        st.write('• '+line)
    with st.expander('Voir les hypothèses, les sources et la méthode'):
        readable_table([{'Chiffre': label, 'Valeur': str(raw[key].get('value', '')), 'Statut': STATUSES[raw[key]['status']], 'Source': raw[key].get('source', '')} for key,label in {**FIELDS,'start_date':'Date de départ','deposit_date':'Versement de l’acompte','purchase_date':'Paiement de l’achat','sale_date':'Fonds de vente disponibles'}.items()])
        st.write(METHOD)
    st.download_button('Télécharger le rapport client PDF' if not demo else 'Voir le rapport exemple PDF', report_pdf(label, raw, version, demo), file_name='Cenlio-dossier-exemple.pdf' if demo else 'Cenlio-dossier.pdf', mime='application/pdf', key=f'transition_pdf_{demo}_{version}')
    st.caption('Partagez le PDF avec les personnes autorisées. Aucun dossier n’est publié automatiquement. Le client ne dispose pas d’un accès partagé en ligne à ce stade.')


def _billing(user, database_path=None):
    database_path = DATABASE_PATH if database_path is None else database_path
    if not user:
        st.button('Créer mon compte professionnel', on_click=_open_account, args=(True,), key='pro_signup', type='primary')
        return
    account = billing_account(user['id'], database_path)
    if account:
        if st.button('Actualiser mon abonnement', key='pro_refresh'):
            try:
                refresh_subscription(user['id'], database_path)
                st.rerun()
            except BillingError as error:
                st.error(str(error))
        if st.button('Factures et annulation', key='pro_portal'):
            try:
                st.session_state['pro_portal_link'] = (user['id'], create_portal(user['id'], database_path))
            except BillingError as error:
                st.error(str(error))
        portal = st.session_state.get('pro_portal_link')
        if portal and portal[0] == user['id']:
            st.link_button('Ouvrir la facturation sécurisée', portal[1])
    if not account or account['status'] in {'none','canceled','incomplete_expired'}:
        has_pilot = pilot_eligible(user['id'], database_path)
        if not has_pilot:
            with st.expander("Vous avez reçu une invitation privée ?"):
                st.caption("Le code est réservé à l’adresse courriel à laquelle Cenlio l’a transmis.")
                with st.form("pro_private_pilot", clear_on_submit=True):
                    code = st.text_input("Code d’invitation privé", type="password")
                    redeem = st.form_submit_button("Activer mon invitation")
                if redeem:
                    if redeem_invitation(user['id'], code, database_path):
                        st.rerun()
                    else:
                        st.error("Invitation invalide ou non associée à ce compte.")
        else:
            st.info("Votre invitation privée est activée. Vous pouvez choisir votre tarif annuel réservé de 999 $ CA, taxes applicables, s’il y a lieu.")
        annual_label = PILOT_LABEL if has_pilot else '1 999 $ CA par an'
        plan=st.radio('Facturation', ['199 $ CA par mois',annual_label],key=f'pro_frequency_{user["id"]}_{has_pilot}')
        annual=plan.endswith('par an')
        pilot=annual and has_pilot
        st.caption('Un utilisateur. 5 nouveaux dossiers immobiliers par mois et accès aux dossiers IA. IA limitée à 3 tentatives par compte et 30 pour tout le site par jour UTC, dont 10 réservées aux abonnés, échecs compris. Disponibilité non garantie. Aucune facturation de dépassement.')
        accepted = st.checkbox(f'J’accepte le paiement de {plan}, taxes applicables, s’il y a lieu, avec renouvellement automatique. Annulation du renouvellement dans la facturation.', key=f'pro_conditions_{user["id"]}_{annual}_{pilot}')
        st.markdown('[Conditions](/conditions) · [Confidentialité](/confidentialite)')
        if st.button('Choisir Cenlio Professionnel — '+plan, disabled=not accepted, key='pro_checkout', type='primary'):
            try:
                url = create_checkout(user['id'], database_path, offer='professional_annual_pilot' if pilot else ('professional_annual' if annual else 'professional'))
                st.session_state['pro_checkout_link'] = (user['id'],url,plan)
                from components.usage_measurement import measure
                measure("checkout_started")
            except BillingError as error:
                st.error(str(error))
        checkout = st.session_state.get('pro_checkout_link')
        if accepted and checkout and len(checkout)==3 and checkout[0] == user['id'] and checkout[2]==plan:
            st.link_button('Continuer vers Stripe', checkout[1], type='primary')
    elif account['purchased_offer'] != 'professional':
        st.info('Vous avez un abonnement individuel. Contactez Cenlio pour passer à l’offre professionnelle sans cumuler deux abonnements.')


def show_transition():
    st.title('Dossier immobilier — vendre pour acheter')
    st.write('Rassemblez ses chiffres une fois. Comparez les dates, repérez le manque d’argent entre les transactions et remettez-lui un rapport clair.')
    st.caption('Pour les courtiers hypothécaires et les professionnels de l’immobilier au Québec. La lecture documentaire est locale, sans envoi au fournisseur IA. Les hypothèses restent visibles; les décisions de financement restent celles du prêteur.')
    user = current_user() if is_authenticated() else None
    handle_billing_return(user, DATABASE_PATH)
    demo_tab, work_tab, offer_tab = st.tabs(['Exemple', 'Mes dossiers', '199 $/mois'])
    with demo_tab:
        st.info('Exemple entièrement fictif, sans compte. La prochaine maison est achetée avant que l’argent de la vente soit disponible.')
        with st.expander('Voir comment les documents peuvent remplir le dossier', expanded=True):
            st.write('Cet essai lit trois petits PDF fictifs : hypothèque, projet et budget. Aucun renseignement réel et aucun compte nécessaires.')
            from services.document_examples import demo_zip
            st.download_button('Télécharger les trois documents fictifs',demo_zip(),file_name='Cenlio-documents-fictifs.zip',mime='application/zip',key='document_demo_files')
            if st.button('Préparer le dossier à partir de ces documents fictifs',key='document_demo_start'):
                from services.document_examples import document_demo
                with st.spinner('Lecture des documents fictifs…'):
                    imported,prepared=document_demo()
                st.session_state['document_demo_result']=(imported,prepared)
            if 'document_demo_result' in st.session_state:
                imported,prepared=st.session_state['document_demo_result']
                from services.document_import import LABELS,DATE_LABELS
                st.write(f"{len({c['field'] for c in imported['candidates']})} renseignements repérés en {imported['seconds']:.2f} s de lecture. Exemple fictif simple; le dépôt, la vérification et les documents réels peuvent prendre plus de temps.")
                readable_table([{'Renseignement':LABELS.get(key,key),'Valeur':'À compléter' if value.get('value') is None else str(value['value']) if key in DATE_LABELS else (f"{value['value']:g} %" if key=='bridge_rate' else cad(value['value'])),'Source':value.get('source','')} for key,value in prepared.items() if key not in {'start_date','_document_import'}])
        demo_raw=st.session_state.get('document_demo_result',(None,example()))[1]
        _results(demo_raw, 'Exemple fictif — une famille change de maison', demo=True)
    with offer_tab:
        st.subheader('Cenlio Professionnel · 199 CAD/mois ou 1 999 CAD/an')
        st.write('Un utilisateur. Cinq nouveaux dossiers immobiliers par mois et accès aux Dossiers IA. Les dossiers non utilisés ne sont pas reportés. Mises à jour et scénarios inclus sur vos dossiers existants tant que l’abonnement est actif.')
        st.write('Chaque dossier comprend le produit net de vente, le calendrier d’argent, les retards de vente de 30, 60 et 90 jours, le scénario de prix inférieur, le budget après achat, les sources et le rapport PDF.')
        st.write('Après une annulation : consultation, téléchargement et suppression de vos dossiers conservés. Aucun frais de dépassement automatique. Pour plusieurs utilisateurs ou davantage de dossiers : sur devis.')
        with st.expander('Est-ce que 199 $ par mois en vaut la peine pour mon travail?'):
            st.write('À cinq nouveaux dossiers, cela représente 39,80 $ par dossier, avant taxes. Testez votre propre hypothèse de temps; ce calcul ne prouve aucune économie.')
            manual = st.number_input('Minutes habituelles par dossier',min_value=1.,max_value=10080.,value=None,key='roi_manual')
            cenlio = st.number_input('Minutes totales avec Cenlio, vérifications incluses',min_value=0.,max_value=10080.,value=None,key='roi_cenlio')
            hourly = st.number_input('Valeur que vous accordez à une heure de travail ($ CA)',min_value=0.,max_value=10000.,value=None,key='roi_hourly')
            if manual is not None and cenlio is not None and hourly is not None:
                hours = (manual-cenlio)*5/60
                hours_label = f'{hours:.1f}'.replace('.', ',')
                st.write(f'Votre hypothèse pour cinq dossiers : {hours_label} heures libérées, soit {cad(hours*hourly)} de temps valorisé, pour un abonnement de 199 $ CA avant taxes.'.replace('$', r'\$'))
                st.caption('Le temps valorisé n’est pas une économie d’argent ni un revenu garanti. Mesurez le travail complet sur un dossier réel.')
        st.caption('Lecture des documents et propositions de remplissage avec sources, à vérifier par le professionnel. Certains formats et renseignements ne sont pas reconnus. Pas de connexion prêteur, de validation indépendante des chiffres ni de collaboration client en ligne. Aucun nombre d’heures économisées n’est garanti.')
        _billing(user)
        st.link_button('Parler à Cenlio pour une équipe ou une démonstration', 'mailto:contactcenlio@gmail.com?subject=D%C3%A9monstration%20Cenlio%20Professionnel')
    with work_tab:
        if not user:
            st.info('Connectez-vous pour retrouver vos dossiers privés. L’exemple reste accessible sans compte.')
            st.button('Me connecter', on_click=_open_account, key='transition_login')
            return
        rows = service.dossiers(user['id'], DATABASE_PATH)
        options = {0:'Nouveau dossier', **{r['id']:r['label'] for r in rows}}
        pending_key = f'transition_pending_{user["id"]}'
        if pending_key in st.session_state:
            st.session_state[f'transition_selected_{user["id"]}'] = st.session_state.pop(pending_key)
        selected = st.selectbox('Dossier à ouvrir', list(options), format_func=options.get, key=f'transition_selected_{user["id"]}', filter_mode=None)
        row = next((r for r in rows if r['id']==selected), None)
        try:
            left = service.allowance(user['id'], DATABASE_PATH)
            st.caption(f'{left} nouveau(x) dossier(s) disponible(s) dans votre période de facturation. Supprimer un dossier ne rend pas une place.')
            can_edit = bool(row) or left>0
        except PermissionError as error:
            can_edit = False
            st.info(str(error))
        if row:
            st.caption(f"Version {row['version']} · Le rapport est recalculé à partir des chiffres enregistrés.")
            _results(row['inputs'], row['label'], row['version'])
            if row['baseline_minutes']:
                observed = round(row['preparation_seconds']/60, 1)
                st.write(f"Temps habituel déclaré : {row['baseline_minutes']} min.")
                if row['preparation_seconds']:
                    st.write(f'Temps entre le démarrage de la mesure et l’enregistrement : {observed} min.')
                else:
                    st.caption('Aucune durée de préparation mesurée pour cette version.')
                st.caption('Indication personnelle, incluant les pauses. La collecte des documents et les vérifications externes ne sont pas mesurées. Ce n’est pas une économie de temps prouvée.')
            erase = st.checkbox('Supprimer définitivement les chiffres de ce dossier', key=f'pro_erase_{selected}')
            if st.button('Supprimer ce dossier', disabled=not erase, key=f'pro_delete_{selected}'):
                service.delete(user['id'], DATABASE_PATH, selected)
                st.session_state[pending_key] = 0
                st.rerun()
        if not can_edit:
            st.write('Consultez l’onglet « L’offre à 199 $/mois » pour choisir ou gérer votre abonnement.')
            return
        from components.document_import import document_importer,initial_inputs
        base_editor=f'{user["id"]}_{selected}_{row["version"] if row else 0}'
        timer_key = 'transition_start_'+base_editor
        with st.expander('Mesurer mon temps de préparation (facultatif)'):
            if st.button('Démarrer ou reprendre une mesure de temps', key='transition_timer_'+base_editor):
                st.session_state[timer_key] = time.monotonic()
            st.caption('Démarrez avant le dépôt pour mesurer la préparation jusqu’à l’enregistrement, pauses comprises. Cliquer de nouveau recommence la mesure.')
        started = st.session_state.get(timer_key)
        raw,generation=document_importer(user,DATABASE_PATH,base_editor,initial_inputs(row))
        st.subheader('3. Complétez ce qui manque et préparez le rapport')
        st.write('Utilisez un repère interne, sans nom complet ni numéro de compte de votre client. Chaque montant est en dollars CA. Un chiffre manquant reste manquant; zéro signifie réellement aucun montant.')
        editor = base_editor+'_import_'+generation
        show_all = st.checkbox('Afficher aussi les chiffres déjà remplis pour les modifier',value=False,key='transition_all_'+editor) if '_document_import' in raw else True
        editable_fields=[key for key in FIELDS if show_all or raw[key]['status']=='missing']
        if not editable_fields:
            st.success('Tous les montants sont remplis. Vérifiez les dates du projet ci-dessous, puis préparez le rapport.')
        with st.form('transition_form_'+editor):
            label = st.text_input('Repère du dossier', value=row['label'] if row else '', max_chars=100)
            values = st.data_editor([{'Champ':FIELDS[key],'Montant': None if raw[key]['status']=='missing' else float(raw[key]['value']), 'Statut':STATUSES[raw[key]['status']], 'Source et date du chiffre':raw[key].get('source','')} for key in editable_fields], hide_index=True, width='stretch', disabled=['Champ'], num_rows='fixed', column_config={'Montant':st.column_config.NumberColumn(min_value=0,format='%.2f'), 'Statut':st.column_config.SelectboxColumn(options=list(STATUSES.values()), required=True), 'Source et date du chiffre':st.column_config.TextColumn(max_chars=240)}, key='transition_values_'+editor) if editable_fields else []
            dates = {}
            if '_document_import' in raw:
                st.caption(f"Calendrier à vérifier : départ {raw['start_date']['value']} · acompte {raw['deposit_date']['value']} · achat {raw['purchase_date']['value']} · fonds de vente disponibles {raw['sale_date']['value']}.")
            with st.expander('Vérifier ou modifier les dates du projet',expanded='_document_import' not in raw):
                for key,title,offset in [('start_date','Départ du calendrier',0),('deposit_date','Date de versement de l’acompte (même si nul)',15),('purchase_date','Date de paiement de l’achat',30),('sale_date','Date où les fonds de vente seront disponibles',60)]:
                    item = raw.get(key, {})
                    cols = st.columns(3)
                    with cols[0]:
                        value = st.date_input(title, value=date.fromisoformat(item['value']) if item else date.today()+timedelta(days=offset), key=editor+key)
                    with cols[1]:
                        status = st.selectbox('Statut — '+title, ['estimated','confirmed'], format_func=STATUSES.get, index=1 if item.get('status')=='confirmed' else 0, key=editor+key+'status', filter_mode=None)
                    with cols[2]:
                        source = st.text_input('Source — '+title, value=item.get('source',''), max_chars=240, key=editor+key+'source')
                    dates[key] = {'value':value.isoformat(),'status':status,'source':source}
            baseline = st.number_input('Combien de minutes ce dossier vous prend-il habituellement? (facultatif)', min_value=1, max_value=10080, value=row['baseline_minutes'] if row else None, step=1)
            if '_document_import' in raw:
                st.caption('En préparant le rapport, vous confirmez les chiffres et dates ci-dessus, votre autorisation de traiter ces renseignements et le partage limité aux personnes autorisées.')
                consent = True
            else:
                consent = st.checkbox('Je suis autorisé à traiter ces renseignements dans Cenlio et j’ai vérifié les hypothèses. Le rapport sera partagé uniquement avec les personnes autorisées.')
            submitted = st.form_submit_button('Enregistrer et préparer le rapport', type='primary')
        if submitted:
            try:
                if not consent:
                    raise ValueError('Confirmez votre autorisation et la vérification des hypothèses.')
                reverse = {v:k for k,v in STATUSES.items()}
                inputs = {key:dict(raw[key]) for key in FIELDS}
                inputs.update({key:{'value':entry['Montant'], 'status':reverse[entry['Statut']], 'source':entry['Source et date du chiffre'] or ''} for key,entry in zip(editable_fields,values)})
                inputs.update(dates)
                if '_document_import' in raw:inputs['_document_import']=raw['_document_import']
                saved_id = service.save(user['id'],DATABASE_PATH,label,inputs,selected or None,baseline,min(604800,max(1,int(time.monotonic()-started))) if started is not None else 0,row['version'] if row else None)
                st.session_state[pending_key] = saved_id
                st.session_state.pop(timer_key,None)
                st.success('Dossier enregistré. Ouvrez-le dans la liste pour consulter et télécharger son rapport.')
                st.rerun()
            except (ValueError,PermissionError) as error:
                st.error(str(error))
