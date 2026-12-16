"""Professional working documents: per-invoice grouping, explicit review, safe CSV."""
import csv
from copy import deepcopy
from html import escape
from io import BytesIO, StringIO
from services.dossier_ai import PROFILES, DossierAIError, normalized, meaningful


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
    missing=[label for key,label in fields.items() if not any(c['field']==key for c in items)]
    story=[p('CENLIO', 'Title'),p(profile['title'],'Heading1'),
           p(result.get('label','Dossier de travail')),
           p('Sélection vérifiée par l’utilisateur, sans validation indépendante par Cenlio.' if result.get('reviewed') else 'BROUILLON IA NON VÉRIFIÉ - à vérifier avant utilisation.'),
           p('Document préparatoire. Aucun formulaire officiel, permis, admissibilité ou conformité n’est confirmé.'),Spacer(1,12)]
    pending=len(missing)
    multi={'materials','work_description','exclusions'} if result['profile']=='renovation' else set()
    conflicts=sum(key not in multi and not (result.get('reviewed') and any(c['field']==key for c in items)) for key in result.get('conflicts',[]))
    if wide:
        pending=sum(not any(c['field']==field and c['document']==name for c in items) for name in groups(result) for field in fields)
        conflicts=sum(len({normalized(c['value']) for c in items if c['field']==field and c['document']==name})>1 for name in groups(result) for field in fields if field!='taxes')
    stats=[['DOCUMENTS','CHAMPS À COMPLÉTER','VALEURS À DÉPARTAGER'],[str(len(groups(result))),str(pending),str(conflicts)]]
    table=Table([[p(v) for v in row] for row in stats],colWidths=[width/3]*3)
    table.setStyle(TableStyle([('BACKGROUND',(0,0),(-1,-1),colors.HexColor('#eef7f5')),('BOX',(0,0),(-1,-1),.5,colors.HexColor('#bad4cd')),('VALIGN',(0,0),(-1,-1),'TOP'),('TOPPADDING',(0,0),(-1,-1),9),('BOTTOMPADDING',(0,0),(-1,-1),9)]))
    story+=[table,Spacer(1,14)]
    if wide:
        story.append(p('Un justificatif par ligne','Heading2'))
        keys=['Document','Fournisseur','Numéro de facture','Date du justificatif','Sous-total indiqué','Taxes indiquées','Total et devise indiqués']
        rows=[[p(k) for k in keys]]
        rows += [[p(row.get(k) or 'À compléter') for k in keys] for row in expense_rows(result)]
        table=Table(rows,colWidths=[width*v for v in (.15,.20,.12,.10,.13,.17,.13)],repeatRows=1,hAlign='LEFT')
        table.setStyle(TableStyle([('BACKGROUND',(0,0),(-1,0),colors.HexColor('#e0eeeb')),('GRID',(0,0),(-1,-1),.4,colors.HexColor('#bad4cd')),('VALIGN',(0,0),(-1,-1),'TOP'),('TOPPADDING',(0,0),(-1,-1),7),('BOTTOMPADDING',(0,0),(-1,-1),7)]))
        story += [table,Spacer(1,10),p('Les montants sont ceux des pièces fournies. Ils ne sont pas additionnés ni déclarés fiscalement admissibles. Des lignes différentes dans un même fichier restent à départager.' )]
        for row in expense_rows(result):
            story.append(p(row['Document']+' - '+(row.get('Description') or 'Description à compléter')+' - Projet : '+(row.get('Projet ou référence') or 'à compléter')))
    else:
        sections=(('Projet et travaux',['municipality','project_address','client_reference','work_description','materials']),('Entreprise et proposition',['contractor','contractor_license','quote_reference','quoted_cost','payment_terms','exclusions']),('Calendrier',['planned_date','duration','valid_until'])) if result['profile']=='renovation' else (('Fiche fournisseur',list(fields)),)
        for title,keys in sections:
            story.append(p(title,'Heading2'))
            for key in keys:
                if key not in fields:continue
                matches=[(ref,c) for ref,c in indexed if c['field']==key]
                values={}
                for ref,c in matches:values.setdefault(c['value'],[]).append(ref)
                content=[p(fields[key],'Heading3')]
                if not values:content.append(p('À compléter ou à confirmer.'))
                for value,refs in values.items():content.append(p(value+'  ['+', '.join(refs)+']'))
                if key not in multi and len({normalized(v) for v in values})>1:content.append(p('Plusieurs valeurs : confirmer celle à retenir.'))
                story.append(KeepTogether(content))
    story.append(p('À compléter et à confirmer','Heading2'))
    if missing:story.append(p('Renseignements à compléter : '+', '.join(missing)+'.'))
    if any(c.get('found_by')=='original_offer' for c in result['candidates']):
        story.append(p('Un avenant sans acceptation établie figure au dossier. Vérifiez la version applicable avant tout engagement.'))
        for key in ('quoted_cost','planned_date'):
            alternatives=list(dict.fromkeys(c['value'] for c in result['candidates'] if c['field']==key))
            if len(alternatives)>1:story.append(p(fields[key]+' (versions des documents) : '+' / '.join(alternatives)))
    for line in profile['checks']:story.append(p('• '+line))
    story += [Spacer(1,14),p('Sources et extraits','Heading1'),p('Chaque référence renvoie au document lu. La présence dans un document ne confirme pas sa véracité.')]
    for ref,c in indexed:
        content=[p(ref+' - '+fields[c['field']],'Heading3')]
        if c.get('origin')=='manual':
            content += [p(c['value']),p('Saisie manuelle par l’utilisateur - aucune source documentaire attribuée.')]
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
