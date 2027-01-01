"""Private session-only user journey for official-document preparation."""
from datetime import datetime
from dataclasses import dataclass
from hashlib import sha256
from importlib import import_module
from zoneinfo import ZoneInfo

import streamlit as st
from components.account import is_authenticated
from components.tool_access import open_account
from components.official_navigation import PREFIX, WORKFLOWS, JOURNEYS
from services.official_requirements_reader import read_source_hints
from services.official_dossiers import (
    ALLOWED_TYPES, MAX_FILE_BYTES, MAX_FILES, MAX_REQUIREMENTS, MAX_TOTAL_BYTES,
    Evidence, Requirement, evaluate, export_package, review_token, file_size_limit,
)

_CONFIRM_FIELDS = {"verified_request", "reference_checked", "scope_confirmed", "form_reviewed",
                   "extra_confirmed", "signature_needed", "mandate_needed", "resolution_needed",
                   "roof_quote_needed", "traffic_plan_needed", "road_schedule_needed"}
_OPTIONS = {"authority": ["ARC", "Revenu Québec"], "procedure": ["examen de déclaration", "demande de pièces"],
            "channel": ["portail", "courrier", "télécopieur"], "form_mode": ["en ligne", "papier"]}
_CONTEXT_SECTIONS = {
    "official_tender": [("Le contrat", {"subject", "issuer", "notice_id", "notice_url"}), ("Date et modalités de remise", {"deadline_date", "deadline_time", "submission_method", "addenda_status"})],
    "official_fiscal": [("La demande reçue", {"authority", "procedure", "request_subject", "letter_date"}), ("Période et réponse", {"period_start", "period_end", "deadline", "channel"}), ("Vérifications avant de poursuivre", {"verified_request", "reference_checked"})],
    "official_municipal": [("Votre projet", {"work_type", "project_purpose", "property_ref"}), ("Autorité et formulaire", {"authority_name", "authority_url", "form_mode", "form_url", "form_reference"}), ("Vérifications de la démarche", {"review_date", "scope_confirmed", "form_reviewed", "extra_confirmed", "case_requirement_count", "signature_needed"})],
}


def _context_input(field, prefix):
    key = field["key"]
    widget = prefix + "context_" + key
    if key in _CONFIRM_FIELDS or key in _OPTIONS:
        choices = ["", *(_OPTIONS.get(key) or ["oui", "non"])]
        return st.selectbox(field["label"], choices, format_func=lambda v: v or "Sélectionnez une réponse", help=field.get("help"), key=widget)
    return st.text_input(field["label"], help=field.get("help"), max_chars=500, key=widget).strip()


def _context_fields(info, slug, prefix, context):
    remaining = {f["key"]: f for f in info["context_fields"] if f["key"] not in {"municipality", "municipal_code"}}
    for label, keys in _CONTEXT_SECTIONS[slug]:
        fields = [f for key, f in remaining.items() if key in keys]
        if fields:
            st.markdown("##### " + label)
            for field in fields:
                context[field["key"]] = _context_input(field, prefix)
                remaining.pop(field["key"])
    if remaining:
        st.markdown("##### Conditions particulières du formulaire sélectionné")
        for field in remaining.values():
            context[field["key"]] = _context_input(field, prefix)


def _prefill_municipal_authority(prefix, record):
    """Suggest the directory identity only; never certify the actual authority."""
    st.session_state[prefix + "context_authority_name"] = record["designation"] + " — " + record["name"]
    st.session_state[prefix + "context_authority_url"] = record.get("website_url") or record["directory_url"]
    # A new suggestion is not confirmation of the authority or form.
    for key in ("scope_confirmed", "form_reviewed", "extra_confirmed"):
        st.session_state[prefix + "context_" + key] = ""


def _context_summary(context):
    slug = context.get("workflow")
    keys = {
        "official_tender": ("subject", "issuer", "notice_id"),
        "official_fiscal": ("request_subject", "authority", "procedure"),
        "official_municipal": ("project_purpose", "municipality", "municipal_code", "work_type"),
    }.get(slug, ())
    return " · ".join(context[k] for k in keys if context.get(k))


def _clear():
    for key in list(st.session_state.keys()):
        if key.startswith(PREFIX):
            st.session_state.pop(key, None)


def _add(custom_key):
    rows, count = list(st.session_state.get(custom_key, [])), st.session_state.get(custom_key + "_next", 1)
    if len(rows) < MAX_REQUIREMENTS:
        rows.append(f"actual_{count}")
        st.session_state[custom_key] = rows
        st.session_state[custom_key + "_next"] = count + 1


def _accept_hint(custom_key, prefix, hint):
    rows = list(st.session_state.get(custom_key, []))
    if len(rows) >= MAX_REQUIREMENTS:
        return
    key = "hint_" + hint["id"]
    if key not in rows:
        rows.append(key)
        st.session_state[custom_key] = rows
        widget = prefix + key + "_"
        st.session_state[widget + "label"] = hint["excerpt"][:180]
        st.session_state[widget + "description"] = hint["excerpt"]
        st.session_state[widget + "kind"] = hint["kind_hint"]
        st.session_state[widget + "source"] = hint["source"]
        st.session_state[widget + "location"] = hint["locator"]


def _dismiss_hint(dismiss_key, hint_id):
    st.session_state[dismiss_key] = [*st.session_state.get(dismiss_key, []), hint_id]


def _remove(custom_key, key):
    st.session_state[custom_key] = [v for v in st.session_state.get(custom_key, []) if v != key]


def _read_uploads(source_uploads, evidence_uploads):
    all_uploads = [*source_uploads, *evidence_uploads]
    if len(all_uploads) > MAX_FILES or any(f.size > file_size_limit(f.name) or f.size < 1 for f in all_uploads):
        return {}, [], [], ["Limites : 20 fichiers, 16 Mio par PDF et 8 Mio par autre fichier au maximum (aucun fichier vide)."]
    if sum(f.size for f in all_uploads) > MAX_TOTAL_BYTES:
        return {}, [], [], ["Limite totale de 30 Mio dépassée."]
    names = [f.name for f in all_uploads]
    if len(set(names)) != len(names):
        return {}, [], [], ["Chaque fichier doit porter un nom distinct."]
    files = {f.name: bytes(f.getvalue()) for f in all_uploads}
    return files, [f.name for f in source_uploads], [f.name for f in evidence_uploads], []


@dataclass(frozen=True)
class _SessionUpload:
    name: str
    data: bytes

    @property
    def size(self):
        return len(self.data)

    def getvalue(self):
        return self.data


def _append_upload(entries, role, upload):
    """Copy only a single budget-checked file into this private session."""
    if role not in {"source", "response"} or upload is None:
        return entries, "Sélectionnez un fichier et sa catégorie."
    if len(entries) >= MAX_FILES:
        return entries, "Limite de 20 fichiers atteinte."
    if any(item.name.casefold() == upload.name.casefold() for _, item in entries):
        return entries, "Ce nom est déjà utilisé; retirez d’abord l’ancien fichier."
    remaining = MAX_TOTAL_BYTES - sum(item.size for _, item in entries)
    if not 1 <= upload.size <= min(remaining, file_size_limit(upload.name)):
        return entries, "Ce fichier dépasse le budget restant ou la limite de son format."
    data = bytes(upload.getvalue())
    if len(data) != upload.size:
        return entries, "Taille du fichier incohérente; choisissez-le de nouveau."
    return [*entries, (role, _SessionUpload(upload.name, data))], ""


def _remove_upload(store, index):
    entries = list(st.session_state.get(store, []))
    if 0 <= index < len(entries):
        entries.pop(index)
        st.session_state[store] = entries


def _file_collection(prefix):
    store = prefix + "stored_uploads"
    seq = prefix + "upload_sequence"
    entries = list(st.session_state.get(store, []))
    total = sum(item.size for _, item in entries)
    remaining = max(0, MAX_TOTAL_BYTES - total)
    st.caption(f"{len(entries)}/{MAX_FILES} fichier(s) ajouté(s) · {total / 1048576:.2f} Mio utilisés · {remaining / 1048576:.2f} Mio restants.")
    for index, (role, item) in enumerate(entries):
        st.text(f"{'Source officielle' if role == 'source' else 'Pièce de réponse'} : {item.name} — {item.size / 1048576:.2f} Mio")
        st.button("Retirer ce fichier", key=store + "_remove_" + str(index), on_click=_remove_upload, args=(store, index), width="stretch")
    if remaining and len(entries) < MAX_FILES:
        role = st.radio("Catégorie du fichier à ajouter", ["source", "response"], format_func=lambda v: "Source officielle / addenda" if v=="source" else "Pièce originale de réponse", key=prefix+"upload_role", horizontal=True)
        # One selected upload at a time, near-exact rounded-up browser limit;
        # the byte-exact app check still rejects beyond the remaining budget.
        upload = st.file_uploader("Choisir un fichier", type=list(ALLOWED_TYPES), accept_multiple_files=False,
                                  max_upload_size=min(MAX_FILE_BYTES // 1048576, max(1, (remaining + 1048575) // 1048576)),
                                  key=prefix+"upload_one_"+str(st.session_state.get(seq,0)))
        if st.button("Ajouter ce fichier au dossier", key=prefix+"upload_commit", disabled=upload is None, width="stretch"):
            updated, error = _append_upload(entries, role, upload)
            if error:
                st.error(error)
            else:
                st.session_state[store] = updated
                st.session_state[seq] = st.session_state.get(seq,0)+1
                st.rerun()
    else:
        st.info("Budget du dossier atteint. Retirez un fichier avant d’en ajouter un autre.")
    return [item for role,item in entries if role=="source"], [item for role,item in entries if role=="response"]


def _required_templates(module, context):
    return {row["key"]: row for row in module.starter_requirements(context) if row.get("required_in_scope") is True}


def _render_requirement(row, is_locked, key, prefix, source_names, response_names, files, custom_key, context_fingerprint):
    widget = prefix + key + "_"
    st.markdown("#### Exigence obligatoire du parcours" if is_locked else "#### Exigence de votre document officiel")
    if is_locked:
        label, kind = row["label"], row["kind"]
        description = row.get("description", "")
        st.text(label)
        st.caption(description)
        st.caption("Orientation officielle : " + row.get("source_ref", "") + ". Associez votre propre document actuel ci-dessous.")
        required = True
    else:
        label = st.text_input("Libellé exact ou résumé fidèle de l'exigence", max_chars=180, key=widget + "label")
        kind = st.selectbox("Type de réponse", ["file", "value"], format_func=lambda v: "Pièce jointe" if v == "file" else "Champ ou valeur", key=widget + "kind")
        required = st.checkbox("Cette exigence est obligatoire selon le document officiel", value=not key.startswith("hint_"), key=widget + "required")
        description = st.text_area("Détail demandé (facultatif)", max_chars=800, key=widget + "description")
    source = st.selectbox("Document officiel qui établit cette exigence", ["", *source_names], key=widget + "source")
    location = st.text_input("Page, article, section ou numéro d’instruction exact", max_chars=250, key=widget + "location")
    ref = source + " :: " + location.strip() if source and location.strip() else ""
    # This municipal row records the current form as a *private source* only;
    # it is not the completed signed application, which is a separate row.
    reference_only = key == "municipal_current_form" and is_locked
    signature = validity = False
    file_name = value = ""
    expires = None
    required_valid_on = None
    signed = False
    if kind == "file":
        locked_signature = is_locked and row.get("signature_required") is True
        signature = st.checkbox("Signature requise selon les instructions", value=locked_signature, disabled=locked_signature, key=widget + "sig_required") or locked_signature
        validity = st.checkbox("Une durée ou date officielle de validité est exigée", key=widget + "validity_required")
        allowed_files = source_names if reference_only else response_names
        file_name = st.selectbox("Copie officielle de référence (non destinée au dépôt)" if reference_only else "Pièce originale de réponse", ["", *allowed_files], key=widget + "file")
        if signature:
            signed = st.checkbox("J’ai personnellement vérifié la signature requise (identité, date et forme)", key=widget + "signed_" + sha256(files.get(file_name, b"")).hexdigest())
        if validity:
            required_valid_on = st.date_input("Date à laquelle la pièce doit être valide selon l’autorité (si précisée)", value=None, format="YYYY-MM-DD", key=widget + "required_valid_on")
            expires = st.date_input("Date officielle d’expiration", value=None, format="YYYY-MM-DD", key=widget + "expires_" + sha256(files.get(file_name, b"")).hexdigest())
    else:
        value = st.text_area("Valeur ou réponse réellement demandée", max_chars=1500, key=widget + "value")
    req = Requirement(key=key, label=label or "", kind=kind, source_ref=ref, required=required,
                      description=description, validity_date_required=validity, signature_required=signature,
                      reference_only=reference_only, required_valid_on=required_valid_on)
    # A fresh checkbox is needed when the selected file bytes, citation, value,
    # signature declaration or expiry changes, not just when its filename changes.
    fingerprint = sha256(repr((req, value, file_name, sha256(files.get(file_name, b"")).hexdigest(),
                              sha256(files.get(source, b"")).hexdigest(), signed, expires, context_fingerprint)).encode()).hexdigest()
    reviewed = st.checkbox("J’ai comparé la réponse avec la source officielle (lisible, exacte, complète)", key=widget + "review_" + fingerprint)
    if not is_locked:
        st.button("Retirer cette exigence ajoutée", key=widget + "delete", on_click=_remove, args=(custom_key, key), width="stretch")
    return req, Evidence(key, value=value, file_name=file_name, signed_confirmed=signed, expires_on=expires, reviewed=reviewed)


def show_official_dossiers():
    st.title("Démarches officielles : constituer votre dossier")
    st.write("Préparez les réponses et pièces exigées par l’autorité réelle. Cet outil distinct des dossiers IA effectue des contrôles déterministes et organise votre dossier privé; il repère des passages d’exigences sur demande, sans IA ni exhaustivité, et ne fournit pas de décision officielle.")
    st.caption("Un seul dossier officiel par session : changer de démarche efface les données du dossier précédent. Téléchargez d’abord votre archive si vous souhaitez la conserver.")
    active_key = PREFIX + "active_workflow"
    active = st.session_state.get(active_key)
    # Streamlit can clear a widget key when the account screen replaces this
    # page. Restore the active journey, not the default tender journey.
    if PREFIX + "workflow" not in st.session_state and active in WORKFLOWS:
        st.session_state[PREFIX + "workflow"] = active
    notice = st.session_state.pop(PREFIX + "entry_notice", "")
    if notice:
        st.info(notice)
    selected = st.selectbox("Quelle démarche préparez-vous?", list(WORKFLOWS), key=PREFIX + "workflow")
    if st.session_state.get(active_key) != selected:
        for old in WORKFLOWS.values():
            if old != WORKFLOWS[selected]:
                for key in list(st.session_state.keys()):
                    if key.startswith(PREFIX + old + "_"):
                        st.session_state.pop(key, None)
        st.session_state[active_key] = selected
    try:
        module = import_module("services." + WORKFLOWS[selected])
    except ImportError:
        st.info("Ce parcours n’est pas encore disponible. Aucune conformité n’est annoncée.")
        return
    info = module.workflow_info()
    municipal = WORKFLOWS[selected] == "official_municipal"
    prefix = PREFIX + WORKFLOWS[selected] + "_"
    if municipal:
        directory = module.municipal_directory()
        municipal_prefix = prefix + "context_"
        previous_context = {key.removeprefix(municipal_prefix): value for key, value in st.session_state.items()
                            if key.startswith(municipal_prefix)}
        selected_code = st.session_state.get(prefix + "municipal_lookup", "")
        selected_record = directory.get(selected_code)
        if selected_record:
            previous_context.update(municipality=selected_record[0], municipal_code=selected_code)
        info = module.workflow_info(context=previous_context)
    st.subheader(info["title"])
    with st.expander("Aide et sources officielles (à consulter)", expanded=False):
        for line in info["guidance"]:
            st.write(line)
        for row in info["official_sources"]:
            st.link_button(row["label"], row["url"], width="stretch")
    st.caption("Parcours documentaire uniquement : aucun abonnement ou paiement n’est déclenché par cette page.")
    if not is_authenticated():
        st.info("Connectez-vous avant d’ajouter des fichiers, pour les isoler dans votre session privée.")
        st.button("Accéder à mon compte", on_click=open_account, args=("Démarches officielles",), key=PREFIX + "account", type="primary", width="stretch")
        with st.container(border=True):
            st.subheader("Voir un exemple fictif avant de commencer")
            example = {
                "official_tender": ("Un devis demande un bordereau et un formulaire signé. Le bordereau est joint, mais la signature reste à confirmer."),
                "official_fiscal": ("Une lettre demande des factures de janvier à mars. Une facture d’avril reste à vérifier au lieu de remplacer une pièce manquante."),
                "official_municipal": ("Un projet de rénovation change de portée. Le dossier doit être revu à partir du formulaire municipal réellement applicable."),
            }[WORKFLOWS[selected]]
            slug = {"official_tender":"appel-offres", "official_fiscal":"fiscal", "official_municipal":"permis"}[WORKFLOWS[selected]]
            guide = next(guide for item, _, _, guide in JOURNEYS if item == slug)
            st.write(example)
            st.caption("Illustration du contrôle documentaire : aucune exigence universelle et aucune acceptation officielle garantie. Le guide est gratuit et sans compte.")
            st.link_button("Lire le guide et l’exemple", guide, width="stretch")
        return
    st.button("Effacer le dossier de cette session", on_click=_clear, key=PREFIX + "clear", width="stretch")
    st.warning("Les fichiers sont transmis à l’hébergement de Cenlio, traités dans la session, et ne sont pas enregistrés dans votre compte ni transmis à un fournisseur IA par ce parcours. Les fichiers exportés restent sur votre appareil. N’insérez aucun NAS, code d’accès, mot de passe, donnée bancaire ou renseignement non nécessaire. Si l’autorité exige un renseignement sensible que vous ne devez pas ajouter ici, préparez cette partie directement auprès d’elle.")
    st.caption("Les vérifications portent sur le nom, le format, la structure limitée, la présence et vos confirmations. Cenlio ne certifie ni authenticité, ni signature, ni absence de malware, ni admissibilité. Ne chargez que des originaux fiables et autorisés.")
    if not st.checkbox("Je comprends le traitement en session et j’ai le droit de traiter ces documents.", key=prefix + "consent"):
        return
    st.caption("1. Décrire la demande → 2. Joindre les sources et pièces → 3. Construire les exigences → 4. Vérifier et télécharger.")
    st.subheader("1. Décrire votre démarche")
    context = {"workflow": WORKFLOWS[selected]}
    if municipal:
        codes = sorted(directory, key=lambda c: (directory[c][0].casefold(), c))
        code = st.selectbox("Municipalité ou territoire — recherchez par nom ou code", ["", *codes],
                            format_func=lambda c: f"{directory[c][0]} — {directory[c][1]} ({c})" if c else "Sélectionnez le lieu des travaux",
                            key=prefix + "municipal_lookup")
        context.update(municipality=directory[code][0] if code in directory else "", municipal_code=code)
        if code in directory:
            st.caption("Sélection issue du répertoire gouvernemental. Vérifiez le site et l’autorité compétente.")
            record = module.municipality_info(context)
            if record:
                st.link_button("Ouvrir le répertoire gouvernemental", record["directory_url"], width="stretch")
                if record.get("website_url"):
                    st.link_button("Ouvrir le site indiqué au répertoire (à vérifier)", record["website_url"], width="stretch")
                st.button("Préremplir le nom et la fiche du territoire à vérifier", key=prefix+"prefill_authority", on_click=_prefill_municipal_authority, args=(prefix,record), width="stretch")
                st.caption("Cette aide reprend seulement le répertoire; la municipalité, la MRC ou une autre autorité peut être responsable des permis. Corrigez les champs selon le projet réel.")
    _context_fields(info, WORKFLOWS[selected], prefix, context)
    as_of = datetime.now(ZoneInfo("America/Toronto")).date()
    context_blockers = list(module.validate_context(context, as_of=as_of))
    if context_blockers:
        with st.expander(f"Contexte à compléter ({len(context_blockers)} point(s))", expanded=False):
            for message in context_blockers:
                st.text(message)
    else:
        st.success("Contexte renseigné et contrôles de base satisfaits. Les exigences officielles restent à vérifier.")
    st.subheader("2. Documents officiels et pièces de réponse")
    st.caption("Les instructions de l’organisme (et leurs addendas) sont les références privées. Les pièces de réponse doivent être des fichiers différents, complétés et signés lorsque requis.")
    st.caption("Formats pris en charge : PDF, PNG, JPEG, DOCX, XLSX, TXT et CSV UTF-8. Max. 20 fichiers, 16 Mio par PDF (200 pages au plus), 8 Mio par autre fichier, 30 Mio au total. Aucun fichier chiffré, archive arbitraire, ou format à contenu actif apparent.")
    st.caption("Les PDF volumineux restent intacts. La lecture facultative des pistes est limitée à 25 pages par PDF; au-delà, consultez l’original et saisissez vous-même toutes les exigences. Si un PDF dépasse les limites ou est trop complexe, demandez à l’organisme une version plus légère ou des parties officielles distinctes; n’altérez pas un original signé.")
    st.caption("Un PDF dynamique, malformé ou contenant du JavaScript ou d’autres actions peut être refusé même s’il est officiel. Demandez à l’autorité une version PDF statique officielle; une impression PDF distincte peut servir uniquement de référence pour la lecture, si l’autorité l’autorise. Ne modifiez jamais le formulaire original ou signé exigé pour le dépôt. Si une pièce obligatoire est refusée, préparez-la directement auprès de l’autorité : Cenlio ne peut pas produire une archive complète.")
    st.caption("Ajoutez chaque fichier séparément pour garder le dossier sous le budget mémoire. Choisissez sa catégorie, sélectionnez le fichier puis cliquez sur Ajouter.")
    sources, responses = _file_collection(prefix)
    files, source_names, response_names, file_blockers = _read_uploads(sources, responses)
    for message in file_blockers:
        st.error(message)
    st.subheader("3. Toutes les exigences réellement applicables")
    summary = _context_summary(context)
    if summary:
        st.text("Dossier en préparation : " + summary)
    st.caption(f"{len(source_names)} source(s) officielle(s) jointe(s) · {len(response_names)} pièce(s) de réponse jointe(s).")
    st.caption("Recopiez chaque exigence du dossier officiel et associez-la à une page ou section exacte du fichier de référence. Les exemples généraux ne prouvent pas qu’une pièce est obligatoire.")
    starters = module.starter_requirements(context)
    suggestions = [r for r in starters if not r.get("required_in_scope")]
    if suggestions:
        with st.expander("Aide : pistes à vérifier dans vos instructions"):
            for row in suggestions:
                st.write(row["label"] + " — " + row.get("description", ""))
    locked = _required_templates(module, context)
    if locked:
        st.info("Exigences verrouillées pour ce parcours municipal. Associez vos sources actuelles, puis ajoutez toutes les autres exigences confirmées. Les règles d’un autre territoire ne sont pas supposées.")
    # Run only on explicit request, never every rerun. Bind cached hints to the
    # exact source byte hashes. They stay in the same private session.
    digest = sha256(repr([(name, sha256(files[name]).hexdigest()) for name in sorted(source_names)]).encode()).hexdigest()
    hints_key = prefix + "hints"
    if st.button("Repérer des passages d’exigences dans les sources (lecture locale)", key=prefix + "read_sources", disabled=not source_names or bool(file_blockers), width="stretch"):
        st.session_state[hints_key] = (digest, read_source_hints(files, source_names))
    cached = st.session_state.get(hints_key)
    custom_key = prefix + "custom"
    if cached and cached[0] != digest:
        st.session_state.pop(hints_key, None)
        st.info("Sources modifiées : refaites la lecture et vérifiez les anciennes exigences. La confirmation finale n’est plus valable.")
    elif cached:
        extraction = cached[1]
        for warning in extraction["warnings"]:
            st.caption(warning)
        dismiss_key = prefix + "dismiss_" + digest
        for hint in extraction["hints"]:
            if hint["id"] in st.session_state.get(dismiss_key, []) or "hint_" + hint["id"] in st.session_state.get(custom_key, []):
                continue
            with st.container(border=True):
                st.text(hint["source"] + " — " + hint["locator"])
                st.text(hint["excerpt"])
                if hint["truncated"]:
                    st.caption("Extrait tronqué : relisez le passage complet.")
                if hint.get("cleaned"):
                    st.caption("Caractères non imprimables retirés pour l’affichage : comparez le passage exact avec la source.")
                st.caption("Piste non vérifiée. Modifiez le libellé, le type et le caractère obligatoire selon le document réel.")
                st.button("Ajouter comme exigence à relire", key=prefix + "hint_add_" + hint["id"], on_click=_accept_hint, args=(custom_key, prefix, hint), disabled=len(st.session_state.get(custom_key, [])) + len(locked) >= MAX_REQUIREMENTS, width="stretch")
                st.button("Écarter cette piste", key=prefix + "hint_dismiss_" + hint["id"], on_click=_dismiss_hint, args=(dismiss_key, hint["id"]), width="stretch")

    keys = st.session_state.get(custom_key, [])
    if len(keys) + len(locked) > MAX_REQUIREMENTS:
        file_blockers.append("Trop d’exigences : maximum 30 par dossier.")
    st.button("Ajouter une exigence réelle du dossier", on_click=_add, args=(custom_key,), key=prefix + "add", disabled=len(keys) + len(locked) >= MAX_REQUIREMENTS, width="stretch")
    context_fingerprint = sha256(repr(sorted(context.items())).encode()).hexdigest()
    prev_context_key = prefix + "review_context"
    if st.session_state.get(prev_context_key) not in (None, context_fingerprint) and (keys or locked):
        st.info("Le contexte a changé. Relisez chaque exigence et ses pièces pour ce dossier; les anciennes confirmations ne sont plus valables.")
    st.session_state[prev_context_key] = context_fingerprint
    requirements, evidence = [], []
    rows = [(key, row, True) for key, row in locked.items()] + [(key, {}, False) for key in keys]
    for key, row, fixed in rows[:MAX_REQUIREMENTS]:
        with st.expander(row.get("label", "Exigence ajoutée " + key.split("_")[-1]), expanded=True):
            req, item = _render_requirement(row, fixed, key, prefix, source_names, response_names, files, custom_key, context_fingerprint)
            requirements.append(req)
            evidence.append(item)
    st.subheader("4. Contrôle final")
    all_blockers = context_blockers + file_blockers
    token = review_token(requirements, evidence, files, source_names=source_names, context=context, as_of=as_of)
    current = st.checkbox("Je confirme avoir revérifié la source officielle actuelle, tous les addendas, toutes les exigences obligatoires, les formats et signatures, les champs à reporter dans les formulaires, l’admissibilité et le canal de dépôt. Je comprends que Cenlio ne garantit pas l’acceptation.", key=prefix + "final_" + token)
    validation_cache = st.session_state.setdefault(prefix + "file_validation", {})
    files_digest = sha256(repr([(name, sha256(data).hexdigest()) for name, data in sorted(files.items())]).encode()).hexdigest()
    validation_attempt_key = prefix + "validation_attempt"
    retry = st.button("Réessayer la vérification des fichiers", key=prefix + "retry_checks", width="stretch")
    check_new = retry or st.session_state.get(validation_attempt_key) != files_digest
    st.session_state[validation_attempt_key] = files_digest
    result = evaluate(requirements, evidence, files, token if current else None, as_of, source_names=source_names, context=context, context_blockers=all_blockers, validation_cache=validation_cache, check_new_files=check_new)
    verified_count = sum(item.status == "verifie" for item in result.items)
    st.caption(f"{verified_count}/{len(result.items)} exigence(s) vérifiée(s) · {len(result.blockers)} point(s) bloquant(s).")
    for item in result.items:
        st.text(f"{item.label or 'Exigence sans libellé'} : {item.status} — {item.message}")
    if result.ready:
        st.success("Prêt à déposer selon vos vérifications. Aucune approbation ni transmission officielle n’a eu lieu.")
        st.caption("Archive interne : ouvrez-la, vérifiez les pièces originales et déposez seulement ce que l’autorité demande, dans son format exact. Le contrôle interne et les sources ne sont pas destinés à être transmis.")
        package_key = prefix + "prepared_package"
        cached_package = st.session_state.get(package_key)
        if not cached_package or cached_package[0] != token:
            cached_package = (token, export_package(requirements, evidence, files, token, as_of, source_names=source_names, context=context, context_blockers=all_blockers, validation_cache=validation_cache))
            st.session_state[package_key] = cached_package
        package = cached_package[1]
        st.download_button("Télécharger l’archive de préparation ZIP", data=package, file_name="cenlio-dossier-verifie.zip", mime="application/zip", width="stretch", key=prefix + "download_" + token)
    else:
        st.session_state.pop(prefix + "prepared_package", None)
        st.error("Brouillon : dossier non prêt à déposer. Aucune archive de dépôt n’est disponible.")
        for message in result.blockers:
            st.text(message)
