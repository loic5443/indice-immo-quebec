"""Protected local beta administration."""
import streamlit as st
from components.account import current_user,is_authenticated
from data.database import DATABASE_PATH
from migrations.runner import applied_migrations
from repositories.sqlite_repository import SQLiteRepository
from services.beta_service import create_invitation,revoke_invitation,invitation_status,invitations,export_invitations,admin_log,export_admin_log,update_beta_settings
from services.feedback_service import list_feedback,update_status,export_feedback_csv
from services.telemetry_service import aggregate_events
from services.diagnostics_service import set_source_enabled
from providers.source_registry import load_source_registry
from services.quebec_role_admin_service import refresh_index,territories,import_territory,set_territory_enabled,remove_local_cache,coverage_summary
from services.municipal_comparison_service import import_profile
from services.billing_risk_service import open_reviews, resolve_review

def _show_role_data_admin(actor):
 with st.expander("Données foncières du Québec",expanded=True):
  st.caption("MAMH / Données Québec · rôle d’évaluation foncière ouvert · consultation locale seulement.")
  summary=coverage_summary(actor,DATABASE_PATH)
  st.caption(f"Index : {summary['indexed']} territoires · synchronisés : {summary['synced']} · unités locales : {summary['units']} · dernière réussite : {summary['last_success'] or '—'}")
  profile_confirm=st.checkbox("Je confirme l’import du Profil financier officiel CC-BY 4.0",key="profile_confirm")
  if st.button("Actualiser les repères municipaux",key="profile_refresh"):
   if not profile_confirm: st.error("Confirmation requise.")
   else:
    try: st.success(f"Profil importé : {import_profile(actor,DATABASE_PATH)['municipalities']} municipalités.")
    except Exception: st.error("Source indisponible ou schéma incompatible; la dernière version valide est conservée.")
  confirmed=st.checkbox("Je confirme l’actualisation de l’index officiel",key="role_index_confirm")
  if st.button("Actualiser la liste des municipalités",key="role_index_refresh"):
   if not confirmed: st.error("Confirmation requise.")
   else:
    try: st.success(f"Index actualisé : {refresh_index(actor,DATABASE_PATH)['territories']} territoires.")
    except Exception: st.error("Index indisponible; le dernier index valide est conservé.")
  query=st.text_input("Municipalité ou code",key="role_query");state=st.selectbox("État",["","synchronized","not_synchronized"],key="role_state", filter_mode=None);page=st.number_input("Page territoires",1,1000,1,key="role_page")
  try:
   listing=territories(actor,DATABASE_PATH,query,state,int(page));st.caption(f"{listing['total']} territoires · import explicite d’une municipalité seulement.")
   for item in listing['items']:
    with st.container(border=True):
     st.write(f"**{item['municipality']}** ({item['territory_code']}) · {item['source_updated_at']}")
     st.caption(f"{item['imported_units'] or 0} unités · XML {item['source_version'] or '—'} · {'actif' if item['enabled'] else 'désactivé'}")
     confirm=st.checkbox("Je confirme le téléchargement et l’import",key=f"role_confirm_{item['territory_code']}")
     if st.button("Télécharger et importer",key=f"role_import_{item['territory_code']}"):
      if not confirm: st.error("Confirmation requise.")
      else:
       try:
        with st.spinner("Téléchargement et import en cours..."): result=import_territory(actor,DATABASE_PATH,item['territory_code'])
        st.success(f"Import terminé : {result['imported_units']} unités, {result['rejected_units']} rejet.")
       except Exception: st.error("Import indisponible; la version locale précédente reste active.")
     if st.button("Activer / désactiver",key=f"role_toggle_{item['territory_code']}"):
      set_territory_enabled(actor,DATABASE_PATH,item['territory_code'],not bool(item['enabled']));st.rerun()
     remove=st.checkbox("Je confirme le retrait local",key=f"role_remove_confirm_{item['territory_code']}")
     if st.button("Retirer le cache local",key=f"role_remove_{item['territory_code']}"):
      if not remove: st.error("Double confirmation requise.")
      else: remove_local_cache(actor,DATABASE_PATH,item['territory_code']);st.success("Cache local retiré; les analyses utilisateur sont conservées.");st.rerun()
  except Exception: st.info("Actualisez d’abord la liste officielle des municipalités.")

@st.fragment(run_every=30)
def _capacity(actor):
 from services.ai_capacity import dashboard,SITE_LIMIT,ACCOUNT_LIMIT,ALERT_AT,FREE_LIMIT
 d=dashboard(actor,DATABASE_PATH)
 st.subheader("Dossiers IA · capacité du jour")
 left,mid,right=st.columns(3)
 left.metric("Brouillons réussis",d['prepared'])
 mid.metric("Essais restants",f"{d['remaining']} / {SITE_LIMIT}")
 right.metric("Échecs ou interruptions",d['failed'])
 st.progress(min(1.,d['attempts']/SITE_LIMIT))
 st.caption(f"Essais gratuits encore possibles sur le site : {d['free_remaining']} / {FREE_LIMIT}. Alerte à {ALERT_AT} tentatives : {d['alert']}.")
 if d['attempts']>=ALERT_AT: st.error("Capacité critique. Vérifiez le forfait Groq et les plafonds Cenlio avant de lancer de nouveaux essais.")
 elif d['attempts']>=SITE_LIMIT*0.6: st.warning("La journée est déjà remplie à 60 % ou plus. Vérifiez la capacité avant les prochaines invitations.")
 if d['subscribers']*ACCOUNT_LIMIT>SITE_LIMIT:
  st.warning("Le site ne peut pas garantir le maximum quotidien à tous les abonnés en même temps.")
 st.caption(f"{d['pending']} en cours · {d['paid_attempts']} tentatives abonnées mesurées · {d['saved']} nouveaux dossiers conservés. Remise à zéro le {d['reset']} (Québec). Actualisation toutes les 30 secondes sur cette page.")
 st.write(f"Sur 30 jours UTC, {d['month']} brouillons pour {d['accounts']} comptes, dont {d['month_paid']} brouillons identifiés comme payants pour {d['paid_users']} comptes. Abonnements professionnels actifs en production : {d['subscribers']}.")
 st.caption(f"Historique disponible : {d['total']} brouillons, tests sur compte inclus. Un brouillon ne prouve pas le téléchargement du PDF final. Les démonstrations automatiques hors compte sont exclues.")
 st.caption(f"Groq · {d['tokens']} unités de texte relevées sur {d['measured']} traitements aujourd’hui. Mesure partielle depuis installation du compteur. Les plafonds du fournisseur restent distincts.")
 st.link_button("Consulter les limites Groq", "https://console.groq.com/settings/limits")
 if d['week']: st.dataframe(d['week'],hide_index=True,width='stretch')


def _show_pilot_admin(actor):
 from services.pilot_offer_service import PILOT_LIMIT, admin_summary, issue_invitation, revoke_pending
 with st.expander("Offre pilote annuelle privée · 999 $ CA + taxes applicables"):
  summary=admin_summary(actor,DATABASE_PATH)
  st.caption(f"{summary['pending']} invitations non utilisées · {summary['redeemed']} comptes associés · maximum {PILOT_LIMIT}. Le tarif annuel public reste à 1 999 $ CA.")
  st.write("Émettre une invitation seulement après la réponse d'un des dix prospects des 16 et 22 décembre 2026. Vérifier l'adresse d'origine et remettre le code directement à ce destinataire. Le code ne s'applique qu'à un compte associé à cette adresse. Aucun paiement ni message n'est envoyé par cette action.")
  with st.form("professional_pilot_issue",clear_on_submit=True):
   email=st.text_input("Adresse exacte du prospect")
   confirmed=st.checkbox("Je confirme que cette adresse appartient à un des dix prospects admissibles.")
   issue=st.form_submit_button("Créer ou renouveler le code privé")
  if issue:
   if not confirmed: st.error("Confirmation requise.")
   else:
    try:
     code=issue_invitation(actor,email,DATABASE_PATH)
     st.success("Code privé créé. Copiez-le maintenant; un renouvellement invalide l’ancien code non utilisé.")
     st.code(code)
    except (ValueError,PermissionError) as error: st.error(str(error))
  with st.form("professional_pilot_revoke",clear_on_submit=True):
   email=st.text_input("Adresse d'une invitation non utilisée")
   revoke=st.form_submit_button("Retirer cette invitation non utilisée")
  if revoke:
   if revoke_pending(actor,email,DATABASE_PATH): st.success("Invitation retirée.")
   else: st.info("Aucune invitation non utilisée correspondante. Les droits déjà associés sont conservés.")


def show_admin():
 if not is_authenticated() or current_user().get("role")!="admin": st.error("Accès Administration refusé.");return
 repo=SQLiteRepository(DATABASE_PATH); actor=current_user()["id"]
 with repo._connect() as c:
  settings=dict(c.execute("SELECT * FROM beta_settings WHERE id=1").fetchone()); accounts=c.execute("SELECT COUNT(*) FROM users").fetchone()[0]
 st.html("<h1>Administration</h1>")
 _capacity(actor)
 _show_pilot_admin(actor)
 with st.expander("Paiements à vérifier",expanded=True):
  reviews=open_reviews(actor,DATABASE_PATH)
  if not reviews: st.caption("Aucun dossier de facturation en attente de vérification.")
  for review in reviews:
   st.warning(f"À vérifier dans Stripe : {review['reason']} · événement {review['event_id']} · abonnement {review['subscription_id']}")
   st.caption("Vérifiez le paiement, les droits d’accès et les échéances du dossier dans Stripe. Cette action classe le dossier. Elle ne modifie aucun paiement ni abonnement.")
   key=review['event_id']+'_'+review['subscription_id']
   confirmed=st.checkbox("J’ai traité ce dossier dans Stripe et vérifié les droits d’accès",key='risk_confirm_'+key)
   if st.button("Marquer le dossier traité",key='risk_resolve_'+key,disabled=not confirmed):
    resolve_review(actor,DATABASE_PATH,review['event_id'],review['subscription_id']);st.rerun()
 from services.usage_measurement import summary
 with st.expander("Visites et essais — 7 derniers jours UTC", expanded=True):
  st.caption("Sessions ayant accepté la mesure uniquement. Une session ne correspond pas nécessairement à une personne. Démonstrations distinctes des analyses personnelles; paiements à vérifier dans Stripe.")
  labels={"visit":"Visites mesurées", "demo":"Exemples essayés", "analysis_started":"Analyses ouvertes", "analysis_completed":"Analyses calculées", "premium":"Premium consulté", "checkout_started":"Paiements ouverts"}
  labels['offers_completed']='Comparaisons hypothécaires calculées'
  st.dataframe([{"Étape":labels.get(key,key),"Sessions":value} for key,value in summary(DATABASE_PATH).items()], hide_index=True, width="stretch")
 from components.professionals import show_business_admin
 show_business_admin(actor)
 from components.creators import show_creator_admin
 show_creator_admin(actor)
 _show_role_data_admin(actor)
 st.metric("Comptes bêta",accounts);st.write(f"Inscriptions : {'ouvertes' if settings['registrations_open'] else 'fermées'} · limite {settings['max_participants']}");st.caption("Migrations : "+", ".join(applied_migrations(DATABASE_PATH)))
 with st.expander("Invitations",expanded=True):
  label=st.text_input("Libellé interne"); uses=st.number_input("Utilisations",1,100,1); expires=st.date_input("Expiration facultative",value=None)
  if st.button("Créer une invitation"):
   st.success("Copiez ce code maintenant (il ne sera plus affiché) : "+create_invitation(actor,DATABASE_PATH,label,int(uses),expires.isoformat() if expires else None))
  status=st.selectbox("Statut invitation",["","active","expired","exhausted","revoked"], filter_mode=None);ipage=st.number_input("Page invitations",1,100,1)
  st.download_button("Exporter invitations expurgées",export_invitations(actor,DATABASE_PATH),"invitations.csv","text/csv")
  for item in invitations(actor,DATABASE_PATH,status or None,page=int(ipage)): st.write(f"{item.get('label') or 'Invitation'} — {item['status']} — {item['uses_count']}/{item['max_uses']} · expiration {item['expires_at'] or '—'}")
 with st.expander("Journal administratif"):
  st.download_button("Exporter le journal expurgé",export_admin_log(actor,DATABASE_PATH),"journal-admin.csv","text/csv")
  st.dataframe(admin_log(actor,DATABASE_PATH),hide_index=True,width="stretch")
 with st.expander("Configuration bêta"):
  opened=st.checkbox("Inscriptions ouvertes",value=bool(settings['registrations_open']))
  required=st.checkbox("Invitation obligatoire",value=bool(settings['invitation_required']))
  limit=st.number_input("Limite maximale",1,10000,int(settings['max_participants']))
  banner=st.checkbox("Bannière Bêta privée active",value=bool(settings['banner_active']))
  message=st.text_area("Message de bannière",value=settings['message'])
  confirm=st.checkbox("Je confirme cette modification")
  if st.button("Enregistrer la configuration"):
   if not confirm: st.error("Confirmation requise.")
   else: update_beta_settings(actor,DATABASE_PATH,opened,required,limit,banner,message);st.success("Configuration sauvegardée.");st.rerun()
 with st.expander("Retours bêta",expanded=True):
  category=st.text_input("Filtrer catégorie");status_filter=st.selectbox("Filtrer statut",["","new","in_review","resolved","closed"], filter_mode=None);page=st.number_input("Page",1,100,1)
  feedback=list_feedback(actor,DATABASE_PATH,True,category=category or None,status=status_filter or None,page=int(page));st.metric("Résultats",len(feedback));st.download_button("Exporter les retours expurgés",export_feedback_csv(actor,DATABASE_PATH),"retours-beta.csv","text/csv")
  for item in feedback:
   with st.container(border=True):
    st.write(f"#{item['id']} · {item['category']} · {item['usefulness']}/5 · {item['status']}");st.write(item['comment'])
    status=st.selectbox("Statut",["new","in_review","resolved","closed"],key=f"status_{item['id']}", filter_mode=None)
    if st.button("Mettre à jour",key=f"update_{item['id']}"): update_status(actor,item['id'],status,"",DATABASE_PATH);st.rerun()
 with st.expander("Mesures agrégées"):
  measures=aggregate_events(DATABASE_PATH)
  st.json({key:(value if value is not None else "données insuffisantes") for key,value in measures.items()})
 with st.expander("Sources et diagnostics"):
  st.write("Base disponible · diagnostics expurgés · aucune donnée utilisateur affichée.")
  for source in load_source_registry().values():
   st.write(f"{source['source_id']} — {source['name']} — {source['status']}")
   reason=st.text_input("Raison",key=f"reason_{source['source_id']}")
   if st.button("Activer/désactiver",key=f"toggle_{source['source_id']}"):
    try:set_source_enabled(actor,source['source_id'],False,reason,DATABASE_PATH);st.success("Source désactivée.")
    except ValueError as error:st.error(str(error))
 st.info("Diagnostics sûrs : base SQLite disponible; aucun secret ni donnée d'analyse n'est affiché.")
