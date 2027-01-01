"""Professional working documents: per-invoice grouping, explicit review, safe CSV."""
import csv
from copy import deepcopy
from html import escape
from io import BytesIO, StringIO
from services.dossier_ai import PROFILES, DossierAIError, normalized, meaningful, CONTEXT_FIELDS, working_context


def groups(result):
    by_document = {name:[] for name in result.get('source_documents',[])}
    for i,c in enumerate(result['candidates']):
        by_document.setdefault(c['document'],[]).append(i)
    return by_document


def suggested_choice(result, field, indices=None):
    indices = range(len(result['candidates'])) if indices is None else indices
    matching = [i for i in indices if result['candidates'][i]['field']==field]
    unique = {normalized(result['candidates'][i]['value']) for i in matching}
    if len(unique)==1:return matching[0]
    originals=[i for i in matching if result['candidates'][i].get('found_by')=='original_offer']
    return originals[0] if originals and len({result['candidates'][i]['value'] for i in originals})==1 else None


def review_documents(result, selections, corrections=None):
    if result['profile'] != 'expenses':
        raise DossierAIError('Ce regroupement concerne les justificatifs de dépenses.')
    draft=deepcopy(result)
    selected=[]
    documents=groups(result)
    for document,indices in documents.items():
        choices=selections.get(document,{})
        for field in PROFILES['expenses']['fields']:
            index=choices.get(field)
            # Taxes can include two distinct lines; retain explicitly selected rows.
            chosen=index if isinstance(index,list) else ([] if index is None else [index])
            if field!='taxes' and len(chosen)>1:
                raise DossierAIError('Retenez une seule valeur pour ce champ.')
            for i in chosen:
                if type(i) is not int or i not in indices or result['candidates'][i]['field']!=field:
                    raise DossierAIError('Une valeur ne correspond pas au document sélectionné.')
                selected.append(dict(result['candidates'][i],origin='document'))
            correction=(corrections or {}).get(document,{}).get(field,'')
            if not isinstance(correction,str) or len(correction)>300:
                raise DossierAIError('Correction invalide.')
            if correction.strip():
                selected=[c for c in selected if not(c['document']==document and c['field']==field)]
                selected.append({'field':field,'value':correction.strip(),'document':document,'location':'','quote':'','ocr':False,'origin':'manual'})
    draft.update(selected=selected,reviewed=True)
    return draft


def expense_rows(result):
    items=result.get('selected',[]) if result.get('reviewed') else result['candidates']
    documents=list(groups(result))
    rows=[]
    for document in documents:
        row={'Document':document}
        for field,label in PROFILES['expenses']['fields'].items():
            values=list(dict.fromkeys(c['value'] for c in items if c['document']==document and c['field']==field and meaningful(c['value'])))
            row[label]=' / '.join(values)
        rows.append(row)
    return rows



def review_checklist(result):
    """Per-document status for invoices; merged status for project/fournisseur.

    Missing information is not a claim of an incomplete official application.
    Multiple charges and work items are valid; only single-valued fields can
    have a choice conflict. Never let an unselected alternative count as data.
    """
    fields=PROFILES[result['profile']]['fields']
    reviewed=result.get('reviewed',False)
    selected=result.get('selected',[]) if reviewed else result['candidates']
    expenses=result['profile']=='expenses'
    multiple={'taxes'} if expenses else {'materials','exclusions','work_description'} if result['profile']=='renovation' else set()
    rows=[]
    for document in groups(result) if expenses else [None]:
        def values(items,field):
            return {normalized(c['value']) for c in items if c['field']==field and (not expenses or c['document']==document) and meaningful(c['value'])}
        missing=[]; conflicts=[]
        for field,label in fields.items():
            chosen=values(selected,field)
            if not chosen:missing.append(label)
            if field not in multiple and (len(chosen)>1 or (reviewed and not chosen and len(values(result['candidates'],field))>1)):
                conflicts.append(label)
        rows.append({'document':document,'missing':missing,'conflicts':conflicts})
    return rows


def csv_export(result):
    rows=expense_rows(result)
    stream=StringIO(newline='')
    fields=['Document']+list(PROFILES['expenses']['fields'].values())
    writer=csv.DictWriter(stream,fieldnames=fields,delimiter=';')
    writer.writeheader()
    for row in rows:
        writer.writerow({k:("'"+str(v) if str(v).lstrip().startswith(('=','+','-','@')) or str(v).startswith(('\t','\r','\n')) else v) for k,v in row.items()})
    return ('\ufeff'+stream.getvalue()).encode('utf-8')


def build_pdf(result):
    from reportlab.lib import colors
    from reportlab.lib.pagesizes import LETTER, landscape
    from reportlab.lib.styles import getSampleStyleSheet
    from reportlab.platypus import SimpleDocTemplate, Paragraph, Spacer, Table, TableStyle, PageBreak, KeepTogether
    from services.report_service import _register_font
    profile=PROFILES[result['profile']]
    font=_register_font()
    styles=getSampleStyleSheet()
    for style in styles.byName.values():style.fontName=font
    styles['BodyText'].fontSize=9
    styles['BodyText'].leading=13
    styles['BodyText'].spaceAfter=5
    styles['Heading2'].textColor=colors.HexColor('#114b54')
    p=lambda text,style='BodyText':Paragraph(escape(str(text)).replace('\n','<br/>'),styles[style])
    wide=result['profile']=='expenses'
    pagesize=landscape(LETTER) if wide else LETTER
    width=pagesize[0]-80
    items=result.get('selected',[]) if result.get('reviewed') else result['candidates']
    indexed=[(f'S{i+1:02}',c) for i,c in enumerate(items)]
    fields=profile['fields']
    story=[p('CENLIO', 'Title'),p(profile['title'],'Heading1'),
           p(result.get('label','Dossier de travail')),
           p('Sélection vérifiée par l’utilisateur, sans validation indépendante par Cenlio.' if result.get('reviewed') else 'BROUILLON IA NON VÉRIFIÉ - à vérifier avant utilisation.'),
           p('Document préparatoire. Aucun formulaire officiel, permis, admissibilité ou conformité n’est confirmé.'),Spacer(1,12)]
    context=working_context(result.get('context'))
    if context:
        story.append(p('Contexte déclaré par l’utilisateur (non extrait des documents)', 'Heading2'))
        for key,(label,_) in CONTEXT_FIELDS.items():
            if key in context:story.append(p(label+' : '+context[key]))
        story.append(Spacer(1,8))
    checklist=review_checklist(result)
    pending=sum(len(row['missing']) for row in checklist)
    conflicts=sum(len(row['conflicts']) for row in checklist)
    multi={'materials','work_description','exclusions'} if result['profile']=='renovation' else set()
    stats=[['DOCUMENTS','CHAMPS À COMPLÉTER','VALEURS À DÉPARTAGER'],[str(len(groups(result))),str(pending),str(conflicts)]]
    table=Table([[p(v) for v in row] for row in stats],colWidths=[width/3]*3)
    table.setStyle(TableStyle([('BACKGROUND',(0,0),(-1,-1),colors.HexColor('#eef7f5')),('BOX',(0,0),(-1,-1),.5,colors.HexColor('#bad4cd')),('VALIGN',(0,0),(-1,-1),'TOP'),('TOPPADDING',(0,0),(-1,-1),9),('BOTTOMPADDING',(0,0),(-1,-1),9)]))
    story+=[table,Spacer(1,14)]
    if wide:
        story.append(p('Un justificatif par ligne','Heading2'))
        keys=['Document','Fournisseur','Numéro de facture','Date du justificatif','Sous-total indiqué','Taxes indiquées','Total et devise indiqués']
        rows=[[p(k) for k in keys]]
        def referenced(row,key):
            if key=='Document':return row['Document']
            field=next((f for f,label in fields.items() if label==key),None)
            matches=[ref for ref,c in indexed if c['field']==field and c['document']==row['Document'] and meaningful(c['value'])]
            return (row.get(key) or 'À compléter')+(' ['+', '.join(matches)+']' if matches else '')
        rows += [[p(referenced(row,k)) for k in keys] for row in expense_rows(result)]
        table=Table(rows,colWidths=[width*v for v in (.15,.20,.12,.10,.13,.17,.13)],repeatRows=1,hAlign='LEFT')
        table.setStyle(TableStyle([('BACKGROUND',(0,0),(-1,0),colors.HexColor('#e0eeeb')),('GRID',(0,0),(-1,-1),.4,colors.HexColor('#bad4cd')),('VALIGN',(0,0),(-1,-1),'TOP'),('TOPPADDING',(0,0),(-1,-1),7),('BOTTOMPADDING',(0,0),(-1,-1),7)]))
        story += [table,Spacer(1,10),p('Les montants sont ceux des pièces fournies. Ils ne sont pas additionnés ni déclarés fiscalement admissibles. Des lignes différentes dans un même fichier restent à départager.' )]
        for row in expense_rows(result):
            story.append(p(row['Document']+' - '+referenced(row,'Description')+' - Projet : '+referenced(row,'Projet ou référence')))
    else:
        sections=(('Projet et travaux',['municipality','project_address','client_reference','work_description','materials']),('Entreprise et proposition',['contractor','contractor_license','quote_reference','quoted_cost','payment_terms','exclusions']),('Calendrier',['planned_date','duration','valid_until'])) if result['profile']=='renovation' else (('Fiche fournisseur',list(fields)),)
        for title,keys in sections:
            section_heading=[p(title,'Heading2')]
            for key in keys:
                if key not in fields:continue
                matches=[(ref,c) for ref,c in indexed if c['field']==key]
                values={}
                for ref,c in matches:values.setdefault(c['value'],[]).append(ref)
                content=section_heading+[p(fields[key],'Heading3')]
                section_heading=[]
                if not values:content.append(p('À compléter ou à confirmer.'))
                for value,refs in values.items():content.append(p(value+'  ['+', '.join(refs)+']'))
                if key not in multi and len({normalized(v) for v in values})>1:content.append(p('Plusieurs valeurs : confirmer celle à retenir.'))
                story.append(KeepTogether(content))
    story.append(p('À compléter et à confirmer','Heading2'))
    story.append(p('Ces repères vous aident à compléter le dossier de travail; certaines informations peuvent être non applicables. Aucun critère officiel n’est évalué.'))
    for row in checklist:
        if row['document'] is not None:story.append(p(row['document'],'Heading3'))
        if row['missing']:story.append(p('Renseignements à compléter ou confirmer : '+', '.join(row['missing'])+'.'))
        if row['conflicts']:story.append(p('Valeurs à départager : '+', '.join(row['conflicts'])+'.'))
        if not row['missing'] and not row['conflicts']:story.append(p('Aucun champ non renseigné ni choix concurrent détecté pour ce type de dossier. Vérifiez toujours les pièces.'))
    if any(c.get('found_by')=='original_offer' for c in result['candidates']):
        story.append(p('Un avenant sans acceptation établie figure au dossier. Vérifiez la version applicable avant tout engagement.'))
        for key in ('quoted_cost','planned_date'):
            alternatives=list(dict.fromkeys(c['value'] for c in result['candidates'] if c['field']==key))
            if len(alternatives)>1:story.append(p(fields[key]+' (versions des documents) : '+' / '.join(alternatives)))
    for line in profile['checks']:story.append(p('• '+line))
    story += [Spacer(1,14),p('Sources et extraits','Heading1'),p('Chaque référence renvoie au document lu. La présence dans un document ne confirme pas sa véracité.')]
    # Keep the complete source inventory, including files without an AI
    # proposal or without selected fields. Avoid pretending they were verified.
    if result.get('source_documents'):
        story.append(p('Documents lus pour cette préparation', 'Heading2'))
        for source in result['source_documents']:
            count = sum(c['document'] == source and c.get('origin') != 'manual' for _, c in indexed)
            story.append(p(source+' — '+str(count)+' source(s) de renseignement dans ce PDF.'))
    for ref,c in indexed:
        content=[p(ref+' - '+fields[c['field']],'Heading3')]
        if c.get('origin')=='manual':
            content += [p(c['value']),p('Saisie manuelle par l’utilisateur - aucune source documentaire attribuée.'+(' Pièce associée : '+c['document'] if wide and c.get('document') else ''))]
        else:
            content += [p('Source : '+c['document']+', '+c['location']+(' - lecture d’image' if c.get('ocr') else '')),p('Extrait : '+c['quote'])]
            if c.get('found_by')=='text_check':content.append(p('Courriel repéré dans le texte : son rôle reste à confirmer.'))
            if c.get('found_by')=='amount_text_check':content.append(p('Total révisé repéré dans le texte : les conditions d’acceptation de l’avenant restent à confirmer.'))
        story.append(KeepTogether(content))
    out=BytesIO()
    def footer(canvas,doc):
        canvas.setFont(font,8);canvas.setFillColor(colors.HexColor('#52626b'))
        canvas.drawString(40,22,'Cenlio • contactcenlio@gmail.com • Dossier préparatoire')
        canvas.drawRightString(pagesize[0]-40,22,str(doc.page))
    SimpleDocTemplate(out,pagesize=pagesize,leftMargin=40,rightMargin=40,topMargin=38,bottomMargin=40,title=profile['title'],author='Cenlio').build(story,onFirstPage=footer,onLaterPages=footer)
    return out.getvalue()
