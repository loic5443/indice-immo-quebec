"""Private session-only user journey for official-document preparation."""
from datetime import datetime
from hashlib import sha256
from importlib import import_module
from zoneinfo import ZoneInfo

import streamlit as st
from components.account import is_authenticated
from components.tool_access import open_account
from services.official_requirements_reader import read_source_hints
from services.official_dossiers import (
    ALLOWED_TYPES, MAX_FILE_BYTES, MAX_FILES, MAX_REQUIREMENTS, MAX_TOTAL_BYTES,
    Evidence, Requirement, evaluate, export_package, review_token,
)

WORKFLOWS = {
    "Public — appels d’offres": "official_tender",
    "Fiscal — réponse à une demande de pièces": "official_fiscal",
    "Municipal — démarches de rénovation au Québec": "official_municipal",
}
PREFIX = "official_dossier_"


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
    if len(all_uploads) > MAX_FILES or any(f.size > MAX_FILE_BYTES or f.size < 1 for f in all_uploads):
        return {}, [], [], ["Limites : 20 fichiers et 8 Mio chacun au maximum (aucun fichier vide)."]
    if sum(f.size for f in all_uploads) > MAX_TOTAL_BYTES:
        return {}, [], [], ["Limite totale de 30 Mio dépassée."]
    names = [f.name for f in all_uploads]
    if len(set(names)) != len(names):
        return {}, [], [], ["Chaque fichier doit porter un nom distinct."]
    files = {f.name: bytes(f.getvalue()) for f in all_uploads}
    return files, [f.name for f in source_uploads], [f.name for f in evidence_uploads], []


def _required_templates(module, context):
    return {row["key"]: row for row in module.starter_requirements(context) if row.get("required_in_scope") is True}


def _render_requirement(row, is_locked, key, prefix, source_names, response_names, files, custom_key):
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
                              sha256(files.get(source, b"")).hexdigest(), signed, expires)).encode()).hexdigest()
    reviewed = st.checkbox("J’ai comparé la réponse avec la source officielle (lisible, exacte, complète)", key=widget + "review_" + fingerprint)
    if not is_locked:
        st.button("Retirer cette exigence ajoutée", key=widget + "delete", on_click=_remove, args=(custom_key, key), width="stretch")
    return req, Evidence(key, value=value, file_name=file_name, signed_confirmed=signed, expires_on=expires, reviewed=reviewed)


def show_official_dossiers():
    st.title("Démarches officielles : constituer votre dossier")
    st.write("Préparez les réponses et pièces exigées par l’autorité réelle. Cet outil distinct des dossiers IA effectue des contrôles déterministes et organise votre dossier privé; il repère des passages d’exigences sur demande, sans IA ni exhaustivité, et ne fournit pas de décision officielle.")
    st.caption("Un seul dossier officiel par session : changer de démarche efface les données du dossier précédent. Téléchargez d’abord votre archive si vous souhaitez la conserver.")
    selected = st.selectbox("Quelle démarche préparez-vous?", list(WORKFLOWS), key=PREFIX + "workflow")
    active_key = PREFIX + "active_workflow"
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
    with st.expander("Étapes et sources officielles", expanded=True):
        for line in info["guidance"]:
            st.write(line)
        for row in info["official_sources"]:
            st.link_button(row["label"], row["url"], width="stretch")
    st.caption("Parcours documentaire uniquement : aucun abonnement ou paiement n’est déclenché par cette page.")
    if not is_authenticated():
        st.info("Connectez-vous avant d’ajouter des fichiers, pour les isoler dans votre session privée.")
        st.button("Accéder à mon compte", on_click=open_account, args=("Démarches officielles",), key=PREFIX + "account", type="primary", width="stretch")
        return
    st.button("Effacer le dossier de cette session", on_click=_clear, key=PREFIX + "clear", width="stretch")
    st.warning("Les fichiers sont transmis à l’hébergement de Cenlio, traités dans la session, et ne sont pas enregistrés dans votre compte ni transmis à un fournisseur IA par ce parcours. Les fichiers exportés restent sur votre appareil. N’insérez aucun NAS, code d’accès, mot de passe, donnée bancaire ou renseignement non nécessaire. Si l’autorité exige un renseignement sensible que vous ne devez pas ajouter ici, préparez cette partie directement auprès d’elle.")
    st.caption("Les vérifications portent sur le nom, le format, la structure limitée, la présence et vos confirmations. Cenlio ne certifie ni authenticité, ni signature, ni absence de malware, ni admissibilité. Ne chargez que des originaux fiables et autorisés.")
    if not st.checkbox("Je comprends le traitement en session et j’ai le droit de traiter ces documents.", key=prefix + "consent"):
        return
    st.subheader("1. Votre démarche exacte")
    context = {"workflow": WORKFLOWS[selected]}
    if municipal:
        codes = sorted(directory, key=lambda c: (directory[c][0].casefold(), c))
        code = st.selectbox("Municipalité ou territoire — recherchez par nom ou code", ["", *codes],
                            format_func=lambda c: f"{directory[c][0]} — {directory[c][1]} ({c})" if c else "Sélectionnez le lieu des travaux",
                            key=prefix + "municipal_lookup")
        context.update(municipality=directory[code][0] if code in directory else "", municipal_code=code)
        if code in directory:
            st.caption("Sélection issue du répertoire gouvernemental. Vérifiez le site et l’autorité compétente.")
    for field in info["context_fields"]:
        if municipal and field["key"] in {"municipality","municipal_code"}:
            continue
        context[field["key"]] = st.text_input(field["label"], help=field.get("help", ""), max_chars=500, key=prefix + "context_" + field["key"]).strip()
    as_of = datetime.now(ZoneInfo("America/Toronto")).date()
    context_blockers = list(module.validate_context(context, as_of=as_of))
    for message in context_blockers:
        st.warning(message)
    st.subheader("2. Documents officiels et pièces de réponse")
    st.caption("Les instructions de l’organisme (et leurs addendas) sont les références privées. Les pièces de réponse doivent être des fichiers différents, complétés et signés lorsque requis.")
    st.caption("Formats pris en charge : PDF, PNG, JPEG, DOCX, XLSX, TXT et CSV UTF-8. Max. 20 fichiers, 8 Mio chacun, 30 Mio au total. Aucun fichier chiffré, archive arbitraire, ou format à contenu actif apparent.")
    sources = st.file_uploader("Documents officiels actuels et addendas", type=list(ALLOWED_TYPES), accept_multiple_files=True, max_upload_size=8, key=prefix + "source_upload")
    responses = st.file_uploader("Pièces originales destinées à votre réponse", type=list(ALLOWED_TYPES), accept_multiple_files=True, max_upload_size=8, key=prefix + "evidence_upload")
    files, source_names, response_names, file_blockers = _read_uploads(sources or [], responses or [])
    for message in file_blockers:
        st.error(message)
    st.subheader("3. Toutes les exigences réellement applicables")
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
                st.caption("Piste non vérifiée. Modifiez le libellé, le type et le caractère obligatoire selon le document réel.")
                st.button("Ajouter comme exigence à relire", key=prefix + "hint_add_" + hint["id"], on_click=_accept_hint, args=(custom_key, prefix, hint), disabled=len(st.session_state.get(custom_key, [])) + len(locked) >= MAX_REQUIREMENTS, width="stretch")
                st.button("Écarter cette piste", key=prefix + "hint_dismiss_" + hint["id"], on_click=_dismiss_hint, args=(dismiss_key, hint["id"]), width="stretch")

    keys = st.session_state.get(custom_key, [])
    if len(keys) + len(locked) > MAX_REQUIREMENTS:
        file_blockers.append("Trop d’exigences : maximum 30 par dossier.")
    st.button("Ajouter une exigence réelle du dossier", on_click=_add, args=(custom_key,), key=prefix + "add", disabled=len(keys) + len(locked) >= MAX_REQUIREMENTS, width="stretch")
    requirements, evidence = [], []
    rows = [(key, row, True) for key, row in locked.items()] + [(key, {}, False) for key in keys]
    for key, row, fixed in rows[:MAX_REQUIREMENTS]:
        with st.expander(row.get("label", "Exigence ajoutée " + key.split("_")[-1]), expanded=True):
            req, item = _render_requirement(row, fixed, key, prefix, source_names, response_names, files, custom_key)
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
